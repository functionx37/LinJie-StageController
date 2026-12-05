"""为运行目录附带说明和依赖许可证，并生成便携包。"""

import argparse
import shutil
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--payload", type=Path, default=root / "dist/LinJie-StageController")
parser.add_argument("--no-archive", action="store_true")
args = parser.parse_args()
target = args.payload.resolve()
if not (target / "LinJie-StageController.exe").is_file():
    raise RuntimeError("请先完成 Windows 打包")
for name in ("README.md", "LICENSE", "THIRD_PARTY_NOTICES.md"):
    shutil.copyfile(root / name, target / name)
shutil.copytree(root / "docs/images", target / "docs/images", dirs_exist_ok=True)
for pattern in (
    "pyside6*.dist-info",
    "shiboken6*.dist-info",
    "av-*.dist-info",
    "pillow-*.dist-info",
    "pillow_heif-*.dist-info",
    "pywin32-*.dist-info",
    "windows_capture-*.dist-info",
    "numpy-*.dist-info",
    "opencv_python-*.dist-info",
):
    for distribution in (root / ".venv" / "Lib" / "site-packages").glob(pattern):
        licenses = distribution / "licenses"
        if licenses.is_dir():
            shutil.copytree(licenses, target / "licenses" / distribution.stem, dirs_exist_ok=True)
if args.no_archive:
    print(target)
    raise SystemExit(0)
archive = target.parent / "LinJie-StageController-Windows.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
    for file in sorted(target.rglob("*")):
        relative = file.relative_to(target)
        owned = {
            "_internal",
            "docs",
            "licenses",
            "LinJie-StageController.exe",
            "README.md",
            "LICENSE",
            "THIRD_PARTY_NOTICES.md",
        }
        if file.is_file() and relative.parts[0] in owned:
            bundle.write(file, file.relative_to(target.parent))
print(archive)
print(f"{archive.stat().st_size / 1024**2:.1f} MB")
