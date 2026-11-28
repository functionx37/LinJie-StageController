"""Wait for owned child processes while allowing the shutdown UI to repaint."""

from PySide6.QtCore import QEventLoop, QProcess, QTimer


def wait_for_process(process, timeout_ms):
    if process.state() == QProcess.NotRunning:
        return True
    loop = QEventLoop()
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)
    process.finished.connect(loop.quit)
    try:
        timeout.start(timeout_ms)
        loop.exec(QEventLoop.ExcludeUserInputEvents)
    finally:
        timeout.stop()
        process.finished.disconnect(loop.quit)
    return process.state() == QProcess.NotRunning
