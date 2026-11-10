import json
import os
from pathlib import Path
import streamlit as st
from sqlalchemy import func, select

try:
    from .auth import supabase_auth_request
    from .database import SessionLocal, Project, Paper, Chunk, Interaction, SearchHistory
    from .services import search_scholarly_sources, same_paper, extract_pdf, make_chunks, retrieve, answer_evidence, GeminiAnswerError, compare_papers_with_evidence, evaluate_theory_with_evidence
except ImportError:
    from auth import supabase_auth_request
    from database import SessionLocal, Project, Paper, Chunk, Interaction, SearchHistory
    from services import search_scholarly_sources, same_paper, extract_pdf, make_chunks, retrieve, answer_evidence, GeminiAnswerError, compare_papers_with_evidence, evaluate_theory_with_evidence

st.set_page_config(page_title="ScholarScope", page_icon="🔬", layout="wide")
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap');
:root { color-scheme: light; }
.stApp {
  background:
    radial-gradient(ellipse at 82% 0%, rgba(86, 112, 255, .09), transparent 34%),
    linear-gradient(180deg, #f8faff 0%, #f5f7fc 55%, #f8fafc 100%);
  color: #17233c;
  font-family: 'DM Sans', 'Segoe UI', sans-serif;
}
.block-container {max-width: 1440px; padding-top: 2rem; padding-bottom: 4rem;}
h1, h2, h3, [data-testid="stMetricValue"] {font-family: 'Manrope', 'Segoe UI', sans-serif; letter-spacing: -.035em;}
h1 {color:#14213d; font-weight:800;}
h2, h3 {color:#1e2d4d; font-weight:700;}
p, label, [data-testid="stMarkdownContainer"] {color:#46536d;}
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #101b35 0%, #182747 58%, #1c3156 100%);
  border-right: 1px solid rgba(255,255,255,.08);
}
[data-testid="stSidebar"] * {color:#eef3ff !important;}
[data-testid="stSidebar"] [data-testid="stRadio"] label {
  border-radius: 10px; padding: 8px 10px; transition: background .2s ease, transform .2s ease;
}
[data-testid="stSidebar"] [data-testid="stRadio"] label:hover {
  background:rgba(255,255,255,.11); transform:translateX(3px);
}
[data-testid="stSidebar"] [data-testid="stRadio"] [aria-checked="true"] + div {color:#fff;}
[data-testid="stVerticalBlockBorderWrapper"] {
  background:rgba(255,255,255,.82); border:1px solid #e6ebf4 !important;
  border-radius:16px !important; box-shadow:0 8px 24px rgba(27,45,82,.045);
  transition:transform .22s ease, box-shadow .22s ease, border-color .22s ease;
  animation: rise-in .45s ease both;
}
[data-testid="stVerticalBlockBorderWrapper"]:hover {
  transform:translateY(-2px); box-shadow:0 14px 32px rgba(27,45,82,.09); border-color:#cdd8f2 !important;
}
.stButton button, [data-testid="stFormSubmitButton"] button {
  border:0; border-radius:10px; padding:.55rem 1rem; font-weight:700;
  color:#fff; background:linear-gradient(115deg,#465cf5,#7654e8);
  box-shadow:0 5px 14px rgba(81,87,224,.2); transition:transform .18s ease, box-shadow .18s ease, filter .18s ease;
}
.stButton button:hover, [data-testid="stFormSubmitButton"] button:hover {
  color:#fff; transform:translateY(-2px); filter:brightness(1.06);
  box-shadow:0 8px 20px rgba(81,87,224,.3);
}
[data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea,
[data-testid="stSelectbox"] [role="combobox"], [data-testid="stNumberInput"] input {
  background:#fff; border-radius:10px; border-color:#dfe5f0;
}
[data-testid="stMetric"] {
  background:linear-gradient(145deg,#fff,#f8faff); border:1px solid #e8edf6;
  padding:15px 17px; border-radius:14px; box-shadow:0 5px 18px rgba(27,45,82,.04);
}
[data-testid="stMetricLabel"] {color:#68758e;}
.evidence {
  background:linear-gradient(120deg,#f3f6ff,#fbfcff); border:1px solid #e3e9fa;
  border-left:4px solid #5865ed; border-radius:0 12px 12px 0;
  color:#35425d; padding:14px 16px; line-height:1.7; margin:.5rem 0 1rem;
  animation: rise-in .35s ease both;
}
.brand-banner {
  position:relative; overflow:hidden; display:flex; align-items:center; justify-content:space-between;
  gap:20px; padding:23px 27px; margin:0 0 27px; border-radius:20px;
  color:#fff; background:linear-gradient(115deg,#18294c 0%,#344b99 52%,#6553bd 100%);
  box-shadow:0 14px 32px rgba(45,62,132,.18); animation: rise-in .45s ease both;
}
.brand-banner:after {
  content:''; position:absolute; width:270px; height:270px; right:8%; top:-190px;
  border-radius:50%; border:1px solid rgba(255,255,255,.22);
  box-shadow:0 0 0 28px rgba(255,255,255,.035),0 0 0 58px rgba(255,255,255,.025);
}
.brand-lockup {display:flex; align-items:center; gap:14px; z-index:1;}
.brand-mark {
  display:grid; place-items:center; width:48px; height:48px; border-radius:15px;
  background:rgba(255,255,255,.14); border:1px solid rgba(255,255,255,.21); font-size:24px;
}
.brand-title {font:800 21px 'Manrope','Segoe UI',sans-serif; letter-spacing:-.04em; color:white;}
.brand-subtitle {font-size:13px; color:rgba(255,255,255,.75); margin-top:2px;}
.status-pill {
  z-index:1; white-space:nowrap; padding:7px 11px; border-radius:30px;
  background:rgba(255,255,255,.12); border:1px solid rgba(255,255,255,.17);
  color:#f0f3ff; font-size:12px; font-weight:600;
}
.status-dot {display:inline-block;width:7px;height:7px;margin-right:7px;border-radius:50%;background:#76e4be;box-shadow:0 0 10px #76e4be;}
@keyframes rise-in {from {opacity:0; transform:translateY(9px);} to {opacity:1; transform:translateY(0);}}
@media (prefers-reduced-motion: reduce) {
  *, *:before, *:after {animation-duration:.01ms !important; animation-iteration-count:1 !important; transition-duration:.01ms !important; scroll-behavior:auto !important;}
}
</style>""", unsafe_allow_html=True)
st.markdown("""
<div class="brand-banner">
  <div class="brand-lockup">
    <div class="brand-mark">✦</div>
    <div><div class="brand-title">ScholarScope</div><div class="brand-subtitle">A calmer workspace for evidence-led research</div></div>
  </div>
  <div class="status-pill"><span class="status-dot"></span>Research workspace</div>
</div>
""", unsafe_allow_html=True)

def session():
    return SessionLocal()

if not st.session_state.get("user_id"):
    st.header("Welcome to ScholarScope")
    st.write("Sign in to open your private research workspace.")
    if not os.getenv("SUPABASE_URL") or not os.getenv("SUPABASE_PUBLISHABLE_KEY"):
        st.error("Supabase is not configured. Copy `.env.example` to `.env` and add your project URL and publishable key.")
        st.stop()

    sign_in_tab, sign_up_tab = st.tabs(["Sign in", "Create account"])
    with sign_in_tab:
        with st.form("sign_in_form"):
            email = st.text_input("Email", key="signin_email")
            password = st.text_input("Password", type="password", key="signin_password")
            sign_in = st.form_submit_button("Sign in", use_container_width=True)
        if sign_in:
            try:
                result = supabase_auth_request(
                    "token?grant_type=password",
                    {"email": email.strip(), "password": password},
                )
                user = result.get("user") or {}
                if not result.get("access_token") or not user.get("id"):
                    raise RuntimeError("Supabase did not return a signed-in user.")
                st.session_state.user_id = user["id"]
                st.session_state.user_email = user.get("email", email.strip())
                st.session_state.access_token = result["access_token"]
                st.rerun()
            except (ValueError, RuntimeError) as exc:
                st.error(str(exc))
    with sign_up_tab:
        with st.form("sign_up_form"):
            new_email = st.text_input("Email", key="signup_email")
            new_password = st.text_input("Password", type="password", key="signup_password")
            sign_up = st.form_submit_button("Create account", use_container_width=True)
        if sign_up:
            if len(new_password) < 8:
                st.error("Use a password with at least 8 characters.")
            else:
                try:
                    result = supabase_auth_request(
                        "signup",
                        {"email": new_email.strip(), "password": new_password},
                    )
                    user = result.get("user") or {}
                    if result.get("access_token") and user.get("id"):
                        st.session_state.user_id = user["id"]
                        st.session_state.user_email = user.get("email", new_email.strip())
                        st.session_state.access_token = result["access_token"]
                        st.rerun()
                    st.success("Account created. Check your email to confirm it, then sign in.")
                except (ValueError, RuntimeError) as exc:
                    st.error(str(exc))
    st.stop()

user_id = st.session_state.user_id

with st.sidebar:
    st.title("🔬 ScholarScope")
    st.caption("Evidence-first research workspace")
    st.caption(f"Signed in: {st.session_state.get('user_email', '')}")
    if st.button("Sign out", use_container_width=True):
        for key in (
            "user_id",
            "user_email",
            "access_token",
            "project_id",
            "results",
            "results_project_id",
            "search_errors",
            "search_sources_succeeded",
            "search_page",
            "execute_search",
            "search_query",
            "search_year_from",
            "search_year_to",
            "search_sources",
        ):
            st.session_state.pop(key, None)
        st.rerun()
    page = st.radio("Workspace", ["Projects", "Paper Discovery", "Library & PDF", "Ask & Evidence", "Compare", "Theory Lab", "Gaps & Experiment"])

if page == "Projects":
    st.header("Research Projects")
    with st.form("new_project"):
        name = st.text_input("Project name")
        description = st.text_area("Description", height=80)
        create = st.form_submit_button("Create project")
    if create and name.strip():
        db = session()
        db.add(Project(owner_id=user_id, name=name.strip(), description=description))
        db.commit()
        st.success("Project created")
        st.rerun()
    db = session()
    projects = db.scalars(select(Project).where(Project.owner_id == user_id).order_by(Project.created_at.desc())).all()
    if not projects:
        st.info("Create your first project above.")
    else:
        for project in projects:
            col1, col2, col3 = st.columns([5, 2, 1])
            with col1:
                st.subheader(project.name)
                st.write(project.description)
            with col2:
                st.caption(f"{len(project.papers)} saved papers")
                if st.button("Open", key=f"open_{project.id}"):
                    st.session_state.project_id = project.id
                    st.rerun()
            with col3:
                if st.button("Delete", key=f"delete_{project.id}"):
                    db.delete(db.get(Project, project.id))
                    db.commit()
                    st.rerun()
    db.close()

else:
    db = session()
    projects = db.scalars(select(Project).where(Project.owner_id == user_id).order_by(Project.name)).all()
    db.close()
    if not projects:
        st.warning("Create a project first."); st.stop()
    project_names = {p.id: p.name for p in projects}
    default_id = st.session_state.get("project_id", projects[0].id)
    if default_id not in project_names:
        default_id = projects[0].id
    project_id = st.selectbox("Active project", options=list(project_names), format_func=lambda i: project_names[i], index=list(project_names).index(default_id))
    st.session_state.project_id = project_id

if page == "Paper Discovery":
    st.header("Search across scholarly sources")
    st.caption("Search OpenAlex and Semantic Scholar together. Results are attributed to their source and deduplicated.")
    db = session()
    recent_searches = db.scalars(
        select(SearchHistory)
        .where(SearchHistory.owner_id == user_id, SearchHistory.project_id == project_id)
        .order_by(SearchHistory.created_at.desc())
        .limit(8)
    ).all()
    if recent_searches:
        with st.expander("Recent searches", expanded=False):
            for history in recent_searches:
                row = st.columns([5, 2, 1])
                row[0].write(f"**{history.query}**")
                row[1].caption(f"{history.result_count} results · {history.created_at}")
                if row[2].button("Search again", key=f"repeat_search_{history.id}"):
                    st.session_state["search_query"] = history.query
                    st.session_state["search_year_from"] = history.year_from or 2018
                    st.session_state["search_year_to"] = history.year_to or 2026
                    st.session_state["search_sources"] = json.loads(history.sources or "[]") or ["OpenAlex"]
                    st.session_state["search_page"] = history.page or 1
                    st.session_state["execute_search"] = True
                    db.close()
                    st.rerun()

    with st.form("search"):
        query = st.text_input("Research topic", placeholder="example: transformer-based learning in agriculture", key="search_query")
        c1, c2 = st.columns(2)
        year_from = c1.number_input("From year", min_value=1900, max_value=2026, value=2018, key="search_year_from")
        year_to = c2.number_input("To year", min_value=1900, max_value=2026, value=2026, key="search_year_to")
        sources = st.multiselect(
            "Sources",
            ["OpenAlex", "Semantic Scholar"],
            default=["OpenAlex", "Semantic Scholar"],
            key="search_sources",
        )
        submitted = st.form_submit_button("Search papers")
    run_queued_search = st.session_state.pop("execute_search", False)
    if (submitted or run_queued_search) and query.strip():
        if submitted:
            st.session_state.search_page = 1
        if not sources:
            st.error("Select at least one scholarly source.")
        elif year_from > year_to:
            st.error("The start year must not be later than the end year.")
        else:
            with st.spinner("Searching selected scholarly sources..."):
                results, errors, succeeded = search_scholarly_sources(
                    query.strip(),
                    sources,
                    int(year_from),
                    int(year_to),
                    page=st.session_state.get("search_page", 1),
                )
            st.session_state.results = results
            st.session_state.search_errors = errors
            st.session_state.search_sources_succeeded = succeeded
            st.session_state.results_project_id = project_id
            history = SearchHistory(
                owner_id=user_id,
                project_id=project_id,
                query=query.strip(),
                year_from=int(year_from),
                year_to=int(year_to),
                page=st.session_state.get("search_page", 1),
                sources=json.dumps(sources),
                result_count=len(results),
            )
            db.add(history)
            db.commit()
    if st.session_state.get("search_errors") and st.session_state.get("results_project_id") == project_id:
        for error in st.session_state.search_errors:
            st.warning(error)
    current_results = (
        st.session_state.get("results", [])
        if st.session_state.get("results_project_id") == project_id
        else []
    )
    if st.session_state.get("results_project_id") == project_id:
        st.caption(
            f"{len(current_results)} unique results from "
            f"{', '.join(st.session_state.get('search_sources_succeeded', [])) or 'no available sources'}"
        )
        current_page = st.session_state.get("search_page", 1)
        previous, page_label, next_page = st.columns([1, 2, 1])
        with previous:
            if st.button("Previous page", disabled=current_page <= 1, key="previous_search_page"):
                st.session_state.search_page = current_page - 1
                st.session_state.execute_search = True
                db.close()
                st.rerun()
        page_label.caption(f"Search results · page {current_page}")
        with next_page:
            if st.button("Next page", key="next_search_page"):
                st.session_state.search_page = current_page + 1
                st.session_state.execute_search = True
                db.close()
                st.rerun()
    for index, result in enumerate(current_results):
        with st.container(border=True):
            st.subheader(result["title"])
            st.caption(f"{result['authors']} · {result['year']} · {result['venue']} · Source: {result['source']}")
            st.write((result["abstract"][:500] + "...") if len(result["abstract"]) > 500 else result["abstract"])
            if result.get("doi"):
                st.caption(f"DOI: {result['doi']}")
            if result.get("url"):
                st.link_button("Open source", result["url"])
            if st.button("Save to project", key=f"save_paper_{project_id}_{index}_{result['source']}"):
                existing_papers = db.scalars(select(Paper).where(Paper.project_id == project_id)).all()
                duplicate = next((paper for paper in existing_papers if same_paper(result, {
                    "doi": paper.doi,
                    "title": paper.title,
                    "year": paper.year,
                    "source": paper.source,
                    "external_id": paper.external_id,
                })), None)
                if duplicate:
                    st.warning("This paper is already saved in the project.")
                else:
                    db.add(Paper(project_id=project_id, **result))
                    db.commit()
                    st.success("Paper saved to this project.")
    db.close()

elif page == "Library & PDF":
    st.header("Paper library and PDF ingestion")
    db = session()
    papers = db.scalars(select(Paper).where(Paper.project_id == project_id).order_by(Paper.created_at.desc())).all()
    choices = {p.id: f"{p.title} ({p.year})" for p in papers}
    uploaded_paper = st.selectbox("Select saved paper", options=list(choices), format_func=lambda x: choices[x]) if choices else None
    uploaded = st.file_uploader("Upload a PDF", type=["pdf"])
    if uploaded and uploaded_paper:
        if st.button("Process PDF"):
            try:
                if len(uploaded.getvalue()) > 25_000_000:
                    raise ValueError("PDF exceeds 25 MB demo limit")
                pages = extract_pdf(uploaded.getvalue(), uploaded.name)
                chunks = make_chunks(pages)
                db.query(Chunk).filter(Chunk.paper_id == uploaded_paper).delete()
                for chunk in chunks:
                    db.add(Chunk(project_id=project_id, paper_id=uploaded_paper, page=chunk["page"], text=chunk["text"]))
                db.commit()
                st.success(f"Processed {len(pages)} pages into {len(chunks)} evidence chunks.")
            except Exception as exc:
                st.error(str(exc))
    for paper in papers:
        count = db.query(Chunk).filter(Chunk.paper_id == paper.id).count()
        with st.container(border=True):
            c1, c2, c3 = st.columns([5, 1, 1])
            c1.write(f"**{paper.title}**")
            c1.caption(f"{paper.authors} · {paper.year} · {paper.venue} · {paper.source}")
            if paper.url:
                c1.link_button("Open source", paper.url, key=f"paper_url_{paper.id}")
            c2.metric("Chunks", count)
            if c3.button("Remove", key=f"remove_paper_{paper.id}"):
                db.delete(paper)
                db.commit()
                st.rerun()
            with st.form(f"paper_notes_{paper.id}"):
                tags = st.text_input("Tags (comma-separated)", value=paper.tags or "")
                notes = st.text_area("Research notes", value=paper.notes or "", height=80)
                if st.form_submit_button("Save notes"):
                    paper.tags = tags.strip()
                    paper.notes = notes.strip()
                    db.commit()
                    st.success("Paper notes saved.")
    db.close()

elif page == "Ask & Evidence":
    st.header("Ask across selected papers")
    db = session()
    papers = db.scalars(select(Paper).where(Paper.project_id == project_id)).all()
    chunk_rows = db.scalars(select(Chunk).where(Chunk.project_id == project_id)).all()
    selected = st.multiselect("Selected papers", options=[p.id for p in papers], format_func=lambda i: next(p.title for p in papers if p.id == i))
    question = st.text_input("Question")
    if st.button("Ask ScholarScope", disabled=not question.strip()):
        eligible = [c for c in chunk_rows if c.paper_id in selected] if selected else list(chunk_rows)
        evidence = retrieve(question, [
            {
                "citation_id": f"chunk-{chunk.id}",
                "paper_id": chunk.paper_id,
                "page": chunk.page,
                "section": chunk.section,
                "text": chunk.text,
            }
            for chunk in eligible
        ], 6)
        try:
            answer = answer_evidence(question, evidence)
            if answer["insufficient_evidence"]:
                st.warning(answer["reason"] or "The selected papers do not contain enough evidence to answer this question.")
            else:
                st.subheader("Evidence-backed answer")
                evidence_by_id = {item["citation_id"]: item for item in evidence}
                for claim_index, claim in enumerate(answer["claims"], start=1):
                    st.markdown(f"**{claim_index}.** {claim['text']}")
                    st.caption("Sources: " + ", ".join(claim["evidence_ids"]))
                st.caption("AI-generated synthesis; verify each cited passage in the original paper.")
                referenced_ids = {
                    citation_id
                    for claim in answer["claims"]
                    for citation_id in claim["evidence_ids"]
                }
                with st.expander("Inspect cited passages", expanded=True):
                    for citation_id in referenced_ids:
                        item = evidence_by_id[citation_id]
                        paper = next((paper for paper in papers if paper.id == item["paper_id"]), None)
                        st.markdown(f"**{citation_id} — {paper.title if paper else 'Paper'} — page {item['page']}**")
                        st.write(item["text"])
            if answer["insufficient_evidence"] and evidence:
                with st.expander("Inspect retrieved passages"):
                    for item in evidence:
                        paper = next((paper for paper in papers if paper.id == item["paper_id"]), None)
                        st.markdown(f"**{paper.title if paper else 'Paper'} — page {item['page']}**")
                        st.write(item["text"])
            stored_answer = json.dumps(answer, ensure_ascii=False)
            db.add(Interaction(
                project_id=project_id,
                kind="question",
                question=question,
                answer=stored_answer,
                evidence_json=json.dumps(evidence, ensure_ascii=False),
            ))
            db.commit()
        except GeminiAnswerError as exc:
            st.error(str(exc))
    db.close()

elif page == "Compare":
    st.header("Structured paper comparison")
    db = session()
    papers = db.scalars(select(Paper).where(Paper.project_id == project_id)).all()
    chunks = db.scalars(select(Chunk).where(Chunk.project_id == project_id)).all()
    selected = st.multiselect("Choose at least two papers", options=[p.id for p in papers], format_func=lambda i: next(p.title for p in papers if p.id == i))
    if st.button("Compare papers", disabled=len(selected) < 2):
        selected_papers = [p for p in papers if p.id in selected]
        try:
            comparison = compare_papers_with_evidence(selected_papers, chunks)
            paper_by_id = {str(paper.id): paper for paper in selected_papers}
            rows = []
            evidence_by_id = {f"chunk-{chunk.id}": chunk for chunk in chunks}
            for paper_result in comparison:
                row = {"Paper": paper_result["title"], "Year": paper_result["year"]}
                for field, result in paper_result["fields"].items():
                    citations = ", ".join(result["evidence_ids"])
                    row[field.title()] = result["value"] + (f" [{citations}]" if citations else "")
                rows.append(row)
            st.dataframe(rows, use_container_width=True, hide_index=True)
            st.caption("Extracted study details are AI-generated. Each populated field is linked to evidence; verify it in the source paper.")
            cited_ids = {
                evidence_id
                for paper_result in comparison
                for result in paper_result["fields"].values()
                for evidence_id in result["evidence_ids"]
            }
            if cited_ids:
                with st.expander("Inspect comparison evidence", expanded=True):
                    for evidence_id in cited_ids:
                        chunk = evidence_by_id.get(evidence_id)
                        if chunk is None:
                            continue
                        paper = paper_by_id.get(str(chunk.paper_id))
                        st.markdown(f"**{evidence_id} — {paper.title if paper else 'Paper'} — page {chunk.page}**")
                        st.write(chunk.text)
            else:
                st.warning("No selected papers contain extractable evidence passages.")
            db.add(Interaction(
                project_id=project_id,
                kind="comparison",
                question="Compare selected research papers",
                answer=json.dumps(comparison, ensure_ascii=False),
                evidence_json=json.dumps(sorted(cited_ids)),
            ))
            db.commit()
        except GeminiAnswerError as exc:
            st.error(str(exc))
    db.close()

elif page == "Theory Lab":
    st.header("Test a new theory against literature")
    theory = st.text_area("Describe your theory or hypothesis")
    db = session()
    chunks = db.scalars(select(Chunk).where(Chunk.project_id == project_id)).all()
    papers = db.scalars(select(Paper).where(Paper.project_id == project_id)).all()
    evidence_input = retrieve(theory, [
        {
            "citation_id": f"chunk-{chunk.id}",
            "paper_id": chunk.paper_id,
            "page": chunk.page,
            "section": chunk.section,
            "text": chunk.text,
        }
        for chunk in chunks
    ], 8) if theory else []
    if st.button("Evaluate theory", disabled=not theory.strip()):
        try:
            assessment = evaluate_theory_with_evidence(theory, evidence_input)
            st.subheader("Evidence-based assessment")
            st.write(assessment["summary"])
            evidence_by_id = {item["citation_id"]: item for item in evidence_input}
            for label, key in (
                ("Potential supporting evidence", "supporting_evidence"),
                ("Potential contradicting evidence", "contradicting_evidence"),
            ):
                st.markdown(f"#### {label}")
                claims = assessment[key]
                if not claims:
                    st.caption("No cited evidence was identified in this category.")
                for claim in claims:
                    st.write(claim["text"])
                    for evidence_id in claim["evidence_ids"]:
                        item = evidence_by_id[evidence_id]
                        paper = next((paper for paper in papers if paper.id == item["paper_id"]), None)
                        st.caption(f"{evidence_id} — {paper.title if paper else 'Paper'} — page {item['page']}")
            if assessment["unknowns"]:
                with st.expander("Unknowns and limitations", expanded=True):
                    for unknown in assessment["unknowns"]:
                        st.write(f"- {unknown}")
            if assessment["insufficient_evidence"]:
                st.warning("The available papers do not support a reliable conclusion. This is not a novelty or validity judgment.")
            db.add(Interaction(
                project_id=project_id,
                kind="theory",
                question=theory,
                answer=json.dumps(assessment, ensure_ascii=False),
                evidence_json=json.dumps(evidence_input, ensure_ascii=False),
            ))
            db.commit()
        except GeminiAnswerError as exc:
            st.error(str(exc))
    db.close()

elif page == "Gaps & Experiment":
    st.header("Potential gaps and experiment planning")
    question = st.text_input("Research question")
    hypothesis = st.text_area("Candidate gap or hypothesis")
    db = session()
    chunks = db.scalars(select(Chunk).where(Chunk.project_id == project_id)).all()
    if st.button("Generate human-review plan", disabled=not hypothesis.strip()) and question.strip():
        evidence = retrieve(hypothesis, [{"paper_id": c.paper_id, "page": c.page, "text": c.text} for c in chunks], 6)
        st.warning("HYPOTHESIS — This plan is a suggestion, not proof of novelty or publishability.")
        st.subheader("Structured experiment plan")
        plan = f"""**Research question:** {question}

**Hypothesis:** {hypothesis}

**Independent variable:** To be selected by the researcher

**Dependent variables / metrics:** Accuracy, precision, recall, runtime, and domain-specific metrics as relevant

**Baseline:** Current method retrieved from the selected literature

**Candidate dataset:** Must match task scope and license requirements

**Procedure:** Define preprocessing → train/implement baselines → run controlled tests → record confidence intervals and limitations

**Evidence support:** {len(evidence)} related passages retrieved

**Human review required:** Confirm novelty through domain searches, dataset suitability, feasibility, ethics, and experimental validity before execution."""
        st.markdown(plan)
        if evidence:
            with st.expander("Evidence used"):
                for e in evidence:
                    st.write(f"Page {e['page']}: {e['text'][:700]}")
    db.close()
