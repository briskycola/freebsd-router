"""Show what the setup would do without changing anything."""

import shlex

from router_setup.dnsmasq import DNSMASQ_FILE, build_dnsmasq_conf
from router_setup.rc_conf import build_sysrc_settings
from router_setup.settings import RouterSettings


def format_dry_run(settings: RouterSettings) -> str:
    """Return the commands to run and the files to write, ready to print."""
    lines = ["Dry run: nothing will be changed."]
    for title, group in build_sysrc_settings(settings).items():
        lines += ["", f"# {title}"]
        # shlex.join adds quotes where a shell needs them, so the commands can be
        # copied and run by hand.
        lines += [shlex.join(setting.command) for setting in group]
    lines += ["", f"# ----- File: {DNSMASQ_FILE} -----", build_dnsmasq_conf(settings)]
    return "\n".join(lines).rstrip()
