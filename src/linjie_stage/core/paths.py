"""所有应用数据和缓存跟随安装目录，不依赖启动时的工作目录。"""

import os
import sys
import tempfile
from pathlib import Path


def data_directory(override: Path | None = None) -> Path:
    if override is not None:
        return override.expanduser().resolve()
    base = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parents[3]
    )
    return base / "data"


def configure_cache(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    cache = directory / "cache"
    for child in ("qml", "temp"):
        (cache / child).mkdir(parents=True, exist_ok=True)
    os.environ["QML_DISK_CACHE_PATH"] = str(cache / "qml")
    # 禁止 Qt 自动向系统缓存目录写图形管线缓存；运行时仍使用内存缓存。
    os.environ["QT_DISABLE_SHADER_DISK_CACHE"] = "1"
    os.environ["TEMP"] = os.environ["TMP"] = str(cache / "temp")
    tempfile.tempdir = str(cache / "temp")
    sys.dont_write_bytecode = True
