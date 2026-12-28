import base64
from functools import lru_cache
from html import escape
from pathlib import Path

import streamlit as st

from services.batch_processor import process_resumes
from services.scoring import WEIGHTS
from services.llm_service import LABELS, ProviderError, check_connection, configured, model_name
from utils.file_reader import MAX_FILE_BYTES, MAX_PAGES

ASSETS = Path(__file__).resolve().parents[1] / "assets"
S = st.session_state
PAGES = {
    "Dashboard": ("grid_view", "Your recruitment overview"),
    "New Analysis": ("add_circle", "Compare resumes against one job description"),
    "Candidates": ("group", "Explore results and review supporting evidence"),
    "Shortlisted": ("bookmark_border", "Your manually saved candidates"),
    "Analytics": ("bar_chart", "Patterns in the current analysis"),
    "Settings": ("settings", "Manage your workspace and preferences"),
}
COLORS = {"Excellent": "green", "Very Good": "blue", "Good": "cyan",
          "Bad": "amber", "Very Bad": "red"}


def safe(value):
    return escape(str(value)) if value is not None and value != "" else "—"


def svg_url(svg):
    data = base64.b64encode(svg.encode()).decode()
    return f"url(data:image/svg+xml;base64,{data})"


def badge(rating):
    return f'<span class="badge {COLORS[rating]}">{safe(rating)}</span>'


def goto(page):
    S.page = page
    S.pop("profile", None)


def toggle_theme():
    S.light = not S.light


def clear(live=None):
    theme, mode, revision = S.light, S.live if live is None else live, S.revision + 1
    provider = S.provider
    S.clear()
    S.provider = provider
    S.update(light=theme, live=mode, revision=revision, page="New Analysis",
             batch=process_resumes_empty(), role="", originals=[], shortlist=set())
    st.toast("Workspace cleared")


def process_resumes_empty():
    from examples.demo_batch import sample_job
    return process_resumes(sample_job(), [])


def mode_button():
    if S.shortlist or (S.live and S.get("job")):
        if not st.checkbox("Confirm clearing this analysis to switch modes", key="confirm_mode"):
            return
    st.button("Switch to demo" if S.live else "Switch to live", on_click=clear,
              args=(not S.live,), icon=":material/swap_horiz:", key="switch_mode")


@lru_cache(maxsize=1)
def stylesheet():
    """Only the public stylesheet and bundled font are shared across sessions."""
    font = base64.b64encode((ASSETS / "inter.woff2").read_bytes()).decode()
    style = (ASSETS / "style.css").read_text(encoding="utf-8")
    return "<style>" + style.replace("INTER_DATA", font) + "</style>"


def shell():
    if "notice" in S:
        st.toast(S.pop("notice"))
    st.html(stylesheet())
    if S.light:
        st.html('<style>body { --mode:light }</style><i id="light-mode" hidden></i>')
    ready = configured(S.provider)
    with st.sidebar:
        logo = (ASSETS / "logo.svg").read_text()
        st.html(f'<div class="brand"><span style="background-image:{svg_url(logo)}"></span>'
                '<div>HireLens <b>AI</b><small>Intelligent Resume Analysis</small></div></div>')
        st.html('<div class="eyebrow navtitle">Workspace</div>')
        for name, (icon, _) in PAGES.items():
            if name == "Settings":
                st.html('<div class="navline"></div>')
            label = f"Shortlisted ({len(S.shortlist)})" if name == "Shortlisted" else name
            st.button(label, icon=f":material/{icon}:", key="nav_" + name.replace(" ", ""),
                      type="primary" if S.page == name else "secondary",
                      on_click=goto, args=(name,), width="stretch")
        status = "API key configured" if ready else "API key missing"
        st.html(f'<div class="workspace"><span class="avatar">HR</span><div>HR Workspace'
                f'<small><i class="dot {"green" if ready else "amber"}"></i>{status}</small></div></div>'
                '<div class="version">HireLens AI &nbsp; v1.0</div>')
    with st.container(horizontal=True, vertical_alignment="center", key="topbar"):
        with st.container():
            st.html(f'<h1>{S.page}</h1><div class="subtitle">{PAGES[S.page][1]}</div>')
        mode, color = ("Live", "green") if S.live else ("Demo", "gold")
        st.html(f'<div class="mode {color}"><i class="dot"></i>{mode} mode</div>', width="content")
        label, icon = ("Dark mode", "dark_mode") if S.light else ("Light mode", "light_mode")
        st.button("", icon=f":material/{icon}:", help=label, key="theme", on_click=toggle_theme)
        st.html('<span class="avatar hr">HR</span>', width="content")


def switch_provider():
    provider = S.provider_picker
    if provider != S.provider:
        S.provider = provider
        if S.live:
            clear()
            S.page = "Settings"


def settings():
    with st.container(border=True):
        st.subheader("AI Provider")
        locked = S.live and S.get("job") is not None
        if locked:
            locked = not st.checkbox("Confirm clearing this analysis to change provider")
        st.selectbox("Select AI Provider", disabled=locked, options=list(LABELS), index=list(LABELS).index(S.provider),
                     format_func=LABELS.get, key="provider_picker", on_change=switch_provider)
        st.caption("Changing providers clears live uploads, results, consent and shortlist.")
        st.write("Active AI Provider", LABELS[S.provider])
        st.text(f"Active Model Name  {model_name(S.provider)}")
        ready = configured(S.provider)
        st.write("API key configured" if ready else "API key missing")
        st.caption("Test Connection requests model metadata only. No documents are sent.")
        if st.button("Test Connection", disabled=not ready):
            try:
                check_connection(S.provider)
                st.success("Connected. Model available.")
            except ProviderError as error:
                st.error(str(error))

    with st.container(border=True):
        st.subheader("Preferences")
        st.write("Light theme" if S.light else "Dark theme")
        st.button("Change theme", on_click=toggle_theme, icon=":material/contrast:")
        st.write(f"Live · Documents are sent to {LABELS[S.provider]} on analysis" if S.live
                 else "Demo · Fictional documents only, offline analysis")
        st.caption("Switching modes clears results, uploads and the shortlist.")
        mode_button()
    with st.container(border=True):
        st.subheader("Analysis rules")
        st.write(f"PDF and DOCX · {MAX_FILE_BYTES // 1048576} MB per file · {MAX_PAGES} PDF pages")
        st.write(" · ".join(f"{k.title()} {v}%" for k, v in WEIGHTS.items()))
        st.caption("Weights adjust for applicable requirements. All hiring decisions stay with HR.")
    with st.container(border=True):
        st.subheader("Session data")
        st.caption("Removes this session’s results, uploads and shortlist. Original files stay on your device.")
        if st.checkbox("Confirm clearing this workspace"):
            st.button("Clear session data", on_click=clear, icon=":material/delete_outline:")
