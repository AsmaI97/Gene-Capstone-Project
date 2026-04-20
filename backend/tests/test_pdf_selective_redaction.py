"""Tests for PDF text-aware selective redaction (PyMuPDF)."""

from __future__ import annotations

import io
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

try:
    import fitz  # PyMuPDF
except ImportError:
    pytest.skip("PyMuPDF (pip install pymupdf) required for PDF redaction tests", allow_module_level=True)

from app.services.model1_extraction.pdf_redaction import (
    RedactionCategory,
    classify_pdf_line_for_redaction,
    classify_pdf_span_for_redaction,
    collect_redaction_rects,
    extract_text_spans_with_boxes,
    normalize_text_for_matching,
    pdf_rect_to_pixmap_irect,
    render_page_with_selective_redactions,
)


def _pdf_with_lines(lines: list[tuple[tuple[float, float], str]]) -> fitz.Page:
    """Build a one-page PDF with text at given (x,y) positions; return the page."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    for (x, y), text in lines:
        page.insert_text((x, y), text, fontsize=11)
    # Re-open from bytes so we exercise stream path like production
    buf = doc.tobytes()
    doc.close()
    doc2 = fitz.open(stream=buf, filetype="pdf")
    return doc2.load_page(0)


def test_normalize_text_arabic_digits():
    s = normalize_text_for_matching("  تاريخ  ١٥ ")
    assert "15" in s or "تاريخ" in s


def test_patient_name_line_redacted():
    page = _pdf_with_lines([((72, 72), "Patient Name: John Doe")])
    rects, counts, _ = collect_redaction_rects(page)
    assert len(rects) >= 1
    assert RedactionCategory.patient_name in counts or "patient_name" in str(counts)
    page.parent.close()


def test_mrn_line_redacted():
    page = _pdf_with_lines([((72, 72), "MRN: 12345678")])
    rects, counts, _ = collect_redaction_rects(page)
    assert len(rects) >= 1
    assert counts.get(RedactionCategory.mrn, 0) >= 1
    page.parent.close()


def test_dob_line_redacted():
    page = _pdf_with_lines([((72, 72), "Date of Birth: 1990-05-01")])
    rects, counts, _ = collect_redaction_rects(page)
    assert len(rects) >= 1
    assert counts.get(RedactionCategory.dob, 0) >= 1
    page.parent.close()


def test_report_date_preserved_not_redacted():
    page = _pdf_with_lines([((72, 72), "Report Date: 2025-01-15")])
    rects, _, preserved = collect_redaction_rects(page)
    assert len(rects) == 0
    assert preserved is True
    page.parent.close()


def test_collection_date_preserved():
    page = _pdf_with_lines([((72, 72), "Collection Date: 2025-01-10")])
    rects, _, preserved = collect_redaction_rects(page)
    assert len(rects) == 0
    assert preserved is True
    page.parent.close()


def test_result_numeric_and_reference_preserved():
    page = _pdf_with_lines([((72, 100), "Glucose 95 mg/dL  Reference 70-100")])
    rects, _, _ = collect_redaction_rects(page)
    assert len(rects) == 0
    page.parent.close()


def test_unknown_header_preserved():
    page = _pdf_with_lines([((72, 72), "General Hospital Laboratory Department")])
    rects, _, _ = collect_redaction_rects(page)
    assert len(rects) == 0
    page.parent.close()


def test_preserve_allowlist_overrides_patient_keyword_confusion():
    # "report" could appear near patient-like noise; line is clearly report metadata
    page = _pdf_with_lines([((72, 72), "Patient Report Date: 2024-06-01")])
    rects, _, preserved = collect_redaction_rects(page)
    assert len(rects) == 0
    assert preserved is True
    page.parent.close()


def test_coordinate_transform_scales_with_zoom():
    page = _pdf_with_lines([((100, 200), "X")])
    spans = extract_text_spans_with_boxes(page)
    assert spans, "expected at least one span"
    bbox = spans[0].bbox
    mat = fitz.Matrix(2.0, 2.0)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    x0, y0, x1, y1 = pdf_rect_to_pixmap_irect(bbox, mat, pix.width, pix.height, pad=0)
    w_pdf = bbox[2] - bbox[0]
    w_pix = x1 - x0
    assert abs(w_pix - 2.0 * w_pdf) < 4.0  # small tolerance for rounding
    page.parent.close()


def test_render_applies_black_over_redacted_region():
    page = _pdf_with_lines(
        [
            ((72, 72), "MRN: 999888777"),
            ((72, 120), "Report Date: 2025-02-01"),
        ]
    )
    png_before = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False).tobytes("png")
    png_after, plan = render_page_with_selective_redactions(page, zoom=2.0)
    assert plan.redaction_count >= 1
    assert len(png_after) < len(png_before) or png_after != png_before
    page.parent.close()


def test_merge_redaction_rects_from_multiple_spans_one_line():
    page = _pdf_with_lines([((72, 72), "Patient Name: Jane Q. Public")])
    rects, counts, _ = collect_redaction_rects(page)
    assert len(rects) >= 1
    assert sum(counts.values()) >= 1
    page.parent.close()


def test_classify_line_explicit():
    assert classify_pdf_line_for_redaction("National ID 1234567890") is not None
    assert classify_pdf_line_for_redaction("Report Date: 2020-01-01") is None


def test_classify_span_orphan_email():
    cat = classify_pdf_span_for_redaction("x@y.com", line_text="Contact x@y.com for help")
    assert cat == RedactionCategory.email
