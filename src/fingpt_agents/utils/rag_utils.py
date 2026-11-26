from pathlib import Path
from typing import List

from fingpt_agents.utils.logger_utils import logger


def extract_text_from_html(path: str) -> List[str]:
    """Return the visible text of an HTML filing as a single-element list."""
    from bs4 import BeautifulSoup

    html = Path(path).read_text(encoding="utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return ["\n".join(lines)] if lines else []


def extract_text_from_pdf(pdf_path: str) -> List[str]:
    """
    Extract text from a PDF with PyPDF2, falling back to OCR (pytesseract +
    pdf2image, which need the Tesseract and Poppler binaries) when no text layer
    is found. Returns one string per page.
    """
    logger.info(f"[LOAD] Extracting text from {pdf_path}")
    try:
        from PyPDF2 import PdfReader

        reader = PdfReader(pdf_path)
        texts = []
        for page in reader.pages:
            text = page.extract_text()
            if text and text.strip():
                texts.append(text)
        if texts:
            logger.info(f"[LOAD] Extracted {len(texts)} pages with PyPDF2 from {pdf_path}")
            return texts
        logger.info(f"[LOAD] No text layer in {pdf_path}, falling back to OCR")
    except Exception as e:
        logger.error(f"[LOAD] PyPDF2 extraction failed for {pdf_path}: {e}")

    try:
        import pytesseract
        from pdf2image import convert_from_path

        texts = []
        for i, img in enumerate(convert_from_path(pdf_path)):
            text = pytesseract.image_to_string(img)
            if text and text.strip():
                texts.append(text)
            else:
                logger.warning(f"[LOAD] OCR page {i + 1} empty in {pdf_path}")
        logger.info(f"[LOAD] Extracted {len(texts)} pages with OCR from {pdf_path}")
        return texts
    except Exception as e:
        logger.error(f"[LOAD] OCR extraction failed for {pdf_path}: {e}")
        return []


def extract_text(path: str) -> List[str]:
    if Path(path).suffix.lower() in (".htm", ".html"):
        return extract_text_from_html(path)
    return extract_text_from_pdf(path)
