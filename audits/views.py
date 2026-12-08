from django.shortcuts import render
from django.views.generic import ListView
from accounts.permissions import HospitalRoleRequiredMixin
from .models import AuditLog

class HospitalAuditLogView(HospitalRoleRequiredMixin, ListView):
    model = AuditLog
    template_name = 'audits/audit_list.html'
    context_object_name = 'logs'
    paginate_by = 50
    allowed_roles = ['HOSPITAL_ADMIN']

    def get_queryset(self):
        # Automatically filtered to request.user.hospital by HospitalRoleRequiredMixin
        qs = super().get_queryser().select_related('staff', 'patient')

        patient_query = self.request.GET.get('patient')
        staff_id = self.request.GET.get('staff')
        action = self.request.GET.get('action')

        if patient_query:
            qs = qs.filter(patient__patient_number__icontains=patient_query) | qs.filter(patient__full_name__icontains=patient_query)
        if staff_id:
            qs = qs.filter(staff_id=staff_id)
        if action:
            qs = qs.filter(action=action)

        return qs
