"""Check Supabase package, configuration, connectivity, and optional auth."""

import argparse
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:
    try:
        import tomli as tomllib
    except ModuleNotFoundError:
        tomllib = None


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from core.config import get_secret  # noqa: E402
from core.supabase_client import check_supabase_connection  # noqa: E402


def _read_secrets_file() -> dict[str, Any] | None:
    """Read the project secrets file without displaying its contents."""
    secrets_path = PROJECT_ROOT / ".streamlit" / "secrets.toml"
    if not secrets_path.is_file():
        print("[FAIL] Secrets file: .streamlit/secrets.toml was not found.")
        return None
    if tomllib is None:
        print("[FAIL] TOML parser: install tomli on Python versions below 3.11.")
        return None
    try:
        with secrets_path.open("rb") as secrets_file:
            data = tomllib.load(secrets_file)
    except (OSError, ValueError):
        print("[FAIL] Secrets file: invalid TOML; quote string values and check syntax.")
        return None
    print("[PASS] Secrets file: valid TOML.")
    return data


def _lookup(data: dict[str, Any] | None, name: str) -> Any:
    """Find a top-level key or a key nested in a TOML section."""
    if not data:
        return None
    value = data.get(name)
    if value not in (None, ""):
        return value
    for section in data.values():
        if isinstance(section, dict):
            value = section.get(name)
            if value not in (None, ""):
                return value
    return None


def _auth_diagnosis(error: Exception) -> str:
    """Return a safe diagnosis without echoing request or credential data."""
    message = str(error).lower()
    if "invalid api key" in message:
        return (
            "Supabase rejected the API key. Check SUPABASE_PUBLISHABLE_KEY, "
            "upgrade supabase, and confirm the project is not paused."
        )
    if "user already registered" in message or "already registered" in message:
        return "That email is already registered; try signing in."
    if "invalid login credentials" in message:
        return "Invalid login credentials; check the email and password."
    if "email not confirmed" in message:
        return "Email confirmation is enabled; confirm the account before signing in."
    return "Supabase Auth request failed; verify the key, project status, and Auth settings."


def _test_auth(email: str, password: str) -> bool:
    """Attempt a real sign-up followed by a sign-in, without printing credentials."""
    from supabase import ClientOptions, create_client

    url = get_secret("SUPABASE_URL")
    key = get_secret("SUPABASE_PUBLISHABLE_KEY")
    if not url or not key:
        print("[FAIL] Auth test: SUPABASE_URL or SUPABASE_PUBLISHABLE_KEY is missing.")
        return False

    options = ClientOptions()
    options.headers["apiKey"] = str(key)
    options.headers["Authorization"] = ""
    try:
        client = create_client(str(url), str(key), options)
    except Exception as error:
        print(f"[FAIL] Auth client: {_auth_diagnosis(error)}")
        return False
    all_passed = True
    try:
        response = client.auth.sign_up({"email": email, "password": password})
        if getattr(response, "user", None) is None:
            print("[FAIL] Sign-up: Supabase did not return a user.")
            all_passed = False
        else:
            print("[PASS] Sign-up: Supabase returned a user.")
    except Exception as error:
        print(f"[FAIL] Sign-up: {_auth_diagnosis(error)}")
        all_passed = False

    try:
        response = client.auth.sign_in_with_password(
            {"email": email, "password": password}
        )
        session = getattr(response, "session", None)
        if session is None or not getattr(session, "access_token", None):
            print("[FAIL] Sign-in: Supabase did not return an access token.")
            all_passed = False
        else:
            print("[PASS] Sign-in: access token received (value not shown).")
    except Exception as error:
        print(f"[FAIL] Sign-in: {_auth_diagnosis(error)}")
        all_passed = False
    return all_passed


def main() -> int:
    """Run safe local diagnostics for the configured Supabase project."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--signup",
        nargs=2,
        metavar=("EMAIL", "PASSWORD"),
        help="attempt a real sign-up and sign-in using these credentials",
    )
    args = parser.parse_args()

    try:
        package_version = version("supabase")
    except PackageNotFoundError:
        package_version = "not installed"
    print(f"Supabase package version: {package_version}")

    secrets = _read_secrets_file()
    key = get_secret("SUPABASE_PUBLISHABLE_KEY") or _lookup(
        secrets, "SUPABASE_PUBLISHABLE_KEY"
    )
    if isinstance(key, str) and key.startswith("sb_publishable_"):
        key_type = "starts with sb_publishable_"
    elif isinstance(key, str) and len(key.split(".")) == 3:
        key_type = "legacy JWT"
    elif key:
        key_type = "unrecognized format"
    else:
        key_type = "missing"
    key_length = len(key) if isinstance(key, str) else 0
    if key_type == "missing":
        print("[FAIL] Publishable key: SUPABASE_PUBLISHABLE_KEY is missing.")
    else:
        print(f"Publishable key type: {key_type}")
    print(f"Publishable key length: {key_length}")

    connected, diagnosis = check_supabase_connection()
    if connected:
        print("[PASS] Auth health endpoint: reachable.")
        print("[PASS] public.papers table: reachable.")
        print(diagnosis)
    elif diagnosis.startswith("Auth health check failed"):
        print(f"[FAIL] Auth health endpoint: {diagnosis}")
        print("[SKIP] public.papers table: health check did not pass.")
    elif diagnosis.startswith("Invalid SUPABASE_URL"):
        print(f"[FAIL] URL validation: {diagnosis}")
        print("[SKIP] Auth and table checks: correct the URL first.")
    elif diagnosis.startswith("Supabase URL or publishable key is missing"):
        print(f"[FAIL] Configuration: {diagnosis}")
        print("[SKIP] Auth and table checks: add the required settings.")
    else:
        print("[PASS] Auth health endpoint: reachable.")
        print(f"[FAIL] public.papers table: {diagnosis}")

    auth_passed = _test_auth(*args.signup) if args.signup else True
    return 0 if connected and auth_passed and secrets is not None and key else 1


if __name__ == "__main__":
    raise SystemExit(main())
