from .models import AuditLog

def get_client_ip(request) -> str | None:
    if not request:
        return None
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        return x_forwarded_for.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')

def log_patient_access(request, patient, action:str, details:str = "", hospital=None):
    """Call this inside views whenever sensitive patient data is viewed or exported."""
    user = getattr(request, 'user', None)
    target_hospital = hospital or getattr(user, 'hospital', None)

    if not target_hospital:
        return

    AuditLog.objects.create(
        hospital=target_hospital,
        staff=user if (user and user.is_authenticated) else None,
        patient=patient,
        action=action,
        details=details,
        ip_address=get_client_ip(request)
    )