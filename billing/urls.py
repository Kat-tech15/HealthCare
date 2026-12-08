from django.urls import path
from . import views

urlpatterns = [
    path('checkout/', views.CheckoutQueueView.as_view(), name='checkout_queue'),
    path('checkout/<uuid:invoice_id>/', views.CheckoutDetailView.as_view(), name='checkout_detail'),
    path('serives/add/', views.AddHospitalServiceView.as_view(), name='add_hospital_service'),
]