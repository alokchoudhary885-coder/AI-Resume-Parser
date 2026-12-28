"""Run with streamlit run app.py."""

import streamlit as st

from services.llm_service import default_provider
from ui import analysis, analytics, candidates, components, dashboard
from ui.workspace import demo_documents, evaluate

st.set_page_config(page_title="HireLens AI · Intelligent Resume Analysis", layout="wide",
                   page_icon=components.ASSETS / "logo.svg", initial_sidebar_state="expanded")

state = st.session_state
if "provider" not in state:
    state.provider = default_provider()
state.setdefault("page", "Dashboard")
state.setdefault("light", False)
state.setdefault("live", False)
state.setdefault("revision", 0)
if "batch" not in state:
    with st.spinner("Preparing fictional workspace…"):
        docs, responses = demo_documents()
        state.update(evaluate(docs, responses=responses))

components.shell()
pages = {
    "Dashboard": dashboard.render,
    "New Analysis": analysis.render,
    "Candidates": candidates.render,
    "Shortlisted": candidates.shortlisted,
    "Analytics": analytics.render,
    "Settings": components.settings,
}
pages[state.page]()
