from django.shortcuts import render, redirect, get_object_or_404
from django.views import View
from django.contrib import messages
from clinical.models import Visit, Prescription
from billing.models import Invoice
from documents.services import render_pdf_response
from audits.services import log_patient_access
from .permissions import PatientPortalRequiredMixin

class PatientDashboardView(PatientPortalRequiredMixin, View):
    """Display limited, non-sensitive summary data across hospitals the patient visited."""
    def get(self, request):
        visits = (
            Visit.objects.filter(patient=self.patient)
            .select_related('hospital', 'invoice')
            .order_by('-created_at')
        )
        active_prescriptions = (
            Prescription.objects.filter(visit__patient=self.patient)
            .select_related('hospital', 'visit')
            .order_by('-created_at')[:10]
        )

        # Notice: doctor_notes, final_diagnosis, and lab result_notes are NOT passed to the template
        return render(request, 'portal/dashboard.html', {
            'patient': self.patient,
            'visits': visits,
            'prescriptions': active_prescriptions,
        })

class PatientDownloadReceiptView(PatientPortalRequiredMixin, View):
    """Lets the patient download their official PDF receipt for any of their own visits."""
    def get(self, request, invoice_id):
        # Strictly scoped to self.patient so patients can never access someone else's invoice
        invoice = get_object_or_404(
            Invoice.objects.select_related('hospital', 'visit', 'visit__patient'),
            id=invoice_id,
            visit__patient=self.patient,
        )

        context = {
            'hospital': invoice.hospital,
            'patient': self.patient,
            'visit': invoice.visit,
            'invoice': invoice,
            'items': invoice.items.all().order_by('created_at'),
            'payments': invoice.payments.filter(status='COMPLETED').order_by('completed_at'),
        }
        return render_pdf_response(
            template_name='documents/official_receipt.html',
            context=context,
            filename=f"{invoice.invoice_number}_Receipt.pdf"
        )

class PatientDownloadDischargeView(PatientPortalRequiredMixin, View):
    """Allows an authenticated patient to download their own visit discharge summary PDF."""
    def get(self, request, visit_id):
        visit = get_object_or_404(
            Visit.objects.select_related('hospital', 'patient', 'assigned_doctor'),
            id=visit_id,
            patient=self.patient,
        )

        context = {
            'visit': visit,
            'hospital': visit.hospital,
            'patient': self.patient,
            'lab_orders': visit.lab_orders.filter(is_completed=True),
            'prescriptions': visit.prescriptions.all(),
        }
        filename = f"Discharge_Summary_{self.patient.patient_number}_{visit.created_at:%Y%m%d}.pdf"
        return render_pdf_response('documents/discharge_summary.html', context, filename)

class ToggleCrossHospitalConsentView(PatientPortalRequiredMixin, View):
    """Allows the patient to grant or revoke permission for other hospitals to view a past visit."""
    def post(self, request, visit_id):
        visit = get_object_or_404(Visit, id=visit_id, patient=self.patient)
        visit.consent_granted_to_other_hospitals = not visit.consent_granted_to_other_hospitals
        visit.save()

        status_text = "enabled" if visit.consent_granted_to_other_hospitals else "revoked"
        log_patient_access(
            request,
            patient=self.patient,
            hospital=visit.hospital,
            action='CONSENT_GRANTED',
            details=f"Patient {status_text} cross-hospital sharing for visit {str(visit.id)[:8]}"
        )

        messages.success(
            request,
            f"Cross-hospital sharing for your visit at {visit.hospital.name} is now {status_text}."
        )
        return redirect('patient_portal_dashboard')

class PatientLogoutView(View):
    """Clears the patient portal session and redirects to patient OTP login."""
    def post(self, request):
        request.session.pop('authenticated_patient_id', None)
        request.session.pop('otp_phone', None)
        messages.success(request, "You have been securely logged out of your health portal.")
        return redirect('patient_login')

    def get(self, request):
        return self.post(request)
