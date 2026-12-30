"""Manage saved jobs and open them in the existing live workspace."""
import streamlit as st

from services import access, jobs
from ui.components import S, clear, safe


def reset_workspace():
    clear(True)
    S.page = "Manage Jobs"


def open_job(job_id):
    data = jobs.load(job_id)
    clear(True)
    S.update(data)
    if S.get("job"):
        S.page = "Dashboard"
    st.rerun()


def job_card(row):
    job_id, version = row["id"], row["version"]
    key = f"{job_id}_{version}"
    active = S.get("job_id") == job_id
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            label = "Active job" if active else f"Job #{job_id}"
            st.html(f'<div class="eyebrow">{label}</div><h3>{safe(row["title"])}</h3>')
            if st.button("View results" if row["analyzed"] else "Upload resumes",
                         key=f"open_{job_id}", icon=":material/arrow_forward:"):
                if active and S.job_version == version:
                    S.page = "Dashboard" if row["analyzed"] else "New Analysis"
                    st.rerun()
                open_job(job_id)
        st.caption(f'{row["candidates"]} candidates  ·  {row["shortlisted"]} shortlisted')
        with st.expander("Job details and editing"):
            title = st.text_input("Job title", row["title"], key=f"title_{key}")
            description = st.text_area("Job description", row["description"], height=160,
                                       max_chars=access.limit("MAX_JD_CHARS"), key=f"body_{key}")
            replacing = row["analyzed"] and description != row["description"]
            confirm = False
            if replacing:
                st.warning("Changing this description removes the saved analysis and shortlist.")
                confirm = st.checkbox("Clear results and shortlist for this job", key=f"reset_{key}")
            if st.button("Save changes", key=f"edit_{key}", disabled=replacing and not confirm):
                jobs.edit(job_id, version, title, description, confirm=confirm)
                if active:
                    if replacing or S.job_version != version:
                        reset_workspace()
                    else:
                        S.job_title = S.role = title.strip()
                        S.job_version = version + 1
                        S.description = description
                        S.pop("jd", None)
                S.notice = "Job updated"
                st.rerun()
            st.divider()
            remove = st.checkbox("Permanently delete this job, results and shortlist",
                                 key=f"remove_{key}")
            if st.button("Delete job", disabled=not remove, key=f"delete_{key}",
                         icon=":material/delete_outline:"):
                jobs.delete(job_id, version, confirm=remove)
                if active:
                    reset_workspace()
                S.notice = "Job deleted"
                st.rerun()


def render():
    access.require_hr()
    st.caption("Opening a job starts a live workspace and releases current uploads. Saved results stay on this device.")
    with st.expander("Create a job", expanded=False):
        with st.form("new_job"):
            title = st.text_input("Job title", key="new_title")
            description = st.text_area("Job description", height=160, key="new_description",
                                       max_chars=access.limit("MAX_JD_CHARS"))
            if st.form_submit_button("Save job", type="primary"):
                job_id = jobs.create(title, description)
                open_job(job_id)
    rows = jobs.list_jobs()
    if not rows:
        st.info("Create your first job to start reviewing resumes.")
    for row in rows:
        job_card(row)
