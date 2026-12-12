import hashlib
import posixpath
import re
import unittest
from unittest.mock import patch

from mcp.server.auth.settings import AuthSettings
from starlette.testclient import TestClient
import yaml

from housecallpro_auth import PassthroughTokenVerifier
from housecallpro_server import build_server
from housecallpro_skills import SKILL_URI


class SkillsTest(unittest.TestCase):
    def test_discovery_and_verified_resources_require_existing_auth(self):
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

        app = server.streamable_http_app(host="0.0.0.0", stateless_http=True, json_response=True)
        with TestClient(app) as client:
            def request(method, params=None, *, authenticated=True):
                headers = {
                    "Accept": "application/json, text/event-stream",
                    "MCP-Protocol-Version": "2026-07-28",
                    "Mcp-Method": method,
                }
                if params and "uri" in params:
                    headers["Mcp-Name"] = params["uri"]
                if authenticated:
                    headers["Authorization"] = "Bearer synthetic-test-key"
                return client.post("/mcp", headers=headers, json={
                    "jsonrpc": "2.0", "id": 1, "method": method,
                    "params": {"_meta": {
                        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                        "io.modelcontextprotocol/clientCapabilities": {},
                    }, **(params or {})},
                })

            self.assertEqual(request("skills/list", authenticated=False).status_code, 401)
            capabilities = request("server/discover").json()["result"]["capabilities"]
            self.assertIn("resources", capabilities)
            self.assertIn("io.modelcontextprotocol/skills", capabilities["extensions"])
            tools = request("tools/list").json()["result"]["tools"]
            self.assertIn("jobs.get_job_by_id", {tool["name"] for tool in tools})
            listed = request("skills/list").json()["result"]
            fetched = request("skills/get", {"uri": SKILL_URI}).json()["result"]
            entry, = listed["skills"]
            self.assertEqual(entry, fetched["skill"])
            for result in (listed, fetched):
                self.assertEqual(result["resultType"], "complete")
                self.assertEqual(result["cacheScope"], "public")
                self.assertGreater(result["ttlMs"], 0)
            self.assertEqual(request("skills/get", {"uri": "skill://unknown/SKILL.md"}).json()["error"]["code"], -32602)
            self.assertIn(
                SKILL_URI.replace("SKILL.md", "scripts/match_service_address.py"),
                {resource["uri"] for resource in entry["resources"]},
            )
            self.assertIn(
                SKILL_URI.replace("SKILL.md", "references/job-writes.md"),
                {resource["uri"] for resource in entry["resources"]},
            )
            package_root = SKILL_URI.removesuffix("SKILL.md")
            resource_uris = {resource["uri"] for resource in entry["resources"]}
            self.assertIn(f"{package_root}references/decision-guide.md", resource_uris)
            for resource in entry["resources"]:
                uri = resource["uri"]
                content, = request("resources/read", {"uri": uri}).json()["result"]["contents"]
                raw = content["text"].encode("utf-8")
                self.assertEqual(resource["size"], len(raw))
                self.assertEqual(resource["digest"], "sha256:" + hashlib.sha256(raw).hexdigest())
                if uri == SKILL_URI:
                    self.assertEqual(yaml.safe_load(content["text"].split("---\n", 2)[1]), entry["frontmatter"])
                if uri.endswith(".md"):
                    directory = posixpath.dirname(uri.removeprefix(package_root))
                    for target in re.findall(r"\]\(([^:)]+)\)", content["text"]):
                        relative_path = posixpath.normpath(posixpath.join(directory, target.partition("#")[0]))
                        self.assertIn(f"{package_root}{relative_path}", resource_uris)
