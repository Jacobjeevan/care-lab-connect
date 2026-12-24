import json
import unittest
from pathlib import Path

from labconnect.protocol import ProtocolError, validate_site
from tests.protocol._vectors import QUALITATIVE, qualitative_profile


class ASTMOverTCPBinding(unittest.TestCase):
    def test_site_binds_an_astm_tcp_listener(self):
        site = json.loads(
            (
                Path(__file__).resolve().parents[2]
                / "profiles/sites/demo-west-activities.json"
            ).read_text()
        )
        site.update(
            profile=QUALITATIVE,
            mode="results",
            capabilities=["results"],
            activities=[],
            connection={
                "transport": "astm-tcp",
                "listen": "0.0.0.0:3031",
                "peer_ip": "192.0.2.10",
            },
        )
        with qualitative_profile():
            self.assertEqual(validate_site(site)["connection"]["transport"], "astm-tcp")
            site["connection"]["transport"] = "mllp"
            with self.assertRaisesRegex(ProtocolError, "profile_connection_mismatch"):
                validate_site(site)
