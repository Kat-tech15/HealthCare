import io
from django.template.loader import render_to_string
from django.http import HttpResponse
from xhtml2pdf import pisa

def render_pdf_response(template_name: str, context: dict, filename: str) -> HttpResponse:
    """Renders a Django HTML template directly into a downloadable/printable PDF."""
    html_string = render_to_string(template_name, context)
    result = io.BytesIO()
    pdf = pisa.CreatePDF(io.BytesIO(html_string.encode('utf-8')), dest=result)

    if pdf.err:
        return HttpResponse("Error generating PDF document.", status=500)

    response = HttpResponse(result.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response

def build_receipt_pdf(invoice) -> HttpResponse:
    """Shared PDF builder for both Cashier/Receptionist and Patient Portal receipts."""
    context = {
        'hospital': invoice.hospital,
        'patient': invoice.visit.patient,
        'visit': invoice.visit,
        'invoice': invoice,
        'items': invoice.items.all().order_by('created_at'),
        'payments': invoice.payments.filter(status='COMPLETED').order_by('completed_at'),
    }
    return render_pdf_response(
        template_name='documents/official_receipt.html',
        context=context,
        filename=f"{invoice.invoice_number}_Receipt.pdf",
    )

def build_discharge_summary_pdf(visit) -> HttpResponse:
    """Shared PDF builder for both Doctor and Patient Portal discharge summaries."""
    context = {
        'hospital': visit.hospital,
        'patient': visit.patient,
        'visit': visit,
        'lab_orders': visit.lab_orders.filter(is_completed=True),
        'prescriptions': visit.prescriptions.all(),
    }
    return render_pdf_response(
        template_name='documents/discharge_summary.html',
        context=context,
        filename=f"Discharge_Summary_{visit.patient.patient_number}_{visit.created_at:%Y%m%d}.pdf",
    )
