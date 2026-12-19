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