import csv
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views import View

from accounts.permissions import HospitalRoleRequiredMixin
from documents.services import render_pdf_response
from .models import AuditLog


def _get_filtered_logs(request):
    """Returns hospital-scoped audit logs filtered by search query, action, and date range."""
    hospital = request.user.hospital
    query = request.GET.get('q', '').strip()
    action_filter = request.GET.get('action', '').strip()
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()

    qs = (
        AuditLog.objects.filter(hospital=hospital)
        .select_related('staff', 'patient')
        .order_by('-timestamp')
    )

    if query:
        qs = qs.filter(
            Q(patient__full_name__icontains=query) |
            Q(patient__patient_number__icontains=query) |
            Q(staff__username__icontains=query) |
            Q(staff__first_name__icontains=query) |
            Q(staff__last_name__icontains=query) |
            Q(details__icontains=query)
        )

    if action_filter:
        qs = qs.filter(action=action_filter)

    if date_from:
        qs = qs.filter(timestamp__date__gte=date_from)

    if date_to:
        qs = qs.filter(timestamp__date__lte=date_to)

    filters = {
        'query': query,
        'action_filter': action_filter,
        'date_from': date_from,
        'date_to': date_to,
    }
    return qs, filters


class HospitalAuditLogListView(HospitalRoleRequiredMixin, View):
    """Paginated Security & Patient Access Audit Logs for Hospital Admin."""
    allowed_roles = ['HOSPITAL_ADMIN']
    template_name = 'audits/audit_list.html'

    def get(self, request):
        logs_qs, filters = _get_filtered_logs(request)
        paginator = Paginator(logs_qs, 20)  # 20 log entries per page
        page_obj = paginator.get_page(request.GET.get('page'))

        return render(request, self.template_name, {
            'hospital': request.user.hospital,
            'page_obj': page_obj,
            'total_count': paginator.count,
            'action_choices': AuditLog.ACTION_CHOICES,
            **filters,
        })


class ExportAuditLogsExcelView(HospitalRoleRequiredMixin, View):
    """Exports filtered audit logs as an Excel-compatible CSV file (UTF-8 BOM)."""
    allowed_roles = ['HOSPITAL_ADMIN']

    def get(self, request):
        logs_qs, _ = _get_filtered_logs(request)
        hospital = request.user.hospital
        today_str = timezone.localdate().strftime('%Y%m%d')

        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{hospital.name}_Audit_Logs_{today_str}.csv"'
        response.write('\ufeff')  # UTF-8 BOM so Excel opens columns cleanly

        writer = csv.writer(response)
        writer.writerow([
            'Timestamp',
            'Staff / Actor',
            'Role',
            'Patient Name',
            'Patient ID',
            'Action',
            'Details',
            'IP Address',
        ])

        for log in logs_qs:
            actor = (log.staff.get_full_name() or log.staff.username) if log.staff else 'Patient / System'
            role = log.staff.get_role_display() if log.staff else 'PATIENT'
            patient_name = log.patient.full_name if log.patient else '-'
            patient_no = log.patient.patient_number if log.patient else '-'

            writer.writerow([
                timezone.localtime(log.timestamp).strftime('%Y-%m-%d %H:%M:%S'),
                actor,
                role,
                patient_name,
                patient_no,
                log.get_action_display(),
                log.details,
                log.ip_address or '-',
            ])

        return response


class ExportAuditLogsPDFView(HospitalRoleRequiredMixin, View):
    """Exports filtered audit logs as a printable A4 landscape PDF report."""
    allowed_roles = ['HOSPITAL_ADMIN']

    def get(self, request):
        logs_qs, filters = _get_filtered_logs(request)
        hospital = request.user.hospital
        today_str = timezone.localdate().strftime('%Y%m%d')

        context = {
            'hospital': hospital,
            'logs': logs_qs[:500],
            'total_count': logs_qs.count(),
            'generated_by': request.user,
            **filters,
        }
        return render_pdf_response(
            template_name='documents/audit_logs_pdf.html',
            context=context,
            filename=f"{hospital.name}_Audit_Logs_{today_str}.pdf",
        )
