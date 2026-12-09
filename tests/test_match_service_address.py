import json
import subprocess
import sys
import unittest

from housecallpro_skills import SKILL_ROOT


class AddressMatcherTest(unittest.TestCase):
    def run_matcher(self, confirmed, candidates):
        run = subprocess.run(
            [sys.executable, str(SKILL_ROOT / "scripts/match_service_address.py")],
            input=json.dumps({"confirmed": confirmed, "candidates": candidates}),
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
