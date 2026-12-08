from django.db import models
import uuid
from accounts.models import Hospital, User
from clinical.models import Patient

class AuditLog(models.Model):
    ACTION_CHOICES = [
        ('VIEW_RECORD', 'View Patient Clinical File'),
        ('CREATE_VISIT', 'Registered New Visit'),
        ('UPDATE_DIAGNOSIS', 'Update Diagnosis / Clinical Notes'),
        ('ORDER_LAB', 'Ordered Lab Test'),
        ('COMPLETE_LAB', 'Uploaded Lab Result'),
        ('PRESCRIBE_MED', 'Added Prescription'),
        ('RECORD_PAYMENT', 'Recorded / Triggered Payment'),
        ('DOWNLOAD_DOC', 'Downloaded / Printed Document'),
        ('CONSENT_GRANTED', 'Cross-Hospital Record Access Granted'),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name='audit_logs')
    staff = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='audit_logs')
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='audit_logs')
    action = models.CharField(max_length=30, choices=ACTION_CHOICES)
    details = models.TextField(blank=True) # e.g.,"Updated Diagnosis on Visit #..."
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']

    def save(self, *args, **kwargs):
        # Enforce immutability: only allow creating new rows, never editing existing logs
        if not self._state.adding:
            raise ValueError("Audit logs are immutable and cannot be modified.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Audit logs cannot be deleted.")

    def __str__(self):
        staff_name = self.staff.username if self.staff else "System"
        return f"[{self.timestamp:%Y-%m-%d %H:%M}] {staff_name} - {self.get_action_display()}"