"""Extract resume text locally without sending documents to any service."""

import hashlib
import logging
import re
import unicodedata
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.text.paragraph import Paragraph
from pypdf import PdfReader, apply_configuration

# Parser repair warnings can contain excerpts of untrusted input.
logging.getLogger("pypdf").setLevel(logging.ERROR)

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_EXPANDED_BYTES = 25 * 1024 * 1024
MAX_DOCX_ENTRIES = 500
MAX_PAGES = 50
MAX_TEXT_CHARS = 100_000


class InvalidResume(ValueError):
    """A short local validation reason safe to return to the uploader."""


def clean_text(text: str) -> str:
    """Collapse horizontal whitespace and keep one blank line between sections."""
    lines = []
    for line in text.splitlines():
        line = " ".join(line.split())
        if line or (lines and lines[-1]):
            lines.append(line)
    return "\n".join(lines).strip()


def validate_file(file_path: str | Path) -> bytes:
    """Read a bounded snapshot. The format-specific readers verify its structure."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Resume file not found: {path.name}")
    if not path.is_file():
        raise IsADirectoryError("Expected a resume file, not a directory.")
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE_BYTES + 1)
    return validate_bytes(path.suffix.lower(), data)


def validate_bytes(extension: str, data: bytes) -> bytes:
    """Apply the same signature and size checks to uploads and local files."""
    if extension in {".jpg", ".jpeg", ".png", ".webp"}:
        raise InvalidResume("Unsupported image format")
    if extension not in {".pdf", ".docx"}:
        raise InvalidResume("Unsupported resume format. Use .pdf or .docx.")
    if not data:
        raise InvalidResume("Empty file")
    if len(data) > MAX_FILE_BYTES:
        raise InvalidResume("File exceeds size limit")
    if data.startswith(bytes.fromhex("D0 CF 11 E0 A1 B1 1A E1")):
        raise InvalidResume("Password-protected or unsupported Office document")
    signature = b"%PDF-" if extension == ".pdf" else b"PK\x03\x04"
    if not data.startswith(signature):
        raise InvalidResume("File format mismatch or corrupt document")
    return data


def read_pdf(file_path: str | Path) -> str:
    """Read selectable text in page order, skipping pages without text."""
    return _pdf_text(validate_file(file_path))


@apply_configuration(
    stream_decoding_work_maximum_length=MAX_EXPANDED_BYTES,
    zlib_maximum_output_length=MAX_EXPANDED_BYTES,
    page_tree_maximum_entries=MAX_PAGES * 3,
)
def _pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise PermissionError("Password-protected PDF. Provide an unlocked copy.")
        root = reader.root_object
        names = root["/Names"] if "/Names" in root else {}
        if ("/AA" in root or "/JavaScript" in names or "/EmbeddedFiles" in names
                or ("/OpenAction" in root and isinstance(root["/OpenAction"], dict))):
            raise InvalidResume("PDF contains active content or attachments")
        if reader.root_object["/Pages"]["/Count"] > MAX_PAGES or len(reader.pages) > MAX_PAGES:
            raise InvalidResume("PDF exceeds page limit")
        pages = []
        length = 0
        for page in reader.pages:
            if "/AA" in page:
                raise InvalidResume("PDF contains active content")
            for reference in page["/Annots"] if "/Annots" in page else ():
                annotation = reference.get_object()
                if ("/AA" in annotation or annotation.get("/Subtype") in ("/FileAttachment", "/RichMedia")
                        or ("/A" in annotation and (annotation["/A"].get("/S") not in ("/GoTo", "/URI")
                                                  or "/Next" in annotation["/A"]))):
                    raise InvalidResume("PDF contains active content or attachments")
            pages.append(page.extract_text() or "")
            length += len(pages[-1])
            if length > MAX_TEXT_CHARS:
                raise InvalidResume("PDF exceeds text limit")
    except (InvalidResume, PermissionError):
        raise
    except Exception as exc:
        # Document libraries can raise different errors for malformed objects.
        raise InvalidResume("Cannot read PDF. The file may be corrupt or invalid.") from exc

    text = clean_text("\n\n".join(pages))
    if not text:
        raise InvalidResume("No extractable PDF text. Manual review required (no OCR).")
    return text


def _blocks(container):
    """Walk paragraphs and tables in document order, including nested tables."""
    for block in container.iter_inner_content():
        if isinstance(block, Paragraph):
            yield block.text
            continue

        # Word can expose one merged cell at multiple row/column positions.
        seen = set()
        for row in block.rows:
            values = []
            for cell in row.cells:
                if cell._tc in seen:
                    continue
                seen.add(cell._tc)
                value = "\n".join(_blocks(cell)).strip()
                if value:
                    values.append(value)
            if values:
                yield " | ".join(values)


def read_docx(file_path: str | Path) -> str:
    return _docx_text(validate_file(file_path))


def _docx_text(data: bytes) -> str:
    """Check the Word package before expanding its paragraphs and tables."""
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_DOCX_ENTRIES or sum(e.file_size for e in entries) > MAX_EXPANDED_BYTES:
                raise InvalidResume("DOCX exceeds extraction limits")
            if any(e.flag_bits & 1 for e in entries):
                raise InvalidResume("Password-protected DOCX")
            names = {entry.filename.casefold() for entry in entries}
            if len(names) != len(entries) or any(
                    "\\" in name or name.startswith("/") or ".." in name.split("/")
                    or name.endswith("vbaproject.bin") or name.startswith(("word/activex/", "word/embeddings/"))
                    for name in names):
                raise InvalidResume("Unsafe DOCX package or embedded content")
            if not {"[Content_Types].xml", "word/document.xml"} <= set(archive.namelist()):
                raise InvalidResume("Invalid or corrupt DOCX package")
            if b"macroenabled" in archive.read("[Content_Types].xml").lower():
                raise InvalidResume("Macro-enabled documents are unsupported")
            if archive.testzip() is not None:
                raise InvalidResume("Corrupt DOCX archive")
        document = Document(BytesIO(data))
        parts = []
        for section in document.sections:
            for area in (section.header, section.first_page_header, section.even_page_header,
                         section.footer, section.first_page_footer, section.even_page_footer):
                if not area.is_linked_to_previous:
                    parts.extend(_blocks(area))
        parts.extend(_blocks(document))
        text = clean_text("\n".join(parts))
    except InvalidResume:
        raise
    except Exception as exc:
        raise InvalidResume("Cannot read DOCX. The file may be corrupt or invalid.") from exc
    if not text:
        raise InvalidResume("No extractable DOCX text. Manual review required.")
    if len(text) > MAX_TEXT_CHARS:
        raise InvalidResume("DOCX exceeds text limit")
    return text


def read_resume(file_path: str | Path) -> str:
    """Extract text locally, including short documents for manual inspection."""
    return extract_text(validate_file(file_path))


def extract_text(data: bytes) -> str:
    return _pdf_text(data) if data.startswith(b"%PDF-") else _docx_text(data)


def is_duplicate(data: bytes | None, text: str | None, seen: set[str]) -> bool:
    """Check bytes before extraction and normalized text afterwards, or both together."""
    if data is not None:
        file_hash = hashlib.sha256(data).hexdigest()
        if file_hash in seen:
            return True
        seen.add(file_hash)
    if text is None:
        return False
    normalized = unicodedata.normalize("NFKC", text).casefold()
    # Word tables use bars where a PDF skill list may use commas.
    normalized = re.sub(r"\s+\|\s+|,\s+", " ", normalized)
    normalized = " ".join(normalized.split())
    text_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    duplicate = text_hash in seen
    seen.add(text_hash)
    return duplicate


def validate_resume_text(text: str) -> None:
    """Require two independent signals, without requiring employment history."""
    if not isinstance(text, str) or not text.strip():
        raise InvalidResume("Resume text is empty or invalid.")
    if len(text) > MAX_TEXT_CHARS:
        raise InvalidResume("Resume exceeds text limit")
    if sum(c.isalpha() for c in text) < 25:
        raise InvalidResume("Manual review required: insufficient readable text")
    indicators = (
        r"\S{1,64}@[\w.-]{1,255}\.\w+|\b\d[\d ().+-]{7,22}\d\b",
        r"\b(skills?|technologies|expertise|competencies|tech stack)\b",
        r"\b(education|academic[s]?|degree|university|college|b\.?tech|bca|bsc|msc|bachelor|master)\b",
        r"\b(experience|employment|internships?|work history|fresher)\b",
        r"\b(projects?|portfolio)\b",
        r"\b(certifications?|certificates?|credentials)\b",
    )
    signals = sum(bool(re.search(pattern, text, re.I)) for pattern in indicators)
    if signals < 2 or re.search(r"(?im)^[ \t]*(?:tax )?(invoice|receipt|payment receipt)\b", text):
        raise InvalidResume("Manual review required: possible unrelated document")
