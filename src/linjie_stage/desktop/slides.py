"""在独立进程中通过 PowerPoint/WPS 导出首张幻灯片，不阻塞界面。"""

import base64
import os
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from .process import wait_for_process

SLIDE_EXTENSIONS = {".ppt", ".pptx", ".pptm", ".pps", ".ppsx", ".ppsm"}
SLIDE_FILTER = "幻灯片 (" + " ".join("*" + s for s in sorted(SLIDE_EXTENSIONS)) + ")"

# 路径通过环境变量传入，避免文件名被 PowerShell 当成命令解析。
EXPORT_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$app = $null; $deck = $null; $slides = $null; $slide = $null
$empty = $false; $security = $null
try {
    foreach ($id in @('PowerPoint.Application', 'KWPP.Application')) {
        try { $app = New-Object -ComObject $id; break } catch { }
    }
    if ($null -eq $app) { throw 'NO_SLIDE_APP' }
    $empty = $app.Presentations.Count -eq 0
    $security = $app.AutomationSecurity
    $app.AutomationSecurity = 3
    $deck = $app.Presentations.Open($env:LINJIE_SLIDE_SOURCE, -1, 0, 0)
    $slides = $deck.Slides
    if ($slides.Count -lt 1) { throw 'EMPTY_DECK' }
    $slide = $slides.Item(1)
    $width = 1920
    $height = [int][Math]::Round($width * $deck.PageSetup.SlideHeight / $deck.PageSetup.SlideWidth)
    $slide.Export($env:LINJIE_SLIDE_TARGET, 'PNG', $width, $height)
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
} finally {
    if ($null -ne $slide) { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($slide) }
    if ($null -ne $slides) { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($slides) }
    if ($null -ne $deck) {
        $deck.Close()
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($deck)
    }
    if ($null -ne $app) {
        if ($null -ne $security) { $app.AutomationSecurity = $security }
        if ($empty -and $app.Presentations.Count -eq 0) { $app.Quit() }
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
    }
}
"""


class SlideImageImporter(QObject):
    changed = Signal()
    ready = Signal(str, str)
    failed = Signal(str)

    def __init__(self, directory: Path, parent=None):
        super().__init__(parent)
        self.directory = directory
        self.process = None
        self.source = ""
        self.target = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._timeout)

    @property
    def busy(self):
        return self.process is not None

    def start(self, source: str):
        if self.busy:
            return
        from PySide6.QtCore import QProcessEnvironment

        cache = self.directory / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        self.target = cache / f"slide-{uuid4().hex}.png"
        self.source = source
        process = QProcess(self)
        self.process = process
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("LINJIE_SLIDE_SOURCE", source)
        environment.insert("LINJIE_SLIDE_TARGET", str(self.target))
        process.setProcessEnvironment(environment)
        process.finished.connect(self._finished)
        process.errorOccurred.connect(self._error)
        powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / (
            "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        command = base64.b64encode(EXPORT_SCRIPT.encode("utf-16-le")).decode("ascii")
        self.timer.start(90000)
        self.changed.emit()
        process.start(str(powershell), [
            "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-STA",
            "-EncodedCommand", command,
        ])

    def _finished(self, code, status):
        if not self.process:
            return
        error = bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace")
        if code == 0 and status == QProcess.NormalExit and self.target.is_file():
            self.ready.emit(self.source, str(self.target))
        elif "NO_SLIDE_APP" in error:
            self.failed.emit(
                "未能启动 PowerPoint 或 WPS 演示，请确认已安装且可正常打开，或直接选择图片"
            )
        else:
            self.failed.emit("PPT 首页读取失败，请检查文件是否可正常打开，或直接选择图片")
        self._reset()

    def _error(self, error):
        if error == QProcess.FailedToStart:
            self.failed.emit("无法启动 PPT 图片转换，请直接选择图片")
            self._reset()

    def _timeout(self):
        self._stop()
        self.failed.emit("PPT 首页读取超时，请关闭文件的提示窗口后重试，或直接选择图片")

    def _reset(self):
        self.timer.stop()
        if self.process:
            self.process.deleteLater()
            self.process = None
        if self.target:
            self.target.unlink(missing_ok=True)
            self.target = None
        self.changed.emit()

    def _stop(self):
        if self.process:
            self.process.finished.disconnect(self._finished)
            self.process.errorOccurred.disconnect(self._error)
            self.process.kill()
            wait_for_process(self.process, 1500)
        self._reset()

    def close(self):
        self._stop()
