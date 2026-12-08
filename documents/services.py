from django.template.loader import render_to_string
from django.http import HttpResponse
from weasyprint import HTML

def render_pdf_response(template_name: str, context: dict, filename: str) -> HttpResponse:
    """Renders a Django HTML template directly into a downloadable/printable PDF."""
    html_string = render_to_string(template_name, context)
    pdf_bytes = HTML(string=html_string).write_pdf()

    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response