"""异步读取 Windows 快速访问中的实际文件夹，不修改资源管理器配置。"""

import json
import ntpath
import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

QUICK_ACCESS_SCRIPT = r"""$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$shell = New-Object -ComObject Shell.Application
$folder = $shell.NameSpace('shell:::{679f85cb-0220-4080-b29b-5540cc05aab6}')
if ($null -eq $folder) { exit 1 }
$entries = @($folder.Items() | ForEach-Object {
    if ($_.IsFolder -and $_.IsFileSystem -and [System.IO.Directory]::Exists($_.Path)) {
        [pscustomobject]@{ name = $_.Name; path = $_.Path }
    }
})
ConvertTo-Json -InputObject $entries -Compress
"""


def decode_shortcuts(payload: bytes) -> list[dict[str, str]]:
    try:
        entries = json.loads(payload.decode("utf-8-sig"))
    except (UnicodeError, ValueError):
        return []
    if not isinstance(entries, list):
        return []
    result, seen = [], set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        path, name = entry.get("path"), entry.get("name")
        if not isinstance(path, str) or not ntpath.isabs(path) or "\0" in path:
            continue
        key = ntpath.normcase(ntpath.normpath(path))
        if key not in seen:
            seen.add(key)
            result.append({"path": path, "name": name if isinstance(name, str) else ""})
    return result


class WindowsShortcuts(QObject):
    loaded = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(lambda _: self.timer.stop())
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(6000)
        self.timer.timeout.connect(self.cancel)

    def start(self):
        if sys.platform != "win32":
            return
        powershell = (
            Path(os.environ.get("SystemRoot", r"C:\Windows"))
            / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        self.process.start(
            str(powershell),
            [
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-Command",
                QUICK_ACCESS_SCRIPT,
            ],
        )
        self.timer.start()

    def cancel(self):
        self.timer.stop()
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            self.process.waitForFinished(100)

    def _finished(self, code, status):
        self.timer.stop()
        if code == 0 and status == QProcess.NormalExit:
            entries = decode_shortcuts(bytes(self.process.readAllStandardOutput()))
            if entries:
                self.loaded.emit(entries)
