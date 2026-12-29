"""Cross-platform host OS theme detection fallback (light or dark)."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path

COMMAND_TIMEOUT_S = 1.5
MAX_KDEGLOBALS_BYTES = 64 * 1024
MACOS_DEFAULTS_BIN = "/usr/bin/defaults"
TRUSTED_LINUX_PATH = "/usr/bin:/usr/local/bin:/bin"


def _detect_macos() -> str:
    result = subprocess.run(
        [MACOS_DEFAULTS_BIN, "read", "-g", "AppleInterfaceStyle"],
        capture_output=True,
        text=True,
        timeout=COMMAND_TIMEOUT_S,
        check=False,
    )
    if result.returncode == 0 and "dark" in result.stdout.lower():
        return "dark"
    return "light"


def _detect_windows() -> str:
    import winreg  # type: ignore[import-not-found]

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return "light" if int(value) == 1 else "dark"


def _detect_linux() -> str:
    gtk_theme = os.environ.get("GTK_THEME", "")
    if gtk_theme and "dark" in gtk_theme.lower():
        return "dark"

    gsettings = shutil.which("gsettings", path=TRUSTED_LINUX_PATH)
    if gsettings:
        for args in (
            [gsettings, "get", "org.gnome.desktop.interface", "color-scheme"],
            [gsettings, "get", "org.gnome.desktop.interface", "gtk-theme"],
        ):
            try:
                res = subprocess.run(
                    args,
                    capture_output=True,
                    text=True,
                    timeout=COMMAND_TIMEOUT_S,
                    check=False,
                )
                if res.returncode == 0 and "dark" in res.stdout.lower():
                    return "dark"
                if res.returncode == 0 and "light" in res.stdout.lower():
                    return "light"
            except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
                continue

    kdeglobals = Path.home() / ".config" / "kdeglobals"
    try:
        with kdeglobals.open("rb") as handle:
            text = handle.read(MAX_KDEGLOBALS_BYTES).decode("utf-8", errors="ignore")
        for line in text.splitlines():
            if line.strip().lower().startswith("colorscheme="):
                if "dark" in line.lower() or "obsidian" in line.lower():
                    return "dark"
                return "light"
    except OSError:
        pass
    return "light"


def detect_system_theme() -> str:
    """Return 'dark' or 'light' based on the host OS preference, defaulting to 'light'."""
    override = os.environ.get("ANTENNA_DESIGNER_SYSTEM_THEME", "").strip().lower()
    if override in ("light", "dark"):
        return override
    system = platform.system().lower()
    try:
        if system == "darwin":
            return _detect_macos()
        if system == "windows":
            return _detect_windows()
        if system == "linux":
            return _detect_linux()
    except Exception:
        return "light"
    return "light"
