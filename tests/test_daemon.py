from __future__ import annotations

import asyncio
import time

import pytest

from pno.autoconnect import AutoconnectResult
from pno.config import Config
from pno.daemon import FAILURE_RETRY_SECONDS, MAX_FAILURE_RETRY_SECONDS, Daemon
from pno.errors import ProbeError
from pno.proton.killswitch import CleanupResult, KillSwitchReport
from pno.proton.serverlist import snapshot_from_payload
from pno.proton.stale_connections import (
    ConnectionCleanupResult,
    StaleConnectionsReport,
)
from pno.proton.status import VpnStatus
from pno.state import StateStore
from tests.fixtures import helper_payload, server

SERVERS = snapshot_from_payload(
    helper_payload([server("CH-US#3", "CH", "US", 30)]), source="helper"
)


class FakeCache:
    def get(self, **kwargs):
        return SERVERS


def make_daemon(
    tmp_path,
    *,
    vpn=None,
    config=None,
    killswitch_cleaner=None,
    connection_cleaner=None,
    **kwargs,
):
    state = StateStore(tmp_path / "state.json")
    return Daemon(
        config or Config(),
        state=state,
        server_cache=FakeCache(),
        vpn_reader=lambda snapshot: vpn
        or VpnStatus(connected=False, source="test", checked_at=time.time()),
        killswitch_cleaner=killswitch_cleaner or _no_killswitch_cleanup,
        connection_cleaner=connection_cleaner or _no_connections_cleanup,
        socket_path=tmp_path / "run.sock",
        **kwargs,
    )


def _no_killswitch_cleanup(*, force: bool = False) -> CleanupResult:
    return CleanupResult(
        changed=False,
        dry_run=False,
        removed=(),
        reason="nothing-to-do",
        report=KillSwitchReport(vpn_connected=False, setting="off"),
    )


def _no_connections_cleanup(*, dry_run: bool = False) -> ConnectionCleanupResult:
    return ConnectionCleanupResult(
        changed=False,
        dry_run=dry_run,
        removed=(),
        reason="nothing-to-do",
        report=StaleConnectionsReport(vpn_connected=False),
    )


def test_status_payload_includes_server_metadata(tmp_path):
    daemon = make_daemon(tmp_path)
    daemon.servers = SERVERS
    payload = daemon.status_payload()
    assert payload["daemon"]["running"] is True
    assert payload["servers"]["count"] == 1
    assert payload["servers"]["source"] == "helper"
    assert payload["paused"] is False


def test_pause_and_resume_are_persisted(tmp_path):
    daemon = make_daemon(tmp_path)
    asyncio.run(daemon._handle("pause", {}))
    assert daemon.state.read()["paused"] is True
    assert daemon.paused is True
    asyncio.run(daemon._handle("resume", {}))
    assert daemon.state.read()["paused"] is False
    # Resume must not trigger an immediate mirror refresh.
    due = daemon.state.read()["next_mirror_due"]
    assert due > time.time()


def test_unknown_command_is_reported(tmp_path):
    from pno.errors import ProtocolError

    daemon = make_daemon(tmp_path)
    try:
        asyncio.run(daemon._handle("nope", {}))
    except ProtocolError as exc:
        assert "nope" in exc.detail
    else:  # pragma: no cover - failure path
        raise AssertionError("expected ProtocolError")


def test_refresh_servers_updates_state(tmp_path):
    daemon = make_daemon(tmp_path)
    result = asyncio.run(daemon.refresh_servers(force=True))
    assert result["count"] == 1
    state = daemon.state.read()
    assert state["servers_count"] == 1
    assert state["servers_source"] == "helper"

    async def scenario():
        server_obj = await daemon._handle("servers.refresh", {"force": True})
        return server_obj

    assert asyncio.run(scenario())["count"] == 1


def test_stale_killswitch_is_cleaned_only_after_delay(tmp_path):
    calls: list[bool] = []

    def cleaner(*, force: bool = False) -> CleanupResult:
        calls.append(force)
        return CleanupResult(
            changed=True,
            dry_run=False,
            removed=("pvpn-killswitch-ipv6",),
            reason="cleaned",
            report=KillSwitchReport(vpn_connected=False, setting="off"),
        )

    daemon = make_daemon(
        tmp_path,
        config=Config(killswitch_cleanup_delay=10.0),
        killswitch_cleaner=cleaner,
    )
    status = VpnStatus(connected=False, source="test", checked_at=1.0)

    async def scenario():
        await daemon._maybe_clean_stale_killswitch(status, now=100.0)
        assert calls == []
        await daemon._maybe_clean_stale_killswitch(status, now=109.9)
        assert calls == []
        await daemon._maybe_clean_stale_killswitch(status, now=110.0)
        assert calls == [False]

    asyncio.run(scenario())
    state = daemon.state.read()
    assert state["killswitch_removed"] == ["pvpn-killswitch-ipv6"]
    assert state["killswitch_last_error"] is None


def test_reconnect_resets_the_killswitch_delay(tmp_path):
    calls: list[bool] = []

    def cleaner(*, force: bool = False) -> CleanupResult:
        calls.append(force)
        return _no_killswitch_cleanup(force=force)

    daemon = make_daemon(
        tmp_path,
        config=Config(killswitch_cleanup_delay=10.0),
        killswitch_cleaner=cleaner,
    )
    disconnected = VpnStatus(connected=False, source="test", checked_at=1.0)
    connected = VpnStatus(
        connected=True,
        server_name="CH#1",
        source="test",
        checked_at=2.0,
    )

    async def scenario():
        await daemon._maybe_clean_stale_killswitch(disconnected, now=0.0)
        await daemon._maybe_clean_stale_killswitch(connected, now=5.0)
        await daemon._maybe_clean_stale_killswitch(disconnected, now=6.0)
        await daemon._maybe_clean_stale_killswitch(disconnected, now=15.0)
        assert calls == []
        await daemon._maybe_clean_stale_killswitch(disconnected, now=16.0)
        assert calls == [False]

    asyncio.run(scenario())


def test_killswitch_cleanup_respects_pause(tmp_path):
    calls: list[bool] = []

    def cleaner(*, force: bool = False) -> CleanupResult:
        calls.append(force)
        return _no_killswitch_cleanup(force=force)

    daemon = make_daemon(
        tmp_path,
        config=Config(killswitch_cleanup_delay=10.0),
        killswitch_cleaner=cleaner,
    )
    daemon.state.set(paused=True)
    status = VpnStatus(connected=False, source="test", checked_at=1.0)

    async def scenario():
        for now in (0.0, 10.0, 100.0, 1000.0):
            await daemon._maybe_clean_stale_killswitch(status, now=now)
        assert calls == []

    asyncio.run(scenario())


def test_killswitch_cleanup_can_be_disabled(tmp_path):
    calls: list[bool] = []

    def cleaner(*, force: bool = False) -> CleanupResult:
        calls.append(force)
        return _no_killswitch_cleanup(force=force)

    daemon = make_daemon(
        tmp_path,
        config=Config(
            auto_clean_stale_killswitch=False,
            killswitch_cleanup_delay=10.0,
        ),
        killswitch_cleaner=cleaner,
    )
    status = VpnStatus(connected=False, source="test", checked_at=1.0)

    async def scenario():
        for now in (0.0, 10.0, 100.0, 1000.0):
            await daemon._maybe_clean_stale_killswitch(status, now=now)
        assert calls == []

    asyncio.run(scenario())


def test_stale_connections_are_cleaned_only_after_delay(tmp_path):
    calls: list[bool] = []

    def cleaner(*, dry_run: bool = False) -> ConnectionCleanupResult:
        calls.append(dry_run)
        return ConnectionCleanupResult(
            changed=True,
            dry_run=False,
            removed=("ProtonVPN CH#272",),
            reason="cleaned",
            report=StaleConnectionsReport(vpn_connected=False),
        )

    daemon = make_daemon(
        tmp_path,
        config=Config(connection_cleanup_delay=60.0),
        connection_cleaner=cleaner,
    )
    status = VpnStatus(connected=False, source="test", checked_at=1.0)

    async def scenario():
        await daemon._maybe_clean_stale_connections(status, now=100.0)
        assert calls == []
        await daemon._maybe_clean_stale_connections(status, now=159.9)
        assert calls == []
        await daemon._maybe_clean_stale_connections(status, now=160.0)
        assert calls == [False]

    asyncio.run(scenario())
    state = daemon.state.read()
    assert state["connections_removed"] == ["ProtonVPN CH#272"]
    assert state["connections_last_error"] is None


def test_reconnect_resets_the_connections_delay(tmp_path):
    calls: list[bool] = []

    def cleaner(*, dry_run: bool = False) -> ConnectionCleanupResult:
        calls.append(dry_run)
        return _no_connections_cleanup(dry_run=dry_run)

    daemon = make_daemon(
        tmp_path,
        config=Config(connection_cleanup_delay=10.0),
        connection_cleaner=cleaner,
    )
    disconnected = VpnStatus(connected=False, source="test", checked_at=1.0)
    connected = VpnStatus(
        connected=True,
        server_name="CH#1",
        source="test",
        checked_at=2.0,
    )

    async def scenario():
        await daemon._maybe_clean_stale_connections(disconnected, now=0.0)
        await daemon._maybe_clean_stale_connections(connected, now=5.0)
        await daemon._maybe_clean_stale_connections(disconnected, now=6.0)
        await daemon._maybe_clean_stale_connections(disconnected, now=15.0)
        assert calls == []
        await daemon._maybe_clean_stale_connections(disconnected, now=16.0)
        assert calls == [False]

    asyncio.run(scenario())


def test_connections_cleanup_respects_pause_and_disable(tmp_path):
    calls: list[bool] = []

    def cleaner(*, dry_run: bool = False) -> ConnectionCleanupResult:
        calls.append(dry_run)
        return _no_connections_cleanup(dry_run=dry_run)

    paused = make_daemon(
        tmp_path,
        config=Config(connection_cleanup_delay=10.0),
        connection_cleaner=cleaner,
    )
    paused.state.set(paused=True)
    disabled = make_daemon(
        tmp_path,
        config=Config(
            auto_clean_stale_connections=False,
            connection_cleanup_delay=10.0,
        ),
        connection_cleaner=cleaner,
    )
    status = VpnStatus(connected=False, source="test", checked_at=1.0)

    async def scenario():
        for daemon in (paused, disabled):
            for now in (0.0, 10.0, 100.0, 1000.0):
                await daemon._maybe_clean_stale_connections(status, now=now)
        assert calls == []

    asyncio.run(scenario())


def test_vpn_change_schedules_only_when_exit_changes(tmp_path):
    daemon = make_daemon(tmp_path)
    previous = VpnStatus(
        connected=True,
        server_name="CH#1",
        exit_country="CH",
        source="test",
        checked_at=time.time(),
    )
    same = VpnStatus(
        connected=True,
        server_name="CH#2",
        exit_country="CH",
        source="test",
        checked_at=time.time(),
    )
    changed = VpnStatus(
        connected=True,
        server_name="US#1",
        exit_country="US",
        source="test",
        checked_at=time.time(),
    )

    async def scenario():
        daemon.vpn_status = previous
        daemon._maybe_trigger_on_vpn_change(previous, same)
        assert daemon._pending_mirror is None
        daemon._maybe_trigger_on_vpn_change(previous, changed)
        assert daemon._pending_mirror is not None
        daemon._pending_mirror.cancel()

    asyncio.run(scenario())


def test_autoconnect_runs_once_per_boot(tmp_path):
    calls: list[dict] = []

    def runner(config, **kwargs):
        calls.append(kwargs)
        return AutoconnectResult(
            status="connected", reason="connected", target="UA", server="UA#1"
        )

    daemon = make_daemon(
        tmp_path,
        config=Config(autoconnect_enabled=True, autoconnect_target="UA"),
        autoconnect_runner=runner,
        boot_id="boot-1",
        autoconnect_delays=(0.0,),
    )
    daemon.servers = SERVERS

    async def scenario():
        await daemon._autoconnect_loop()
        assert len(calls) == 1
        await daemon._autoconnect_loop()
        assert len(calls) == 1

    asyncio.run(scenario())
    state = daemon.state.read()
    assert state["autoconnect_boot_id"] == "boot-1"
    assert state["autoconnect_result"] == "connected"
    assert state["autoconnect_server"] == "UA#1"

    second = make_daemon(
        tmp_path,
        config=Config(autoconnect_enabled=True, autoconnect_target="UA"),
        autoconnect_runner=runner,
        boot_id="boot-2",
        autoconnect_delays=(0.0,),
    )
    second.servers = SERVERS

    async def next_boot():
        await second._autoconnect_loop()

    asyncio.run(next_boot())
    assert len(calls) == 2


def test_autoconnect_respects_pause_and_does_not_mark_the_boot(tmp_path):
    calls: list[dict] = []

    def runner(config, **kwargs):
        calls.append(kwargs)
        return AutoconnectResult(status="connected", reason="connected")

    daemon = make_daemon(
        tmp_path,
        config=Config(autoconnect_enabled=True, autoconnect_target="UA"),
        autoconnect_runner=runner,
        boot_id="boot-1",
        autoconnect_delays=(0.0,),
    )
    daemon.servers = SERVERS
    daemon.state.update(lambda current: current.update({"paused": True}))

    async def scenario():
        await daemon._autoconnect_loop()

    asyncio.run(scenario())
    assert calls == []
    assert daemon.state.read().get("autoconnect_attempted_at") is None


def test_autoconnect_retries_failures_within_the_window(tmp_path):
    results = [
        AutoconnectResult(status="failed", reason="connect-failed", error="timeout"),
        AutoconnectResult(
            status="connected", reason="connected", target="UA", server="UA#1"
        ),
    ]
    calls: list[dict] = []

    def runner(config, **kwargs):
        calls.append(kwargs)
        return results.pop(0)

    daemon = make_daemon(
        tmp_path,
        config=Config(autoconnect_enabled=True, autoconnect_target="UA"),
        autoconnect_runner=runner,
        boot_id="boot-1",
        autoconnect_delays=(0.0, 0.0),
    )
    daemon.servers = SERVERS

    async def scenario():
        await daemon._autoconnect_loop()

    asyncio.run(scenario())
    assert len(calls) == 2
    state = daemon.state.read()
    assert state["autoconnect_result"] == "connected"


def test_autoconnect_skips_a_boot_already_attempted(tmp_path):
    calls: list[dict] = []

    def runner(config, **kwargs):
        calls.append(kwargs)
        return AutoconnectResult(status="connected", reason="connected")

    daemon = make_daemon(
        tmp_path,
        config=Config(autoconnect_enabled=True, autoconnect_target="UA"),
        autoconnect_runner=runner,
        boot_id="boot-1",
        autoconnect_delays=(0.0,),
    )
    daemon.servers = SERVERS
    daemon.state.update(
        lambda current: current.update(
            {"autoconnect_boot_id": "boot-1", "autoconnect_attempted_at": 1.0}
        )
    )

    async def scenario():
        await daemon._autoconnect_loop()

    asyncio.run(scenario())
    assert calls == []


def test_autoconnect_is_suppressed_after_a_manual_disconnect(tmp_path):
    calls: list[dict] = []

    def runner(config, **kwargs):
        calls.append(kwargs)
        return AutoconnectResult(status="connected", reason="connected")

    daemon = make_daemon(
        tmp_path,
        config=Config(autoconnect_enabled=True, autoconnect_target="UA"),
        autoconnect_runner=runner,
        boot_id="boot-1",
        autoconnect_delays=(0.0,),
    )
    daemon.servers = SERVERS
    daemon.state.update(
        lambda current: current.update(
            {"manual_disconnect_boot_id": "boot-1", "manual_disconnect_at": 1.0}
        )
    )

    async def scenario():
        await daemon._autoconnect_loop()

    asyncio.run(scenario())
    assert calls == []
    assert daemon.state.read().get("autoconnect_attempted_at") is None

    daemon.state.update(
        lambda current: current.update({"manual_disconnect_boot_id": "boot-0"})
    )

    async def other_boot():
        await daemon._autoconnect_loop()

    asyncio.run(other_boot())
    assert len(calls) == 1


def test_mirror_failure_schedules_a_short_retry(tmp_path):
    def failing(*args, **kwargs):
        raise ProbeError("no mirror passed the latency probe")

    daemon = make_daemon(tmp_path, mirror_refresher=failing)
    started = time.time()
    with pytest.raises(ProbeError):
        asyncio.run(daemon.refresh_mirrors_now(trigger="test"))

    state = daemon.state.read()
    assert state["mirror_failures"] == 1
    assert state["mirror_error"]["code"] == "probe_failed"
    assert state["next_mirror_due"] - started >= FAILURE_RETRY_SECONDS - 5
    assert state["next_mirror_due"] - started <= FAILURE_RETRY_SECONDS + 5

    with pytest.raises(ProbeError):
        asyncio.run(daemon.refresh_mirrors_now(trigger="test"))
    state = daemon.state.read()
    assert state["mirror_failures"] == 2
    assert state["next_mirror_due"] - time.time() >= 2 * FAILURE_RETRY_SECONDS - 5


def test_mirror_retry_backoff_is_capped(tmp_path):
    def failing(*args, **kwargs):
        raise ProbeError("no mirror passed the latency probe")

    daemon = make_daemon(tmp_path, mirror_refresher=failing)
    daemon.state.update(lambda current: current.update({"mirror_failures": 20}))
    with pytest.raises(ProbeError):
        asyncio.run(daemon.refresh_mirrors_now(trigger="test"))
    state = daemon.state.read()
    assert state["mirror_failures"] == 21
    assert state["next_mirror_due"] - time.time() <= MAX_FAILURE_RETRY_SECONDS + 5


def test_mirror_success_clears_retry_state(tmp_path):
    def succeeding(*args, **kwargs):
        return {"apply": {"reason": "unchanged", "applied": False}}

    daemon = make_daemon(tmp_path, mirror_refresher=succeeding)
    daemon.state.update(lambda current: current.update({"mirror_failures": 3}))
    result = asyncio.run(daemon.refresh_mirrors_now(trigger="test"))
    assert result["apply"]["reason"] == "unchanged"
    state = daemon.state.read()
    assert state["mirror_failures"] == 0
    assert state["next_mirror_due"] - time.time() > FAILURE_RETRY_SECONDS
