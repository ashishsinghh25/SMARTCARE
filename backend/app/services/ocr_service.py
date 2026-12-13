"""Gets the text out of an uploaded report.

  PDF with text  -> read directly (reliable)
  text file      -> read directly (reliable)
  photo          -> Tesseract, a free program that must be installed on the server (can misread)
  scanned PDF    -> contains only pictures; not supported, and the person is told so
"""
from __future__ import annotations

import io
import logging
import os
import shutil
from dataclasses import dataclass
from typing import Optional

from app.config.settings import settings
from app.services import integration_health

logger = logging.getLogger("smartcare.ocr")

MAX_PDF_PAGES = 30
MAX_TEXT_CHARS = 100_000
# Below this average word confidence (0-100) a photo is called hard to read.
GOOD_CONFIDENCE = 80

PDF_TEXT, PLAIN_TEXT, PHOTO_OCR, UNREADABLE = "pypdf_text_extraction", "plain_text", "tesseract_ocr", "ocr_unavailable"


@dataclass
class ExtractedText:
    text: str
    source: str
    confidence: Optional[int] = None  # only known for photos
    problem: Optional[str] = None  # why nothing could be read, in plain words

    @property
    def uncertain(self) -> bool:
        return self.source == PHOTO_OCR


def tesseract_path() -> Optional[str]:
    if settings.TESSERACT_CMD:
        return settings.TESSERACT_CMD if os.path.isfile(settings.TESSERACT_CMD) else None
    return shutil.which("tesseract")


def check_ocr() -> None:
    """Run the program once, so that the status page reports what really works."""
    path = tesseract_path()
    if not path:
        return
    try:
        import pytesseract

        pytesseract.pytesseract.tesseract_cmd = path
        integration_health.record("ocr", True, f"Tesseract {pytesseract.get_tesseract_version()} answered")
    except Exception as err:
        integration_health.record("ocr", False, f"Tesseract did not start ({type(err).__name__})")


def _read_pdf(raw: bytes) -> ExtractedText:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted and not reader.decrypt(""):
            return ExtractedText("", UNREADABLE, problem="This PDF is protected with a password. Save a copy without the password, or paste the text.")
        pages = []
        for page in reader.pages[:MAX_PDF_PAGES]:
            try:
                # The layout mode keeps the columns of a result table on one line.
                pages.append(page.extract_text(extraction_mode="layout") or "")
            except Exception:
                pages.append(page.extract_text() or "")
        text = "\n".join(pages).strip()
    except Exception as err:
        logger.info("A PDF could not be read (%s)", type(err).__name__)
        return ExtractedText("", UNREADABLE, problem="This PDF could not be read. Please paste the text of the report.")
    if not text:
        return ExtractedText("", UNREADABLE, problem="This PDF contains only pictures, no text. Please paste the text of the report.")
    return ExtractedText(text[:MAX_TEXT_CHARS], PDF_TEXT)


def _read_photo(raw: bytes) -> ExtractedText:
    path = tesseract_path()
    if not path:
        return ExtractedText("", UNREADABLE, problem="Reading text from photos is not set up on this server. Please paste the text, or upload the PDF from the laboratory.")
    try:
        import pytesseract
        from PIL import Image, ImageOps

        pytesseract.pytesseract.tesseract_cmd = path
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("L")
        # --psm 6: one block of text, so that the columns of a table stay on one line.
        data = pytesseract.image_to_data(image, config="--psm 6", output_type=pytesseract.Output.DICT, timeout=40)
    except Exception as err:
        integration_health.record("ocr", False, f"Tesseract could not read a photo ({type(err).__name__})")
        return ExtractedText("", UNREADABLE, problem="The text in this photo could not be read. Try a sharper photo, or paste the text.")
    lines: dict[tuple, list[str]] = {}
    scores = []
    for i, word in enumerate(data["text"]):
        if not word.strip():
            continue
        lines.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(word)
        score = float(data["conf"][i])
        if score >= 0:
            scores.append(score)
    integration_health.record("ocr", True, "Tesseract read a photo")
    text = "\n".join(" ".join(words) for words in lines.values()).strip()
    if not text:
        return ExtractedText("", UNREADABLE, problem="No text was found in this photo. Try a sharper photo, or paste the text.")
    return ExtractedText(text[:MAX_TEXT_CHARS], PHOTO_OCR, confidence=round(sum(scores) / len(scores)) if scores else 0)


def extract_text(raw: bytes, filename: str) -> ExtractedText:
    """`raw` must already have passed validate_upload()."""
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".pdf":
        return _read_pdf(raw)
    if ext == ".txt":
        return ExtractedText(raw.decode("utf-8", errors="ignore").strip()[:MAX_TEXT_CHARS], PLAIN_TEXT)
    return _read_photo(raw)
