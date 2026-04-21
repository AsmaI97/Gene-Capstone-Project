"""
PDF selective PII redaction for lab report extraction.

Why this exists (vs fixed image masks):
- Fixed top/footer rectangles removed report dates and table edges on many real layouts.
- PyMuPDF gives text spans with bounding boxes; we redact only spans classified as PII.
- Raster image uploads (JPG/PNG) still use the legacy strip-based mask in vlm_engine until
  OCR-based selective redaction is added.

Coordinate system:
- Text bboxes from page.get_text("dict") are in PDF user space (points), origin top-left.
- Rendering uses page.get_pixmap(matrix=mat). For rect R in user space, pixel-space rect is R * mat
  (PyMuPDF overload). Clip to pixmap bounds before drawing.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from enum import Enum
from io import BytesIO
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class RedactionCategory(str, Enum):
    """High-level reason a region was redacted (for logs only; no raw values)."""

    patient_name = "patient_name"
    mrn = "mrn"
    dob = "dob"
    phone = "phone"
    email = "email"
    address = "address"
    national_id = "national_id"
    generic_id = "generic_id"
    accession_patient = "accession_patient"


# --- Normalization -----------------------------------------------------------

_ARABIC_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def normalize_text_for_matching(text: str) -> str:
    """Lowercase ASCII, collapse whitespace, Western digits for pattern tests."""
    if not text:
        return ""
    s = text.translate(_ARABIC_INDIC)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


# --- Preserve allowlist (wins over PII heuristics) -----------------------------

# If the normalized line/span matches any of these, do not redact (medical / report metadata).
_PRESERVE_SUBSTRINGS = (
    # English
    "report date",
    "result date",
    "collection date",
    "collected",
    "specimen date",
    "received date",
    "date received",
    "reported",
    "release date",
    "approved",
    "authorized",
    "final result",
    "lab report",
    "test date",
    "date of report",
    # Arabic
    "تاريخ التقرير",
    "تاريخ النتيجة",
    "تاريخ السحب",
    "تاريخ العينة",
    "تاريخ الاستلام",
    "تاريخ الإصدار",
    "تاريخ الطباعة",
    "تاريخ الفحص",
)

# DOB-like: redact only when clearly birth, not "report date"
_DOB_LABEL_SUBSTRINGS = (
    "date of birth",
    "dob",
    "birth date",
    "born",
    "تاريخ الميلاد",
    "تاريخ الولادة",
    "الميلاد",
)

# PII label hints (substring match on normalized text)
_PII_NAME_LABELS = (
    "patient name",
    "patient:",
    "pt name",
    "اسم المريض",
    "اسم المريضة",
    "name of patient",
)

_MRN_LABELS = (
    "mrn",
    "medical record",
    "patient id",
    "patient no",
    "file no",
    "رقم الملف",
    "رقم المريض",
    "ملف المريض",
)

_NATIONAL_ID_LABELS = (
    "national id",
    "national i.d",
    "iqama",
    "id number",
    "civil id",
    "nationality",
    "الهوية",
    "السجل المدني",
    "الإقامة",
    "رقم الهوية",
)

_PHONE_HINTS = ("phone", "mobile", "tel", "cell", "fax", "هاتف", "جوال", "الهاتف")
_EMAIL_HINT = "email"
_ADDRESS_HINTS = ("address", "العنوان", "street", "po box", "p.o. box")

# Accession: redact only with strong patient context (conservative)
_ACCESSION_PATIENT_LABELS = ("accession", "sample id", "specimen id", "رقم العينة", "رقم الطلب")


def _matches_any(norm: str, subs: tuple[str, ...]) -> bool:
    return any(sub in norm for sub in subs)


def _preserve_allowlist(norm: str) -> bool:
    if not norm:
        return False
    return _matches_any(norm, _PRESERVE_SUBSTRINGS)


def _is_dob_context(norm: str) -> bool:
    return _matches_any(norm, _DOB_LABEL_SUBSTRINGS)


# --- Regex patterns (on normalized or original as noted) -----------------------

_RE_EMAIL = re.compile(r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}", re.I)
# Loose phone: sequences of digits with optional separators
_RE_PHONE = re.compile(
    r"(?:\+?\d{1,3}[\s\-]?)?(?:\(?\d{2,4}\)?[\s\-]?)?\d{3,4}[\s\-]?\d{3,4}[\s\-]?\d{0,4}"
)
_RE_LONG_DIGITS = re.compile(r"\b\d{10,14}\b")  # national-id-like


@dataclass
class SpanBox:
    """One text span with PDF user-space bbox [x0,y0,x1,y1]."""

    text: str
    bbox: tuple[float, float, float, float]
    page_index: int


@dataclass
class RedactionPlan:
    """Per-page redaction summary (safe for logs)."""

    page_index: int
    span_count: int
    redaction_count: int
    categories: dict[str, int] = field(default_factory=dict)
    preserved_date_like: bool = False


def classify_pdf_line_for_redaction(line_text: str) -> RedactionCategory | None:
    """
    Classify a full text line (all spans concatenated).

    Priority: preserve allowlist -> None; then PII labels/patterns; unknown -> None.
    """
    line_n = normalize_text_for_matching(line_text)
    if not line_n:
        return None
    if _preserve_allowlist(line_n):
        return None

    if _RE_EMAIL.search(line_text):
        return RedactionCategory.email

    if _matches_any(line_n, _PHONE_HINTS) and re.search(r"\d{7,}", line_text):
        return RedactionCategory.phone

    if _matches_any(line_n, _ADDRESS_HINTS):
        return RedactionCategory.address

    if _is_dob_context(line_n):
        return RedactionCategory.dob

    if _matches_any(line_n, _MRN_LABELS):
        return RedactionCategory.mrn

    if _matches_any(line_n, _NATIONAL_ID_LABELS):
        return RedactionCategory.national_id

    if _matches_any(line_n, _PII_NAME_LABELS):
        return RedactionCategory.patient_name

    if _matches_any(line_n, _ACCESSION_PATIENT_LABELS) and _matches_any(
        line_n, ("patient", "مريض", "patient id")
    ):
        return RedactionCategory.accession_patient

    return None


def classify_pdf_span_for_redaction(
    span_text: str,
    *,
    line_text: str,
) -> RedactionCategory | None:
    """
    Span-level checks for orphan PII (e.g. email/phone on a line without a label).
    Line-level rules are applied first in ``collect_redaction_rects``.
    """
    span_n = normalize_text_for_matching(span_text)
    line_n = normalize_text_for_matching(line_text)
    if _preserve_allowlist(line_n) or _preserve_allowlist(span_n):
        return None
    if _RE_EMAIL.search(span_text):
        return RedactionCategory.email
    if _RE_PHONE.search(span_text) and len(re.sub(r"\D", "", span_text)) >= 7:
        return RedactionCategory.phone
    if _RE_LONG_DIGITS.search(span_n) and not _preserve_allowlist(line_n):
        # Long numeric token only if line suggests ID context
        if _matches_any(line_n, _NATIONAL_ID_LABELS + _MRN_LABELS):
            return RedactionCategory.national_id
    return None


def extract_text_spans_with_boxes(page: Any) -> list[SpanBox]:
    """Extract spans with bboxes from a PyMuPDF page (``page.get_text(\"dict\")``)."""
    import fitz  # PyMuPDF

    if not isinstance(page, fitz.Page):
        raise TypeError("expected fitz.Page")

    raw: dict[str, Any] = page.get_text("dict")
    spans_out: list[SpanBox] = []
    pno = page.number
    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                bbox = sp.get("bbox")
                if not bbox or len(bbox) < 4:
                    continue
                t = (sp.get("text") or "").strip()
                if not t:
                    continue
                spans_out.append(
                    SpanBox(
                        text=t,
                        bbox=(float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])),
                        page_index=pno,
                    )
                )
    return spans_out


def collect_redaction_rects(
    page: Any,
) -> tuple[list[tuple[float, float, float, float]], dict[RedactionCategory, int], bool]:
    """
    Returns (rects in PDF user space, category counts, preserved_date_hint).

    Walks text dict line-by-line: preserve allowlist wins; then line-level PII;
    then span-level orphan email/phone. Redacts individual span boxes only.
    """
    import fitz

    if not isinstance(page, fitz.Page):
        raise TypeError("expected fitz.Page")

    raw: dict[str, Any] = page.get_text("dict")
    rects: list[tuple[float, float, float, float]] = []
    counts: dict[RedactionCategory, int] = {}
    preserved_hint = False

    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            line_text = "".join((sp.get("text") or "") for sp in spans).strip()
            line_n = normalize_text_for_matching(line_text)

            if _preserve_allowlist(line_n):
                preserved_hint = True
                continue

            line_cat = classify_pdf_line_for_redaction(line_text)
            if line_cat is not None:
                for sp in spans:
                    bbox = sp.get("bbox")
                    t = (sp.get("text") or "").strip()
                    if not bbox or len(bbox) < 4 or not t:
                        continue
                    rects.append((float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])))
                counts[line_cat] = counts.get(line_cat, 0) + 1
                continue

            for sp in spans:
                t = (sp.get("text") or "").strip()
                bbox = sp.get("bbox")
                if not t or not bbox or len(bbox) < 4:
                    continue
                sc = classify_pdf_span_for_redaction(t, line_text=line_text)
                if sc is None:
                    continue
                rects.append((float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])))
                counts[sc] = counts.get(sc, 0) + 1

    return rects, counts, preserved_hint


def pdf_rect_to_pixmap_irect(
    rect: tuple[float, float, float, float],
    mat: Any,
    pix_width: int,
    pix_height: int,
    *,
    pad: float = 1.5,
) -> tuple[int, int, int, int]:
    """
    Map PDF user-space rect to pixmap integer rectangle (x0,y0,x1,y1) in pixels.

    ``mat`` is the same ``fitz.Matrix`` passed to ``get_pixmap(matrix=mat)``.
    """
    import fitz

    r = fitz.Rect(rect[0], rect[1], rect[2], rect[3])
    r = r * mat
    r = r + (-pad, -pad, pad, pad)
    x0 = max(0, int(r.x0))
    y0 = max(0, int(r.y0))
    x1 = min(pix_width, int(r.x1) + 1)
    y1 = min(pix_height, int(r.y1) + 1)
    if x1 <= x0 or y1 <= y0:
        return 0, 0, 0, 0
    return x0, y0, x1, y1


def render_page_with_selective_redactions(
    page: Any,
    *,
    zoom: float,
    inflate_pad: float = 1.5,
) -> tuple[bytes, RedactionPlan]:
    """
    Rasterize one PDF page and draw black rectangles over PII spans only.

    Returns (PNG bytes, RedactionPlan safe for logging).
    """
    import fitz
    from PIL import Image, ImageDraw

    if not isinstance(page, fitz.Page):
        raise TypeError("expected fitz.Page")

    mat = fitz.Matrix(zoom, zoom)
    rects, counts, preserved_hint = collect_redaction_rects(page)
    spans = extract_text_spans_with_boxes(page)

    pix = page.get_pixmap(matrix=mat, alpha=False)
    im = Image.open(BytesIO(pix.tobytes("png"))).convert("RGB")
    draw = ImageDraw.Draw(im)
    pw, ph = im.size

    applied = 0
    for rect in rects:
        x0, y0, x1, y1 = pdf_rect_to_pixmap_irect(
            rect, mat, pw, ph, pad=inflate_pad
        )
        if x1 <= x0 or y1 <= y0:
            continue
        draw.rectangle([x0, y0, x1, y1], fill=(0, 0, 0))
        applied += 1

    out = BytesIO()
    im.save(out, format="PNG", optimize=True)
    plan = RedactionPlan(
        page_index=page.number,
        span_count=len(spans),
        redaction_count=applied,
        categories={k.value: v for k, v in counts.items()},
        preserved_date_like=preserved_hint,
    )
    return out.getvalue(), plan


def render_pdf_bytes_to_redacted_png_pages(
    pdf_bytes: bytes,
    *,
    zoom: float,
    max_pages: int,
    debug_dir: str | None = None,
) -> tuple[list[bytes], list[RedactionPlan]]:
    """
    Open PDF from bytes; for each page render selective redaction PNG.

    ``max_pages`` <= 0 means all pages.
    If ``debug_dir`` is set, writes page{i}_before.png / page{i}_after.png (no PII in names).
    """
    import fitz

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        n_total = doc.page_count
        if n_total < 1:
            return [], []
        n = n_total if max_pages <= 0 else min(n_total, max_pages)
        pages_png: list[bytes] = []
        plans: list[RedactionPlan] = []
        dbg = Path(debug_dir) if debug_dir else None
        if dbg:
            dbg.mkdir(parents=True, exist_ok=True)

        for i in range(n):
            page = doc.load_page(i)
            if dbg:
                mat = fitz.Matrix(zoom, zoom)
                pix_b = page.get_pixmap(matrix=mat, alpha=False)
                (dbg / f"page{i}_before.png").write_bytes(pix_b.tobytes("png"))

            png, plan = render_page_with_selective_redactions(page, zoom=zoom)
            pages_png.append(png)
            plans.append(plan)

            if dbg:
                (dbg / f"page{i}_after.png").write_bytes(png)

        return pages_png, plans
    finally:
        doc.close()


def log_redaction_page_summary(plan: RedactionPlan) -> None:
    """Safe debug log: counts and categories only."""
    logger.info(
        "pdf_redaction page=%s spans=%s redactions=%s categories=%s preserved_date_hint=%s",
        plan.page_index,
        plan.span_count,
        plan.redaction_count,
        plan.categories,
        plan.preserved_date_like,
    )


def get_redaction_debug_dir() -> str | None:
    raw = (os.environ.get("VLM_PDF_REDACTION_DEBUG_DIR") or "").strip()
    return raw or None
