# proton-net-optimizer (`pno`)

[![CI](https://github.com/Dude-BTW/proton-net-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/Dude-BTW/proton-net-optimizer/actions/workflows/ci.yml)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

Arch Linux downloads are only as fast as the mirror you use, and Proton VPN is
only as fast as the server you pick. `pno` measures both: it ranks Proton VPN
servers by live load and keeps your Arch mirror list matched to the country your
VPN actually exits from. It measures, ranks and shows; **you** press Connect.

## Contents

- [What you get](#what-you-get)
- [Before you start](#before-you-start)
- [Quick start](#quick-start)
- [Everyday commands](#everyday-commands)
- [Servers](#servers)
- [Secure Core](#secure-core)
- [Connect and disconnect](#connect-and-disconnect)
- [Favorites](#favorites)
- [Auto connect at startup](#auto-connect-at-startup)
- [Mirrors](#mirrors)
- [Proton VPN settings](#proton-vpn-settings)
- [Logs](#logs)
- [Application settings](#application-settings)
- [Your data stays yours](#your-data-stays-yours)
- [Reliability and security](#reliability-and-security)
- [Known limitations](#known-limitations)
- [Development](#development)
- [License](#license)

## What you get

- **Ranked servers and Secure Core routes.** Every Proton VPN country, sorted
  by live load, with flags, search and a favorites-only filter. Secure Core
  routes are listed individually in the TUI and aggregated per exit country in
  the CLI.
- **Three ways in.** A full Textual TUI, a scriptable CLI and a tray icon. The
  TUI is single-instance and remembers the active tab, search, filters and
  selected rows across restarts.
- **Personal favorites.** A visual checklist and a validated text editor that
  stay in sync; entries are regular countries or exact Secure Core routes.
- **Mirrors that match your VPN.** The Arch `mirrorlist` follows the country
  your traffic exits from. A background daemon refreshes it on change and on a
  schedule; `pno mirrors` does it on demand, and pause/resume survives reboots.
- **Opt-in startup auto-connect.** One country or one exact Secure Core route,
  once per boot, only while disconnected. Off by default.
- **Proton VPN settings in one place.** Account, NetShield, kill switch, port
  forwarding, split tunneling, protocol, VPN Accelerator, Moderate NAT, IPv6,
  custom DNS, telemetry and crash reports.
- **You stay in control.** Connect and disconnect are always explicit; `pno`
  never switches the VPN on its own or closes the Proton GUI without consent.
  Writes are atomic, errors are typed and the event log is machine-readable.

## Before you start

- Arch Linux, KDE Plasma 6, Wayland (X11 should work too)
- `proton-vpn-gtk-app` (provides the Proton Python libraries and session cache)
- `protonvpn` CLI (package `proton-vpn-cli`)
- `networkmanager` + `nmcli`
- Python 3.11+ (the project runs in its own `.venv`)
- `pyside6` for the tray icon (already present on most Plasma installs)
- `sudo` for automatic mirrorlist writes
- A terminal emulator for the tray/menu entry (Kitty, Konsole, Alacritty,
  Foot, WezTerm and XTerm are auto-detected)

`pno doctor` checks all of these explicitly; the TUI, tray and daemon also run
a lightweight check at startup.

## Quick start

```bash
cd ~/projects/python/proton_net_optimizer
python3 -m venv .venv
.venv/bin/pip install -e ".[dev,tui]"

# One-time system integration:
#   - systemd user unit for the daemon
#   - autostart entry for the tray
#   - root-owned helper + /etc/sudoers.d/pno-mirror
.venv/bin/pno install
```

Besides the service and helper, this installs:

- `~/.local/share/applications/proton-net-optimizer.desktop` (KDE menu entry);
- `~/.local/share/icons/hicolor/scalable/apps/proton-net-optimizer.svg`.

`pno install` asks before touching sudo/systemd configuration. Use flags for a
non-interactive run:

```bash
pno install --yes                 # install everything
pno install --no-sudo             # skip automatic mirror writes
pno install --no-start            # do not start the daemon now
```

Uninstall (keeps config and logs by default):

```bash
pno uninstall          # remove unit, autostart and sudo helper
pno uninstall --purge  # also delete config and state/logs
```

`pno install` registers **Proton Net Optimizer** under Network/Utilities and
installs the vector icon. The entry runs `pno launch`, which opens the TUI in
the terminal configured by the `terminal` key, or auto-detects Kitty, Konsole,
Alacritty, Foot, WezTerm or XTerm when the key is empty.

## Everyday commands

| Command | What it does |
| --- | --- |
| `pno doctor` | environment diagnostics |
| `pno tui` | full interface in the current terminal |
| `pno launch` | full interface in the configured terminal |
| `pno servers --top 10` | all countries, least-loaded servers first |
| `pno servers --country UA,DE` | narrow the view |
| `pno servers --secure-core --routes` | every Secure Core route |
| `pno favorites list` | show personal favorites |
| `pno connect CH-US#3` | explicitly connect (you decide) |
| `pno disconnect` | disconnect now |
| `pno mirrors preview` | measure, show diff, write nothing |
| `pno mirrors refresh` | measure and apply |
| `pno autoconnect status` | setting and last attempt |
| `pno logs --level warning --since -2h` | recent warnings |

<details>
<summary>Full command reference</summary>

```bash
pno doctor                       # environment diagnostics
pno servers --top 10             # all countries, least-loaded servers first
pno servers --country UA,DE      # narrow the view
pno servers --secure-core        # aggregate Secure Core view
pno servers --secure-core --routes  # every Secure Core route
pno servers --favorites          # only countries/routes in your favorites
pno favorites list               # show personal favorites
pno favorites add UA CH-US#3      # validate and add entries
pno favorites set --file f.txt    # replace from one entry per line
pno favorites clear              # remove all favorites
pno vpn settings                 # show the settings Proton itself uses
pno vpn set netshield malware-ads-trackers
pno vpn set kill-switch standard
pno vpn set protocol smart       # or wireguard, openvpn-udp, ...
pno vpn killswitch status        # show leftover kill-switch connections
pno vpn killswitch clean         # remove them when no VPN is connected
pno vpn connections status       # show leftover Proton VPN profiles
pno vpn connections clean        # remove them when no VPN is connected
pno vpn set split-tunneling on --mode exclude --app /usr/bin/zoom
pno vpn set custom-dns on --dns 1.1.1.1,9.9.9.9
pno connect CH-US#3              # explicitly connect (you decide)
pno connect CH-US#3 --close-gui  # close a running Proton GUI, then connect
pno disconnect                   # disconnect now
pno autoconnect set UA           # least-loaded regular server at startup
pno autoconnect set CH-US#3      # exact Secure Core route at startup
pno autoconnect enable|disable
pno autoconnect status           # setting and last attempt
pno autoconnect once             # connect to the target now
pno autoconnect clear            # remove the target
pno mirrors status               # current target country and mirrorlist
pno mirrors preview              # measure, show diff, write nothing
pno mirrors refresh              # measure and apply
pno tui                          # full interface (current terminal)
pno launch                       # full interface in the configured terminal
pno tray                         # tray icon (autostarted by pno install)
pno daemon status|pause|resume|reload|shutdown
pno logs --level warning --since -2h
pno logs --prune                  # apply retention limits now
```

Every command that returns structured data also accepts `--json`.

</details>

## Servers

The **Servers** tab shows every country sorted by current load; open a country
to see its least-loaded servers. Search is case-insensitive; several words are
combined with AND. It matches country codes and names (EN/UK), load values,
server counts, server names and cities. **Favorites only** uses your personal
`~/.config/proton-net-optimizer/inventory.toml` (regular countries and exact
Secure Core routes) and hides everything outside it. Selecting a row never
connects by itself.

All recordings use fictional server, favorites and mirror data.

**Servers tab: search, favorites-only filter, ranking and connect.**

https://github.com/user-attachments/assets/5d214fba-5fd9-4f09-80e1-f2c14d4b57a0

<details>
<summary>Technical details: server loads, ranking and stale data</summary>

The Proton CLI does not expose loads, and the REST endpoint requires a session.
Instead, `pno` runs `pno/proton/fetch_helper.py` with **`/usr/bin/python3`**,
which already has the Proton libraries installed by `proton-vpn-gtk-app`. The
helper returns a compact JSON list of all logical servers (name, entry/exit
country, city, load, score, tier, feature bits). No credentials are read or
stored by this project.

Fallbacks, in order:

1. helper (fresh loads, same session/cache as the GUI);
2. `~/.cache/Proton/VPN/serverlist.json` (flagged stale when loads expired);
3. the last compact cache in `$XDG_STATE_HOME/proton-net-optimizer/servers.json`.

Ranking is `load` ascending, then Proton's `score`, then name. Nothing is
hard-coded.

</details>

## Secure Core

Secure Core sends traffic through an entry country and exits in another. The
TUI lists every route (entry → exit, load, score, city) and marks your favorite
ones; the CLI keeps one aggregate per exit country.

**Secure Core: routes with entry/exit countries, load and score.**

https://github.com/user-attachments/assets/e7787bd8-b952-48fb-8569-06bc75928303

<details>
<summary>Technical details: Secure Core routes</summary>

Favorites may list specific Secure Core logical servers, e.g. `CH-US#3` =
entry Switzerland, exit United States. The TUI lists all available routes
(entry → exit, load, score, city) and marks the selected ones. The CLI keeps
the aggregate per exit country: the percentage is the lowest load among
eligible routes for that country.

</details>

## Connect and disconnect

Connect and Disconnect are explicit buttons and commands. A line under the
status bar always shows the connected server, its current load, the
least-loaded server in the same country (with the difference) and the best
alternative in the same pool (regular servers or Secure Core). Loads update
with the daemon's server refresh, so the decision to switch is based on current
measurements rather than the moment of connecting.

Keys: `F5` refresh, `c` connect to the selected row, `d` disconnect,
`p` pause/resume, `Ctrl+Q` quit. The current selection is never applied
automatically.

**Status: connect, pause/resume and disconnect without losing the current server.**

https://github.com/user-attachments/assets/f3857fb4-3b31-4968-887f-5b7f2ea15650

**Dialogs: startup checks, Proton GUI consent and the split-tunneling app picker.**

https://github.com/user-attachments/assets/0b6769b8-e487-4073-80be-87d4cf7f3962

<details>
<summary>TUI in detail</summary>

| Tab | Contents |
| --- | --- |
| Servers | All countries (best load first) and the top-N least-loaded servers in each, with flags, search and a favorites filter |
| Secure Core | All Secure Core routes with entry/exit flags, load, score, city and a favorites marker; search and favorites filter |
| Favorites | Personal regular countries and Secure Core routes; visual checklist on the left, validated text editor on the right |
| Auto connect | One regular country or one exact Secure Core route with the same two synchronized editors, plus **Connect now**; saved settings apply on the next boot |
| Mirrors | Target country, last refresh, measured candidates, Preview / Refresh & apply, auto-refresh checkbox |
| Logs | Tail of the JSONL event stream plus editable retention limits |
| Proton VPN | Account, NetShield, kill switch, port forwarding, split tunneling, protocol, VPN Accelerator, Moderate NAT, IPv6, custom DNS, telemetry, crash reports; a warning and cleanup button appear when a temporary kill-switch connection or a leftover Proton VPN profile is left behind; GUI-only preferences are shown read-only |
| Application | Top-N, favorites-only best alternative, home country, terminal, language (EN/UK) |

The status area uses the Catppuccin Mocha palette: muted labels, a blue exit
country, and a traffic-light load (green below 40%, yellow 40–69%, red 70% and
above). The Current line is a full-width dark band with equal one-line gaps
above and below; its colours live in `pno/tui/theme.py`.

On startup the TUI checks the runtime components (Arch/pacman, NetworkManager,
the Proton CLI and data source, mirror helper, terminal). Missing required
components open a dialog with hints; optional problems are shown as a warning.
The same check runs in the tray and the daemon and is recorded in the event log.
When everything is present, the TUI shows a short confirmation instead of a
dialog.

The TUI is single-instance. Opening it again from the tray, the KDE menu or
`pno launch` focuses the existing terminal window (via kitty's control socket,
then `kdotool`, `wmctrl` or `xdotool`). It never opens a second window; if the
window cannot be raised, a desktop notification says the TUI is already
running.

Session state (active tab, both search queries, favorites checkboxes and the
selected country/server/Secure Core route) is stored in
`~/.local/state/proton-net-optimizer/tui.json` and restored on the next launch.
It is written atomically and debounced, and flushed on exit.

If the Proton VPN GUI is running while a VPN connection is active, connecting
from the TUI opens a dialog. **Yes** closes the GUI, disconnects, and connects
through pno; **No** leaves everything untouched.

NetworkManager does not record which frontend created a connection. pno
therefore treats “GUI process running **and** VPN connected” as GUI ownership.
Before connecting from the TUI it offers to close the GUI (SIGTERM, SIGKILL
only as a fallback after 10 s), disconnect the old session, wait for
NetworkManager, and connect to the chosen server. Nothing happens unless you
press **Yes**.

</details>

<details>
<summary>Technical details: stale state, errors and the action lock</summary>

A crash or suspend can leave Proton's daemon holding a logical connection while
NetworkManager has no tunnel. When NetworkManager reports no connection but
`protonvpn status` still shows one, `pno` disconnects that stale state before
connecting and records `vpn.stale-state.detected`, `.cleared` or `.clear-failed`
events; the success notification says when this happened. If the stale state
cannot be cleared, the connect attempt still runs and the warning stays in the
log.

Failed connect and disconnect attempts are written as `vpn.connect.failed` and
`vpn.disconnect.failed` with Proton's own error text, and the CLI, TUI and tray
show that detail instead of a generic message. Known Proton phrases (server
unreachable, connect timeout, expired authentication, a second concurrent
connection) also get a hint.

Every `protonvpn connect` / `protonvpn disconnect` invocation is also recorded
as a `vpn.command` event with its arguments, exit code, duration and both raw
output streams (capped at 4 KB each, with `stdout_truncated` / `stderr_truncated`
flags). The Eventlet/sentry warning is removed from the user-facing detail but
kept in the raw `stderr` field, and values that look like passwords or tokens
are masked. A failed attempt shows the same text in the log that the user sees
in a notification.

Proton's exit code is not trusted blindly: after a non-zero code, `pno` checks
NetworkManager for up to three seconds. If the requested state is actually
reached (connected to the chosen server, or disconnected), the action is
reported as success with `recovered: true` and the exit code is kept in
`vpn.connect.exit-nonzero` / `vpn.disconnect.exit-nonzero` for diagnostics.

Only one VPN action runs at a time. `pno` takes a non-blocking `flock` on
`$XDG_RUNTIME_DIR/proton-net-optimizer/vpn-action.lock`; a second CLI, tray or
TUI action fails with the typed `vpn_busy` error instead of racing Proton's
single-connection backend. In the TUI the Connect, Secure Connect and Disconnect
buttons stay disabled until the running action finishes.

</details>

## Favorites

The **Favorites** tab edits one personal set: regular countries and exact
Secure Core routes. A visual checklist on the left and a text editor on the
right lock each other until **Apply** saves and synchronizes both (or
**Revert** restores the last saved state). Unknown entries and forbidden
characters are rejected with line numbers. Edit the same set here or with
`pno favorites`.

**Favorites: synchronized checklist and validated text editor.**

https://github.com/user-attachments/assets/0862216d-e907-4554-8cd1-1623340e95fb

<details>
<summary>Technical details: favorites file and validation</summary>

Favorites are personal data in
`~/.config/proton-net-optimizer/inventory.toml`; the repository ships an empty
template and personal entries are never committed. Regular countries and exact
Secure Core routes are allowed. Text entries may be country codes,
English/Ukrainian country names, or Secure Core routes such as `CH-US#3`;
unknown entries and forbidden characters are rejected with line numbers.

**Favorites only** in the Application tab restricts the best-alternative pool
to your regular favorite countries (for regular servers) or exact favorite
Secure Core routes; the best-in-country comparison still uses every eligible
server.

</details>

## Auto connect at startup

Disabled by default and limited to one explicit target: a regular country
(least-loaded eligible server) or one exact Secure Core route. Choose it in the
**Auto connect** tab (the visual list accepts one entry; the text editor
accepts one non-empty line) or with `pno autoconnect set`. Saving the tab does
not connect. **Connect now** in the TUI and tray, and `pno autoconnect once`,
are explicit actions that skip the boot guard.

**Startup auto-connect: one target, saved once and explicitly connectable.**

https://github.com/user-attachments/assets/98fd1772-d3eb-475a-8637-2c2784fdd1a6

<details>
<summary>Technical details: startup auto-connect</summary>

When enabled, the daemon makes one auto-connect run per boot after login and
after `network-online.target` (install the user service with `pno install`):

- a country target resolves to the least-loaded eligible regular server of
  that country from the current snapshot;
- a Secure Core target must match the exact route and be eligible for the
  account tier;
- stale loads are logged as `autoconnect.stale-data`, then used; missing data
  skips the attempt;
- retries use backoff for at most two minutes, then the daemon gives up until
  the next boot or an explicit `pno autoconnect once`;
- the attempt is skipped when the VPN is already connected, when the Proton
  VPN GUI is running (pno never closes it here), when the target is missing
  from the data, or when server data is unavailable;
- `pno daemon pause` suppresses it;
- a manual Disconnect is never undone: the boot id of the explicit disconnect
  is stored in `state.json`, so neither the retry loop nor a daemon restart in
  the same boot reconnects.

`pno autoconnect once`, **Connect now** in the TUI and **Connect now** in the
tray are explicit actions. They use the same target and safety checks but skip
the boot guard. Every attempt is logged as `autoconnect.*` plus the normal
`vpn.connect.*` and `vpn.command` events.

</details>

## Mirrors

`pno` keeps `/etc/pacman.d/mirrorlist` matched to the country your VPN exits
from; when disconnected it uses `home_country`. **Preview** measures candidates
and shows a diff without writing anything; **Refresh & apply** writes the
result. The Mirrors tab has an auto-refresh checkbox, and the daemon also
refreshes on exit-country change and on a schedule.

**Mirrors: target from the VPN exit country, Preview and Refresh & apply.**

https://github.com/user-attachments/assets/f3549565-3155-481d-816c-feb05c61e34b

<details>
<summary>Technical details: how mirrors are chosen and applied</summary>

1. Download `https://archlinux.org/mirrors/status/json/` (cached for an hour).
2. Keep `active` http/https mirrors with `completion_pct >= 0.95`, recent
   `last_sync`, and `delay <= 24h`. `rsync://` entries are never written:
   pacman cannot use them. Among the eligible mirrors, drop those whose
   `last_sync` trails the freshest candidate by more than
   `mirror_max_sync_skew_hours`, so a mirror that is mid-sync cannot enter the
   list.
3. Candidate pool = mirrors in the target country + the globally best mirrors
   by Arch score.
4. Probe each candidate for real: a `Range` request for `core.db` from the
   current network, two attempts, short timeout.
5. Rank by measured latency (HTTPS preferred when within 15% of HTTP).
6. Write the top-N through the privileged helper, atomically, with a backup.
   If the resulting `Server =` lines are unchanged, the file is not touched.

The target country is the current VPN **exit** country. When disconnected, it
is `home_country` (default `UA`). Proton uses `UK` where Arch uses `GB`; the
mapping lives in `pno/data/countries.toml`.

`pno mirrors status`, `pno mirrors refresh`, `pno doctor` and the TUI also
report whether the local pacman sync databases were refreshed recently
(`pacman_db_max_age_hours`). A stale database makes pacman request package
versions that the mirrors have already deleted; every mirror then answers 404
and the mirror set looks broken. The age comes from the last
`synchronizing package lists` entry in `/var/log/pacman.log`: the mtime of
`/var/lib/pacman/sync/*.db` is the server's `Last-Modified`, so a repository
that has not changed upstream keeps an old mtime even after `pacman -Sy`.
Only when the log is unreadable does `pno` fall back to file mtimes and the
`pacman_db_max_skew_hours` spread check. `pno` only warns and points to
`sudo pacman -Syu`; it never runs pacman on its own.

</details>

## Proton VPN settings

The **Proton VPN** tab edits the same settings file as the Proton VPN GUI:
account, NetShield, kill switch, port forwarding, split tunneling, protocol,
VPN Accelerator, Moderate NAT, IPv6, custom DNS, telemetry and crash reports.
GUI-only preferences are shown read-only. A warning and a cleanup button appear
when a temporary kill-switch connection or a leftover Proton VPN profile is left
behind.

**Proton VPN tab: NetShield, kill switch, split tunneling, DNS, protocol and cleanup.**

https://github.com/user-attachments/assets/b3f03401-1d32-4c60-a032-4631b36dded1

<details>
<summary>Technical details: Proton VPN settings</summary>

`pno` edits the same file as the Proton VPN GUI and CLI:
`$XDG_CONFIG_HOME/Proton/VPN/settings.json`. Nothing is copied into this
repository, and no credential is stored or printed.

| pno command | Proton key |
| --- | --- |
| `pno vpn set netshield …` | `features.netshield` |
| `pno vpn set kill-switch …` | `killswitch` (through `protonvpn config set`) |
| `pno vpn set port-forwarding …` | `features.port_forwarding` |
| `pno vpn set split-tunneling …` | `features.split_tunneling.*` |
| `pno vpn set protocol …` | `protocol` |
| `pno vpn set vpn-accelerator …` | `features.vpn_accelerator` |
| `pno vpn set moderate-nat …` | `features.moderate_nat` |
| `pno vpn set ipv6 …` | `ipv6` |
| `pno vpn set custom-dns …` | `custom_dns.enabled`, `custom_dns.ip_list` |
| `pno vpn set telemetry …` | `telemetry` |
| `pno vpn set crash-reports …` | `anonymous_crash_reports` |

Rules that mirror Proton's own GUI:

- writes are refused while the Proton VPN GUI is running, because it caches
  settings in memory and could overwrite them;
- kill switch, protocol and split tunneling can only change while disconnected;
- NetShield and custom DNS are mutually exclusive: enabling one disables the
  other and reports a warning;
- split tunneling warns when the kill switch is on, when no application is
  selected, or when an application path does not exist;
- paid features are refused on a free plan when the plan is known;
- only the keys the user changes are written; unknown keys are preserved and a
  no-op change never touches the file;
- a malformed `settings.json` is reported and never overwritten.

Changes apply on the next connection; `pno` never reconnects on its own.
Kill switch changes go through `protonvpn config set` so the firewall state is
applied immediately. Advanced kill switch and the troubleshooting packet
capture remain GUI-only. The Proton GUI's own auto-connect, start-minimized and
pinned tray connections are shown read-only. pno has a separate, explicit
startup auto-connect described below; it is the only case where pno connects
without a click.

</details>

<details>
<summary>Cleanup: leftover kill switch and VPN profiles</summary>

### Leftover kill switch after sleep

Independently of the kill switch setting, Proton creates a temporary
`pvpn-killswitch-ipv6` NetworkManager profile while the VPN is connected to
prevent IPv6 leaks. A normal disconnect removes it, but suspend/resume or a
crash can leave it active with no VPN, so the dummy route blocks traffic. The
standard/advanced kill switch uses the same temporary `pvpn-killswitch` profile
and permanent `*-perm` profiles.

`pno` removes only the temporary profiles, and only while the VPN is
disconnected:

```bash
pno vpn killswitch status        # what is active and whether it is stale
pno vpn killswitch clean         # remove temporary leftover profiles
pno vpn killswitch clean --dry-run
pno vpn killswitch clean --force # also when the setting is standard/advanced
```

The daemon does this automatically after `killswitch_cleanup_delay` seconds of
a stable disconnected state when the kill switch setting is `off` and the
daemon is not paused. It never touches `*-perm` profiles, the Proton settings
file, or an active VPN. The TUI **Proton VPN** tab and the tray menu expose the
same cleanup as a button.

### Leftover Proton VPN profiles after a failed connection

Proton creates one temporary NetworkManager profile per connection attempt with
`save_to_disk=False`, so the profile lives in
`/run/NetworkManager/system-connections` and a clean disconnect removes it. A
lost network, a suspend/resume cycle or a crash can leave it behind: it then
stays in the desktop network menu until reboot and NetworkManager may even
autoconnect it.

`pno` removes only profiles Proton created at runtime, and only while the VPN is
disconnected:

```bash
pno vpn connections status        # leftover, active and persistent profiles
pno vpn connections clean         # remove the leftover runtime profiles
pno vpn connections clean --dry-run
```

Persistent Proton profiles in `/etc/NetworkManager/system-connections` are
reported but never touched, and an active or connecting VPN is always left
alone. The daemon does this automatically after `connection_cleanup_delay`
seconds of a stable disconnected state; the TUI **Proton VPN** tab and the tray
menu expose the same cleanup. The Proton settings and
`connection_persistence.json` are never modified.

</details>

## Logs

Every action is written as one JSON object per line. `pno logs` filters by
level, event, component and time; the Logs tab tails the stream and lets you
edit retention limits.

**Logs: JSONL stream with editable retention limits.**

https://github.com/user-attachments/assets/05312e32-dae7-42a7-ab42-e638704c3923

<details>
<summary>Technical details: log format and retention</summary>

One JSON object per line:

```json
{"schema":1,"ts":"2026-11-21T18:00:00.123Z","run_id":"20261121T180000Z-a1b2c3",
 "seq":42,"pid":1234,"level":"info","component":"mirrors",
 "event":"mirrors.apply.done","data":{"country":"UA","servers":5},
 "duration_ms":1530,"error":null}
```

```bash
pno logs --level warning --since -24h --json
pno logs --event 'mirrors.*' --summary
pno logs --component vpn --limit 50
```

In text mode `pno logs` prints the typed error code, message, detail and hint,
so a failed VPN command can be understood without opening Proton's own logs.
`vpn.command` events keep both raw output streams; `stdout_truncated` and
`stderr_truncated` mark a cut at 4 KB. Credential-looking values are masked.

Rotated at `log_max_bytes` into `logs/archive/`. Retention is enforced at
startup, after each rotation and on demand: the active file is never deleted,
only old archives. Writes, rotation and pruning share an `flock` so several pno
processes cannot delete live data. A torn last line (power loss) is ignored by
the reader. Limits can be changed in the TUI **Logs** tab or with
`pno logs --prune --keep-files N --max-age-days N`.

</details>

## Application settings

The **Application** tab edits the ranking depth (Top-N), the favorites-only best
alternative, the home country, the terminal and the language (English default,
Ukrainian selectable). `config.toml` is flat; unknown keys are ignored.

**Application settings: Top-N, home country, terminal and language.**

https://github.com/user-attachments/assets/443aa9de-daa1-4d30-9833-45e7511acf06

<details>
<summary>Configuration reference</summary>

| Key | Default | Meaning |
| --- | --- | --- |
| `top_n` | `10` | servers shown per country |
| `include_tor` | `false` | include Tor-only servers in suggestions |
| `best_from_favorites` | `false` | choose the “best regular / Secure Core” alternative from favorites only |
| `autoconnect_enabled` | `false` | connect automatically once per boot after login |
| `autoconnect_target` | `""` | one country code (`UA`) or exact Secure Core route (`CH-US#3`) |
| `home_country` | `"UA"` | mirror target when the VPN is off |
| `poll_interval` | `10` | VPN state poll, seconds |
| `loads_interval` | `60` | load refresh interval, seconds |
| `auto_clean_stale_killswitch` | `true` | remove transient kill-switch profiles after a VPN drop |
| `killswitch_cleanup_delay` | `10` | seconds disconnected before the daemon removes them |
| `auto_clean_stale_connections` | `true` | remove leftover Proton VPN profiles after a VPN drop |
| `connection_cleanup_delay` | `60` | seconds disconnected before the daemon removes them |
| `servers_max_age` | `120` | reuse cached loads younger than this |
| `auto_mirror` | `true` | enable scheduled/triggered mirror refresh |
| `auto_mirror_on_vpn_change` | `true` | refresh after the exit country changes |
| `mirror_debounce_seconds` | `15` | wait for the tunnel to settle |
| `mirror_interval_hours` | `12` | periodic refresh interval |
| `mirror_count` | `5` | mirrors written to the list |
| `mirror_global_candidates` | `20` | global candidates and per-country cap |
| `mirror_probe_timeout` | `5` | seconds per probe attempt |
| `mirror_probe_attempts` | `2` | probe attempts per mirror |
| `mirror_min_completion` | `0.95` | Arch completion threshold |
| `mirror_max_delay_hours` | `24` | maximum Arch sync delay |
| `mirror_max_age_hours` | `48` | maximum age of `last_sync` |
| `mirror_max_sync_skew_hours` | `6` | drop mirrors trailing the freshest `last_sync` by more |
| `pacman_db_max_age_hours` | `24` | warn when the last pacman sync is older |
| `pacman_db_max_skew_hours` | `6` | mtime fallback: warn when local repositories differ by more |
| `mirror_pacman_sync` | `false` | run `pacman -Sy` after applying |
| `mirrorlist_path` | `/etc/pacman.d/mirrorlist` | target file |
| `language` | `"en"` | `en` or `uk`; English is the default, changed only by the user |
| `terminal` | `""` | terminal used by “Open TUI”; empty means auto-detect |
| `log_level` | `"info"` | `debug`, `info`, `warning`, `error` |
| `log_max_bytes` | `20971520` | rotate the active log at this size |
| `log_keep_files` | `10` | keep the newest N archive files |
| `log_max_age_days` | `30` | delete archives older than N days (`0` = disabled) |

The Application tab edits the ranking depth, home country, terminal and
language; the keys above are what it writes.

</details>

## Your data stays yours

No credentials are stored by this project. Favorites, configuration, caches,
the TUI session and logs live under `~/.config` and `~/.local/state`; the
repository ships an empty favorites template. Proton's own `settings.json` and
`app-config.json` are read or written only on explicit request and never copied
into the repository.

<details>
<summary>Personal data and file locations</summary>

User-specific data never lives in the repository:

- favorites: `~/.config/proton-net-optimizer/inventory.toml`;
- configuration: `~/.config/proton-net-optimizer/config.toml`;
- TUI session state, server/mirror caches and logs:
  `~/.local/state/proton-net-optimizer/`;
- daemon socket: `$XDG_RUNTIME_DIR/proton-net-optimizer/`;
- VPN action lock (one connect/disconnect at a time):
  `$XDG_RUNTIME_DIR/proton-net-optimizer/vpn-action.lock`;
- Proton's own settings, read or written only on explicit request:
  `~/.config/Proton/VPN/settings.json` and `app-config.json`. These are
  Proton's files, never part of this repository, and split-tunneling paths or
  pinned servers are never logged.

The repository ships an empty favorites template and `.gitignore` covers the
common local paths. Back up the configuration directory if you want to keep
your favorites and settings.

| Path | Purpose |
| --- | --- |
| `~/.config/proton-net-optimizer/config.toml` | configuration |
| `~/.config/proton-net-optimizer/inventory.toml` | personal favorites (never committed) |
| `~/.local/state/proton-net-optimizer/state.json` | shared state |
| `~/.local/state/proton-net-optimizer/servers.json` | compact server cache |
| `~/.local/state/proton-net-optimizer/mirrors_status.json` | Arch status cache |
| `~/.local/state/proton-net-optimizer/mirror_history.jsonl` | applied plans |
| `~/.local/state/proton-net-optimizer/tui.json` | last TUI tab, search, filters and selection |
| `~/.local/state/proton-net-optimizer/logs/events.jsonl` | machine log |
| `~/.config/Proton/VPN/settings.json` | Proton VPN settings (owned by Proton; pno edits on request) |
| `~/.config/Proton/VPN/app-config.json` | Proton GUI preferences (read-only for pno) |
| `$XDG_RUNTIME_DIR/proton-net-optimizer/daemon.sock` | IPC socket (mode 0600) |
| `~/.local/share/applications/proton-net-optimizer.desktop` | KDE application-menu entry |
| `~/.local/share/icons/hicolor/scalable/apps/proton-net-optimizer.svg` | application icon |
| `/etc/pacman.d/mirrorlist` | generated mirrorlist |
| `/var/lib/pno/mirrorlist-*.bak` | previous mirrorlists (last 5) |

</details>

## Reliability and security

- Every state/cache write is `tmp + fsync + rename`; mirror apply adds a
  cross-process `flock`.
- All subprocess and HTTP calls have timeouts; retries use backoff at the
  daemon level.
- Offline: operations fail with a typed error, the UI shows data age/staleness;
  the daemon keeps running and retries.
- The daemon survives crashes (`Restart=on-failure`); pause state and schedule are
  persisted.
- The TUI holds an `flock` in `$XDG_RUNTIME_DIR` and serves a focus socket, so
  concurrent launches cannot create duplicate windows.
- The root helper `/usr/local/lib/pno/pno-mirror-apply` is root-owned,
  standard-library-only, and validates every line. The sudoers rule allows
  exactly the two argument vectors used by `pno` (`--pacman-sync` or not).
- No credentials are stored; authentication stays inside Proton's own app.

<details>
<summary>Technical details: background daemon</summary>

A systemd user service (`pno-daemon.service`):

- polls NetworkManager every 10 s for `ProtonVPN <server>` connection names;
- removes leftover temporary kill-switch profiles after the VPN has stayed
  disconnected for `killswitch_cleanup_delay` seconds;
- removes leftover Proton VPN connection profiles after the VPN has stayed
  disconnected for `connection_cleanup_delay` seconds;
- refreshes loads every 60 s while running;
- after an exit-country change (15 s debounce) and every ~12 h ±10% jitter,
  measures and applies a new mirrorlist;
- enforces a single concurrent mirror operation;
- persists pause state, schedule, VPN snapshot and last errors in
  `state.json`;
- keeps serving status over a Unix socket in `$XDG_RUNTIME_DIR`.

`pno daemon pause` stops only automatic work; manual commands still run.

</details>

<details>
<summary>Portability</summary>

- Only one user per machine should own automatic mirror updates, because the
  `mirrorlist` is system-wide. The user service, sudoers rule and backups are
  installed per user, but they all target the same system file.
- `home_country` defaults to `UA`; set it to your own country for the no-VPN
  case. Favorites are personal data in
  `~/.config/proton-net-optimizer/inventory.toml`; the repository template is
  empty. Never commit a user's favorites or runtime logs.
- The terminal is auto-detected when `terminal` is empty; set it explicitly if
  the tray/menu should use another emulator.
- Configuration and state stay in XDG directories; no credentials are stored
  by this project.

</details>

## Known limitations

- The Proton fetch helper depends on private modules of the installed
  `proton-vpn-gtk-app`; a future update may require adjusting
  `pno/proton/fetch_helper.py`. `pno doctor` reports the problem and the cache
  fallback keeps the UI useful.
- Loads are as fresh as the last Proton refresh; the UI shows their age.
- Arch mirror scores are a prior, not a verdict; the measured latency decides.
- `pno` writes `mirrorlist` only; it does not upgrade packages.
- Proton VPN settings written by `pno` apply on the next connection; `pno`
  never reconnects. Advanced kill switch, troubleshooting packet capture and
  auto-connect stay in the Proton VPN GUI.
- Stale kill-switch cleanup targets Proton's NetworkManager dummy profiles.
  The experimental nftables firewall kill-switch backend uses no such profiles
  and is left to Proton.
- Split tunneling is a Proton GUI feature; `pno` writes the same JSON keys, but
  Proton may change or reset that format between releases. It works only while
  the kill switch is off and requires a paid plan.

## Development

```bash
.venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/black --check .
.venv/bin/isort --check-only .
.venv/bin/mypy pno
```

Tests are fully offline: no network, no Proton, no pacman, no sudo. The same
suite, lint and type checks run in GitHub Actions on every push and pull
request (`.github/workflows/ci.yml`, Arch Linux container).

This project was built with an AI coding agent (OpenCode) working together
with the maintainer. The agent wrote code and tests, while the maintainer
reviewed changes, ran the checks and made the product decisions.

## License

This project is licensed under the **GNU General Public License v3.0 only**
(GPL-3.0-only). See [LICENSE](LICENSE).

Dependencies keep their own licenses: the Proton VPN Linux applications are
GPL-3.0, PySide6 is LGPL-3.0/GPL-3.0, and Textual is MIT. The Proton fetch
helper imports Proton's GPL-licensed libraries at runtime; GPL-3.0 keeps that
combination unambiguous.
