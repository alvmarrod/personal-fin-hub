import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import api_docs_enabled, app


class TestSecurityHeaders(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_api_responses_set_security_headers_and_no_store(self):
        response = self.client.get("/api/v1/does-not-exist")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_non_api_responses_set_security_headers_without_no_store(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
        self.assertNotEqual(response.headers.get("Cache-Control"), "no-store")

    def test_api_docs_are_disabled_by_default(self):
        for path in ("/docs", "/redoc", "/openapi.json"):
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_api_docs_flag_parsing(self):
        for value in ("1", "true", "TRUE", "yes", "on"):
            with patch.dict(os.environ, {"ENABLE_API_DOCS": value}):
                self.assertTrue(api_docs_enabled())

        for value in ("", "0", "false", "no", "off"):
            with patch.dict(os.environ, {"ENABLE_API_DOCS": value}):
                self.assertFalse(api_docs_enabled())
