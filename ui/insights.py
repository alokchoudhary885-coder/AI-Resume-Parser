"""Responsive hiring summaries. Only aggregate values enter the chart markup."""
from collections import Counter
import json

import streamlit as st

from services.scoring import get_rating
from ui.components import svg_url

COLORS = ("#129682", "#598ae3", "#a08bd8", "#e5ab51", "#e47877")
RATINGS = ("Excellent", "Very Good", "Good", "Bad", "Very Bad")


def metrics(values):
    paths = ("M3 7h18v14H3z M8 7V3h8v4 M3 12h18 M11 12v2h2v-2",
             "M15 21v-3a6 5 0 0 0-12 0v3 M13 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M17 4q6 3 0 6 M18 14q4 1 3 7",
             "M6 3h12v18l-6-4-6 4z M9 9l2 2 4-4",
             "M3 13a9 9 0 1 0 9-9v9z M16 3v6h6q-1-5-6-6")
    tiles = ""
    for (label, value), path, color in zip(values, paths, COLORS):
        icon = svg_url(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
                       f'fill="none" stroke="{color}" stroke-width="1.8" stroke-linejoin="round">'
                       f'<path d="{path}"/></svg>')
        tiles += (f'<div style="--accent:{color}"><span>{label}</span><strong>{value}</strong>'
                  f'<i aria-hidden="true" style="background-image:{icon}"></i></div>')
    st.html(f'<div class="hl-metrics">{tiles}</div>')


def ring(title, items, unit):
    total = sum(items.values())
    stops, legend, start = [], "", 0
    for (name, n), color in zip(items.items(), COLORS):
        end = start + 100 * n / (total or 1)
        if n:
            stops.append(f"{color} {start}% {end}%")
        legend += f'<div><i style="background:{color}"></i>{name}<b>{n}</b></div>'
        start = end
    fill = f'conic-gradient({",".join(stops)})' if stops else 'var(--line)'
    return (f'<section><h3>{title}</h3><div class="hl-wheel">'
            f'<div class="hl-ring" style="background:{fill}"><div><b>{total}</b>{unit}</div></div>'
            f'<div class="hl-key">{legend}</div></div></section>')


def distribution(scores):
    bins = Counter(min(4, int(s // 20)) for s in scores)
    maximum = max(bins.values(), default=1)
    bars = ""
    for i, label in enumerate(("0–19", "20–39", "40–59", "60–79", "80–100")):
        bars += (f'<div><b>{bins[i]}</b><i style="height:{bins[i]*80/maximum}%;'
                 f'background:{COLORS[4-i]}"></i><span>{label}%</span></div>')
    counts = Counter(map(get_rating, scores))
    return ('<section><h3>Requirement coverage</h3><div class="hl-bars">' + bars + '</div></section>'
            + ring("Candidate ratings", {k: counts[k] for k in RATINGS}, "Candidates"))


def pipeline(rows):
    analyzed = sum(r["analyzed"] for r in rows)
    ready = sum(bool(r["candidates"]) for r in rows)
    selected = sum(bool(r["shortlisted"]) for r in rows)
    steps = {"Jobs created": len(rows), "Analysis run": analyzed,
             "With candidates": ready, "With a shortlist": selected}
    bars = "".join(f'<div>{label}<div><i style="width:{100*n/(len(rows) or 1)}%;background:{c}"></i></div>'
                   f'<b>{n}</b></div>' for (label, n), c in zip(steps.items(), COLORS))
    return ('<section><h3>Hiring pipeline</h3><div class="hl-flow">' + bars + '</div></section>'
            + ring("Job status", {"Ready for review": ready, "Awaiting upload": len(rows)-analyzed,
                                 "No results": analyzed-ready}, "Jobs"))


def summary(rows):
    scores = [score for row in rows for score in json.loads(row["scores"])]
    shortlisted = sum(row["shortlisted"] for row in rows)
    rate = f"{shortlisted/len(scores):.0%}" if scores else "—"
    metrics([("Saved jobs", len(rows)), ("Candidates", len(scores)),
             ("Shortlisted", shortlisted), ("Shortlist rate", rate)])
    charts = distribution(scores) if scores else pipeline(rows)
    st.html(f'<div class="hl-charts">{charts}</div>')
