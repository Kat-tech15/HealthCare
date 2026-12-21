from django.db import models
import uuid
from decimal import Decimal
from django.db.models import Sum
from accounts.models import Hospital
from clinical.models import Visit

class ServiceCatalog(models.Model):
    """Hospital-specific price list managed by each Hospital Admin."""
    CATEGORY_CHOICES = [
        ('CONSULTATION', 'Consultation'),
        ('LAB', 'Laboratory Test'),
        ('PHARMACY', 'Medication/Pharmacy'),
        ('PROCEDURE', 'Procedure'),
    ]
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name='services')
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    name = models.CharField(max_length=255) # e.g., "General Consultation", "Full Hemogram"
    price = models.DecimalField(max_digits=10, decimal_places=2)
    stock_quantity = models.PositiveIntegerField(default=0, help_text='available units for Pharmacy items')
    reorder_level = models.PositiveIntegerField(default=10, help_text='Low-stock alert threshold')
    is_active = models.BooleanField(default=False)

    @property
    def is_in_stock(self) -> bool:
        if self.category != 'PHARMACY':
            return True
        return self.stock_quantity > 0

    def __str__(self):
        return f"{self.name} - KES {self.price} ({self.hospital.name})"


class Invoice(models.Model):
    """Master running bill for a single hospital visit."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice_number = models.CharField(max_length=30, unique=True, blank=True)
    visit = models.OneToOneField(Visit, on_delete=models.CASCADE, related_name='invoice')
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name='invoices')
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.invoice_number:
            # Used as AccountRefrence when patient pays via paybill manually
            short_id = str(uuid.uuid4().int)[:6]
            self.invoice_number = f"INV-{short_id}"
        super().save(*args, **kwargs)

    @property
    def total_charges(self):
        return self.items.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    @property
    def total_paid(self):
        return self.payments.filter(status='COMPLETED').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    @property
    def balance_due(self):
        return max(self.total_charges - self.total_paid, Decimal('0.00'))

    @property
    def is_consultation_paid(self):
        consult_total = self.items.filter(category='CONSULTATION').aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        return self.total_paid >= consult_total

class BillItem(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='items')
    category = models.CharField(max_length=30, choices=ServiceCatalog.CATEGORY_CHOICES)
    description = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)