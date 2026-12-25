"""CarPlay contract tests that do not need a real CarPlay display."""

from __future__ import annotations

import json
import threading
from http.client import HTTPConnection
from pathlib import Path

import pytest

from simbox.carplay.backends import (
    LinuxX86SimBackend,
    MacSimBackend,
    get_backend,
    list_backends,
    register_backend,
    select_backend,
)
from simbox.carplay.http import serve_carplay_http
from simbox.carplay.models import (
    AppProfile,
    BackendCapabilities,
    CarPlayDisplay,
    DisplayProfile,
    SessionRecord,
)
from simbox.carplay.profiles import (
    get_app_profile,
    get_display_profile,
    load_app_profiles,
    load_display_profiles,
)
from simbox.carplay.sessions import SessionManager
from simbox.cli.app import main
from simbox.errors import CarPlayError
from simbox.paths import SimboxPaths


@pytest.fixture
def paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimboxPaths:
    home = tmp_path / "simbox-home"
    home.mkdir()
    monkeypatch.setenv("SIMBOX_HOME", str(home))
    return SimboxPaths.resolve(home)


def test_auto_backend_on_linux_is_x86sim(paths: SimboxPaths) -> None:
    del paths
    backend = select_backend("auto")
    assert backend.name == "linux-x86sim"
    caps = {item.name: item for item in list_backends()}
    assert caps["linux-x86sim"].can_attach_display is False
    assert caps["mac-sim"].available is False
    assert select_backend("mac-sim").name == "mac-sim"


def test_register_backend_extends_selection_without_rewriting_callers() -> None:
    class ProbeOnly:
        name = "probe-only"

        def probe(self) -> BackendCapabilities:
            return BackendCapabilities(self.name, True, False, False, False, "probe only")

        def list_displays(self, session: SessionRecord) -> list[CarPlayDisplay]:
            del session
            return []

        def enable(
            self, session: SessionRecord, display: DisplayProfile, app: AppProfile
        ) -> CarPlayDisplay:
            del session, display, app
            raise CarPlayError("probe-only cannot attach a CarPlay display")

        def capture(self, session: SessionRecord, dest: Path) -> Path:
            del session, dest
            raise CarPlayError("probe-only cannot capture")

        def tap(self, session: SessionRecord, x: float, y: float) -> None:
            del session, x, y
            raise CarPlayError("probe-only cannot tap")

    register_backend(ProbeOnly())
    assert get_backend("probe-only").probe().reason == "probe only"
    with pytest.raises(CarPlayError, match="cannot attach"):
        get_backend("probe-only").enable(
            SessionRecord("a", "b", "probe-only", "charge-a-smile", "default", 18700, "/tmp", 0, 1),
            get_display_profile("default"),
            get_app_profile("charge-a-smile"),
        )


def test_display_and_app_profiles_load_from_config(paths: SimboxPaths) -> None:
    displays = load_display_profiles(paths)
    assert displays["default"].width == 800 and displays["default"].height == 480
    assert {(item.width, item.height) for item in displays.values()} >= {
        (800, 480),
        (748, 456),
        (768, 1024),
        (1920, 720),
    }
    apps = load_app_profiles(paths)
    assert apps["charge-a-smile"].bundle_id == "com.vibecoding.cas"

    display_dir = paths.home / "carplay" / "displays"
    app_dir = paths.home / "carplay" / "apps"
    display_dir.mkdir(parents=True)
    app_dir.mkdir(parents=True)
    (display_dir / "dash.toml").write_text(
        'id = "dash"\nwidth = 1280\nheight = 480\nscale = 2\nname = "Dash"\n',
        encoding="utf-8",
    )
    (app_dir / "second.toml").write_text(
        'id = "second-app"\nbundle_id = "com.example.second"\nname = "Second"\n',
        encoding="utf-8",
    )
    assert get_display_profile("dash", paths).width == 1280
    assert get_app_profile("second-app", paths).bundle_id == "com.example.second"


def test_sessions_are_isolated_and_cleaned_up(paths: SimboxPaths) -> None:
    manager = SessionManager(paths)
    first = manager.start()
    second = manager.start()
    assert first.session_id != second.session_id
    assert first.port != second.port
    assert first.workdir != second.workdir
    assert Path(first.workdir).is_dir() and Path(second.workdir).is_dir()
    assert first.lease_token != second.lease_token
    with pytest.raises(CarPlayError, match="lease token"):
        manager.get(first.session_id, lease_token=second.lease_token)
    manager.stop(first.session_id, lease_token=first.lease_token)
    assert not Path(first.workdir).exists()
    assert Path(second.workdir).is_dir()
    manager.stop(second.session_id)


def test_expired_lease_is_reaped(paths: SimboxPaths) -> None:
    now = {"t": 1000.0}

    def clock() -> float:
        return now["t"]

    manager = SessionManager(paths, clock=clock)
    record = manager.start(ttl_seconds=10)
    now["t"] = 1011.0
    with pytest.raises(CarPlayError, match="expired"):
        manager.get(record.session_id)
    assert not Path(record.workdir).exists()


def test_enable_and_screenshot_fail_without_a_carplay_display(
    paths: SimboxPaths, tmp_path: Path
) -> None:
    manager = SessionManager(paths)
    record = manager.start(backend="linux-x86sim")
    with pytest.raises(CarPlayError, match="cannot attach a CarPlay display"):
        manager.enable(record.session_id)
    dest = tmp_path / "carplay.png"
    with pytest.raises(CarPlayError, match="cannot capture"):
        manager.capture(record.session_id, dest)
    assert not dest.exists()
    linux = LinuxX86SimBackend()
    with pytest.raises(CarPlayError, match="cannot attach"):
        linux.enable(record, get_display_profile("default"), get_app_profile("charge-a-smile"))
    mac = MacSimBackend()
    with pytest.raises(CarPlayError, match="cannot attach"):
        mac.enable(record, get_display_profile("default"), get_app_profile("charge-a-smile"))
    manager.stop(record.session_id)


def test_cli_json_and_http_report_the_same_attach_failure(
    paths: SimboxPaths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["carplay", "backends", "--json"]) == 0
    backends = json.loads(capsys.readouterr().out)
    assert any(
        item["name"] == "linux-x86sim" and item["can_attach_display"] is False for item in backends
    )

    assert main(["carplay", "start", "--json"]) == 0
    started = json.loads(capsys.readouterr().out)
    session_id = started["session_id"]
    token = started["lease_token"]
    assert main(["carplay", "enable", session_id, "--lease", token, "--json"]) == 1
    error = json.loads(capsys.readouterr().out)
    assert error["ok"] is False
    assert "CarPlay" in error["error"]

    server = serve_carplay_http(host="127.0.0.1", port=0, paths=paths)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        conn.request("GET", "/v1/health")
        health = json.loads(conn.getresponse().read().decode("utf-8"))
        assert health["ok"] is True
        conn.request(
            "POST",
            f"/v1/sessions/{session_id}/enable",
            body=b"{}",
            headers={"X-Simbox-Lease": token, "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        payload = json.loads(response.read().decode("utf-8"))
        assert response.status == 400
        assert payload["ok"] is False
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert main(["carplay", "stop", session_id, "--lease", token]) == 0


def test_http_refuses_non_loopback_bind(paths: SimboxPaths) -> None:
    with pytest.raises(CarPlayError, match="loopback"):
        serve_carplay_http(host="0.0.0.0", port=8765, paths=paths)
