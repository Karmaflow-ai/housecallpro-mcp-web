import json
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import httpx
from mcp.server.auth.settings import AuthSettings
from starlette.testclient import TestClient

from housecallpro_auth import PassthroughTokenVerifier
from housecallpro_server import build_server
from housecallpro_write_journal import _digest


START = "2026-12-21T11:00:00-05:00"
END = "2026-12-21T11:30:00-05:00"
START_UTC = "2026-12-21T16:00:00Z"
END_UTC = "2026-12-21T16:30:00Z"
JOB_ARGS = {"customer_id": "cus_test", "address_id": "adr_test"}
JOB = {"id": "job_test", "customer": {"id": "cus_test"}, "address": {"id": "adr_test"}}


class JobIntakeTest(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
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
        self.requests = []
        self.replies = []
        upstream_client = httpx.AsyncClient
        stack.enter_context(patch(
            "housecallpro_jobs.httpx.AsyncClient",
            side_effect=lambda: upstream_client(transport=httpx.MockTransport(self.upstream)),
        ))
        self.client = stack.enter_context(TestClient(server.streamable_http_app(
            host="0.0.0.0", stateless_http=True, json_response=True,
        )))

    def upstream(self, request):
        self.requests.append(request)
        if not self.replies:
            raise AssertionError(f"Unexpected upstream call {request.method} {request.url.path}")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, body = reply
        return httpx.Response(status, json=body)

    def call(self, name, arguments, tenant="test-tenant-a"):
        response = self.client.post("/mcp", headers={
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-03-26",
            "Authorization": f"Bearer {tenant}",
        }, json={
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.replies, "Expected additional upstream calls")
        return response.json()["result"]

    def assert_tool_error(self, result, message):
        self.assertTrue(result.get("isError"), result)
        self.assertIn(message, result["content"][0]["text"])

    def test_create_uses_explicit_property_and_verifies_times_and_notes(self):
        self.replies = [
            (200, {"id": "adr_test", "type": "service"}),
            (201, JOB),
            (200, {**JOB, "schedule": {
                "scheduled_start": "2026-12-21T16:00:00",
                "scheduled_end": "2026-12-21T16:30:00",
                "arrival_window": 15,
            }, "assigned_employees": [{"id": "emp_test"}],
             "notes": [{"id": "nte_test", "content": "Test scope"}]}),
        ]
        result = self.call("jobs.create_job", {
            **JOB_ARGS, "description": "Test scope", "scheduled_start": START,
            "scheduled_end": END, "employee_ids": ["emp_test"], "arrival_window": 15,
        })
        self.assertFalse(result.get("isError", False), result)
        self.assertEqual(json.loads(result["content"][0]["text"])["id"], "job_test")
        self.assertEqual([(r.method, r.url.path) for r in self.requests], [
            ("GET", "/customers/cus_test/addresses/adr_test"),
            ("POST", "/jobs"),
            ("GET", "/jobs/job_test"),
        ])
        self.assertEqual(json.loads(self.requests[1].content), {
            **JOB_ARGS, "notes": "Test scope", "assigned_employee_ids": ["emp_test"],
            "schedule": {"scheduled_start": START, "scheduled_end": END, "arrival_window": 15},
        })
        self.assertEqual({r.headers["Authorization"] for r in self.requests}, {"Token test-tenant-a"})

    def test_create_blocks_billing_and_handles_tenant_scope(self):
        self.replies = [(200, {"id": "adr_test", "type": "billing"})]
        self.assert_tool_error(self.call("jobs.create_job", JOB_ARGS, tenant="test-tenant-b"), "No job was created")
        self.replies = [(404, {"error": "sensitive upstream information"})]
        result = self.call("jobs.create_job", JOB_ARGS, tenant="test-tenant-a")
        self.assert_tool_error(result, "HTTP 404")
        self.assertNotIn("sensitive upstream information", result["content"][0]["text"])
        self.assertEqual([(r.method, r.headers["Authorization"]) for r in self.requests], [
            ("GET", "Token test-tenant-b"), ("GET", "Token test-tenant-a"),
        ])

    def test_estimate_uses_the_saved_site_and_journals_exactly_one_unpriced_create(self):
        address = {"id": "adr_test", "type": "service"}
        company = {"id": "company_test"}
        expected = {
            "id": "csr_test", "customer": {"id": "cus_test"}, "address": address,
            "options": [{"id": "option_test", "name": "Test estimate"}],
        }
        args = {**JOB_ARGS, "option_name": "Test estimate", "note": "Synthetic intake", "operation_id": "estimate-test"}
        journal = Mock()
        journal.claim.return_value = (1, None)
        secret = "synthetic-journal-key-for-testing-only"
        with TemporaryDirectory() as directory:
            config = Path(directory) / "capabilities.json"
            config.write_text(json.dumps({"bindings": {_digest(secret, "hcp-write-capability-v1", "test-tenant-a"): {
                "company_id": "company_test", "branch": "test", "writes": ["estimates.create_draft_estimate"],
            }}}))
            with patch.dict("os.environ", {
                "HOUSECALLPRO_WRITE_JOURNAL_BUCKET": "fixture-bucket",
                "HOUSECALLPRO_WRITE_JOURNAL_HMAC_KEY": secret,
                "HOUSECALLPRO_WRITE_CAPABILITIES_FILE": str(config),
            }), patch("housecallpro_write_journal._journal", return_value=journal):
                self.replies = [(200, address), (200, company), (200, {"id": "csr_test"}), (200, expected)]
                result = self.call("estimates.create_draft_estimate", args)
                self.assertFalse(result.get("isError", False), result)
                self.assertEqual(json.loads(result["content"][0]["text"]), expected)
                receipt = journal.finish.call_args.args[2]
                journal.claim.return_value = (None, receipt)
                self.replies = [(200, address), (200, company)]
                self.assert_tool_error(self.call("estimates.create_draft_estimate", args), "Housecall Pro record ID: csr_test")
                self.replies = [(200, address), (200, company)]
                self.assert_tool_error(self.call("estimates.create_draft_estimate", args, tenant="test-tenant-b"), "no verified branch capability")

        writes = [r for r in self.requests if r.method == "POST"]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0].url.path, "/estimates")
        self.assertEqual(writes[0].headers["Authorization"], "Token test-tenant-a")
        self.assertEqual(json.loads(writes[0].content), {
            **JOB_ARGS, "note": "Synthetic intake", "options": [{"name": "Test estimate", "line_items": []}],
        })
        self.assertIn(("GET", "/estimates/csr_test"), [(r.method, r.url.path) for r in self.requests])

    def test_estimate_preview_reads_and_blocks_unmanaged_writes(self):
        self.replies = [(200, {"id": "adr_test", "type": "billing"})]
        result = self.call("estimates.create_draft_estimate", {**JOB_ARGS, "option_name": "Test", "operation_id": "estimate-test"})
        self.assert_tool_error(result, "No estimate was created")
        with patch.dict("os.environ", {"HOUSECALLPRO_WRITE_CAPABILITIES_FILE": "fixture"}):
            self.assert_tool_error(self.call("estimates.create_estimate", {
                "customer_id": "cus_test", "employee_id": "emp_test", "line_items": [],
            }), "Use estimates.create_draft_estimate")
            self.assert_tool_error(self.call("estimates.add_estimate_option_note", {
                "estimate_id": "csr_test", "option_id": "opt_test", "content": "Test",
            }), "does not support estimate option note writes")

        self.replies = [(200, {"id": "csr_test", "options": []})]
        self.assertFalse(self.call("estimates.get_estimate_by_id", {"estimate_id": "csr_test"}).get("isError", False))
        self.replies = [(200, {"estimates": [], "total_pages": 1})]
        self.assertFalse(self.call("estimates.get_estimates", {"customer_id": "cus_test"}).get("isError", False))
        self.assertEqual(self.requests[-1].url.params["customer_id"], "cus_test")
        self.assertEqual({r.method for r in self.requests}, {"GET"})

    def test_estimate_option_reads_preserve_line_items_and_pagination(self):
        name = "estimates.get_estimate_option_line_items"
        args = {"estimate_id": "csr_test", "option_id": "est_test", "page_size": 3}
        priced_rows = [
            {"kind": "labor", "quantity": 2, "unit_price": 12000, "amount": 24000},
            {"kind": "materials", "quantity": 3, "unit_price": 2500, "amount": 7500},
            {"kind": "fixed discount", "quantity": 1, "unit_price": -1500, "amount": -1500},
        ]
        tax_rows = [{"name": "Sales tax", "kind": "tax", "quantity": 1, "amount": 3900}]
        for page, rows in enumerate((priced_rows, tax_rows), start=1):
            with self.subTest(page=page):
                saved = {"page": page, "page_size": 3, "total_pages": 2, "total_items": 4, "line_items": rows}
                self.replies = [(200, saved)]
                result = self.call(name, {**args, "page": page})
                self.assertFalse(result.get("isError"), result)
                received = json.loads(result["content"][0]["text"])
                self.assertIsNone(received.pop("pricing")["currency_code"])
                for item in received["line_items"]:
                    item.pop("pricing")
                self.assertEqual(received, saved)
                request = self.requests[-1]
                self.assertEqual((request.method, request.url.path), ("GET", "/estimates/csr_test/options/est_test/line_items"))
                self.assertEqual(dict(request.url.params), {"page": str(page), "page_size": "3"})
                self.assertEqual(request.headers["Authorization"], "Token test-tenant-a")

    def test_estimate_option_empty_items_are_distinct_from_unverified_items(self):
        name = "estimates.get_estimate_option_line_items"
        args = {"estimate_id": "csr_test", "option_id": "est_test"}
        self.replies = [(200, {"line_items": [], "total_items": 0})]
        result = self.call(name, args)
        self.assertFalse(result.get("isError"), result)
        self.assertEqual(json.loads(result["content"][0]["text"])["line_items"], [])

        tax_only = {"line_items": [{"kind": "tax", "quantity": 1, "unit_price": 0, "amount": 0}], "total_items": 1}
        self.replies = [(200, tax_only)]
        result = self.call(name, args)
        self.assertFalse(result.get("isError"), result)
        received = json.loads(result["content"][0]["text"])
        row = received["line_items"][0]
        self.assertEqual(row["kind"], "tax")
        self.assertEqual(row["pricing"]["signed_amount_major"], "0.00")
        self.assertIsNone(row["pricing"]["unit_price_major"])

        self.replies = [(200, {"total_items": 0})]
        self.assert_tool_error(self.call(name, args), "did not return a line item list")
        self.replies = [(404, {})]
        self.assert_tool_error(self.call(name, args), "HTTP 404")

    def test_estimate_prices_use_major_units_and_signed_discount_amounts(self):
        estimate = {"id": "csr_test", "company_id": "company_test", "options": [{"id": "est_test", "total_amount": 22371}]}
        rows = [
            {"kind": "labor", "quantity": 2, "unit_price": 8525, "amount": 17050},
            {"kind": "materials", "quantity": 3, "unit_price": 1249, "amount": 3747},
            {"kind": "fixed discount", "quantity": 1, "unit_price": 1000, "amount": 1000},
            {"kind": "tax", "quantity": 1, "unit_price": 2574, "amount": 2574},
        ]
        with patch.dict("os.environ", {"HOUSECALLPRO_ESTIMATE_CURRENCIES": '{"company_test":"CAD"}'}):
            self.replies = [(200, estimate)]
            result = self.call("estimates.get_estimate_by_id", {"estimate_id": "csr_test"})
            option = json.loads(result["content"][0]["text"])["options"][0]
            self.assertEqual(option["total_amount"], 22371)
            self.assertEqual(option["pricing"], {
                "total_amount_major": "223.71", "currency_code": "CAD", "currency_source": "company_configuration",
            })
            self.replies = [(200, {"line_items": rows}), (200, estimate)]
            result = self.call("estimates.get_estimate_option_line_items", {"estimate_id": "csr_test", "option_id": "est_test"})
            page = json.loads(result["content"][0]["text"])
            self.assertEqual(page["pricing"], {"currency_code": "CAD", "currency_source": "company_configuration"})
            expected = [("85.25", "170.50", False), ("12.49", "37.47", False), ("10.00", "-10.00", True),
                        (None, "25.74", False)]
            self.assertEqual([(row["pricing"]["unit_price_major"], row["pricing"]["signed_amount_major"],
                               row["pricing"]["is_discount"]) for row in page["line_items"]], expected)
            self.assertEqual(page["line_items"][2]["amount"], 1000)
            self.assertEqual({request.method for request in self.requests}, {"GET"})

    def test_estimate_currency_respects_provider_and_company_scope(self):
        option = {"id": "est_test", "total_amount": 1234}
        estimates = [
            {"id": "csr_cad", "company_id": "company_cad", "options": [option]},
            {"id": "csr_eur", "company_id": "company_other", "currency": "EUR", "options": [option]},
            {"id": "csr_unknown", "company_id": "company_other", "address": {"country": "US"}, "options": [option]},
        ]
        with patch.dict("os.environ", {"HOUSECALLPRO_ESTIMATE_CURRENCIES": '{"company_cad":"CAD"}'}):
            self.replies = [(200, {"estimates": estimates})]
            result = self.call("estimates.get_estimates", {"customer_id": "cus_test"})
            listed = json.loads(result["content"][0]["text"])["estimates"]
            self.assertEqual([value["options"][0]["pricing"]["currency_code"] for value in listed], ["CAD", "EUR", None])

            self.replies = [(200, {"line_items": [{"kind": "percent discount", "unit_price": 10, "amount": 123}]}),
                            (200, estimates[2])]
            result = self.call("estimates.get_estimate_option_line_items", {"estimate_id": "csr_unknown", "option_id": "est_test"})
            page = json.loads(result["content"][0]["text"])
            self.assertIsNone(page["pricing"]["currency_code"])
            self.assertEqual(page["line_items"][0]["pricing"], {
                "unit_price_major": None, "signed_amount_major": "-1.23", "is_discount": True,
            })

    def test_create_does_not_retry_after_a_timeout_or_wrong_returned_address(self):
        wrong_property = {**JOB, "address": {"id": "adr_wrong"}}
        self.replies = [
            (200, {"id": "adr_test", "type": "service"}),
            (201, wrong_property), (200, wrong_property),
        ]
        self.assert_tool_error(self.call("jobs.create_job", JOB_ARGS), "Job job_test was created")
        self.replies = [
            (200, {"id": "adr_test", "type": "service"}),
            httpx.ReadTimeout("test timeout"),
        ]
        self.assert_tool_error(self.call("jobs.create_job", JOB_ARGS), "outcome unknown")
        self.assertEqual([r.method for r in self.requests], ["GET", "POST", "GET", "GET", "POST"])

    def test_managed_mcp_create_reconciles_a_duplicate_without_a_second_post(self):
        journal = Mock()
        journal.claim.return_value = (1, None)
        address = {"id": "adr_test", "type": "service"}
        company = {"id": "company_test"}
        arguments = {**JOB_ARGS, "operation_id": "test-intake-create"}
        self.replies = [(200, address), (200, company), (201, JOB)]
        with patch.dict("os.environ", {
            "HOUSECALLPRO_WRITE_JOURNAL_BUCKET": "fixture-bucket",
            "HOUSECALLPRO_WRITE_JOURNAL_HMAC_KEY": "synthetic-journal-key-for-testing-only",
        }), patch("housecallpro_write_journal._journal", return_value=journal):
            result = self.call("jobs.create_job", arguments)
            self.assertFalse(result.get("isError", False), result)
            receipt = journal.finish.call_args.args[2]
            journal.claim.return_value = (None, receipt)
            self.replies = [(200, address), (200, company)]
            self.assert_tool_error(self.call("jobs.create_job", arguments), "Housecall Pro record ID: job_test")
        self.assertEqual([r.method for r in self.requests], ["GET", "GET", "POST", "GET", "GET"])

    def test_schedule_single_job_and_add_content_only_note(self):
        self.replies = [
            (200, {**JOB, "schedule": {"appointments": []}}),
            (200, {"start_time": START_UTC, "end_time": END_UTC}),
        ]
        result = self.call("jobs.update_job_schedule", {
            "job_id": "job_test", "scheduled_start": START, "scheduled_end": END,
            "employee_ids": ["emp_test"],
        })
        self.assertFalse(result.get("isError", False), result)
        self.assertEqual(self.requests[0].url.params.get_list("expand[]"), ["appointments"])
        self.assertEqual(json.loads(self.requests[1].content), {
            "start_time": START, "end_time": END, "notify": False, "notify_pro": False,
            "dispatched_employees": [{"employee_id": "emp_test"}],
        })

        self.replies = [(201, {"id": "nte_test", "content": "Check pump"})]
        result = self.call("jobs.add_job_note", {"job_id": "job_test", "content": "Check pump"})
        self.assertFalse(result.get("isError", False), result)
        self.assertEqual(json.loads(self.requests[-1].content), {"content": "Check pump"})
        result = self.call("jobs.add_job_note", {
            "job_id": "job_test", "content": "Check pump", "note_type": "customer_visible",
        })
        self.assert_tool_error(result, "cannot select note visibility")
        self.assertEqual(len(self.requests), 3)

    def test_inconclusive_schedule_response_reads_the_saved_job_without_repeating_the_write(self):
        for requested_window, expected_error in ((None, False), (240, False), (30, True)):
            with self.subTest(requested_window=requested_window):
                self.requests.clear()
                self.replies = [
                    (200, {**JOB, "schedule": {"appointments": []}}),
                    (200, {"start_time": START_UTC}),
                    (200, {**JOB, "schedule": {
                        "scheduled_start": "2026-12-21T16:00:00",
                        "scheduled_end": "2026-12-21T16:30:00",
                        "scheduled_start_local": "2026-12-21T11:00:00",
                        "scheduled_end_local": "2026-12-21T11:30:00",
                        "arrival_window": 240,
                    }}),
                ]
                arguments = {"job_id": "job_test", "scheduled_start": START, "scheduled_end": END}
                if requested_window is not None:
                    arguments["arrival_window_in_minutes"] = requested_window
                result = self.call("jobs.update_job_schedule", arguments)
                if expected_error:
                    self.assert_tool_error(result, "did not confirm the requested arrival window")
                else:
                    self.assertFalse(result.get("isError", False), result)
                    self.assertEqual(json.loads(result["content"][0]["text"]), {
                        "start_time": START, "end_time": END, "arrival_window_minutes": 240,
                    })
                self.assertEqual([r.method for r in self.requests], ["GET", "PUT", "GET"])
                self.assertEqual(
                    json.loads(self.requests[1].content).get("arrival_window_in_minutes"), requested_window
                )

    def test_create_flags_an_unconfirmed_explicit_arrival_window(self):
        saved = {**JOB, "schedule": {
            "scheduled_start": START_UTC, "scheduled_end": END_UTC, "arrival_window": 240,
        }}
        self.replies = [(200, {"id": "adr_test", "type": "service"}), (201, saved), (200, saved)]
        result = self.call("jobs.create_job", {
            **JOB_ARGS, "scheduled_start": START, "scheduled_end": END, "arrival_window": 30,
        })
        self.assert_tool_error(result, "Job job_test was created. Housecall Pro did not confirm the requested arrival window")
        self.assertEqual([r.method for r in self.requests], ["GET", "POST", "GET"])

    def test_multi_appointment_uses_job_scoped_route(self):
        self.replies = [(200, {**JOB, "schedule": {"appointments": [
            {"id": "apt_test"}, {"id": "apt_other"},
        ]}})]
        result = self.call("jobs.update_job_schedule", {
            "job_id": "job_test", "scheduled_start": START, "scheduled_end": END,
        })
        self.assert_tool_error(result, "multiple appointments")
        self.replies = [(200, {"id": "apt_test", "start_time": START_UTC, "end_time": END_UTC})]
        result = self.call("appointments.update_appointment", {
            "job_id": "job_test", "appointment_id": "apt_test", "start_time": START,
            "end_time": END, "employee_ids": ["emp_test"],
        })
        self.assertFalse(result.get("isError", False), result)
        self.assertEqual(self.requests[-1].url.path, "/jobs/job_test/appointments/apt_test")
        self.assertEqual(self.requests[-1].method, "PUT")
        self.assertEqual(json.loads(self.requests[-1].content), {
            "start_time": START, "end_time": END, "dispatched_employees_ids": ["emp_test"],
        })

    def test_missing_appointment_expansion_does_not_assume_a_single_visit(self):
        self.replies = [(200, JOB), (200, {"appointments": [{"id": "apt_1"}, {"id": "apt_2"}]})]
        result = self.call("jobs.update_job_schedule", {
            "job_id": "job_test", "scheduled_start": START, "scheduled_end": END,
        })
        self.assert_tool_error(result, "multiple appointments")
        self.assertEqual([(r.method, r.url.path) for r in self.requests], [
            ("GET", "/jobs/job_test"), ("GET", "/jobs/job_test/appointments"),
        ])

    def test_search_uses_separate_phone_and_property_queries_with_pagination(self):
        for args, query in (
            ({"phone": "4165550101", "first_name": "Pat"}, "4165550101"),
            ({"address": "12 Test Street"}, "12 Test Street"),
            ({"address": "Test Street"}, "Test Street"),
        ):
            self.replies = [(200, {"customers": [], "page": 2, "total_pages": 2})]
            result = self.call("customers.get_customers", {**args, "page": 2, "per_page": 10})
            self.assertFalse(result.get("isError", False), result)
            params = self.requests[-1].url.params
            self.assertEqual(params["q"], query)
            self.assertEqual(params["page"], "2")
            self.assertEqual(params["page_size"], "10")
            self.assertNotIn("per_page", params)

    def test_customer_tools_can_request_the_service_hold_flag(self):
        customer = {"id": "cus_test", "do_not_service": True}
        for name, args, path, payload in (
            ("customers.get_customers", {"phone": "4165550101"}, "/customers", {"customers": [customer]}),
            ("customers.get_customer", {"customer_id": "cus_test"}, "/customers/cus_test", customer),
        ):
            with self.subTest(name=name):
                self.replies = [(200, payload)]
                result = self.call(name, {**args, "include_do_not_service": True})
                self.assertFalse(result.get("isError", False), result)
                self.assertEqual(self.requests[-1].url.path, path)
                self.assertEqual(self.requests[-1].url.params.get_list("expand[]"), ["do_not_service"])

    def test_creates_a_company_and_preserves_the_unit_on_a_service_address(self):
        self.replies = [(201, {"id": "cus_company", "company": "Synthetic business"})]
        result = self.call("customers.create_customer", {
            "company_name": "Synthetic business", "notifications_enabled": False,
        })
        self.assertFalse(result.get("isError", False), result)
        self.assertEqual(json.loads(self.requests[-1].content), {
            "company": "Synthetic business", "notifications_enabled": False,
        })

        payload = {
            "street": "8 Fixture Road", "street_line_2": "Unit 4",
            "city": "Fixture City", "state": "ON", "zip": "A0A 0A0", "country": "CA",
        }
        self.replies = [(200, {**payload, "id": "adr_saved", "type": "service"})]
        result = self.call("customers.create_customer_address", {**payload, "customer_id": "cus_company"})
        self.assertFalse(result.get("isError", False), result)
        self.assertEqual(self.requests[-1].url.path, "/customers/cus_company/addresses")
        self.assertEqual(json.loads(self.requests[-1].content), payload)

        self.replies = [(200, {**payload, "id": "adr_other", "street_line_2": None, "type": "service"})]
        result = self.call("customers.create_customer_address", {**payload, "customer_id": "cus_company"})
        self.assert_tool_error(result, "returned address adr_other")
