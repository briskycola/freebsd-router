import unittest
from dataclasses import replace

from router_setup.firewall import build_pf_files
from router_setup.settings import Ipv6Mode, WanSettings
from tests.examples import GUEST, HOME, ROUTER


def lines_of(path, settings):
    """Return the lines of one PF file without comments and blank lines."""
    lines = build_pf_files(settings)[path].splitlines()
    return [line for line in lines if line and not line.startswith("#")]


class LayoutTests(unittest.TestCase):
    def test_main_file_includes_all_others_in_order(self):
        self.assertEqual(
            lines_of("/etc/pf.conf", ROUTER),
            [
                'include "/etc/pf/macros.conf"',
                'include "/etc/pf/options.conf"',
                'include "/etc/pf/normalization.conf"',
                'include "/etc/pf/translation.conf"',
                'include "/etc/pf/antispoof.conf"',
                "block all",
                'include "/etc/pf/filtering/home.conf"',
                'include "/etc/pf/filtering/guest.conf"',
                'include "/etc/pf/filtering/wan.conf"',
                "pass out all keep state",
            ],
        )

    def test_every_included_file_exists(self):
        files = build_pf_files(ROUTER)
        included = {
            line.split('"')[1]
            for line in files["/etc/pf.conf"].splitlines()
            if line.startswith("include")
        }
        self.assertEqual(included, set(files) - {"/etc/pf.conf"})

    def test_every_used_macro_is_defined(self):
        wan = WanSettings("em0", ipv6_mode=Ipv6Mode.OFF)
        for settings in (
            ROUTER,
            replace(ROUTER, wan=wan),
            replace(ROUTER, lans=(HOME, replace(GUEST, ipv6=None, dhcp=None))),
        ):
            with self.subTest(settings=settings):
                files = build_pf_files(settings)
                macros = lines_of("/etc/pf/macros.conf", settings)
                defined = {line.split(" = ")[0] for line in macros}
                used = {
                    word.strip("$():0")
                    for text in files.values()
                    for word in text.split()
                    if "$" in word
                }
                self.assertEqual(used, defined)


class SharedFileTests(unittest.TestCase):
    def test_macros(self):
        icmp6 = "unreach toobig timex paramprob neighbrsol neighbradv"
        self.assertEqual(
            lines_of("/etc/pf/macros.conf", ROUTER),
            [
                'wan_if = "em0"',
                'home_if = "em1"',
                'guest_if = "bridge0"',
                'home_ip_subnet = "192.168.10.0/24"',
                'home_ip6_subnet = "fd12:3456:789a::/64"',
                'guest_ip_subnet = "192.168.20.0/24"',
                'guest_ip6_subnet = "fd12:3456:789a:1::/64"',
                'tcp_services_home = "{ 22 53 }"',
                'udp_services_home = "{ 53 67 }"',
                'tcp_services_guest = "{ 53 }"',
                'udp_services_guest = "{ 53 67 }"',
                f'icmp6_types_wan = "{{ {icmp6} routeradv }}"',
                f'icmp6_types_home = "{{ {icmp6} routersol }}"',
                f'icmp6_types_guest = "{{ {icmp6} routersol }}"',
            ],
        )

    def test_translation(self):
        self.assertEqual(
            lines_of("/etc/pf/translation.conf", ROUTER),
            [
                "nat on $wan_if inet from $home_ip_subnet to any -> ($wan_if:0)",
                "nat on $wan_if inet6 from $home_ip6_subnet to any -> ($wan_if:0)",
                "nat on $wan_if inet from $guest_ip_subnet to any -> ($wan_if:0)",
                "nat on $wan_if inet6 from $guest_ip6_subnet to any -> ($wan_if:0)",
            ],
        )

    def test_options_normalization_and_antispoof(self):
        cases = {
            "options": ["set skip on lo0", "set block-policy drop"],
            "normalization": ["scrub in all"],
            "antispoof": [
                "antispoof for $wan_if",
                "antispoof for $home_if",
                "antispoof for $guest_if",
            ],
        }
        for name, expected in cases.items():
            with self.subTest(name):
                self.assertEqual(lines_of(f"/etc/pf/{name}.conf", ROUTER), expected)


class WanFilteringTests(unittest.TestCase):
    def rules(self, ipv6_mode):
        wan = WanSettings("em0", ipv6_mode=ipv6_mode)
        return lines_of("/etc/pf/filtering/wan.conf", replace(ROUTER, wan=wan))

    def test_only_what_ipv6_needs_is_allowed_in(self):
        icmp6 = (
            "pass in on $wan_if inet6 proto icmp6 "
            "icmp6-type $icmp6_types_wan keep state"
        )
        dhcpv6 = (
            "pass in on $wan_if inet6 proto udp "
            "from fe80::/10 to fe80::/10 port 546 keep state"
        )
        self.assertEqual(self.rules(Ipv6Mode.OFF), [])
        self.assertEqual(self.rules(Ipv6Mode.SLAAC), [icmp6])
        self.assertEqual(self.rules(Ipv6Mode.STATIC), [icmp6])
        self.assertEqual(self.rules(Ipv6Mode.DHCPV6), [icmp6, dhcpv6])


class LanFilteringTests(unittest.TestCase):
    def rules(self, name, *lans):
        settings = replace(ROUTER, lans=lans or ROUTER.lans)
        return lines_of(f"/etc/pf/filtering/{name}.conf", settings)

    def test_all_rules_of_a_lan(self):
        on = "quick on $home_if"
        ipv4 = "from $home_ip_subnet to"
        ipv6 = "from $home_ip6_subnet to"
        self.assertEqual(
            self.rules("home"),
            [
                f"pass in {on} inet6 proto icmp6 "
                "icmp6-type $icmp6_types_home keep state",
                f"pass in {on} inet proto tcp {ipv4} (self) "
                "port $tcp_services_home keep state",
                f"pass in {on} inet6 proto tcp {ipv6} (self) "
                "port $tcp_services_home keep state",
                f"pass in {on} inet proto udp {ipv4} (self) "
                "port $udp_services_home keep state",
                f"pass in {on} inet6 proto udp {ipv6} (self) "
                "port $udp_services_home keep state",
                f"block in {on} inet {ipv4} (self)",
                f"block in {on} inet6 {ipv6} (self)",
                f"block in {on} inet {ipv4} $guest_ip_subnet",
                f"block in {on} inet6 {ipv6} $guest_ip6_subnet",
                f"pass in on $home_if inet {ipv4} any keep state",
                f"pass in on $home_if inet6 {ipv6} any keep state",
                "pass in on $home_if inet proto udp "
                "from any port 68 to 255.255.255.255 port 67 keep state",
            ],
        )

    def test_lan_can_be_allowed_to_reach_the_others(self):
        home = replace(HOME, allow_other_lans=True)
        self.assertNotIn("$guest", "\n".join(self.rules("home", home, GUEST)))
        # The permission only works in one direction.
        self.assertIn("$home_ip_subnet", "\n".join(self.rules("guest", home, GUEST)))

    def test_single_lan_has_no_isolation_rules(self):
        blocks = [rule for rule in self.rules("home", HOME) if "block" in rule]
        self.assertEqual(len(blocks), 2)
        for rule in blocks:
            self.assertTrue(rule.endswith("to (self)"))

    def test_unused_features_add_no_rules(self):
        text = "\n".join(self.rules("home", replace(HOME, ipv6=None, dhcp=None)))
        self.assertNotIn("inet6", text)
        self.assertNotIn("port 67", text)


if __name__ == "__main__":
    unittest.main()
