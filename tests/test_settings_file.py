import json
import tempfile
import unittest
from dataclasses import replace
from ipaddress import IPv4Address, IPv4Interface, IPv6Address, IPv6Interface
from pathlib import Path

from router_setup.settings import (
    DnsSettings,
    Ipv4Mode,
    Ipv6Mode,
    StaticIpv4,
    StaticIpv6,
    WanSettings,
)
from router_setup.settings_file import (
    SettingsFileError,
    load_settings,
    save_settings,
    settings_from_dict,
    settings_to_dict,
)
from router_setup.validation import validate_settings
from tests.examples import GUEST, ROUTER

SAMPLE_FOLDER = Path(__file__).parent.parent / "sample_settings"


class SettingsFileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "router.json"

    def test_saved_settings_load_unchanged(self):
        static_wan = WanSettings(
            interface="em0",
            ipv4_mode=Ipv4Mode.STATIC,
            ipv6_mode=Ipv6Mode.STATIC,
            ipv4_static=StaticIpv4(
                IPv4Interface("203.0.113.10/24"), IPv4Address("203.0.113.1")
            ),
            ipv6_static=StaticIpv6(
                IPv6Interface("2001:db8::10/64"), IPv6Address("fe80::1")
            ),
        )
        small_lan = replace(GUEST, ipv6=None, dhcp=None)
        for settings in (
            ROUTER,
            replace(ROUTER, wan=static_wan, lans=(small_lan,)),
            replace(ROUTER, dns=DnsSettings(use_isp=True)),
        ):
            with self.subTest(settings=settings):
                save_settings(settings, self.path)
                self.assertEqual(load_settings(self.path), settings)

    def test_samples_are_valid(self):
        samples = list(SAMPLE_FOLDER.glob("*.json"))
        self.assertTrue(samples)
        for sample in samples:
            with self.subTest(sample.name):
                self.assertEqual(validate_settings(load_settings(sample)), [])

    def test_missing_file(self):
        with self.assertRaisesRegex(SettingsFileError, "Cannot read"):
            load_settings(self.path)

    def test_bad_contents(self):
        good = json.dumps(settings_to_dict(ROUTER))
        cases = {
            "not valid JSON": "{",
            "must be a": "[]",
            "192.168.10.999": good.replace("192.168.10.100", "192.168.10.999"),
            "'magic' is not a valid": good.replace('"slaac"', '"magic"'),
        }
        for expected_text, contents in cases.items():
            with self.subTest(expected_text):
                self.path.write_text(contents, encoding="utf-8")
                with self.assertRaisesRegex(SettingsFileError, expected_text):
                    load_settings(self.path)


class SettingsFromDictTests(unittest.TestCase):
    def setUp(self):
        self.data = settings_to_dict(ROUTER)

    def assert_error(self, expected_text):
        with self.assertRaisesRegex(SettingsFileError, expected_text):
            settings_from_dict(self.data)

    def test_missing_setting(self):
        del self.data["hostname"]
        self.assert_error("hostname is missing")

    def test_unknown_setting(self):
        self.data["lans"][0]["allow_shh"] = True
        self.assert_error("LAN 1: unknown setting allow_shh")

    def test_wrong_types(self):
        self.data["lans"][1]["allow_ssh"] = "false"
        self.assert_error("LAN 2: allow_ssh has the wrong type")

    def test_lists_must_contain_text(self):
        self.data["dns"]["servers"] = [9]
        self.assert_error("servers must only contain text")


if __name__ == "__main__":
    unittest.main()
