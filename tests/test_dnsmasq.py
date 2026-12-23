import shutil
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from router_setup.dnsmasq import build_dnsmasq_conf
from router_setup.settings import DnsSettings, Ipv6Mode, WanSettings
from tests.examples import GUEST, HOME, ROUTER

ISP_DNS_ROUTER = replace(ROUTER, dns=DnsSettings(use_isp=True))
NO_IPV6_INTERNET_ROUTER = replace(
    ROUTER, wan=WanSettings("em0", ipv6_mode=Ipv6Mode.OFF)
)
PLAIN_ROUTER = replace(ROUTER, lans=(replace(HOME, ipv6=None, dhcp=None),))


def options(settings):
    """Return the lines of dnsmasq.conf without comments and blank lines."""
    lines = build_dnsmasq_conf(settings).splitlines()
    return [line for line in lines if line and not line.startswith("#")]


class DnsmasqTests(unittest.TestCase):
    def test_example_router(self):
        self.assertEqual(
            options(ROUTER),
            [
                "domain-needed",
                "bogus-priv",
                "no-resolv",
                "server=9.9.9.9",
                "server=149.112.112.112",
                "server=2620:fe::fe",
                "server=2620:fe::9",
                "dhcp-authoritative",
                "enable-ra",
                "dhcp-option=option6:dns-server,[fd00::]",
                "interface=em1",
                "dhcp-range=192.168.10.100,192.168.10.200,255.255.255.0,12h",
                "dhcp-range=fd12:3456:789a::,ra-only,64",
                "interface=bridge0",
                "dhcp-range=192.168.20.100,192.168.20.200,255.255.255.0,12h",
                "dhcp-range=fd12:3456:789a:1::,ra-only,64",
            ],
        )

    def test_isp_dns(self):
        lines = options(ISP_DNS_ROUTER)
        self.assertIn("resolv-file=/var/run/dnsmasq-resolv.conf", lines)
        self.assertNotIn("no-resolv", lines)

    def test_dhcp_and_ipv6_can_be_left_out(self):
        text = "\n".join(options(PLAIN_ROUTER))
        self.assertIn("interface=em1", text)
        for option in ("dhcp", "enable-ra"):
            with self.subTest(option):
                self.assertNotIn(option, text)

    def test_no_ipv6_route_without_ipv6_internet(self):
        lines = options(NO_IPV6_INTERNET_ROUTER)
        self.assertIn("ra-param=em1,0,0", lines)
        self.assertIn("ra-param=bridge0,0,0", lines)

        # A LAN without IPv6 does not send any announcements.
        lans = (HOME, replace(GUEST, ipv6=None))
        lines = options(replace(NO_IPV6_INTERNET_ROUTER, lans=lans))
        self.assertNotIn("ra-param=bridge0,0,0", lines)

    @unittest.skipUnless(shutil.which("dnsmasq"), "dnsmasq is not installed")
    def test_dnsmasq_accepts_the_file(self):
        for settings in (
            ROUTER,
            ISP_DNS_ROUTER,
            NO_IPV6_INTERNET_ROUTER,
            PLAIN_ROUTER,
        ):
            with (
                self.subTest(settings=settings),
                tempfile.TemporaryDirectory() as folder,
            ):
                path = Path(folder) / "dnsmasq.conf"
                path.write_text(build_dnsmasq_conf(settings), encoding="utf-8")
                result = subprocess.run(
                    ["dnsmasq", "--test", f"--conf-file={path}"],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
