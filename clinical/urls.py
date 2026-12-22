from django.urls import path
from . import views

urlpatterns = [
    path('reception/', views.ReceptionDashboardView.as_view(), name='reception_dashboard'),
    path('reception/check-in/', views.ReceptionCheckInView.as_view(), name='reception_checkin'),
    path('all-visits/', views.ActiveVisitsView.as_view(), name='active_visits_list'),
    path('api/awaiting-payments/', views.VisitPaymentStatusAPIView.as_view(), name="api_awaiting_payments"),
    path('triage/', views.TriageQueueView.as_view(), name='triage_queue'),
    path('triage/<uuid:visit_id>/save/', views.TriageQueueView.as_view(), name='triage_save'),
    path('doctor-queue/', views.DoctorQueueView.as_view(), name='doctor_queue'),
    path('doctor/consult/<uuid:visit_id>/', views.DoctorConsultationView.as_view(), name='doctor_consult'),
    path('lab-queue/', views.LabQueueView.as_view(), name='lab_queue'),
    path('lab/visit/<uuid:visit_id>/submit/', views.LabBatchUpdateView.as_view(), name='lab_visit_submit'),
    path('lab/update/<int:order_id>/', views.LabTechUpdateView.as_view(), name='lab_update'),
    path('pharmacy-queue/', views.PharmacyQueueView.as_view(), name='pharmacy_queue'),
    path('prescription/<int:rx_id>/edit/', views.PrescriptionUpdateView.as_view(), name='prescription_edit'),
    path('pharmacy/<uuid:visit_id>/dispense/', views.PharmacyQueueView.as_view(), name='pharmacy_dispense'), 
     
]