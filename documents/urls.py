from django.urls import path
from . import views

urlpatterns = [
    path('receipt/<uuid:invoice_id>/', views.DownloadInvoiceReceiptPDFView.as_view(), name='download_receipt_view'),
    path('discharge/<uuid:invoice_id>/', views.DownloadDischargeSummaryPDFView.as_view(), name='download_discharge_pdf'),
]