import json
from os.path import normcase
from pathlib import Path

from .media import MEDIA_EXTENSIONS, media_kind  # noqa: F401
from .models import MediaSource, Show


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


class ShowDocument:
    def __init__(self, path: Path):
        self.path = path
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if data.get("version") == 2:
            data = data | {
                "version": 3,
                "order": [{"asset_id": item} for item in data.get("order", [])],
            }
        elif data and data.get("version") != 3:
            # 新版不读取旧的节目分组；保留原始文件和素材来源，避免升级后无法启动。
            backup = path.with_name("show-before-flat.json")
            if not backup.exists():
                backup.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
            data = {
                k: v
                for k, v in data.items()
                if k in {"name", "library", "sources", "standby", "standby_volume"}
            }
        self.show = Show.model_validate(data)
        self.show.library[:] = [
            p for p in self.show.library if Path(p).suffix.lower() in MEDIA_EXTENSIONS
        ]
        for source in self.show.sources:
            source.files[:] = [
                p for p in source.files if Path(p).suffix.lower() in MEDIA_EXTENSIONS
            ]
        self.prune_order()
        self._saved = self.show.model_dump()
        if path.exists() and data != self._saved:
            write_json(path, self._saved)

    def commit(self) -> None:
        data = self.show.model_dump()
        if data == self._saved:
            return
        self._saved = data
        write_json(self.path, data)

    def add_media(self, paths: list[str]) -> None:
        existing_paths = self.library_paths()
        for raw in paths:
            if not raw:
                continue
            path = Path(raw).resolve()
            folder = path.is_dir()
            for cue in self.show.assets:
                if cue.path not in existing_paths and (
                    Path(cue.path) == path or (folder and Path(cue.path).is_relative_to(path))
                ):
                    cue.mode = "ppt"
            if folder:
                source = next((s for s in self.show.sources if Path(s.path) == path), None)
                if source is None:
                    self.show.sources.append(MediaSource(path=str(path)))
                else:
                    source.excluded.clear()
            elif (
                path.is_file()
                and path.suffix.lower() in MEDIA_EXTENSIONS
                and str(path) not in self.show.library
            ):
                self.show.library.append(str(path))
        self.commit()

    def remove_media(self, path: str) -> None:
        file = Path(path)
        self.show.library[:] = [p for p in self.show.library if Path(p) != file]
        for source in self.show.sources:
            try:
                relative = str(file.relative_to(source.path))
            except ValueError:
                continue
            key = normcase(relative)
            if not any(normcase(p) == key for p in source.excluded):
                source.excluded.append(relative)
            source.files[:] = [p for p in source.files if normcase(p) != key]
        self.prune_order()
        self.commit()

    def library_paths(self) -> set[str]:
        return set(self.show.library) | {
            str(Path(source.path) / file)
            for source in self.show.sources
            for file in source.files
            if Path(file).suffix.lower() in MEDIA_EXTENSIONS
        }

    def prune_order(self) -> None:
        paths = self.library_paths()
        allowed = {c.id for c in self.show.assets if c.path in paths}
        self.show.order[:] = [entry for entry in self.show.order if entry.asset_id in allowed]

    def clear_media(self) -> None:
        self.show.library.clear()
        self.show.sources.clear()
        self.prune_order()
        self.commit()

    def remember_sources(self, scans: dict[str, list[str]]) -> None:
        """保存目录扫描结果；素材设置和节目单顺序保持不变。"""
        for source in self.show.sources:
            if source.id in scans:
                source.files = scans[source.id]
        data = self.show.model_dump()
        if data != self._saved:
            self._saved = data
            write_json(self.path, data)
