from django.db import models
import uuid
from django.utils import timezone
from accounts.models import Hospital,User

class Patient(models.Model):
    """Global patient profile maintained across all visits and hospitals."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient_number = models.CharField(max_length=25, unique=True, blank=True)
    full_name = models.CharField(max_length=255)
    national_id = models.CharField(max_length=15, unique=True, null=True, blank=True)
    phone = models.CharField(max_length=20, db_index=True) # Normalized +254...
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, choices=[('M', 'Male'), ('F', 'Female'), ('O', 'Other')])
    sha_number = models.CharField(max_length=50, blank=True)
    blood_group = models.CharField(max_length=5, blank=True)
    allergies = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.patient_number:
            # Generate a readable unique ID like PAT-2026-834920
            year = timezone.now().year
            rand_digits = str(uuid.uuid4().int)[:5]
            self.patient_number = f"PAt-{year}-{rand_digits}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name} ({self.patient_number})"

class Visit(models.Model):
    """Tracks a single hospital visit and routes the patient across departments."""
    STATUS_CHOICES = [
        ('AWAITING_PAYMENT', 'Awaiting Upfront Consultation Fee'),
        ('TRIAGE', 'In Triage'),
        ('DOCTOR', 'Waiting for / With Doctor'),
        ('LAB', 'Referred to Lab'),
        ('PHARMACY', 'At Pharmacy'),
        ('ADMITTED', 'Admitted to Word'),
        ('CHECKOUT', 'Ready for Final Checkout'),
        ('COMPLETED', 'Completed & Discharged')
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="visits")
    patient  = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="visits")
    assigned_nurse = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='nurse_visits')
    assigned_doctor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='doctor_visits')
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='TRIAGE')

    # clinical Data (Protected by role in Views)
    chief_complaint = models.TextField(blank=True)
    triage_vitals = models.JSONField(default=dict, blank=True) # e.g., {"bp": "120/80", "temp": "36.8", "weight":"70"}
    doctor_notes = models.TextField(blank=True)
    final_diagnosis = models.TextField(blank=True)

    # Cross-Hospital Privacy Gate
    consent_granted_to_other_hospitals = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.patient.full_name} - {self.hospital.name} ({self.get_status_display()})"


class LabOrder(models.Model):
    """Lab requests ordered by a doctor and updated by a lab technician."""
    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name='lab_orders')
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE)
    assigned_lab_tech = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_lab_orders')
    ordered_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='ordered_labs')
    test_name = models.CharField(max_length=255)
    result_notes = models.TextField(blank=True)
    is_completed = models.BooleanField(default=False)
    completed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='completed_labs')
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)


class Prescription(models.Model):
    """Medications prescribed by a doctor and dispensed by a pharmacist."""
    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, related_name='prescriptions')
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE)
    prescribed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='prescribed_meds')
    catalog_item = models.ForeignKey('billing.ServiceCatalog', on_delete=models.SET_NULL, null=True, blank=True, related_name='prescriptions')
    medication_name = models.CharField(max_length=255)
    dosage_instructions = models.CharField(max_length=255) # e.g., "1 tab twice daily for 5 days"
    quantity = models.PositiveBigIntegerField(default=1)
    is_external_purchase = models.BooleanField(default=False, help_text='True when the drug is out of stock and prescribed for outside pharmacy purchase')
    is_dispensed = models.BooleanField(default=False)
    dispensed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='dispensed_meds')
    created_at = models.DateTimeField(auto_now_add=True)