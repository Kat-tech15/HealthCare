from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import Sum, Count
from django.db import IntegrityError
from django.utils import timezone
from django.contrib import messages
from django.views import View
from .models import User,OTPverification
from .services import send_patient_otp, normalize_kenyan_phone
from .permissions import HospitalRoleRequiredMixin
from clinical.models import Patient, Visit
from payments.models import Payment
from billing.models import ServiceCatalog


def get_role_redirect_url(user: User) -> str:
    """Routes each authenticated staff memeber straight to their department queue."""
    role_redirects = {
        'SUPERUSER': '/admin/',
        'HOSPITAL_ADMIN': '/accounts/hospital-admin/dashboard/',
        'RECEPTIONIST': '/clinical/reception/',
        'NURSE': '/clinical/triage/',
        'DOCTOR': '/clinical/doctor-queue/',
        'LAB_TECH': '/clinical/lab-queue/',
        'PHARMACIST': '/clinical/pharmacy-queue/',
        'CASHIER': '/billing/checkout/',
    }
    return role_redirects.get(user.role, '/')

class StaffLoginView(View):
    """Direct Username + Password login for hospital staff (no SMS OTP required)."""
    template_name = 'accounts/staff_login.html'

    def get(self, request):
        if request.user.is_authenticated:
            return redirect(get_role_redirect_url(request.user))
        return render(request, self.template_name)

    def post(self, request):
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        user = authenticate(request, username=username, password=password)
        if user is None:
            messages.error(request, "Invalid username or password.")
            return render(request, self.template_name)
        
        if not user.is_active:
            messages.error(request, "Your staff account has been suspended. Contact your Hospital Admin.")
            return render(request, self.template_name)

        if user.role != 'SUPERUSER' and (not user.hospital or not user.hospital.is_active):
            messages.error(request, "Your hospital account is inactive or unassigned.")
            return render(request, self.template_name)
        
        login(request, user)
        messages.success(request, f"Welcome back, {user.get_full_name() or user.username}")
        return redirect(get_role_redirect_url(user))

class StaffLogoutView(LogoutView):
    next_page = 'staff_login'

class HospitalAdminRegisterStaffView(HospitalRoleRequiredMixin, View):
    """Allows a Hospital Admin to register new staff accounts strictly under their own hospital."""
    allowed_roles = ['HOSPITAL_ADMIN']
    template_name = 'accounts/register_staff.html'

    ALLOWED_STAFF_ROLES = [
        ('RECEPTIONIST', 'Receptionist'),
        ('NURSE', 'Nurse'),
        ('DOCTOR', 'Doctor'),
        ('LAB_TECH', 'Lab Technician'),
        ('PHARMACIST', 'Pharmacist'),
        ('CASHIER', 'Cashier'),
        ('HOSPITAL_ADMIN', 'Co-Hospital Admin'),
    ]

    def get(self, request):
        staff_list = User.objects.filter(hospital=request.user.hospital).order_by('role', 'username')
        return render(request, self.template_name, {
            'role_choices': self.ALLOWED_STAFF_ROLES,
            'staff_list': staff_list,
        })

    def post(self, request):
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        phone = normalize_kenyan_phone(request.POST.get('phone', ''))
        role = request.POST.get('role', '')
        password = request.POST.get('password', '')

        valid_roles = {r[0] for r in self.ALLOWED_STAFF_ROLES}
        if role not in valid_roles:
            messages.error(request, "Invalid staff roles selected.")
            return redirect('register_hospital_staff')

        if len(password) < 8:
            messages.error(request, "Password must be at least 8 chatacters long.")
            return redirect('register_hospital_staff')

        try:
            new_staff = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                phone=phone,
                role=role,
                hospital=request.user.hospital,
                is_active=True
            )
            messages.success(
                request,
                f"Account created for {new_staff.get_full_name() or new_staff.username}"
            )                      
        except IntegrityError:
            messages.error(request, f"The username '{username}' is alredy taken. Choose another.")
        return redirect('register_hospital_staff') 

class ToggleStaffActiveStatusView(HospitalRoleRequiredMixin, View):
    """Lets a Hospital Admin suspend or reactivate a staff member in their hospital."""
    allowed_roles = ['HOSPITAL_ADMIN']

    def post(self, request, staff_id):
        staff_member = get_object_or_404(User, id=staff_id, hospital=request.user.hospital)
        if staff_member == request.user:
            messages.error(request, "You cannot suspend your own admin account.")
            return redirect('register_hospital_staff')

            staff_member.is_active = not staff_member.is_active
            staff_member.save()
            

class CreateHospitalStaffView(HospitalRoleRequiredMixin, View):
    """Allows a Hospital Admin to create staff accounts strictly for their hospital."""
    allowed_roles = ['HOSPITAL_ADMIN']

    def post(self, request):
        username    = request.POST.get('username'),
        role        =request.POST.get('role'),
        password = request.POST.get('password')

        # Prevent a Hospital Admin from creating Platform Superuser
        if role == 'SUPERUSER':
            messages.error(request, "Invalid role selection.")
            return redirect('hospital_staff_list')

        User.objects.create_user(
            username=username,
            password=password,
            role=role,
            hospital=request.user.hospital # Automatically Locked to admin's hospital
        ) 
        messages.success(request, f"Staff account {username} created.")
        return redirect('hospital_staff_list')

class PatientRequestOTPView(View):
    """Step 1 of patient Login: Enter Phone Number to receive SMS code."""
    template_name= 'accounts/patient_login.html'
    def get(self, request):
        if request.session.get('authenticated_patient_id'):
            return redirect('patient_portal_dashboard')
        return render(request, self.template_name)
    
    def post(self, request):
        phone = normalize_kenyan_phone(request.POST.get('phone', ''))
        if not Patient.objects.filter(phone=phone).exists():
            messages.error(request, "No patient record found with this phone number.")
            return redirect('patient_login')

        send_patient_otp(phone, purpose='PATIENT_LOGIN')
        request.session['otp_phone'] = phone
        return redirect('patient_verify_otp')

class PatientVerifyOTPView(View):
    """Step 2 Patient Login: Verify 6-digit code & start restricted session."""
    template_name='accounts/patient_verify_otp.html'

    def get(self, request):
        phone = request.session.get('otp_phone')
        if not phone:
            return redirect('patient_login')
        return render(request, self.template_name, {'phone': phone})
    
    def post(self, request):
        phone = request.session.get('otp_phone')
        code = request.POST.get('code', '').strip()

        if not phone:
            return redirect('patient_login')

        otp = OTPverification.objects.filter(
            phone=phone, purpose='PATIENT_LOGIN', is_verified=False
        ).last()

        if not otp or otp.is_expired or otp.attempts >= 3:
            request.session.pop('otp_phone', None)
            messages.error(request, "Code expired or too many attempts. Please request a new code.")
            return redirect('patient_login')

        if otp.code != code:
            otp.attempts += 1
            otp.save()
            messages.error(request, f"Incorrect code. {3 - otp.attempts} attempts left.")
            return render(request, self.template_name, {'phone': phone})

        otp.is_verified = True
        otp.save()

        patient = Patient.objects.get(phone=phone)
        request.session['authenticated_patient_id'] = str(patient.id)
        return redirect('patient_portal_dashboard')

class HospitalAdminDashboardView(HospitalRoleRequiredMixin, View):
    """Executive overview strictly scoped to the Hospital Admin's facility."""
    allowed_hosts = ['HOSPITAL_ADMIN']

    def get(self, request):
        hospital = request.user.hospital
        today = timezone.localdate()

        today_visits = Visit.objects.filter(hospital=hospital, created_at__date=today)
        today_payments = Payment.objects.filter(hospital=hospital, status='COMPLETED', completed_at__date=today)

        revenue_by_method = (
            today_payments.values('method')
            .annotate(total=Sum('amount'))
            .order_by('-total')
        )

        context = {
            'hospital': hospital,
            'today_patient_count': today_visits.count(),
            'active_queue_count': today_visits.exclude(status='COMPLETED').count(),
            'today_revenue': today_payments.aggregate(total=Sum('amount'))['total'] or 0,
            'revenue_by_method': revenue_by_method,
            'staff_members': User.objects.filter(hospital=hospital).order_by('role', 'username'),
            'services': ServiceCatalog.objects.filter(hospital=hospital).order_by('category', 'name'),
        }
        return render(request, 'accounts/hospital_admin_dashboard.html', context)