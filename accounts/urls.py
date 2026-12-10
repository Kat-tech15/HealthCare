from django.urls import path
from django.contrib.auth.views import LogoutView
from . import views

urlpatterns = [
    path('staff/login/', views.StaffLoginView.as_view(), name='staff_login'),
    path('staff/logout/', views.StaffLogoutView.as_view(next_page='staff_login'), name='staff_logout'),
    path('hospital-admin/staff/', views.HospitalAdminRegisterStaffView.as_view(), name='register_hospital_staff'),
    path('hospital-admin/dashboard/', views.HospitalAdminDashboardView.as_view(), name='hospital_admin_dashboard'),
    path('hospital-admin/staff/<int:staff_id>/toggle/', views.ToggleStaffActiveStatusView.as_view(), name='toggle_staff_status'),
    path('patient/login/', views.PatientRequestOTPView.as_view(), name='patient_login'),
    path('patient/verify-otp/', views.PatientVerifyOTPView.as_view(), name='patient_verify_otp'),
]