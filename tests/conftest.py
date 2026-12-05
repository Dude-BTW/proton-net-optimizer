from __future__ import annotations

import subprocess

import pytest

from pno import events


@pytest.fixture(autouse=True)
def offline_subprocesses(request, monkeypatch):
    """Keep the suite offline: un-injected commands must fail loudly."""
    if request.node.get_closest_marker("allow_subprocess"):
        return

    def blocked(*args, **kwargs):
        raise AssertionError(f"tests must not run real commands: {args!r} {kwargs!r}")

    monkeypatch.setattr(subprocess, "run", blocked)
    monkeypatch.setattr(subprocess, "Popen", blocked)


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("PNO_HOME", str(tmp_path / "pno-home"))
    monkeypatch.setenv("PNO_CONFIG_DIR", str(tmp_path / "pno-home" / "config"))
    monkeypatch.setenv("PNO_STATE_DIR", str(tmp_path / "pno-home" / "state"))
    monkeypatch.setenv("PNO_RUNTIME_DIR", str(tmp_path / "pno-home" / "run"))
    monkeypatch.setenv(
        "PNO_PROTON_CONFIG_DIR", str(tmp_path / "pno-home" / "proton-vpn")
    )
    events.reset_for_tests()
    yield
    events.reset_for_tests()
