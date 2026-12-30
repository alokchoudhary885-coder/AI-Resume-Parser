import base64
from functools import lru_cache
from html import escape
from pathlib import Path

import streamlit as st

from services import access
from services.batch_processor import build_batch
from services.scoring import WEIGHTS
from services.llm_service import LABELS, ProviderError, check_connection, configured, model_name
from utils.file_reader import MAX_PAGES

ASSETS = Path(__file__).resolve().parents[1] / "assets"
S = st.session_state
PAGES = {
    "Dashboard": ("grid_view", "Hiring overview"),
    "Manage Jobs": ("work_outline", "Job descriptions, results and shortlists"),
    "New Analysis": ("upload_file", "Compare resumes against one job description"),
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


def clear():
    access.require_hr()
    keep = {key: S[key] for key in ("_owner", "_usage", "provider", "light") if key in S}
    revision = S.revision + 1
    S.clear()
    S.update(keep)
    S.update(live=True, revision=revision, page="New Analysis",
             batch=process_resumes_empty(), role="", originals=[], shortlist=set())


def process_resumes_empty():
    return build_batch([], [], [], [], [])


@lru_cache(maxsize=1)
def stylesheet():
    """Only the public stylesheet and bundled font are shared across sessions."""
    font = base64.b64encode((ASSETS / "inter.woff2").read_bytes()).decode()
    style = (ASSETS / "style.css").read_text(encoding="utf-8")
    landscape = svg_url((ASSETS / "ridge.svg").read_text())
    return "<style>" + style.replace("INTER_DATA", font).replace("RIDGE_ART", landscape) + "</style>"


def logout():
    S.clear()
    if st.user.get("is_logged_in"):
        st.logout()


def gate():
    """Bind workspace data to the verified account across reruns."""
    owner = access.identity()
    if S.get("_owner") != owner or (not owner and S.get("live")):
        S.clear()
    if owner:
        S._owner = owner
        return

    st.html(stylesheet())
    with st.container(key="gate"):
        logo = (ASSETS / "logo.svg").read_text()
        st.html(f'<div class="welcome"><span style="background-image:{svg_url(logo)}"></span>'
                '<h1>HireLens</h1><p>Sign in to your hiring workspace</p></div>')
        if st.user.get("is_logged_in"):
            st.warning("HR access unavailable. Check account approval or sign in again.")
            st.button("Sign out", on_click=logout, width="stretch")
        else:
            ready = access.google_ready()
            if st.button("Sign in with Google", type="primary", width="stretch", disabled=not ready):
                st.login()
            if not ready:
                st.caption("Google sign-in requires administrator setup.")
    st.stop()


def fullscreen_toggle():
    # Only static, bundled markup may run JavaScript. Keep user data out of this element.
    st.html(ASSETS / "fullscreen.html", width="content", unsafe_allow_javascript=True)


def shell():
    if "notice" in S:
        st.toast(S.pop("notice"))
    st.html(stylesheet())
    if S.light:
        st.html('<style>body { --mode:light }</style><i id="light-mode" hidden></i>')
    with st.sidebar:
        logo = (ASSETS / "logo.svg").read_text()
        st.html(f'<div class="brand"><span style="background-image:{svg_url(logo)}"></span>'
                '<div>HireLens</div></div>')
        st.html('<div class="eyebrow navtitle">Recruitment</div>')
        for name, (icon, _) in PAGES.items():
            if name == "Settings":
                st.html('<div class="navline"></div>')
            label = f"Shortlisted ({len(S.shortlist)})" if name == "Shortlisted" else name
            st.button(label, icon=f":material/{icon}:", key="nav_" + name.replace(" ", ""),
                      type="primary" if S.page == name else "secondary",
                      on_click=goto, args=(name,), width="stretch")
        name = st.user.get("name") or "Recruiter"
        initials = "".join(w[0] for w in name.split()[:2]).upper()
        st.html(f'<div class="workspace"><span class="avatar">{safe(initials)}</span>'
                f'<div>{safe(name)}<small>Hiring team</small></div></div>')
        st.button("Log out", icon=":material/logout:", key="logout", on_click=logout, width="stretch")
    with st.container(horizontal=True, vertical_alignment="center", key="topbar"):
        with st.container():
            context = S.get("job_title") if S.page not in ("Dashboard", "Manage Jobs", "Settings") else None
            subtitle = safe(context) if context else PAGES[S.page][1]
            st.html(f'<h1>{S.page}</h1><div class="subtitle">{subtitle}</div>')
        fullscreen_toggle()
        label, icon = ("Dark mode", "dark_mode") if S.light else ("Light mode", "light_mode")
        st.button("", icon=f":material/{icon}:", help=label, key="theme", on_click=toggle_theme)


def switch_provider():
    access.require_hr()
    provider = S.provider_picker
    if provider != S.provider:
        S.provider = provider
        if S.live:
            clear()
            S.page = "Settings"


def provider_settings():
    access.require_hr()
    with st.container(border=True):
        st.subheader("AI Provider")
        locked = S.live and S.get("job") is not None
        if locked:
            locked = not st.checkbox("Confirm clearing this analysis to change provider")
        st.selectbox("Select AI Provider", disabled=locked, options=list(LABELS), index=list(LABELS).index(S.provider),
                     format_func=LABELS.get, key="provider_picker", on_change=switch_provider)
        st.caption("Changing providers closes the current workspace. Reopen saved jobs in Manage Jobs.")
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


def settings():
    provider_settings()
    with st.expander("Analysis rules"):
        st.write(f"PDF and DOCX · {access.limit('MAX_FILE_MB')} MB per file · {MAX_PAGES} PDF pages")
        st.write(" · ".join(f"{k.title()} {v}%" for k, v in WEIGHTS.items()))
        st.caption("Weights adjust for applicable requirements. All hiring decisions stay with HR.")
    with st.container(border=True):
        st.subheader("Session data")
        st.caption("Removes this session’s results, uploads and shortlist. Saved jobs remain in Manage Jobs.")
        if st.checkbox("Confirm clearing this workspace"):
            st.button("Clear session data", on_click=clear, icon=":material/delete_outline:")
