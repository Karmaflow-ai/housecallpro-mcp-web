import json
import subprocess
import sys
import unittest

from housecallpro_skills import SKILL_ROOT


class AddressMatcherTest(unittest.TestCase):
    def run_matcher(self, confirmed, candidates, **options):
        run = subprocess.run(
            [sys.executable, str(SKILL_ROOT / "scripts/match_service_address.py")],
            input=json.dumps({"confirmed": confirmed, "candidates": candidates, **options}),
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_preserves_ids_across_address_formats_and_tenants(self):
        for target in (
            dict(street="100 Test Street", locality="Barrie", country="CA",
                 region="ON", postal_code="L4N 1A1", unit="2"),
            dict(street="10 Test Road", locality="Portland", country="US",
                 region="OR", postal_code="97035", unit=None),
        ):
            with self.subTest(country=target["country"]):
                candidate = {**target, "street": target["street"].upper(), "address_id": "adr_OpaqueId"}
                self.assertEqual(self.run_matcher(target, [candidate]),
                                 {"status": "match", "address_id": "adr_OpaqueId"})
                self.assertEqual(self.run_matcher(target, [{**candidate, "unit": "9"}]),
                                 {"status": "no_match"})
                self.assertEqual(self.run_matcher(target, [candidate, {**candidate, "address_id": "adr_Other"}]),
                                 {"status": "ambiguous"})
                incomplete = {k: v for k, v in candidate.items() if k != "unit"}
                self.assertEqual(self.run_matcher(target, [incomplete]),
                                 {"status": "insufficient_input"})
                self.assertEqual(self.run_matcher(target, [candidate, incomplete]),
                                 {"status": "ambiguous"})

    def test_write_match_requires_service_type_and_consistent_saved_fields(self):
        target = dict(street="10 Test Road", locality="Portland", country="US",
                      region="OR", postal_code="97035", unit="2")
        candidate = {**target, "address_id": "adr_test"}
        service = {**candidate, "type": "service"}
        billing = {**candidate, "type": "billing"}
        self.assertEqual(self.run_matcher(target, [billing]), {"status": "no_match"})
        self.assertEqual(self.run_matcher(target, [candidate], require_service_type=True),
                         {"status": "insufficient_input"})
        self.assertEqual(self.run_matcher(target, [service], require_service_type=True),
                         {"status": "match", "address_id": "adr_test"})
        for conflict in ({**service, "unit": "3"}, billing):
            for candidates in ([service, conflict], [conflict, service]):
                self.assertEqual(self.run_matcher(target, candidates, require_service_type=True),
                                 {"status": "ambiguous"})

    def test_comparable_formats_preserve_property_and_country_evidence(self):
        target = dict(street="100 Test Street", locality="Fixture Town", country="CA",
                      region="ON", postal_code="L4N 1A1", unit="2")
        candidate = dict(target, country="Canada", region="Ontario", postal_code="L4N1A1",
                         address_id="adr_fixture", type="service")
        self.assertEqual(self.run_matcher(target, [candidate], require_service_type=True),
                         {"status": "match", "address_id": "adr_fixture"})
        self.assertEqual(self.run_matcher(target, [dict(candidate, unit="3")]), {"status": "no_match"})
        self.assertEqual(self.run_matcher(target, [dict(candidate, country="US")]), {"status": "no_match"})
        candidate.pop("country")
        self.assertEqual(self.run_matcher(target, [candidate]), {"status": "insufficient_input"})

    def test_zip_plus_four_formats_retain_the_extension(self):
        target = dict(street="10 Test Road", locality="Fixture Town", country="US",
                      region="OR", postal_code="97035-1234", unit=None)
        candidate = dict(target, country="United States", postal_code="970351234", address_id="adr_fixture")
        self.assertEqual(self.run_matcher(target, [candidate]), {"status": "match", "address_id": "adr_fixture"})
        self.assertEqual(self.run_matcher(target, [dict(candidate, postal_code="97035")]), {"status": "no_match"})
