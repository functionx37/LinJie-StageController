"""Windows 应用入口；--worker 分支用于内置互动服务。"""

import argparse
import sys
import time
from pathlib import Path


def main():
    started = time.monotonic()
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--ppt-worker", default="")
    parser.add_argument("--qq", action="store_true")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--health-worker", type=Path)
    args = parser.parse_args()
    if args.health_worker:
        from .diagnostics import run_health_worker

        run_health_worker(args.health_worker)
        return
    from linjie_stage.core.paths import configure_cache, data_directory

    directory = data_directory(args.data_dir)
    configure_cache(directory)
    if args.ppt_worker:
        from .ppt_worker import run_worker

        run_worker(args.ppt_worker, directory)
        return
    if args.worker:
        try:
            from linjie_stage.bot.worker import run_worker

            run_worker(directory, args.port, args.qq)
        except Exception as error:
            from loguru import logger

            # Let the desktop handle the worker exit without a packaged crash dialog.
            logger.error("互动服务启动失败（{}）", type(error).__name__)
            raise SystemExit(1) from None
        return

    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtGui import QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWebEngineQuick import QtWebEngineQuick
    from PySide6.QtWidgets import QApplication

    QQuickStyle.setStyle("Basic")
    QtWebEngineQuick.initialize()
    app = QApplication([sys.argv[0]])
    app.setOrganizationName("LinJie")
    app.setApplicationName("StageController")
    app.setApplicationDisplayName("临界 · Stage Controller")
    app.setQuitOnLastWindowClosed(True)
    qml = Path(__file__).parent / "qml"
    brand_icon = QIcon(str(qml / "icons" / "brand.ico"))
    app.setWindowIcon(brand_icon)
    # 一个配置目录只允许一个场控，避免两个后台实例同时拥有抽奖状态。
    from PySide6.QtCore import QLockFile

    lock = QLockFile(str(directory / "desktop.lock"))
    if not lock.tryLock(100):
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(None, "临界", "中控软件已经在运行")
        return
    from .cache import finish_reset

    finish_reset(directory)
    configure_cache(directory)
    from .controller import Controller
    from .diagnostics import HealthMonitor

    health = HealthMonitor(directory, app, started)
    controller = Controller(directory)
    health.controller = controller
    controller.resetChanged.connect(
        lambda: health.close() if getattr(controller, "_closed", False) else None)
    health.mark("controller_ready")
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("stage", controller)
    engine.rootContext().setContextProperty("decks", controller.player)
    engine.load(QUrl.fromLocalFile(str(qml / "Main.qml")))
    if not engine.rootObjects():
        controller.close()
        raise RuntimeError("桌面界面加载失败")
    window = engine.rootObjects()[0]
    health.mark("qml_loaded")
    first_frame_seen = False

    def first_frame():
        nonlocal first_frame_seen
        if not first_frame_seen:
            first_frame_seen = True
            health.mark("window_first_frame")
            window.frameSwapped.disconnect(first_frame)

    window.frameSwapped.connect(first_frame)

    controller.player.ready.connect(lambda: health.mark("media_ready"))
    controller.ppt.shown.connect(lambda: health.mark("ppt_shown"))
    controller.service.status.connect(lambda status: health.mark("service_status", status=status))
    window.setIcon(brand_icon)
    if sys.platform == "win32":
        from .window_background import install_window_appearance

        install_window_appearance(window)
    controller.bind_windows(window, window.findChild(QQuickWindow, "stageOutput"))
    if sys.platform == "win32":
        from .display import ExtendDisplays

        # Worker/service launches and duplicate-instance attempts never change
        # topology. Qt's screenAdded/geometryChanged signals update the selector.
        extend_displays = ExtendDisplays(app)

        def extended(_result):
            controller._screens_changed()

        extend_displays.completed.connect(extended)
        QTimer.singleShot(0, extend_displays.start)
        app.aboutToQuit.connect(extend_displays.wait)
    QTimer.singleShot(300, controller.start_service)
    app.aboutToQuit.connect(controller.close)
    app.aboutToQuit.connect(health.close)
    code = app.exec()
    # QML 先释放 context，避免 Python 对象析构后仍被绑定访问。
    import shiboken6

    shiboken6.delete(engine)
    if getattr(controller, "reset_requested", False):
        lock.unlock()
        from PySide6.QtCore import QProcess

        restart_args = ["--data-dir", str(directory)]
        if not getattr(sys, "frozen", False):
            restart_args.insert(0, str(Path(__file__).resolve().parents[3] / "desktop.py"))
        QProcess.startDetached(sys.executable, restart_args)
    else:
        lock.unlock()
    sys.exit(code)


if __name__ == "__main__":
    main()
