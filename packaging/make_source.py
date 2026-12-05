"""Create a source release from Git's candidate files without staging or committing."""

import hashlib
import subprocess
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP_LEVEL = {
    ".gitignore", ".gitattributes", "LICENSE", "README.md", "THIRD_PARTY_NOTICES.md",
    "build-windows.ps1", "desktop.py", "start.bat", "pyproject.toml", "uv.lock",
}
SOURCE_DIRS = {"src", "packaging", "docs/images"}
EXCLUDED_PARTS = {
    "__pycache__", "tests", "test", "tools", "data", ".git", ".venv", "venv",
    "build", "dist", "release",
}


def included(name):
    relative = Path(name)
    return name in TOP_LEVEL or any(
        relative.is_relative_to(directory) for directory in SOURCE_DIRS
    )


def main():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    if (ROOT / ".git").exists():
        raw = subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT,
        )
        deleted = subprocess.check_output(["git", "ls-files", "--deleted", "-z"], cwd=ROOT)
        names = sorted(set(raw.decode("utf-8").split("\0"))
                       - set(deleted.decode("utf-8").split("\0")) - {""})
    else:
        # The published source ZIP has no Git metadata and must also build.
        names = sorted({
            file.relative_to(ROOT).as_posix()
            for directory in SOURCE_DIRS for file in (ROOT / directory).rglob("*")
            if file.is_file()
        } | {name for name in TOP_LEVEL if (ROOT / name).is_file()})
    files = []
    for name in names:
        relative = Path(name)
        if not included(name):
            continue
        if any(part.lower() in EXCLUDED_PARTS for part in relative.parts):
            continue
        if relative.name == ".env" or relative.name.startswith(".env."):
            continue
        if (relative.parent == Path("packaging")
                and relative.name.startswith(("benchmark_", "check_"))):
            continue
        if relative.suffix.lower() in {".dll", ".pyd", ".exe", ".pyc", ".dmp", ".log", ".tmp"}:
            continue
        file = ROOT / relative
        if file.is_symlink() or not file.resolve().is_relative_to(ROOT) or not file.is_file():
            raise ValueError(f"Invalid source file: {name}")
        files.append((relative, file))
    if not files:
        raise RuntimeError("No source files found")
    release = ROOT / "release" / f"v{version}"
    release.mkdir(parents=True, exist_ok=True)
    archive = release / f"LinJie-StageController-{version}-source.zip"
    temporary = archive.with_suffix(".zip.tmp")
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for relative, file in files:
            bundle.write(file, f"LinJie-StageController-{version}/{relative.as_posix()}")
    with zipfile.ZipFile(temporary) as bundle:
        if bundle.testzip() is not None:
            raise RuntimeError("Source ZIP integrity check failed")
    temporary.replace(archive)
    manifest = "\n".join(
        f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {relative.as_posix()}"
        for relative, file in files
    ) + "\n"
    (release / "SOURCE_FILES.sha256").write_text(manifest, encoding="utf-8")
    print(f"Source: {archive} ({len(files)} files)")


if __name__ == "__main__":
    main()
