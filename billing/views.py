from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from accounts.permissions import HospitalRoleRequiredMixin
from .models import Invoice, ServiceCatalog


class CheckoutQueueView(HospitalRoleRequiredMixin, View):
    """Shows up to 6 pending invoices and links to all invoices when more than 6 total exist."""
    allowed_roles = ['CASHIER', 'RECEPTIONIST', 'HOSPITAL_ADMIN']

    def get(self, request):
        pending_qs = (
            Invoice.objects.filter(
                hospital=request.user.hospital,
                visit__status__in=['AWAITING_PAYMENT', 'CHECKOUT'],
            )
            .select_related('visit__patient')
            .order_by('visit__updated_at')
        )
        total_pending = pending_qs.count()
        total_invoices = Invoice.objects.filter(hospital=request.user.hospital).count()
        invoices = pending_qs[:6]
        return render(
            request,
            'billing/checkout_queue.html',
            {
                'invoices': invoices,
                'total_pending': total_pending,
                'total_invoices': total_invoices,
            },
        )

class AllInvoicesView(HospitalRoleRequiredMixin, View):
    """Lists all hospital invoices with search and pagination."""
    allowed_roles = ['CASHIER', 'RECEPTIONIST', 'HOSPITAL_ADMIN']

    def get(self, request):
        query = request.GET.get('q', '').strip()

        qs = (
            Invoice.objects.filter(hospital=request.user.hospital)
            .select_related('visit__patient')
            .order_by('-id')
        )
        if query:
            qs = qs.filter(
                Q(invoice_number__icontains=query)
                | Q(visit__patient__full_name__icontains=query)
                | Q(visit__patient__patient_number__icontains=query)
            )

        paginator = Paginator(qs, 20)
        page_obj = paginator.get_page(request.GET.get('page'))

        return render(
            request,
            'billing/all_invoices.html',
            {
                'invoices': page_obj,
                'page_obj': page_obj,
                'query': query,
                'total_count': paginator.count,
            },
        )

class CheckoutDetailView(HospitalRoleRequiredMixin, View):
    """Displays itemized bill, payments already made, balance_due, and M-Pesa/SHA triggers."""
    allowed_roles = ['CASHIER', 'RECEPTIONIST', 'HOSPITAL_ADMIN']

    def get(self, request, invoice_id):
        invoice = get_object_or_404(Invoice, id=invoice_id, hospital=request.user.hospital)
        return render(request, 'billing/checkout_detail.html', {
            'invoice': invoice,
            'visit': invoice.visit,
            'patient': invoice.visit.patient,
            'items': invoice.items.all().order_by('created_at'),
            'payments': invoice.payments.all().order_by('-created_at'),
        })
