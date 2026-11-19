# ScholarScope

ScholarScope is an AI research workspace built with Streamlit, Supabase, Gemini, and Groq.

## Setup

1. Create a Supabase project.
2. Run [`sql/schema.sql`](./sql/schema.sql) in the Supabase SQL Editor.
3. In Supabase Auth settings, disable **Confirm email** for the demo.
4. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and enter the required values described below.
5. Install dependencies:

   ```sh
   python -m pip install -r requirements.txt
   ```

6. Start the app:

   ```sh
   streamlit run app.py
   ```

On Streamlit Community Cloud, add the same TOML contents to the app's **Settings > Secrets** instead of creating a local secrets file.

## Where to get each key

| Setting | Where to get it | When it is needed |
| --- | --- | --- |
| `SUPABASE_URL` | [Supabase Dashboard](https://supabase.com/dashboard) > your project > Project Settings > API > Project URL | Required for every app session. |
| `SUPABASE_PUBLISHABLE_KEY` | [Supabase Dashboard](https://supabase.com/dashboard) > your project > Project Settings > API Keys > Publishable key (`sb_publishable_...`) | Required for every app session. Never use a Supabase secret key. |
| `GEMINI_API_KEY` | [Google AI Studio](https://aistudio.google.com/) > Get API key | Required for paper embeddings and retrieval. Used for text generation when `GROQ_API_KEY` is not set. |
| `GROQ_API_KEY` | [Groq Console](https://console.groq.com/keys) | Optional; when set, Groq is used for chat, text generation, and structured summaries. |
| `OPENALEX_API_KEY` | [OpenAlex Settings > API key](https://openalex.org/settings/api-key); create an account first | Needed for authenticated OpenAlex search and increased API access. |
| `CONTACT_EMAIL` | Use an email address you monitor; it is not a provider-issued key | Needed for search requests that identify the application contact. |
| `SEMANTIC_SCHOLAR_API_KEY` | [Semantic Scholar API key request](https://www.semanticscholar.org/product/api#api-key) | Optional; needed only for authenticated searches or higher rate limits. |
| `GEMINI_MODEL` | [Google AI Studio model catalog](https://aistudio.google.com/models) | Optional; overrides Gemini text generation when Groq is not configured. |
| `GROQ_MODEL` | [Groq model catalog](https://console.groq.com/docs/models) | Optional; defaults to `openai/gpt-oss-20b` when Groq is configured. |
| `GEMINI_EMBEDDING_MODEL` | [Google AI Studio model catalog](https://aistudio.google.com/models) | Optional; set only to override the default embedding model. |

Never put the Supabase secret key in this project.
