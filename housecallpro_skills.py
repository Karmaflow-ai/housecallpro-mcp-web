"""Serve the tenant-agnostic intake skill using the MCP Skills extension."""

from hashlib import sha256
from pathlib import Path
import yaml

from mcp.server.extension import Extension, MethodBinding, ResourceBinding
from mcp.server.mcpserver.resources import TextResource
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS, RequestParams

SKILL_NAME = "housecallpro-service-intake"
SKILL_ROOT = Path(__file__).resolve().parent / "skills" / SKILL_NAME
SKILL_URI = f"skill://{SKILL_NAME}/SKILL.md"
_CACHE_METADATA = {"ttlMs": 300_000, "cacheScope": "public"}


class GetSkillParams(RequestParams):
    uri: str


class ServiceIntakeSkills(Extension):
    identifier = "io.modelcontextprotocol/skills"

    def __init__(self):
        resources = []
        frontmatter = None
        manifest = []
        files = {
            "SKILL.md": "text/markdown",
            "references/decision-guide.md": "text/markdown",
            "references/tenant-policy.md": "text/markdown",
            "references/job-writes.md": "text/markdown",
            "scripts/match_service_address.py": "text/x-python",
        }
        for relative_path, mime_type in files.items():
            content = (SKILL_ROOT / relative_path).read_bytes()
            uri = f"skill://{SKILL_NAME}/{relative_path}"
            text = content.decode("utf-8")
            resources.append(ResourceBinding(TextResource(
                uri=uri, name=relative_path, mime_type=mime_type, text=text,
            )))
            if uri == SKILL_URI:
                _, header, _ = text.split("---\n", 2)
                frontmatter = yaml.safe_load(header)
            manifest.append({
                "uri": uri, "digest": f"sha256:{sha256(content).hexdigest()}",
                "size": len(content),
            })

        self._resources = tuple(resources)
        self._entry = {
            "uri": SKILL_URI,
            "frontmatter": frontmatter,
            "resources": manifest,
        }

    def resources(self):
        return self._resources

    def methods(self):
        return (
            MethodBinding("skills/list", RequestParams, self._list_skills),
            MethodBinding("skills/get", GetSkillParams, self._get_skill),
        )

    async def _list_skills(self, ctx, params):
        return {"resultType": "complete", "skills": [self._entry], **_CACHE_METADATA}

    async def _get_skill(self, ctx, params):
        if params.uri != SKILL_URI:
            raise MCPError(INVALID_PARAMS, "Unknown skill URI")
        return {"resultType": "complete", "skill": self._entry, **_CACHE_METADATA}
