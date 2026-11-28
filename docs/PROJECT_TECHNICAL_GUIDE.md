# ScholarScope: Technical Project Guide

This guide describes the project as it is implemented in this repository. It is
intended to help you understand the code, answer technical questions, and
present the project clearly. It deliberately does not include any API keys,
passwords, tokens, or the contents of local secrets files.

## 1. The project in one minute

ScholarScope is a Streamlit research workspace. A user can search scholarly
paper indexes, save papers to a personal library, process accessible PDFs into
page-aware text chunks, and ask an AI research agent questions grounded in
those chunks. Answers can include citations such as `[S1]` that point to a
specific paper and page. Users can also explore extracted paper concepts in a
graph, compare multiple papers, create a merged evidence brief, and revisit
saved research operations.

The central technical idea is **retrieval-augmented generation (RAG)**:

1. Extract and divide paper text into chunks.
2. Convert each chunk into a numeric embedding.
3. Store the text and embedding in PostgreSQL with pgvector.
4. Embed a user question and find similar chunks from the selected papers.
5. Give only the retrieved evidence to the language model and display its
   source references.

The database is Supabase PostgreSQL. Supabase Auth handles accounts. Groq is
preferred for chat and text generation when configured; Gemini is used for
embeddings and is the text-generation fallback. Search results come from
OpenAlex, arXiv, and Semantic Scholar. Search is not performed by the chat
model.

## 2. A short presentation script

> “ScholarScope helps researchers move from discovering papers to asking
> evidence-based questions about them. The interface is built with Streamlit.
> Supabase provides authentication and a PostgreSQL database with pgvector for
> semantic retrieval. Search requests run concurrently against OpenAlex,
> Semantic Scholar, and arXiv. When I process a paper, the app downloads an
> accessible PDF, extracts text page by page with PyMuPDF, creates overlapping
> chunks, embeds the chunks with Gemini, and stores them in Supabase. During a
> chat, the question is embedded, relevant chunks are retrieved from the
> selected papers, and the AI model produces an answer with source references.
> Groq is preferred for generation when configured; Gemini supplies embeddings.
> The Workspace uses those same papers and evidence to make concept maps,
> comparisons, and synthesis briefs.”

Do not claim that every PDF can be read: scanned/image-only PDFs are not OCR
processed. If a PDF cannot be downloaded or parsed but an abstract exists, the
paper can be indexed as **abstract only**.

## 3. Application layout and main modules

```text
app.py                    Login/sign-up screen and signed-in Home page
pages/
  1_Dashboard.py          Research activity charts and library management
  2_Search.py             Search papers and save them to the library
  3_Library.py            View, annotate, remove, and process saved papers
  4_Agent_Chat.py         Evidence-grounded chat and theory testing
  5_Workspace.py          Concept map, compare, merge, and saved history
components/ui.py          Shared theme, sidebar, cards, and status badges
core/
  auth.py                 Supabase Auth and browser-session handling
  config.py               Secret lookup and model/embedding constants
  supabase_client.py      Authenticated Supabase client and health check
  db.py                   Small database read/write operations
  llm.py                  Groq/Gemini text, tools, and embedding calls
  export.py               Markdown export for saved Workspace results
agent/
  agent.py                Tool-calling loop and normalized agent result
  prompts.py              Evidence-first system prompt
  tools.py                Retrieval and research-operation tools
search/                   Provider clients and shared search aggregation
ingest/                   PDF download, text extraction, chunking, indexing
graph/                    Concept extraction, graph building, graph rendering
sql/                      PostgreSQL schema and Workspace migration
scripts/                  Local ingestion and Supabase diagnostic scripts
```

The app runs from the repository root with `streamlit run app.py`. Streamlit
runs the selected script from top to bottom on interactions; `st.session_state`
holds small bits of UI state between reruns. Durable user data is stored in
Supabase, not in Streamlit session state.

## 4. Technology and libraries

| Technology | What it does here |
| --- | --- |
| Python | Application language and provider/database integration. |
| Streamlit | Multi-page UI, forms, chat controls, session state, and HTML components. |
| Supabase | Hosted PostgreSQL, user authentication, database REST API, and access-token handling. |
| PostgreSQL | Relational storage for papers, users' saved papers, chats, messages, chunks, and Workspace results. |
| pgvector | Stores 768-dimensional vectors and ranks chunks by cosine distance. |
| `supabase` Python package | Creates an SDK client for Supabase Auth, PostgREST table operations, and RPC calls. |
| Groq Chat Completions API | Optional preferred text-generation and function-calling provider. Called over HTTPS with `requests`. |
| Google Gemini (`google-genai`) | Text-generation fallback and embedding generation. Embedding generation is always Gemini in the current code. |
| OpenAlex API | Scholarly work search and paper metadata. |
| arXiv Atom API | Preprint search, metadata, abstracts, and conventional PDF links. |
| Semantic Scholar Graph API | Paper search, abstracts, metadata, citation counts, and open-access PDF links. |
| `requests` | HTTP calls to search APIs, Groq, PDF URLs, and Supabase health endpoints. |
| PyMuPDF (`fitz`) | Extracts text from PDFs one page at a time; it does not OCR scanned pages. |
| Tenacity | Bounded retry handling for AI provider rate limits. |
| Plotly | Dashboard charts. |
| pandas | Builds the paper-comparison table. |
| `streamlit.components.v1` | Embeds the interactive graph HTML in a Streamlit page. |
| force-graph JavaScript | Browser-side force-directed graph rendering, loaded from jsDelivr. |
| Standard library | `json`, `re`, `datetime`, `concurrent.futures`, `xml.etree.ElementTree`, `hashlib`, `logging`, `pathlib`, `typing`, and other standard modules support parsing and app logic. |

Dependencies are listed in [requirements.txt](../requirements.txt). They are
not version-pinned there, so a fresh install may resolve newer compatible
versions than the ones used during development.

## 5. Providers and external services

### Scholarly search providers

Search is a collection of direct API clients, not a Google/Bing web-search
engine and not an LLM search feature.

| Provider | API used | Notes |
| --- | --- | --- |
| OpenAlex | `https://api.openalex.org/works` | Retrieves scholarly works, abstracts (reconstructed from OpenAlex's inverted index), authors, year, venue, citation count, DOI, and open-access PDF location. An API key and contact email can be configured. |
| arXiv | `https://export.arxiv.org/api/query` | Retrieves preprints over the Atom API. The app builds the standard arXiv PDF and abstract URLs. A `CONTACT_EMAIL` is required by this client. arXiv does not provide citation counts here. |
| Semantic Scholar | `https://api.semanticscholar.org/graph/v1/paper/search` | Retrieves paper metadata and open-access PDF information. An API key is optional but can help with rate limits. |

Each provider converts its response into the same internal paper shape:
`source`, `external_id`, `doi`, `title`, `authors`, `abstract`, `year`,
`venue`, `citation_count`, `pdf_url`, `landing_url`, `referenced_works`, and
`raw`. The common shape lets the UI and database treat provider results
consistently.

### AI providers

- **Groq text generation:** If `GROQ_API_KEY` is present,
  `core.llm.using_groq()` returns true. Text and JSON generation then use
  Groq's OpenAI-compatible endpoint:
  `https://api.groq.com/openai/v1/chat/completions`.
  The configured model is `GROQ_MODEL`, defaulting to
  `openai/gpt-oss-20b`. The agent translates the app's tool definitions to
  OpenAI-compatible function-tool JSON and executes returned tool calls itself.
- **Gemini text generation:** If Groq is not configured, ordinary text and
  JSON generation use `google-genai` and `GEMINI_MODEL` (default
  `gemini-3.1-flash-lite`). The Agent Chat tool-calling loop also uses Gemini
  in this fallback case.
- **Gemini embeddings:** `embed_texts()` always uses Gemini, even when Groq is
  configured. The default embedding model is `gemini-embedding-001`, and the
  requested output dimension is 768. This is why the current app still
  requires `GEMINI_API_KEY` even if Groq handles chat.

AI requests have a 30-second timeout. The Gemini SDK is configured for one
attempt; the outer Tenacity decorator retries HTTP 429 errors up to three
attempts with a provider-suggested or exponential delay. The retry decorator
also wraps the Groq call, but provider outages are not blindly retried.

### Supabase services

- **Supabase Auth** issues user sessions and access/refresh tokens.
- **Supabase PostgreSQL** stores application records.
- **PostgREST** is used by the Supabase Python client for table operations.
- **Supabase RPC** calls the SQL function `match_chunks` for vector search.
- There is no separate SQLite database or custom FastAPI backend in this
  root-level app.

## 6. Database model

The canonical database setup is [sql/schema.sql](../sql/schema.sql).
`sql/migrations/002_workspace.sql` contains the Workspace table and
compatibility changes for `updated_at`, message metadata, and the chat-session
foreign key.

| Table | Purpose and important fields |
| --- | --- |
| `profiles` | App profile linked one-to-one to `auth.users`; email and display name. A trigger copies profile basics when Supabase creates a user. |
| `papers` | Shared scholarly metadata, keyed uniquely by `(source, external_id)`. Search upserts here so multiple users do not create duplicate provider records. |
| `search_history` | A user's query, search filters, result count, and timestamp. |
| `saved_papers` | Join between a user and a paper; stores notes, `saved_at`, and ingestion status (`pending`, `processing`, `ready`, `abstract_only`, or `failed`). `(user_id, paper_id)` is unique. |
| `chunks` | Page-aware text, chunk order, and a 768-dimensional vector, linked to a paper. `(paper_id, chunk_index)` is unique. |
| `chat_sessions` | A user's chat title, attached paper UUID array, and creation/update timestamps. |
| `chat_messages` | User/assistant conversation messages, citations, JSON metadata, and timestamp. Deleting a chat session cascades to its messages. |
| `workspace_items` | Saved maps, comparisons, merged briefs, theory tests, or gaps. Stores operation type, paper IDs, JSON result, short summary, and timestamp. |
| `paper_concepts` | Cached extracted concepts in JSONB, keyed by paper ID. |

The SQL creates the `vector` extension in the `extensions` schema and an HNSW
index using cosine-distance operations. The `match_chunks` function is
`SECURITY INVOKER`: it returns the closest non-null embeddings among the
provided paper IDs and limit, with similarity calculated as
`1 - (embedding <=> query_embedding)`.

### Authentication and row-level security

The UI signs the user in with Supabase Auth. The access token is kept in that
browser's Streamlit session state, and the Supabase client sends it as the
`Authorization: Bearer ...` header. The app refreshes expired sessions where
possible and clears the local session on sign-out.

RLS is enabled on the application tables. User-owned data such as saved
papers, searches, chats, messages, and Workspace items has owner policies
based on `auth.uid()`. Paper metadata, chunks, and concepts have policies that
allow authenticated users to read shared records; some also allow authenticated
inserts/updates. Chunk deletion is restricted to chunks whose paper is saved by
the current user. This shared-catalog design means the library and activity
are user-scoped while paper metadata and indexed chunks can be reused.

The app should use `SUPABASE_PUBLISHABLE_KEY`, never a Supabase service-role
or secret key. `check_supabase_connection()` tests the Auth health endpoint and
the `papers` table without printing credential values.

## 7. End-to-end data flow

### A. Search and save

1. The Search page collects terms, selected sources, publication-year range,
   open-access filter, sorting preference, and result count per source.
2. `search.aggregator.search_papers()` dispatches selected provider requests
   concurrently using `ThreadPoolExecutor`.
3. `search.common.get_response()` applies a 15-second HTTP timeout and one
   short retry for HTTP 429, then raises a provider-safe `SearchError`.
4. Provider adapters normalize fields. The aggregator round-robins results
   across sources, applies filters, de-duplicates by normalized DOI or title,
   and optionally sorts by citations or year.
5. `_cached_search()` caches search responses for 3600 seconds. Database
   writes occur outside the cache.
6. Results are upserted into `papers` by `(source, external_id)`. A separate
   `saved_papers` row is created only when the user explicitly clicks “Save to
   library.” Search parameters and result count are written to
   `search_history`.

The Search page initially enables OpenAlex and arXiv; Semantic Scholar is
available as an option. Search history can be revisited from the Dashboard.

### B. Process a saved paper

1. The Library page loads the user's saved papers and their related metadata.
2. `ingest.pipeline.ingest_paper()` marks the saved row `processing`.
3. `ingest.pdf_loader.download_pdf()` downloads a PDF only if the response
   looks like a PDF and does not exceed 25 MiB. It uses a 30-second timeout
   and a user-agent containing the configured contact email.
4. `extract_pages()` opens the PDF with PyMuPDF and collects text from pages
   with at least 50 extracted characters. The stored page numbers start at 1.
   There is no OCR step.
5. `chunk_pages()` cleans line-break hyphenation, collapses whitespace,
   drops references pages when it detects a late “References” or
   “Bibliography” heading, and splits each page separately. Chunks aim for
   about 1000 characters with a 150-character overlap; chunks under 100
   characters are dropped. At most 150 chunks are kept per paper.
6. If no PDF chunks are available but there is an abstract, title plus abstract
   is used as one chunk with page number 0, and the final status is
   `abstract_only`. If neither usable text nor an abstract exists, status is
   `failed`.
7. `embed_texts(..., task_type="RETRIEVAL_DOCUMENT")` sends chunk text to
   Gemini in batches (at most 100 inputs per request) and requests
   768-dimensional vectors.
8. The app inserts chunk text, page number, index, paper ID, and embedding
   into `chunks`, then marks the saved paper `ready` or `abstract_only`.

The Library provides single-paper processing/reprocessing and batch processing
for pending/failed papers. A paper marked `ready` has full-text chunks indexed;
`abstract_only` means only its abstract/title content is available to retrieval.

### C. Ask an evidence-based question

1. The Agent Chat page loads processed (ready or abstract-only) papers and
   existing chat sessions.
2. The current chat has a selectable paper scope. Those papers get temporary
   labels `P1`, `P2`, and so on. The model sees these labels rather than UUIDs.
3. The user's message is saved to `chat_messages`.
4. `agent.prompts.build_system_prompt()` tells the model to treat paper text
   as untrusted evidence, retrieve first for factual questions, cite claims,
   report missing evidence, and label hypotheses.
5. `agent.agent.run_agent()` invokes either Groq's OpenAI-compatible
   function-calling protocol or Gemini's function-calling protocol. It runs a
   manual bounded loop with a maximum of six tool steps.
6. A retrieval tool embeds the user's query with
   `task_type="RETRIEVAL_QUERY"`, then calls the `match_chunks` SQL function
   against only selected paper IDs. It filters matches below
   `SIMILARITY_THRESHOLD` (0.35), assigns stable per-turn source references
   such as `[S1]`, and retains paper title, page, text, and similarity.
7. The model receives retrieved passage data and returns an answer. Citation
   references from the answer are matched to actual retrieved sources.
8. The assistant answer, citations, structured result, tool trace, and
   suggestions are saved to `chat_messages`. The page renders source expanders
   and a structured verdict card if the turn was a theory test.

`S#` is the reference for a retrieved passage in the current answer. `P#` is a
paper label used as a model-facing handle during one operation. They are
different kinds of identifiers.

### D. Compare and merge

- **Compare:** retrieves evidence for objective, method, dataset, results, and
  limitations, separately for each selected paper. Groq or Gemini produces a
  structured JSON comparison. If a model omits a per-paper aspect, the app
  supplies the retrieved text for that aspect instead of hiding the evidence.
  The UI shows a concept-overlap graph, aspect table, similarities,
  differences, contradictions, and source passages.
- **Merge:** retrieves objective/method/results evidence from selected papers,
  then asks the model for a synthesis, agreements, and open questions. Open
  questions are explicitly prefixed as hypotheses requiring human validation.
- Both operations save their results in `workspace_items`; they can be opened,
  exported as Markdown, and read by the chat agent later.

## 8. Page-by-page features

### Home — [app.py](../app.py)

- Shows login/sign-up until a valid Supabase session exists.
- After login, greets the user and loads their overview with a 60-second
  Streamlit cache.
- Shows the most recent chat, Workspace result, and saved papers.
- Has a live five-step guide and progress bar. Search, saved-paper status,
  chat-message, and Workspace steps use database data. The Dashboard step is
  marked complete when `dashboard_visited` is set in the current Streamlit
  session.
- Displays saved paper, search, chat, and Workspace counts.

### Dashboard — [pages/1_Dashboard.py](../pages/1_Dashboard.py)

- Uses Plotly dark-theme charts for 14-day activity, library status, papers
  per source/year, and top extracted topics.
- Shows metric cards, recent searches, and recently saved papers.
- Supports removing a saved-paper link and clearing search history, both with
  explicit confirmation.
- The overview data itself is cached for 60 seconds by the page.

### Search — [pages/2_Search.py](../pages/2_Search.py)

- Search form and provider filters described above.
- Displays normalized results, metadata, abstracts, and safe HTTP(S) links.
- Allows saving papers and incrementally revealing more results.
- Search results are cached for an hour, but the per-user save action is not.

### Library — [pages/3_Library.py](../pages/3_Library.py)

- Displays processing explanation, status badges, notes, and filters.
- Runs one-paper or batch ingestion and shows stage/embedding progress.
- Lets the user reprocess accessible papers, save notes, and confirm removal.

### Agent Chat — [pages/4_Agent_Chat.py](../pages/4_Agent_Chat.py)

- Creates, opens, renames, and deletes chats.
- Supports selecting multiple papers per chat and offers starter questions.
- “Ask” mode uses the research tools; “Test my theory” specifically invokes
  `evaluate_hypothesis` and shows verdict, confidence, supporting/opposing
  quotes, missing evidence, and a suggested experiment.
- Can receive a selected paper/question from Workspace through
  `st.session_state`.

### Workspace — [pages/5_Workspace.py](../pages/5_Workspace.py)

- **Paper map:** extracts/caches methods, datasets, findings, limitations, and
  topics; creates an interactive force graph and concept evidence list.
- **Compare:** selects 2–4 papers and displays the structured comparison and
  evidence.
- **Merge:** selects 2–4 papers and creates one research brief.
- **History:** opens, exports, and deletes saved Workspace results.

## 9. Important functions and responsibilities

### Settings, authentication, and UI

| Module/function | Responsibility |
| --- | --- |
| `core.config._normalize_secret()` | Trims formatting artifacts and normalizes Supabase URL suffixes. |
| `core.config.get_secret()` | Reads settings from Streamlit secrets, local `.streamlit/secrets.toml`, or environment variables, in that order. |
| `core.config.check_required_secrets()` | Returns names of missing required settings. |
| `core.auth.sign_up()` / `sign_in()` | Calls Supabase Auth and stores returned session data. |
| `core.auth.current_user()` / `refresh_session()` | Returns the active user and refreshes an expired access token if possible. |
| `core.auth.require_login()` | Stops a protected page and links to Home if no user is signed in. |
| `core.auth.sign_out()` | Signs out and clears session-state token/client data. |
| `core.supabase_client.get_client()` | Creates or reuses a session-specific Supabase client with the user's bearer token. |
| `core.supabase_client.check_supabase_connection()` | Checks Auth health and whether the `papers` table is reachable. |
| `components.ui.setup_page()` / `inject_css()` | Configures a wide Streamlit page, shared colors, typography, and effects. |
| `components.ui.render_sidebar()` | Adds signed-in navigation, email, and logout control. |
| `components.ui.hero()` | Renders the login-page introduction. |
| `components.ui.metric_card()` / `status_badge()` | Reusable metric cards and ingestion-status pills. |
| `components.ui.paper_card()` | Renders safely escaped paper metadata, abstract, and validated links. |
| `components.ui.background_network()` | Adds the decorative background animation. |

### Database helpers — `core/db.py`

`core/db.py` wraps Supabase table/RPC calls and returns plain Python
dicts/lists. It contains no Streamlit page rendering.

- **Overview/search:** `get_user_overview`, `log_search`,
  `get_search_history`, `clear_search_history`, `get_dashboard_stats`.
- **Papers/library:** `upsert_papers`, `save_paper`, `remove_saved_paper`,
  `get_saved_paper_ids`, `list_saved_papers`, `update_notes`,
  `set_ingest_status`, `get_processed_papers`.
- **Text/vector/concepts:** `insert_chunks`, `get_chunk_count`,
  `get_paper_chunks`, `delete_chunks`, `match_chunks`,
  `get_paper_concepts`, `save_paper_concepts`, `get_papers_by_ids`.
- **Chat:** `create_chat_session`, `list_chat_sessions`,
  `rename_chat_session`, `delete_chat_session`, `update_session_papers`,
  `touch_session`, `add_message`, `get_messages`.
- **Workspace:** `add_workspace_item`, `list_workspace_items`,
  `get_workspace_item`, `get_workspace_item_for_paper`,
  `delete_workspace_item`.
- `_activity_date()` parses UTC activity dates. `get_user_overview()` returns
  counts, status/source/year breakdowns, a filled 14-day activity series, the
  latest chat and Workspace item, newest saved papers, and the top 10 topics.

### AI and research agent

| Module/function | Responsibility |
| --- | --- |
| `core.llm.using_groq()` | Selects Groq when `GROQ_API_KEY` is configured. |
| `core.llm._groq_chat_completion()` | Sends a chat-completions request, optionally with JSON mode or tools. |
| `core.llm.generate_text()` / `generate_json()` | Provider-selected text or JSON generation. |
| `core.llm.generate_groq_with_tools()` / `generate_with_tools()` | Groq or Gemini function-calling generation entry points. |
| `core.llm.embed_texts()` | Embeds texts with Gemini in batches of at most 100. |
| `agent.prompts.build_system_prompt()` | Builds evidence-first instructions and short selected-paper/Workspace context. |
| `agent.tools.AgentContext` | Holds authenticated client, selected papers, source IDs, and Workspace summaries during one turn. |
| `agent.tools.build_tools()` | Creates implementations for retrieval, metadata, compare, merge, theory testing, Workspace lookup, and new-paper search. |
| `agent.tools.get_tool_declarations()` | Describes those tools in JSON schema for model function calling. |
| `_retrieve_for_scope()` / `_retrieve_embedding()` | Embed a query or accept an existing vector, retrieve selected-paper chunks, enforce similarity threshold, and register sources. |
| `_register_passage()` / `_clean_refs()` | Assign source references and strip citation IDs not present in the retrieved source registry. |
| `agent.agent.run_agent()` | Chooses provider-specific tool loop and returns an `AgentResult`. |
| `_run_groq_agent()` | Translates calls/messages to Groq's OpenAI-compatible format, executes the returned tool calls, and loops up to six steps. |
| `_finish_result()` | Removes the `SUGGESTIONS:` footer, attaches sources referenced by the answer/result, and supplies default follow-ups. |

The eight declared agent tools are: `retrieve_passages`, `get_paper_info`,
`compare_papers`, `merge_papers`, `evaluate_hypothesis`,
`list_workspace_results`, `get_workspace_result`, and `search_new_papers`.
The search tool's returned papers are explicitly marked “not read yet, not
citable”; the agent cannot cite them as library evidence until they have been
saved and processed.

### Search, ingestion, and graphs

- **Search (`search/`):** Provider `search()` methods call their endpoints and
  `_paper()` normalizes records. `search.common.get_response()` handles HTTP
  errors and rate limits. `search.aggregator.search_papers()` coordinates
  concurrency, sorting, filters, round-robin ordering, and de-duplication.
- **Ingestion (`ingest/`):** `download_pdf()` validates downloaded content;
  `extract_pages()` performs page-level text extraction; `clean_text()` and
  `chunk_pages()` prepare bounded retrieval units; `ingest_paper()` coordinates
  statuses, embedding generation, and Supabase writes; `ingest_many()` handles
  multiple papers and reports progress.
- **Concepts (`graph/extractor.py`):** `extract_paper_concepts()` checks the
  JSONB cache, samples chunks/retrieved passages, asks the AI provider for
  bounded concept JSON, validates the response, and saves successful output.
- **Graph model (`graph/builder.py`):** `build_hub_graph()` makes a center
  paper, category nodes, and concept nodes. `build_compare_graph()` merges
  identical or token-similar concepts across papers and draws paper/concept
  and known citation relationships. Similarity uses token Jaccard overlap,
  not an AI judgment.
- **Graph UI (`graph/render.py`):** `render_graph()` serializes graph JSON
  safely into an HTML component, loads force-graph in the browser, and renders
  hover labels, click details, evidence, color categories, and reset/zoom
  behavior.
- **Export (`core/export.py`):** `to_markdown()` formats compare, merge, hub,
  and other Workspace records as a downloadable Markdown document.

### Complete function index

This index includes the small parsing, validation, and UI helper functions as
well as the main entry points. Functions nested inside `build_tools()` are
listed under that function.

| File/module | Function | Job |
| --- | --- | --- |
| `app.py` | `_user_value` | Reads a field from either a dictionary or SDK user object. |
| `app.py` | `_cached_user_overview` | Caches `db.get_user_overview()` for the Home page. |
| `components/ui.py` | `_markdown_text` | HTML-escapes and Markdown-escapes external text. |
| `components/ui.py` | `_get` | Reads dictionary or object attributes. |
| `components/ui.py` | `inject_css` | Installs global CSS theme. |
| `components/ui.py` | `background_network` | Renders the decorative animated background component. |
| `components/ui.py` | `setup_page` | Sets page title/layout and installs theme/background. |
| `components/ui.py` | `hero` | Renders login introduction and feature tiles. |
| `components/ui.py` | `metric_card` | Renders one reusable metric card. |
| `components/ui.py` | `render_sidebar` | Shows navigation, account identity, and logout. |
| `components/ui.py` | `paper_card` | Renders paper fields, abstract, and safe links. |
| `components/ui.py` | `status_badge` | Renders a colored ingest-state badge. |
| `core/config.py` | `_normalize_secret` | Trims secret formatting and normalizes Supabase URL. |
| `core/config.py` | `get_secret` | Looks up a setting from Streamlit secrets, local TOML, then environment. |
| `core/config.py` | `check_required_secrets` | Lists unset required settings. |
| `core/auth.py` | `_value` | Reads dictionary/object auth response fields. |
| `core/auth.py` | `_new_client` | Obtains a Supabase client without triggering session refresh. |
| `core/auth.py` | `_store_session` | Saves user, tokens, and expiry time in Streamlit session state. |
| `core/auth.py` | `_clear_session` | Removes auth/client state on sign-out or failed refresh. |
| `core/auth.py` | `_error_message` | Maps common Auth errors to safe user messages. |
| `core/auth.py` | `sign_up`, `sign_in` | Creates a Supabase account or authenticates credentials. |
| `core/auth.py` | `refresh_session`, `current_user` | Refreshes tokens and returns the signed-in user. |
| `core/auth.py` | `sign_out`, `require_login` | Clears auth or protects a page requiring login. |
| `core/supabase_client.py` | `get_client` | Creates/reuses authenticated Supabase Python client. |
| `core/supabase_client.py` | `check_supabase_connection` | Checks Supabase Auth and table reachability. |
| `core/db.py` | `_activity_date`, `get_user_overview` | Parses activity dates and aggregates Home/Dashboard statistics. |
| `core/db.py` | `log_search`, `get_search_history`, `clear_search_history` | Adds, lists, and deletes per-user search history. |
| `core/db.py` | `upsert_papers`, `save_paper`, `remove_saved_paper`, `get_saved_paper_ids`, `list_saved_papers`, `update_notes`, `set_ingest_status`, `get_processed_papers` | Manages shared paper metadata and user library rows. |
| `core/db.py` | `insert_chunks`, `get_chunk_count`, `get_paper_chunks`, `delete_chunks`, `match_chunks`, `get_papers_by_ids` | Writes, reads, removes, and vector-matches chunk records. |
| `core/db.py` | `get_paper_concepts`, `save_paper_concepts` | Reads/writes the extracted concept cache. |
| `core/db.py` | `create_chat_session`, `list_chat_sessions`, `rename_chat_session`, `delete_chat_session`, `update_session_papers`, `touch_session`, `add_message`, `get_messages` | Manages conversation sessions and their messages. |
| `core/db.py` | `add_workspace_item`, `list_workspace_items`, `get_workspace_item`, `get_workspace_item_for_paper`, `delete_workspace_item` | Persists and retrieves Workspace operations. |
| `core/db.py` | `get_dashboard_stats` | Returns exact search, saved-paper, and chat counts. |
| `core/llm.py` | `using_groq` | Selects Groq if its API key is configured. |
| `core/llm.py` | `_is_retryable`, `_provider_retry_delay` | Detects HTTP 429 and chooses bounded retry delay. |
| `core/llm.py` | `_client`, `_groq_chat_completion` | Creates Gemini client or sends Groq Chat Completions request. |
| `core/llm.py` | `_generate`, `generate_text`, `generate_json` | Generates plain text or parses structured JSON. |
| `core/llm.py` | `generate_with_tools`, `generate_groq_with_tools` | Sends provider-specific function/tool-call requests. |
| `core/llm.py` | `_embed_batch`, `embed_texts` | Embeds batches with Gemini and returns vectors. |
| `core/export.py` | `_markdown_value`, `to_markdown` | Formats structured content and exports a Workspace item. |
| `agent/prompts.py` | `build_system_prompt` | Builds the agent instructions and selected context. |
| `agent/agent.py` | `_read`, `_content_history`, `_summary_args` | Normalizes history and creates a concise tool trace. |
| `agent/agent.py` | `_tool_error_message`, `_is_provider_limit` | Creates safe provider error messages and recognizes temporary limits. |
| `agent/agent.py` | `_split_suggestions`, `_structured_refs`, `_response_content` | Parses follow-ups, citations, and Gemini response content. |
| `agent/agent.py` | `_finish_result` | Builds the normalized `AgentResult`, citations, and suggestions. |
| `agent/agent.py` | `_run_groq_agent`, `run_agent` | Runs Groq or Gemini function-calling loops with a six-step cap. |
| `agent/tools.py` | `_papers_by_label`, `_selected_papers` | Resolves model-facing `P#` labels only within allowed paper scope. |
| `agent/tools.py` | `_register_passage`, `_retrieve_for_scope`, `_retrieve_embedding` | Assigns `S#` refs and retrieves similar chunks. |
| `agent/tools.py` | `_valid_ref`, `_clean_refs`, `_paper_ids` | Validates source IDs and prepares selected paper IDs. |
| `agent/tools.py` | `build_tools` | Creates closures for all research tools. |
| `agent/tools.py` nested | `retrieve_passages`, `get_paper_info` | Retrieves evidence or metadata for selected papers. |
| `agent/tools.py` nested | `compare_papers`, `merge_papers`, `evaluate_hypothesis` | Runs evidence-grounded research operations. |
| `agent/tools.py` nested | `list_workspace_results`, `get_workspace_result` | Lets the agent inspect saved Workspace results. |
| `agent/tools.py` nested | `search_new_papers` | Searches providers, marking results new and not citable. |
| `agent/tools.py` | `get_tool_declarations` | Builds function schemas supplied to the model. |
| `search/common.py` | `SearchError`, `get_response` | Represents safe provider errors and makes timed/retried HTTP GETs. |
| `search/common.py` | `normalize_doi`, `normalize_year`, `is_http_url` | Normalizes identifiers/years and validates link schemes. |
| `search/openalex.py` | `_abstract`, `_paper`, `search` | Reconstructs OpenAlex abstracts, maps records, and queries works. |
| `search/semantic_scholar.py` | `_paper`, `search` | Maps Semantic Scholar records and applies local filters. |
| `search/arxiv_api.py` | `_text`, `_paper`, `search` | Reads Atom XML and maps arXiv preprints. |
| `search/aggregator.py` | `_source_key`, `_title_key`, `_record_keys` | Normalizes source names and builds duplicate-match keys. |
| `search/aggregator.py` | `_merge_records`, `_round_robin`, `_passes_filters` | Merges duplicate metadata, interleaves provider results, and filters. |
| `search/aggregator.py` | `search_papers` | Orchestrates concurrent source searches into one result list. |
| `ingest/pdf_loader.py` | `download_pdf`, `extract_pages` | Downloads bounded PDF bytes and extracts page text. |
| `ingest/chunker.py` | `clean_text`, `_content_pages`, `_next_end`, `_page_chunks`, `chunk_pages` | Cleans text, omits detected references, chunks by page, and limits count. |
| `ingest/pipeline.py` | `_paper_data`, `_ids`, `_notify`, `_mark_failed` | Normalizes input, reports progress, and marks errors. |
| `ingest/pipeline.py` | `ingest_paper`, `ingest_many` | Runs single-paper or multi-paper ingestion. |
| `graph/extractor.py` | `_empty_concepts`, `_word_limit`, `_normalize_concepts` | Creates safe defaults and validates model-produced concept data. |
| `graph/extractor.py` | `extract_paper_concepts` | Loads cached concepts or extracts and stores new ones. |
| `graph/builder.py` | `normalize_name`, `_token_similarity`, `_paper_node` | Normalizes concepts, calculates token overlap, and builds paper nodes. |
| `graph/builder.py` | `build_hub_graph`, `build_compare_graph` | Builds single-paper or multi-paper graph data. |
| `graph/render.py` | `render_graph` | Embeds the interactive force graph into Streamlit. |
| `pages/1_Dashboard.py` | `_read`, `_cached_user_overview`, `_style_figure` | Reads user fields, caches overview, and applies Plotly styling. |
| `pages/2_Search.py` | `_cached_search`, `_user_id`, `_source_name` | Caches provider searches, validates user ID, and labels sources. |
| `pages/3_Library.py` | `_paper_from_row`, `_ingest_record`, `_process_one`, `_load_ingestion_pipeline` | Shapes Supabase records and connects the UI to processing. |
| `pages/4_Agent_Chat.py` | `_read`, `_words_title`, `_render_evidence_badges` | Reads user data, creates short titles, and labels answer types. |
| `pages/4_Agent_Chat.py` | `_source_lookup`, `_render_sources`, `_render_verdict`, `_render_message` | Renders citations, theory verdicts, and chat turns. |
| `pages/4_Agent_Chat.py` | `_render_chat_list`, `_process_turn` | Manages chat controls and saves/runs a user turn. |
| `pages/5_Workspace.py` | `_read`, `_is_quota_error`, `_show_operation_error`, `_extract_concepts` | Handles user fields, provider errors, and concept extraction UI. |
| `pages/5_Workspace.py` | `_labelled_papers`, `_paper_names`, `_render_concept_details`, `_render_evidence` | Labels papers and renders map/evidence details. |
| `pages/5_Workspace.py` | `_render_compare_result`, `_render_merge_result`, `_render_saved_item` | Renders comparison, merge, and persisted history results. |
| `scripts/test_ingest.py` | `main` | CLI smoke test for download, page extraction, and chunking. |
| `scripts/test_supabase.py` | `_read_secrets_file`, `_lookup`, `_auth_diagnosis`, `_test_auth`, `main` | CLI configuration/connectivity check and optional Auth test. |

## 10. Configuration and running locally

1. Create a Supabase project and run [sql/schema.sql](../sql/schema.sql) in
   its SQL editor. Apply [sql/migrations/002_workspace.sql](../sql/migrations/002_workspace.sql)
   when upgrading an existing schema that needs the Workspace changes.
2. Configure secrets locally in `.streamlit/secrets.toml` or as environment
   variables. The current app requires:
   - `SUPABASE_URL`
   - `SUPABASE_PUBLISHABLE_KEY`
   - `GEMINI_API_KEY` (required for embeddings even if Groq is configured)
3. Optional configuration includes `GROQ_API_KEY`, `GROQ_MODEL`,
   `GEMINI_MODEL`, `GEMINI_EMBEDDING_MODEL`, `OPENALEX_API_KEY`,
   `SEMANTIC_SCHOLAR_API_KEY`, and `CONTACT_EMAIL`.
4. Install dependencies and run:

   ```powershell
   python -m pip install -r requirements.txt
   streamlit run app.py
   ```

   To activate the project virtual environment in PowerShell first:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

The actual `.streamlit/secrets.toml` is ignored by Git. Never paste its values
into a report, screenshot, commit, or classroom presentation. The README
mentions a `secrets.toml.example`; no such example file is currently tracked
in the repository, so create the local secrets file from your own provider
settings instead.

## 11. Errors, limits, and design decisions

- **Not all search results have PDFs.** Open access depends on provider
  metadata and whether an accessible PDF URL is supplied.
- **No OCR.** PyMuPDF extracts embedded PDF text. Scanned pages may yield no
  text and therefore cannot be indexed as full text.
- **Abstract-only mode is a fallback.** It is useful for basic retrieval but
  cannot support page-level full-paper evidence.
- **RAG can miss relevant passages.** Retrieval uses semantic similarity,
  selected-paper filters, a top-k limit, and a 0.35 similarity threshold.
  A missing result should be treated as “not enough evidence,” not proof that
  a paper contains no such information.
- **Model-generated analysis is not ground truth.** Citations are checked
  against retrieved source IDs, but the researcher must still evaluate the
  interpretation and the source itself. Suggested experiments and research
  gaps are hypotheses requiring validation.
- **Provider availability and quotas can interrupt generation or embeddings.**
  Errors are shown as safe messages and ingestion status is updated rather than
  reporting a false success.
- **The shared paper corpus is intentional.** Paper metadata and chunks are
  not stored as private copies per user. User-specific saved-library,
  search-history, chat, and Workspace records are owner-scoped by RLS.
- **The cache is short-lived or bounded.** Search results cache for one hour;
  home/dashboard overview data caches for one minute. These caches reduce
  repeated calls but are not the durable source of truth.
- **There is no conventional `tests/` suite in the current tree.** The
  repository includes `scripts/test_ingest.py` for PDF parsing/chunking and
  `scripts/test_supabase.py` for Supabase health/configuration diagnostics.
  `python -m compileall .` checks Python syntax but is not a functional
  end-to-end test.

## 12. Useful technical questions and short answers

**What database does the app use?**  
Supabase-hosted PostgreSQL. It uses pgvector for semantic similarity search
and Supabase Auth for accounts.

**What API powers chat?**  
Groq's OpenAI-compatible Chat Completions API when `GROQ_API_KEY` is set.
Otherwise the app uses Gemini generation. Both paths can use the app's own
research tools. Gemini remains the embedding provider.

**Where do the research papers come from?**  
OpenAlex, arXiv, and Semantic Scholar public scholarly search APIs. Provider
results are normalized, merged, and stored as metadata in `papers`.

**How does the AI know a saved paper?**  
The Library processor downloads the PDF, extracts page text, splits it into
chunks, creates Gemini embeddings, and stores both the text and vector in
PostgreSQL. Chat retrieves the closest chunks from the papers selected for
that conversation.

**How are citations produced?**  
The app assigns `[S1]`, `[S2]`, etc. to retrieved passages. The model is
instructed to attach those references to claims; the UI stores and displays
the matching paper title, page number, and source text. Abstract-only
references are identified as abstract evidence.

**Does the model search the internet during an answer?**  
Not for evidence about selected library papers. There is a dedicated optional
new-paper search tool, but those results are explicitly marked not read and
not citable.

**What is the difference between “Save” and “Process”?**  
Save adds a user-to-paper relationship to the library. Process makes the
paper's text searchable by the agent by creating chunks and embeddings.

**What does a concept map represent?**  
AI-extracted categories and concepts backed by paper text and page metadata,
arranged by a deterministic graph builder and rendered interactively in the
browser. It is a navigation/summary aid, not a scientific proof.

**Is this a multi-agent system?**  
No. It uses one research agent with a bounded manual tool-calling loop. The
loop lets the model request retrieval or research operations, while Python
executes and validates them.

**How is private data isolated?**  
Supabase Auth supplies a user JWT; RLS policies scope user-owned tables to
`auth.uid()`. A publishable key is used by the app, not a service-role key.
Shared scholarly records and chunks are reusable across authenticated users.

## 13. Source files to study first

For a code walkthrough, read these in order:

1. [app.py](../app.py) — Streamlit startup, login, Home data, and navigation.
2. [pages/2_Search.py](../pages/2_Search.py) and [search/aggregator.py](../search/aggregator.py) — how a search is issued and normalized.
3. [pages/3_Library.py](../pages/3_Library.py) and [ingest/pipeline.py](../ingest/pipeline.py) — how saved PDFs become vector-indexed chunks.
4. [core/db.py](../core/db.py) and [sql/schema.sql](../sql/schema.sql) — database tables, queries, RLS, and vector matching.
5. [pages/4_Agent_Chat.py](../pages/4_Agent_Chat.py), [agent/agent.py](../agent/agent.py), [agent/tools.py](../agent/tools.py), and [core/llm.py](../core/llm.py) — the grounded chat/tool-call path.
6. [pages/5_Workspace.py](../pages/5_Workspace.py), [graph/builder.py](../graph/builder.py), and [graph/render.py](../graph/render.py) — maps, comparison, merge, and rendering.
7. [pages/1_Dashboard.py](../pages/1_Dashboard.py) and [components/ui.py](../components/ui.py) — activity analytics and shared design.

