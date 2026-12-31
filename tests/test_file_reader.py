"""Build all documents locally in pytest temporary directories."""

import pytest
from docx import Document
from PIL import Image
from pypdf import PdfWriter
from reportlab.pdfgen.canvas import Canvas

from examples.demo_file_reader import create_samples
from utils.file_reader import clean_text, read_docx, read_pdf, read_resume


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    return create_samples(tmp_path_factory.mktemp("fictional"))


@pytest.mark.parametrize("index, reader", [(0, read_pdf), (1, read_docx)])
def test_sample_and_uppercase(samples, tmp_path, index, reader):
    path = samples[index]
    result = reader(str(path))
    for item in ("Alex Example", "alex@example.invalid", "+1 202-555-0142",
                 "C++", "C#", ".NET", "Node.js", "SQL for Analytics"):
        assert item in result
    upper = tmp_path / path.name.upper()
    upper.write_bytes(path.read_bytes())
    assert read_resume(upper) == result


def test_multiple_pages(tmp_path):
    path = tmp_path / "two.pdf"
    pdf = Canvas(str(path))
    for text in ["Education", "Projects"]:
        pdf.drawString(50, 600, text)
        pdf.showPage()
    pdf.save()
    assert read_resume(path) == "Education\n\nProjects"


def test_missing_page_text(samples, monkeypatch):
    from pypdf import PageObject

    monkeypatch.setattr(PageObject, "extract_text", lambda self: None)
    with pytest.raises(ValueError, match="OCR"):
        read_pdf(samples[0])


def test_password_protected(tmp_path, samples):
    path = tmp_path / "locked.pdf"
    writer = PdfWriter(clone_from=samples[0])
    writer.encrypt("fictional-test-only")
    writer.write(path)
    with pytest.raises(PermissionError, match="Password-protected"):
        read_resume(path)


def test_image_only(tmp_path):
    path = tmp_path / "scan.pdf"
    Image.new("RGB", (100, 80), "navy").save(path)
    with pytest.raises(ValueError, match="OCR"):
        read_resume(path)


def test_tables_in_order_and_merged_cells(tmp_path):
    path = tmp_path / "table.docx"
    doc = Document()
    doc.add_paragraph("Before")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Skills"
    table.cell(1, 0).text = "C++"
    table.cell(1, 1).text = "C#"
    doc.add_paragraph("After")
    doc.save(path)
    assert read_docx(path) == "Before\nSkills\nC++ | C#\nAfter"


def test_docx_unicode_and_empty_paragraphs(tmp_path):
    path = tmp_path / "unicode.docx"
    doc = Document()
    for line in ["", "नमस्ते", "", "", "München • 東京", ""]:
        doc.add_paragraph(line)
    doc.save(path)
    assert read_resume(path) == "नमस्ते\n\nMünchen • 東京"


def test_reject_active_pdf(tmp_path):
    from pypdf.actions import JavaScript

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_open_action(JavaScript("void(0)"))
    path = tmp_path / "active.pdf"
    writer.write(path)
    with pytest.raises(ValueError, match="active content"):
        read_pdf(path)


@pytest.mark.parametrize("name", ["word/vbaProject.bin", "word/embeddings/item.bin", "../item.xml"])
def test_reject_unsafe_docx(tmp_path, name):
    from zipfile import ZipFile
    path = tmp_path / "active.docx"
    Document().save(path)
    with ZipFile(path, "a") as archive:
        archive.writestr(name, b"fixture")
    with pytest.raises(ValueError, match="Unsafe DOCX"):
        read_docx(path)


def test_empty_docx(tmp_path):
    path = tmp_path / "empty.docx"
    Document().save(path)
    with pytest.raises(ValueError, match="No extractable"):
        read_docx(path)


@pytest.mark.parametrize("extension", ["pdf", "docx"])
def test_corrupt_file(tmp_path, extension):
    path = tmp_path / f"broken.{extension}"
    path.write_bytes(b"invalid document")
    with pytest.raises(ValueError, match="corrupt"):
        read_resume(path)


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="not found"):
        read_resume(tmp_path / "missing.pdf")


def test_directory(tmp_path):
    with pytest.raises(IsADirectoryError):
        read_resume(tmp_path)


def test_unsupported_format(tmp_path):
    path = tmp_path / "resume.pdf.exe"
    path.touch()
    with pytest.raises(ValueError, match="Unsupported"):
        read_resume(path)


def test_clean_text():
    raw = "  C++\t C#   .NET  Node.js\r\n\n\n  Zoë  \n +00 001  alex@example.invalid\n"
    expected = "C++ C# .NET Node.js\n\nZoë\n+00 001 alex@example.invalid"
    assert clean_text(raw) == expected
    assert clean_text(expected) == expected
    assert clean_text("  \n\t") == ""
