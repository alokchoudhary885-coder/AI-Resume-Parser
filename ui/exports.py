"""In-memory reports for the current session only."""
import base64
import csv
import unicodedata
from io import StringIO

import streamlit as st

from services import access


# Streamlit media URLs can outlive a page. Keep live bytes in this session's
# component and create a short-lived download URL only in its browser.
_browser_file = st.components.v2.component(
    "hirelens.private_file",
    html='<button type="button"></button>',
    css="""button{font:inherit;color:inherit;background:transparent;border:1px solid #8899aa77;
            padding:9px 14px;border-radius:10px;cursor:pointer}
            button:hover{border-color:#d4af77}button:disabled{opacity:.45}
            iframe{width:100%;height:540px;border:0}""",
    js="""export default function({parentElement, data}) {
        const button = parentElement.querySelector("button");
        button.textContent = data.label;
        button.disabled = data.disabled;
        const makeURL = () => {
            const bytes = Uint8Array.from(atob(data.content), c => c.charCodeAt(0));
            return URL.createObjectURL(new Blob([bytes], {type:data.mime}));
        };
        if (data.preview) {
            button.hidden = true;
            const frame = document.createElement("iframe");
            frame.title = "Original resume";
            const url = makeURL();
            frame.src = url;
            parentElement.appendChild(frame);
            return () => {frame.remove(); URL.revokeObjectURL(url);};
        }
        button.onclick = () => {
            const link = document.createElement("a");
            link.href = makeURL();
            link.download = data.filename;
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 1000);
        };
    }""",
)


def private_file(label, data, filename, mime, *, preview=False, disabled=False):
    access.require_hr()
    raw = b"" if disabled else data.encode("utf-8") if isinstance(data, str) else data
    _browser_file(data=dict(label=label, filename=filename, mime=mime, preview=preview,
                            disabled=disabled, content=base64.b64encode(raw).decode("ascii")),
                  key=f"private_{label}", width="stretch" if preview else "content")


def download(label, data, filename, mime, **options):
    if st.session_state.live:
        private_file(label, data, filename, mime, disabled=options.get("disabled", False))
    else:
        st.download_button(label, data, filename, mime, **options)


def cell(value):
    if isinstance(value, list):
        value = ", ".join(value)
    # Spreadsheet readers may execute formulas even in quoted CSV fields.
    if isinstance(value, str):
        normalized = unicodedata.normalize("NFKC", value)
        first = next((c for c in normalized if not c.isspace()
                      and unicodedata.category(c) not in ("Cc", "Cf")), "")
        if first in ("=", "+", "-", "@") or value.startswith(("\t", "\r", "\n")):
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
