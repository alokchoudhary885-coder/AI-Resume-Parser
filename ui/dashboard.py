import json
import re

from services import access
from services.llm_service import LABELS, use_provider
from ui.workspace import retry_failed

import streamlit as st

from ui import analysis, candidates, jobs, insights
from ui import exports
from ui.exports import csv_report
from ui.components import S, goto, safe, svg_url

METRICS = [
    ("total_files", "Total Resumes", "blue", "M5 3h10l4 4v14H5z M14 3v6h5 M9 13h6m-6 4h4"),
    ("processed", "Successfully Analyzed", "green", "M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9 M8 12l3 3 6-6"),
    ("duplicates", "Duplicates", "purple", "M9 9h12v12H9z M5 15H3V3h12v2"),
    ("manual_review", "Manual Review", "amber", "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6 M10 7v4m0 2v.1"),
    ("invalid", "Invalid Files", "gold", "M5 3h10l4 4v14H5z M14 3v5h5 M10 12l4 4m0-4-4 4"),
    ("failed", "Failed Files", "red", "M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9 M12 7v6m0 3v.1"),
]


def job_details():
    job = S.job
    with st.container(border=True):
        st.subheader("Job description")
        if job.role != S.role:
            st.text(job.role)
        candidates.chips("Required skills", job.required_skills, "green")
        candidates.chips("Preferred skills", job.preferred_skills, "blue")
        minimum = job.minimum_experience
        st.text("Minimum experience  " + ("Unspecified" if minimum is None else f"{minimum} years"))
        candidates.chips("Education", job.educational_requirements, "purple")
        candidates.chips("Responsibilities", job.responsibilities, "amber")
        st.caption("Original job description")
        st.text(S.analyzed_text)
        st.button("Edit Job Description", on_click=analysis.edit_job)


def render():
    if "profile" in S:
        return candidates.profile(S.profile)
    counts = S.batch["batch_summary"]
    if not counts["total_files"]:
        return jobs.overview()
    with st.container(horizontal=True, vertical_alignment="center"):
        st.html(f'<div class="eyebrow">Current analysis</div><h2>{safe(S.role or "No active analysis")}</h2>')
        if S.get("job") and st.button("View Job Description"):
            S.show_job = not S.get("show_job", False)
        st.button("New analysis", icon=":material/add:", type="primary", on_click=goto, args=("New Analysis",))
    if S.get("show_job") and S.get("job"):
        job_details()
    cards = ""
    colors = ["#83A3FF", "#34D399", "#b7a2ff", "#FBBF24", "#D4AF77", "#FB7185"]
    for (key, label, color, path), stroke in zip(METRICS, colors):
        icon = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                f'stroke="{stroke}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
                f'<path d="{path}"/></svg>')
        cards += (f'<div class="kpi"><div><b>{counts[key]}</b><span class="icon {color}">'
                  f'<i style="background-image:{svg_url(icon)}"></i></span></div>{label}</div>')
    st.html(f'<div class="kpis">{cards}</div>')
    if counts["processed"] and counts["failed"]:
        st.warning(analysis.outcome(counts))
    if counts["processed"]:
        charts = insights.distribution([item["score"] for item in S.batch["batch_results"]])
        st.html(f'<div class="hl-charts">{charts}</div>')
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.html('<h3>Candidate overview</h3>')
                st.button("View all", icon=":material/arrow_forward:", icon_position="right",
                          type="tertiary", on_click=goto, args=("Candidates",))
            candidates.table(list(range(min(counts["processed"], 5))))
    else:
        st.warning("No candidates were analyzed. Review the files below.")
    for key, label in [("review_required", "Manual review"), ("skipped_resumes", "Skipped files"),
                       ("failed_resumes", "Failed files")]:
        records = S.batch[key]
        if records:
            with st.expander(f"{label} · {len(records)}", expanded=key == "failed_resumes"):
                for row in records:
                    stage = f'{safe(row["stage"])} \u00b7 ' if row.get("stage") else ""
                    reason = re.sub(r" Retry after [0-9]+ seconds[.]$", "", row["reason"])
                    st.html(f'<div class="file"><b>{safe(row["file"])}</b>{stage}{safe(reason)}</div>')
    if S.live and S.get("pending"):
        st.caption(f"Retry reuses validated data and sends only unfinished requests to {LABELS[S.provider]} using the original job.")
        if analysis.action_button("Retry Failed Files"):
            with (S._analysis_lock, st.spinner("Retrying failed files"),
                  use_provider(S.provider), analysis.countdown()):
                try:
                    retry_failed(S)
                except access.LimitReached as error:
                    S.notice = str(error)
                    st.rerun()
                S.notice = analysis.outcome(S.batch["batch_summary"])
            st.rerun()
    if counts["total_files"]:

        rows = S.batch["batch_results"]
        skipped = S.batch["skipped_resumes"]
        with st.expander("Export reports"):
            with st.container(horizontal=True):
                exports.download("Download batch reports", json.dumps(S.batch, indent=2), "reports.json",
                                   "application/json", on_click="ignore")
                exports.download("Complete results JSON", json.dumps(rows, indent=2), "results.json",
                                   "application/json", disabled=not rows, on_click="ignore")
                exports.download("Download CSV", csv_report(rows), "results.csv", "text/csv",
                                   disabled=not rows, on_click="ignore")
                exports.download("Skipped files report", json.dumps(skipped, indent=2), "skipped.json",
                                   "application/json", disabled=not skipped, on_click="ignore")
