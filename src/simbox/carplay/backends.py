"""Built-in CarPlay backends and the registry callers use to select one."""

from __future__ import annotations

import platform
import shutil
from pathlib import Path

from simbox.carplay.models import (
    AppProfile,
    BackendCapabilities,
    CarPlayDisplay,
    DisplayProfile,
    SessionRecord,
)
from simbox.carplay.protocol import CarPlayBackend
from simbox.core.subproc import run_argv
from simbox.errors import CarPlayError, SubprocessError
from simbox.paths import find_x86sim_binary

_LINUX_REASON = (
    "x86Sim exposes one built-in display. set_carplay_state returns ENOTSUP, "
    "and simfb does not create CarPlay or other external displays."
)
_MAC_MISSING = "Mac CarPlay needs Darwin, Xcode simctl, and a booted iOS Simulator."
_BACKENDS: dict[str, CarPlayBackend] = {}


def _unavailable(name: str, reason: str) -> BackendCapabilities:
    return BackendCapabilities(name, False, False, False, False, reason)


class LinuxX86SimBackend:
    """Linux x86Sim adapter. Reports the CarPlay gap and never invents a frame."""

    name = "linux-x86sim"

    def probe(self) -> BackendCapabilities:
        binary = find_x86sim_binary()
        reason = _LINUX_REASON
        if binary is None:
            reason = f"{_LINUX_REASON} No x86sim binary is installed on this host."
        return BackendCapabilities(self.name, True, False, False, False, reason)

    def list_displays(self, session: SessionRecord) -> list[CarPlayDisplay]:
        del session
        return []

    def enable(
        self,
        session: SessionRecord,
        display: DisplayProfile,
        app: AppProfile,
    ) -> CarPlayDisplay:
        del session, display, app
        raise CarPlayError(
            "linux-x86sim cannot attach a CarPlay display",
            hint=_LINUX_REASON,
        )

    def capture(self, session: SessionRecord, dest: Path) -> Path:
        del session, dest
        raise CarPlayError(
            "linux-x86sim cannot capture a CarPlay display",
            hint=_LINUX_REASON,
        )

    def tap(self, session: SessionRecord, x: float, y: float) -> None:
        del session, x, y
        raise CarPlayError("linux-x86sim cannot tap a CarPlay display", hint=_LINUX_REASON)


class MacSimBackend:
    """Mac iOS Simulator adapter using simctl. Optional serve-carplay can attach later."""

    name = "mac-sim"

    def probe(self) -> BackendCapabilities:
        if platform.system() != "Darwin" or shutil.which("xcrun") is None:
            return _unavailable(self.name, _MAC_MISSING)
        tap = shutil.which("serve-carplay") is not None
        return BackendCapabilities(
            self.name,
            True,
            True,
            True,
            tap,
            "Uses simctl enumerate/screenshot. Enable CarPlay in Simulator first "
            "(I/O > External Displays > CarPlay) or run serve-carplay.",
            ((800, 480), (748, 456), (768, 1024), (1920, 720)),
        )

    def _udid(self, session: SessionRecord) -> str:
        if not session.udid:
            raise CarPlayError("mac-sim needs a simulator UDID", hint="Pass --udid.")
        return session.udid

    def _simctl(self, args: list[str]) -> str:
        try:
            proc = run_argv(["xcrun", "simctl", *args], timeout=30.0, c_locale=True)
        except SubprocessError as exc:
            raise CarPlayError(f"simctl failed: {exc.message}") from exc
        if proc.returncode != 0:
            raise CarPlayError(f"simctl failed: {proc.stderr.strip() or proc.stdout.strip()}")
        return proc.stdout

    def list_displays(self, session: SessionRecord) -> list[CarPlayDisplay]:
        output = self._simctl(["io", self._udid(session), "enumerate"])
        displays: list[CarPlayDisplay] = []
        current: dict[str, str] = {}
        for line in output.splitlines():
            stripped = line.strip()
            if stripped.endswith(":") and stripped[:1].isdigit():
                current = {"name": stripped.split(":", 1)[1].strip() or stripped}
                continue
            if ":" not in stripped or not current:
                continue
            key, value = stripped.split(":", 1)
            current[key.strip()] = value.strip()
            if key.strip() != "Pixel Size":
                continue
            pixels = value.strip().strip("{}").split(",")
            width = int(pixels[0]) if pixels and pixels[0].strip().isdigit() else 0
            height = int(pixels[1]) if len(pixels) > 1 and pixels[1].strip().isdigit() else 0
            displays.append(
                CarPlayDisplay(
                    current.get("Screen ID", ""),
                    current.get("Name", current.get("name", "")),
                    current.get("Screen Type", "Unknown"),
                    width,
                    height,
                )
            )
            current = {}
        return displays

    def _carplay_display(self, session: SessionRecord) -> CarPlayDisplay | None:
        for item in self.list_displays(session):
            kind = item.screen_type.lower()
            if kind == "carplay" or (kind == "tvout" and item.width >= 748 and item.height <= 720):
                return item
        return None

    def enable(
        self,
        session: SessionRecord,
        display: DisplayProfile,
        app: AppProfile,
    ) -> CarPlayDisplay:
        del app
        caps = self.probe()
        if not caps.available:
            raise CarPlayError("mac-sim cannot attach a CarPlay display", hint=caps.reason)
        found = self._carplay_display(session)
        if found is None:
            raise CarPlayError(
                "mac-sim found no connected CarPlay display",
                hint=caps.reason,
            )
        if (found.width, found.height) != (display.width, display.height):
            raise CarPlayError(
                f"Connected CarPlay display is {found.width}x{found.height}, "
                f"profile wants {display.width}x{display.height}"
            )
        return found

    def capture(self, session: SessionRecord, dest: Path) -> Path:
        if self._carplay_display(session) is None:
            raise CarPlayError("mac-sim cannot capture: no CarPlay display is attached")
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._simctl(["io", self._udid(session), "screenshot", "--display=CarPlay", str(dest)])
        if not dest.is_file() or dest.stat().st_size == 0:
            dest.unlink(missing_ok=True)
            raise CarPlayError("mac-sim screenshot produced no CarPlay frame")
        return dest

    def tap(self, session: SessionRecord, x: float, y: float) -> None:
        del session
        binary = shutil.which("serve-carplay")
        if binary is None:
            raise CarPlayError(
                "mac-sim CarPlay tap needs serve-carplay on PATH",
                hint="simctl has no public CarPlay HID tap.",
            )
        try:
            proc = run_argv([binary, "tap", str(x), str(y)], timeout=15.0, c_locale=True)
        except SubprocessError as exc:
            raise CarPlayError(f"serve-carplay tap failed: {exc.message}") from exc
        if proc.returncode != 0:
            raise CarPlayError("serve-carplay tap failed")


def register_backend(backend: CarPlayBackend) -> None:
    """Add or replace a backend. Contributors call this from their adapter module."""
    _BACKENDS[backend.name] = backend


def _ensure_builtins() -> None:
    if "linux-x86sim" not in _BACKENDS:
        register_backend(LinuxX86SimBackend())
    if "mac-sim" not in _BACKENDS:
        register_backend(MacSimBackend())


def list_backends() -> list[BackendCapabilities]:
    _ensure_builtins()
    return [backend.probe() for backend in _BACKENDS.values()]


def get_backend(name: str) -> CarPlayBackend:
    _ensure_builtins()
    try:
        return _BACKENDS[name]
    except KeyError as exc:
        raise CarPlayError(f"Unknown CarPlay backend {name!r}") from exc


def select_backend(requested: str = "auto") -> CarPlayBackend:
    """Pick a backend. auto prefers an available Mac adapter, else linux-x86sim."""
    _ensure_builtins()
    if requested != "auto":
        backend = get_backend(requested)
        return backend
    mac = get_backend("mac-sim")
    if mac.probe().available:
        return mac
    return get_backend("linux-x86sim")
