from django.shortcuts import render, redirect, get_object_or_404
from django.views import View
from django.contrib import messages
from django.utils import timezone
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q, Prefetch, F
from accounts.permissions import HospitalRoleRequiredMixin
from accounts.services import normalize_kenyan_phone
from billing.models import Invoice, BillItem, ServiceCatalog
from .models import Patient, Visit, LabOrder, Prescription
from accounts.models import User
from django.http import JsonResponse
from django.core.paginator import Paginator
from decimal import Decimal 
from django.urls import reverse
from audits.services import log_patient_access


class ReceptionDashboardView(HospitalRoleRequiredMixin, View):
    """Shows patient search bar, new check-in form, and today's active hospital visits."""
    allowed_roles = ['RECEPTIONIST', 'DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request):
        hospital = request.user.hospital
        query = request.GET.get('q', '').strip()
        search_results = []

        if query:
            # Global patient search by phone, National ID, Patient No, or Name
            search_results = Patient.objects.filter(
                Q(phone__icontains=query) |
                Q(national_id__icontains=query) |
                Q(patient_number__icontains=query) |
                Q(full_name__icontains=query) 
            )[:15]

        all_active_visits = (
            Visit.objects.filter(hospital=hospital)
            .exclude(status='COMPLETED')
            .select_related('patient', 'invoice', 'assigned_nurse', 'assigned_doctor')
            .order_by('-created_at')
        )

        # Fetch active nurses and doctors for assignment dropdowns
        nurses = User.objects.filter(hospital=hospital, role='NURSE', is_active=True)

        return render(request, 'clinical/reception_dashboard.html', {
            'query': query,
            'search_results': search_results,
            'total_active_count': all_active_visits.count(),
            'active_visits': all_active_visits[:8],
            'nurses': nurses,
        })

class ActiveVisitsView(HospitalRoleRequiredMixin, View):
    """Allows the Receptionist, Doctor, or Hospital Admin to view all active visits"""
    allowed_roles = ['RECEPTIONIST', 'DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request): 
        hospital=request.user.hospital
        query = request.GET.get('q', '').strip()
        status_filter = request.GET.get('status', '').strip()

        visits_qs = (
            Visit.objects.filter(hospital=hospital)
            .exclude(status='COMPLETED')
            .select_related('patient', 'invoice', 'assigned_nurse', 'assigned_doctor')
            .order_by('-created_at')
        )

        if query:
            visits_qs = visits_qs.filter(
                Q(patient__full_name__icontains=query) |
                Q(patient__patient_number__icontains=query) |
                Q(patient__phone__icontains=query) 
            )
        
        if status_filter:
            visits_qs = visits_qs.filter(status=status_filter)

        paginator = Paginator(visits_qs, 15) # 15 patients per page
        page_obj = paginator.get_page(request.GET.get('page'))

        # Exclude COMPLETED from filter dropdown choices
        active_status_choices = [
            choice for choice in Visit.STATUS_CHOICES if choice[0] != 'COMPLETED'
        ]
        return render(request, 'clinical/active_visits.html', {
            'page_obj': page_obj,
            'total_count': paginator.count,
            'query': query,
            'status_filter': status_filter,
            'status_choices': active_status_choices,
        })

class ReceptionCheckInView(HospitalRoleRequiredMixin, View):
    """
    Receptionist searches for an existing patient (by Phone, National ID, or Patient No)
    or registers a new one, creates a visit, and opens an invoice.
    """

    allowed_roles = ['RECEPTIONIST', 'DOCTOR', 'HOSPITAL_ADMIN']

    @transaction.atomic
    def post(self, request):
        hospital = request.user.hospital
        patient_id = request.POST.get('patient_id')
        phone = normalize_kenyan_phone(request.POST.get('phone', ''))
        national_id = request.POST.get('national_id') or None
        full_name = request.POST.get('full_name')
        gender = request.POST.get('gender', 'o')
        sha_number =  request.POST.get('sha_number')

        #1. Get or create global patient profile
        patient = None
        if patient_id:
            patient = Patient.objects.filter(id=patient_id).first()
        elif national_id:
            existing_by_id = Patient.objects.filter(national_id=national_id).first()
            if existing_by_id:
                messages.error(
                    request,
                    f"National ID {national_id} is already registered to {existing_by_id.full_name}. Select them from search instead."
                )
                return redirect('reception_dashboard')

        if not patient and phone and full_name:
            patient = Patient.objects.filter(phone=phone, full_name__iexact=full_name.strip()).first()

        if not patient:
            patient = Patient.objects.create(
                full_name=full_name.strip(),
                phone=phone,
                national_id=national_id,
                gender=gender,
                sha_number=sha_number
            )

        #2. Set initial status based on hospital's upfront payment rule
        initial_status = 'AWAITING_PAYMENT' if hospital.require_upfront_consultation else 'TRIAGE'
        nurse_id = request.POST.get('assigned_nurse_id') or None

        visit = Visit.objects.create(
            hospital=hospital,
            patient=patient,
            assigned_nurse_id=nurse_id,
            status=initial_status,
            chief_complaint=request.POST.get('chief_complaint', '')
        )

        #3. create master Invoice & add Consultation Fee if configured
        invoice = Invoice.objects.create(visit=visit, hospital=hospital)
        consult_service = ServiceCatalog.objects.filter(
            hospital=hospital, category='CONSULTATION', is_active=True
        ).first()

        if consult_service:
            BillItem.objects.create(
                invoice=invoice,
                category='CONSULTATION',
                description=consult_service.name,
                amount=consult_service.price
            )

        messages.success(request, f"Checked in {patient.full_name} ({patient.patient_number})")
        return redirect('reception_dashboard')

class VisitPaymentStatusAPIView(HospitalRoleRequiredMixin, View):
    """Lightweight JSON check used by Reception to detect M-Pesa calLback unlocks."""
    allowed_roles = ['RECEPTIONIST', 'DOCTOR', 'HOSPITAL_ADMIN', 'CASHIER']

    def get(self, request):
        awaiting_ids = list(
            Visit.objects.filter(
                hospital=request.user.hospital,
                status='AWAITING_PAYMENT'
            ).values_list('id', flat=True)
        )
        return JsonResponse({
            'awaiting_count': len(awaiting_ids),
            'awaiting_ids': [str(v_id) for v_id in awaiting_ids],
        })

class TriageQueueView(HospitalRoleRequiredMixin, View):
    """Nurse records vitals (BP, Temp, Weight, Pulse) and sends patient to Doctor."""
    allowed_roles = ['NURSE', 'DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request):
        today = timezone.localdate()
        base_qs = Visit.objects.filter(hospital=request.user.hospital)

        queue = base_qs.filter(status__in=['TRIAGE', 'AWAITING_PAYMENT'])
        if request.user.role == 'NURSE':
            queue = queue.filter(Q(assigned_nurse=request.user) | Q(assigned_nurse__isnull=True))

        forwarded_visits = base_qs.filter(
            updated_at__date=today,
        ).exclude(status__in=['TRIAGE', 'AWAITING_PAYMENT'])
        if request.user.role == 'NURSE':
            forwarded_visits = forwarded_visits.filter(assigned_nurse=request.user)

        doctors = User.objects.filter(hospital=request.user.hospital, role='DOCTOR', is_active=True)

        return render(request, 'clinical/triage_queue.html', {
            'queue': queue.select_related('patient', 'assigned_nurse', 'assigned_doctor').order_by('created_at'),
            'forwarded_visits': forwarded_visits.select_related('patient', 'assigned_doctor').order_by('-updated_at'),
            'doctors': doctors,
        })

    def post(self, request, visit_id):
        visit = get_object_or_404(Visit, id=visit_id, hospital=request.user.hospital)

        if visit.status not in ('TRIAGE', 'DOCTOR'):
            messages.error(request, "Vitals can only be edited while the patient is in Triage or waiting for the Doctor.")
            return redirect('triage_queue')

        was_forwarded = visit.status == 'DOCTOR'
        visit.triage_vitals = {
            'bp': request.POST.get('bp', '').strip(),
            'temp': request.POST.get('temp', '').strip(),
            'weight': request.POST.get('weight', '').strip(),
            'pulse': request.POST.get('pulse', '').strip(),
        }

        if not visit.assigned_nurse and request.user.role == 'NURSE':
            visit.assigned_nurse = request.user

        # Allow nurse to assign/confirm the doctor after taking vitals
        doctor_id = request.POST.get('assigned_doctor_id') or None
        if doctor_id:
            visit.assigned_doctor_id = doctor_id

        visit.status = 'DOCTOR'
        visit.save()

        if was_forwarded:
            messages.success(request, f"Updated vitals for {visit.patient.full_name}.")
        else:
            messages.success(request, f"Vitals for {visit.patient.full_name} saved and sent to Doctor.")
        return redirect('triage_queue')
 

class DoctorQueueView(HospitalRoleRequiredMixin, View):
    """Shows patients waiting for consultation + patients returning from Lab with results."""
    allowed_roles = ['DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request):
        qs = Visit.objects.filter(hospital=request.user.hospital, status='DOCTOR')
        if request.user.role == 'DOCTOR':
            qs = qs.filter(Q(assigned_doctor=request.user) | Q(assigned_doctor__isnull=True))

        lab_services = ServiceCatalog.objects.filter(
            hospital=request.user.hospital, category='LAB', is_active=True
        )
        return render(request, 'clinical/doctor_queue.html', {
            'queue': qs.select_related('patient', 'invoice', 'assigned_doctor').order_by('updated_at'),
            'lab_services': lab_services,
        })

class DoctorConsultationView(HospitalRoleRequiredMixin, View):
    """Doctor views patient history, records diagnosis, and routes to Lab, Pharmacy, or Checkout."""
    allowed_roles = ['DOCTOR']

    def get(self, request, visit_id):
        visit = get_object_or_404(Visit, id=visit_id, hospital=request.user.hospital)

        if visit.hospital.require_upfront_consultation and not visit.invoice.is_consultation_paid:
            raise PermissionDenied("Consultation fee has not been paid yet.")

        local_history = Visit.objects.filter(
            patient=visit.patient, hospital=request.user.hospital
        ).exclude(id=visit.id).order_by('-created_at')

        shared_external_history = Visit.objects.filter(
            patient=visit.patient, consent_granted_to_other_hospitals=True
        ).exclude(hospital=request.user.hospital).order_by('-created_at')

        lab_services = ServiceCatalog.objects.filter(
            hospital=request.user.hospital, category='LAB', is_active=True
        ).order_by('name')

        pharmacy_items = ServiceCatalog.objects.filter(
            hospital=request.user.hospital, category='PHARMACY', is_active=True
        ).order_by('name')

        return render(request, 'clinical/doctor_consult.html', {
            'visit': visit,
            'local_history': local_history,
            'shared_external_history': shared_external_history,
            'lab_services': lab_services,
            'pharmacy_items': pharmacy_items,
        })

    @transaction.atomic
    def post(self, request, visit_id):
        visit = get_object_or_404(Visit, id=visit_id, hospital=request.user.hospital)
        action = request.POST.get('action')

        lab_service_ids = request.POST.getlist('lab_service_ids')

        # 1. Server-side validation for Lab routing
        if action == 'SEND_TO_LAB' and not lab_service_ids:
            messages.error(request, "Please select at least one lab test before sending the patient to the Lab.")
            return redirect('doctor_consult', visit_id=visit.id)

        visit.assigned_doctor = request.user
        visit.doctor_notes = request.POST.get('doctor_notes', '')
        visit.final_diagnosis = request.POST.get('final_diagnosis', '')

        # 2. Create multiple Lab Orders (only when sending to Lab)
        if action == 'SEND_TO_LAB':
            selected_services = ServiceCatalog.objects.filter(
                id__in=lab_service_ids,
                hospital=request.user.hospital,
                category='LAB',
                is_active=True,
            )
            for service in selected_services:
                LabOrder.objects.create(
                    visit=visit,
                    hospital=request.user.hospital,
                    ordered_by=request.user,
                    test_name=service.name,
                )
                BillItem.objects.create(
                    invoice=visit.invoice,
                    category='LAB',
                    description=f"Lab: {service.name}",
                    amount=service.price,
                )
            visit.status = 'LAB'

        # 3. Create Prescription(s) ONLY when sending to Pharmacy
        elif action == 'SEND_TO_PHARMACY':
            med_ids = request.POST.getlist('pharmacy_service_id[]')
            custom_names = request.POST.getlist('custom_medication_name[]')
            dosages = request.POST.getlist('dosage_instructions[]')
            quantities = request.POST.getlist('quantity[]')
            external_flags = request.POST.getlist('is_external[]')

            created_any = False
            has_inhouse_rx = False

            for i in range(max(len(med_ids), len(custom_names))):
                svc_id = (med_ids[i] if i < len(med_ids) else '').strip()
                custom_name = (custom_names[i] if i < len(custom_names) else '').strip()
                dosage = (dosages[i] if i < len(dosages) else '').strip()
                qty = int((quantities[i] if i < len(quantities) else '') or 1)
                is_ext = (external_flags[i] if i < len(external_flags) else '0') == '1'

                if svc_id == 'CUSTOM':
                    svc_id = ''
                    is_ext = True

                if not svc_id and not custom_name:
                    continue

                catalog_item = None
                med_label = custom_name

                if svc_id:
                    catalog_item = get_object_or_404(
                        ServiceCatalog, id=svc_id, hospital=request.user.hospital, category='PHARMACY'
                    )
                    med_label = catalog_item.name
                    if catalog_item.stock_quantity <= 0:
                        is_ext = True  # Automatically flag out-of-stock drugs as external purchase

                Prescription.objects.create(
                    visit=visit,
                    hospital=request.user.hospital,
                    prescribed_by=request.user,
                    catalog_item=catalog_item,
                    medication_name=med_label,
                    dosage_instructions=dosage,
                    quantity=qty,
                    is_external_purchase=is_ext,
                )
                created_any = True
                if not is_ext:
                    has_inhouse_rx = True

            if not created_any and not visit.prescriptions.filter(is_dispensed=False, is_external_purchase=False).exists():
                messages.error(request, "Select at least one medication or enter an external prescription.")
                return redirect('doctor_consult', visit_id=visit.id)

            # Route to Pharmacy only if there are in-house drugs to dispense; otherwise go straight to Checkout
            visit.status = 'PHARMACY' if has_inhouse_rx else 'CHECKOUT'

        # 4. Direct Admission or Checkout
        elif action == 'ADMITTED':
            visit.status = 'ADMITTED'
        else:
            visit.status = 'CHECKOUT'

        visit.save()
        messages.success(request, f"Visit updated and routed to {visit.get_status_display()}.")
        return redirect('doctor_queue')



class LabTechUpdateView(HospitalRoleRequiredMixin, View):
    """Lab Technician sees ONLY pending lab orders—never doctor notes or billing."""
    allowed_roles = ['LAB_TECH']

    @transaction.atomic
    def post(self, request, order_id):
        lab_order = get_object_or_404(
            LabOrder, id=order_id, hospital=request.user.hospital, is_completed=False
        )
        notes = request.POST.get('result_notes', '').strip()
        if not notes:
            messages.error(request, "Please enter laboratory findings before submiting.")
            return redirect('lab_queue')

        lab_order.result_notes = notes
        lab_order.is_completed = True
        lab_order.completed_by = request.user
        lab_order.completed_at = timezone.now()
        lab_order.save()

        visit = lab_order.visit
        if not visit.lab_orders.filter(is_completed=False).exists():
            visit.status = 'DOCTOR'
            visit.save()

        messages.success(request, f"Results uploaded for {lab_order.test_name}. Patient routed back to Doctor.")
        return redirect('lab_queue')


class LabQueueView(HospitalRoleRequiredMixin, View):
    """Groups pending lab tests by patient visit—no access to doctor notes or billing."""
    allowed_roles = ['LAB_TECH', 'DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request):
        pending_orders_qs = (
            LabOrder.objects.filter(is_completed=False)
            .select_related('ordered_by')
            .order_by('created_at')
        )
        visits_with_labs = (
            Visit.objects.filter(
                hospital=request.user.hospital,
                lab_orders__is_completed=False,
            )
            .distinct()
            .select_related('patient', 'assigned_doctor')
            .prefetch_related(
                Prefetch('lab_orders', queryset=pending_orders_qs, to_attr='pending_lab_orders')
            )
            .order_by('updated_at')
        )
        return render(request, 'clinical/lab_queue.html', {
            'visits_with_labs': visits_with_labs,
        })


class LabBatchUpdateView(HospitalRoleRequiredMixin, View):
    """Submits findings for all pending lab tests on a visit at once and returns patient to Doctor."""
    allowed_roles = ['LAB_TECH', 'DOCTOR', 'HOSPITAL_ADMIN']

    @transaction.atomic
    def post(self, request, visit_id):
        visit = get_object_or_404(Visit, id=visit_id, hospital=request.user.hospital)
        pending_orders = visit.lab_orders.filter(is_completed=False)

        if not pending_orders.exists():
            messages.info(request, "No pending lab orders found for this patient.")
            return redirect('lab_queue')

        now = timezone.now()
        for order in pending_orders:
            notes = request.POST.get(f'result_notes_{order.id}', '').strip()
            if not notes:
                messages.error(request, f"Please enter findings for {order.test_name} before submitting.")
                return redirect('lab_queue')

            order.result_notes = notes
            order.is_completed = True
            order.completed_by = request.user
            order.completed_at = now
            order.save()

        visit.status = 'DOCTOR'
        visit.save(update_fields=['status', 'updated_at'])

        messages.success(request, f"All lab results for {visit.patient.full_name} uploaded. Patient returned to Doctor.")
        return redirect('lab_queue')


class PharmacyQueueView(HospitalRoleRequiredMixin, View):
    """Pharmacist dispenses prescribed drugs, deducts stock, adds cost to Invoice, and routes to Doctor or Checkout."""
    allowed_roles = ['PHARMACIST', 'DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request):
        pending_rx_qs = (
            Prescription.objects.filter(is_dispensed=False, is_external_purchase=False)
            .select_related('catalog_item')
            .order_by('created_at')
        )
        queue = (
            Visit.objects.filter(hospital=request.user.hospital, status='PHARMACY')
            .select_related('patient', 'invoice', 'assigned_doctor')
            .prefetch_related(Prefetch('prescriptions', queryset=pending_rx_qs, to_attr='pending_prescriptions'))
            .order_by('updated_at')
        )
        pharmacy_items = ServiceCatalog.objects.filter(
            hospital=request.user.hospital,
            category='PHARMACY',
            is_active=True,
        ).order_by('name')

        return render(request, 'clinical/pharmacy_queue.html', {'queue': queue, 'pharmacy_items': pharmacy_items })

    @transaction.atomic
    def post(self, request, visit_id):
        visit = get_object_or_404(Visit, id=visit_id, hospital=request.user.hospital)
        pending_rx_qs = visit.prescriptions.filter(
            is_dispensed=False, is_external_purchase=False
        ).select_related('catalog_item')

        if not pending_rx_qs.exists():
            messages.info(request, "No undispensed in-house prescriptions found for this visit.")
            return redirect('pharmacy_queue')

        # 1. Verify & deduct stock atomically when dispensing
        for rx in pending_rx_qs:
            if rx.catalog_item:
                if rx.catalog_item.stock_quantity < rx.quantity:
                    messages.error(
                        request,
                        f"Insufficient stock for {rx.medication_name} "
                        f"(Available: {rx.catalog_item.stock_quantity}, Needed: {rx.quantity})."
                    )
                    return redirect('pharmacy_queue')

                ServiceCatalog.objects.filter(id=rx.catalog_item.id).update(
                    stock_quantity=F('stock_quantity') - rx.quantity
                )

        med_cost = Decimal(str(request.POST.get('medication_total_cost') or '0'))
        next_step = request.POST.get('next_step', 'CHECKOUT')

        # 2. Build itemized description of newly dispensed medication for the invoice
        med_summary = ", ".join(f"{rx.medication_name} (x{rx.quantity})" for rx in pending_rx_qs)

        pending_rx_qs.update(
            is_dispensed=True,
            dispensed_by=request.user,
        )

        # 3. Append this dispensing round to the same master Invoice
        if med_cost > 0:
            BillItem.objects.create(
                invoice=visit.invoice,
                category='PHARMACY',
                description=f"Pharmacy: {med_summary}",
                amount=med_cost,
            )

        if next_step == 'RETURN_TO_DOCTOR':
            visit.status = 'DOCTOR'
            msg = f"Dispensed medication for {visit.patient.full_name} and returned patient to Doctor."
        else:
            visit.status = 'CHECKOUT'
            msg = f"Dispensed medication for {visit.patient.full_name} and forwarded to Checkout."

        visit.save(update_fields=['status', 'updated_at'])
        messages.success(request, msg)
        return redirect('pharmacy_queue')

class PrescriptionUpdateView(HospitalRoleRequiredMixin, View):
    """Allows Doctors and Pharmacists to edit an undispensed prescription and keeps PHARMACY <-> CHECKOUT routing in sync."""
    allowed_roles = ['DOCTOR', 'PHARMACIST']

    @transaction.atomic
    def post(self, request, rx_id):
        rx = get_object_or_404(
            Prescription.objects.select_related('visit__patient', 'catalog_item'),
            id=rx_id,
            hospital=request.user.hospital,
        )
        visit = rx.visit
        fallback_url = (
            reverse('pharmacy_queue')
            if request.user.role == 'PHARMACIST'
            else reverse('doctor_consult', kwargs={'visit_id': visit.id})
        )

        if rx.is_dispensed:
            messages.success(request, "Dispensed prescriptions cannot be edited since stock and billing are already recorded.")
            return redirect(fallback_url)

        svc_id = request.POST.get('pharmacy_service_id', '').strip()
        custom_name = request.POST.get('custom_medication_name', '').strip()
        dosage = request.POST.get('dosage_instructions', '').strip()
        is_ext = request.POST.get('is_external_purchase', '') == 'on'
        reason = request.POST.get('edit_reason', '').strip()

        try:
            qty = int(request.POST.get('quantity') or 1)
            if qty <= 0:
                raise ValueError
        except ValueError:
            messages.error(request, "Quantity must be a positive whole number.")
            return redirect(fallback_url)

        old_label = f"{rx.medication_name} (x{rx.quantity}, {rx.dosage_instructions})"

        if svc_id == 'CUSTOM' or not svc_id:
            if not custom_name:
                messages.error(request, "Enter a medication name for an external/custom prescription")
                return redirect(fallback_url)
            rx.catalog_item = None
            rx.medication_name = custom_name
            rx.is_external_purchase = True
        else:
            catalog_item = get_object_or_404(
                ServiceCatalog,
                id=svc_id,
                hospital=request.user.hospital,
                category='PHARMACY',
            )
            rx.catalog_item = catalog_item
            rx.medication_name = catalog_item.name
            rx.is_external_purchase = is_ext or catalog_item.stock_quantity <= 0
        
        rx.dosage_instructions = dosage
        rx.quantity = qty
        rx.save()

        reason_note = f" Reason: {reason}" if reason else ""
        log_patient_access(
            request,
            patient=visit.patient, action='PRESCRIBE_MED', 
            details=(
                f"Edited prescription from '{old_label}' to "
                f"'{rx.medication_name} (x{rx.quantity}, {rx.dosage_instructions}),.{reason_note}"
            ),
        )

        has_remaining_inhouse = visit.prescriptions.filter(
            is_dispensed=False,
            is_external_purchase=False,
        ).exists()

        if visit.status == 'PHARMACY' and not has_remaining_inhouse:
            visit.status = 'CHECKOUT'
            visit.save(update_fields['status', 'updated_at'])
            messages.success(
                request,
                f"Updated '{rx.medication_name}' as an outside-pharmacy purchase."
                f"No in-house items remain, so {visit.patient.full_name} was not routed to checkout.",
            )
            return redirect(fallback_url)

        if visit.status == 'CHECKOUT' and has_remaining_inhouse:
            visit.status = 'PHARMACY'
            visit.save(update_fields['status', 'updated_at'])
            messages.success(
                request,
                f"Updated '{rx.medication_name}' as an in-house medication. "
                f"{visit.patient.full_name} was routed back to Pharmacy for dispensing.",
            )
            return redirect(fallback_url)

        messages.success(request, f"Updated prescription to '{rx.medication_name}'.")
        return redirect(fallback_url)


