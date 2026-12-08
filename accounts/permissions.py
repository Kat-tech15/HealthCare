from django.core.exceptions import PermissionDenied
from django.contrib.auth.mixins import LoginRequiredMixin


class HospitalRoleRequiredMixin(LoginRequiredMixin):
    """
    Enforces:
    1. Staff member is authenticated.
    2. Staff member is assigned to active Hospital (unless Platform Superuser).
    3. Staff member's role is included in 'allowed_roles'.
    4. Any ListView/DetailView/UpdateView queryset is strictly filtered to their hospital.
    """
    allowed_roles = []

    def dispatch(self, request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return self.handle_no_permission()

        if user.role != 'SUPERUSER':
            if not user.hospital or not user.hospital.is_active:
                raise PermissionDenied("Your account is not linked to an active hospital.")

        if self.allowed_roles and user.role not in self.allowed_roles:
            raise PermissionDenied("You do not have permission to access this department.")
        
        return super().dispatch(request, *args, **kwargs)
    
def get_queryset(self):
    qs = super().get_queryset()
    if self.request.user.role == 'SUPERUSER':
        return qs
    return qs.filter(hospital=self.request.user.hospital)