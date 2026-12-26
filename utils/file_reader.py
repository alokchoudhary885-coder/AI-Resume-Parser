"""Extract resume text locally without sending documents to any service."""

from pathlib import Path
from zipfile import BadZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError
from pypdf import PdfReader
from pypdf.errors import DependencyError, PyPdfError


def clean_text(text: str) -> str:
    """Collapse horizontal whitespace and keep one blank line between sections."""
    lines = []
    for line in text.splitlines():
        line = " ".join(line.split())
        if line or (lines and lines[-1]):
            lines.append(line)
    return "\n".join(lines).strip()


def _file(file_path: str | Path) -> Path:
    """Check the path before passing it to a document library."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Resume file not found: {path.name}")
    if not path.is_file():
        raise IsADirectoryError("Expected a resume file, not a directory.")
    return path


def read_pdf(file_path: str | Path) -> str:
    """Read selectable text in page order, skipping pages without text."""
    path = _file(file_path)
    try:
        with path.open("rb") as stream:
            reader = PdfReader(stream)
            if reader.is_encrypted:
                raise PermissionError("Password-protected PDF. Provide an unlocked copy.")
            pages = [page.extract_text() or "" for page in reader.pages]
    except (PyPdfError, DependencyError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise ValueError("Cannot read PDF. The file may be corrupt or invalid.") from exc

    text = clean_text("\n\n".join(pages))
    if not text:
        raise ValueError("No extractable PDF text. A scan or image-only PDF may require OCR.")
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
    """Read Word body paragraphs and tables in their original order."""
    path = _file(file_path)
    try:
        with path.open("rb") as stream:
            document = Document(stream)
            text = clean_text("\n".join(_blocks(document)))
    except (BadZipFile, PackageNotFoundError, XMLSyntaxError, KeyError,
            ValueError, IndexError, RuntimeError) as exc:
        raise ValueError("Cannot read DOCX. The file may be corrupt or invalid.") from exc
    if not text:
        raise ValueError("No extractable text in the DOCX document.")
    return text


def read_resume(file_path: str | Path) -> str:
    """Select a reader using the final, case-insensitive filename extension."""
    path = _file(file_path)
    extension = path.suffix.lower()
    if extension == ".pdf":
        return read_pdf(path)
    if extension == ".docx":
        return read_docx(path)
    raise ValueError("Unsupported resume format. Use .pdf or .docx.")
