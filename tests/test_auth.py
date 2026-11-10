import os
import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException

from app.auth import require_current_user, verify_supabase_access_token
from app.main import app
from fastapi.testclient import TestClient

from app.services import search_scholarly_sources


class SupabaseAuthTests(unittest.TestCase):
    @patch.dict(
        os.environ,
        {
            "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
        },
    )
    @patch("app.auth.requests.get")
    def test_valid_token_returns_user(self, get):
        response = Mock()
        response.status_code = 200
        response.ok = True
        response.json.return_value = {"id": "user-123", "email": "test@example.com"}
        get.return_value = response

        user = verify_supabase_access_token("token")

        self.assertEqual(user["id"], "user-123")
        get.assert_called_once()

    @patch.dict(
        os.environ,
        {
            "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
        },
    )
    @patch("app.auth.requests.get")
    def test_invalid_token_is_unauthorized(self, get):
        response = Mock()
        response.status_code = 401
        response.ok = False
        get.return_value = response

        with self.assertRaises(HTTPException) as raised:
            verify_supabase_access_token("bad-token")
        self.assertEqual(raised.exception.status_code, 401)

    def test_api_projects_require_bearer_token(self):
        response = TestClient(app).get("/api/v1/projects")
        self.assertEqual(response.status_code, 401)

    def test_missing_bearer_credentials_are_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            require_current_user(None)
        self.assertEqual(raised.exception.status_code, 401)

    @patch("app.main.search_scholarly_sources", return_value=(
        [{"title": "A paper", "source": "OpenAlex"}],
        ["Semantic Scholar: search service is temporarily unavailable"],
        ["OpenAlex"],
    ))
    def test_federated_search_returns_partial_results_and_warning(self, search):
        response = TestClient(app).get(
            "/api/v1/papers/search/federated",
            params={"query": "research", "year_from": 2020, "year_to": 2025},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"], ["OpenAlex"])
        self.assertEqual(len(response.json()["results"]), 1)
        self.assertEqual(len(response.json()["warnings"]), 1)


if __name__ == "__main__":
    unittest.main()
