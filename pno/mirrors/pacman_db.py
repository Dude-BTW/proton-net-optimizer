"""Inspect the local pacman sync databases without root.

A mirrorlist can be perfectly healthy while the local sync databases are days
old. pacman then asks for package versions that the mirrors have already
replaced and every mirror answers 404, which looks like a broken mirror set.

The mtime of ``/var/lib/pacman/sync/*.db`` is the server's ``Last-Modified``
header, not the time of the last local sync: pacman preserves that timestamp
when it downloads a database. A database that has not changed upstream keeps
an old mtime even after ``pacman -Sy``, so mtimes alone produce false alarms.
The last ``synchronizing package lists`` entry in ``/var/log/pacman.log`` is
the real local signal; the mtime heuristic stays as a fallback when the log
is unreadable. This module never runs pacman.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

SYNC_DIR = Path("/var/lib/pacman/sync")
PACMAN_LOG = Path("/var/log/pacman.log")
HINT = "Run 'sudo pacman -Syu' before installing packages."
REASON_TOO_OLD = "too-old"
REASON_SKEWED = "skewed"
SOURCE_LOG = "pacman-log"
SOURCE_MTIMES = "mtimes"
SYNC_MARKER = "synchronizing package lists"
LOG_TAIL_BYTES = 256 * 1024
LOG_MAX_READ_BYTES = 4 * 1024 * 1024
TIMESTAMP_RE = re.compile(r"^\[([^\]]+)\]")


def format_age_hours(value: float | None) -> str:
    """Render an age as ``1d 3h``, ``5h 12m`` or ``42m``."""
    if value is None:
        return "unknown"
    minutes = max(0, int(round(value * 60.0)))
    days, rest = divmod(minutes, 24 * 60)
    hours, minutes = divmod(rest, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _parse_log_timestamp(line: str) -> float | None:
    match = TIMESTAMP_RE.match(line)
    if not match:
        return None
    try:
        parsed = datetime.fromisoformat(match.group(1))
        return parsed.timestamp()
    except (OverflowError, OSError, ValueError):
        return None


def last_sync_at(log_path: Path | str | None = PACMAN_LOG) -> float | None:
    """Return when ``pacman -Sy`` last ran, according to ``pacman.log``.

    The log is read from the end in growing windows so a multi-year log does
    not have to be parsed in full. Missing, unreadable or malformed logs
    return ``None`` and let the caller fall back to file mtimes.
    """
    if log_path is None:
        return None
    path = Path(log_path)
    try:
        total = path.stat().st_size
    except OSError:
        return None
    if total <= 0:
        return None
    window = min(LOG_TAIL_BYTES, total)
    while True:
        try:
            with open(path, "rb") as handle:
                handle.seek(total - window)
                chunk = handle.read()
        except OSError:
            return None
        lines = chunk.decode("utf-8", errors="replace").splitlines()
        if window < total and lines:
            # The first line of a partial tail may be cut in half.
            lines = lines[1:]
        for line in reversed(lines):
            if SYNC_MARKER in line:
                stamp = _parse_log_timestamp(line)
                if stamp is not None:
                    return stamp
        if window >= total or window >= LOG_MAX_READ_BYTES:
            return None
        window = min(window * 2, total, LOG_MAX_READ_BYTES)


@dataclass(frozen=True)
class SyncDatabase:
    name: str
    path: str
    modified_at: float
    age_hours: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "modified_at": self.modified_at,
            "age_hours": round(self.age_hours, 3),
        }


@dataclass(frozen=True)
class PacmanDbReport:
    available: bool
    checked_at: float
    databases: tuple[SyncDatabase, ...]
    oldest_age_hours: float | None
    skew_hours: float | None
    stale: bool
    reasons: tuple[str, ...]
    sync_at: float | None = None
    source: str = SOURCE_MTIMES

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "checked_at": self.checked_at,
            "stale": self.stale,
            "reasons": list(self.reasons),
            "oldest_age_hours": (
                round(self.oldest_age_hours, 3)
                if self.oldest_age_hours is not None
                else None
            ),
            "skew_hours": (
                round(self.skew_hours, 3) if self.skew_hours is not None else None
            ),
            "sync_at": self.sync_at,
            "source": self.source,
            "databases": [database.to_dict() for database in self.databases],
        }


def describe(report: PacmanDbReport | Mapping[str, Any]) -> str:
    """Return an English one-line description of the sync database state."""
    payload: Mapping[str, Any]
    if isinstance(report, PacmanDbReport):
        payload = report.to_dict()
    else:
        payload = report
    if not payload.get("available"):
        return "no pacman sync databases found"
    databases = payload.get("databases") or []
    if not databases:
        return "no pacman sync databases found"
    from_log = payload.get("source") == SOURCE_LOG and payload.get("sync_at")
    oldest = payload.get("oldest_age_hours")
    if not payload.get("stale"):
        if from_log:
            return f"last pacman sync was {format_age_hours(oldest)} ago"
        return f"sync databases are up to date (oldest {format_age_hours(oldest)})"
    reasons = payload.get("reasons") or []
    parts: list[str] = []
    if REASON_TOO_OLD in reasons:
        if from_log:
            parts.append(f"last pacman sync was {format_age_hours(oldest)} ago")
        else:
            oldest_name = min(
                databases, key=lambda item: item.get("modified_at") or 0.0
            )
            parts.append(
                f"{oldest_name.get('name')}.db is "
                f"{format_age_hours(oldest_name.get('age_hours'))} old"
            )
    if REASON_SKEWED in reasons:
        parts.append(
            f"repositories differ by {format_age_hours(payload.get('skew_hours'))}"
        )
    if not parts:
        parts.append("sync databases need attention")
    return "; ".join(parts)


def read_sync_databases(
    directory: Path | str | None = None,
    *,
    now: float | None = None,
    max_age_hours: float = 24.0,
    max_skew_hours: float = 6.0,
    log_path: Path | str | None = PACMAN_LOG,
) -> PacmanDbReport:
    """Measure the sync databases; missing or unreadable entries are skipped.

    ``log_path=None`` disables the pacman log and forces the mtime fallback.
    The fallback also applies when the log has no usable sync entry.
    """
    timestamp = now if now is not None else time.time()
    sync_at = last_sync_at(log_path)
    source = SOURCE_LOG if sync_at is not None else SOURCE_MTIMES
    root = Path(directory) if directory is not None else SYNC_DIR
    databases: list[SyncDatabase] = []
    try:
        entries = sorted(root.glob("*.db"))
    except OSError:
        entries = []
    for entry in entries:
        try:
            modified_at = entry.stat().st_mtime
        except OSError:
            continue
        databases.append(
            SyncDatabase(
                name=entry.name[: -len(".db")],
                path=str(entry),
                modified_at=modified_at,
                age_hours=max(0.0, (timestamp - modified_at) / 3600.0),
            )
        )
    if not databases:
        return PacmanDbReport(
            available=False,
            checked_at=timestamp,
            databases=(),
            oldest_age_hours=None,
            skew_hours=None,
            stale=False,
            reasons=(),
            sync_at=sync_at,
            source=source,
        )
    if sync_at is not None:
        age = max(0.0, (timestamp - sync_at) / 3600.0)
        sync_reasons = (
            [REASON_TOO_OLD] if max_age_hours > 0 and age > max_age_hours else []
        )
        return PacmanDbReport(
            available=True,
            checked_at=timestamp,
            databases=tuple(databases),
            oldest_age_hours=age,
            skew_hours=None,
            stale=bool(sync_reasons),
            reasons=tuple(sync_reasons),
            sync_at=sync_at,
            source=SOURCE_LOG,
        )
    ages = [database.age_hours for database in databases]
    oldest = max(ages)
    skew = max(ages) - min(ages)
    reasons: list[str] = []
    if max_age_hours > 0 and oldest > max_age_hours:
        reasons.append(REASON_TOO_OLD)
    if max_skew_hours > 0 and skew > max_skew_hours:
        reasons.append(REASON_SKEWED)
    return PacmanDbReport(
        available=True,
        checked_at=timestamp,
        databases=tuple(databases),
        oldest_age_hours=oldest,
        skew_hours=skew,
        stale=bool(reasons),
        reasons=tuple(reasons),
        source=SOURCE_MTIMES,
    )
