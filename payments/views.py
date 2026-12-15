from django.shortcuts import render, redirect, get_object_or_404
import json
from decimal import Decimal
from django.http import JsonResponse
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.utils import timezone
from django.contrib import messages
from django.db import transaction
from accounts.permissions import HospitalRoleRequiredMixin
from accounts.services import normalize_kenyan_phone
from billing.models import Invoice
from .models import Payment
from .daraja import HospitalMpesaClient

def sync_visit_status_after_payment(invoice: Invoice):
    """Automatically advances patient workflow once required payment clears."""
    visit = invoice.visit
    if visit.status == 'AWAITING_PAYMENT' and invoice.is_consultation_paid:
        visit.status = 'TRIAGE'
        visit.save()
    elif visit.status == 'CHECKOUT' and invoice.balance_due == Decimal('0.00'):
        visit.status = 'COMPLETED'
        visit.save()


class InitiateSTKPushView(HospitalRoleRequiredMixin,View):
    """Cashier or Receptionist triggers M-pesa prompt for the current balance_due."""
    allowed_roles =['RECEPTIONIST', 'CASHIER', 'HOSPITAL_ADMIN']

    def post(self, request, invoice_id):
        invoice = get_object_or_404(Invoice, id=invoice_id, hospital=request.user.hospital)
        amount_to_pay = invoice.balance_due
        next_url = request.POST.get('next')

        if amount_to_pay <= 0:
            messages.info(request, "This invoice has no pending balance.")
            return redirect(next_url or 'checkout_detail', invoice_id=invoice.id) if not next_url else redirect(next_url)

        raw_phone = request.POST.get('phone_number') or request.POST.get('phone') or invoice.visit.patient.phone
        phone = normalize_kenyan_phone(raw_phone)

        client = HospitalMpesaClient(request.user.hospital)
        callback_url = request.build_balance_url('/payment/webhook/mpesa-stk')

        res = client.trigger_stk_push(
            phone=phone,
            amount=int(amount_to_pay),
            account_ref=invoice.invoice_number,
            callback_url=callback_url
        )

        if res.get("ResponseCode") == "0":
            Payment.objects.create(
                hospital=request.user.hospital,
                invoice=invoice,
                method='MPESA_STK',
                amount=amount_to_pay,
                status='PENDING',
                phone_number=phone,
                checkout_request_id=res.get("CheckoutRequestID"),
                recorded_by=request.user
            )
            messages.success(
                request,
                f"STK Push of KES {amount_to_pay} sent to {phone}."
                f"Fallback Paybill: {request.user.hospital.paybill_or_till} | Account: {invoice.invoice_number}"
            )
        else:
            messages.error(
                request,
                f"STK Push failed. Ask patient to pay via Patbill {request.user.hospital.paybill_or_till}"
                f"using Account Number {invoice.invoice_number}."
            )
        
        if next_url:
            return redirect(next_url)
        return redirect('check_detail', invoice_id=invoice.id)

@method_decorator(csrf_exempt, name='dispatch')
class MpesaSTKCallbackView(View):
    """Recieves instant confirmation from safaricom when patient enters PIN."""
    @transaction.atomic
    def post(self, request):
        data = json.loads(request.body.decode('utf-8'))
        stk_callback = data.get('Body', {}).get('stkCallback', {})
        checkout_id = stk_callback.get('CheckoutRequestID')
        result_code = stk_callback.get('ResutlCode')

        payment = Payment.objects.filter(checkout_request_id=checkout_id, status='PENDING').first()
        if not payment:
            return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

        if result_code == 0:
            items = stk_callback.get('CallbackMetadata', {}).get('Item', [])
            meta = {item['Name']: item.get('value') for item in items}

            payment.status = 'COMPLETED'
            payment.mpesa_receipt_number = meta.get('MpesaReceiptNumber', '')
            payment.completed_at = timezone.now()
            payment.save()

            sync_visit_status_after_payment(payment.invoice)

        else:
            payment.status = 'FAILED'
            payment.save()

        return JsonResponse({"ResultCode": 0, "ResultCode": "Accepted"})

@method_decorator(csrf_exempt, name='dispatch')
class MpesaC2BConfirmationView(View):
    """
    Paybill / Till Fallback webhook:
    when STK push fails and patient pays manually using BillRefNumber (e.g., INV-849201),
    Safaricom hits this URL and your system reconciles it automatically.
    """
    @transaction.atomic
    def post(self, request):
        data = json.loads(request.body.decode('utf-8'))
        invoice_ref = data.get('BillRefNumber', '').strip().upper()
        trans_id = data.get('TransID')
        amount = Decimal(str(data.get('TransAmount', '0')))
        phone = data.get('MSISDN', '')

        invoice = Invoice.objects.filter(invoice_number=invoice_ref).first()
        if invoice and not Payment.objects.filter(mpesa_receipt_number=trans_id).exists():
            Payment.objects.create(
                hospital=invoice.hospital,
                invoice=invoice,
                method='MPESA_C2B',
                amount=amount,
                status='COMPLETED',
                phone_number=phone,
                mpesa_receipt_number=trans_id,
                completed_at=timezone.now()
            )
            sync_visit_status_after_payment(invoice)
        return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})

class RecordInsuranceOrSHAPaymentView(HospitalRoleRequiredMixin, View):
    """Record SHA or Private Insurance coverange split, leaving only co-pay for M-pesa"""
    allowed_roles = ['CASHIER', 'HOSPITAL_ADMIN']

    @transaction.atomic
    def post(self, request, invoice_id):
        invoice = get_object_or_404(Invoice, id=invoice_id, hospital=request.user.hospital)
        method = request.POST.get('method') # 'SHA'or 'INSURANCE'
        covered_amount = Decimal(request.POST.get('covered_amount', '0'))
        claim_ref = request.POST.get('claim_or_member_number', '')

        if covered_amount > 0 and covered_amount <= invoice.balance_due:
            Payment.objects.create(
                hospital=request.user.hospital,
                invoice=invoice,
                method=method,
                amount=covered_amount,
                status='COMPLETED',
                claim_or_member_number=claim_ref,
                recorded_by=request.user,
                completed_at=timezone.now()
            )
            sync_visit_status_after_payment(invoice)
            messages.success(
                request,
                f"{method} coverage of KES {covered_amount} applied. Remaining co-pay: KES {invoice.balance_due}." 
            )
        return redirect('checkout_detail', invoice_id=invoice.id)