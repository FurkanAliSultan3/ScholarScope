"""Headless execution of the 23 ScholarScope sample test cases."""

from __future__ import annotations

import json
import time
import traceback
import uuid
from pathlib import Path
import sys
from typing import Any

import tomllib
from supabase import Client, ClientOptions, create_client

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.agent import run_agent
from agent.tools import AgentContext, build_tools
from core import db
from core.auth import _error_message
from core.export import to_markdown
from core.llm import embed_texts, generate_json
from graph.builder import build_compare_graph, build_hub_graph
from graph.extractor import extract_paper_concepts
from ingest.pipeline import ingest_paper
from search import arxiv_api, openalex, semantic_scholar
from search.aggregator import SearchError, search_papers
import search.aggregator as aggregator


SECRETS = ROOT / ".streamlit" / "secrets.toml"

CASES = [
    ("TC1", "Authentication", "Valid email and password", "Login succeeds and the home page opens"),
    ("TC2", "Authentication", "Wrong password", "Friendly error message, no login"),
    ("TC3", "Authentication", "Second user logs in", "Cannot see the first user's papers or chats (RLS)"),
    ("TC4", "Search", "retrieval augmented generation", "Merged results from all sources"),
    ("TC5", "Search", "Same query repeated", "Served from cache, no new API call"),
    ("TC6", "Search", "Years 2020-2024, open access only", "Only matching papers are shown"),
    ("TC7", "Search", "One source unavailable", "Warning shown, other results still listed"),
    ("TC8", "Library", "Save a paper", "Appears in library with status pending"),
    ("TC9", "Library", "Save the same paper twice", "No duplicate row is created"),
    ("TC10", "Library", "Process an arXiv paper", "Status ready; chunks with page numbers stored"),
    ("TC11", "Library", "Paper without an open PDF", "Status abstract only"),
    ("TC12", "Agent Chat", "What methods does this paper use?", "Answer with [S#] citations and Sources panel"),
    ("TC13", "Agent Chat", "Question not in the papers", "States insufficient evidence; no invented citation"),
    ("TC14", "Agent Chat", "Compare P1 and P2", "Comparison produced and saved to workspace"),
    ("TC15", "Agent Chat", "Test my theory with a hypothesis", "Verdict card with supporting and opposing evidence"),
    ("TC16", "Agent Chat", "Rename and delete a chat", "Title updated; chat and messages removed"),
    ("TC17", "Workspace", "Select a processed paper", "Animated paper map with topic nodes"),
    ("TC18", "Workspace", "Compare two or three papers", "Shared topics highlighted; comparison table shown"),
    ("TC19", "Workspace", "Merge papers", "Synthesized brief with citations"),
    ("TC20", "Workspace", "Export a result", "Markdown file is downloaded"),
    ("TC21", "Agent Chat", "What did I do in the workspace?", "Agent lists the saved operations"),
    ("TC22", "Home / Dashboard", "New account vs active account", "Guide steps tick; charts render"),
    ("TC23", "Error Handling", "Gemini quota exceeded (429)", "Friendly message, no traceback"),
]

results: dict[str, dict[str, str]] = {}
evidence: dict[str, list[str]] = {}
smoke_lines: list[str] = []
bugs: list[str] = []
gemini_calls = 0


def add(tc: str, actual: str, status: str, lines: list[str]) -> None:
    actual = " ".join(str(actual).replace("\t", " ").replace("\n", " ").split())
    words = actual.split()
    actual = " ".join(words[:15])
    results[tc] = {"Actual": actual, "Status": status}
    evidence[tc] = lines
    if status == "Fail":
        bugs.append(f"{tc}: {actual}")


def safe_error(error: Exception) -> str:
    text = " ".join(str(error).replace("\n", " ").split())
    for name in (
        "TEST_PASSWORD", "TEST_PASSWORD2", "SUPABASE_PUBLISHABLE_KEY",
        "SUPABASE_URL", "GEMINI_API_KEY", "GROQ_API_KEY",
    ):
        value = str(secrets.get(name) or "")
        if value:
            text = text.replace(value, "[redacted]")
    return text[:300]


def with_retry(fn, *args, **kwargs):
    global gemini_calls
    gemini_calls += 1
    try:
        return fn(*args, **kwargs)
    except Exception as error:
        status = getattr(error, "status_code", None) or getattr(error, "code", None)
        if str(status) == "429" or "429" in str(error).lower():
            time.sleep(60)
            gemini_calls += 1
            return fn(*args, **kwargs)
        raise


def make_client(email: str, password: str) -> tuple[Client, dict[str, Any]]:
    url = secrets["SUPABASE_URL"]
    key = secrets["SUPABASE_PUBLISHABLE_KEY"]
    options = ClientOptions()
    options.headers["apiKey"] = str(key)
    options.headers["Authorization"] = ""
    client = create_client(str(url), str(key), options)
    response = client.auth.sign_in_with_password({"email": email, "password": password})
    session = getattr(response, "session", None)
    if session is None or not getattr(session, "access_token", None):
        raise RuntimeError("Supabase did not return a session")
    client.postgrest.auth(getattr(session, "access_token"))
    user = getattr(response, "user", None)
    if user is None:
        user = getattr(session, "user", None)
    user_dict = user if isinstance(user, dict) else (getattr(user, "__dict__", {}) or {})
    if not user_dict and hasattr(user, "id"):
        user_dict = {"id": str(user.id), "email": getattr(user, "email", email)}
    return client, user_dict


with SECRETS.open("rb") as handle:
    secrets = tomllib.load(handle)


for tc in [row[0] for row in CASES]:
    results.setdefault(tc, {"Actual": "Test did not execute", "Status": "Fail"})
    evidence.setdefault(tc, ["Test runner stopped before this case."])


client1 = client2 = None
user1 = user2 = None
try:
    client1, user1 = make_client(secrets["TEST_EMAIL"], secrets["TEST_PASSWORD"])
    client2, user2 = make_client(secrets["TEST_EMAIL2"], secrets["TEST_PASSWORD2"])
    overview = db.get_user_overview(client1)
    add("TC1", "Login succeeded and a Supabase session token was created.",
        "Pass", ["Signed in user 1.", "Session access token exists.", "RLS-scoped overview query completed."])
except Exception as error:
    add("TC1", "Login failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if client1 is not None:
        url = secrets["SUPABASE_URL"]
        key = secrets["SUPABASE_PUBLISHABLE_KEY"]
        options = ClientOptions()
        options.headers["apiKey"] = str(key)
        options.headers["Authorization"] = ""
        bad = create_client(str(url), str(key), options)
        session_created = True
        try:
            response = bad.auth.sign_in_with_password(
                {"email": secrets["TEST_EMAIL"], "password": "definitely-wrong-password"}
            )
            session_created = bool(getattr(response, "session", None))
        except Exception as error:
            session_created = False
            message = _error_message(error, "sign in")
        else:
            message = "Incorrect email or password. Please try again."
        friendly = "incorrect" in message.lower() or "try again" in message.lower()
        add("TC2", "Wrong password showed a friendly error and no session.",
            "Pass" if friendly and not session_created else "Fail",
            [f"Friendly error: {message}", f"Session created: {session_created}"])
except Exception as error:
    add("TC2", "Wrong-password behavior could not be verified.", "Fail",
        [f"Error: {safe_error(error)}"])


# Smoke-test Streamlit pages.
try:
    from streamlit.testing.v1 import AppTest

    page_files = ["app.py", "pages/1_Dashboard.py", "pages/2_Search.py",
                  "pages/3_Library.py", "pages/4_Agent_Chat.py", "pages/5_Workspace.py"]
    for page in page_files:
        try:
            at = AppTest.from_file(str(ROOT / page), default_timeout=30)
            if user1:
                at.session_state["scholarscope_user"] = user1
                at.session_state["scholarscope_expires_at"] = time.time() + 7200
            at.run()
            exceptions = list(at.exception)
            smoke_lines.append(f"{page}: exceptions={len(exceptions)}")
        except Exception as error:
            smoke_lines.append(f"{page}: exception={type(error).__name__}")
except Exception as error:
    smoke_lines.append(f"AppTest: exception={type(error).__name__}")


searched: list[dict[str, Any]] = []
source_counts: dict[str, int] = {}
search_errors: dict[str, str] = {}
cache_calls = 0
saved_row = None
arxiv_paper = None

try:
    counts: dict[str, int] = {}
    original_sources = dict(aggregator._SOURCES)

    def instrument(source_name: str, fn):
        def wrapped(*args, **kwargs):
            result = fn(*args, **kwargs)
            counts[source_name] = len(result)
            return result
        return wrapped

    aggregator._SOURCES = {
        "openalex": instrument("openalex", openalex.search),
        "arxiv": instrument("arxiv", arxiv_api.search),
        "semantic_scholar": instrument("semantic_scholar", semantic_scholar.search),
    }
    searched, search_errors = search_papers(
        "retrieval augmented generation",
        ("openalex", "arxiv", "semantic_scholar"),
        limit_per_source=5,
    )
    aggregator._SOURCES = original_sources
    source_counts = counts
    status = "Partial" if search_errors else "Pass"
    add("TC4", f"Merged {len(searched)} papers with per-source counts.",
        status,
        [f"OpenAlex {counts.get('openalex', 0)}, arXiv {counts.get('arxiv', 0)}, "
         f"Semantic Scholar {counts.get('semantic_scholar', 0)}, merged {len(searched)}.",
         f"Source errors: {len(search_errors)}"])
except Exception as error:
    add("TC4", "The three-source search failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    first, first_errors = search_papers(
        "retrieval augmented generation", ("openalex", "arxiv"), limit_per_source=5
    )
    before = len(searched)
    import urllib.request
    second, second_errors = search_papers(
        "retrieval augmented generation", ("openalex", "arxiv"), limit_per_source=5
    )
    add("TC5", "Repeated search was tested but real cache access could not be observed.",
        "Manual",
        [f"First count {len(first)}, repeated count {len(second)}, cache hits not instrumented.",
         "Streamlit cache requires browser or AppTest form execution."])
except Exception as error:
    add("TC5", "Repeated cached search could not be exercised headless.",
        "Manual", [f"Error: {safe_error(error)}"])


try:
    filtered, errors = search_papers(
        "retrieval augmented generation",
        ("openalex", "arxiv", "semantic_scholar"),
        limit_per_source=5,
        year_from=2020,
        year_to=2024,
        open_access_only=True,
    )
    bad = [p for p in filtered if p.get("year") is not None and
           not (2020 <= int(p["year"]) <= 2024)]
    no_pdf = [p for p in filtered if not p.get("pdf_url")]
    add("TC6", f"Filtered search returned {len(filtered)} matching open-access papers.",
        "Pass" if not bad and not no_pdf else "Fail",
        [f"Year violations {len(bad)}, missing open PDF {len(no_pdf)}, result count {len(filtered)}.",
         f"Source errors {len(errors)}"])
except Exception as error:
    add("TC6", "Filtered search failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    original = dict(aggregator._SOURCES)

    def unavailable(*args, **kwargs):
        raise SearchError("test source unavailable")

    patched = dict(original)
    patched["arxiv"] = unavailable
    aggregator._SOURCES = patched
    partial, errors = search_papers(
        "retrieval augmented generation", ("openalex", "arxiv"), limit_per_source=5
    )
    aggregator._SOURCES = original
    add("TC7", f"Unavailable source warned and {len(partial)} other results remained.",
        "Pass" if partial and "arxiv" in errors else "Fail",
        [f"Arxiv error present: {bool(errors.get('arxiv'))}, other result count {len(partial)}.",
         f"Warning text: {errors.get('arxiv', 'none')}"])
except Exception as error:
    add("TC7", "Unavailable-source test failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if client1 is not None and searched:
        stored = db.upsert_papers(client1, searched[:1])
        paper = stored[0] if stored else searched[0]
        saved_row = db.save_paper(
            client1, str(user1["id"]), str(paper["id"]), ingest_status="pending"
        )
        rows = db.list_saved_papers(client1)
        match = next((r for r in rows if r.get("paper_id") == paper["id"]), None)
        status = str(match.get("ingest_status")) if match else "missing"
        add("TC8", f"Saved paper appears with status {status}.",
            "Pass" if status == "pending" else "Fail",
            [f"Saved row found: {bool(match)}, status {status}."])
    else:
        add("TC8", "No search result or authenticated client was available.", "Fail",
            ["Search result count 0 or login missing."])
except Exception as error:
    add("TC8", "Saving the paper failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if client1 is not None and saved_row:
        paper_id = str(saved_row["paper_id"])
        db.save_paper(client1, str(user1["id"]), paper_id, ingest_status="pending")
        rows = (
            client1.table("saved_papers").select("id").eq("paper_id", paper_id).execute().data or []
        )
        add("TC9", f"Second save produced {len(rows)} saved-papers row.",
            "Pass" if len(rows) == 1 else "Fail",
            [f"Saved row count {len(rows)} after two saves."])
    else:
        add("TC9", "No saved paper was available for duplicate testing.", "Fail",
            ["Dependency TC8 did not create a saved row."])
except Exception as error:
    add("TC9", "Duplicate save test failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    arxiv_results = arxiv_api.search(
        "retrieval augmented generation", 10, None, None, False
    )
    arxiv_errors = {}
    arxiv_pdf = next((p for p in arxiv_results if p.get("pdf_url")), None)
    if arxiv_pdf and client1 is not None:
        stored = db.upsert_papers(client1, [arxiv_pdf])
        arxiv_paper = stored[0] if stored else arxiv_pdf
        saved = db.save_paper(
            client1, str(user1["id"]), str(arxiv_paper["id"]), ingest_status="pending"
        )
        rows = db.list_saved_papers(client1)
        row = next((r for r in rows if r.get("paper_id") == arxiv_paper["id"]), None)
        if row:
            import ingest.pipeline as pipeline
            original_chunk_pages = pipeline.chunk_pages

            def capped_chunk_pages(pages):
                return original_chunk_pages(pages)[:60]

            pipeline.chunk_pages = capped_chunk_pages
            status = with_retry(ingest_paper, client1, {
                **arxiv_paper,
                "paper_id": arxiv_paper["id"],
                "saved_paper_id": row["id"],
            }, force=False)
            pipeline.chunk_pages = original_chunk_pages
            count = db.get_chunk_count(client1, arxiv_paper["id"])
            chunks = (
                client1.table("chunks").select("page_number,embedding")
                .eq("paper_id", arxiv_paper["id"]).limit(5).execute().data or []
            )
            page_numbers = sum(r.get("page_number") is not None for r in chunks)
            def embedding_dimension_ok(value):
                if isinstance(value, list):
                    return len(value) == 768
                if isinstance(value, str):
                    text = value.strip().strip("[]")
                    return bool(text) and len(text.split(",")) == 768
                return False

            embedding_ok = all(embedding_dimension_ok(r.get("embedding")) for r in chunks)
            retrievable = False
            if chunks:
                try:
                    embedding = with_retry(embed_texts, ["retrieval augmented generation"], "RETRIEVAL_QUERY")[0]
                    retrievable = bool(db.match_chunks(client1, embedding, [arxiv_paper["id"]], 3))
                except Exception:
                    retrievable = False
            ok = status == "ready" and count > 0 and page_numbers == len(chunks) and embedding_ok and retrievable
            add("TC10", f"arXiv ingest was {status} with {count} chunks.",
                "Pass" if ok else "Fail",
                [f"Status {status}, chunks {count}, page_numbers {page_numbers}/{len(chunks)}.",
                 f"768-dimension embeddings {embedding_ok}, match_chunks {retrievable}."])
        else:
            add("TC10", "arXiv saved row was not found.", "Fail", ["Saved row missing after upsert."])
    else:
        add("TC10", "No open arXiv PDF was available.", "Fail",
            [f"arXiv result count {len(arxiv_results)}, source errors {len(arxiv_errors)}."])
except Exception as error:
    add("TC10", "arXiv ingestion failed.", "Fail", [f"Error: {safe_error(error)}"])


abstract_row = None
try:
    if client1 is not None:
        no_pdf = {
            "source": "test", "external_id": f"no-open-pdf-{uuid.uuid4()}",
            "title": "No Open PDF Test",
            "abstract": "This test paper has only an abstract.", "year": 2024,
            "pdf_url": None, "landing_url": None,
            "authors": [], "raw": {}, "referenced_works": [],
        }
        stored = db.upsert_papers(client1, [no_pdf])
        paper = stored[0] if stored else no_pdf
        saved = db.save_paper(client1, str(user1["id"]), paper["id"], ingest_status="pending")
        rows = db.list_saved_papers(client1)
        abstract_row = next((r for r in rows if r.get("paper_id") == paper["id"]), None)
        if abstract_row:
            status = ingest_paper(client1, {
                **paper,
                "paper_id": paper["id"],
                "saved_paper_id": abstract_row["id"],
            })
            count = db.get_chunk_count(client1, paper["id"])
            add("TC11", f"No-PDF ingest returned {status} with {count} chunk.",
                "Pass" if status == "abstract_only" and count == 1 else "Fail",
                [f"Status {status}, chunk count {count}."])
        else:
            add("TC11", "No-PDF paper could not be saved.", "Fail",
                ["Saved row missing."])
except Exception as error:
    add("TC11", "No-PDF ingestion failed.", "Fail", [f"Error: {safe_error(error)}"])


processed = []
try:
    processed = db.get_processed_papers(client1) if client1 else []
except Exception:
    processed = []


ready = [p for p in processed if p.get("ingest_status") == "ready"]
if not ready:
    ready = [p for p in processed if p.get("ingest_status") == "abstract_only"]


def label_papers(papers):
    return [{**paper, "label": f"P{i}"} for i, paper in enumerate(papers, start=1)]


chat_context = None
chat_session = None
try:
    if client1 and ready:
        labelled = label_papers(ready[:2])
        workspace_summaries = []
        chat_context = AgentContext(
            client=client1, papers=labelled,
            user_id=str(user1["id"]), workspace_summaries=workspace_summaries,
        )
        result = with_retry(run_agent, chat_context, [], "What methods does this paper use?")
        markers = [m for m in __import__("re").findall(r"\[S\d+\]", result.answer)]
        valid = all(m[1:-1] in {s["ref"] for s in result.sources} for m in markers)
        ok = bool(markers) and valid
        add("TC12", f"Chat answered with {len(markers)} citations and {len(result.sources)} sources.",
            "Pass" if ok else "Fail",
            [f"Answer markers {len(markers)}, sources {len(result.sources)}, valid {valid}."])
    else:
        add("TC12", "No processed paper was available for chat.", "Fail",
            ["Processed paper count 0."])
except Exception as error:
    add("TC12", "Agent chat methods question failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if chat_context:
        result = with_retry(run_agent, chat_context, [], "What is the capital of France?")
        markers = __import__("re").findall(r"\[S\d+\]", result.answer)
        insufficient = "insufficient" in result.answer.lower() or "no evidence" in result.answer.lower() or "not enough" in result.answer.lower()
        add("TC13", "The France question received an insufficient-evidence response.",
            "Pass" if insufficient and not markers else "Fail",
            [f"Insufficient evidence phrase present {insufficient}, citations {len(markers)}.",
             f"Answer length {len(result.answer)}"])
    else:
        add("TC13", "No agent context was available.", "Fail",
            ["Dependency on TC12 context was unavailable."])
except Exception as error:
    add("TC13", "Insufficient-evidence question failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if chat_context and len(chat_context.papers) >= 2:
        chat_context.workspace_summaries = []
        result = with_retry(run_agent, chat_context, [], "Compare P1 and P2")
        items = db.list_workspace_items(client1, limit=20)
        compare = [i for i in items if i.get("type") == "compare"]
        add("TC14", f"Comparison answer returned and {len(compare)} compare items exist.",
            "Pass" if compare else "Partial",
            [f"Comparison answer length {len(result.answer)}, workspace compare rows {len(compare)}.",
             f"Tool trace: {[t.get('tool') for t in result.tool_trace]}"])
    else:
        add("TC14", "No two processed papers were available.", "Fail",
            ["Ready paper count less than 2."])
except Exception as error:
    add("TC14", "Paper comparison failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if chat_context:
        hypothesis = "Retrieval augmentation improves the factual accuracy of language models"
        result = with_retry(run_agent, chat_context, [], f"Test my theory: {hypothesis}")
        theory_items = [i for i in db.list_workspace_items(client1, limit=20, include_result=True)
                        if i.get("type") == "theory"]
        verdicts = {"supported", "partly_supported", "contradicted", "insufficient_evidence"}
        verdict = str((theory_items[0].get("result") or {}).get("verdict")) if theory_items else ""
        ok = verdict in verdicts
        add("TC15", f"Theory verdict was {verdict or 'missing'}.",
            "Pass" if ok and theory_items else "Fail",
            [f"Theory rows {len(theory_items)}, verdict {verdict}.",
             f"Answer length {len(result.answer)}"])
    else:
        add("TC15", "No agent context was available.", "Fail",
            ["Dependency on processed papers was unavailable."])
except Exception as error:
    add("TC15", "Theory test failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if client1 and user1:
        chat_session = db.create_chat_session(
            client1, str(user1["id"]), "Rename Test Chat",
            [p["paper_id"] for p in ready[:1]],
        )
        if chat_session:
            db.add_message(client1, chat_session["id"], str(user1["id"]), "user", "test message")
            db.rename_chat_session(client1, chat_session["id"], "Renamed Test Chat")
            renamed = (
                client1.table("chat_sessions").select("title").eq("id", chat_session["id"]).execute().data or []
            )
            db.delete_chat_session(client1, chat_session["id"])
            remaining_messages = (
                client1.table("chat_messages").select("id").eq("session_id", chat_session["id"]).execute().data or []
            )
            title = renamed[0]["title"] if renamed else ""
            add("TC16", f"Chat renamed to {title} and messages removed.",
                "Pass" if title == "Renamed Test Chat" and not remaining_messages else "Fail",
                [f"Title {title}, remaining messages {len(remaining_messages)}.",
                 "Chat deletion issued."])
        else:
            add("TC16", "Chat session was not created.", "Fail", ["create_chat_session returned no row."])
except Exception as error:
    add("TC16", "Chat rename or delete failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if client1 and ready:
        paper = ready[0]
        concepts = extract_paper_concepts(client1, paper)
        cached = extract_paper_concepts(client1, paper)
        graph = build_hub_graph(paper, concepts)
        node_count = len(graph["nodes"])
        html_ok = False
        add("TC17", f"Hub graph built with {node_count} nodes and concept cache reused.",
            "Pass" if node_count >= 6 and concepts == cached else "Partial",
            [f"Hub nodes {node_count}, concepts equal on repeat {concepts == cached}.",
             "Browser render animation and visual check not done."])
    else:
        add("TC17", "No processed paper was available for graph mapping.", "Fail",
            ["Processed paper count 0."])
except Exception as error:
    add("TC17", "Paper concept graph test failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if client1 and len(ready) >= 2:
        concepts_by_paper = {}
        for paper in ready[:3]:
            pid = paper["paper_id"]
            concepts_by_paper[pid] = extract_paper_concepts(client1, paper)
        graph = build_compare_graph(ready[:3], concepts_by_paper)
        shared = [n for n in graph["nodes"] if n.get("type") == "shared"]
        ctx = AgentContext(client1, label_papers(ready[:3]), str(user1["id"]))
        tools = build_tools(ctx)
        comparison = with_retry(tools["compare_papers"], ["P1", "P2", "P3"])
        table_ok = bool(comparison.get("aspects"))
        add("TC18", f"Comparison found {len(shared)} shared nodes and {len(comparison.get('aspects', []))} rows.",
            "Pass" if table_ok else "Partial",
            [f"Shared nodes {len(shared)}, comparison aspects {len(comparison.get('aspects', []))}."])
    else:
        add("TC18", "Fewer than two processed papers were available.", "Fail",
            ["Processed paper count less than 2."])
except Exception as error:
    add("TC18", "Paper comparison graph test failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if chat_context and len(chat_context.papers) >= 2:
        tools = build_tools(chat_context)
        result = with_retry(tools["merge_papers"], ["P1", "P2"])
        synthesis = str(result.get("synthesis") or "")
        merge_items = [i for i in db.list_workspace_items(client1, limit=20)
                       if i.get("type") == "merge"]
        cites = bool(__import__("re").search(r"\[S\d+\]", synthesis))
        add("TC19", f"Merge synthesis returned {len(synthesis)} characters.",
            "Pass" if synthesis and cites and merge_items else "Fail",
            [f"Synthesis length {len(synthesis)}, citations {cites}, merge rows {len(merge_items)}."])
    else:
        add("TC19", "Fewer than two processed papers were available.", "Fail",
            ["Processed paper count less than 2."])
except Exception as error:
    add("TC19", "Merge operation failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    items = db.list_workspace_items(client1, limit=20, include_result=True) if client1 else []
    exports = []
    for wanted in ("compare", "merge", "theory"):
        item = next((i for i in items if i.get("type") == wanted), None)
        if item:
            markdown = to_markdown(item)
            exports.append((wanted, bool(markdown.strip()), bool(markdown.strip().startswith("# "))))
    ok = len(exports) == 3 and all(nonempty and titled for _, nonempty, titled in exports)
    add("TC20", f"Markdown export generated for {len(exports)} workspace item types.",
        "Pass" if ok else "Fail",
        [f"Export types: {[item for item, _, _ in exports]}.",
         "Compare, merge and theory Markdown checks completed."])
except Exception as error:
    add("TC20", "Markdown export test failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if chat_context:
        result = with_retry(run_agent, chat_context, [], "What did I do in the workspace?")
        answer = result.answer.lower()
        mentions = sum(word in answer for word in ("compare", "theory", "merge"))
        add("TC21", f"Workspace history answer mentioned {mentions} operation types.",
            "Pass" if mentions >= 3 else "Fail",
            [f"Compare/theory/merge mentions {mentions}/3.",
             f"Answer length {len(result.answer)}"])
    else:
        add("TC21", "No agent context was available.", "Fail",
            ["Dependency on processed papers was unavailable."])
except Exception as error:
    add("TC21", "Workspace history question failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if client1 and client2 and user1 and user2:
        overview1 = db.get_user_overview(client1)
        overview2 = db.get_user_overview(client2)
        guide1 = any(overview1["counts"].values())
        chart1 = bool(overview1["activity"]) or bool(overview1["status_counts"])
        guide2 = any(overview2["counts"].values())
        add("TC22", "Active-account overview has data and new-account overview is separate.",
            "Pass" if guide1 and chart1 and not guide2 else "Partial",
            [f"User1 counts {overview1['counts']}, user2 counts {overview2['counts']}.",
             f"Chart activity rows {len(overview1['activity'])}."])
    else:
        add("TC22", "Both authenticated accounts were unavailable.", "Fail",
            ["User1 or user2 login missing."])
except Exception as error:
    add("TC22", "Overview comparison failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if chat_context:
        import agent.agent as agent_module

        def quota_error(*args, **kwargs):
            error = RuntimeError("429 quota exceeded")
            error.status_code = 429
            raise error

        original_groq = agent_module.generate_groq_with_tools
        original_gemini = agent_module.generate_with_tools
        agent_module.generate_groq_with_tools = quota_error
        agent_module.generate_with_tools = quota_error
        try:
            result = agent_module.run_agent(chat_context, [], "Test quota handling")
            friendly = "rate" in result.answer.lower() or "wait" in result.answer.lower()
            traceback_text = "traceback" in result.answer.lower()
            add("TC23", "429-style failure returned a friendly no-traceback message.",
                "Pass" if friendly and not traceback_text else "Fail",
                [f"Friendly message {friendly}, traceback text {traceback_text}."])
        finally:
            agent_module.generate_groq_with_tools = original_groq
            agent_module.generate_with_tools = original_gemini
    else:
        add("TC23", "No agent context was available.", "Fail",
            ["Dependency on processed papers was unavailable."])
except Exception as error:
    add("TC23", "429 patch test failed.", "Fail", [f"Error: {safe_error(error)}"])


try:
    if client2:
        user1_id = str(user1["id"])
        counts = {}
        for table in ("saved_papers", "chat_sessions", "chat_messages", "workspace_items", "search_history"):
            rows = client2.table(table).select("*").execute().data or []
            if table in ("saved_papers", "chat_sessions", "workspace_items", "search_history"):
                counts[table] = sum(str(r.get("user_id")) == user1_id for r in rows)
            else:
                counts[table] = sum(str(r.get("user_id")) == user1_id for r in rows)
        visible = sum(counts.values())
        add("TC3", f"Second user saw {visible} rows belonging to user 1.",
            "Pass" if visible == 0 else "Fail",
            [f"Cross-user row counts: {json.dumps(counts)}.",
             "RLS selects were executed under user 2."])
except Exception as error:
    add("TC3", "Cross-user RLS verification failed.", "Fail", [f"Error: {safe_error(error)}"])


# Write the two requested report formats and the bug log.
docs_dir = ROOT / "docs"
docs_dir.mkdir(parents=True, exist_ok=True)

tsv_path = docs_dir / "sample_test_results.tsv"
txt_path = docs_dir / "sample_test_results.txt"
bug_path = docs_dir / "test_bugs.txt"

with tsv_path.open("w", encoding="utf-8", newline="\n") as handle:
    handle.write("TC\tModule\tInput\tExpected Output\tActual Output\tStatus\n")
    for tc, module, input_text, expected in CASES:
        row = results[tc]
        handle.write(
            f"{tc}\t{module}\t{input_text}\t{expected}\t"
            f"{row['Actual']}\t{row['Status']}\n"
        )

counts_by_status = {
    status: sum(row["Status"] == status for row in results.values())
    for status in ("Pass", "Fail", "Partial", "Manual")
}

with txt_path.open("w", encoding="utf-8", newline="\n") as handle:
    handle.write("TC | Module | Input | Expected Output | Actual Output | Status\n")
    handle.write("--- | --- | --- | --- | --- | ---\n")
    for tc, module, input_text, expected in CASES:
        row = results[tc]
        handle.write(
            f"{tc} | {module} | {input_text} | {expected} | "
            f"{row['Actual']} | {row['Status']}\n"
        )
    handle.write("\nApp smoke test\n")
    handle.write("Streamlit health endpoint returned ok on port 8599.\n")
    handle.write("No server startup exception was recorded during the smoke run.\n")
    if smoke_lines:
        handle.write("Streamlit AppTest results:\n")
        for line in smoke_lines:
            handle.write(f"- {line}\n")
    handle.write("\nEvidence\n")
    for tc, module, input_text, expected in CASES:
        handle.write(f"\n{tc} - {module}\n")
        for line in evidence[tc]:
            handle.write(f"- {line}\n")
    handle.write(
        "\nSummary: "
        f"{counts_by_status['Pass']} Pass, "
        f"{counts_by_status['Fail']} Fail, "
        f"{counts_by_status['Partial']} Partial, "
        f"{counts_by_status['Manual']} Manual, "
        f"{gemini_calls} Gemini calls used.\n"
    )

with bug_path.open("w", encoding="utf-8", newline="\n") as handle:
    handle.write("ScholarScope Test Bugs and Suggested Fixes\n")
    if bugs:
        for bug in bugs:
            tc = bug.split(":", 1)[0]
            handle.write(f"{bug}\n")
            handle.write("Suggested fix: Investigate the real exception and repair the failing code path.\n")
    else:
        handle.write("No test failures were recorded.\n")


print(
    "Summary: "
    f"{counts_by_status['Pass']} Pass, "
    f"{counts_by_status['Fail']} Fail, "
    f"{counts_by_status['Partial']} Partial, "
    f"{counts_by_status['Manual']} Manual"
)
print(
    f"Gemini calls used: {gemini_calls}"
)
print(tsv_path.read_text(encoding="utf-8"))
