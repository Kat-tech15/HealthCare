from django.db.models.signals import post_save
from django.dispatch import receiver
from clinical.models import Visit, LabOrder, Prescription
from payments.models import Payment
from .models import AuditLog

@receiver(post_save, sender=Visit)
def audit_visit_changes(sender, instance, created, **kwargs):
    if created:
        AuditLog.objects.create(
            hospital=instance.hospital,
            patient=instance.patient,
            action='CREATE_VISIT',
            details=f"New visit created (Status: {instance.get_status_display()})"
        )
    elif instance.final_diagnosis or instance.doctor_notes:
        AuditLog.objects.create(
            hospital=instance.hospital,
            staff=instance.assigned_doctor,
            patient=instance.patient,
            action='UPDATE_DIAGNOSIS',
            details=f"Clinical notes/diagnosis updated on Visit {str(instance.id)[:8]}"
        )

@receiver(post_save, sender=LabOrder)
def audit_lab_order(sender, instance, created, **kwargs):
    if created:
        AuditLog.objects.create(
            hospital=instance.hospital,
            staff=instance.ordered_by,
            patient=instance.visit.patient,
            action='ORDER_LAB',
            details=f"Ordered lab test: {instance.test_name}"
        )
    elif instance.is_completed:
        AuditLog.objects.create(
            hospital=instance.hospital,
            staff=instance.completed_by,
            patient=instance.visit.patient,
            action='COMPLETE_LAB',
            details=f"Uploaded results for: {instance.test_name}"
        )

@receiver(post_save, sender=Payment)
def audit_payment_recorded(sender, instance, created, **kwargs):
    if instance.status == 'COMPLETED':
        AuditLog.objects.create(
            hospital=instance.hospital,
            staff=instance.recorded_by,
            patient=instance.invoice.visit.patient,
            action='RECORD_PAYMENT',
            details=f"Completed {instance.get_method_display_status()} payment of KES {instance.amount} (Ref: {instance.mpesa_receipt_number or instance.claim_or_member_number or 'N/A'})"
        )