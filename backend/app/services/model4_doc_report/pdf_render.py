"""
File: pdf_render.py
Purpose: Render doctor report payload into PDF bytes with correct Arabic shaping.
Uses fpdf2 + uharfbuzz (set_text_shaping) and bundled Noto Sans Arabic.
Layout: titled sections, bordered tables, spacing — mirrors report content order.
"""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

_FONT_DIR = Path(__file__).resolve().parent / "fonts"
_NOTO_AR = _FONT_DIR / "NotoSansArabic-Regular.ttf"


def _clip(s: str, max_len: int = 42) -> str:
    s = (s or "").strip() or "—"
    return s if len(s) <= max_len else s[: max_len - 1] + "…"


class PDFRenderService:
    def render(self, payload) -> bytes:
        data = payload.model_dump()
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=16)
        pdf.set_margins(14, 14, 14)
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

        # ── Title ─────────────────────────────────────────────────────
        pdf.set_font("NotoArabic", size=20)
        pdf.multi_cell(w, 11, "تقرير زيارة الطبيب", align="R")
        pdf.set_draw_color(200, 210, 225)
        pdf.set_line_width(0.4)
        y = pdf.get_y()
        pdf.line(pdf.l_margin, y + 2, pdf.w - pdf.r_margin, y + 2)
        pdf.ln(6)

        # ── Patient meta (boxed) ─────────────────────────────────────
        patient = data.get("patient") or {}
        meta_lines = [
            f"تاريخ التقرير: {patient.get('generated_at') or '—'}",
            f"المريض: {patient.get('name') or '—'}",
            f"العمر: {patient.get('age') or '—'}    الجنس: {patient.get('gender') or '—'}",
        ]
        self._meta_box(pdf, w, meta_lines)
        pdf.ln(8)

        # ── Medications ──────────────────────────────────────────────
        self._section_header(pdf, w, "الأدوية", "MEDICATIONS")
        meds = data.get("medications") or []
        if meds:
            col_w = [w * 0.30, w * 0.22, w * 0.22, w * 0.26]
            headers = ["الدواء", "الجرعة", "التكرار", "الحالة"]
            self._table_row(pdf, col_w, headers, h=9, header=True)
            pdf.set_font("NotoArabic", size=9)
            for m in meds:
                name = _clip(str(m.get("name_ar") or m.get("name_en") or "—"), 36)
                dose = _clip(str(m.get("dosage") or "—"), 14)
                freq = _clip(str(m.get("frequency") or "—"), 14)
                status = "نشط" if m.get("is_active") else "متوقف"
                self._table_row(pdf, col_w, [name, dose, freq, status], h=8, header=False)
        else:
            pdf.set_font("NotoArabic", size=10)
            pdf.multi_cell(w, 7, "لا توجد أدوية مسجّلة.", align="R")

        pdf.ln(6)

        # ── Labs ─────────────────────────────────────────────────────
        self._section_header(pdf, w, "آخر التحاليل", "RECENT LABS")
        labs = data.get("recent_labs") or []
        if labs:
            col_w = [w * 0.20, w * 0.28, w * 0.28, w * 0.24]
            headers = ["التاريخ", "نوع الفحص", "المختبر", "النتائج"]
            self._table_row(pdf, col_w, headers, h=9, header=True)
            pdf.set_font("NotoArabic", size=9)
            for lab in labs:
                cnt = lab.get("abnormal_count") or 0
                res = f"غير طبيعي ({cnt})" if cnt else "طبيعي"
                row = [
                    _clip(str(lab.get("date") or "—"), 12),
                    _clip(str(lab.get("test_type") or "—"), 28),
                    _clip(str(lab.get("lab_name") or "—"), 28),
                    res,
                ]
                self._table_row(pdf, col_w, row, h=8, header=False)
        else:
            pdf.set_font("NotoArabic", size=10)
            pdf.multi_cell(w, 7, "لا توجد تحاليل مسجّلة.", align="R")

        pdf.ln(6)

        # ── Insights ─────────────────────────────────────────────────
        self._section_header(pdf, w, "رؤى جين AI", "AI INSIGHTS")
        insights = data.get("insights") or []
        pdf.set_font("NotoArabic", size=10)
        if insights:
            n = 1
            for i in insights:
                t = (i.get("text_ar") or "").strip()
                if not t:
                    continue
                pdf.set_fill_color(248, 252, 255)
                pdf.set_draw_color(210, 225, 240)
                pdf.set_x(pdf.l_margin)
                block = f"{n}.  {t}"
                pdf.multi_cell(w, 6, block, align="R", border=1, fill=True)
                pdf.ln(2)
                n += 1
        else:
            pdf.multi_cell(w, 7, "لا توجد رؤى متاحة.", align="R")

        # ── Recommendations ──────────────────────────────────────────
        recs = data.get("recommendations") or []
        if recs:
            pdf.ln(4)
            self._section_header(pdf, w, "التوصيات", "RECOMMENDATIONS")
            pdf.set_font("NotoArabic", size=10)
            for idx, rec in enumerate(recs, 1):
                line = rec if isinstance(rec, str) else str(rec)
                pdf.multi_cell(w, 6, f"{idx}.  {line}", align="R")
                pdf.ln(1)

        return bytes(pdf.output())

    def _section_header(self, pdf: FPDF, w: float, ar: str, en: str) -> None:
        pdf.set_font("NotoArabic", size=13)
        pdf.set_fill_color(236, 242, 254)
        pdf.set_draw_color(190, 205, 230)
        pdf.set_text_color(20, 35, 55)
        pdf.multi_cell(w, 9, f"  {ar}  ({en})", align="R", border="TB", fill=True)
        pdf.set_text_color(0, 0, 0)
        pdf.ln(3)

    def _meta_box(self, pdf: FPDF, w: float, lines: list[str]) -> None:
        pdf.set_font("NotoArabic", size=10)
        pdf.set_fill_color(250, 252, 255)
        pdf.set_draw_color(210, 220, 235)
        pdf.multi_cell(w, 6, "\n".join(lines), align="R", border=1, fill=True)

    def _table_row(
        self,
        pdf: FPDF,
        col_w: list[float],
        texts: list[str],
        h: float,
        *,
        header: bool,
    ) -> None:
        pdf.set_font("NotoArabic", size=9 if not header else 9)
        if header:
            pdf.set_fill_color(228, 236, 250)
            pdf.set_text_color(45, 55, 75)
        else:
            pdf.set_fill_color(255, 255, 255)
            pdf.set_text_color(30, 40, 55)
        pdf.set_draw_color(185, 195, 215)

        align = "C" if header else "R"
        for i, (cw, txt) in enumerate(zip(col_w, texts)):
            ln = 1 if i == len(col_w) - 1 else 0
            pdf.cell(
                cw,
                h,
                txt,
                border=1,
                align=align,
                fill=True,
                ln=ln,
            )
        pdf.set_text_color(0, 0, 0)
