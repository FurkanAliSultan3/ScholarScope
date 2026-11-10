import os
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

bearer_scheme = HTTPBearer(auto_error=False)


def get_supabase_settings() -> tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    publishable_key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
    if not url or not publishable_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase authentication is not configured on the server.",
        )
    return url, publishable_key


def verify_supabase_access_token(access_token: str) -> dict[str, Any]:
    url, publishable_key = get_supabase_settings()
    try:
        response = requests.get(
            f"{url}/auth/v1/user",
            headers={
                "apikey": publishable_key,
                "Authorization": f"Bearer {access_token}",
            },
            timeout=10,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase authentication service is unavailable.",
        ) from exc

    if response.status_code in (401, 403):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not response.ok:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase could not verify the access token.",
        )

    try:
        user = response.json()
    except requests.exceptions.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase returned an invalid authentication response.",
        ) from exc
    if not isinstance(user, dict) or not isinstance(user.get("id"), str):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase returned an invalid user identity.",
        )
    return user


def require_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A Supabase access token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return verify_supabase_access_token(credentials.credentials)


def supabase_auth_request(path: str, payload: dict[str, str]) -> dict[str, Any]:
    url, publishable_key = get_supabase_settings()
    try:
        response = requests.post(
            f"{url}/auth/v1/{path}",
            headers={"apikey": publishable_key, "Content-Type": "application/json"},
            json=payload,
            timeout=15,
        )
    except requests.RequestException as exc:
        raise RuntimeError("Supabase authentication service is unavailable.") from exc

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        body = {}
    if not response.ok:
        message = body.get("msg") or body.get("message") or body.get("error_description")
        if not isinstance(message, str):
            message = "Supabase authentication request failed."
        raise ValueError(message)
    if not isinstance(body, dict):
        raise RuntimeError("Supabase returned an invalid authentication response.")
    return body
