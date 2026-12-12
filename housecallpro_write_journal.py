"""Durable, company-scoped claim and receipt for an intake write."""

import asyncio
import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from mcp.server.mcpserver.exceptions import ToolError


class WriteRejected(ToolError):
    """The provider rejected the request without returning a receipt."""


class GCSWriteJournal:
    def __init__(self, bucket_name: str):
        from google.cloud import storage

        self.bucket = storage.Client().bucket(bucket_name)

    def claim(self, key: str, record: dict) -> tuple[int | None, dict | None]:
        from google.api_core.exceptions import PreconditionFailed

        blob = self.bucket.blob(key)
        try:
            blob.upload_from_string(
                json.dumps(record), content_type="application/json", if_generation_match=0, timeout=10
            )
        except PreconditionFailed:
            # The only worker permitted to submit the write created this object.
            return None, json.loads(blob.download_as_bytes(timeout=10))
        return int(blob.generation), None

    def finish(self, key: str, generation: int, record: dict) -> None:
        self.bucket.blob(key).upload_from_string(
            json.dumps(record), content_type="application/json", if_generation_match=generation, timeout=10
        )


@lru_cache(maxsize=1)
def _journal(bucket_name: str):
    return GCSWriteJournal(bucket_name)


def _digest(secret: str, *values) -> str:
    message = json.dumps(values, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


@lru_cache(maxsize=1)
def _capability_bindings(config_path: str) -> dict:
    config = json.loads(Path(config_path).read_text())
    bindings = config.get("bindings") if isinstance(config, dict) else None
    if not isinstance(bindings, dict):
        raise ValueError("Missing capability bindings")
    return bindings


def _check_capability(
    secret: str, company_id: str, credential: str | None, capability: str | None,
) -> None:
    config_path = os.getenv("HOUSECALLPRO_WRITE_CAPABILITIES_FILE")
    if not config_path:
        return
    try:
        binding_id = _digest(secret, "hcp-write-capability-v1", credential)
        binding = _capability_bindings(config_path).get(binding_id)
    except (OSError, ValueError) as exc:
        raise ToolError("Could not read the verified write capabilities. No write was sent.") from exc
    if (
        not isinstance(binding, dict)
        or binding.get("company_id") != company_id
        or not binding.get("branch")
        or not isinstance(binding.get("writes"), list)
        or capability not in binding["writes"]
    ):
        raise ToolError("This connection has no verified branch capability for the requested action.")


async def guarded_write(
    operation_id, method, endpoint, payload, *, company_lookup, submit, target_id=None,
    credential=None, capability=None,
):
    """Claim once before submitting. Persist receipts without retaining job payloads."""
    bucket = os.getenv("HOUSECALLPRO_WRITE_JOURNAL_BUCKET")
    if not bucket:
        if operation_id is not None or os.getenv("HOUSECALLPRO_WRITE_CAPABILITIES_FILE"):
            raise ToolError("The managed write journal is unavailable for this connection.")
        return await submit()

    secret = os.getenv("HOUSECALLPRO_WRITE_JOURNAL_HMAC_KEY", "")
    if len(secret) < 32:
        raise ToolError("The managed write journal is not configured. No request was sent.")
    if not isinstance(operation_id, str) or not operation_id.strip() or len(operation_id) > 128:
        raise ToolError("This connection requires a stable operation_id supplied by the host for every managed write.")

    company = await company_lookup()
    company_id = company.get("id") if isinstance(company, dict) else None
    if not isinstance(company_id, str) or not company_id:
        raise ToolError("Housecall Pro did not verify the company scope. No request was sent.")
    _check_capability(secret, company_id, credential, capability)

    # Reuse an operation ID only for the same action against the same target.
    key = f"intake/v1/{_digest(secret, company_id, operation_id)}.json"
    fingerprint = _digest(secret, method, endpoint, payload)
    record = {
        "fingerprint": fingerprint,
        "state": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if target_id:
        record["target_id"] = target_id

    try:
        journal = await asyncio.to_thread(_journal, bucket)
        generation, existing = await asyncio.to_thread(journal.claim, key, record)
    except Exception as exc:
        raise ToolError("Could not establish a durable write claim. No Housecall Pro write was sent.") from exc
    if generation is None:
        if not isinstance(existing, dict) or existing.get("fingerprint") != fingerprint:
            raise ToolError("The operation ID is already in use for a different write.")
        receipt = existing.get("provider_id") or existing.get("target_id")
        detail = f" Housecall Pro record ID: {receipt}." if receipt else ""
        if existing.get("state") == "rejected":
            raise ToolError("The earlier request was rejected. No write was repeated." + detail)
        raise ToolError(
            "This operation already has a claim. Reconcile its result before taking another action." + detail
        )

    try:
        result = await submit()
    except WriteRejected:
        await _record_receipt(journal, key, generation, {**record, "state": "rejected"})
        raise

    record["state"] = "submitted"
    provider_id = result.get("id") if isinstance(result, dict) else None
    if isinstance(provider_id, str) and provider_id:
        record["provider_id"] = provider_id
    await _record_receipt(journal, key, generation, record)
    return result


async def _record_receipt(journal, key, generation, record) -> None:
    try:
        await asyncio.to_thread(journal.finish, key, generation, record)
    except Exception as exc:
        receipt = record.get("provider_id") or record.get("target_id")
        detail = f" Housecall Pro record ID: {receipt}." if receipt else ""
        raise ToolError(
            "The write claim is held, but its receipt could not be saved. "
            "Reconcile the result before retrying." + detail
        ) from exc
