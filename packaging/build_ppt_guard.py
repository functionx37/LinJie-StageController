"""Build the x64 Office hook using MinGW (GCC), before PyInstaller."""

import shutil
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
compiler = shutil.which("gcc")
if not compiler:
    raise SystemExit("Building the PowerPoint guard requires MinGW GCC on PATH")
machine = subprocess.check_output([compiler, "-dumpmachine"], text=True).strip()
if machine != "x86_64-w64-mingw32":
    raise SystemExit(f"The PowerPoint guard requires x64 MinGW-w64 GCC, found {machine}")
target = root / "src/linjie_stage/desktop/assets/ppt_window_guard64.dll"
subprocess.run([compiler, "-shared", "-O2", "-Wall", "-Wextra", "-Werror", "-static-libgcc",
                "-o", str(target), str(root / "packaging/ppt_window_guard.c"), "-luser32"],
               check=True)
print(target)
