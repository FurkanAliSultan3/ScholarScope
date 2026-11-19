"""Read application settings from Streamlit secrets or environment variables."""

import os
from collections.abc import Mapping
from pathlib import Path
import re
from typing import Any

import streamlit as st

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


EMBEDDING_DIM = 768
CHUNK_SIZE = 900
CHUNK_OVERLAP = 150
SIMILARITY_THRESHOLD = 0.35
TOP_K = 8
MAX_CHUNKS_PER_PAPER = 150


def _normalize_secret(name: str, value: Any) -> Any:
    """Trim formatting artifacts from configured string values."""
    if not isinstance(value, str):
        return value
    value = value.strip().replace("\r", "").replace("\n", "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1].strip()
    if name == "SUPABASE_URL":
        value = re.sub(r"/(?:rest/v1|auth/v1)$", "", value.rstrip("/"), flags=re.I)
        value = value.rstrip("/")
    return value


def get_secret(name: str, default: Any = None) -> Any:
    """Return a secret from Streamlit or the environment without exposing it."""
    try:
        secrets = st.secrets
    except (st.errors.StreamlitSecretNotFoundError, ValueError):
        secrets = None

    value = None
    if secrets is not None:
        try:
            value = secrets.get(name)
            if value in (None, ""):
                for section in secrets.values():
                    if isinstance(section, Mapping):
                        value = section.get(name)
                        if value not in (None, ""):
                            break
        except (st.errors.StreamlitSecretNotFoundError, KeyError, ValueError):
            value = None

    if value in (None, ""):
        project_secrets = (
            Path(__file__).resolve().parents[1] / ".streamlit" / "secrets.toml"
        )
        try:
            with project_secrets.open("rb") as secrets_file:
                file_secrets = tomllib.load(secrets_file)
            value = file_secrets.get(name)
            if value in (None, ""):
                for section in file_secrets.values():
                    if isinstance(section, Mapping):
                        value = section.get(name)
                        if value not in (None, ""):
                            break
        except (OSError, tomllib.TOMLDecodeError):
            value = None

    if value in (None, ""):
        value = os.environ.get(name, default)
    return _normalize_secret(name, value)


def check_required_secrets(names: list[str]) -> list[str]:
    """Return the names of required settings that are unset."""
    return [name for name in names if not get_secret(name)]


# Verify current model IDs in Google AI Studio.
GEMINI_MODEL = get_secret("GEMINI_MODEL", "gemini-3.1-flash-lite")
GEMINI_EMBEDDING_MODEL = get_secret(
    "GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"
)
GROQ_MODEL = get_secret("GROQ_MODEL", "openai/gpt-oss-20b")
