"""Inventář lokálních zdrojů OS. Virtuální zdroj se nesmí vydávat za USB hardware."""

import json
import os
from pathlib import Path
import re
import subprocess


def local_devices():
    """Vrátí index, název a ověřený hardwarový původ; žádný stream neotevírá."""
    if os.name == "nt":
        script = Path(__file__).with_name("windows_devices.ps1")
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             script.read_text(encoding="utf-8")],
            capture_output=True, text=True, encoding="utf-8", timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW, check=True,
        )
        devices = json.loads(result.stdout.lstrip("\ufeff"))
        for device in devices:
            # DirectShow virtuální filtry obvykle nemají hardwarovou DevicePath.
            # Neznámý původ se automaticky nepovoluje; názvem značky se nefiltruje.
            path = device.pop("device_path", "").lower()
            device["physical"] = bool(re.search(r"(?:usb|pci|acpi|i2c)#", path))
        return devices
    devices = []
    for entry in sorted(Path("/sys/class/video4linux").glob("video[0-9]*")):
        target = entry.resolve()
        devices.append({"index": int(entry.name[5:]),
                        "name": (entry / "name").read_text().strip(),
                        "physical": (entry / "device").exists()
                                    and "/virtual/" not in target.as_posix()})
    return devices
