"""Styling and small visual components for the dashboard."""
from html import escape

import streamlit as st

NAVY, BLUE, TEAL, GREEN, RED, GREY = "#081a3d", "#0b63e5", "#12a9bd", "#3cab45", "#d93a3a", "#6b7794"

CSS = f"""
<style>
[data-testid="stSidebar"] {{ background: {NAVY}; }}
[data-testid="stSidebar"] * {{ color: #e8eefc; }}
[data-testid="stSidebarNav"] a {{ border-radius: 8px; padding: .45rem .7rem; margin: .1rem 0; }}
[data-testid="stSidebarNav"] a:hover {{ background: #15305f; }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: {BLUE}; }}
[data-testid="stSidebarContent"] {{ display: flex; flex-direction: column; }}
[data-testid="stSidebarHeader"] {{ order: 0; }}
[data-testid="stSidebarUserContent"] {{ order: 1; flex: 0 0 auto; padding: 0 1.5rem 1rem; }}
[data-testid="stSidebarNav"] {{ order: 2; }}
.block-container {{ padding-top: 2.2rem; max-width: 1200px; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ background: #fff; border-radius: 12px; }}
.tei-title {{ font-size: 1.75rem; font-weight: 800; line-height: 1.2; }}
.tei-sub {{ color: {GREY}; font-size: .9rem; margin-bottom: .6rem; }}
.tei-cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: .7rem; }}
.tei-card {{ background: #fff; border: 1px solid #dfe6f3; border-radius: 12px; padding: .8rem .9rem;
             box-shadow: 0 1px 3px rgba(8,26,61,.06); }}
.tei-label {{ font-size: .75rem; font-weight: 700; }}
.tei-dot {{ display: inline-block; width: .6rem; height: .6rem; border-radius: 50%; margin-right: .35rem; }}
.tei-value {{ font-size: 1.7rem; font-weight: 800; margin: .15rem 0; }}
.tei-note {{ font-size: .75rem; color: {GREY}; }}
.tei-row {{ display: flex; justify-content: space-between; gap: 1rem; padding: .4rem 0;
            border-bottom: 1px solid #eef2f9; font-size: .86rem; }}
.tei-brand {{ font-size: 1.5rem; font-weight: 800; }}
</style>
"""

FLAG = """<svg width="54" height="36" viewBox="0 0 54 36" role="img" aria-label="Flag of Tanzania">
<path d="M0 0H54L0 36Z" fill="#1eb53a"/><path d="M54 36H0L54 0Z" fill="#00a3dd"/>
<path d="M0 36L54 0" stroke="#fcd116" stroke-width="17"/><path d="M0 36L54 0" stroke="#000" stroke-width="11"/></svg>"""


def setup() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    with st.sidebar:
        st.markdown('<div class="tei-brand">📶 TEI</div><div>Tanzania Economic Intelligence</div>'
                    f'<div style="margin-top:.8rem">{FLAG}</div>', unsafe_allow_html=True)


def header(title: str, subtitle: str) -> None:
    st.markdown(f'<div class="tei-title">{escape(title)}</div><div class="tei-sub">{escape(subtitle)}</div>',
                unsafe_allow_html=True)


def cards(items: list[tuple[str, str, str, str, str]]) -> None:
    """items: (label, value, note, dot colour, note colour)"""
    html = "".join(
        f'<div class="tei-card"><div class="tei-label"><span class="tei-dot" style="background:{dot}"></span>'
        f'{escape(label)}</div><div class="tei-value">{escape(value)}</div>'
        f'<div class="tei-note" style="color:{colour}">{escape(note)}</div></div>'
        for label, value, note, dot, colour in items)
    st.markdown(f'<div class="tei-cards">{html}</div><br>', unsafe_allow_html=True)


def rows(items: list[tuple[str, str]]) -> None:
    st.markdown("".join(f'<div class="tei-row"><span>{escape(a)}</span><span class="tei-note">{escape(b)}</span></div>'
                        for a, b in items), unsafe_allow_html=True)


def style(figure, height: int = 300):
    figure.update_layout(height=height, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="#fff",
                         plot_bgcolor="#fff", font_color="#0b1b3f", legend_title_text="",
                         legend=dict(orientation="h", y=1.12))
    figure.update_yaxes(gridcolor="#e8edf7")
    figure.update_xaxes(showgrid=False)
    return figure
