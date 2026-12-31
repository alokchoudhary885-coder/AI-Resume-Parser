"""Manage saved jobs and open them in the existing live workspace."""
from datetime import datetime, timezone

import streamlit as st

from services import access, jobs
from ui import exports, insights
from ui.components import S, clear, goto, safe


def reset_workspace():
    clear()
    S.page = "Manage Jobs"


def open_job(job_id):
    data = jobs.load(job_id)
    clear()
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
            label = "Active job" if active else ("Reviewed" if row["analyzed"] else "Awaiting resumes")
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
                st.warning("Changing this description moves the analysis and shortlist to history.")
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
            remove = st.checkbox("Permanently delete this job, results, history and shortlist",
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
    rows = jobs.list_jobs()
    with st.expander("Create a job", expanded=not rows):
        with st.form("new_job"):
            title = st.text_input("Job title", placeholder="e.g. Python Developer", key="new_title")
            description = st.text_area("Job description", height=210, placeholder="Describe the role, skills and responsibilities…", key="new_description",
                                       max_chars=access.limit("MAX_JD_CHARS"))
            if st.form_submit_button("Save job", type="primary"):
                job_id = jobs.create(title, description)
                open_job(job_id)
    if rows:
        st.subheader("Saved jobs")
        if len(rows) > 3:
            query = st.text_input("Search jobs", placeholder="Search by job title", type="search",
                                  label_visibility="collapsed", live=True).strip().casefold()
            rows = [row for row in rows if query in row["title"].casefold()]
            if not rows:
                st.info("No jobs match this search.")
        for row in rows:
            job_card(row)
        archives = jobs.archive_list()
        if archives:
            with st.expander("Analysis history"):
                index = st.selectbox("Archived analysis", range(len(archives)),
                                     format_func=lambda i: archive_label(archives[i]))
                item = archives[index]
                if st.checkbox("Prepare private history download"):
                    exports.private_file("Download archived JSON",
                                         jobs.archive_report(item["job_id"], item["version"]),
                                         "analysis-history.json", "application/json")
                days = jobs.retention_days()
                if st.checkbox(f"Delete my archived analyses older than {days} days"):
                    if st.button("Confirm history deletion"):
                        count = jobs.purge_history(confirm=True)
                        S.notice = f"Deleted {count} archived analyses"
                        st.rerun()


def archive_label(row):
    stamp = datetime.fromtimestamp(row["archived_at"], timezone.utc)
    return f'{row["title"]} · Job {row["job_id"]} · v{row["version"]} · {stamp:%Y-%m-%d %H:%M} UTC'


def overview():
    rows = jobs.list_jobs(with_scores=True)
    insights.summary(rows)
    if not rows:
        st.button("Create a job", type="primary", icon=":material/add:", on_click=goto, args=("Manage Jobs",))
        return
    with st.container(horizontal=True, vertical_alignment="center"):
        st.html("<h3>Latest jobs</h3>")
        st.button("All jobs", type="tertiary", on_click=goto, args=("Manage Jobs",), icon=":material/arrow_forward:", icon_position="right")
    for row in rows[:4]:
        with st.container(horizontal=True, vertical_alignment="center", key=f"recent_{row['id']}"):
            st.html(f'<div class="identity"><span class="avatar">{safe(row["title"][:1].upper())}</span>'
                    f'<div><strong>{safe(row["title"])}</strong><small>{row["candidates"]} candidates'
                    f' · {row["shortlisted"]} shortlisted</small></div></div>')
            if st.button("Review" if row["analyzed"] else "Upload resumes", key=f"resume_{row['id']}"):
                open_job(row["id"])
