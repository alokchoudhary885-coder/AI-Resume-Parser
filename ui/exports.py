"""In-memory reports for the current session only."""
import csv
from io import StringIO


def cell(value):
    if isinstance(value, list):
        value = ", ".join(value)
    # Spreadsheet readers may execute formulas even in quoted CSV fields.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def csv_report(rows):
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["Name", "Email", "Phone", "Address", "Education", "Experience (years)",
                     "Status", "Coverage (%)", "Rating", "Matched skills", "Missing skills"])
    for row in rows:
        person = row["candidate_details"]
        values = [person[k] for k in ("name", "email", "phone", "address", "education",
                                      "experience", "status")]
        values.extend([row["score"], row["rating"], row["matched"]["skills"], row["missing"]["skills"]])
        writer.writerow(map(cell, values))
    return stream.getvalue().encode("utf-8-sig")
