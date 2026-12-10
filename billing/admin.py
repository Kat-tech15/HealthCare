from django.contrib import admin
from .models import ServiceCatalog, Invoice, BillItem

admin.site.register(ServiceCatalog)
admin.site.register(Invoice)
admin.site.register(BillItem)
