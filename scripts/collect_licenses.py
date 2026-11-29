"""Copy installed distribution notices for a reviewable packaged distribution."""
from __future__ import annotations

import importlib.metadata as metadata
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ["PySide6", "PySide6_Essentials", "PySide6_Addons", "shiboken6", "numpy", "opencv-python-headless", "Pillow", "scipy", "pyqtgraph", "ImageHash", "PyWavelets", "platformdirs", "rawpy", "colorama"]


def main():
    output = ROOT / "build" / "licenses"
    output.mkdir(parents=True, exist_ok=True)
    inventory = {}
    for name in RUNTIME:
        distribution = metadata.distribution(name)
        folder = output / name
        folder.mkdir(exist_ok=True)
        copied = []
        for file in distribution.files or []:
            name_lower = file.name.lower()
            in_license_directory = any(part.lower() in ("licenses", "licences") for part in file.parts)
            named_notice = re.search(r"license|licence|copying|notice|copyright|lgpl|gpl", name_lower)
            if in_license_directory or named_notice:
                source = distribution.locate_file(file)
                if source.is_file():
                    safe = "__".join(part for part in file.parts if part not in ("..", "."))
                    shutil.copy2(source, folder / safe)
                    copied.append(safe)
        inventory[name] = {"version": distribution.version, "license": distribution.metadata.get("License-Expression") or distribution.metadata.get("License"), "notice_files": copied}
    (output / "inventory.json").write_text(json.dumps(inventory, indent=2), encoding="utf-8")
    upstream = ROOT / "assets" / "licenses"
    if upstream.exists():
        shutil.copytree(upstream, output / "upstream-texts", dirs_exist_ok=True)
    for filename in ("LICENSE.txt", "LICENSE"):
        python_license = Path(sys.base_prefix) / filename
        if python_license.is_file():
            shutil.copy2(python_license, output / "Python-LICENSE.txt")
            break
    shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.md", output / "THIRD_PARTY_NOTICES.md")
    print(f"Collected notices for {len(inventory)} installed runtime distributions in {output}")


if __name__ == "__main__":
    main()
