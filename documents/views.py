from django.shortcuts import get_object_or_404
from django.views import View
from accounts.permissions import HospitalRoleRequiredMixin
from billing.models import Invoice
from clinical.models import Visit
from audits.services import log_patient_access
from .services import build_receipt_pdf, build_discharge_summary_pdf

class DownloadInvoiceReceiptPDFView(HospitalRoleRequiredMixin, View):
    """Allows Cashiers, Receptionists, and Hospital Admins to print/download official receipts."""
    allowed_roles = ['CASHIER', 'RECEPTIONIST', 'HOSPITAL_ADMIN']

    def get(self, request, invoice_id):
        invoice = get_object_or_404(Invoice, id=invoice_id, hospital=request.user.hospital)
        log_patient_access(
            request,
            patient=invoice.visit.patient,
            action='DOWNLOAD_DOC',
            details=f"Generated Receipt/Invoice PDF ({invoice.invoice_number})",
        )
        return build_receipt_pdf(invoice)

class DowloadDischargeSummaryPDFView(HospitalRoleRequiredMixin, View):
    """Allows Doctors to print an official discharge summary & prescription."""
    allowed_roles = ['DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request, visit_id):
        visit = get_object_or_404(Visit, id=visit_id, hospital=request.user.hospital)
        log_patient_access(
            request,
            patient=visit.patient,
            action='DOWNLOAD_DOC',
            details=f"Downloaded Discharge Summary for visit {str(visit.id)[:8]}",
        )
        return build_discharge_summary_pdf(visit)
