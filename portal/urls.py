from django.urls import path
from . import views

urlpatterns = [
    path('dashboard/', views.PatientDashboardView.as_view(), name='patient_portal_dashboard'),
    path('receipt/<uuid:invoice_id>/', views.PatientDownloadReceiptView.as_view(), name='patient_download_receipt'),
    path('discharge/<uuid:visit_id>/', views.PatientDownloadDischargeView.as_view(), name='patient_download_discharge'),
    path('consent/toggle/<uuid:visit_id>/', views.ToggleCrossHospitalConsentView.as_view(), name='toggle_cross_hospital_consent'),
    path('logout/', views.PatientLogoutView.as_view(), name='patient_logout'),
]