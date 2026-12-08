from django.urls import path
from . import views

urlpatterns = [
    path('logs/', views.HospitalAuditLogView.as_view(), name='hospital_audit_logs'),
]