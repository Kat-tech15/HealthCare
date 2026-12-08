from django.shortcuts import render, redirect, get_object_or_404
from django.views import View
from django.contrib import messages
from django.utils import timezone
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from accounts.permissions import HospitalRoleRequiredMixin
from accounts.services import normalize_kenyan_phone
from billing.models import Invoice, BillItem, ServiceCatalog
from .models import Patient, Visit, LabOrder, Prescription

class ReceptionDashboardView(HospitalRoleRequiredMixin, View):
    """Shows patient search bar, new check-in form, and today's active hospital visits."""
    allowed_roles = ['RECEPTIONIST', 'HOSPITAL_ADMIN']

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

        active_visits = (
            Visit.objects.filter(hospital=hospital)
            .exclude(status='COMPLETED')
            .select_related('patient', 'invoice')
            .order_by('-created_at')
        )

        return render(request, 'clinical/reception_dashboard.html', {
            'query': query,
            'search_results': search_results,
            'active_visits': active_visits,
        })


class ReceptionCheckView(HospitalRoleRequiredMixin, View):
    """
    Receptionist searches for an existing patient (by Phone, National ID, or Patient No)
    or registers a new one, creates a visit, and opens an invoice.
    """

    allowed_roles = ['RECEPTIONIST', 'HOSPITAL_ADMIN']

    @transaction.atomic
    def post(self, request):
        hospital = request.user.hospital
        phone = normalize_kenyan_phone(request.POST.get('phone', ''))
        national_id = request.POST.get('national_id') or None
        full_name = request.POST.get('full_name')
        gender = request.POST.get('gender', 'o')
        sha_number =  request.POST.get('sha_number')

        #1. Get or create global patient profile
        patient, created = Patient.objects.get_or_create(
            phone=phone,
            defaults={
                'full_name': full_name,
                'national_id': national_id,
                'gender': gender,
                'sha_number': sha_number,
            }
        )

        #2. Set initial status based on hospital's upfront payment rule
        initial_status = 'AWAITING_PAYMENT' if hospital.require_upfront_consultation else 'TRIAGE'
        visit = Visit.objects.create(
            hospital=hospital,
            patient=patient,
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
        if hospital.require_upfront_consultation:
            return redirect('triage_consultation_payment', invoice_id=invoice.id)
        return redirect('reception_dashboard')

class TriageQueueView(HospitalRoleRequiredMixin, View):
    """NIurse records vitals (BP, Temp, Weight) and sends patient to Doctor."""
    allowed_roles = ['NURSE', 'DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request):
        queue = (
            Visit.objects.filter(hospital=request.user.hospital, status='TRIAGE')
            .select_related('patient')
            .order_by('updated_at')
        )
        return render(request, 'clinical/triage_queue.html', {'queue': queue})

    def post(self, request, visit_id):
        visit = get_object_or_404(Visit, id=visit_id, hospital=request.user.hospital)
        Visit.triage_vitals = {
            'bp': request.POST.get('bp', ''),
            'temp': request.POST.get('temp', ''),
            'weight': request.POST.get('weight', ''),
            'pulse': request.POST.get('pulse', ''),
        }
        visit.status = 'DOCTOR'
        visit.save()
        messages.success(request, f"Vitals for {visit.patient.full_name} saved and sent to Doctor.")
        return redirect('triage_queue') 

class DoctorQueueView(HospitalRoleRequiredMixin, View):
    """Shows patients waiting for consultation + patients returning from Lab with results."""
    allowed_roles = ['DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request):
        queue = (
            Visit.objects.filter(hospital=request.user.hospital, status='DOCTOR')
            .select_related('patient', 'invoice')
            .order_by('updated_at')
        )
        lab_services = ServiceCatalog.objects.filter(
            hospital=request.user.hospital, category='LAB', is_active=True
        )
        return render(request, 'clinical/doctor_queue.html', {
            'queue': queue,
            'lab_services': lab_services,
        })

class DoctorConsultationView(HospitalRoleRequiredMixin, View):
    """Doctor views patient history, record diagnosis, and routed to Lab or Pharmacy."""

    allowed_roles = ['DOCTOR']

    def get(self, request, visit_id):
        visit = get_object_or_404(visit, id=visit_id, hospital=request.user.hospital)

        # Enforce upfront consultation gate
        if visit.hospital.require_upfront_consultation and not visit.invoice.is_consultation_paid:
            raise PermissionDenied("Consultation fee has not been paid yet.")

        # Past visit at THIS hospital + visit at OTHER hospistals where  patient granted consent
        local_history = visit.objects.filter(
            patient=visit.patient, hospital=request.user.hospital
        ).exclude(id=visit.id).order_by('-created_at')

        shared_external_history = Visit.objects.create(
            patient=visit.patient, consent_granted_to_other_hospitals=True
        ).exclude(hospital=request.user.hospital).order_by('-created_at')

    
        return render(request, 'clinical/doctor_consult.html', {
            'visit': visit,
            'local_history': local_history,
            'shared_external_history': shared_external_history,
        })

    @transaction.atomic
    def post(self, request, visit_id):
        visit = get_object_or_404(Visit, id=visit_id, hospital=request.user.hospital)
        action = request.POST.get('action') # 'SEND_TO_LAB', 'SEND_TO_PHARMACY', or 'COMPLETE'

        visit.assigned_doctor = request.user
        visit.doctor_notes = request.POST.get('doctor_notes', '')
        visit.final_diagnosis = request.POST.get('final_diagnosis', '')

        # Add Lab Order & automatically append cost to patient's open Invoice
        lab_service_id = request.POST.get('lab_service_id')
        if lab_service_id:
            lab_service = get_object_or_404(ServiceCatalog, id=lab_service_id, hospital=request.user.hospital)
            LabOrder.objects.create(
                visit=visit,
                hospital=request.user.hospital,
                ordered_by=request.user,
                test_number=lab_service.name
            )
            BillItem.objects.create(
                invoice=visit.invoice,
                category='LAB',
                description=f"Lab: {lab_service.name}",
                amount=lab_service.price
            )

            # Add Prescription if provided
            med_name = request.POST.get('medication_name')
            if med_name:
                Prescription.objects.create(
                    visit=visit,
                    hospital=request.user.hospital,
                    prescribed_by=request.user,
                    medication_name=med_name,
                    dosage_instructions=request.POST.get('dosage_instructions', ''),
                    quantity=int(request.POST.get('quantity',1))
                    )

            # Route patient to the next department
            status_map = {
                'SEND_TO_LAB': 'LAB',
                'SEND_TO_PHARMACY': 'PHARMACY',
                'ADMITTED': 'ADMITTED',
                'COMPLETE': 'CHECKOUT,'
            }
            visit.status = status_map.get(action, 'CHECKOUT')
            visit.save()

            messages.success(request, f"Visit updated and routed to {visit.get_status_display()}.")
            return redirect('doctor_queue')

class LabTechUpdateView(HospitalRoleRequiredMixin, View):
    """Lab Technician sees ONLY pending lab orders-never doctor noted or billing."""
    allowed_roles = ['LAB_TECH']

    @transaction.atomic
    def post(self, request, order_id):
        lab_order = get_object_or_404(
            LabOrder, id=order_id, hospital=request.user.hospital, is_completed=False
        )
        lab_order.result_notes = request.POST.get('result_notes', '')
        lab_order.is_completed = True
        lab_order.comleted_by = request.user
        lab_order.completed_at = timezone.now()
        lab_order.save()

        # If all Lab orders for this visit are finished, route patient back to the doctor
        visit = lab_order.visit
        if not visit.lab_orders.filter(is_completed=False).exists():
            visit.status='DOCTOR'
            visit.save()

        messages.success(request, f"Results uploaded for {lab_order.test_name}. Patient routed back to Doctor.") 
        return redirect('lab_queue')

class LabQueueView(HospitalRoleRequiredMixin, View):
    """Shows pending lab tests only-no access to doctor notes or billing."""
    allowed_roles = ['LAB_TECH', 'DOCTOR', 'HOSPITAL_ADMIN']

    def get(self, request):
        pending_orders = (
            LabOrder.objects.filter(hospital=request.user.hospital, is_completed=False)
            .select_related('visit__patient', 'ordered_by')
            .order_by('created_at')
        )
        return render(request, 'clinical/lab_queue.html', {'pending_orders': pending_orders})

class PharmacyQueueView(HospitalRoleRequiredMixin, View):
    """Pharmacists dispenses prescribed drugs, adds drug cost to Invoice, and routed to checkout."""
    allowed_roles = ['PHARMACIST', 'HOSPITAL_ADMIN']

    def get(self, request):
        queue = (
            Visit.objects.filter(hospital=request.user.hospital, status='PHARMACY')
            .select_related('patient', 'invoice')
            .prefetch_related('prescriptions')
            .order_by('updated_at')
        ) 
        return render(request, 'clinical/pharmacy_queue.html', {'queue': queue})

        @transactio.atomic
        def post(self, request,visit_id):
            visit = get_object_or_404(Visit, id=visit_id, hospital=request.user.hospital)
            med_total = request.POST.get('medication_total_cost')

            # Mark prescription dispensed
            visit.prescriptions.filter(is_dispensed=False).update(
                is_dispensed=True, dispensed_by=request.user
            )

            # Append pharmacy total to the patient's open invoice
            if med_total and float(med_total) > 0:
                BillItem.objects.create(
                    invoice=visit.invoice,
                    category='PHARMACY',
                    description="Pharmacy Medications Dispensed",
                    amount=med_total
                )

            visit.status = 'CHECKOUT'
            visit.save()
            messages.success(request, f"Medications dispensed for {visit.patient.full_name}. Sent to Checkout.")
            return redirect('pharmacy_queue')
