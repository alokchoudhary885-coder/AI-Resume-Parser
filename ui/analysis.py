from pathlib import Path
from threading import Lock

import streamlit as st

from services import access, jobs
from services.llm_service import (LABELS, ProviderError, configured, model_name,
                                  remaining_seconds, show_countdown, use_provider)
from ui.candidates import reset_filters
from ui.components import S, goto, safe
from ui.workspace import evaluate, screen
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


def outcome(counts):
    processed, failed = counts["processed"], counts["failed"]
    if not processed:
        return f"Analysis failed. No candidates analyzed. {failed} failed."
    if failed:
        return f"Partial success. {processed} analyzed, {failed} failed."
    skipped = counts["total_files"] - processed
    return f"Analysis complete. {processed} analyzed, {skipped} skipped or awaiting review."


def countdown():
    slot = st.empty()

    def update(seconds):
        if seconds:
            slot.info(f"{LABELS[S.provider]} paused. Automatic retry in {seconds}s.")
        else:
            slot.empty()

    return show_countdown(update)


@st.fragment(run_every=1)
def cooldown_timer(provider):
    seconds = remaining_seconds(provider)
    if not seconds:
        st.rerun()
    st.warning(f"{LABELS[provider]} paused. Retry available in {seconds}s.")


def action_button(label, **kwargs):
    """Only explicit clicks start work. Timer ticks never submit a request."""
    paused = remaining_seconds(S.provider) > 0
    if paused:
        cooldown_timer(S.provider)
    lock = S.setdefault("_analysis_lock", Lock())
    disabled = kwargs.pop("disabled", False) or paused or lock.locked()
    slot = st.empty()
    if disabled:
        slot.button(label, key=f"paused_{S.revision}", disabled=True, **kwargs)
        return False
    if slot.button(label, key=f"run_{S.revision}", **kwargs):
        slot.button(label, key=f"busy_{S.revision}", disabled=True, **kwargs)
        return True
    return False


def analyze(docs, confirm=False):
    if S.live:
        jobs.check_storage()
    with st.status("Validating documents", expanded=True) as status:
        st.write("Local validation complete")
        if S.live:
            st.write(f"Checking job and resume data for {LABELS[S.provider]}")
        def update(index, stage):
            status.update(label=f"File {index} of {len(docs)} · {stage}")

        try:
            with use_provider(S.provider), countdown():
                source = (S.provider, model_name(S.provider))
                previous = S if S.live and S.get("analysis_source") == source else None
                signature = (source, S.description, tuple((k, v[2]) for k, v in docs.items()))
                if S.get("_run_signature") != signature:
                    S._run_signature = signature
                    S._checkpoint = {}
                result = evaluate(docs, description=S.description, checkpoint=S._checkpoint,
                                  progress=update, previous=previous)
        except access.LimitReached as error:
            status.update(label="Analysis paused", state="error")
            S.notice = str(error)
            st.rerun()
        except (ValueError, ProviderError) as error:
            status.update(label="Analysis stopped", state="error")
            reason = str(error) if isinstance(error, ProviderError) else "Invalid job input or response. Check the job description and retry."
            S.analysis_error = f"Job parsing failed. {reason}"
            st.rerun()
        status.update(label="Preparing reports")
        if S.live:
            # Keep the previous saved review intact if a replacement is interrupted.
            preserve = result["pending"] and S.batch["batch_results"]
            target = None if preserve else S.get("job_id")
            S.job_id, S.job_version = jobs.save_analysis(
                result, source, target, S.get("job_version"), confirm=confirm)
            if preserve:
                S.job_title = result["role"]
            S.setdefault("job_title", result["role"])
            result["role"] = S.job_title
        S.update(result)
        S.pop("_checkpoint", None)
        S.pop("_run_signature", None)
        S.analysis_source = source if S.live else None
        S.pop("screened", None)
        S.pop("upload_ids", None)
        S.reuse_docs = False
        S.show_job = False
        S.revision += 1
        reset_filters()
        counts = result["batch"]["batch_summary"]
        status.update(label=outcome(counts), state="error" if counts["failed"] else "complete")
    goto("Dashboard")
    S.notice = outcome(counts)
    if S.live and preserve:
        S.notice += " Previous results and shortlist remain in Manage Jobs."
    st.rerun()


def render():
    access.require_hr()
    S.setdefault("description", "")
    left, right = st.columns(2)
    with left, st.container(border=True):
        st.subheader("Job description")
        with st.popover("Upload JD", icon=":material/upload_file:"):
            st.file_uploader("Job description", type=["txt", "pdf", "docx"], key="jd_upload",
                             max_upload_size=access.limit("MAX_FILE_MB"), on_change=upload_job)
        if "jd" not in S:
            S.jd = S.description
        S.description = st.text_area("Job requirements", key="jd", on_change=update_draft, height=260, label_visibility="collapsed",
                                     max_chars=access.limit("MAX_JD_CHARS"), placeholder="Paste the role, skills and responsibilities…")
    with right, st.container(border=True):
        st.subheader("Resumes")
        st.caption(f"PDF or DOCX · Up to {access.limit('MAX_FILE_MB')} MB each")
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
        for name, data, prepared in docs.values():
            label, color = "Validated", "green"
            if isinstance(prepared, dict):
                label = prepared["reason"]
                color = "amber" if "review" in label.lower() else "red"
            st.html(f'<div class="file"><div>{safe(name)}<small>{len(data)/1024:.1f} KB</small></div>'
                    f'<span class="badge {color}">{safe(label)}</span></div>')
    allowed = bool(S.description.strip()) and any(isinstance(value, str) for _, _, value in docs.values())
    if not configured(S.provider):
        st.warning(f"Configure {S.provider.upper()}_API_KEY locally to enable live analysis.")
    consent = st.checkbox(f"I have permission to send the job and validated resume text to {LABELS[S.provider]}.", key=f"consent_{S.provider}")
    allowed = allowed and configured(S.provider) and consent
    if changed_job():
        st.warning("Job changed. Previous results are hidden until reanalysis or discard.")
        st.button("Discard edits", on_click=discard_edits)
    if "analysis_error" in S:
        st.error(S.pop("analysis_error"))
    confirm = False
    if S.shortlist or S.get("job"):
        confirm = st.checkbox("Replace the current analysis and shortlist", key=f"replace_{S.revision}")
        st.caption("Replaced results and shortlists remain in Manage Jobs under Analysis history.")
        allowed = allowed and confirm
    if action_button("Reanalyze Resumes" if changed_job() else "Analyze Resumes", type="primary", icon=":material/arrow_forward:",
                 width="stretch", disabled=not allowed):
        with S._analysis_lock:
            analyze(docs, confirm)
