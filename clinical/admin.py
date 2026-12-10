from django.contrib import admin
from .models import Patient, Prescription, LabOrder, Visit

admin.site.register(Patient)
admin.site.register(Prescription)
admin.site.register(LabOrder)
admin.site.register(Visit)
