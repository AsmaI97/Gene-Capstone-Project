"""
File: pdf_render.py
Purpose: Render doctor report payload into PDF bytes with correct Arabic shaping.
Uses fpdf2 + uharfbuzz (set_text_shaping) and bundled Noto Sans Arabic.
Content mirrors the frontend report preview (medications, labs, insights, recommendations).
"""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

_FONT_DIR = Path(__file__).resolve().parent / "fonts"
_NOTO_AR = _FONT_DIR / "NotoSansArabic-Regular.ttf"


class PDFRenderService:
    def render(self, payload) -> bytes:
        data = payload.model_dump()
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=14)
        pdf.set_margins(12, 12, 12)
        pdf.add_page()

        if not _NOTO_AR.exists():
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(
                0,
                8,
                "Missing font: backend/app/services/model4_doc_report/fonts/NotoSansArabic-Regular.ttf",
            )
            return bytes(pdf.output())

        pdf.add_font("NotoArabic", "", str(_NOTO_AR))
        pdf.set_font("NotoArabic", size=11)
        pdf.set_text_shaping(True)

        w = pdf.w - pdf.l_margin - pdf.r_margin

        pdf.set_font("NotoArabic", size=18)
        pdf.multi_cell(w, 10, "تقرير زيارة الطبيب", align="R")
        pdf.ln(2)

        patient = data.get("patient") or {}
        pdf.set_font("NotoArabic", size=10)
        meta = (
            f"تاريخ التقرير: {patient.get('generated_at') or '—'} · "
            f"المريض: {patient.get('name') or '—'} · "
            f"العمر: {patient.get('age') or '—'} · "
            f"الجنس: {patient.get('gender') or '—'}"
        )
        pdf.multi_cell(w, 6, meta, align="R")
        pdf.ln(5)

        self._section_title(pdf, w, "💊 الأدوية", "MEDICATIONS")
        meds = data.get("medications") or []
        pdf.set_font("NotoArabic", size=10)
        if meds:
            for m in meds:
                name = m.get("name_ar") or m.get("name_en") or "—"
                dose = str(m.get("dosage") or "—")
                freq = str(m.get("frequency") or "—")
                status = "نشط" if m.get("is_active") else "متوقف"
                line = f"الدواء: {name}  |  الجرعة: {dose}  |  التكرار: {freq}  |  الحالة: {status}"
                pdf.multi_cell(w, 6, line, align="R")
                pdf.ln(1)
        else:
            pdf.multi_cell(w, 7, "لا توجد أدوية", align="R")

        pdf.ln(4)
        self._section_title(pdf, w, "🔬 آخر التحاليل", "RECENT LABS")
        labs = data.get("recent_labs") or []
        pdf.set_font("NotoArabic", size=10)
        if labs:
            for lab in labs:
                cnt = lab.get("abnormal_count") or 0
                res = f"غير طبيعي ({cnt})" if cnt else "طبيعي"
                line = (
                    f"التاريخ: {lab.get('date') or '—'}  |  "
                    f"الفحص: {lab.get('test_type') or '—'}  |  "
                    f"المختبر: {lab.get('lab_name') or '—'}  |  "
                    f"النتائج: {res}"
                )
                pdf.multi_cell(w, 6, line, align="R")
                pdf.ln(1)
        else:
            pdf.multi_cell(w, 7, "لا توجد تحاليل", align="R")

        pdf.ln(4)
        self._section_title(pdf, w, "✨ رؤى جين AI", "AI INSIGHTS")
        insights = data.get("insights") or []
        pdf.set_font("NotoArabic", size=10)
        if insights:
            for i in insights:
                t = (i.get("text_ar") or "").strip()
                if t:
                    pdf.multi_cell(w, 6, f"• {t}", align="R")
                    pdf.ln(1)
        else:
            pdf.multi_cell(w, 7, "لا توجد رؤى متاحة", align="R")

        recs = data.get("recommendations") or []
        if recs:
            pdf.ln(3)
            self._section_title(pdf, w, "📋 التوصيات", "RECOMMENDATIONS")
            pdf.set_font("NotoArabic", size=10)
            for rec in recs:
                line = rec if isinstance(rec, str) else str(rec)
                pdf.multi_cell(w, 6, f"• {line}", align="R")
                pdf.ln(1)

        return bytes(pdf.output())

    def _section_title(self, pdf: FPDF, w: float, ar: str, en: str) -> None:
        pdf.set_font("NotoArabic", size=12)
        pdf.multi_cell(w, 8, f"{ar}  ({en})", align="R")
        pdf.ln(1)
