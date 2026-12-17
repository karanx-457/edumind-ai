"""Extract selectable PDF text using a layout-aware engine."""
from pathlib import Path
import re


# Standard Unicode ligatures can be expanded without changing other symbols
# (unlike NFKC, which would also change superscripts and other notation).
_STANDARD_LIGATURES = str.maketrans({
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl",
    "\ufb03": "ffi", "\ufb04": "ffl", "\ufb05": "st",
    "\ufb06": "st",
})

# Some subset fonts use glyph IDs for unmapped ligatures. These five IDs
# were verified against UNIT4 NOTES.pdf.
_MISDECODED_LIGATURES = str.maketrans({
    "\u019f": "ti", "\u014c": "ft", "\u01a9": "tt",
    "\u019e": "tf", "\u01ab": "tti",
})

# Require recognizable English corruption before interpreting these unusual
# Latin letters as ligatures. Do not replace them in unrelated documents.
_DAMAGED_ENGLISH = re.compile(
    r"[A-Za-z]Ɵ(?:on|ng|ve|es|al|fy|cs|ty|ce|me)s?\b"
    r"|\bƟ(?:me|mes|tle)\b"
    r"|\b(?:aŌer|soŌ(?:ware)?|draŌ\w*|beƩer|aƩributes?|"
    r"transmiƩed|plaƞorms?|seƫngs?)\b",
    re.IGNORECASE,
)
_LATIN_WORD = re.compile(r"[A-Za-z0-9ƟŌƩƞƫ]+")
_WORD = re.compile(r"\w+")


def normalize_extracted_text(text):
    """Repair verified English PDF ligatures while preserving normal notation."""
    text = text.translate(_STANDARD_LIGATURES)
    if not _DAMAGED_ENGLISH.search(text):
        return text

    def repair_word(match):
        word = match.group()
        if _LATIN_WORD.fullmatch(word) and re.search(r"[A-Za-z]", word):
            return word.translate(_MISDECODED_LIGATURES)
        return word

    return _WORD.sub(repair_word, text)



def extract_text_from_pdf(pdf_file, max_chars=None):
    try:
        import pymupdf
    except ImportError as exc:
        raise ValueError("Install pymupdf in the active environment.") from exc

    if isinstance(pdf_file, (str, Path)):
        document = pymupdf.open(str(pdf_file))
    else:
        # Streamlit uploads and BytesIO are supported without writing files to disk.
        if hasattr(pdf_file, "seek"):
            pdf_file.seek(0)
        data = pdf_file.read() if hasattr(pdf_file, "read") else bytes(pdf_file)
        document = pymupdf.open(stream=data, filetype="pdf")

    parts = []
    length = 0
    with document:
        if document.needs_pass:
            raise ValueError("Password-protected PDFs are not supported.")
        for page_number, page in enumerate(document, start=1):
            # MuPDF reconstructs spaces from glyph positions as well as embedded text.
            page_text = normalize_extracted_text(
                page.get_text("text", sort=True)
            ).strip()
            if not page_text:
                continue
            part = f"\n[Page {page_number}]\n{page_text}\n"
            length += len(part)
            if max_chars is not None and length > max_chars:
                raise ValueError("PDF exceeds the extracted-text limit. Split it into smaller PDFs.")
            parts.append(part)
    return "".join(parts).strip()
