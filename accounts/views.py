from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login
from django.contrib.auth.views import LoginView, LogoutView
from django.db.models import Sum, Count, F
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.contrib import messages
from django.views import View
from .models import User,OTPverification, Hospital
from .services import send_patient_otp, normalize_kenyan_phone
from .permissions import HospitalRoleRequiredMixin
from clinical.models import Patient, Visit
from payments.models import Payment
from billing.models import ServiceCatalog
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from decimal import Decimal, InvalidOperation

def get_role_redirect_url(user: User) -> str:
    """Routes each authenticated staff memeber straight to their department queue."""
    role_redirects = {
        'SUPERUSER': '/accounts/platform/dashboard/',
        'HOSPITAL_ADMIN': '/accounts/hospital-admin/dashboard/',
        'RECEPTIONIST': '/clinical/reception/',
        'NURSE': '/clinical/triage/',
        'DOCTOR': '/clinical/doctor-queue/',
        'LAB_TECH': '/clinical/lab-queue/',
        'PHARMACIST': '/clinical/pharmacy-queue/',
        'CASHIER': '/billing/checkout/',
    }
    return role_redirects.get(user.role, '/')

class SuperuserRequiredMixin:
    """Strictly locks the view to the Platform Superuser."""
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated or request.user.role != 'SUPERUSER':
            raise PermissionDenied("Platform Superuser access denied.")
        return super().dispatch(request, *args, **kwargs)

class PlatformOwnerDashboardView(SuperuserRequiredMixin, View):
    """Allows the Platform Superuser to onboard hospitals & assign Hospital Admins."""
    template_name = 'accounts/platform_owner_dashboard.html'

    def get(self, request):
        hospitals = Hospital.objects.prefetch_related('staff').order_by('-created_at')
        return render(request, self.template_name, {'hospitals': hospitals})

    @transaction.atomic
    def post(self, request):
        # 1. Create the Hospital
        hosp_name = request.POST.get('hospital_name', '').strip()
        location = request.POST.get('location', '').strip()
        raw_hosp_phone = request.POST.get('hospital_phone', '').strip()
        hosp_phone = normalize_kenyan_phone(raw_hosp_phone) or raw_hosp_phone
        paybill = request.POST.get('paybill_or_till', '').strip()
        upfront = request.POST.get('require_upfront') == 'on'
        is_active = request.POST.get('is_active') == 'on'

        # 2. Create its initial Hospital Admin
        admin_first = request.POST.get('admin_first_name', '').strip()
        admin_last = request.POST.get('admin_last_name', '').strip()
        admin_username = request.POST.get('admin_username', '').strip().lower()
        raw_admin_phone = request.POST.get('admin_phone', '').strip()
        admin_phone = normalize_kenyan_phone(raw_admin_phone) or raw_admin_phone
        admin_password = request.POST.get('admin_password', '')

        if len(admin_password) < 8:
            messages.error(request, "Password must be atleast 8 characters.")
            return redirect('platform_owner_dashboard')

        try:
            hospital = Hospital.objects.create(
                name=hosp_name,
                location=location,
                hospital_phone=hosp_phone,
                paybill_or_till=paybill,
                require_upfront_consultation=upfront,
                is_active=is_active
            )
            # Create the Hospital Admin account bound to this new hospital
            User.objects.create_user(
                username=admin_username,
                password=admin_password,
                first_name=admin_first,
                last_name=admin_last,
                phone=admin_phone,
                role='HOSPITAL_ADMIN',
                hospital=hospital,
                is_active=is_active
            )
            status_label = "Active" if is_active else "Suspended"
            messages.success(request, f"Onboarded {hospital.name} with Admin '{admin_username}'.")
        except IntegrityError:
            messages.error(request, f"Username '{admin_username}' is already taken.")

        return redirect('platform_owner_dashboard')
    
class ToggleHospitalStatusView(SuperuserRequiredMixin, View):
    """Lets Superuser to suspend or reactivate an entire hospital (e.g., for subscription billing)."""
    def post(self, request, hospital_id):
        hospital = get_object_or_404(Hospital, id=hospital_id)
        hospital.is_active = not hospital.is_active
        hospital.save()
        state = "activated" if hospital.is_active else "suspended"
        messages.success(request, f"{hospital.name} has been {state}.")
        return redirect('platform_owner_dashboard')
    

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

        if user.is_superuser and user.role != 'SUPERUSER':
            user.role = 'SUPERUSER'
            user.save(update_fields=['role'])
            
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
        all_staff = User.objects.filter(hospital=request.user.hospital).order_by('role', 'username')
        return render(request, self.template_name, {
            'role_choices': self.ALLOWED_STAFF_ROLES,
            'staff_list': all_staff[:8],
            'total_staff_count': all_staff.count(),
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

        # Unindented so these run whenever staff_member != request.user
        staff_member.is_active = not staff_member.is_active
        staff_member.save()

        state = "activated" if staff_member.is_active else "suspended"
        messages.success(request, f"Staff account {staff_member.username} has been {state}.")
        return redirect('register_hospital_staff')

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

        patient = Patient.objects.filter(phone=phone).order_by('created_at').first()
        request.session['authenticated_patient_id'] = str(patient.id)
        request.session.pop('otp_phone', None)
        messages.success(request, f"Welcome back, {patient.full_name}!")
        return redirect('patient_portal_dashboard')

class HospitalAdminDashboardView(HospitalRoleRequiredMixin, View):
    """Executive overview strictly scoped to the Hospital Admin's facility."""
    allowed_roles = ['HOSPITAL_ADMIN']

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
        all_services = ServiceCatalog.objects.filter(hospital=hospital).exclude(category='PHARMACY').order_by('category', 'name')
        pharmacy_stock = ServiceCatalog.objects.filter(hospital=hospital, category='PHARMACY')
        low_stock_count = pharmacy_stock.filter(stock_quantity__lte=F('reorder_level')).count()

        context = {
            'hospital': hospital,
            'today_patient_count': today_visits.count(),
            'active_queue_count': today_visits.exclude(status='COMPLETED').count(),
            'today_revenue': today_payments.aggregate(total=Sum('amount'))['total'] or 0,
            'revenue_by_method': revenue_by_method,
            'total_staff_count': User.objects.filter(hospital=hospital).count(),
            'services': all_services[:5],
            'total_services_count': all_services.count(),
            'total_stock_count': pharmacy_stock.count(),
            'low_stock_count': low_stock_count,
        }
        return render(request, 'accounts/hospital_admin_dashboard.html', context)

class HospitalStaffListView(HospitalRoleRequiredMixin, View):
    """Full paginated & filterabel Hospital Staff Directory for Hospital Admin."""
    allowed_roles = ['HOSPITAL_ADMIN']
    template_name = 'accounts/hospital_staff_list.html'

    def get(self, request):
        hospital = request.user.hospital
        query = request.GET.get('q', '').strip()
        role_filter = request.GET.get('role', '').strip()
        status_filter = request.GET.get('status', '').strip()

        staff_qs = User.objects.filter(hospital=hospital).order_by('role', 'username')

        if query:
            staff_qs = staff_qs.filter(
                Q(username__icontains=query) |
                Q(first_name__icontains=query) |
                Q(last_name__icontains=query) |
                Q(phone__icontains=query)|
                Q(email__icontains=query)
            )
        
        if role_filter:
            staff_qs = staff_qs.filter(role=role_filter)

        if status_filter == 'active':
            staff_qs = staff_qs.filter(is_active=True)
        elif status_filter == 'suspended':
            staff_qs = staff_qs.filter(is_active=False)

        paginator = Paginator(staff_qs, 15)
        page_obj = paginator.get_page(request.GET.get('page'))

        return render(request, self.template_name, {
            'hospital': hospital,
            'page_obj': page_obj,
            'total_count': paginator.count,
            'role_choices': HospitalAdminRegisterStaffView.ALLOWED_STAFF_ROLES,
            'query': query,
            'role_filter': role_filter,
            'status_filter': status_filter,
        })

class HospitalServiceListView(HospitalRoleRequiredMixin, View):
    """Display the full Hospital Service Catalog with category and serching filtering."""
    allowed_roles = ['HOSPITAL_ADMIN']
    template_name = 'accounts/hospital_services.html'

    def get(self, request):
        hospital = request.user.hospital
        category = request.GET.get('category', '').strip()
        query = request.GET.get('q', '').strip()

        services_qs = ServiceCatalog.objects.filter(hospital=hospital).exclude(category='PHARMACY').order_by('category', 'name')
        if category:
            services_qs = services_qs.filter(category=category)
        if query:
            services_qs = services_qs.filter(name__icontains=query)

        paginator = Paginator(services_qs, 15) # 15 services per page
        page_obj = paginator.get_page(request.GET.get('page'))

        return render(request, self.template_name, {
            'hospital': hospital,
            'page_obj': page_obj,
            'total_count': paginator.count,
            'selected_category': category,
            'query': query,
        })

class HospitalServiceUpdateView(HospitalRoleRequiredMixin, View):
    """Allows Hospital Admin to edit a service's name, category, price or active status."""
    allowed_roles = ['HOSPITAL_ADMIN']

    def post(self, request, service_id):
        service = get_object_or_404(ServiceCatalog, id=service_id, hospital=request.user.hospital)
        target_url = 'hospital_pharmacy_stock' if service.category == 'PHARMACY' else 'hospital_services_list'

        name =  request.POST.get('name', '').strip()
        category = request.POST.get('category', service.category).strip()
        raw_price = request.POST.get('price', '').strip()
        is_active = request.POST.get('is_active') == 'on'

        if not name:
            messages.error(request, "Service name cannot be empty.")
            return redirect(target_url)

        try:
            price = Decimal(raw_price)
            if price < 0:
                raise InvalidOperation
        except(InvalidOperation, ValueError):
            messages.error(request, "Please enter a valid positive price in KES.")
            return redirect(target_url)

        service.name = name
        service.category =category
        service.price = price
        service.is_active = is_active
        service.save()

        # Re-evaluate destination in case the category itself was chaged
        final_url = 'hospital_pharmacy_stock' if category == 'PHARMACY' else 'hospital_services_list'
        messages.success(request, f"Updated '{service.name}' (KEs {service.price}).")
        return redirect(final_url)

class HospitalServiceDeleteView(HospitalRoleRequiredMixin, View):
    """Allows Hospital Admin to delete a service from their facility's catalog."""
    allowed_roles = ['HOSPITAL_ADMIN']

    def post(self, request, service_id):
        service = get_object_or_404(ServiceCatalog, id=service_id, hospital=request.user.hospital)
        target_url = 'hospital_pharmacy_stock' if service.category == 'PHARMACY' else 'hospital_services_list'
        service_name = service.name
        service.delete()

        messages.success(request, f"Deleted '{service_name}' from your service catalog.")
        return redirect(target_url)

class AddHospitalServiceView(HospitalRoleRequiredMixin, View):
    """Allows Hospital Admin to add a new Consultation, Lab, Procedure or Pharmacy item."""
    allowed_roles = ['HOSPITAL_ADMIN', 'PHARMACIST']
    
    def post(self, request):
        if request.user.role == 'PHARMACIST':
            category = 'PHARMACY'
        else:
            category = request.POST.get('category', 'CONSULTATION').strip()
            
        name = request.POST.get('name', '').strip()
        price = Decimal(str(request.POST.get('price') or '0'))

        raw_stock = (
            request.POST.get('stock_quantity')
            or request.POST.get('quantity')
            or request.POST.get('added_quantity')
            or '0'
        )
        stock_qty = int(raw_stock) if category == 'PHARMACY' else 0

        ServiceCatalog.objects.create(
            hospital=request.user.hospital,
            category=category,
            name=name,
            price=price,
            stock_quantity=stock_qty,
            is_active=True,
        )

        if category == 'PHARMACY':
            messages.success(request, f"Added '{name}' ({stock_qty} units to Pharmacy stock.)")
            return redirect('hospital_pharmacy_stock')

        messages.success(request, f"Added: '{name}' to your servive catalog.")
        return redirect('hospital_admin_dashboard')

class HospitalPharmacyStockView(HospitalRoleRequiredMixin, View):
    """Dedicate Pharmacy Inventory & Stock Management page for Hospital Admin."""
    allowed_roles = ['HOSPITAL_ADMIN', 'DOCTOR', 'PHARMACIST']

    template_name = 'accounts/hospital_stock.html'

    def get(self, request):
        hospital = request.user.hospital
        query = request.GET.get('q', '').strip()
        stock_status = request.GET.get('status', '').strip()

        stock_qs = ServiceCatalog.objects.filter(
            hospital=hospital, category='PHARMACY'
        ).order_by('stock_quantity', 'name')

        if query:
            stock_qs = stock_qs.filter(name__icontains=query)

        if stock_status == 'out':
            stock_qs = stock_qs.filter(stock_quantity=0)
        elif stock_status == 'low':
            stock_qs = stock_qs.filter(stock_quantity__gt=0, stock_quantity__lte=F('reorder_level'))
        elif stock_status == 'in':
            stock_qs = stock_qs.filter(stock_quantity__gt=F('reorder_level'))

        paginator = Paginator(stock_qs, 15)
        page_obj = paginator.get_page(request.GET.get('page'))

        return render(request, self.template_name, {
            'hospital': hospital,
            'page_obj': page_obj,
            'total_count': paginator.count,
            'query': query,
            'stock_status': stock_status,
        })

class RestockPharmacyItemView(HospitalRoleRequiredMixin, View):
    """Allows Hospital Admin to replenish depleted pharmacy stock."""
    allowed_roles = ['HOSPITAL_ADMIN', 'PHARMACIST']

    def post(self, request, service_id):
        service = get_object_or_404(
            ServiceCatalog, id=service_id, hospital=request.user.hospital, category='PHARMACY'
        )
        try:
            added_qty = int(request.POST.get('added_quantity', 0))
            if added_qty <= 0:
                raise ValueError
        except ValueError:
            messages.error(request, "Enter a valid quantity greater than 0 to restock.")
            return redirect('hospital_pharmacy_stock')

        ServiceCatalog.objects.filter(id=service.id).update(
            stock_quantity=F('stock_quantity') + added_qty,
            is_active=True,
        )
        service.refresh_from_db()
        messages.success(request, f"Restocked '{service.name}' (+{added_qty} units). Current stock: {service.stock_quantity}")
        return redirect('hospital_pharmacy_stock')