from django.urls import path
from . import views

urlpatterns = [
    path('logs/', views.HospitalAuditLogListView.as_view(), name='hospital_audit_logs'),
    path('logs/export/excel/', views.ExportAuditLogsExcelView.as_view(), name='export_audit_logs_excel'),
    path('logs/export/pdf', views.ExportAuditLogsPDFView.as_view(), name='export_audit_logs_pdf'),
]