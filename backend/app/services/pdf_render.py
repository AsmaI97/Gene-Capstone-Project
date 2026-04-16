from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML


class PDFRenderService:
    def __init__(self):
        templates_path = Path(__file__).resolve().parent.parent / "templates"
        self.env = Environment(
            loader=FileSystemLoader(str(templates_path)),
            autoescape=select_autoescape(["html", "xml"]),
        )

    def render(self, payload) -> bytes:
        template = self.env.get_template("doctor_report.html")
        html = template.render(**payload.model_dump())
        return HTML(string=html).write_pdf()