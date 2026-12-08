import unittest

from labconnect.protocol import ProtocolError, get_profile, parse_query
from labconnect.protocol.drivers import Driver, driver_names, get_driver


class DriverRegistryTests(unittest.TestCase):
    def test_every_reference_profile_resolves_to_a_registered_driver(self):
        self.assertEqual(driver_names(), ["lc-astm-serial", "lc-hl7-2.5.1"])
        for profile in ("cbc-hl7-v1", "chem-astm-v1"):
            self.assertIn(get_profile(profile)["driver"], driver_names())

    def test_unknown_driver_is_a_protocol_error(self):
        with self.assertRaisesRegex(ProtocolError, "unknown_driver"):
            get_driver("no-such-driver")

    def test_driver_config_must_match_the_driver(self):
        cfg = get_profile("cbc-hl7-v1")
        cfg["driver_config"] = {"anything": 1}
        with self.assertRaisesRegex(ProtocolError, "unexpected_driver_config"):
            get_driver(cfg["driver"]).check_profile(cfg)

    def test_missing_direction_in_a_driver_is_unsupported(self):
        self.assertRaisesRegex(
            ProtocolError, "query_unsupported", Driver().parse_query, {}, b""
        )
        # The shared capability rule applies before the driver is asked.
        with self.assertRaisesRegex(ProtocolError, "query_unsupported"):
            parse_query("chem-astm-v1", b"")
