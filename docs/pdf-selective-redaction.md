# PDF selective PII redaction (lab extraction)

## Why fixed image masking was removed for PDFs

Earlier versions applied the same **fixed raster masks** (header strips, corners, footer) to every upload. Lab layouts differ by hospital; those rectangles often covered **report dates**, **reference ranges**, or **result columns**. PyMuPDF can read **text with bounding boxes** from vector PDFs, so we **redact only spans classified as PII** and leave medical metadata and tables intact.

## Current behavior

- **PDF:** `render_pdf_bytes_to_redacted_png_pages` in `pdf_redaction.py` opens each page, walks `page.get_text("dict")` lines/spans, classifies lines/spans with conservative keyword + regex rules, draws black rectangles only on matched bboxes (mapped through the same render `Matrix` as `get_pixmap`), then exports PNG. **No full-page strip mask** is applied to PDFs in `vlm_engine.py`.
- **Raster images (JPG/PNG/WebP, etc.):** Still use `_mask_private_image_regions` (side strips + footer). OCR-based selective redaction for bitmaps is **not** implemented yet.

## Debugging

- Set `VLM_PDF_REDACTION_DEBUG_DIR` to a writable directory to save `page{i}_before.png` and `page{i}_after.png` (no PII in filenames).
- Logs per page: span count, redaction rectangle count, category counts, and whether allowlisted date-like text was seen (no raw PII values).

## Limitations

- Classification is **rule-based**; unusual labels or scanned PDFs with no text layer may yield **no** redactions (prefer false negatives on PII labels) or miss PII if it is not in the text dict.
- Bitmap scans saved as PDF may have no extractable spans; redaction then does little (same as empty rects).
- Image uploads are unchanged until an OCR pipeline is added.
