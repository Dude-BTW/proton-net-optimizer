from __future__ import annotations

import pytest

from pno.errors import ConnectionCleanupError
from pno.proc import CommandResult
from pno.proton.stale_connections import (
    cleanup_stale_connections,
    inspect_stale_connections,
)
from pno.proton.status import VpnStatus

RUNTIME = "/run/NetworkManager/system-connections/"
PERSISTENT = "/etc/NetworkManager/system-connections/"


def command_result(
    args: list[str],
    *,
    stdout: str = "",
    stderr: str = "",
    returncode: int = 0,
) -> CommandResult:
    return CommandResult(
        args=tuple(args),
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
        duration_ms=0,
    )


def profile(
    name: str,
    uuid: str,
    filename: str,
    *,
    active: str = "no",
    timestamp: int = 0,
    kind: str = "vpn",
) -> dict[str, str]:
    return {
        "NAME": name,
        "UUID": uuid,
        "TYPE": kind,
        "FILENAME": filename,
        "ACTIVE": active,
        "TIMESTAMP": str(timestamp),
    }


class FakeNmcli:
    def __init__(
        self,
        connections: list[dict[str, str]] | None = None,
        devices: list[dict[str, str]] | None = None,
    ):
        self.connections = list(connections or [])
        self.devices = list(devices or [])
        self.calls: list[list[str]] = []
        self.delete_failures: set[str] = set()
        self.ignore_deletes = False

    def __call__(self, args, *, timeout: float = 10.0) -> CommandResult:
        self.calls.append(list(args))
        if args[:3] == ["nmcli", "-t", "-f"]:
            fields = args[3].split(",")
            if args[4:6] == ["connection", "show"]:
                rows = [
                    ":".join(item.get(field, "") for field in fields)
                    for item in self.connections
                    if "--active" not in args or item.get("ACTIVE") == "yes"
                ]
            elif args[4] == "device":
                rows = [
                    ":".join(item.get(field, "") for field in fields)
                    for item in self.devices
                ]
            else:
                raise AssertionError(f"unexpected command: {args}")
            return command_result(args, stdout="\n".join(rows) + ("\n" if rows else ""))
        if args[:3] == ["nmcli", "connection", "delete"]:
            target = args[3]
            if target in self.delete_failures:
                return command_result(args, stderr="not permitted", returncode=1)
            if not self.ignore_deletes:
                self.connections = [
                    item
                    for item in self.connections
                    if item["UUID"] != target and item["NAME"] != target
                ]
            return command_result(args, stdout=f"Connection '{target}' deleted\n")
        raise AssertionError(f"unexpected command: {args}")

    def delete_calls(self) -> list[str]:
        return [
            call[3]
            for call in self.calls
            if call[:3] == ["nmcli", "connection", "delete"]
        ]


def report_status(connected: bool = False) -> VpnStatus:
    return VpnStatus(connected=connected, source="test", checked_at=1.0)


def leftover_runner() -> FakeNmcli:
    return FakeNmcli(
        connections=[
            profile(
                "ProtonVPN CH#272",
                "uuid-1",
                f"{RUNTIME}ProtonVPN CH#272.nmconnection",
                timestamp=1795952753,
            ),
            profile(
                "ProtonVPN CH-US#3",
                "uuid-2",
                f"{PERSISTENT}ProtonVPN CH-US#3.nmconnection",
                timestamp=1,
            ),
        ]
    )


def test_inspect_classifies_runtime_persistent_and_active_profiles():
    runner = FakeNmcli(
        connections=[
            profile(
                "ProtonVPN CH#272",
                "uuid-1",
                f"{RUNTIME}ProtonVPN CH#272.nmconnection",
                timestamp=1795952753,
            ),
            profile(
                "ProtonVPN CH-US#3",
                "uuid-2",
                f"{PERSISTENT}ProtonVPN CH-US#3.nmconnection",
                timestamp=1,
            ),
            profile(
                "ProtonVPN DE#1",
                "uuid-3",
                f"{RUNTIME}ProtonVPN DE#1.nmconnection",
                active="yes",
                timestamp=2,
            ),
            profile(
                "251",
                "uuid-4",
                f"{PERSISTENT}251.nmconnection",
                kind="802-11-wireless",
            ),
        ]
    )

    report = inspect_stale_connections(report_status(), runner=runner)

    assert [item.name for item in report.leftover] == ["ProtonVPN CH#272"]
    assert [item.name for item in report.persistent] == ["ProtonVPN CH-US#3"]
    assert [item.name for item in report.active] == ["ProtonVPN DE#1"]
    assert report.stale is True
    assert report.reason == "clean"


def test_inspect_ignores_unrelated_vpn_profiles():
    runner = FakeNmcli(
        connections=[
            profile(
                "Work VPN",
                "uuid-1",
                f"{RUNTIME}Work VPN.nmconnection",
            )
        ]
    )
    report = inspect_stale_connections(report_status(), runner=runner)
    assert report.leftover == ()
    assert report.persistent == ()
    assert report.stale is False
    assert report.reason == "nothing-to-do"


def test_cleanup_skips_when_vpn_is_connected():
    runner = leftover_runner()
    result = cleanup_stale_connections(
        runner=runner,  # type: ignore[arg-type]
        status_reader=lambda: report_status(connected=True),
    )
    assert result.changed is False
    assert result.reason == "vpn-connected"
    assert runner.delete_calls() == []


def test_cleanup_skips_while_a_vpn_device_is_connecting():
    runner = leftover_runner()
    runner.devices = [
        {"DEVICE": "proton0", "TYPE": "tun", "STATE": "connecting (prepare)"}
    ]
    result = cleanup_stale_connections(
        runner=runner,  # type: ignore[arg-type]
        status_reader=report_status,
    )
    assert result.changed is False
    assert result.reason == "vpn-connecting"
    assert runner.delete_calls() == []


def test_cleanup_ignores_a_connecting_wifi_device():
    runner = leftover_runner()
    runner.devices = [
        {"DEVICE": "wlan0", "TYPE": "wifi", "STATE": "connecting (prepare)"}
    ]
    result = cleanup_stale_connections(
        runner=runner,  # type: ignore[arg-type]
        status_reader=report_status,
    )
    assert result.removed == ("ProtonVPN CH#272",)
    assert runner.delete_calls() == ["uuid-1"]


def test_cleanup_removes_only_runtime_profiles_and_is_idempotent():
    runner = leftover_runner()
    first = cleanup_stale_connections(
        runner=runner,  # type: ignore[arg-type]
        status_reader=report_status,
    )
    second = cleanup_stale_connections(
        runner=runner,  # type: ignore[arg-type]
        status_reader=report_status,
    )
    assert first.changed is True
    assert first.removed == ("ProtonVPN CH#272",)
    assert first.reason == "cleaned"
    assert [item.name for item in first.report.persistent] == ["ProtonVPN CH-US#3"]
    assert second.changed is False
    assert second.reason == "nothing-to-do"
    assert runner.delete_calls() == ["uuid-1"]


def test_cleanup_dry_run_does_not_delete():
    runner = leftover_runner()
    result = cleanup_stale_connections(
        dry_run=True,
        runner=runner,  # type: ignore[arg-type]
        status_reader=report_status,
    )
    assert result.changed is True
    assert result.dry_run is True
    assert result.removed == ()
    assert result.reason == "dry-run"
    assert runner.delete_calls() == []


def test_cleanup_reports_a_delete_failure():
    runner = leftover_runner()
    runner.delete_failures.add("uuid-1")
    with pytest.raises(ConnectionCleanupError) as error:
        cleanup_stale_connections(
            runner=runner,  # type: ignore[arg-type]
            status_reader=report_status,
        )
    assert "not permitted" in (error.value.detail or "")


def test_cleanup_verifies_that_the_profile_is_gone():
    runner = leftover_runner()
    runner.ignore_deletes = True
    with pytest.raises(ConnectionCleanupError) as error:
        cleanup_stale_connections(
            runner=runner,  # type: ignore[arg-type]
            status_reader=report_status,
        )
    assert "still present" in error.value.message


def test_persistent_profiles_are_reported_without_being_removed():
    runner = FakeNmcli(
        connections=[
            profile(
                "ProtonVPN CH-US#3",
                "uuid-2",
                f"{PERSISTENT}ProtonVPN CH-US#3.nmconnection",
            )
        ]
    )
    report = inspect_stale_connections(report_status(), runner=runner)
    assert report.persistent[0].runtime is False
    assert report.stale is False
    assert report.reason == "nothing-to-do"


def test_result_payloads_are_machine_readable():
    runner = leftover_runner()
    result = cleanup_stale_connections(
        runner=runner,  # type: ignore[arg-type]
        status_reader=report_status,
    )
    payload = result.to_dict()
    assert payload["ok"] is True
    assert payload["removed"] == ["ProtonVPN CH#272"]
    assert payload["connections"]["stale"] is False
    assert payload["connections"]["persistent"] == ["ProtonVPN CH-US#3"]
