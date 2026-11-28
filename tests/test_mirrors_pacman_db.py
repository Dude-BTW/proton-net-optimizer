from __future__ import annotations

import os
import time
from datetime import datetime, timezone

from pno.mirrors.pacman_db import (
    SOURCE_LOG,
    SOURCE_MTIMES,
    describe,
    format_age_hours,
    last_sync_at,
    read_sync_databases,
)


def touch(path, *, age_hours: float, now: float) -> None:
    path.write_bytes(b"fixture")
    stamp = now - age_hours * 3600.0
    os.utime(path, (stamp, stamp))


def write_sync_log(path, entries, *, now: float) -> None:
    lines = []
    for age_hours in entries:
        stamp = datetime.fromtimestamp(now - age_hours * 3600.0, tz=timezone.utc)
        lines.append(
            stamp.strftime("[%Y-%m-%dT%H:%M:%S%z] [PACMAN] synchronizing package lists")
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_missing_directory_is_not_an_error(tmp_path):
    report = read_sync_databases(tmp_path / "absent", now=time.time(), log_path=None)
    assert report.available is False
    assert report.databases == ()
    assert report.stale is False
    assert report.source == SOURCE_MTIMES
    assert "sync databases found" in describe(report)


def test_fresh_databases_are_ok(tmp_path):
    now = time.time()
    touch(tmp_path / "core.db", age_hours=1.0, now=now)
    touch(tmp_path / "extra.db", age_hours=1.5, now=now)
    report = read_sync_databases(
        tmp_path, now=now, max_age_hours=24.0, max_skew_hours=6.0, log_path=None
    )
    assert report.available is True
    assert [database.name for database in report.databases] == ["core", "extra"]
    assert report.oldest_age_hours is not None
    assert 1.4 < report.oldest_age_hours < 1.6
    assert report.stale is False
    assert report.reasons == ()
    assert describe(report).startswith("sync databases are up to date")


def test_old_databases_are_stale(tmp_path):
    now = time.time()
    touch(tmp_path / "core.db", age_hours=30.0, now=now)
    touch(tmp_path / "extra.db", age_hours=31.0, now=now)
    report = read_sync_databases(tmp_path, now=now, max_age_hours=24.0, log_path=None)
    assert report.stale is True
    assert "too-old" in report.reasons
    assert "extra.db is" in describe(report)
    assert describe(report).endswith("old")


def test_repositories_that_disagree_are_stale(tmp_path):
    now = time.time()
    touch(tmp_path / "core.db", age_hours=1.0, now=now)
    touch(tmp_path / "extra.db", age_hours=10.0, now=now)
    report = read_sync_databases(
        tmp_path, now=now, max_age_hours=24.0, max_skew_hours=6.0, log_path=None
    )
    assert report.stale is True
    assert report.reasons == ("skewed",)
    assert "repositories differ by" in describe(report)


def test_signatures_and_partial_files_are_ignored(tmp_path):
    now = time.time()
    touch(tmp_path / "core.db", age_hours=1.0, now=now)
    touch(tmp_path / "core.db.sig", age_hours=100.0, now=now)
    touch(tmp_path / "extra.db.part", age_hours=100.0, now=now)
    touch(tmp_path / "extra.db.files", age_hours=100.0, now=now)
    report = read_sync_databases(tmp_path, now=now, log_path=None)
    assert [database.name for database in report.databases] == ["core"]
    assert report.stale is False


def test_report_serialises_to_json_ready_dict(tmp_path):
    now = time.time()
    touch(tmp_path / "extra.db", age_hours=30.0, now=now)
    payload = read_sync_databases(
        tmp_path, now=now, max_age_hours=24.0, log_path=None
    ).to_dict()
    assert payload["available"] is True
    assert payload["stale"] is True
    assert payload["reasons"] == ["too-old"]
    assert payload["databases"][0]["name"] == "extra"
    assert isinstance(payload["oldest_age_hours"], float)
    assert payload["source"] == SOURCE_MTIMES
    assert payload["sync_at"] is None


def test_recent_pacman_sync_overrides_old_mtimes(tmp_path):
    now = time.time()
    touch(tmp_path / "core.db", age_hours=100.0, now=now)
    touch(tmp_path / "extra.db", age_hours=110.0, now=now)
    log = tmp_path / "pacman.log"
    write_sync_log(log, [1.0], now=now)
    report = read_sync_databases(tmp_path, now=now, max_age_hours=24.0, log_path=log)
    assert report.source == SOURCE_LOG
    assert report.sync_at is not None
    assert report.stale is False
    assert report.reasons == ()
    assert report.skew_hours is None
    assert report.oldest_age_hours is not None
    assert 0.9 < report.oldest_age_hours < 1.1
    assert "last pacman sync was 1h" in describe(report)


def test_old_pacman_sync_is_stale_even_with_fresh_mtimes(tmp_path):
    now = time.time()
    touch(tmp_path / "core.db", age_hours=1.0, now=now)
    touch(tmp_path / "extra.db", age_hours=1.0, now=now)
    log = tmp_path / "pacman.log"
    write_sync_log(log, [30.0], now=now)
    report = read_sync_databases(tmp_path, now=now, max_age_hours=24.0, log_path=log)
    assert report.source == SOURCE_LOG
    assert report.stale is True
    assert report.reasons == ("too-old",)
    assert "last pacman sync was 1d 6h ago" in describe(report)


def test_only_the_latest_sync_entry_counts(tmp_path):
    now = time.time()
    log = tmp_path / "pacman.log"
    write_sync_log(log, [30.0, 1.0], now=now)
    stamp = last_sync_at(log)
    assert stamp is not None
    assert 0.9 < (now - stamp) / 3600.0 < 1.1


def test_unreadable_log_falls_back_to_mtimes(tmp_path):
    now = time.time()
    touch(tmp_path / "core.db", age_hours=30.0, now=now)
    report = read_sync_databases(
        tmp_path, now=now, max_age_hours=24.0, log_path=tmp_path / "absent.log"
    )
    assert report.source == SOURCE_MTIMES
    assert report.sync_at is None
    assert report.stale is True
    assert report.reasons == ("too-old",)


def test_malformed_log_timestamp_is_ignored(tmp_path):
    log = tmp_path / "pacman.log"
    log.write_text("[broken] [PACMAN] synchronizing package lists\n", encoding="utf-8")
    assert last_sync_at(log) is None


def test_sync_entry_is_found_beyond_the_first_tail_window(tmp_path):
    now = time.time()
    log = tmp_path / "pacman.log"
    header = datetime.fromtimestamp(now - 3600.0, tz=timezone.utc).strftime(
        "[%Y-%m-%dT%H:%M:%S%z] [PACMAN] synchronizing package lists"
    )
    filler = "[2026-01-01T00:00:00+0000] [ALPM] " + "x" * 80
    log.write_text(
        header + "\n" + "\n".join([filler] * 8000) + "\n",
        encoding="utf-8",
    )
    assert log.stat().st_size > 512 * 1024
    stamp = last_sync_at(log)
    assert stamp is not None
    assert 0.9 < (now - stamp) / 3600.0 < 1.1


def test_format_age_hours():
    assert format_age_hours(None) == "unknown"
    assert format_age_hours(0.0) == "0m"
    assert format_age_hours(0.75) == "45m"
    assert format_age_hours(5.5) == "5h 30m"
    assert format_age_hours(125.0) == "5d 5h"
