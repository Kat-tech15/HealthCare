from django.urls import path
from . import views

urlpatterns = [
    path('checkout/', views.CheckoutQueueView.as_view(), name='checkout_queue'),
    path('invoices/', views.AllInvoicesView.as_view(), name='all_invoices'),
    path('checkout/<uuid:invoice_id>/', views.CheckoutDetailView.as_view(), name='checkout_detail'),
]