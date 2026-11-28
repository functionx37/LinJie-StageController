"""在同一个选择窗口中添加媒体文件或素材目录。"""

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QSize, QStandardPaths, Qt, QUrl
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit, QListView, QSplitter, QTreeView

from linjie_stage.stage.media import MEDIA_EXTENSIONS

from .windows_shortcuts import WindowsShortcuts


class MediaPicker(QFileDialog):
    def __init__(self):
        super().__init__(None, "添加素材：选择文件或文件夹")
        self.paths = []
        self.setOption(QFileDialog.DontUseNativeDialog)
        self.setOption(QFileDialog.HideNameFilterDetails)
        self.setFileMode(QFileDialog.ExistingFiles)
        self.setViewMode(QFileDialog.Detail)
        self.setNameFilter(
            "图片、音频、视频 ("
            + " ".join("*" + suffix for suffix in sorted(MEDIA_EXTENSIONS))
            + ")"
        )
        self.setLabelText(QFileDialog.Accept, "添加")
        self.setLabelText(QFileDialog.Reject, "取消")
        self.setLabelText(QFileDialog.LookIn, "当前位置：")
        self.setLabelText(QFileDialog.FileName, "文件名：")
        self.setLabelText(QFileDialog.FileType, "文件类型：")
        area = self.screen().availableGeometry()
        self.resize(min(860, area.width() - 40), min(560, area.height() - 80))
        self.sidebar = self.findChild(QListView, "sidebar")
        self.shortcut_labels = {}
        if self.sidebar:
            self.sidebar.setIconSize(QSize(16, 16))
            self.sidebar.setUniformItemSizes(True)
            self.sidebar.setWordWrap(False)
            self.sidebar.setSpacing(0)
            self.sidebar.setTextElideMode(Qt.ElideRight)
            self.sidebar.setMinimumWidth(104)
            self.sidebar.setMaximumWidth(144)
            self.sidebar.setStyleSheet(
                "QListView { font-size: 13px; }"
                "QListView::item { height: 28px; padding: 0 6px; margin: 0 2px; }"
            )
            self.sidebar.model().dataChanged.connect(self._label_shortcuts)
        self._set_shortcuts(
            [
                {"name": label, "path": QStandardPaths.writableLocation(location)}
                for label, location in (
                    ("桌面", QStandardPaths.DesktopLocation),
                    ("下载", QStandardPaths.DownloadLocation),
                    ("文档", QStandardPaths.DocumentsLocation),
                    ("图片", QStandardPaths.PicturesLocation),
                    ("音乐", QStandardPaths.MusicLocation),
                    ("视频", QStandardPaths.MoviesLocation),
                )
            ]
        )
        splitter = self.findChild(QSplitter, "splitter")
        if splitter:
            splitter.setSizes([112, max(400, self.width() - 112)])
            splitter.setStretchFactor(0, 0)
            splitter.setStretchFactor(1, 1)
            splitter.setCollapsible(0, False)
        self.shortcuts = WindowsShortcuts(self)
        self.shortcuts.loaded.connect(self._set_shortcuts)
        self.finished.connect(lambda _: self.shortcuts.cancel())
        self.shortcuts.start()

    def _set_shortcuts(self, entries):
        entries = [{"name": "此电脑", "path": ""}] + [e for e in entries if e["path"]]
        self.shortcut_labels = {
            QUrl.fromLocalFile(e["path"]).toString() if e["path"] else "file:": e for e in entries
        }
        self.setSidebarUrls(
            [
                QUrl.fromLocalFile(entry["path"]) if entry["path"] else QUrl("file:")
                for entry in entries
            ]
        )
        self._label_shortcuts()

    def _label_shortcuts(self, *args):
        if self.sidebar:
            model = self.sidebar.model()
            with QSignalBlocker(model):
                for row, url in enumerate(self.sidebarUrls()):
                    entry = self.shortcut_labels.get(url.toString())
                    if entry:
                        index = model.index(row, 0)
                        if entry["name"]:
                            model.setData(index, entry["name"], Qt.DisplayRole)
                        model.setData(index, entry["path"] or "此电脑", Qt.ToolTipRole)
                        model.setData(index, QSize(104, 28), Qt.SizeHintRole)
            self.sidebar.viewport().update()

    def accept(self):
        view = self.findChild(QTreeView, "treeView")
        indexes = view.selectionModel().selectedRows() if view else []
        paths = [view.model().filePath(index) for index in indexes]
        name_field = self.findChild(QLineEdit, "fileNameEdit")
        if name_field and name_field.isModified():
            paths = self.selectedFiles()
        paths = paths or self.selectedFiles()
        self.paths = [
            path
            for path in paths
            if Path(path).is_dir()
            or (Path(path).is_file() and Path(path).suffix.lower() in MEDIA_EXTENSIONS)
        ]
        if self.paths:
            QDialog.accept(self)
