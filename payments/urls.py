from django.urls import path
from . import views

urlpatterns = [
    path('stk-push/<uuid:invoice_id>/', views.InitiateSTKPushView.as_view(), name='trigger_consultation_payment'),
    path('insurance-sha/<uuid:invoice_id>/', views.RecordInsuranceOrSHAPaymentView.as_view(), name='record_insurance_sha'),
    # Public Safaricom Daraja webhooks (CSRF-exempt)
    path('webhooks/mpesa-stk/', views.MpesaSTKCallbackView.as_view(), name='mpesa_stk_callback'),
    path('webhook/mpesa-c2b/', views.MpesaC2BConfirmationView.as_view(), name='mpesa_c2b_confirmation'),

]