from django.urls import path
from . import views

urlpatterns = [
    path('receipt/<uuid:invoice_id>/', views.DownloadInvoiceReceiptPDFView.as_view(), name='download_receipt_pdf'),
    path('discharge/<uuid:visit_id>/', views.DowloadDischargeSummaryPDFView.as_view(), name='download_discharge_pdf'),
]