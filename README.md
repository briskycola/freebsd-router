<a id="readme-top"></a>

<!-- PROJECT HEADER -->
<div align="center">
  <h1>FreeBSD Router Setup</h1>

  <p align="center">
    Turn a FreeBSD machine into a home router by answering a few questions.
    <br />
    <a href="#usage"><strong>Explore the docs »</strong></a>
    <br />
    <br />
    <a href="#screens">Screens</a>
    &middot;
    <a href="https://github.com/briskycola/freebsd-router/issues/new?labels=bug">Report Bug</a>
    &middot;
    <a href="https://github.com/briskycola/freebsd-router/issues/new?labels=enhancement">Request Feature</a>
  </p>
</div>

<!-- TABLE OF CONTENTS -->
## Table of Contents

1. [About The Project](#about-the-project)
   - [Features](#features)
   - [Screens](#screens)
   - [Built With](#built-with)
   - [Status](#status)
2. [Getting Started](#getting-started)
   - [Prerequisites](#prerequisites)
   - [Download](#download)
   - [Running](#running)
3. [Usage](#usage)
   - [Setup screens](#setup-screens)
   - [Command line options](#command-line-options)
   - [Settings files](#settings-files)
   - [Undoing the setup](#undoing-the-setup)
4. [What It Changes](#what-it-changes)
   - [System settings](#system-settings)
   - [dnsmasq](#dnsmasq)
   - [Firewall](#firewall)
5. [Troubleshooting](#troubleshooting)
6. [Project Structure](#project-structure)
7. [Contributing](#contributing)
8. [Acknowledgments](#acknowledgments)

<!-- ABOUT THE PROJECT -->
## About The Project

This program sets up an installed FreeBSD system as a router. It asks for your settings in screens
that look like the FreeBSD installer, shows everything it is about to do, makes a backup, and then
configures the network, the PF firewall, and dnsmasq for DNS and DHCP.

It follows the [FreeBSD Handbook](https://docs.freebsd.org/en/books/handbook/) and uses `sysrc`
instead of editing files by hand wherever it can. The code is commented for beginners, with links
to the matching parts of the Handbook.

### Features

- **WAN:** DHCP or a static address for IPv4, and SLAAC, DHCPv6, a static address or nothing for IPv6
- **Several LANs,** each with its own network, DHCP range and access rules
- **Bridged LANs** that join several ports into one network, like a switch
- **Private IPv6 addresses** for the LANs, with NAT for both IPv4 and IPv6
- **DNS** from Quad9, Cloudflare, Google, AdGuard, your ISP or your own list of servers
- **Firewall** that blocks everything by default and keeps LANs apart unless you allow it
- **Dry run** that shows every command and file without changing anything
- **Backups** before every change, restored automatically if a step fails
- **Settings files** to save a setup and use it again

<p align="right">(<a href="#readme-top">back to top</a>)</p>

### Screens

```
┌───────────────────┤LAN 1├───────────────────┐
│ Which ports belong to this LAN? Select with │
│ the space bar. Several ports are joined     │
│ with a bridge and work like a switch.       │
│ ┌─────────────────────────────────────────┐ │
│ │  [X] em1 00:11:22:33:44:51, active      │ │
│ │  [X] em2 00:11:22:33:44:52, no carrier  │ │
│ │  [ ] em3 00:11:22:33:44:53, no carrier  │ │
│ └─────────────────────────────────────────┘ │
├─────────────────────────────────────────────┤
│            [ Next ]     [ Back ]            │
└─────────────────────────────────────────────┘
```

```
┌────────────────┤Review├─────────────────┐
│ Hostname: router                        │
│ WAN: em0, IPv4 dhcp, IPv6 slaac         │
│ LAN 1: em1, em2, 192.168.10.1/24        │
│ DNS: Quad9                              │
│ ┌─────────────────────────────────────┐ │
│ │Apply   Set up this router now       │ │
│ │Details Show every command and file  │ │
│ │Save    Save these settings to a file│ │
│ └─────────────────────────────────────┘ │
├─────────────────────────────────────────┤
│          [ Next ]     [ Back ]          │
└─────────────────────────────────────────┘
```

<p align="right">(<a href="#readme-top">back to top</a>)</p>

### Built With

* [![FreeBSD][FreeBSD-badge]][FreeBSD-url]
* [![Python][Python-badge]][Python-url]

It also uses [PF](https://docs.freebsd.org/en/books/handbook/firewalls/#firewalls-pf) and
[bsddialog](https://man.freebsd.org/cgi/man.cgi?query=bsddialog), which are part of FreeBSD, and
[dnsmasq](https://thekelleys.org.uk/dnsmasq/doc.html), which it installs for you. It needs no Python
packages.

### Status

The program is new. This is what has been tried on a real FreeBSD 15.2 system so far:

| Tested | Not tested yet |
| --- | --- |
| Setup screens, backup and restore | Keeping several LANs apart |
| WAN with DHCP | Bridged LANs |
| One LAN with DHCP, DNS and internet access | Static WAN addresses and DHCPv6 |
| Loading the firewall rules | Internet access over IPv6 |

Everything in the second column has automated tests for the configuration it creates, but has not
been tried on a real network. Check it yourself before you rely on it, especially if you want to keep
a guest network separate.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- GETTING STARTED -->
## Getting Started

> [!WARNING]
> This program replaces the network, firewall and dnsmasq settings of the machine it runs on. It is
> meant for a fresh FreeBSD installation that will only be used as a router. Run it from the
> console and not over SSH, because the connection may not work afterwards.

### Prerequisites

- FreeBSD 14 or newer, already installed
- Two or more Ethernet ports. Wi-Fi is not supported.
- A working internet connection during the setup
- Root access
- Python 3.11 or newer

### Download

Run these commands as root:

```sh
pkg install git python3
git clone https://github.com/briskycola/freebsd-router.git
cd freebsd-router
```

### Running

```sh
python3 -m router_setup
```

This opens the [setup screens](#setup-screens). Nothing is changed until you confirm at the end.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- USAGE -->
## Usage

### Setup screens

The screens ask for everything in this order. Choose **Back** on any screen to return to the one
before it.

| Screen | What it sets |
| --- | --- |
| **Hostname** | The name of the router |
| **WAN port** | The port that is connected to the internet |
| **WAN IPv4** | Automatic (DHCP), or a static address from your ISP |
| **WAN IPv6** | Automatic (SLAAC or DHCPv6), a static address, or off |
| **LANs** | Your local networks. Each one has a name, ports, addresses, a DHCP range, and a choice of whether its devices may use SSH on the router and reach the other LANs. |
| **DNS** | The servers that dnsmasq forwards to |
| **Review** | Shows every command and file, saves the settings, or applies them |

Addresses are filled in for you, so for most networks you can press Enter to accept them.

Select ports and access rights with the space bar. SSH is off for every LAN until you turn it on.
Without it, you need a screen and keyboard to manage the router.

After applying, the program offers to reboot. The new settings take effect after the reboot.

### Command line options

| Option | What it does |
| --- | --- |
| *(none)* | Opens the setup screens |
| `--settings FILE` | Starts from the settings in a file. Works with the setup screens, `--dry-run` and `--apply`. |
| `--dry-run` | Shows every command and file without changing anything. It also works on other systems and does not need root. |
| `--apply` | Sets up the router from a settings file, after asking you to confirm |
| `--restore` | Puts back the files from before the last setup |
| `--list-ports` | Lists the network ports of this machine |

For example, to see what one of the included samples would do:

```sh
python3 -m router_setup --dry-run --settings sample_settings/basic.json
```

### Settings files

**Save** on the Review screen writes your settings to a JSON file, which you can also write yourself.
This is [`sample_settings/basic.json`](sample_settings/basic.json):

```json
{
  "hostname": "router",
  "wan": {
    "interface": "em0",
    "ipv4": { "mode": "dhcp" },
    "ipv6": { "mode": "slaac" }
  },
  "lans": [
    {
      "name": "Home",
      "ports": ["em1"],
      "ipv4": "192.168.10.1/24",
      "ipv6": "fd12:3456:789a::1/64",
      "dhcp": { "first": "192.168.10.100", "last": "192.168.10.200" },
      "allow_ssh": true
    }
  ],
  "dns": {
    "servers": ["9.9.9.9", "149.112.112.112", "2620:fe::fe", "2620:fe::9"]
  }
}
```

[`sample_settings/static_wan_bridged_lan.json`](sample_settings/static_wan_bridged_lan.json) shows a
static WAN, a bridged LAN and a second LAN. Mistakes in a file, such as a misspelled setting or
overlapping networks, are explained before anything is changed.

### Undoing the setup

Every setup first saves a backup in `/var/backups/router_setup/`. If a step fails, or you press
Ctrl+C, the backup is restored automatically. To go back later, run this from the console and reboot:

```sh
python3 -m router_setup --restore
```

This restores the files from before the last setup. Installed packages are kept.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- WHAT IT CHANGES -->
## What It Changes

| File | Purpose |
| --- | --- |
| `/etc/rc.conf` | Hostname, interfaces, bridges, routing and services |
| `/etc/resolvconf.conf` | Makes the router use its own dnsmasq |
| `/usr/local/etc/dnsmasq.conf` | DNS, DHCP and IPv6 announcements |
| `/etc/pf.conf` and `/etc/pf/` | Firewall rules |
| `/usr/local/etc/dhcp6c.conf` | DHCPv6 client, only if the WAN uses DHCPv6 |

It installs the `dnsmasq` package, and `dhcp6` if the WAN uses DHCPv6. The new dnsmasq and firewall
files are checked with `dnsmasq --test` and `pfctl -nf` before any existing file is replaced.

### System settings

These are set with `sysrc`, which keeps the rest of the file as it is. Settings that this program does
not know about, such as extra address aliases, are not removed.

### dnsmasq

dnsmasq answers all DNS queries from the LANs and forwards them to the servers you chose. It also
gives out IPv4 addresses, and announces the private IPv6 network so that devices can pick their own
address.

### Firewall

The rules are split into small files, with one for each network:

```
/etc/pf.conf                 Includes all other files in the right order
/etc/pf/
├── macros.conf              Names for interfaces, networks and services
├── options.conf             General behavior
├── normalization.conf       Cleaning up packets
├── translation.conf         NAT
├── antispoof.conf           Blocking forged addresses
└── filtering/
    ├── wan.conf             What may come in from the internet
    └── home.conf            What the LAN named Home may do
```

| From | To | Allowed |
| --- | --- | --- |
| Internet | Router and LANs | Only replies, and the messages that IPv6 needs to work |
| LAN | Internet | Everything |
| LAN | Router | DNS, DHCP if it is on, and SSH if you allow it |
| LAN | Other LANs | Nothing, unless you allow it |

Devices cannot ping the router, but they can ping addresses on the internet.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- TROUBLESHOOTING -->
## Troubleshooting

Run these on the router as root:

| Question | Command |
| --- | --- |
| Do the ports have the right addresses? | `ifconfig` |
| Does the router have a way to the internet? | `netstat -rn` |
| Is dnsmasq running? | `service dnsmasq status` |
| Does DNS work? | `drill freebsd.org @127.0.0.1` |
| Which firewall rules are active? | `pfctl -sr` |
| Which connections are open? | `pfctl -ss` |

If the network does not work at all, use [`--restore`](#undoing-the-setup) from the console.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- PROJECT STRUCTURE -->
## Project Structure

```
freebsd-router/
├── router_setup/
│   ├── __main__.py        Command line options
│   ├── tui.py             The setup screens
│   ├── dialog.py          Shows a single dialog box with bsddialog
│   ├── suggestions.py     Fills in addresses and names
│   ├── settings.py        The user's choices
│   ├── settings_file.py   Saves and loads settings as JSON
│   ├── validation.py      Finds mistakes in the settings
│   ├── dns_providers.py   Public DNS servers
│   ├── private_ipv6.py    Private IPv6 addresses
│   ├── rc_conf.py         Creates the sysrc commands
│   ├── dnsmasq.py         Creates dnsmasq.conf
│   ├── firewall.py        Creates the PF files
│   ├── dhcp6c.py          Creates dhcp6c.conf
│   ├── plan.py            Collects all changes in one plan
│   ├── apply.py           Carries out the plan
│   ├── backup.py          Backs up and restores files
│   └── system.py          Runs commands and finds network ports
├── sample_settings/       Example settings files
└── tests/                 Automated tests
```

The settings are turned into a plan, and the plan is either shown or carried out. That way, a dry run
always matches what really happens.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- CONTRIBUTING -->
## Contributing

Contributions and bug reports are welcome. Reports about anything in the "Not tested yet" column under
[Status](#status) are especially useful. Open an
[issue](https://github.com/briskycola/freebsd-router/issues), or submit a pull request with a focused
improvement:

1. Fork the project
2. Create a branch for your change (`git checkout -b fix/dhcp-range`)
3. Run the tests (`python3 -m unittest`). They work on any system and change nothing.
4. Commit your changes (`git commit -m "fix the suggested dhcp range"`)
5. Push the branch (`git push origin fix/dhcp-range`)
6. Open a pull request

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- ACKNOWLEDGMENTS -->
## Acknowledgments

* [FreeBSD Handbook](https://docs.freebsd.org/en/books/handbook/), which the setup follows
* [dnsmasq](https://thekelleys.org.uk/dnsmasq/doc.html), for DNS and DHCP
* [bsddialog](https://gitlab.com/alfix/bsddialog), for the setup screens
* [Best-README-Template](https://github.com/othneildrew/Best-README-Template)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- MARKDOWN LINKS & IMAGES -->
[FreeBSD-badge]: https://img.shields.io/badge/FreeBSD-AB2B28?style=for-the-badge&logo=freebsd&logoColor=white
[FreeBSD-url]: https://www.freebsd.org/
[Python-badge]: https://img.shields.io/badge/Python_3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white
[Python-url]: https://www.python.org/
