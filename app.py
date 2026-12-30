"""Run with streamlit run app.py."""

import streamlit as st

from services import access
from services.llm_service import default_provider
from ui import analysis, analytics, candidates, components, dashboard
from ui.workspace import demo_documents, evaluate

st.set_page_config(page_title="HireLens AI · Intelligent Resume Analysis", layout="wide",
                   page_icon=components.ASSETS / "logo.svg", initial_sidebar_state="expanded")

components.gate()
state = st.session_state
if "provider" not in state:
    state.provider = default_provider() if access.identity() else "groq"
state.setdefault("page", "Dashboard")
state.setdefault("light", False)
state.setdefault("live", False)
state.setdefault("revision", 0)
if "batch" not in state:
    with st.spinner("Preparing fictional workspace…"):
        state.sample = demo_documents()
        docs, responses = state.sample
        state.update(evaluate(docs, responses=responses))

# Keep filter values while a profile or another page hides the widgets.
for key in candidates.FILTERS:
    if key in state:
        state[key] = state[key]

components.shell()
pages = {
    "Dashboard": dashboard.render,
    "New Analysis": analysis.render,
    "Candidates": candidates.render,
    "Shortlisted": candidates.shortlisted,
    "Analytics": analytics.render,
    "Settings": components.settings,
}
if analysis.changed_job() and state.page not in ("New Analysis", "Settings"):
    st.warning("Job description changed. Reanalyze or discard the edits to review results.")
    st.button("Review edits", on_click=components.goto, args=("New Analysis",))
    st.button("Discard edits", on_click=analysis.discard_edits)
else:
    try:
        if state.live:
            access.require_hr()
        pages[state.page]()
    except access.AccessDenied:
        state.clear()
        st.warning("HR authorization expired. Sign in again.")
        st.stop()
