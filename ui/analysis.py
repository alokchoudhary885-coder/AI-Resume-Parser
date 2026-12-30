from pathlib import Path

import streamlit as st

from examples.demo_batch import JOB_TEXT
from services import access, jobs
from services.llm_service import LABELS, ProviderError, configured, model_name, use_provider
from ui.candidates import reset_filters
from ui.components import S, goto, mode_button, safe
from ui.workspace import demo_documents, evaluate, screen
from utils.file_reader import extract_text, validate_bytes


def set_description(text):
    S.description = text
    S.jd = text


def update_draft():
    S.description = S.jd


def changed_job():
    return bool(S.live and S.get("job") and S.get("description", S.analyzed_text) != S.analyzed_text)


def discard_edits():
    set_description(S.analyzed_text)
    S.pop("reuse_docs", None)
    st.toast("Original job description restored")


def edit_job():
    goto("New Analysis")
    set_description(S.get("description", S.analyzed_text))
    S.reuse_docs = bool(S.get("analyzed_docs"))


def upload_job():
    access.require_hr()
    file = S.get("jd_upload")
    if file is None:
        return
    try:
        access.check_size(file.getvalue())
        if file.name.lower().endswith(".txt"):
            text = file.getvalue().decode("utf-8-sig")
        else:
            data = validate_bytes(Path(file.name).suffix.lower(), file.getvalue())
            text = extract_text(data)
        if not text.strip() or len(text) > access.limit("MAX_JD_CHARS"):
            raise ValueError
        set_description(text)
    except (OSError, ValueError):
        st.toast("Use a readable job description within the configured limits.")


def analyze(docs, responses, confirm=False):
    with st.status("Validating documents", expanded=True) as status:
        st.write("Local validation complete")
        if S.live:
            st.write(f"Checking job and resume data for {LABELS[S.provider]}")
        def update(index, stage):
            status.update(label=f"File {index} of {len(docs)} · {stage}")

        try:
            with use_provider(S.provider):
                source = (S.provider, model_name(S.provider))
                previous = S if S.live and S.get("analysis_source") == source else None
                result = evaluate(docs, responses=responses, description=S.description,
                                  progress=update, previous=previous)
        except access.LimitReached as error:
            status.update(label="Analysis paused", state="error")
            st.warning(str(error))
            return
        except (ValueError, ProviderError) as error:
            status.update(label="Analysis stopped", state="error")
            reason = str(error) if isinstance(error, ProviderError) else "Invalid job input or response. Check the job description and retry."
            st.error(f"Job parsing failed. {reason}")
            return
        status.update(label="Preparing reports")
        if S.live:
            S.job_id, S.job_version = jobs.save_analysis(
                result, source, S.get("job_id"), S.get("job_version"), confirm=confirm)
            S.setdefault("job_title", result["role"])
            result["role"] = S.job_title
        S.update(result)
        S.analysis_source = source if S.live else None
        S.pop("screened", None)
        S.pop("upload_ids", None)
        S.reuse_docs = False
        S.show_job = False
        S.revision += 1
        reset_filters()
        status.update(label="Reports ready", state="complete")
    goto("Dashboard")
    S.notice = "Analysis complete"
    st.rerun()


def render():
    live = S.live
    if live:
        access.require_hr()
    S.setdefault("description", "" if live else JOB_TEXT)
    if not live and "sample" not in S:
        S.sample = demo_documents()
    with st.container(horizontal=True, vertical_alignment="center"):
        st.caption(f"Live · Selected resumes and job text will be sent to {LABELS[S.provider]}." if live else
                   "Demo Mode · Fixed fictional inputs only.")
        mode_button()
    if live:
        if S.get("job_id"):
            st.text(f"Saving to job #{S.job_id} · {S.job_title}")
        else:
            st.caption("Live analysis saves a new job using the parsed title. Select an existing job in Manage Jobs.")
    left, right = st.columns(2)
    responses = None
    with left, st.container(border=True):
        st.subheader("Job Description")
        if live:
            with st.popover("Upload JD", icon=":material/upload_file:"):
                st.file_uploader("Job description", type=["txt", "pdf", "docx"], key="jd_upload",
                                 max_upload_size=access.limit("MAX_FILE_MB"), on_change=upload_job)
        if "jd" not in S:
            S.jd = S.description
        S.description = st.text_area("Job requirements", key="jd", on_change=update_draft, height=260, disabled=not live,
                                     max_chars=access.limit("MAX_JD_CHARS") if live else None, placeholder="Paste the role, skills and responsibilities…")
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption(f"{len(S.description):,} characters")
            if live:
                st.button("Load example", on_click=set_description, args=(JOB_TEXT,))
                st.button("Clear", on_click=set_description, args=("",))
    with right, st.container(border=True):
        st.subheader("Upload Resumes")
        if live:
            uploads = st.file_uploader("Drop PDF or DOCX resumes", type=["pdf", "docx"],
                                      label_visibility="collapsed", accept_multiple_files=True,
                                      max_upload_size=access.limit("MAX_FILE_MB"), key="uploads")
            try:
                access.check_batch(len(uploads), S.description)
                for upload in uploads:
                    access.check_size(upload.getvalue())
            except access.LimitReached as error:
                st.warning(str(error))
                return
            ids = tuple(f.file_id for f in uploads)
            if ids != S.get("upload_ids"):
                with st.spinner("Validating documents…"):
                    S.screened = screen(((file.name, file.getvalue()) for file in uploads),
                                        S.get("screened") or S.get("analyzed_docs"))
                S.upload_ids = ids
            docs = S.screened
            if S.get("reuse_docs") and not uploads:
                docs = S.analyzed_docs
                st.caption("Using the original batch. Upload files to replace it.")
        else:
            docs, responses = S.sample
            st.caption("Five fictional resumes, a duplicate and an image")
        for name, data, prepared in docs.values():
            label, color = "Validated", "green"
            if isinstance(prepared, dict):
                label = prepared["reason"]
                color = "amber" if "review" in label.lower() else "red"
            st.html(f'<div class="file"><div>{safe(name)}<small>{len(data)/1024:.1f} KB</small></div>'
                    f'<span class="badge {color}">{safe(label)}</span></div>')
    allowed = bool(S.description.strip()) and any(isinstance(value, str) for _, _, value in docs.values())
    if live:
        if not configured(S.provider):
            st.warning(f"Configure {S.provider.upper()}_API_KEY locally to enable live analysis.")
        consent = st.checkbox(f"I have permission to send the job and validated resume text to {LABELS[S.provider]}.", key=f"consent_{S.provider}")
        allowed = allowed and configured(S.provider) and consent
    if changed_job():
        st.warning("Job changed. Previous results are hidden until reanalysis or discard.")
        st.button("Discard edits", on_click=discard_edits)
    confirm = False
    if S.shortlist or (live and S.get("job")):
        confirm = st.checkbox("Replace the current analysis and shortlist", key=f"replace_{S.revision}")
        allowed = allowed and confirm
    st.caption("A new analysis replaces the current results and shortlist.")
    if st.button("Reanalyze Resumes" if changed_job() else "Analyze Resumes", type="primary", icon=":material/auto_awesome:",
                 width="stretch", disabled=not allowed):
        analyze(docs, responses, confirm)
