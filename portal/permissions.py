from django.shortcuts import redirect, get_object_or_404
from django.contrib import messages
from clinical.models import Patient

class PatientPortalRequiredMixin:
    """Ensures a verified SMS-OTP patient session is active before loading any portal view."""
    patient = None

    def dispatch(self, request, *args, **kwargs):
        patient_id = request.session.get('authenticated_patient_id')
        if not patient_id:
            messages.warning(request, "Please log in with your phone number and SMS code.")
            return redirect('patient_login')

        self.patient = get_object_or_404(Patient, id=patient_id)
        return super().dispatch(request, *args, **kwargs)
        
