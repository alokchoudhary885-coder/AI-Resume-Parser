import json
import re
from urllib.parse import quote

import streamlit as st

from ui.components import COLORS, S, badge, goto, safe

FILTERS = ("search", "years", "skills_filter", "rating_filter", "sort", "offset")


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
    if saved:
        S.shortlist.remove(index)
    else:
        S.shortlist.add(index)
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


def contact(person):
    phone = re.sub(r"[^0-9+]", "", person["phone"] or "")
    email = person["email"] or ""
    if phone:
        st.link_button("Call", "tel:" + phone, icon=":material/call:")
    if email:
        st.link_button("Email", "mailto:" + quote(email, safe="@."), icon=":material/mail:")


def chips(label, items, color):
    tags = "".join(f'<span class="badge {color}">{safe(item)}</span>' for item in items)
    st.html(f'<div class="chips"><small>{label}</small>{tags or "—"}</div>')


def profile(i):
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
        st.html(f'<b>Experience</b><p>{safe(experience["comparison"]["explanation"])}</p>')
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
            contact(person)
            st.download_button("Candidate JSON", json.dumps(row, indent=2), "candidate.json",
                               "application/json", icon=":material/download:", on_click="ignore")
            filename, data, text = S.originals[i]
            st.download_button("Original resume", data, filename, icon=":material/description:", on_click="ignore")
        if filename.lower().endswith(".pdf") and st.checkbox("View original PDF"):
            st.pdf(data)
        if filename.lower().endswith(".docx"):
            with st.expander("View resume text"):
                st.text(text)


def render():
    if "profile" in S:
        return profile(S.profile)
    rows = S.batch["batch_results"]
    if not rows:
        st.info("Run an analysis to review candidates here.")
        return
    options = sorted({s for row in rows for s in row["matched"]["skills"]})
    with st.container(border=True):
        a, b, c = st.columns([2, 1, 1])
        search = a.text_input("Search", placeholder="Name, degree or matched skill", key="search").casefold()
        years = b.selectbox("Experience", ["Any", "Fresher", "Under 2 years", "2+ years", "Unknown"], key="years")
        rating = c.selectbox("Rating", ["All", *COLORS], key="rating_filter")
        a, b, c = st.columns([2, 1, 1], vertical_alignment="bottom")
        skills = a.multiselect("Matched skills", options, key="skills_filter")
        order = b.selectbox("Sort by", ["Input order", "Name", "Coverage ↓", "Coverage ↑", "Experience ↓"], key="sort")
        c.button("Reset filters", icon=":material/restart_alt:", on_click=reset_filters)
    found = []
    for i, row in enumerate(rows):
        p, documented = row["candidate_details"], row["matched"]["skills"]
        n = p["experience"]
        if search not in " ".join([p["name"] or "", *p["education"], *documented]).casefold():
            continue
        if not set(skills).issubset(documented) or rating not in ("All", row["rating"]):
            continue
        if {"Any": True, "Fresher": p["status"] == "Fresher", "Under 2 years": n is not None and n < 2,
            "2+ years": n is not None and n >= 2, "Unknown": n is None}[years]:
            found.append(i)
    if order == "Name":
        found.sort(key=lambda i: (rows[i]["candidate_details"]["name"] or "").casefold())
    elif order.startswith("Coverage"):
        found.sort(key=lambda i: rows[i]["score"], reverse=order.endswith("↓"))
    elif order.startswith("Experience"):
        found.sort(key=lambda i: rows[i]["candidate_details"]["experience"] or 0, reverse=True)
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


def shortlisted():
    if "profile" in S:
        return profile(S.profile)
    if not S.shortlist:
        st.info("Use the bookmark on a candidate to save their profile here.")
        st.button("Browse candidates", on_click=goto, args=("Candidates",))
        return
    selected = []
    for i in sorted(S.shortlist):
        row = S.batch["batch_results"][i]
        selected.append(row)
        p = row["candidate_details"]
        name, initials, years = details(p)
        with st.container(border=True):
            st.html(f'<div class="identity"><span class="avatar">{initials}</span><h3>{name}</h3>'
                    f'{years} · {row["score"]:g}% coverage {badge(row["rating"])}</div>')
            with st.container(horizontal=True):
                st.button("View profile", key=f"view_{i}", on_click=open_profile, args=(i,))
                contact(p)
                save_button(i)
    st.download_button("Download shortlisted summaries", json.dumps(selected, indent=2),
                       "shortlist.json", "application/json", on_click="ignore")
