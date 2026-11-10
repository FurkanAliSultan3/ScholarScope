# ScholarScope Build Guide and Progress Log

Last updated: 2026-11-10

This is the working checklist for building ScholarScope. Update the checkboxes and progress log as implementation and manual setup are completed. Do not put API keys, passwords, private PDFs, or other secrets in this file.

## 1. Product summary

ScholarScope is a personal research workspace with three central capabilities:

1. **Discover papers:** Search multiple scholarly metadata sources from one interface.
2. **Organize research:** Save papers, searches, notes, conversations, and project work in a private user dashboard.
3. **Research with evidence:** Ask questions about papers, compare studies, and evaluate a user's theory using cited passages.

The assistant must show the difference between:

- **Source evidence:** What the paper or source directly states.
- **Synthesis:** The assistant's interpretation across retrieved sources.
- **Hypothesis:** A possible gap, explanation, or experiment idea that a human must verify.

The assistant must say when the selected sources do not contain enough evidence. It must not claim that a theory is proven, a gap is definitely novel, or a proposed study is publishable.

## 2. Scope for the semester prototype

### Required end-to-end demo

1. A user signs in.
2. The user creates or opens a private research project.
3. The user searches for papers, inspects metadata, and saves papers.
4. The user uploads an authorized PDF to a saved paper.
5. The app extracts text while retaining page references.
6. The user asks a question about selected papers.
7. The assistant answers from retrieved passages and shows those passages.
8. The user compares papers or enters a theory and sees evidence for and against it.
9. Search, paper, and conversation history remain available in the user's workspace.

### Deliberately keep out of the first deliverable

- Scraping Google Scholar or bypassing provider controls
- Indexing all scholarly literature
- Training a foundation model
- Autonomous research conclusions, arbitrary code execution, or experiment execution
- Multiple independent agents that duplicate the work of one controlled evidence-first assistant
- Claims of verified novelty or guaranteed correctness

Google Scholar has no official public search API suitable for this project. Build cross-source search using documented APIs such as OpenAlex, Semantic Scholar, Crossref, and arXiv; clearly show where each result came from and respect each provider's terms and rate limits.

## 3. Current technical direction

| Area | Current direction | Current status |
|---|---|---|
| UI | Python + Streamlit, custom HTML/CSS | Basic workspace and pages exist |
| API | Python + FastAPI | Health, project, and paper-search routes exist |
| Local development database | SQLite + SQLAlchemy | Database file and core tables exist |
| Hosted identity | Supabase Auth | Sign-in confirmed working by Furkan; project-level access tests remain |
| Hosted database | Not connected | Current app data remains in local SQLite |
| Paper discovery | OpenAlex + Semantic Scholar | Federated search, year filters, page controls, source labels, and deduplication implemented |
| PDF processing | PyMuPDF extraction and page-aware chunks | Basic text-PDF flow exists; OCR is not implemented |
| Retrieval | TF-IDF keyword/semantic-style ranking | Prototype only; not a production embedding retrieval system |
| LLM | Gemini REST API | Q&A, comparison, and theory-review flows integrated; live quality check remains |
| Testing | Python unittest | 25 tests passed in the latest recorded run; Streamlit page smoke test passed |

Supabase Auth and Supabase Database are separate services. A Supabase account or API key does not automatically move this app's SQLite data to Supabase Postgres.

## 4. Progress labels and ownership

- `[x]` Implemented and checked at least once.
- `[~]` Partially implemented; do not treat as complete.
- `[ ]` Not implemented or not yet verified.
- **Agent work:** Code, tests, documentation, and local checks can be done in this workspace.
- **Furkan manual work:** Account/dashboard actions, secret rotation, product decisions, and human evaluation must be done by Furkan.
- **Joint:** Furkan supplies choices or test materials; the agent implements and verifies.

## 5. Step-by-step work plan

### Phase 0 — Secure and prepare the workspace

- [x] Establish the Python/Streamlit/FastAPI project foundation.
- [x] Add `.gitignore` rules for local `.env`, Python caches, and SQLite files.
- [x] Add an example environment file with placeholder values.
- [ ] **Furkan manual:** Rotate the Gemini key and Supabase secret/publishable key if they were real and shared in chat, screenshots, or the repository. Treat exposed keys as compromised.
- [ ] **Furkan manual:** In the Supabase dashboard, check authentication providers, email confirmation settings, and allowed redirect URLs.
- [x] **Furkan manual:** Create a local `.env`; keep the sanitized `.env.example` template separate. Never paste secrets into chat or commit `.env`.
- [x] **Agent + Furkan:** Confirmed key-setting presence without printing values; Furkan confirmed sign-in works. Gemini live generation remains unverified.
- [ ] **Joint:** Decide whether local SQLite is sufficient for the demo or whether user-owned data must be migrated to Supabase Postgres. Do not call the database hosted until the migration is done and verified.

### Phase 1 — Agree on the product and first demo

- [x] Record the three primary pillars: discovery, personal workspace, evidence-grounded research.
- [ ] **Furkan manual:** Pick the target demo subject area (for example, computer vision, agriculture, or healthcare).
- [ ] **Furkan manual:** Pick 5–10 papers that can legally be used for testing; prefer open-access PDFs.
- [ ] **Furkan manual:** Write 10 questions researchers in that subject would actually ask.
- [ ] **Joint:** Select 3–5 questions and mark the page/passage that contains each answer. This is the initial gold evaluation set.
- [ ] **Joint:** Agree on the required demo story: one search → save → upload → ask → inspect citations → compare or evaluate a theory.

### Phase 2 — User accounts and private workspace

- [x] Add Supabase Auth sign-up/sign-in UI scaffolding.
- [x] Add FastAPI bearer-token verification against Supabase Auth.
- [x] Add project owner ID to the local project table and a small SQLite migration.
- [x] Scope project listing/creation in the Streamlit app by the signed-in user.
- [x] Clear user-specific search state on sign-out.
- [ ] **Agent:** Audit every paper, PDF, chunk, search history, conversation, and export query for project ownership enforcement.
- [ ] **Agent:** Add tests proving user A cannot read, change, or delete user B's project or documents.
- [x] Add safe logout that clears user-specific app state.
- [ ] **Agent:** Handle expired sessions and audit that APIs derive identity from validated bearer tokens.
- [ ] **Furkan manual:** Test creating two accounts and verify that each only sees its own workspace.

### Phase 3 — Paper search and library

- [x] Add OpenAlex search with basic year filters and metadata normalization.
- [x] Add save-to-project from search results.
- [x] Add Semantic Scholar as the second source; retain source ID and URL.
- [x] Add paginated search controls, provider partial-failure states, query/date validation, and cross-provider deduplication (DOI, then normalized title/year).
- [ ] **Agent:** Add Crossref DOI metadata lookup if it improves the chosen demo workflow.
- [x] Display source, authors, year, venue, abstract, DOI, and source URL where available.
- [x] Persist user/project-scoped search query/filter/page history and allow users to rerun a past search.
- [x] Add library tags, notes, source link, and remove-from-project.
- [ ] **Agent:** Add paper processing status (metadata saved, PDF missing, processing, ready, failed).
- [ ] **Furkan manual:** Check source API policies/rate limits for the selected project deployment.
- [ ] **Joint:** Test paper deduplication using the chosen sample set.

### Phase 4 — PDF ingestion and evidence storage

- [x] Add PDF upload and PyMuPDF text extraction.
- [x] Retain page numbers in extracted chunks.
- [x] Add a file-size limit and a clear no-selectable-text error.
- [ ] **Agent:** Validate PDF MIME type, size, integrity, filenames, and project ownership server-side.
- [ ] **Agent:** Persist document processing state (`QUEUED`, `PROCESSING`, `READY`, `FAILED`) and a safe failure reason.
- [ ] **Agent:** Improve section-aware chunking; retain paper ID, document ID, page, section, and chunk order.
- [ ] **Agent:** Add OCR for scanned PDFs only after text extraction is shown to be insufficient.
- [ ] **Agent:** Add reprocessing and document deletion that also removes chunks and vector entries.
- [ ] **Furkan manual:** Upload test PDFs, including one scanned PDF if OCR is part of the demo.
- [ ] **Joint:** Inspect extracted text/page references against the original PDFs.

### Phase 5 — Evidence retrieval and Gemini answers

- [x] Add a TF-IDF retrieval prototype over stored chunks.
- [x] Add an explicit insufficient-evidence response in the prototype answer flow.
- [x] Add Gemini through a server-side REST provider module; read the API key only from local environment configuration.
- [x] Define a structured answer contract with claims, retrieved evidence IDs, and an insufficient-evidence result.
- [x] Retrieve passages before generation and send only the selected passages in the model request.
- [x] Validate returned citation IDs against retrieved evidence and render citations from stored chunk metadata.
- [x] Abstain when no evidence is retrieved or Gemini returns no claims with valid evidence IDs.
- [x] Persist the structured answer and retrieved evidence in the project interaction record.
- [x] Add request timeout and safe handling for missing keys, auth failures, rate limits, network errors, and malformed model output.
- [ ] **Agent:** Add configurable retrieval relevance/abstention thresholds; current behavior relies on the existing retrieval score cutoff.
- [ ] **Furkan manual:** Run one real Q&A request with an open-access paper to verify the Gemini key/model, response quality, and citation rendering. Do not send sensitive documents until provider data handling is approved.
- [ ] **Furkan manual:** Review provider data/privacy settings and decide whether private PDFs may be sent to Gemini.
- [ ] **Joint:** Compare answers with the labeled gold passages; record unsupported claims and missed evidence.

### Phase 6 — Comparison and theory evaluation

- [x] Add comparison and theory-testing pages to the Streamlit workspace.
- [x] Extract method, dataset, metrics, findings, and limitations into a structured response with evidence IDs.
- [x] Render missing values as “Not found in the retrieved evidence,” rather than filling from model memory.
- [x] Compare selected studies side-by-side and link populated fields to passages from the same paper.
- [x] For a user theory, retrieve relevant evidence and separately present potential support, contradiction, and unknowns.
- [x] Replace keyword-only theory labels with evidence-backed synthesis; avoid binary “proven/disproven” language.
- [ ] **Agent:** Improve extraction quality and retrieval using the labeled sample papers; current retrieval uses TF-IDF and can miss passages.
- [ ] **Furkan manual:** Review whether the wording is academically cautious and understandable.

### Phase 7 — Research history, dashboard, and secondary features

- [~] Add project home, saved papers, and basic question interactions.
- [ ] **Agent:** Add searchable history for queries, conversations, paper saves, uploads, and comparisons.
- [ ] **Agent:** Add notes and feedback (useful, incorrect, insufficient evidence).
- [ ] **Agent:** Add a simple relationship view only if source relationships can be verified; do not invent graph edges.
- [ ] **Agent:** Add export of a project literature/evidence report with references.
- [ ] **Joint:** Keep these secondary features behind the complete core journey if time is short.

### Phase 8 — Evaluation, security, and final demo

- [~] Add unit tests for chunking, retrieval, provider behavior, and grounded AI response validation.
- [x] Latest recorded test run: 25 tests passed; the app compiled and all research screens passed a Streamlit smoke test.
- [ ] **Agent:** Add tests for scholar provider parsing, PDF failures, citation IDs, ownership, and model errors.
- [ ] **Agent:** Measure Recall@5 on the labeled questions and count unsupported citations.
- [ ] **Agent:** Check logs and error messages do not reveal access tokens, keys, or full private paper text.
- [ ] **Furkan manual:** Run the complete demo from a clean browser/account and report confusing or broken steps.
- [ ] **Agent:** Fix issues from the demo and update the setup guide.
- [ ] **Furkan manual:** Prepare project presentation, screenshots, acknowledgements, and institutional submission.

## 6. Suggested two-week order

This schedule is a prioritization guide, not a promise that every stretch feature will be finished. Keep the end-to-end core flow working every day.

| Time box | Focus | Exit condition |
|---|---|---|
| Days 1–2 | Credentials, auth, ownership, product demo selection | User can sign in and create a private project |
| Days 3–4 | Multi-source search and saved library | Search results can be filtered, deduplicated, and saved |
| Days 5–6 | PDF parsing and page-aware chunks | A selected paper becomes searchable evidence |
| Days 7–9 | Gemini-grounded Q&A and citations | Answer claims link to actual retrieved passages |
| Days 10–11 | Paper comparison and theory workflow | At least two papers can be compared and a theory checked against evidence |
| Day 12 | History and user feedback | User can revisit a project and its past work |
| Day 13 | Testing, privacy, error handling | Core paths and ownership have been checked |
| Day 14 | Demo/report freeze | Clean demo, screenshots, report, and known-limitations list |

If schedule slips, prioritize: **auth/private project → paper search/save → PDF/evidence → cited Q&A → comparison → theory workflow**. Defer graph visualization and report polish before sacrificing citation traceability or authorization.

## 7. Manual tasks versus agent tasks

### Furkan must do manually

- Rotate keys that have been exposed and configure replacement secrets in local `.env` or the hosting secret manager.
- Configure Supabase project settings (email confirmation, redirect URLs, provider settings, and any database policies).
- Choose the target research topic and decide which scholarly sources matter for the demo.
- Supply legal/open-access sample papers and validate the gold answer passages.
- Decide privacy requirements for sending uploaded documents to an external model.
- Review academic conclusions, novelty/gap wording, experiment proposals, and final report.
- Run the project in Furkan's local browser, provide error messages/screenshots without credentials, and prepare the viva/demo.

### The coding agent can do in the repository

- Implement Python UI, API, database models/migrations, provider integrations, retrieval, and evaluation code.
- Add unit/integration tests and run them locally.
- Improve UI, error messages, security checks, and documentation.
- Inspect local configuration presence without printing secret values.
- Help diagnose redacted logs and browser errors.

The agent cannot access the user's Supabase dashboard or safely create, rotate, or verify a secret without the user. Never send secret values in chat.

## 8. Credentials and database status notes

- `.env.example` is only a template; it is not the active configuration.
- The app expects local `.env` values for Supabase Auth. Keep real values out of source control.
- The real Gemini and Supabase key values that appeared in prior workspace/chat content should be rotated before use.
- Gemini is needed for model generation; Supabase publishable key is needed for Supabase Auth. They are different credentials and neither replaces the other.
- The Supabase secret/service-role key is not needed for normal sign-in and should not be placed in frontend code.
- The app's current SQLAlchemy database is SQLite under `data/`; Supabase Auth does not make that database a Supabase Postgres database.
- Do not mark remote database setup complete until the app has a PostgreSQL connection, migrations, correct ownership policies, and a cross-user access test.

## 9. Progress log

### 2026-11-09 — Current baseline

- **Agent:** Reviewed the four source documents: Core Vision, Functional Requirements, System Architecture & Tech Stack, and Rules of Engagement. They remain the source of product requirements.
- **Agent:** Created the Streamlit frontend, FastAPI API, SQLAlchemy/SQLite models, OpenAlex search, PDF extraction/chunking, retrieval prototype, comparison/theory screens, and initial tests.
- **Agent:** Added Supabase Auth sign-up/sign-in scaffolding, API bearer-token verification, and project owner IDs for local SQLite.
- **Agent:** Improved Streamlit styling and fixed SQLAlchemy query construction on the Ask, Compare, Theory, and Gaps screens.
- **Agent:** Added this project build guide and replaced credential-looking values in `.env.example` with placeholders. The real values had previously been present in the example file; rotate them if they were valid.
- **Verified earlier:** Python compilation and 7 unit tests passed.
- **Observed now:** No root `.env` was found during the last configuration check; the Streamlit app showed the Supabase-not-configured message. SQLite exists locally with `projects`, `papers`, `chunks`, and `interactions` tables.
- **Not yet done:** Gemini is not integrated into Q&A; hosted Supabase Postgres is not configured; retrieval, comparison, and theory testing remain prototype-level; multi-source discovery and end-to-end real-user tests remain.
- **Furkan next actions:** Rotate exposed keys; create a private `.env` from `.env.example`; confirm a selected research topic and provide open-access sample papers/questions; choose local SQLite versus Supabase Postgres for the first demo.

### 2026-11-10 — Gemini-grounded Q&A

- **Agent:** Implemented server-side Gemini REST generation in `app/services.py`; no Gemini SDK or Node dependency was added.
- **Agent:** The model receives only the question and retrieved passage text with stable chunk IDs; it is instructed to treat paper text as untrusted input.
- **Agent:** Added a structured claims/evidence-ID response, validates every citation ID against retrieved chunks, and abstains if no valid citations remain.
- **Agent:** Connected the Ask & Evidence screen to Gemini, renders claim citations and inspectable source passages, and saves structured answer/evidence JSON to project interactions.
- **Agent:** Added safe error paths for missing key, network errors, HTTP failures/rate limits, and invalid model output.
- **Agent:** Recreated `.env.example` with placeholders after it was absent from the workspace; updated README run/configuration guidance.
- **Verified:** `python -m compileall app tests` succeeded; 12 unittest cases passed, including mocked Gemini success, invalid-citation abstention, missing-key and rate-limit cases.
- **Configuration check:** `.env` exists and non-empty Gemini/Supabase setting presence was detected locally without printing values. This confirms presence only—not that keys are valid or that Gemini can be reached.
- **Not verified:** No live Gemini request was made; model/key validity, provider response compatibility, and real-paper citation quality remain to be tested manually.
- **Furkan next actions:** Confirm the keys are rotated if exposed; use a legally accessible paper for a live Q&A smoke test; review privacy settings before sending private PDFs; choose the project subject area and initial sample papers/questions.

### 2026-11-10 — Evidence-linked comparison and theory review

- **Agent:** Replaced the rough comparison clues with a Gemini-backed structured comparison for method, dataset, metrics, findings, and limitations.
- **Agent:** Each field only accepts evidence chunk IDs retrieved from that same paper; unsupported fields are explicitly marked as not found.
- **Agent:** Replaced the theory keyword classifier in the UI with a Gemini assessment that separates potentially supporting evidence, potentially contradicting evidence, and unknowns.
- **Agent:** Added citation inspection for comparisons and theory results, and stores both interactions in project history.
- **Agent:** Corrected the comparison candidate retrieval to search each field category separately and permit low non-zero lexical match scores. A test exposed that the general Q&A score threshold dropped valid matches in small per-paper corpora.
- **Furkan update:** `.env` now exists with non-empty Gemini and Supabase settings, based on a presence-only check. The values were not printed. This does not verify that those credentials work.
- **Verified:** `python -m compileall app tests` succeeded; all 16 tests passed. Mocked tests cover valid/fabricated citation IDs, no-evidence abstention, and comparison passage scoping.
- **Not verified:** No live Gemini request or human review of extraction quality was run. TF-IDF retrieval can still omit relevant chunks; real evaluation requires Furkan's sample papers and labeled passages.
- **Furkan next actions:** Run comparison and theory review on at least two open-access papers; verify the cited pages and report any incorrect/missing extraction. Confirm previously exposed credentials have been rotated before continuing to use them.

### 2026-11-10 — Federated search and research library

- **Furkan:** Confirmed sign-in is now working; work continued on non-authentication features.
- **Agent:** Added Semantic Scholar search alongside OpenAlex, using a common paper metadata shape and optional `SEMANTIC_SCHOLAR_API_KEY`.
- **Agent:** Added source selection, year filters, pagination, source labels/links, DOI display, partial-provider error messages, and cross-source deduplication.
- **Agent:** Added user- and project-scoped search history with a rerun action; switching projects hides unrelated result lists, and sign-out clears search/result state.
- **Agent:** Added tags, notes, source links, and remove-from-project actions to the paper library.
- **Agent:** Added an additive federated search endpoint in FastAPI while retaining the existing OpenAlex endpoint.
- **Agent:** Added SQLite table/column migrations for search history and paper tags/notes without printing or modifying `.env`.
- **Verified:** `python -m compileall app tests` succeeded; all 25 tests passed. Mocked provider tests cover both metadata normalizers, DOI/title-year deduplication, pagination forwarding, partial provider failure, and federated API output. Database tests cover search-history scope and paper notes/tags columns. A Streamlit AppTest loaded Paper Discovery, Library, Q&A, Compare, Theory, and Gaps screens without exceptions.
- **Live provider check:** OpenAlex returned 3 results for a generic public query. Semantic Scholar returned HTTP 429 on the unauthenticated request; its provider error is surfaced without preventing OpenAlex results. An optional Semantic Scholar API key may be needed for stable use.
- **Not verified:** No live Gemini generation test was made, and no live end-to-end search/save browser flow was run. No credential values were printed.
- **Furkan next actions:** Try search/pagination in the signed-in app; optionally add a Semantic Scholar API key locally if you have one; save and annotate papers; report metadata inaccuracies. Share the demo research area/papers when ready for retrieval-quality work.

### Future log entry template

```text
### YYYY-MM-DD — Short milestone
- Agent:
- Furkan:
- Verification:
- Open issues / next actions:
```
