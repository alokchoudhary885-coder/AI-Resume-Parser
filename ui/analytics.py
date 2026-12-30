from collections import Counter

import plotly.graph_objects as go
import streamlit as st

from ui.components import COLORS, S, safe

PALETTE = ["#34D399", "#537BFF", "#35C9DD", "#FBBF24", "#FB7185"]


def chart(fig, title, key):
    ink = "#455675" if S.light else "#A3B3CB"
    grid = "rgba(140,160,190,.16)"
    fig.update_layout(
        template="none", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", size=12, color=ink),
        margin=dict(l=4, r=8, t=12, b=4), height=218, bargap=.44, barcornerradius=6,
        hoverlabel=dict(bgcolor="#172338", font_color="#F8FAFC"),
        xaxis=dict(showgrid=False, fixedrange=True, type="category", automargin=True),
        yaxis=dict(gridcolor=grid, zeroline=False, fixedrange=True, rangemode="tozero",
                   dtick=1 if len(S.batch["batch_results"]) < 12 else None, automargin=True),
    )
    with st.container(border=True):
        st.html(f"<h3>{title}</h3>")
        st.plotly_chart(fig, theme=None, key=key, config={"displayModeBar": False, "scrollZoom": False})


def bars(values, title, key, color="#537BFF"):
    if not values:
        with st.container(border=True):
            st.html(f"<h3>{title}</h3>")
            st.caption("No documented items in this analysis.")
        return
    fig = go.Figure(go.Bar(x=[safe(k) for k in values], y=list(values.values()),
                           marker_color=color, hovertemplate="%{x} · %{y}<extra></extra>"))
    chart(fig, title, key)


def overview():
    rows = S.batch["batch_results"]
    left, right = st.columns([1.32, 1])
    with left:
        bins = dict.fromkeys(["0–19%", "20–39%", "40–59%", "60–79%", "80–100%"], 0)
        for row in rows:
            bins[list(bins)[min(4, int(row["score"] // 20))]] += 1
        bars(bins, "Requirement coverage", "coverage", ["#3454A7", "#4164CB", "#537BFF", "#7092FF", "#95ACFF"])
    with right:
        counts = Counter(r["rating"] for r in rows)
        labels = [label for label in COLORS if counts[label]]
        fig = go.Figure(go.Pie(labels=labels, values=[counts[k] for k in labels], hole=.77,
                               sort=False, direction="clockwise", textinfo="none",
                               marker_colors=[PALETTE[list(COLORS).index(k)] for k in labels],
                               hovertemplate="%{label} · %{value}<extra></extra>",
                               domain=dict(x=[0, .54]), showlegend=False))
        fig.add_annotation(x=.27, y=.5, xref="paper", yref="paper", xanchor="center",
                           text=f"<b>{len(rows)}</b><br><span style='font-size:11px'>Resumes</span>",
                           font_size=22, showarrow=False)
        for i, label in enumerate(labels):
            y = .5 + ((len(labels)-1)/2-i)*.18
            color = PALETTE[list(COLORS).index(label)]
            for x, text, anchor in [(.57, f"<span style='color:{color}'>●</span>  {label}", "left"),
                                    (1, str(counts[label]), "right")]:
                fig.add_annotation(x=x, y=y, xref="paper", yref="paper", xanchor=anchor,
                                   yanchor="middle", text=text, showarrow=False)
        chart(fig, "Coverage ratings", "ratings")


def render():
    rows = S.batch["batch_results"]
    if not S.batch["batch_summary"]["total_files"]:
        st.info("Analyze resumes to see job coverage and experience trends.")
        return
    if rows:
        overview()
        a, b = st.columns(2)
        with a:
            skills = Counter(k for r in rows for k in r["matched"]["skills"])
            bars(dict(skills.most_common(6)), "Most documented job skills", "skills", "#34D399")
        with b:
            missing = Counter(k for r in rows for group in r["missing"].values() for k in group)
            bars(dict(missing.most_common(6)), "Frequently missing requirements", "missing", "#FB7185")
    a, b = st.columns(2)
    with a:
        years = Counter(r["candidate_details"]["experience"] for r in rows)
        bars({f"{x:g} yr" if x is not None else "Unknown": years[x]
              for x in sorted(years, key=lambda x: -1 if x is None else x)}, "Experience distribution", "years")
    with b:
        counts = S.batch["batch_summary"]
        bars({k.replace("_", " ").title(): v for k, v in counts.items() if k != "total_files"},
             "Resume processing", "processing", "#D4AF77")
