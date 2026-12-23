import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app


class TestExport(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_db] = lambda: None

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_off_without_the_variable_and_closed_without_the_token(self):
        client = TestClient(app)
        with mock.patch.dict(os.environ, {"NEURAVEX_EXPORT_TOKEN": ""}):
            self.assertEqual(client.get("/api/export", headers={"X-Export-Token": ""}).status_code, 404)
        with mock.patch.dict(os.environ, {"NEURAVEX_EXPORT_TOKEN": "secret"}):
            self.assertEqual(client.get("/api/export", headers={"X-Export-Token": "wrong"}).status_code, 404)
            self.assertEqual(client.get("/api/export").status_code, 404)
