"""媒体识别和目录扫描；保留离线引用，不复制原素材。"""

import hashlib
import os
import re
from pathlib import Path
from stat import S_ISREG

VIDEO_EXTENSIONS = set(
    ".mp4 .m4v .mov .mkv .webm .avi .wmv .asf .flv .f4v .mpg .mpeg "
    ".mpe .ts .mts .m2ts .m2v .vob .ogv .3gp .3g2 .mxf .rm .rmvb .divx".split()
)
AUDIO_EXTENSIONS = set(
    ".mp3 .wav .wave .flac .aac .m4a .m4b .ogg .oga .opus .wma .aif "
    ".aiff .aifc .ape .ac3 .eac3 .dts .amr .au .mp2 .mka .wv .caf".split()
)
IMAGE_EXTENSIONS = set(
    ".png .apng .jpg .jpeg .jfif .webp .bmp .gif .svg .svgz .tif .tiff "
    ".tga .avif .heic .heif .hif .jp2 .j2k .jpx .psd .dds .ico .cur "
    ".icns .pbm .pgm .ppm .pnm .xbm .xpm .qoi".split()
)
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS | IMAGE_EXTENSIONS
# Qt 原生支持的图片可直接显示，其他图片预先解码为无损缓存。
CONVERTED_IMAGES = set(".apng .avif .heic .heif .hif .jp2 .j2k .jpx .psd .dds .qoi".split())
MEDIA_FILTER = "媒体 (" + " ".join("*" + x for x in sorted(MEDIA_EXTENSIONS)) + ");;所有文件 (*)"


def media_kind(path: str) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    return "audio" if suffix in AUDIO_EXTENSIONS else "video"


def fingerprint(path: str) -> str:
    file = Path(path)
    stat = file.stat()
    if not S_ISREG(stat.st_mode):
        raise FileNotFoundError(path)
    value = f"2:{path}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}"
    return hashlib.sha256(value.encode()).hexdigest()[:32]


def natural_name(name: str) -> tuple[str | int, ...]:
    parts = re.split(r"(\d+)", name.casefold())
    return tuple(int(part) if index % 2 else part for index, part in enumerate(parts))


def scan_directory(path: str) -> tuple[list[str], str]:
    root = Path(path)
    try:
        if not root.is_dir():
            return [], "目录离线或不存在"
    except OSError:
        return [], "无法读取文件夹"
    files, errors = [], []
    for directory, children, names in os.walk(root, onerror=errors.append):
        children[:] = [n for n in children if not n.startswith(".") and n != "node_modules"]
        relative = Path(directory).relative_to(root)
        files.extend(
            str(relative / name) for name in names if Path(name).suffix.lower() in MEDIA_EXTENSIONS
        )
    return files, "部分目录无法读取" if errors else ""
