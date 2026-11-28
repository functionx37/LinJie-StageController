"""Reset application data while retaining all referenced original media."""

import json
from pathlib import Path

from PySide6.QtCore import QThread, Signal

RESET_REQUEST = "reset-data-request.json"


def request_reset(directory: Path, originals):
    protected = [str(Path(p).resolve()) for p in originals if p]
    (directory / RESET_REQUEST).write_text(json.dumps(protected), encoding="utf-8")


def finish_reset(directory: Path, progress=None):
    base = directory.resolve()
    marker = base / RESET_REQUEST
    if not marker.is_file():
        return
    protected = [Path(p).resolve() for p in json.loads(marker.read_text(encoding="utf-8"))]
    paths = sorted(base.rglob("*"), key=lambda p: len(p.parts), reverse=True)
    failed = False
    for index, path in enumerate(paths):
        if progress and index % 32 == 0:
            progress(index / max(1, len(paths)))
        resolved = path.resolve()
        if (not resolved.is_relative_to(base) or path.is_symlink()
                or path.name == "desktop.lock" or path == marker
                or any(resolved == p or resolved.is_relative_to(p) for p in protected)):
            continue
        # Keep directories containing retained original files too.
        if path.is_dir() and any(p.is_relative_to(resolved) for p in protected):
            continue
        try:
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        except OSError:
            failed = True
    if not failed:
        marker.unlink(missing_ok=True)
    if progress:
        progress(1.0)


class ResetTask(QThread):
    progress = Signal(float)
    completed = Signal(str)

    def __init__(self, directory, catalog, parent=None):
        super().__init__(parent)
        self.directory = directory
        self.catalog = catalog

    def run(self):
        try:
            self.catalog.wait(timeout=10)
            finish_reset(self.directory, self.progress.emit)
        except Exception as error:
            self.completed.emit(str(error))
        else:
            self.completed.emit("")
