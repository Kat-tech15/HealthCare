from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.contrib import messages
from accounts.permissions import HospitalRoleRequiredMixin
from billing.models import Invoice
from clinical.models import Visit
from audits.services import log_patient_access
from .services import render_pdf_response

class DownloadInvoiceReceiptPDFView(HospitalRoleRequiredMixin ,View):
    """Allows Cashiers, Receptionists, and Hospital Admins to print/download official receipts."""
    allowed_roles = ['CASHIER', 'RECEPTIONIST', 'HOSPITAL_ADMIN']

    def get(self, request, invoice_id):
        invoice = get_object_or_404(Invoice, id=invoice_id, hospital=request.user.hospital)
        patient = invoice.visit.patient

        log_patient_access(
            request,
            patient=patient,
            action='DOWNLOAD_DOC',
            details=f"Generated Receipt/Invoice PDF ({invoice.invoice_number})"
        )

        context = {
            'hospital': invoice.hospital,
            'patient': invoice.visit.patient,
            'visit': invoice.visit,
            'invoice': invoice,
            'items': invoice.items.all().order_by('-created_at'),
            'payments': invoice.payments.filter(status='COMPLETED').order_by('-completed_at'),
        }
        return render_pdf_response(
            template_name='documents/official_receipt.html',
            context=context,
            filename=f"{invoice.invoice_number}_Receipt.pdf"
        )

class DowloadDischargeSummaryPDFView(HospitalRoleRequiredMixin, View):
    """Allows Doctors to print an official discharge summary & prescription."""
    allowed_roles = ['DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request, visit_id):
        visit = get_object_or_404(Visit, id=visit_id, hospital=request.user.hospital)

        log_patient_access(
            request,
            patient=visit.patient,
            action='DOWNLOAD_DOC',
            details=f"Downloaded Discharge Summary for visit {str(visit.id)[:8]}"
        )

        context = {
            'hospital': visit.hospital,
            'patient': visit.patient,
            'visit': visit,
            'lab_orders': visit.lab_orders.filter(is_completed=True),
            'prescriptions': visit.prescriptions.all()
        }
        return render_pdf_response(
            template_name='documents/discharge_summary.html',
            context=context,
            filename=f"Discharge_{visit.patient.patient_number}.pdf"
        )

