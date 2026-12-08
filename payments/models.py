from django.db import models
import uuid
from accounts.models import Hospital, User
from billing.models import  Invoice

class Payment(models.Model):
    METHOD_CHOICES = [
        ('MPESA_STK', 'M-Pesa STK Push'),
        ('MPESA_C2B', 'M-Pesa Paybill/Till'),
        ('SHA', 'SHA(Social Health Authority)'),
        ('INSURANCE', 'Private Insurance'),
        ('CASH', 'Cash'),
    ]
    STATUS_CHOICES = [
        ('PENDING', 'Awaiting Confirmation'),
        ('COMPLETED', 'Completed'),
        ('FAILED', 'Failed / Cancelled'),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name='payments')
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='payments')
    method = models.CharField(max_length=30, choices=METHOD_CHOICES)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='PENDING')

    # M-pesa Tracking Fields
    phone_number = models.CharField(max_length=20, blank=True)
    chechout_request_id = models.CharField(max_length=100, blank=True, db_index=True) # From STK Push
    mpesa_receipt_number = models.CharField(max_length=50, blank=True, db_index=True) # e.g., QWE89RT123

    # SHA / Insurance claim refrence
    clain_or_member_number = models.CharField(max_length=100, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
