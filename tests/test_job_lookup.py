import json
import unittest
from unittest.mock import patch

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from housecallpro_auth import configure_auth
from housecallpro_registry import register_namespace_tools


class JobLookupTest(unittest.IsolatedAsyncioTestCase):
    async def test_job_lookup_preserves_id_and_reports_upstream_errors(self):
        job_id = "job_" + "1" * 32
        missing_job_id = "job_" + "0" * 32
        unauthorized_job_id = "job_" + "2" * 32
        requests = []
        job = {"id": job_id, "work_status": "completed"}

        def handle_request(request):
            requests.append((request.method, request.url.path))
            if request.url.path == f"/jobs/{job_id}":
                return httpx.Response(200, json=job)
            if request.url.path == f"/jobs/{missing_job_id}":
                return httpx.Response(404, json={"error": "Job not found"})
            return httpx.Response(401, json={"error": "Private upstream details"})

        server = FastMCP("Housecall Pro test")
        register_namespace_tools(server, "housecallpro_jobs", "jobs")
        configure_auth(fallback_api_key="synthetic-test-key")
        self.addCleanup(configure_auth, fallback_api_key=None)

        upstream_client = httpx.AsyncClient
        with patch(
            "housecallpro_jobs.httpx.AsyncClient",
            side_effect=lambda: upstream_client(transport=httpx.MockTransport(handle_request)),
        ):
            async with create_connected_server_and_client_session(server) as client:
                found = await client.call_tool("jobs.get_job_by_id", {"job_id": job_id})
                missing = await client.call_tool(
                    "jobs.get_job_by_id", {"job_id": missing_job_id}
                )
                unauthorized = await client.call_tool(
                    "jobs.get_job_by_id", {"job_id": unauthorized_job_id}
                )

        self.assertEqual(
            requests,
            [("GET", f"/jobs/{value}") for value in (job_id, missing_job_id, unauthorized_job_id)],
        )
        self.assertFalse(found.isError)
        self.assertEqual(json.loads(found.content[0].text), job)
        self.assertTrue(missing.isError)
        self.assertIn("HTTP 404", missing.content[0].text)
        self.assertTrue(unauthorized.isError)
        self.assertIn("HTTP 401", unauthorized.content[0].text)
        self.assertNotIn("Private upstream details", unauthorized.content[0].text)
