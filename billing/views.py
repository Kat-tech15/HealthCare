from django.shortcuts import render, get_object_or_404, redirect
from django.views import View
from accounts.permissions import HospitalRoleRequiredMixin
from . models import Invoice, ServiceCatalog
from django.contrib import messages

class CheckoutQueueView(HospitalRoleRequiredMixin, View):
    """Lisrs all patients awaiting upfront consultation payment or final checkout."""
    allowed_roles = ['CASHIER', 'RECEPTIONIST', 'HOSPITAL_ADMIN']

    def get(self, request):
        invoices = (
            Invoice.objects.filter(
                hospital=request.user.hospital,
                visit__status__in=['AWAITING_PAYMENT', 'CHECKOUT']
            )
            .select_related('visit__patient')
            .order_by('visit__updated_at')
        )
        return render(request, 'billing/checkout_queue.html', {'invoices': invoices})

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

class AddHospitalServiceView(HospitalRoleRequiredMixin, View):
    allowed_roles = ['HOSPITAL_ADMIN']

    def post(self, request):
        ServiceCatalog.objects.create(
            hospital=request.user.hospital,
            cateqory=request.POST.get('category'),
            name=request.POST.get('name'),
            price=request.POST.get('price'),
            is_active=True
        )
        messages.success(request, "Service added to hospital price list.")
        return redirect('hospital_admin_dashboard')