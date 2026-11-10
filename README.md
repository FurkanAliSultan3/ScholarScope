# ScholarScope

Evidence-first AI research workspace for paper discovery, PDF analysis, citation-aware Q&A, comparison, theory evaluation, gap hypotheses, and experiment planning.

## Run

```powershell
py -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, and GEMINI_API_KEY.
py -m streamlit run app/app.py
```

Create an account in the app, or create one in Supabase first if email confirmation is enabled. Streamlit projects are scoped to the signed-in Supabase user. The FastAPI project endpoints require `Authorization: Bearer <access_token>`.

Paper Discovery searches OpenAlex and Semantic Scholar, supports year filters and pagination, deduplicates results, and stores recent search history per signed-in user and project. A Semantic Scholar API key is optional but can help with rate limits.

The Ask & Evidence screen retrieves passages from the active project's uploaded papers, sends only those passages to Gemini, and displays claims with citations to the retrieved chunk IDs. Paper comparison extracts methods, datasets, metrics, findings, and limitations; theory review separates supporting evidence, contradicting evidence, and unknowns. These AI-extracted fields cite retrieved passages, and missing evidence is shown explicitly. Set `GEMINI_MODEL` in `.env` to override the default model. A live Gemini request is required to verify the API key and provider configuration.

## API

```powershell
py -m uvicorn app.main:app --reload
```

API documentation will be available at `http://127.0.0.1:8000/docs`.

The API uses Supabase Auth's `/auth/v1/user` endpoint to validate user access tokens. The publishable key is used only as the Supabase API key; never put the secret key in browser code, Streamlit source, or a checked-in file. A `.env` file is ignored by Git.

The current SQLAlchemy database is local SQLite. Supabase Auth credentials do not configure Supabase Postgres.
