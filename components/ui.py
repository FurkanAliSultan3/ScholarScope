"""Shared cyber research-lab styling and rendering helpers."""

import html
import re
from typing import Any
from urllib.parse import urlsplit

import streamlit as st
import streamlit.components.v1 as components

from core.auth import sign_out


_STATUS_COLORS = {
    "pending": ("#8AA0C0", "Queued"),
    "processing": ("#FFC857", "Processing"),
    "ready": ("#24C78E", "Ready"),
    "abstract_only": ("#00E5FF", "Abstract only"),
    "failed": ("#FF6B6B", "Failed"),
}


def _markdown_text(value: Any) -> str:
    """Escape external text before displaying it as Markdown."""
    escaped = html.escape(str(value or ""), quote=True)
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|>~])", r"\\\1", escaped)


def _get(user: Any, key: str, default: Any = None) -> Any:
    """Read an attribute from either a dictionary or an SDK model."""
    if isinstance(user, dict):
        return user.get(key, default)
    return getattr(user, key, default)


def inject_css() -> None:
    """Apply ScholarScope's cyber research-lab theme."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@400;500;600;700&display=swap');

        :root {
            color-scheme: dark;
            --ss-bg: #070B16;
            --ss-glass: rgba(17, 26, 46, 0.6);
            --ss-cyan: #00E5FF;
            --ss-violet: #7C4DFF;
            --ss-text: #E6F1FF;
            --ss-muted: #8AA0C0;
        }
        html, body {
            background: var(--ss-bg);
            color: var(--ss-text);
            font-family: Inter, sans-serif;
        }
        [data-testid="stAppViewContainer"], .stApp {
            background: transparent !important;
            color: var(--ss-text);
        }
        .main .block-container {
            position: relative;
            z-index: 1;
            max-width: 1440px;
            padding-top: 2rem;
            animation: ss-fade-up .65s ease both;
        }
        h1, h2, h3, [data-testid="stMetricValue"] {
            font-family: "Space Grotesk", Inter, sans-serif;
        }
        .main h1 {
            background: linear-gradient(100deg, var(--ss-cyan), #8beaff 45%, var(--ss-violet));
            background-size: 220% auto;
            background-clip: text;
            -webkit-background-clip: text;
            color: transparent !important;
            -webkit-text-fill-color: transparent !important;
            animation: ss-gradient 7s ease-in-out infinite;
        }
        .main h2, .main h3 { color: var(--ss-text); }
        [data-testid="stCaptionContainer"], [data-testid="stMarkdownContainer"] p {
            color: var(--ss-muted);
        }
        [data-testid="stChatMessage"] {
            box-sizing: border-box;
            min-width: 0;
            max-width: 100%;
        }
        [data-testid="stChatMessage"] [data-testid="stMarkdownContainer"],
        [data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] * {
            max-width: 100%;
            overflow-wrap: anywhere;
        }
        [data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] p {
            color: var(--ss-text);
            line-height: 1.6;
        }
        [data-testid="stChatMessage"] pre {
            max-width: 100%;
            overflow-x: auto;
            white-space: pre-wrap;
            overflow-wrap: anywhere;
        }
        [data-testid="stVerticalBlockBorderWrapper"] {
            background: var(--ss-glass);
            border: 1px solid rgba(0, 229, 255, .16);
            border-radius: 18px;
            box-shadow: 0 12px 36px rgba(0, 0, 0, .18);
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            transition: transform .24s ease, border-color .24s ease, box-shadow .24s ease;
        }
        [data-testid="stVerticalBlockBorderWrapper"]:hover {
            transform: translateY(-3px);
            border-color: rgba(0, 229, 255, .48);
            box-shadow: 0 12px 36px rgba(0, 229, 255, .12);
        }
        .ss-metric-card {
            min-height: 132px;
            padding: 18px;
            border-radius: 16px;
            background: var(--ss-glass);
            border: 1px solid rgba(0, 229, 255, .18);
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            transition: transform .24s ease, box-shadow .24s ease;
        }
        .ss-metric-card:hover {
            transform: translateY(-3px);
            box-shadow: 0 12px 34px rgba(0, 229, 255, .12);
        }
        .ss-metric-icon { font-size: 1.4rem; color: var(--ss-cyan); }
        .ss-metric-label { margin-top: 8px; color: var(--ss-muted); }
        .ss-metric-value {
            margin-top: 2px;
            color: var(--ss-text);
            font: 700 2rem "Space Grotesk", Inter, sans-serif;
        }
        .ss-hero { text-align: center; padding: 1.6rem 0 1rem; }
        .ss-hero-title {
            margin: 0;
            font: 700 clamp(3rem, 8vw, 5.5rem) "Space Grotesk", Inter, sans-serif;
            line-height: 1.05;
            background: linear-gradient(100deg, var(--ss-cyan), #b8f5ff 48%, var(--ss-violet));
            background-size: 220% auto;
            background-clip: text;
            -webkit-background-clip: text;
            color: transparent !important;
            -webkit-text-fill-color: transparent !important;
            animation: ss-gradient 7s ease-in-out infinite;
        }
        .ss-tagline {
            display: inline-block;
            overflow: hidden;
            margin-top: 1rem;
            color: var(--ss-muted);
            font-size: 1.15rem;
            letter-spacing: .16em;
            white-space: nowrap;
            border-right: 2px solid var(--ss-cyan);
            animation: ss-typewriter 2.8s steps(24, end) both, ss-caret .8s step-end infinite;
        }
        .ss-feature {
            height: 100%;
            padding: 18px;
            border: 1px solid rgba(0, 229, 255, .18);
            border-radius: 16px;
            background: var(--ss-glass);
            color: var(--ss-text);
            text-align: left;
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
        }
        .ss-feature-icon { color: var(--ss-cyan); font-size: 1.4rem; }
        .ss-feature-title { margin: 8px 0 3px; font-weight: 700; }
        .ss-feature-copy { color: var(--ss-muted); font-size: .9rem; }
        .ss-login-card {
            max-width: 720px;
            margin: 1rem auto 0;
            padding: 1rem;
            border: 1px solid rgba(0, 229, 255, .24);
            border-radius: 20px;
            background: var(--ss-glass);
            box-shadow: 0 18px 50px rgba(0, 0, 0, .24), 0 0 28px rgba(0, 229, 255, .06);
            backdrop-filter: blur(18px);
            -webkit-backdrop-filter: blur(18px);
        }
        [data-testid="stSidebar"] {
            background: rgba(8, 14, 29, .82);
            border-right: 1px solid rgba(0, 229, 255, .12);
            backdrop-filter: blur(18px);
            -webkit-backdrop-filter: blur(18px);
        }
        [data-testid="stSidebar"] > div:first-child { background: transparent; }
        [data-testid="stSidebarNav"] { display: none !important; }
        [data-testid="stSidebarContent"] {
            box-sizing: border-box;
            padding: 1rem .85rem !important;
        }
        [data-testid="stSidebar"] .block-container {
            padding-left: .5rem !important;
            padding-right: .5rem !important;
        }
        .ss-sidebar-brand {
            padding: .35rem .45rem .8rem;
            color: var(--ss-cyan);
            font: 700 .9rem "Space Grotesk", Inter, sans-serif;
            letter-spacing: .14em;
        }
        .ss-sidebar-email {
            box-sizing: border-box;
            padding: .5rem .45rem;
            color: var(--ss-muted);
            font-size: .85rem;
            overflow-wrap: anywhere;
            word-break: break-all;
        }
        [data-testid="stSidebar"] a[aria-current="page"] {
            border: 1px solid rgba(0, 229, 255, .32);
            border-radius: 10px;
            background: rgba(0, 229, 255, .1);
            color: var(--ss-cyan) !important;
        }
        [data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] {
            border-radius: 10px;
            padding-left: .45rem;
            padding-right: .45rem;
        }
        [data-testid="stSidebar"] .st-key-ss-sidebar-bottom { margin-top: auto; }
        [data-testid="stTabs"] [role="tablist"] {
            border-bottom: 1px solid rgba(138, 160, 192, .2);
            gap: 1rem;
        }
        [data-testid="stTabs"] button[role="tab"] {
            color: var(--ss-muted);
            transition: color .2s ease;
        }
        [data-testid="stTabs"] button[role="tab"][aria-selected="true"] { color: var(--ss-cyan); }
        [data-testid="stTabs"] button[role="tab"]::after {
            height: 2px;
            background: linear-gradient(90deg, var(--ss-cyan), var(--ss-violet));
            transform: scaleX(0);
            transition: transform .25s ease;
        }
        [data-testid="stTabs"] button[role="tab"][aria-selected="true"]::after {
            transform: scaleX(1);
        }
        .stButton > button, [data-testid="stFormSubmitButton"] button,
        [data-testid="stLinkButton"] a {
            position: relative;
            overflow: hidden;
            border: 1px solid rgba(0, 229, 255, .35);
            border-radius: 10px;
            background: rgba(0, 229, 255, .08);
            color: var(--ss-text);
            transition: transform .2s ease, border-color .2s ease, box-shadow .2s ease;
        }
        .stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] button[kind="primary"] {
            border-color: rgba(0, 229, 255, .72);
            background: linear-gradient(110deg, rgba(0, 229, 255, .18), rgba(124, 77, 255, .16));
            box-shadow: 0 0 18px rgba(0, 229, 255, .16);
            animation: ss-pulse 3s ease-in-out infinite;
        }
        .stButton > button:hover, [data-testid="stFormSubmitButton"] button:hover,
        [data-testid="stLinkButton"] a:hover {
            transform: translateY(-1px);
            border-color: var(--ss-cyan);
            box-shadow: 0 0 20px rgba(0, 229, 255, .2);
        }
        .stButton > button::before, [data-testid="stFormSubmitButton"] button::before {
            content: "";
            position: absolute;
            top: -40%;
            left: -80%;
            width: 45%;
            height: 180%;
            transform: rotate(20deg);
            background: rgba(255, 255, 255, .14);
            transition: left .5s ease;
        }
        .stButton > button:hover::before, [data-testid="stFormSubmitButton"] button:hover::before {
            left: 140%;
        }
        input, textarea, [data-baseweb="select"] > div, [data-baseweb="input"] > div {
            border-color: rgba(138, 160, 192, .28) !important;
            border-radius: 10px !important;
            background: rgba(7, 11, 22, .62) !important;
            color: var(--ss-text) !important;
        }
        [data-testid="stExpander"] {
            border: 1px solid rgba(0, 229, 255, .14);
            border-radius: 14px;
            background: rgba(17, 26, 46, .42);
        }
        ::-webkit-scrollbar { width: 9px; height: 9px; }
        ::-webkit-scrollbar-track { background: #070B16; }
        ::-webkit-scrollbar-thumb {
            border: 2px solid #070B16;
            border-radius: 9px;
            background: linear-gradient(var(--ss-cyan), var(--ss-violet));
        }
        #MainMenu, footer { visibility: hidden; }
        .main .block-container > div > div[data-testid="stElementContainer"]:nth-child(2) { animation-delay: .06s; }
        .main .block-container > div > div[data-testid="stElementContainer"]:nth-child(3) { animation-delay: .12s; }
        .main .block-container > div > div[data-testid="stElementContainer"]:nth-child(4) { animation-delay: .18s; }
        .main .block-container > div > div[data-testid="stElementContainer"]:nth-child(5) { animation-delay: .24s; }
        @keyframes ss-fade-up { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }
        @keyframes ss-gradient { 0%, 100% { background-position: 0% center; } 50% { background-position: 100% center; } }
        @keyframes ss-typewriter { from { width: 0; } to { width: 100%; } }
        @keyframes ss-caret { 50% { border-color: transparent; } }
        @keyframes ss-pulse { 0%, 100% { box-shadow: 0 0 12px rgba(0, 229, 255, .13); } 50% { box-shadow: 0 0 24px rgba(0, 229, 255, .24); } }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after {
                animation: none !important;
                transition: none !important;
                scroll-behavior: auto !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def background_network() -> None:
    """Add a subtle animated neural network behind the app when accessible."""
    components.html(
        """
        <script>
        (() => {
          try {
            const doc = window.parent.document;
            if (doc.getElementById("scholarscope-network-canvas")) return;
            const canvas = doc.createElement("canvas");
            canvas.id = "scholarscope-network-canvas";
            Object.assign(canvas.style, {
              position: "fixed", inset: "0", width: "100vw", height: "100vh",
              zIndex: "0", pointerEvents: "none", opacity: "0.48"
            });
            doc.body.appendChild(canvas);
            const ctx = canvas.getContext("2d");
            const motion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
            const points = Array.from({length: 60}, () => ({
              x: Math.random(), y: Math.random(),
              vx: (Math.random() - .5) * .00028,
              vy: (Math.random() - .5) * .00028
            }));
            let width = 0, height = 0, frameId = 0;
            function resize() {
              const ratio = Math.min(window.devicePixelRatio || 1, 2);
              width = window.innerWidth;
              height = window.innerHeight;
              canvas.width = width * ratio;
              canvas.height = height * ratio;
              ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
            }
            function draw(animate) {
              ctx.clearRect(0, 0, width, height);
              for (let i = 0; i < points.length; i++) {
                const p = points[i];
                if (animate) {
                  p.x += p.vx;
                  p.y += p.vy;
                  if (p.x < 0 || p.x > 1) p.vx *= -1;
                  if (p.y < 0 || p.y > 1) p.vy *= -1;
                }
                for (let j = i + 1; j < points.length; j++) {
                  const q = points[j];
                  const dx = (p.x - q.x) * width;
                  const dy = (p.y - q.y) * height;
                  const distance = Math.sqrt(dx * dx + dy * dy);
                  if (distance < 145) {
                    ctx.strokeStyle = `rgba(0,229,255,${(1 - distance / 145) * .16})`;
                    ctx.lineWidth = .7;
                    ctx.beginPath();
                    ctx.moveTo(p.x * width, p.y * height);
                    ctx.lineTo(q.x * width, q.y * height);
                    ctx.stroke();
                  }
                }
                ctx.beginPath();
                ctx.arc(p.x * width, p.y * height, 1.5, 0, Math.PI * 2);
                ctx.fillStyle = "rgba(110,235,255,.55)";
                ctx.shadowBlur = 9;
                ctx.shadowColor = "#00E5FF";
                ctx.fill();
              }
            }
            function animate() {
              frameId = 0;
              if (doc.hidden) return;
              draw(true);
              frameId = window.requestAnimationFrame(animate);
            }
            resize();
            draw(!motion);
            window.addEventListener("resize", resize, {passive: true});
            if (!motion) {
              const visibility = () => {
                if (doc.hidden && frameId) {
                  window.cancelAnimationFrame(frameId);
                  frameId = 0;
                } else if (!doc.hidden && !frameId) {
                  frameId = window.requestAnimationFrame(animate);
                }
              };
              doc.addEventListener("visibilitychange", visibility);
              frameId = window.requestAnimationFrame(animate);
            }
          } catch (_) {}
        })();
        </script>
        """,
        height=0,
        width=0,
    )


def setup_page(title: str) -> None:
    """Configure a page and install shared styling and background effects."""
    st.set_page_config(page_title=title, layout="wide")
    inject_css()
    background_network()


def hero() -> None:
    """Render the static login-page hero and its research feature tiles."""
    st.markdown(
        """
        <section class="ss-hero">
          <h1 class="ss-hero-title">ScholarScope</h1>
          <div class="ss-tagline">Search. Understand. Connect.</div>
        </section>
        """,
        unsafe_allow_html=True,
    )
    features = st.columns(3)
    tiles = (
        ("◈", "Discover papers", "Search research across scholarly sources."),
        ("✧", "Understand with an AI agent", "Ask grounded questions about your papers."),
        ("⌘", "Connect ideas in a graph", "See concepts and relationships take shape."),
    )
    for column, (icon, title, copy) in zip(features, tiles):
        with column:
            st.markdown(
                f"""
                <div class="ss-feature">
                  <div class="ss-feature-icon">{html.escape(icon)}</div>
                  <div class="ss-feature-title">{html.escape(title)}</div>
                  <div class="ss-feature-copy">{html.escape(copy)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def metric_card(label: str, value: Any, icon: str) -> None:
    """Render a dashboard metric in a compact glass card."""
    st.markdown(
        f"""
        <div class="ss-metric-card">
          <div class="ss-metric-icon">{html.escape(str(icon))}</div>
          <div class="ss-metric-label">{html.escape(str(label))}</div>
          <div class="ss-metric-value">{html.escape(str(value))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar() -> None:
    """Show the signed-in user's identity, navigation, and logout action."""
    from core.auth import current_user

    user = current_user()
    if user is None:
        return
    email = _get(user, "email", "Signed-in researcher")
    st.sidebar.markdown(
        '<div class="ss-sidebar-brand">◈ RESEARCH LAB</div>',
        unsafe_allow_html=True,
    )
    st.sidebar.page_link("app.py", label="Home", icon=":material/home:")
    st.sidebar.page_link(
        "pages/1_Dashboard.py", label="Dashboard", icon=":material/dashboard:"
    )
    st.sidebar.page_link(
        "pages/2_Search.py", label="Search", icon=":material/search:"
    )
    st.sidebar.page_link(
        "pages/3_Library.py", label="Library", icon=":material/bookmarks:"
    )
    st.sidebar.page_link(
        "pages/4_Agent_Chat.py", label="Agent Chat", icon=":material/auto_awesome:"
    )
    st.sidebar.page_link(
        "pages/5_Workspace.py", label="Workspace", icon=":material/hub:"
    )
    with st.sidebar.container(key="ss-sidebar-bottom"):
        st.divider()
        st.markdown(
            f'<div class="ss-sidebar-email">{html.escape(str(email or "Researcher"))}</div>',
            unsafe_allow_html=True,
        )
        if st.button("Logout", use_container_width=True):
            sign_out()
            st.rerun()


def paper_card(paper: dict[str, Any]) -> None:
    """Render a paper's metadata, abstract, and safe external links."""
    title = str(paper.get("title") or "Untitled paper")
    authors = paper.get("authors") or []
    if not isinstance(authors, list):
        authors = [str(authors)]
    author_names = [str(name) for name in authors[:3] if name]
    if len(authors) > 3:
        author_names.append("et al.")
    year = paper.get("year")
    venue = str(paper.get("venue") or "")
    citations = paper.get("citation_count") or 0

    st.markdown(f"**{_markdown_text(title)}**")
    if author_names:
        st.caption(_markdown_text(", ".join(author_names)))
    details = " · ".join(
        part
        for part in (
            str(year) if year else "",
            venue,
            f"{citations} citations",
        )
        if part
    )
    st.caption(_markdown_text(details))

    abstract = paper.get("abstract")
    if abstract:
        with st.expander("Abstract"):
            st.markdown(_markdown_text(abstract))

    links: list[tuple[str, str]] = []
    pdf_url = paper.get("pdf_url")
    landing_url = paper.get("landing_url")
    for label, url in (("PDF", pdf_url), ("Paper page", landing_url)):
        if not url:
            continue
        try:
            parsed = urlsplit(str(url))
            safe_url = (
                parsed.scheme.lower() in {"http", "https"} and bool(parsed.hostname)
            )
        except ValueError:
            safe_url = False
        if safe_url and all(existing_url != str(url) for _, existing_url in links):
            links.append((label, str(url)))
    if links:
        columns = st.columns(len(links))
        for column, (label, url) in zip(columns, links):
            column.link_button(label, url)


def status_badge(status: str) -> None:
    """Render a colored pill for a known paper-ingestion status."""
    normalized = status if status in _STATUS_COLORS else "failed"
    color, label = _STATUS_COLORS[normalized]
    st.markdown(
        f'<span style="display:inline-flex;align-items:center;padding:4px 11px;'
        f'border:1px solid {color};border-radius:999px;background:{color}18;'
        f'color:{color};font-size:.78rem;font-weight:600;letter-spacing:.02em">'
        f"{html.escape(label)}</span>",
        unsafe_allow_html=True,
    )
