"""PowerPoint STA worker. Only JSON and thumbnail paths cross the local pipe."""

import hashlib
import json
import os
import shutil
import time
import zipfile
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree


def hide_taskbar_button(hwnd):
    """Omit the captured show and clear Office's earlier fullscreen shell marking."""
    import ctypes
    from uuid import UUID

    clsid = ctypes.create_string_buffer(UUID("56fdf344-fd6d-11d0-958a-006097c9a090").bytes_le)
    iid = ctypes.create_string_buffer(UUID("602d4995-b13a-429b-a66e-1935e44f4317").bytes_le)
    interface = ctypes.c_void_p()
    result = ctypes.OleDLL("ole32").CoCreateInstance(
        clsid, None, 1, iid, ctypes.byref(interface),
    )
    if result != 0:
        raise OSError("无法连接 Windows 任务栏")
    table = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    call = ctypes.WINFUNCTYPE
    try:
        result = call(ctypes.c_long, ctypes.c_void_p)(table[3])(interface)
        if result < 0:
            raise OSError("无法初始化 Windows 任务栏")
        result = call(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int)(
            table[8]
        )(interface, hwnd, 0)  # ITaskbarList2::MarkFullscreenWindow(FALSE)
        if result < 0:
            raise OSError("无法清除 PowerPoint 全屏标记")
        result = call(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)(table[5])(interface, hwnd)
        if result < 0:
            raise OSError("无法隐藏 PowerPoint 任务栏入口")
    finally:
        call(ctypes.c_ulong, ctypes.c_void_p)(table[2])(interface)


def office_busy(error):
    return getattr(error, "hresult", None) in (-2147418111, -2147417846)


def view_not_ready(error):
    if not isinstance(error, AttributeError):
        return False
    detail = str(error)
    return detail.rsplit(".", 1)[-1] in {
        "Slide", "Shapes", "SlideID", "SlideIndex", "State",
    } or detail.endswith(".State' can not be set.")


def set_view_state(view, state):
    """Avoid redundant writes and preserve COM HRESULTs hidden by dynamic setattr.

    pywin32's dynamic setter can swallow a busy COM error and replace it with
    AttributeError("Property '<unknown>.State' can not be set."). Explicit
    PROPERTYPUT keeps the real error available to the worker's retry policy.
    """
    if int(view.State) == state:
        return
    import pythoncom

    dispatch = view._oleobj_
    dispatch.Invoke(dispatch.GetIDsOfNames("State"), 0,
                    pythoncom.DISPATCH_PROPERTYPUT, 0, state)


def read_presentation_metadata(deck, path, *, timeout=8, pump=None):
    """Read a complete metadata snapshot before making a new deck current.

    Open XML files already contain reliable page dimensions. Older binary PPT
    files use COM, whose properties can be temporarily unavailable just after
    Presentations.Open. Retry those reads in the STA worker, not the GUI thread.
    """
    aspect = None
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as package:
            root = ElementTree.fromstring(package.read("ppt/presentation.xml"))
        size = root.find("{*}sldSz")
        if size is not None:
            width, height = int(size.attrib["cx"]), int(size.attrib["cy"])
            if width <= 0 or height <= 0:
                raise ValueError("PPT 页面尺寸无效")
            aspect = width / height
    if pump is None:
        import pythoncom

        pump = pythoncom.PumpWaitingMessages
    deadline = time.monotonic() + timeout
    transient_properties = {"Slides", "Count", "Item", "SlideID", "PageSetup",
                            "SlideWidth", "SlideHeight"}
    while True:
        try:
            slides = deck.Slides
            count = int(slides.Count)
            if count < 1:
                raise ValueError("PPT 没有可放映的幻灯片")
            if aspect is None:
                page = deck.PageSetup
                width, height = float(page.SlideWidth), float(page.SlideHeight)
                if width <= 0 or height <= 0:
                    raise ValueError("PPT 页面尺寸无效")
                aspect = width / height
            rows = []
            for index in range(1, count + 1):
                slide = slides.Item(index)
                slide_id = int(slide.SlideID)
                title = ""
                try:
                    if slide.Shapes.HasTitle:
                        title = slide.Shapes.Title.TextFrame.TextRange.Text.replace("\r", " ")
                except Exception:
                    pass
                rows.append({"index": index, "id": slide_id,
                             "title": title or f"幻灯片 {index}", "thumbnail": ""})
            return rows, aspect
        except Exception as error:
            pending = (isinstance(error, AttributeError)
                       and str(error).rsplit(".", 1)[-1] in transient_properties)
            if not (pending or office_busy(error)) or time.monotonic() >= deadline:
                raise
            pump()
            time.sleep(.05)


def current_media_players(window):
    """Media discovery is optional while Office constructs/replaces a slide."""
    if window is None:
        return
    try:
        view = window.View
        slide = view.Slide
        shapes = slide.Shapes
        count = shapes.Count
        slide_id = int(slide.SlideID)
    except Exception as error:
        if view_not_ready(error) or office_busy(error):
            return
        raise
    for index in range(1, count + 1):
        try:
            shape = shapes.Item(index)
            if shape.Type == 16:
                yield (slide_id, int(shape.Id)), view.Player(shape.Id)
        except Exception:
            continue


def close_owned_presentation(deck):
    """Close only our disposable copy, including its show, without an Exit save prompt.

    WithWindow=False presentations may close as soon as SlideShowView.Exit runs;
    setting Saved afterwards is too late (and the COM object may no longer exist).
    """
    if deck is not None:
        import pythoncom

        deadline = time.monotonic() + 1
        while True:
            try:
                deck.Saved = -1
                deck.Close()
                return
            except Exception as error:
                if not office_busy(error) or time.monotonic() >= deadline:
                    raise
                pythoncom.PumpWaitingMessages()
                time.sleep(.05)


def resume_media_players(players, pending, attempts=None):
    """Keep resume requests until the native player reports playback, including busy errors."""
    for identity, player in players:
        if identity not in pending:
            continue
        try:
            state = int(player.State)
            if state in (0, 2):
                pending.discard(identity)
                if attempts is not None:
                    attempts.pop(identity, None)
            elif state == 1 and (attempts is None or
                                 time.monotonic() - attempts.get(identity, 0) >= 1):
                player.Play()
                if attempts is not None:
                    attempts[identity] = time.monotonic()
        except Exception:
            pass


def slide_media(window, width, height, layouts, *, view=None, slide_id=None, players=None):
    """Return media hit areas and native player state in slide-relative coordinates."""
    rows = []
    if window is None:
        return rows
    try:
        if view is None:
            view = window.View
        if slide_id is None or slide_id not in layouts:
            slide = view.Slide
            current_id = int(slide.SlideID)
            if slide_id is not None and slide_id != current_id:
                return rows  # A transition must not cache the incoming layout under the old ID.
            slide_id = current_id
        if slide_id not in layouts:
            layout = []
            shapes = slide.Shapes
            for index in range(1, shapes.Count + 1):
                shape = shapes.Item(index)
                if shape.Type == 16:
                    try:
                        duration = int(shape.MediaFormat.Length)
                    except Exception as error:
                        if office_busy(error):
                            raise
                        duration = 0  # Legacy media can play without exposing a seekable duration.
                    try:
                        volume = float(shape.MediaFormat.Volume)
                    except Exception as error:
                        if office_busy(error):
                            raise
                        volume = 1.0
                    hidden = hide_when_stopped = False
                    try:
                        hidden = int(shape.Visible) == 0
                        hide = int(shape.AnimationSettings.PlaySettings.HideWhileNotPlaying) == -1
                        if int(shape.MediaType) == 2:  # ppMediaTypeSound: Hide During Show
                            hidden = hidden or hide
                        else:
                            hide_when_stopped = hide
                    except Exception as error:
                        if office_busy(error):
                            raise
                    layout.append({
                        "slideId": slide_id, "id": int(shape.Id),
                        "x": float(shape.Left) / width, "y": float(shape.Top) / height,
                        "width": float(shape.Width) / width,
                        "height": float(shape.Height) / height,
                        "duration": duration,
                        "volume": volume,
                        "hidden": hidden, "hideWhenStopped": hide_when_stopped,
                    })
            layouts[slide_id] = layout
        for item in layouts[slide_id]:
            try:
                if players is None:
                    player = view.Player(item["id"])
                else:
                    if item["id"] not in players:
                        players[item["id"]] = view.Player(item["id"])
                    player = players[item["id"]]
            except Exception as error:
                detail = getattr(error, "excepinfo", None)
                code = (detail[5] if detail and len(detail) > 5
                        else getattr(error, "hresult", None))
                if code in (-2147024809, -2147188720):
                    # Office can drop the outgoing player during a slide change.
                    # Keep other controls and retry this shape on the next poll.
                    continue
                raise
            try:
                state, position = int(player.State), int(player.CurrentPosition)
            except Exception as error:
                if office_busy(error):
                    raise
                state, position = 3, 0
            rows.append({**item, "state": state, "position": position})
    except Exception as error:
        if not (view_not_ready(error) or office_busy(error)):
            raise
    return rows


def presentation_has_background_media(path):
    """Find sound that can keep playing after its originating shape leaves the slide."""
    if not zipfile.is_zipfile(path):
        return False
    with zipfile.ZipFile(path) as package:
        for name in package.namelist():
            if name.startswith("ppt/slides/slide") and name.endswith(".xml"):
                slide = ElementTree.fromstring(package.read(name))
                if any(node.tag.rsplit("}", 1)[-1] == "snd"
                       or (node.tag.rsplit("}", 1)[-1] == "cMediaNode"
                           and int(node.attrib.get("numSld", 1)) > 1)
                       for node in slide.iter()):
                    return True
    return False


def run_worker(server_name: str, directory: Path):
    import pythoncom
    from PySide6.QtCore import QCoreApplication, QObject, QTimer
    from PySide6.QtNetwork import QLocalSocket

    pythoncom.CoInitialize()
    application = QCoreApplication([])

    class Worker(QObject):
        def __init__(self):
            super().__init__()
            self.socket = QLocalSocket(self)
            self.socket.readyRead.connect(self.read)
            self.socket.disconnected.connect(self.shutdown)
            self.buffer = b""
            self.app = self.deck = self.window = None
            self.view = None
            self.window_guard = None
            self.path = ""
            self.generation = 0
            self.hwnd = 0
            self.taskbar_at = 0.0
            self.capture_ready = False
            self.show_started_at = 0.0
            self.retry_commands = []
            self.active = False
            self.paused_media = set()
            self.resume_attempts = {}
            self.user_paused_media = set()
            self.media_rows = []
            self.media_layouts = {}
            self.media_handles = {}
            self.media_slide_id = None
            self.has_background_media = False
            self.slide_size = None
            self.resume_at = 0.0
            self.rows = []
            self._aspect = 16 / 9
            self.thumbnails = []
            self.scan_at = self.state_at = 0.0
            self.editor_scan_at = self.thumbnail_at = 0.0
            self.stamp = self.pending_stamp = None
            self.editor_signature = None
            self.working_path = None
            self.changed_at = 0.0
            self.busy_since = 0.0
            self.closing = False
            self.cache = directory / "cache" / "ppt" / uuid4().hex
            self.cache.mkdir(parents=True, exist_ok=True)
            self.timer = QTimer(self)
            self.timer.setInterval(80)
            self.timer.timeout.connect(self.tick)
            self.socket.connectToServer(server_name)
            if not self.socket.waitForConnected(5000):
                QTimer.singleShot(0, self.shutdown)
            self.timer.start()

        def send(self, kind, **values):
            message = {"type": kind, "generation": self.generation, **values}
            self.socket.write((json.dumps(message, ensure_ascii=False) + "\n").encode())
            self.socket.flush()

        def read(self):
            self.buffer += bytes(self.socket.readAll())
            while b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                message = json.loads(line)
                if self.retry_commands and message.get("action") in {"next", "previous", "media"}:
                    self.retry_commands.append(message)
                    continue
                try:
                    self.command(message)
                except Exception as error:
                    if (self.view_starting(error) or office_busy(error)) and message.get(
                        "action"
                    ) in {"open", "next", "previous", "media"}:
                        self.retry_commands.append(message)
                    else:
                        self.send("error", generation=message.get("generation", self.generation),
                                  message=self.error_text(error))

        def view_starting(self, error):
            return (view_not_ready(error)
                    and time.monotonic() - self.show_started_at < 8)

        @staticmethod
        def error_text(error):
            detail = str(error)
            if office_busy(error):
                return "PowerPoint 暂时无法接收操作，请关闭其提示窗口后重试"
            if "Invalid class" in detail or "无效的类" in detail or "-2147221005" in detail:
                return "无法启动 Microsoft PowerPoint，请确认已安装并完成首次启动设置"
            return "PowerPoint 操作失败，请检查文件或提示窗口后重试：" + detail[:240]

        def file_stamp(self):
            stat = Path(self.path).stat()
            return stat.st_mtime_ns, stat.st_size

        def close_deck(self):
            # Do not discard the reference if Office rejects Close while busy.
            close_owned_presentation(self.deck)
            if self.window_guard:
                self.window_guard.close()
                self.window_guard = None
            self.window = None
            self.view = None
            self.hwnd = 0
            self.deck = None
            self.media_rows = []
            self.media_layouts.clear()
            self.media_handles.clear()
            self.media_slide_id = None
            self.user_paused_media.clear()
            self.resume_attempts.clear()
            self.slide_size = None

        @staticmethod
        def signature(path):
            if zipfile.is_zipfile(path):
                with zipfile.ZipFile(path) as package:
                    return tuple(sorted((i.filename, i.CRC, i.file_size)
                                        for i in package.infolist()
                                        if i.filename.startswith("ppt/")
                                        and i.filename not in ("ppt/viewProps.xml",
                                                               "ppt/presProps.xml")))
            return hashlib.sha256(Path(path).read_bytes()).digest()

        def editor_snapshot(self, path):
            import win32com.client

            applications = [self.app]
            try:
                applications.append(win32com.client.GetActiveObject("PowerPoint.Application"))
            except Exception:
                pass
            expected = os.path.normcase(str(Path(path).resolve()))
            for instance in applications:
                if instance is None:
                    continue
                try:
                    for index in range(1, instance.Presentations.Count + 1):
                        document = instance.Presentations.Item(index)
                        if (os.path.normcase(str(Path(document.FullName).resolve())) == expected
                                and not document.Saved):
                            snapshot = self.cache / ("editor-" + uuid4().hex + Path(path).suffix)
                            document.SaveCopyAs(str(snapshot))
                            return snapshot
                except Exception:
                    continue
            return None

        def open(self, path, generation, snapshot=None):
            import win32com.client

            if self.app is None:
                self.app = win32com.client.DispatchEx("PowerPoint.Application")
            if snapshot is None:
                snapshot = self.editor_snapshot(path)
            working = self.cache / ("deck-" + uuid4().hex + Path(path).suffix)
            try:
                shutil.copyfile(snapshot or path, working)
            finally:
                if snapshot is not None:
                    snapshot.unlink(missing_ok=True)
            signature = self.signature(working)
            has_background_media = presentation_has_background_media(working)
            security = self.app.AutomationSecurity
            try:
                self.app.AutomationSecurity = 3
                new_deck = self.app.Presentations.Open(str(working), -1, 0, 0)
            finally:
                self.app.AutomationSecurity = security
            previous = self.working_path
            try:
                rows, aspect = read_presentation_metadata(new_deck, working)
                self.close_deck()
            except Exception:
                close_owned_presentation(new_deck)
                raise
            if path != self.path:
                self.paused_media.clear()
            self.deck = new_deck
            self.path = path
            self.generation = generation
            self.working_path = working
            self.editor_signature = signature
            self.rows, self._aspect = rows, aspect
            self.has_background_media = has_background_media
            if previous is not None:
                try:
                    previous.unlink(missing_ok=True)
                except OSError:
                    pass
            self.stamp = self.file_stamp()
            self.pending_stamp = None
            self.thumbnails = list(range(1, len(self.rows) + 1))
            self.send("slides", rows=self.rows, aspect=self.aspect())

        def aspect(self):
            return self._aspect

        def media_players(self):
            return current_media_players(self.window)

        def activate(self, active):
            self.active = bool(active)
            # Do not pause a renderer still constructing its first frame. Some
            # Office builds reject State writes during Run(), even after HWND exists.
            if self.window is None or not self.capture_ready:
                return
            if self.active:
                set_view_state(self.window.View, 1)
                self.resume_at = time.monotonic()
                self.resume_media()
            else:
                set_view_state(self.window.View, 2)
                for identity, player in self.media_players():
                    try:
                        if player.State == 0:  # ppPlaying
                            player.Pause()
                            self.paused_media.add(identity)
                            self.resume_attempts.pop(identity, None)
                    except Exception:
                        pass
                set_view_state(self.window.View, 2)

        def resume_media(self):
            # PowerPoint may acknowledge the slide show before a media player is ready.
            # Retain the resume request until playback actually starts, including COM busy errors.
            if not self.active or not self.paused_media or self.window is None:
                return
            try:
                slide_id = int(self.window.View.Slide.SlideID)
            except Exception as error:
                if view_not_ready(error) or office_busy(error):
                    return
                raise
            self.paused_media.intersection_update(
                {identity for identity in self.paused_media if identity[0] == slide_id}
            )
            resume_media_players(self.media_players(), self.paused_media, self.resume_attempts)

        def keep_running(self):
            # Office can pause a show after another desktop window takes focus.
            # Our active flag, not native foreground focus, owns playback state.
            if (self.active and self.capture_ready and self.window is not None
                    and self.window.View.State == 2):
                for identity, player in self.media_players():
                    try:
                        if player.State == 1 and identity not in self.user_paused_media:
                            self.paused_media.add(identity)
                    except Exception:
                        continue
                set_view_state(self.window.View, 1)
                self.resume_media()

        def park(self):
            import win32api
            import win32con
            import win32gui


            if self.capture_ready and time.monotonic() - self.taskbar_at > 2:
                try:
                    hide_taskbar_button(self.hwnd)
                    self.taskbar_at = time.monotonic()
                except OSError:
                    pass  # Explorer may be restarting; retry without disrupting playback.
            bounds = win32gui.GetWindowRect(self.hwnd)
            left = win32api.GetSystemMetrics(76) - (bounds[2] - bounds[0]) - 100
            if bounds[0] != left:
                win32gui.SetWindowPos(
                    self.hwnd, win32con.HWND_BOTTOM, left, bounds[1], 0, 0,
                    win32con.SWP_NOACTIVATE | win32con.SWP_NOSIZE,
                )

        def start_show(self, slide=0, click=None):
            import win32api
            import win32con
            import win32gui

            if self.window is None:
                self.capture_ready = False
                self.taskbar_at = 0.0
                before = []
                win32gui.EnumWindows(lambda hwnd, _: before.append(hwnd), None)
                foreground = win32gui.GetForegroundWindow()
                settings = self.deck.SlideShowSettings
                # The speaker renderer keeps animating off-screen; browsed-window mode does not.
                settings.ShowType = 1
                settings.RangeType = 1
                settings.StartingSlide = 1
                settings.EndingSlide = self.deck.Slides.Count
                settings.ShowPresenterView = 0
                settings.AdvanceMode = 1
                settings.ShowWithAnimation = -1
                self.deck.Slides.Item(self.deck.Slides.Count).SlideShowTransition.AdvanceOnClick = 0
                # Show settings dirty even a read-only cache copy. Mark it disposable
                # before Run/Exit or a user closing the native show can open Save As.
                self.deck.Saved = -1
                self.show_started_at = time.monotonic()
                from .ppt_window import ShowWindowGuard

                guard = None
                with ExitStack() as protection:
                    try:
                        if os.environ.get("LINJIE_PPT_GUARD") != "0":
                            guard = protection.enter_context(
                                ShowWindowGuard(self.working_path.stem, self.aspect()))
                    except OSError as error:
                        self.send("startup", stage="guard_unavailable", reason=str(error))
                    self.window_guard = guard
                    self.window = settings.Run()
                self.view = self.window.View
                self.send("startup", stage="run_returned",
                          intercepted=guard.intercepted if guard else 0,
                          first_shows=guard.shows if guard else 0,
                          visible_violations=guard.violations if guard else None,
                          elapsed=time.monotonic() - self.show_started_at)
                self.deck.Saved = -1
                candidates = []
                win32gui.EnumWindows(
                    lambda hwnd, _: candidates.append(hwnd)
                    if hwnd not in before and win32gui.GetClassName(hwnd) == "screenClass"
                    and self.deck.Name in win32gui.GetWindowText(hwnd)
                    else None, None,
                )
                if not candidates:
                    raise RuntimeError("无法找到本次放映窗口，请先结束该 PPT 的其他放映")
                self.hwnd = candidates[0]
                from .output import prevent_shell_fullscreen

                prevent_shell_fullscreen(self.hwnd)
                style = win32gui.GetWindowLong(self.hwnd, win32con.GWL_EXSTYLE)
                win32gui.SetWindowLong(
                    self.hwnd, win32con.GWL_EXSTYLE,
                    (style & ~(win32con.WS_EX_TOPMOST | win32con.WS_EX_APPWINDOW
                               | win32con.WS_EX_TOOLWINDOW | win32con.WS_EX_NOACTIVATE)),
                )
                width = 1920
                height = round(width / self.aspect())
                left = win32api.GetSystemMetrics(76) - width - 100
                win32gui.SetWindowPos(
                    self.hwnd, win32con.HWND_BOTTOM, left, 0, width, height,
                    win32con.SWP_NOACTIVATE,
                )
                if foreground and win32gui.IsWindow(foreground):
                    try:
                        win32gui.SetForegroundWindow(foreground)
                    except Exception:
                        pass
                self.send("window", hwnd=self.hwnd)
            view = self.window.View
            if slide:
                view.GotoSlide(max(1, min(slide, self.deck.Slides.Count)), -1)
                if click is not None:
                    view.GotoClick(min(max(0, click), view.GetClickCount()))
            self.activate(self.active)
            self.state()

        def command(self, message):
            action = message["action"]
            if action == "close":
                self.shutdown()
                return
            if action == "open":
                path = str(Path(message["path"]).resolve())
                new_deck = path != self.path or self.deck is None
                if new_deck:
                    self.open(path, message["generation"])
                if message.get("show"):
                    self.active = True
                elif new_deck:
                    self.active = False
                # Preload the real show and WGC source once, paused off-screen.
                # Ordinary switches subsequently use only the active command.
                self.start_show(int(message.get("slide", 0)))
                if message.get("show"):
                    self.send("shown")
            elif action == "active":
                if not message["value"]:
                    self.retry_commands.clear()
                self.activate(message["value"])
                self.state()
            elif action == "park" and self.hwnd:
                self.capture_ready = True
                self.park()
                self.activate(self.active)
            elif action in ("next", "previous") and self.window is not None:
                self.keep_running()
                view = self.window.View
                index = int(view.Slide.SlideIndex)
                if action == "next":
                    click = view.GetClickIndex()
                    has_animation = click == -1 or 0 <= click < view.GetClickCount()
                    if index < self.deck.Slides.Count or has_animation:
                        view.Next()
                    elif self.active:
                        self.send("ended")
                elif index > 1 or view.GetClickIndex() > 0:
                    view.Previous()
                self.state_after_input()
            elif action == "jump" and self.window is not None:
                self.start_show(int(message["slide"]))
            elif action == "media" and self.active and self.window is not None:
                view = self.window.View
                slide_id, shape_id = int(message["slideId"]), int(message["id"])
                if int(view.Slide.SlideID) != slide_id:
                    return  # A delayed seek must never control media on the next slide.
                identity = (slide_id, shape_id)
                player = next((player for key, player in self.media_players()
                               if key == identity), None)
                if player is None:
                    return
                operation = message["operation"]
                self.paused_media.discard(identity)
                self.resume_attempts.pop(identity, None)
                if operation == "play":
                    self.user_paused_media.discard(identity)
                    set_view_state(view, 1)
                    player.Play()
                elif operation == "pause":
                    self.user_paused_media.add(identity)
                    player.Pause()
                elif operation == "seek":
                    player.CurrentPosition = max(0, int(message["value"]))
                elif operation == "volume":
                    shapes = view.Slide.Shapes
                    for index in range(1, shapes.Count + 1):
                        shape = shapes.Item(index)
                        if int(shape.Id) == shape_id:
                            level = max(0, min(1000, int(message["value"]))) / 1000
                            shape.MediaFormat.Volume = level
                            volume = float(shape.MediaFormat.Volume)
                            for row in self.media_layouts.get(slide_id, []):
                                if row["id"] == shape_id:
                                    row["volume"] = volume
                            break
                self.state_after_input()
            elif action == "refresh" and self.deck is not None:
                self.thumbnails = list(range(1, len(self.rows) + 1))

        def state_after_input(self):
            # The input has succeeded. A busy progress read must not queue that
            # input again and turn one previous click into two backward steps.
            try:
                self.state()
            except Exception as error:
                if office_busy(error) or view_not_ready(error):
                    self.send("heartbeat")
                else:
                    raise

        def state(self):
            if self.window is not None:
                view = self.view
                index = int(view.Slide.SlideIndex)
                slide_id = self.rows[index - 1]["id"]
                if slide_id != self.media_slide_id:
                    self.media_handles.clear()
                    self.user_paused_media.clear()
                    self.media_slide_id = slide_id
                if self.slide_size is None:
                    width = float(self.deck.PageSetup.SlideWidth)
                    self.slide_size = width, width / self.aspect()
                self.media_rows = slide_media(
                    self.window, *self.slide_size, self.media_layouts,
                    view=view, slide_id=slide_id, players=self.media_handles,
                )
                self.send("state", index=index,
                          click=int(view.GetClickIndex()), count=len(self.rows),
                          mediaControls=self.media_rows)
            else:
                self.send("heartbeat")

        def thumbnail(self):
            from PySide6.QtCore import QUrl

            index = self.thumbnails[0]
            if index > self.deck.Slides.Count:
                self.thumbnails.pop(0)
                return
            slide = self.deck.Slides.Item(index)
            target = self.cache / f"incoming-{index}.png"
            slide.Export(str(target), "PNG", 640, round(640 / self.aspect()))
            digest = hashlib.sha256(target.read_bytes()).hexdigest()[:16]
            final = self.cache / f"{slide.SlideID}-{digest}.png"
            if final.exists():
                target.unlink(missing_ok=True)
            else:
                target.replace(final)
            self.rows[index - 1]["thumbnail"] = QUrl.fromLocalFile(str(final)).toString()
            self.send("thumbnail", row=self.rows[index - 1])
            self.thumbnails.pop(0)

        def sync_file(self, now):
            snapshot = None
            # SaveCopyAs and slide.Export run on Office's renderer thread. During
            # embedded playback they can stall audio and deactivate the show.
            if not (self.active and (self.has_background_media or self.media_rows)) and (
                now - self.editor_scan_at >= 5
            ):
                self.editor_scan_at = now
                snapshot = self.editor_snapshot(self.path)
            if snapshot is not None:
                signature = self.signature(snapshot)
                if signature == self.editor_signature:
                    snapshot.unlink(missing_ok=True)
                    snapshot = None
                else:
                    self.reload(snapshot)
                    return
            stamp = self.file_stamp()
            if stamp == self.stamp:
                self.pending_stamp = None
                return
            if stamp != self.pending_stamp:
                self.pending_stamp = stamp
                self.changed_at = now
                return
            if now - self.changed_at < .8:
                return
            self.reload()

        def reload(self, snapshot=None):
            index = click = 0
            slide_id = None
            media = {}
            showing = self.window is not None
            if showing:
                view = self.window.View
                index, click = int(view.Slide.SlideIndex), int(view.GetClickIndex())
                slide_id = int(view.Slide.SlideID)
                for identity, player in self.media_players():
                    try:
                        media[identity] = (int(player.CurrentPosition), int(player.State))
                    except Exception:
                        pass
            path, generation = self.path, self.generation
            self.send("reloading")
            self.open(path, generation, snapshot)
            if showing:
                index = next((r["index"] for r in self.rows if r["id"] == slide_id), index)
                self.start_show(index, click)
                for identity, player in self.media_players():
                    if identity in media:
                        try:
                            position, state = media[identity]
                            player.CurrentPosition = position
                            if self.active and state == 0:
                                self.paused_media.add(identity)
                                player.Play()
                            else:
                                player.Pause()
                                if state == 0 or identity in self.paused_media:
                                    self.paused_media.add(identity)
                        except Exception:
                            pass
            self.send("updated")

        def tick(self):
            pythoncom.PumpWaitingMessages()
            now = time.monotonic()
            try:
                if self.retry_commands:
                    message = self.retry_commands[0]
                    self.command(message)
                    self.retry_commands.pop(0)
                if self.hwnd:
                    import win32gui

                    if not win32gui.IsWindow(self.hwnd):
                        self.window = None
                        self.hwnd = 0
                    else:
                        self.park()
                if now - self.state_at >= .5:
                    self.state_at = now
                    self.keep_running()
                    self.state()
                if now - self.resume_at >= .25:
                    self.resume_at = now
                    if self.active:
                        self.resume_media()
                    elif self.window is not None:
                        # Media can become ready after the initial warmup pause.
                        self.activate(False)
                if self.deck is not None and now - self.scan_at >= 1.2:
                    self.scan_at = now
                    self.sync_file(now)
                if (self.thumbnails and self.deck is not None
                        and not (self.active and (self.has_background_media or self.media_rows))
                        and now - self.thumbnail_at >= (1 if self.active else .25)):
                    self.thumbnail_at = now
                    self.thumbnail()
                self.busy_since = 0.0
            except FileNotFoundError:
                # Keep the loaded show if an editor temporarily replaces the source during save.
                pass
            except Exception as error:
                if self.view_starting(error):
                    self.send("heartbeat")
                    return
                if office_busy(error):
                    # A busy Office call is not a failed document. Retry on the next
                    # tick, retain thumbnail work, and avoid a toast every 80 ms.
                    self.send("heartbeat")
                    if not self.busy_since:
                        self.busy_since = now
                    elif now - self.busy_since >= 5:
                        self.send("error", message=self.error_text(error))
                        self.busy_since = now
                    return
                self.retry_commands.clear()
                self.thumbnails.clear()
                self.send("error", message=self.error_text(error))

        def shutdown(self):
            if self.closing:
                return
            self.closing = True
            self.timer.stop()
            try:
                self.close_deck()
            except Exception as error:
                self.send("error", message=self.error_text(error))
            if self.app is not None:
                try:
                    if self.app.Presentations.Count == 0:
                        self.app.Quit()
                except Exception:
                    pass
            self.app = None
            for cached in self.cache.iterdir():
                try:
                    if cached.is_file():
                        cached.unlink()
                except OSError:
                    pass
            try:
                self.cache.rmdir()
            except OSError:
                pass
            application.quit()

    worker = Worker()
    try:
        application.exec()
    finally:
        worker.shutdown()
        pythoncom.CoUninitialize()
