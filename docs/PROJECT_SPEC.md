# ScholarScope - Project Spec

## Goal
Streamlit research workspace: search papers, save them, turn them into agent knowledge (PDF text -> chunks -> embeddings), chat with ONE tool-calling Gemini agent that answers with page-level citations, test theories, compare papers, and explore connections in an animated graph. Stack: Streamlit, Supabase (Auth, Postgres, pgvector, RLS), Gemini via google-genai.

## Principles
- Evidence first: factual claims must cite retrieved passages as [S1], [S2]. Never invent papers, authors, DOIs, numbers or quotes.
- If evidence is missing or weak, say so ("not enough evidence in your library").
- Label answer parts: Source evidence / AI synthesis / Hypothesis (needs human validation). Research gaps and experiment ideas are always hypotheses.
- Row level security everywhere; each user sees only their own data. Never use a Supabase secret key.
- Keep code simple and readable; modules outside pages/ and core/auth.py must not import streamlit; no raw tracebacks in the UI; respect the Gemini free-tier quota (few calls per turn, retry with backoff).

## Pages
1. Home: "Continue where you left off" (last chat, last workspace result, newest saved papers), live 5-step guide that ticks itself from real data (1 Search papers, 2 Save and process in Library, 3 Ask the agent / test your theory in Agent Chat, 4 Workspace for compare, merge and other operations, 5 Dashboard to track activity), plus analytics tiles.
2. Dashboard: more colour, Plotly charts (activity per day, library status, papers per source, year distribution, top topics).
3. Search: done. 4. Library: add an intro banner explaining "Process for agent".
5. Agent Chat (main page): left panel with chat list (New, Rename, Delete) and a compact list of processed papers (click a paper = start a chat about it; chats can scope to several papers). Main area: chat with sources expander, evidence badges, starter chips, follow-up suggestions, and a "Test my theory" mode that returns a verdict card (Supported / Partly / Contradicted / Insufficient evidence) with supporting and opposing evidence and a suggested next experiment.
6. Workspace (best visuals): left list of papers and chats. Clicking a paper opens a hub graph: paper in the centre with threads to Methods, Datasets, Findings, Limitations and their topics, plus an evidence panel. Operations: Compare 2-4 papers (shared topics glow in the centre, table below), Merge (combined synthesis brief), Research gaps (labelled hypothesis), Export as Markdown. Graph is a custom force-graph HTML component with its detail panel inside the HTML.

## Shared knowledge between Chat and Workspace
Every workspace/agent operation (compare, merge, gaps, theory test) is saved in table workspace_items (type, title, paper_ids, result jsonb, short summary text). Each agent turn receives a short list of recent workspace results and can read one fully with a tool. Operations done in chat appear in Workspace and the reverse.

## Agent design (single agent)
Selected papers are labelled P1..Pn in the system prompt (tools take labels, never UUIDs). Passages get refs S1..Sm per answer. Tools: retrieve_passages, get_paper_info, compare_papers, evaluate_hypothesis, list_workspace_results, get_workspace_result, search_new_papers. Manual function-calling loop, max 6 steps.

## Priority
Must: ingestion, Agent Chat, Workspace hub + compare, shared context, Home guide, Dashboard charts. Should: merge, gaps, export. Later: Projects feature, 3D graph, evaluation experiments.
