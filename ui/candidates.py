import json
import math
import re
from urllib.parse import quote

import streamlit as st

from services import access, jobs
from ui import exports
from ui.exports import csv_report
from ui.components import COLORS, S, badge, goto, safe

FILTERS = ("search", "years", "skills_filter", "rating_filter", "sort", "offset",
           "education_filter", "shortlist_filter", "experience_range", "coverage_range")


def reset_filters():
    for key in FILTERS:
        S.pop(key, None)


def details(person):
    name = person["name"] or "Unnamed candidate"
    initials = "".join(word[0] for word in name.split()[:2]).upper()
    years = person["experience"]
    return safe(name), safe(initials), f"{years:g} yr" if years is not None else "Unknown"


def toggle(index):
    saved = index in S.shortlist
    updated = S.shortlist.symmetric_difference({index})
    if S.live and S.get("job_id"):
        try:
            S.job_version = jobs.save_shortlist(S.job_id, S.job_version, updated)
        except (jobs.JobError, access.AccessDenied):
            S.notice = "Shortlist not saved. Reopen the job in Manage Jobs."
            return
    S.shortlist = updated
    st.toast("Removed from shortlist" if saved else "Added to shortlist")


def save_button(index, compact=False):
    saved = index in S.shortlist
    label = "Remove from shortlist" if saved else "Shortlist"
    icon = "bookmark" if saved else "bookmark_border"
    st.button("" if compact else label, icon=f":material/{icon}:", help=label,
              key=f"save_{index}", on_click=toggle, args=(index,), type="primary" if saved else "secondary")


def open_profile(index):
    S.profile = index


def table(indices):
    st.html('<div class="person labels"><span>Candidate</span><span>Experience</span>'
            '<span>Education</span><span>Coverage</span><span>Rating</span></div>')
    for i in indices:
        row = S.batch["batch_results"][i]
        person = row["candidate_details"]
        name, initials, years = details(person)
        degree, score = safe(", ".join(person["education"])), row["score"]
        with st.container(horizontal=True, vertical_alignment="center", key=f"row_{i}"):
            st.html(f'<div class="person"><div class="identity"><span class="avatar tone{i%4}">{initials}</span>'
                    f'<strong>{name}</strong></div><span>{years}</span><span>{degree}</span>'
                    f'<div class="score">{score:g}%<div><i style="width:{score}%"></i></div></div>'
                    f'<div>{badge(row["rating"])}</div></div>')
            st.button("View details", key=f"view_{i}", on_click=open_profile, args=(i,))
            save_button(i, True)


copy_contacts = st.components.v2.component(
    "hirelens.copy_contacts",
    html='<button>Copy phone</button> <button>Copy email</button> <span role="status"></span>',
    css="""button{background:transparent;border:1px solid #8899aa77;border-radius:10px;
            padding:8px 14px;color:inherit;cursor:pointer;font:inherit}
            button:disabled{opacity:.45;cursor:default}button:hover{border-color:#d4af77}""",
    js="""export default function({parentElement, data}) {
        const status = parentElement.querySelector("span");
        parentElement.querySelectorAll("button").forEach((button, i) => {
            button.disabled = !data[i];
            button.onclick = async () => {
                try {
                    await navigator.clipboard.writeText(data[i]);
                    status.textContent = i ? "Email copied" : "Phone copied";
                } catch {
                    status.textContent = "Clipboard unavailable. Select the text above.";
                }
            };
        });
    }""",
)


def contact_links(person):
    phone = re.sub(r"[\s().-]", "", person["phone"] or "")
    email = person["email"] or ""
    call = "tel:" + phone if re.fullmatch(r"\+?[0-9]{5,15}", phone) else None
    mail = "mailto:" + quote(email, safe="@.") if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) else None
    return call, mail


def contact(person, index):
    if not access.identity():
        return
    call, mail = contact_links(person)
    for label, url, icon in [("Call", call, "call"), ("Email", mail, "mail")]:
        if url:
            st.link_button(label, url, icon=f":material/{icon}:")
        else:
            st.button(label, disabled=True, key=f"{label}_{index}", icon=f":material/{icon}:")


def chips(label, items, color):
    tags = "".join(f'<span class="badge {color}">{safe(item)}</span>' for item in items)
    st.html(f'<div class="chips"><small>{label}</small>{tags or "—"}</div>')


def download_name(filename):
    # Remove path separators, controls and bidirectional override characters.
    return re.sub(r"[^\w .()-]", "_", filename).strip(" .") or "resume"


def profile(i):
    if S.live:
        access.require_hr()
    row = S.batch["batch_results"][i]
    match = S.batch["batch_evidence"][i]["matching"]
    person = row["candidate_details"]
    score = row["score"]
    name, _, years = details(person)
    st.button("Back to " + S.page.lower(), icon=":material/arrow_back:", on_click=goto, args=(S.page,))
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.html(f'<div class="identity"><div class="ring" style="--fill:{score}%"><b>{score:g}%</b></div>'
                    f'<div><h2>{name}</h2><small>Requirement coverage</small>{badge(row["rating"])}</div></div>')
            save_button(i)
        chips("Resume skills", S.terms[i]["skills"], "blue")
        chips("Matched skills", row["matched"]["skills"], "green")
        chips("Missing skill evidence", row["missing"]["skills"], "red")
        sections = ["required_skills", "preferred_skills", "educational_requirements", "responsibilities"]
        for group, color in [("partial_matches", "amber"), ("unclear", "purple")]:
            items = [entry["requirement"] for section in sections for entry in match[section][group]]
            if items:
                chips(group.replace("_", " ").title(), items, color)
    with st.container(border=True):
        st.subheader("Requirement evidence")
        experience = match["experience"]
        st.caption("Verify partial matches, unclear evidence and experience gaps before deciding.")
        st.html(f'<b>Experience &middot; {safe(experience["comparison"]["match_status"])}</b><p>{safe(experience["comparison"]["explanation"])}</p>')
        for role in experience["relevant_roles"]:
            st.html(f'<small>{safe(role["role"])}</small>{safe(role["supporting_evidence"])}')
        for gap in experience["gaps_or_uncertainties"]:
            st.html(f"<small>{safe(gap)}</small>")
        for section in sections + ["relevant_project_evidence", "relevant_certification_evidence"]:
            data = match[section]
            entries = [x for group in data.values() for x in group] if isinstance(data, dict) else data
            label = section.replace("relevant_", "").replace("_", " ").title()
            with st.expander(f"{label} · {len(entries)}"):
                if not entries:
                    st.caption("No items documented for this section.")
                for entry in entries:
                    st.html(f'<strong>{safe(entry["requirement"])}</strong> · {safe(entry["match_status"])}'
                            f'<small>{safe(entry["supporting_evidence"] or entry["explanation"])}</small>')
    with st.expander("Raw JSON"):
        st.json(row)
        st.json(match, expanded=False)
    with st.container(border=True):
        st.subheader("Contact & background")
        fields = [("Name", name), ("Phone", safe(person["phone"])), ("Email", safe(person["email"])),
                  ("Address", safe(person["address"])), ("Experience", years),
                  ("Education", safe(", ".join(person["education"])))]
        st.html('<div class="contacts">' + "".join(f"<div><small>{k}</small>{v}</div>" for k, v in fields) + "</div>")
        with st.container(horizontal=True):
            contact(person, i)
            exports.download("Candidate JSON", json.dumps(row, indent=2), "candidate.json",
                               "application/json", icon=":material/download:", on_click="ignore")
            if not S.originals:
                st.caption("Original resumes are available only during the upload session.")
            else:
                filename, data, text = S.originals[i]
                mime = ("application/pdf" if filename.lower().endswith(".pdf") else
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                exports.download("Original resume", data, download_name(filename), mime, icon=":material/description:", on_click="ignore")
        call, mail = contact_links(person)
        if access.identity():
            copy_contacts(data=[person["phone"] if call else None, person["email"] if mail else None], key=f"copy_{i}")
        if S.originals and filename.lower().endswith(".pdf") and st.checkbox("View original PDF"):
            if S.live:
                exports.private_file("Preview PDF", data, "resume.pdf", "application/pdf", preview=True)
            else:
                st.pdf(data, alt="Original resume")
        if S.originals and filename.lower().endswith(".docx"):
            with st.expander("View resume text"):
                st.text(text)


def render():
    if "profile" in S:
        return profile(S.profile)
    rows = S.batch["batch_results"]
    if not rows:
        st.info("Run an analysis to review candidates here.")
        return
    def options(field):
        values = {v.casefold(): v for terms in S.terms for v in terms[field]}
        return sorted(values.values(), key=str.casefold)

    max_years = max(row["candidate_details"]["experience"] or 0 for row in rows)
    maximum = float(max(10, math.ceil(max_years)))
    with st.container(border=True):
        a, b, c = st.columns([2, 1, 1])
        search = a.text_input("Search", placeholder="Name, qualification or skill", key="search",
                              live=True, type="search").strip().casefold()
        years = b.selectbox("Experience", ["Any", "Fresher", "Experienced", "Under 2 years",
                                           "2+ years", "Unknown"], key="years")
        rating = c.selectbox("Rating", ["All", *COLORS], key="rating_filter")
        a, b, c = st.columns(3)
        skills = a.multiselect("Skills (all selected)", options("skills"), key="skills_filter")
        education = b.multiselect("Education", options("education"), key="education_filter")
        saved = c.selectbox("Shortlist", ["All", "Shortlisted", "Not shortlisted"], key="shortlist_filter")
        a, b = st.columns(2)
        experience = a.slider("Experience range (years)", 0.0, maximum, (0.0, maximum),
                              step=0.1, key="experience_range")
        coverage = b.slider("Requirement coverage (%)", 0, 100, (0, 100), key="coverage_range")
        a, b = st.columns([2, 1], vertical_alignment="bottom")
        order = a.selectbox("Sort by", ["Input order", "Name", "Name ↓", "Coverage ↓",
                            "Coverage ↑", "Experience ↓", "Experience ↑"], key="sort")
        b.button("Reset filters", icon=":material/restart_alt:", on_click=reset_filters)
    wanted_skills = set(map(str.casefold, skills))
    wanted_degrees = set(map(str.casefold, education))
    found = []
    for i, row in enumerate(rows):
        p, terms = row["candidate_details"], S.terms[i]
        n = p["experience"]
        fields = [p["name"] or "", *terms["skills"], *terms["education"]]
        if search and not any(search in value.casefold() for value in fields):
            continue
        if not wanted_skills.issubset(map(str.casefold, terms["skills"])):
            continue
        if wanted_degrees and not wanted_degrees.intersection(map(str.casefold, terms["education"])):
            continue
        if rating not in ("All", row["rating"]) or not coverage[0] <= row["score"] <= coverage[1]:
            continue
        if saved != "All" and (i in S.shortlist) != (saved == "Shortlisted"):
            continue
        if experience != (0.0, maximum) and (n is None or not experience[0] <= n <= experience[1]):
            continue
        if years in ("Fresher", "Experienced") and years != p["status"]:
            continue
        if years == "Unknown" and n is not None and p["status"] != "Unknown":
            continue
        if years == "Under 2 years" and (n is None or n >= 2):
            continue
        if years == "2+ years" and (n is None or n < 2):
            continue
        found.append(i)
    descending = order.endswith("↓")
    if order.startswith("Name"):
        found.sort(key=lambda i: (rows[i]["candidate_details"]["name"] or "").casefold(), reverse=descending)
    elif order.startswith("Coverage"):
        found.sort(key=lambda i: rows[i]["score"], reverse=descending)
    elif order.startswith("Experience"):
        def by_experience(i):
            value = rows[i]["candidate_details"]["experience"]
            return (value is None, (value or 0) * (-1 if descending else 1))
        found.sort(key=by_experience)
    criteria = tuple(S.get(key) for key in FILTERS if key != "offset")
    if S.get("criteria") != criteria:
        S.offset = 0
        S.criteria = criteria
    if not found:
        st.info("No matches. Try resetting the filters.")
        return
    page_size = 4
    pages = (len(found) + page_size - 1) // page_size
    S.offset = min(S.get("offset", 0), pages - 1)
    start = S.offset * page_size
    with st.container(border=True):
        table(found[start:start + page_size])
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption(f"{len(found)} candidates · Page {S.offset+1} of {pages}")
            st.button("Previous", disabled=not start, on_click=move, args=(-1,))
            st.button("Next", disabled=S.offset+1 >= pages, on_click=move, args=(1,))


def move(delta):
    S.offset += delta


def move_saved(delta):
    S.saved_page += delta


def shortlisted():
    if "profile" in S:
        return profile(S.profile)
    if not S.shortlist:
        st.info("Use the bookmark on a candidate to save their profile here.")
        st.button("Browse candidates", on_click=goto, args=("Candidates",))
        return
    st.subheader(f"Shortlisted candidates ({len(S.shortlist)})")
    indices = sorted(S.shortlist)
    selected = [S.batch["batch_results"][i] for i in indices]
    size = 6
    pages = (len(indices) + size - 1) // size
    S.saved_page = min(S.get("saved_page", 0), pages - 1)
    start = S.saved_page * size
    for i in indices[start:start + size]:
        row = S.batch["batch_results"][i]
        p = row["candidate_details"]
        name, initials, years = details(p)
        with st.container(border=True):
            st.html(f'<div class="identity"><span class="avatar">{initials}</span><h3>{name}</h3>'
                    f'{years} · {row["score"]:g}% coverage {badge(row["rating"])}</div>')
            with st.container(horizontal=True):
                st.button("View profile", key=f"view_{i}", on_click=open_profile, args=(i,))
                contact(p, i)
                save_button(i)
    if pages > 1:
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption(f"Page {S.saved_page + 1} of {pages}")
            st.button("Previous", disabled=not start, on_click=move_saved, args=(-1,))
            st.button("Next", disabled=S.saved_page + 1 >= pages, on_click=move_saved, args=(1,))
    exports.download("Download shortlisted summaries", json.dumps(selected, indent=2),
                       "shortlist.json", "application/json", on_click="ignore")
    exports.download("Download shortlisted CSV", csv_report(selected), "shortlist.csv",
                       "text/csv", on_click="ignore")
