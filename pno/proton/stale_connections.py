"""Inspect and remove leftover Proton VPN connection profiles.

Proton VPN creates one NetworkManager VPN profile per connection attempt with
``save_to_disk=False``, so the profile lives in
``/run/NetworkManager/system-connections`` and a clean disconnect removes it.
A lost network, a suspend/resume cycle or a crash can leave it behind; it then
stays in the desktop network menu until reboot and NetworkManager may even
autoconnect it.

Only profiles Proton created at runtime are removed. Persistent profiles in
``/etc/NetworkManager/system-connections`` are reported but never touched, and
an active or connecting VPN is always left alone. No Proton setting is
written and pno never connects or disconnects.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from pno import events, paths
from pno.errors import ConnectionCleanupError
from pno.proc import CommandResult, run
from pno.proton.connection import vpn_action_lock
from pno.proton.nm import Runner as NmRunner
from pno.proton.nm import connection_rows, device_rows
from pno.proton.status import VpnStatus, read_vpn_status
from pno.state import exclusive_lock

Runner = Callable[..., CommandResult]
StatusReader = Callable[[], VpnStatus]

# Proton names every VPN profile ``ProtonVPN <server name>``.
_PROFILE_RE = re.compile(r"^ProtonVPN \S")
# Proton adds profiles with ``save_to_disk=False``; anything else was created
# by the user (or an old Proton release) and must survive a cleanup.
_RUNTIME_DIR = "/run/NetworkManager/system-connections/"
_VPN_DEVICE_TYPES = {"tun", "wireguard", "vpn"}


@dataclass(frozen=True)
class ProtonProfile:
    name: str
    uuid: str = ""
    filename: str = ""
    active: bool = False
    timestamp: int = 0

    @property
    def runtime(self) -> bool:
        """True for a profile Proton created in memory for one connection."""
        return self.filename.startswith(_RUNTIME_DIR)

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "uuid": self.uuid,
            "filename": self.filename,
            "active": self.active,
            "timestamp": self.timestamp,
            "runtime": self.runtime,
        }


@dataclass(frozen=True)
class StaleConnectionsReport:
    vpn_connected: bool
    vpn_connecting: bool = False
    active: tuple[ProtonProfile, ...] = ()
    leftover: tuple[ProtonProfile, ...] = ()
    persistent: tuple[ProtonProfile, ...] = ()

    @property
    def stale(self) -> bool:
        """True when runtime profiles were left behind by a dead connection."""
        return (
            not self.vpn_connected and not self.vpn_connecting and bool(self.leftover)
        )

    @property
    def reason(self) -> str:
        if self.vpn_connected:
            return "vpn-connected"
        if self.vpn_connecting:
            return "vpn-connecting"
        if not self.leftover:
            return "nothing-to-do"
        return "clean"

    def to_dict(self) -> dict[str, object]:
        return {
            "vpn_connected": self.vpn_connected,
            "vpn_connecting": self.vpn_connecting,
            "active": [item.to_dict() for item in self.active],
            "leftover": [item.name for item in self.leftover],
            "persistent": [item.name for item in self.persistent],
            "stale": self.stale,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class ConnectionCleanupResult:
    changed: bool
    dry_run: bool
    removed: tuple[str, ...]
    reason: str
    report: StaleConnectionsReport

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": True,
            "changed": self.changed,
            "dry_run": self.dry_run,
            "removed": list(self.removed),
            "reason": self.reason,
            "connections": self.report.to_dict(),
        }


def _default_runner(args, *, timeout: float = 10.0) -> CommandResult:
    return run(
        args,
        timeout=timeout,
        error_factory=ConnectionCleanupError,
        error_detail="nmcli connection inspection",
    )


def _int(value: str) -> int:
    try:
        return int(value.strip() or "0")
    except ValueError:
        return 0


def _profiles(runner: NmRunner) -> tuple[ProtonProfile, ...]:
    rows = connection_rows(
        runner,
        ("NAME", "UUID", "TYPE", "FILENAME", "ACTIVE", "TIMESTAMP"),
        error_factory=ConnectionCleanupError,
        message="cannot list NetworkManager connections",
    )
    profiles: list[ProtonProfile] = []
    for row in rows:
        name = row.get("NAME", "")
        if not name or not _PROFILE_RE.match(name):
            continue
        if row.get("TYPE", "").lower() != "vpn":
            continue
        profiles.append(
            ProtonProfile(
                name=name,
                uuid=row.get("UUID", ""),
                filename=row.get("FILENAME", ""),
                active=row.get("ACTIVE", "").lower() == "yes",
                timestamp=_int(row.get("TIMESTAMP", "")),
            )
        )
    return tuple(profiles)


def _vpn_connecting(runner: NmRunner) -> bool:
    rows = device_rows(
        runner,
        error_factory=ConnectionCleanupError,
        message="cannot list NetworkManager devices",
    )
    for row in rows:
        if row.get("TYPE", "").lower() not in _VPN_DEVICE_TYPES:
            continue
        if "connecting" in row.get("STATE", "").lower():
            return True
    return False


def inspect_stale_connections(
    status: VpnStatus | None = None,
    *,
    runner: Runner | None = None,
) -> StaleConnectionsReport:
    """Return the Proton VPN profiles and whether some are leftovers."""
    current = status if status is not None else read_vpn_status()
    active_runner = runner or _default_runner
    profiles = _profiles(active_runner)
    active = tuple(item for item in profiles if item.active)
    leftover = tuple(item for item in profiles if not item.active and item.runtime)
    persistent = tuple(
        item for item in profiles if not item.active and not item.runtime
    )
    return StaleConnectionsReport(
        vpn_connected=current.connected,
        vpn_connecting=_vpn_connecting(active_runner),
        active=active,
        leftover=leftover,
        persistent=persistent,
    )


def cleanup_stale_connections(
    *,
    dry_run: bool = False,
    runner: Runner | None = None,
    status_reader: StatusReader | None = None,
) -> ConnectionCleanupResult:
    """Remove leftover runtime Proton profiles while the VPN is disconnected."""
    active_runner = runner or _default_runner
    read_status = status_reader or read_vpn_status
    lock_path = paths.state_dir() / "connections-cleanup.lock"

    try:
        # Never race a connect/disconnect started by another pno process.
        with vpn_action_lock():
            with exclusive_lock(lock_path):
                return _cleanup_locked(
                    dry_run=dry_run,
                    runner=active_runner,
                    read_status=read_status,
                )
    except OSError as exc:
        raise ConnectionCleanupError(
            "cannot lock the connection cleanup",
            detail=str(exc),
            hint="Check the permissions of the pno state directory.",
        ) from exc


def _cleanup_locked(
    *,
    dry_run: bool,
    runner: Runner,
    read_status: StatusReader,
) -> ConnectionCleanupResult:
    # Re-read the live state under the lock so a connection started while the
    # caller was waiting is not mistaken for a leftover profile.
    report = inspect_stale_connections(status=read_status(), runner=runner)
    if report.reason != "clean":
        return ConnectionCleanupResult(
            changed=False,
            dry_run=dry_run,
            removed=(),
            reason=report.reason,
            report=report,
        )

    if dry_run:
        return ConnectionCleanupResult(
            changed=True,
            dry_run=True,
            removed=(),
            reason="dry-run",
            report=report,
        )

    removed: list[str] = []
    for profile in report.leftover:
        target = profile.uuid or profile.name
        result = runner(["nmcli", "connection", "delete", target], timeout=15.0)
        if not result.ok:
            raise ConnectionCleanupError(
                f"cannot remove leftover Proton VPN profile: {profile.name}",
                detail=(result.stderr or result.stdout).strip()[-500:]
                or f"exit code {result.returncode}",
                hint=(
                    "The connection may belong to another user. "
                    "Run 'pno vpn connections status' to inspect it."
                ),
            )
        removed.append(profile.name)

    remaining_report = inspect_stale_connections(
        status=read_status(),
        runner=runner,
    )
    remaining = sorted(set(removed) & {item.name for item in remaining_report.leftover})
    if remaining:
        raise ConnectionCleanupError(
            "the leftover Proton VPN profiles are still present",
            detail=", ".join(remaining),
            hint="Try removing them once in the NetworkManager applet.",
        )

    events.emit(
        "info",
        "vpn",
        "vpn.connections.cleaned",
        {
            "removed": removed,
            "reason": "cleaned" if removed else "nothing-to-do",
        },
    )
    return ConnectionCleanupResult(
        changed=bool(removed),
        dry_run=False,
        removed=tuple(removed),
        reason="cleaned" if removed else "nothing-to-do",
        report=remaining_report,
    )
