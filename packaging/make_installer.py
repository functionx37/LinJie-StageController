"""构建独立 install.exe，并生成版本说明和 SHA256 校验文件。"""

import argparse
import hashlib
import os
import shutil
import subprocess
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRAND_ICON = ROOT / "src/linjie_stage/desktop/qml/icons/brand.ico"
NSIS_VERSION = "3.13"
NSIS_SHA256 = "ba63dffc4410ee89193e1cb5a41989991bd77c61068da17e3156d136b7b0b3d8"
INTEGRITY_MARKER = b"LINJIE-INSTALL-SHA256-v1"


def append_integrity_footer(path: Path) -> None:
    with path.open("rb+") as file:
        digest = hashlib.file_digest(file, "sha256").digest()
        file.seek(0, os.SEEK_END)
        file.write(INTEGRITY_MARKER + digest)


def compiler() -> Path:
    installed = shutil.which("makensis.exe")
    if installed:
        return Path(installed)
    tools = ROOT / ".build-tools"
    executable = tools / f"nsis-{NSIS_VERSION}" / "makensis.exe"
    if executable.is_file():
        return executable
    tools.mkdir(exist_ok=True)
    archive = tools / f"nsis-{NSIS_VERSION}.zip"
    url = f"https://downloads.sourceforge.net/project/nsis/NSIS%203/{NSIS_VERSION}/{archive.name}"
    if not archive.exists():
        subprocess.run(
            [
                "curl.exe",
                "--fail",
                "--location",
                "--retry",
                "2",
                "--max-time",
                "90",
                "--output",
                str(archive),
                url,
            ],
            check=True,
        )
    if hashlib.sha256(archive.read_bytes()).hexdigest() != NSIS_SHA256:
        raise RuntimeError("安装包编译器校验失败，请删除 .build-tools 下的 NSIS ZIP 后重试")
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            if not (tools / name).resolve().is_relative_to(tools.resolve()):
                raise RuntimeError("编译器压缩包路径无效")
        bundle.extractall(tools)
    return executable


def build_setup_ui(staging: Path) -> Path:
    framework = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319"
    csc = framework / "csc.exe"
    if not csc.is_file():
        raise RuntimeError("构建安装界面需要 Windows 内置的 .NET Framework 4.x 编译器")
    output = staging / "SetupUI.exe"
    references = ("PresentationCore.dll", "PresentationFramework.dll", "WindowsBase.dll")
    subprocess.run(
        [
            str(csc),
            "/nologo",
            "/target:winexe",
            "/platform:x64",
            "/optimize+",
            f"/out:{output}",
            f"/win32icon:{BRAND_ICON}",
            f"/resource:{BRAND_ICON},brand.ico",
            f"/resource:{ROOT / 'packaging/SetupWindow.xaml'},SetupWindow.xaml",
            *(f"/reference:{framework / 'WPF' / name}" for name in references),
            f"/reference:{framework / 'System.Xaml.dll'}",
            str(ROOT / "packaging/Setup.cs"),
            str(ROOT / "packaging/Upgrade.cs"),
            str(ROOT / "packaging/InstallData.cs"),
        ],
        cwd=ROOT,
        check=True,
    )
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--compiler", type=Path)
    parser.add_argument("--payload", type=Path, default=ROOT / "dist/LinJie-StageController")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    payload = args.payload.resolve()
    if not (payload / "LinJie-StageController.exe").is_file():
        raise RuntimeError("请先构建 Windows 程序")
    release = (args.output_dir or ROOT / "release" / f"v{version}").resolve()
    release.mkdir(parents=True, exist_ok=True)
    output = release / "install.exe"
    staging = ROOT / "build" / "installer" / f"v{version}"
    staging.mkdir(parents=True, exist_ok=True)
    staged_output = staging / "install.exe"
    setup_ui = build_setup_ui(staging)
    size_kb = (
        sum(
            f.stat().st_size
            for f in payload.rglob("*")
            if f.is_file() and f.relative_to(payload).parts[0] != "data"
        )
        // 1024
    )
    subprocess.run(
        [
            str(args.compiler or compiler()),
            "/V2",
            f"/DAPP_VERSION={version}",
            f"/DPAYLOAD={payload}",
            f"/DOUTPUT_FILE={staged_output}",
            f"/DINSTALL_SIZE={size_kb}",
            f"/DSETUP_UI={setup_ui}",
            f"/DBRAND_ICON={BRAND_ICON}",
            str(ROOT / "packaging" / "installer.nsi"),
        ],
        cwd=ROOT,
        check=True,
    )
    append_integrity_footer(staged_output)
    staged_output.replace(output)
    notes = (ROOT / "packaging" / "release-notes.md").read_text(encoding="utf-8")
    (release / "README.md").write_text(notes.replace("{{VERSION}}", version), encoding="utf-8")
    shutil.copyfile(ROOT / "LICENSE", release / "LICENSE")
    artifacts = [output]
    portable = payload.parent / "LinJie-StageController-Windows.zip"
    if portable.is_file():
        destination = release / portable.name
        shutil.copyfile(portable, destination)
        artifacts.append(destination)
    source = release / f"LinJie-StageController-{version}-source.zip"
    if source.is_file():
        artifacts.append(source)
    checksums = []
    for artifact in artifacts:
        with artifact.open("rb") as file:
            checksum = hashlib.file_digest(file, "sha256").hexdigest()
        checksums.append(f"{checksum}  {artifact.name}\n")
    (release / "SHA256SUMS.txt").write_text("".join(checksums), encoding="ascii")
    print(f"Release: {release}")
    print(f"install.exe: {output.stat().st_size / 1024**2:.1f} MB")
    if len(artifacts) > 1:
        for artifact in artifacts[1:]:
            print(f"{artifact.name}: {artifact.stat().st_size / 1024**2:.1f} MB")


if __name__ == "__main__":
    main()
