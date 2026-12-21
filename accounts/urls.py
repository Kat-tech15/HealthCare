from django.urls import path
from django.contrib.auth.views import LogoutView
from . import views

urlpatterns = [
    path('platform/dashboard/', views.PlatformOwnerDashboardView.as_view(), name='platform_owner_dashboard'),
    path('platform/hospital/<uuid:hospital_id>/toggle/', views.ToggleHospitalStatusView.as_view(), name='toggle_hospital_status'),
    path('staff/login/', views.StaffLoginView.as_view(), name='staff_login'),
    path('staff/logout/', views.StaffLogoutView.as_view(next_page='staff_login'), name='staff_logout'),
    path('hospital-admin/staff/', views.HospitalAdminRegisterStaffView.as_view(), name='register_hospital_staff'),
    path('hospital-admin/staff/all', views.HospitalStaffListView.as_view(), name='hospital_staff_list'),
    path('hospital-admin/dashboard/', views.HospitalAdminDashboardView.as_view(), name='hospital_admin_dashboard'),
    path('hospital-admin/services/', views.HospitalServiceListView.as_view(), name='hospital_services_list'),
    path('hospital-admin/services/<int:service_id>/edit/', views.HospitalServiceUpdateView.as_view(), name='hospital_service_edit'),
    path('hospital-admin/services/<int:service_id>/delete/', views.HospitalServiceDeleteView.as_view(), name='hospital_service_delete'),
    path('hospital-admin/services/add/', views.AddHospitalServiceView.as_view(), name='add_hospital_service'),
    path('hospital-admin/services/<int:service_id>/restock/', views.RestockPharmacyItemView.as_view(), name='hospital_service_restock'),
    path('hospital-admin/stock/', views.HospitalPharmacyStockView.as_view(), name='hospital_pharmacy_stock'),
    path('hospital-admin/staff/<int:staff_id>/toggle/', views.ToggleStaffActiveStatusView.as_view(), name='toggle_staff_status'),
    path('patient/login/', views.PatientRequestOTPView.as_view(), name='patient_login'),
    path('patient/verify-otp/', views.PatientVerifyOTPView.as_view(), name='patient_verify_otp'),
]