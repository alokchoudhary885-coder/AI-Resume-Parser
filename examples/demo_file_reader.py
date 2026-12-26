"""Generate fictional fixtures and demonstrate both readers offline."""

from pathlib import Path

from docx import Document
from docx.shared import Pt
from reportlab.pdfgen.canvas import Canvas

from utils.file_reader import read_resume

ROOT = Path(__file__).resolve().parents[1]

# Both formats use the same fictional content so results can be compared.
NAME = "Alex Example"
CONTACT = "alex@example.invalid | +1 202-555-0142 | 42 Sample Lane, Example City"
SECTIONS = [
    ("Technical skills", "Python, SQL, C++, C#, .NET, Node.js"),
    ("Education", "BSc Computer Science, Example University, 2023"),
    ("Work experience", "Data Engineer, Example Data Lab | January 2024 - June 2025"),
    ("Responsibilities", "Built Python data checks and maintained SQL reporting pipelines."),
    ("Projects", "Dataset Checker: flagged missing values before nightly imports."),
    ("Certifications", "Example Academy - SQL for Analytics, 2024"),
]


def create_samples(folder: Path) -> tuple[Path, Path]:
    """Build a searchable PDF and a Word resume containing a skills table."""
    folder.mkdir(parents=True, exist_ok=True)
    pdf = folder / "sample_resume.pdf"
    docx = folder / "sample_resume.docx"
    canvas = Canvas(str(pdf), pagesize=(612, 792))
    canvas.setTitle("Alex Example | Data Engineer")
    canvas.setFont("Helvetica-Bold", 24)
    canvas.drawString(52, 720, NAME)
    canvas.setFont("Helvetica", 11)
    canvas.drawString(52, 695, CONTACT)

    document = Document()
    document.styles["Normal"].font.size = Pt(11)
    document.add_heading(NAME, level=0)
    document.add_paragraph(CONTACT)
    for index, (heading, body) in enumerate(SECTIONS):
        y = 640 - index * 85
        canvas.setFillColorRGB(0.05, 0.3, 0.4)
        canvas.setFont("Helvetica-Bold", 14)
        canvas.drawString(52, y, heading)
        canvas.setFillColorRGB(0.1, 0.12, 0.18)
        canvas.setFont("Helvetica", 11)
        canvas.drawString(52, y - 22, body)
        document.add_heading(heading, level=2)
        if heading == "Technical skills":
            table = document.add_table(rows=1, cols=2)
            table.style = "Light Shading Accent 1"
            table.cell(0, 0).text = "Python, SQL, C++"
            table.cell(0, 1).text = "C#, .NET, Node.js"
        else:
            document.add_paragraph(body)
    canvas.save()
    document.save(docx)
    return pdf, docx


def main() -> None:
    """Print cleaned text and save only the two generated samples."""
    outputs = ROOT / "outputs"
    outputs.mkdir(exist_ok=True)
    for path in create_samples(ROOT / "data" / "resumes" / "fictional"):
        text = read_resume(path)  # Both readers apply clean_text before returning.
        kind = path.suffix[1:]
        (outputs / f"sample_{kind}_text.txt").write_text(text, encoding="utf-8")
        print(f"\n{kind.upper()} ({len(text)} characters)\n{text}")


if __name__ == "__main__":
    main()
