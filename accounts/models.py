from django.db import models
import uuid
import random
from datetime import timedelta
from django.contrib.auth.models import AbstractUser, UserManager
from django.utils import timezone

class CustomUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fileds):
        extra_fileds.setdefault('role', 'SUPERUSER')
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return super().create_superuser(username, email=email, password=password, **extra_fields)

class Hospital(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=225)
    location = models.CharField(max_length=255)
    hospital_phone = models.CharField(max_length=15, null=True, blank=True)
    #workflow & payment settings
    paybill_or_till = models.CharField(max_length=50, blank=True)
    mpesa_consumer_key = models.CharField(max_length=255, blank=True)
    mpesa_consumer_secret = models.CharField(max_length=255, blank=True)
    mpesa_passkey = models.CharField(max_length=255, blank=True)
    require_upfront_consultation = models.BooleanField(default=True)

    is_active = models.BooleanField(default=True)
    created_at = models.DateField(auto_now_add=True)

    def __str__(self):
        return self.name

class User(AbstractUser):
    ROLE_CHOICES = [
        ('SUPERUSER', 'Platform Superuser'),
        ('HOSPITAL_ADMIN', 'Hospital Admin'),
        ('RECEPTIONIST', 'Receptionist'),
        ('NURSE', 'Nurse'),
        ('DOCTOR', 'Doctor'),
        ('LAB_TECH', 'Lab Technician'),
        ('PHARMACIST', 'Pharmacist'),
        ('CASHIER', 'Cashier'),
    ]
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, null=True, blank=True, related_name='staff')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='RECEPTIONIST')
    phone = models.CharField(max_length=15,blank=True)

    def __str__(self):
        hosp_name = self.hospital.name if self.hospital else "platform"
        return f"{self.username} ({self.get_role_display()} - {hosp_name})"

class OTPverification(models.Model):
    """Handles 6-digit SMS OTP codes for secure login & record access conset"""
    phone = models.CharField(max_length=15, db_index=True)
    code = models.CharField(max_length=6)
    purpose = models.CharField(max_length=30,
                               choices=[('PATIENT_LOGIN', 'Patient Portal Login'), ('RECORD_CONSET', 'Cross Hospital Access')], default="PATIENT_LOGIN")
    is_verified = models.BooleanField(default=False)
    attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField()

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f"{random.randint(100000, 999999)}"
        if not self.expires_at:
            self.expires_at = timezone.now() + timedelta(minutes=3)
        super .save(*args, **kwargs)

    @property
    def is_expired(self):
        return timezone.now() > self.expires_at