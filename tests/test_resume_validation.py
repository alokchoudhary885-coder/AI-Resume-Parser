"""Exercise the upload boundary with local documents and a mocked Gemini call."""

from unittest.mock import Mock
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from docx import Document
from PIL import Image
from pypdf import PdfWriter

from examples.demo_file_reader import create_samples
from parsers import resume_parser as parser
from schemas.resume_schema import Resume
from utils import file_reader as reader


@pytest.fixture
def gemini(monkeypatch):
    call = Mock(return_value='{"skills":["Python"]}')
    monkeypatch.setattr(parser, "generate_response", call)
    return call


@pytest.fixture
def samples(tmp_path):
    return create_samples(tmp_path)


def check_skip(path, gemini, reason):
    result = parser.process_resume_file(path, set())
    assert set(result) == {"file", "status", "reason"}
    assert result["file"] == path.name and result["status"] == "Skipped"
    assert reason in result["reason"]
    assert path.exists()
    gemini.assert_not_called()


@pytest.mark.parametrize("extension", ["jpg", "jpeg", "png", "webp", "zip", "exe", "txt", "xls", "xlsx"])
def test_unsupported_files(tmp_path, gemini, extension):
    path = tmp_path / f"screenshot.{extension}"
    path.write_bytes(b"unsupported")
    check_skip(path, gemini, "Unsupported")


@pytest.mark.parametrize("extension", ["pdf", "docx"])
def test_empty_fake_and_broken(tmp_path, gemini, extension):
    path = tmp_path / f"resume.{extension}"
    path.touch()
    check_skip(path, gemini, "Empty")
    Image.new("RGB", (20, 20)).save(path, format="JPEG")
    check_skip(path, gemini, "mismatch")
    path.write_bytes(b"%PDF-1.4\nbroken" if extension == "pdf" else b"PK\x03\x04broken")
    check_skip(path, gemini, "corrupt")


def test_archive_and_encrypted_office(tmp_path, gemini):
    path = tmp_path / "resume.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", "not Word")
    check_skip(path, gemini, "DOCX package")
    path.write_bytes(bytes.fromhex("D0 CF 11 E0 A1 B1 1A E1"))
    check_skip(path, gemini, "Password-protected")


def test_locked_pdf(samples, tmp_path, gemini):
    locked = tmp_path / "locked.pdf"
    writer = PdfWriter(clone_from=samples[0])
    writer.encrypt("sample")
    writer.write(locked)
    check_skip(locked, gemini, "Password-protected")


def test_image_only_and_profile_photo(tmp_path, gemini):
    image = Image.new("RGB", (80, 80))
    photo = tmp_path / "profile.png"
    image.save(photo)
    check_skip(photo, gemini, "Unsupported image format")
    scan = tmp_path / "scan.pdf"
    image.save(scan)
    check_skip(scan, gemini, "No extractable")
    path = tmp_path / "profile.docx"
    doc = Document()
    doc.add_picture(str(photo))
    doc.save(path)
    check_skip(path, gemini, "No extractable")
    doc.sections[0].header.paragraphs[0].text = "sample@example.invalid"
    doc.add_paragraph("Education: Computer Science\nProjects: Python weather app")
    doc.save(path)
    assert isinstance(parser.process_resume_file(path, set()), Resume)
    assert "sample@example.invalid" in gemini.call_args.args[1]
    gemini.assert_called_once()


def test_size_and_page_limits(samples, tmp_path, monkeypatch, gemini):
    path = tmp_path / "big.pdf"
    path.write_bytes(b"x" * (5 * 1024 * 1024 + 1))
    check_skip(path, gemini, "size limit")
    monkeypatch.setattr(reader, "MAX_PAGES", 0)
    check_skip(samples[0], gemini, "page limit")
    monkeypatch.setattr(reader, "MAX_FILE_BYTES", 100)
    check_skip(samples[1], gemini, "size limit")


def test_compressed_limits(samples, monkeypatch, gemini):
    path = samples[1]
    with ZipFile(path, "a", ZIP_DEFLATED) as archive:
        archive.writestr("large.txt", b"x" * 1_000_000)
    monkeypatch.setattr(reader, "MAX_EXPANDED_BYTES", 900_000)
    check_skip(path, gemini, "extraction limits")


@pytest.mark.parametrize("text", [
    "Skills: SQL",
    "Invoice\nEducation services and skills training. Balance payable tomorrow.",
    "Receipt for services rendered and paid by card.",
    "This document describes the weather in the local area today.",
])
def test_review_before_file_or_text_request(text, tmp_path, gemini):
    path = tmp_path / "review.docx"
    doc = Document()
    doc.add_paragraph(text)
    doc.save(path)
    check_skip(path, gemini, "Manual review")
    with pytest.raises(ValueError, match="Manual review"):
        parser.parse_resume(text)
    gemini.assert_not_called()


def test_one_request_per_session_across_formats(samples, tmp_path, gemini):
    pdf, docx = samples
    copy = tmp_path / "renamed.pdf"
    copy.write_bytes(pdf.read_bytes())
    seen = set()
    assert parser.process_resume_file(tmp_path / "absent.pdf", seen)["status"] == "Skipped"
    assert isinstance(parser.process_resume_file(pdf, seen), Resume)
    for duplicate in (copy, docx):
        assert parser.process_resume_file(duplicate, seen)["reason"] == "Duplicate resume"
    gemini.assert_called_once()
    # Same name, email and file path, but different qualifications.
    changed = Document(docx)
    changed.add_paragraph("Certification: Cloud Fundamentals")
    changed.save(docx)
    assert isinstance(parser.process_resume_file(docx, seen), Resume)
    assert isinstance(parser.process_resume_file(pdf, set()), Resume)
    assert gemini.call_count == 3


def test_hashes_and_normalization():
    seen = set()
    assert not reader.is_duplicate(b"first", "Skills: C++\nSQL", seen)
    assert reader.is_duplicate(b"second", "  SKILLS: C++   SQL ", seen)
    assert reader.is_duplicate(b"first", "different extraction", seen)
    assert not reader.is_duplicate(b"third", "Skills: C# SQL", seen)
