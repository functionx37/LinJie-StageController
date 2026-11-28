"""用户配置与 Windows DPAPI 凭据；不把密钥传入进程命令行。"""

import base64
import ctypes
import json
from pathlib import Path

from linjie_stage.stage.document import write_json


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _crypt(data: bytes, decrypt: bool = False) -> bytes:
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    target = Blob()
    library = ctypes.windll.crypt32
    operation = library.CryptUnprotectData if decrypt else library.CryptProtectData
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise OSError("Windows 凭据保护失败")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        free.restype = ctypes.c_void_p
        free(target.data)


class Settings:
    def __init__(self, directory: Path):
        self.directory = directory
        self.file = directory / "settings.json"
        self.data = json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {}

    def secret(self, key: str) -> str:
        value = self.data.get(key, "")
        return _crypt(base64.b64decode(value), True).decode() if value else ""

    def set_secret(self, key: str, value: str) -> None:
        self.data[key] = base64.b64encode(_crypt(value.encode())).decode() if value else ""

    def save(self) -> None:
        write_json(self.file, self.data)
