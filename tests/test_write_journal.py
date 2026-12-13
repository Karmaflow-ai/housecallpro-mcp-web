import asyncio
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from unittest.mock import patch

from mcp.server.mcpserver.exceptions import ToolError

from housecallpro_write_journal import WriteRejected, _digest, guarded_write


class JournalFixture:
    def __init__(self):
        self.records = {}
        self.lock = Lock()

    def claim(self, key, record):
        with self.lock:
            if key in self.records:
                return None, dict(self.records[key])
            self.records[key] = dict(record)
            return 1, None

    def finish(self, key, generation, record):
        with self.lock:
            if generation != 1 or self.records[key]["state"] != "pending":
                raise ValueError("Claim expired")
            self.records[key] = dict(record)


class WriteJournalTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.journal = JournalFixture()
        self.enterContext(patch.dict("os.environ", {
            "HOUSECALLPRO_WRITE_JOURNAL_BUCKET": "fixture-bucket",
            "HOUSECALLPRO_WRITE_JOURNAL_HMAC_KEY": "synthetic-journal-key-for-testing-only",
        }))
        self.enterContext(patch("housecallpro_write_journal._journal", return_value=self.journal))

    async def run_write(self, submit, *, operation_id="intake-A", company_id="company-A",
                        notes="test", credential="branch-key", capability="jobs.create_job"):
        async def company():
            return {"id": company_id}
        return await guarded_write(
            operation_id, "POST", "/jobs", {"notes": notes},
            company_lookup=company, submit=submit, credential=credential, capability=capability,
        )

    async def test_two_concurrent_calls_submit_only_one_write(self):
        entered = asyncio.Event()
        provider_completed = asyncio.Event()
        calls = []

        async def submit():
            calls.append("POST")
            entered.set()
            await provider_completed.wait()
            return {"id": "job_saved"}

        first = asyncio.create_task(self.run_write(submit))
        await asyncio.wait_for(entered.wait(), timeout=5)
        try:
            with self.assertRaisesRegex(ToolError, "already has a claim"):
                await self.run_write(submit)
        finally:
            provider_completed.set()
        self.assertEqual(await first, {"id": "job_saved"})
        with self.assertRaisesRegex(ToolError, "Housecall Pro record ID: job_saved"):
            await self.run_write(submit)
        self.assertEqual(calls, ["POST"])

    async def test_claim_is_company_scoped_and_rejects_changed_payload(self):
        async def submit():
            return {"id": "job_synthetic"}
        await self.run_write(submit, notes="payload not retained")
        with self.assertRaisesRegex(ToolError, "different write"):
            await self.run_write(submit, notes="changed")
        await self.run_write(submit, company_id="company-B", notes="changed")
        self.assertEqual(len(self.journal.records), 2)
        self.assertNotIn("payload not retained", str(self.journal.records))
        self.assertNotIn("company-A", str(self.journal.records))

    async def test_ambiguous_failure_keeps_claim_and_does_not_replay(self):
        calls = []

        async def submit():
            calls.append("POST")
            raise ToolError("Provider outcome unknown")

        with self.assertRaisesRegex(ToolError, "Provider outcome unknown"):
            await self.run_write(submit)
        with self.assertRaisesRegex(ToolError, "already has a claim"):
            await self.run_write(submit)
        self.assertEqual(calls, ["POST"])
        self.assertEqual(next(iter(self.journal.records.values()))["state"], "pending")

    async def test_explicit_rejection_is_recorded_without_replay(self):
        async def submit():
            raise WriteRejected("Housecall Pro rejected the write.")

        with self.assertRaises(WriteRejected):
            await self.run_write(submit)
        with self.assertRaisesRegex(ToolError, "earlier request was rejected"):
            await self.run_write(submit)

    async def test_missing_host_identity_or_provider_company_blocks_submission(self):
        async def submit():
            self.fail("Provider write must not be called")

        with self.assertRaisesRegex(ToolError, "stable operation_id"):
            await self.run_write(submit, operation_id=None)
        with self.assertRaisesRegex(ToolError, "did not verify the company"):
            await self.run_write(submit, company_id=None)
        self.assertEqual(self.journal.records, {})

    async def test_capability_is_bound_to_the_verified_company_and_connection(self):
        calls = []

        async def submit():
            calls.append("POST")
            return {"id": "job_synthetic"}

        with TemporaryDirectory() as directory:
            path = Path(directory) / "capabilities.json"
            key = _digest("synthetic-journal-key-for-testing-only", "hcp-write-capability-v1", "branch-key")
            path.write_text(json.dumps({"bindings": {key: {
                "company_id": "company-A", "branch": "synthetic-west", "writes": ["jobs.create_job"],
            }}}))
            with patch.dict("os.environ", {"HOUSECALLPRO_WRITE_CAPABILITIES_FILE": str(path)}):
                for options in (
                    {"company_id": "company-B"}, {"credential": "sibling-branch"},
                    {"capability": "jobs.update_job_schedule"},
                ):
                    with self.subTest(options=options), self.assertRaisesRegex(ToolError, "no verified branch capability"):
                        await self.run_write(submit, **options)
                await self.run_write(submit)
        self.assertEqual(calls, ["POST"])
