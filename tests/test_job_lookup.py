import json
import unittest
from unittest.mock import patch

import httpx
from mcp.server.auth.settings import AuthSettings
from starlette.testclient import TestClient

from housecallpro_server import build_server

from housecallpro_auth import PassthroughTokenVerifier


class JobLookupTest(unittest.TestCase):
    def test_job_lookup_preserves_id_and_reports_upstream_errors(self):
        job_id = "job_" + "1" * 32
        missing_job_id = "job_" + "0" * 32
        unauthorized_job_id = "job_" + "2" * 32
        requests = []
        job = {"id": job_id, "work_status": "completed"}

        def handle_request(request):
            self.assertEqual(request.headers["Authorization"], "Token synthetic-test-key")
            requests.append((request.method, request.url.path))
            if request.url.path == f"/jobs/{job_id}":
                return httpx.Response(200, json=job)
            if request.url.path == f"/jobs/{missing_job_id}":
                return httpx.Response(404, json={"error": "Job not found"})
            return httpx.Response(401, json={"error": "Private upstream details"})

        with patch.dict("os.environ", {"HOUSECALL_PRO_API_KEY": "synthetic"}):
            server = build_server(
                "ERROR",
                auth_settings=AuthSettings(
                    issuer_url="https://issuer.example",
                    resource_server_url="https://mcp.example",
                    required_scopes=["housecallpro"],
                    validate_token_resource=False,
                ),
                token_verifier=PassthroughTokenVerifier(),
            )

        upstream_client = httpx.AsyncClient
        with patch(
            "housecallpro_jobs.httpx.AsyncClient",
            side_effect=lambda: upstream_client(transport=httpx.MockTransport(handle_request)),
        ):
            with TestClient(server.streamable_http_app(
                host="0.0.0.0", stateless_http=True, json_response=True
            )) as client:
                def lookup(value, *, wrapped=False):
                    arguments = {"job_id": value}
                    if wrapped:
                        arguments = {"raw_arguments": arguments}
                    response = client.post("/mcp", headers={
                        "Accept": "application/json, text/event-stream",
                        "MCP-Protocol-Version": "2025-03-26",
                        "Authorization": "Bearer synthetic-test-key",
                    }, json={
                        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "jobs.get_job_by_id", "arguments": arguments},
                    })
                    return response.json()["result"]

                found = lookup(job_id, wrapped=True)
                missing = lookup(missing_job_id)
                unauthorized = lookup(unauthorized_job_id)

        self.assertEqual(
            requests,
            [("GET", f"/jobs/{value}") for value in (job_id, missing_job_id, unauthorized_job_id)],
        )
        self.assertFalse(found.get("isError", False))
        self.assertEqual(json.loads(found["content"][0]["text"]), job)
        self.assertTrue(missing["isError"])
        self.assertIn("HTTP 404", missing["content"][0]["text"])
        self.assertTrue(unauthorized["isError"])
        self.assertIn("HTTP 401", unauthorized["content"][0]["text"])
        self.assertNotIn("Private upstream details", unauthorized["content"][0]["text"])
