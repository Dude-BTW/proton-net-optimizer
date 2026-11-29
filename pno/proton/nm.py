"""Shared ``nmcli`` parsing for NetworkManager connection cleanup.

Both the kill-switch cleanup and the leftover Proton profile cleanup read
terse ``nmcli`` output. The escaping rules and the error handling live here so
the two callers cannot drift apart.
"""

from __future__ import annotations

from typing import Callable, Sequence

from pno.errors import PnoError
from pno.proc import CommandResult

Runner = Callable[..., CommandResult]


def split_terse(line: str) -> list[str]:
    """Split an ``nmcli -t`` row on unescaped colons."""
    fields: list[str] = []
    current: list[str] = []
    escaped = False
    for character in line:
        if escaped:
            current.append(character)
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(character)
    fields.append("".join(current))
    return fields


def _rows(
    runner: Runner,
    args: Sequence[str],
    fields: Sequence[str],
    *,
    error_factory: type[PnoError],
    message: str,
    hint: str,
    timeout: float = 10.0,
) -> list[dict[str, str]]:
    result = runner(list(args), timeout=timeout)
    if not result.ok:
        raise error_factory(
            message,
            detail=(result.stderr or result.stdout).strip()[-500:]
            or f"exit code {result.returncode}",
            hint=hint,
        )
    rows: list[dict[str, str]] = []
    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        values = split_terse(line)
        while len(values) < len(fields):
            values.append("")
        rows.append(dict(zip(fields, values[: len(fields)])))
    return rows


def connection_rows(
    runner: Runner,
    fields: Sequence[str],
    *,
    active_only: bool = False,
    error_factory: type[PnoError],
    message: str,
    hint: str = "Check that NetworkManager is running and 'nmcli' works.",
    timeout: float = 10.0,
) -> list[dict[str, str]]:
    """Return ``nmcli connection show`` rows keyed by the requested fields."""
    args = ["nmcli", "-t", "-f", ",".join(fields), "connection", "show"]
    if active_only:
        args.append("--active")
    return _rows(
        runner,
        args,
        fields,
        error_factory=error_factory,
        message=message,
        hint=hint,
        timeout=timeout,
    )


def device_rows(
    runner: Runner,
    *,
    error_factory: type[PnoError],
    message: str,
    hint: str = "Check that NetworkManager is running and 'nmcli' works.",
    timeout: float = 10.0,
) -> list[dict[str, str]]:
    """Return ``nmcli device status`` rows keyed by DEVICE, TYPE and STATE."""
    fields = ("DEVICE", "TYPE", "STATE")
    return _rows(
        runner,
        ["nmcli", "-t", "-f", ",".join(fields), "device", "status"],
        fields,
        error_factory=error_factory,
        message=message,
        hint=hint,
        timeout=timeout,
    )
