"""
File: pdf_render.py
Purpose: Render doctor report payload data into PDF bytes.
Used by: `services/model4_doc_report/doc_report_service.py`.
"""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF


class PDFRenderService:
    def __init__(self):
        self.font_path = self._resolve_font_path()
        self._font_registered = False

    def render(self, payload) -> bytes:
        data = payload.model_dump()
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=12)
        pdf.add_page()

        self._set_font(pdf, size=17)
        pdf.cell(0, 10, "Doctor Visit Report / تقرير زيارة الطبيب", new_x="LMARGIN", new_y="NEXT")

        self._set_font(pdf, size=11)
        patient = data.get("patient", {})
        meta_line = (
            f"Patient: {patient.get('name', '—')} | "
            f"Age: {patient.get('age', '—')} | "
            f"Gender: {patient.get('gender', '—')} | "
            f"Generated: {patient.get('generated_at', '—')}"
        )
        self._write(pdf, meta_line, line_height=7)
        pdf.ln(1)

        self._section(pdf, "1) Active Conditions / الحالات النشطة")
        conditions = data.get("conditions") or []
        if conditions:
            for c in conditions:
                self._write(pdf, f"- {c.get('name', '—')} ({c.get('status', 'active')})")
        else:
            self._write(pdf, "- No active conditions recorded")

        self._section(pdf, "2) Current Medications / الأدوية الحالية")
        meds = data.get("medications") or []
        if meds:
            for m in meds:
                med_line = (
                    f"- {m.get('name_ar') or m.get('name_en') or '—'} | "
                    f"Dose: {m.get('dosage') or '—'} | "
                    f"Freq: {m.get('frequency') or '—'}"
                )
                self._write(pdf, med_line)
        else:
            self._write(pdf, "- No active medications")

        self._section(pdf, "3) Recent Labs (abnormal flags) / نتائج المختبر")
        labs = data.get("recent_labs") or []
        if labs:
            for lab in labs:
                header = (
                    f"- {lab.get('date') or '—'} | {lab.get('test_type') or '—'} | "
                    f"{lab.get('lab_name') or '—'} | abnormal: {lab.get('abnormal_count', 0)}"
                )
                self._write(pdf, header)
                for r in (lab.get("results") or [])[:10]:
                    row = (
                        f"  * {r.get('parameter_name') or '—'}: "
                        f"{r.get('value') or '—'} {r.get('unit') or ''} ({r.get('status') or '—'})"
                    )
                    self._write(pdf, row, line_height=5)
        else:
            self._write(pdf, "- No recent lab records")

        self._section(pdf, "4) Family History / التاريخ العائلي")
        family = data.get("family_history") or []
        if family:
            for f in family:
                line = (
                    f"- {f.get('relationship') or '—'}: {f.get('condition_name') or '—'} "
                    f"(onset age: {f.get('age_of_onset') or '—'}, status: {f.get('status') or '—'})"
                )
                self._write(pdf, line)
        else:
            self._write(pdf, "- No family history entries")

        self._section(pdf, "5) Flagged Concerns / المخاوف المعلّمة")
        insights = data.get("insights") or []
        if insights:
            for i in insights:
                self._write(pdf, f"- [{i.get('severity') or 'info'}] {i.get('text_ar') or ''}")
        else:
            self._write(pdf, "- No flagged concerns")

        self._section(pdf, "6) Recommendations / توصيات")
        for rec in (data.get("recommendations") or []):
            self._write(pdf, f"- {rec}")

        raw = pdf.output()
        return bytes(raw)

    def _resolve_font_path(self) -> str | None:
        candidates = [
            Path("C:/Windows/Fonts/arial.ttf"),
            Path("C:/Windows/Fonts/tahoma.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/Library/Fonts/Arial Unicode.ttf"),
        ]
        for path in candidates:
            if path.exists():
                return str(path)
        return None

    def _set_font(self, pdf: FPDF, size: int = 11) -> None:
        if self.font_path:
            if not self._font_registered:
                pdf.add_font("ReportFont", "", self.font_path)
                self._font_registered = True
            pdf.set_font("ReportFont", size=size)
        else:
            pdf.set_font("Helvetica", size=size)

    def _section(self, pdf: FPDF, title: str) -> None:
        pdf.ln(2)
        self._set_font(pdf, size=13)
        self._write(pdf, title, line_height=7)
        self._set_font(pdf, size=11)

    def _write(self, pdf: FPDF, text: str, line_height: int = 6) -> None:
        width = max(pdf.w - pdf.l_margin - pdf.r_margin, 80)
        pdf.multi_cell(width, line_height, text)
