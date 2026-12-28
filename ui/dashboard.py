import json

from services.llm_service import LABELS, use_provider
from ui.workspace import retry_failed

import streamlit as st

from ui import analytics, candidates
from ui.components import S, goto, safe, svg_url

METRICS = [
    ("total_files", "Total Resumes", "blue", "M5 3h10l4 4v14H5z M14 3v6h5 M9 13h6m-6 4h4"),
    ("processed", "Successfully Analyzed", "green", "M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9 M8 12l3 3 6-6"),
    ("duplicates", "Duplicates", "purple", "M9 9h12v12H9z M5 15H3V3h12v2"),
    ("manual_review", "Manual Review", "amber", "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6 M10 7v4m0 2v.1"),
    ("invalid", "Invalid Files", "gold", "M5 3h10l4 4v14H5z M14 3v5h5 M10 12l4 4m0-4-4 4"),
    ("failed", "Failed Files", "red", "M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9 M12 7v6m0 3v.1"),
]


def render():
    if "profile" in S:
        return candidates.profile(S.profile)
    counts = S.batch["batch_summary"]
    with st.container(horizontal=True, vertical_alignment="center"):
        st.html(f'<div class="eyebrow">Current analysis</div><h2>{safe(S.role or "No active analysis")}</h2>')
        st.button("New analysis", icon=":material/add:", type="primary", on_click=goto, args=("New Analysis",))
    cards = ""
    colors = ["#83A3FF", "#34D399", "#b7a2ff", "#FBBF24", "#D4AF77", "#FB7185"]
    for (key, label, color, path), stroke in zip(METRICS, colors):
        icon = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                f'stroke="{stroke}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
                f'<path d="{path}"/></svg>')
        cards += (f'<div class="kpi"><div><b>{counts[key]}</b><span class="icon {color}">'
                  f'<i style="background-image:{svg_url(icon)}"></i></span></div>{label}</div>')
    st.html(f'<div class="kpis">{cards}</div>')
    if counts["processed"]:
        analytics.overview()
        with st.container(border=True):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.html('<h3>Candidate overview</h3>')
                st.button("View all", icon=":material/arrow_forward:", icon_position="right",
                          type="tertiary", on_click=goto, args=("Candidates",))
            candidates.table(list(range(min(counts["processed"], 5))))
    else:
        st.info("Open New Analysis to get started.")
    for key, label in [("review_required", "Manual review"), ("skipped_resumes", "Skipped files"),
                       ("failed_resumes", "Failed files")]:
        records = S.batch[key]
        if records:
            with st.expander(f"{label} · {len(records)}"):
                for row in records:
                    st.html(f'<div class="file"><b>{safe(row["file"])}</b>{safe(row["reason"])}</div>')
    if S.live and S.get("pending"):
        st.caption(f"Retry sends failed files only to {LABELS[S.provider]} using the original job.")
        if st.button("Retry Failed Files"):
            with st.spinner("Retrying failed files"), use_provider(S.provider):
                retry_failed(S)
            st.rerun()
    if counts["total_files"]:
        st.download_button("Download batch reports", json.dumps(S.batch, indent=2), "reports.json",
                           "application/json", icon=":material/download:", on_click="ignore")
