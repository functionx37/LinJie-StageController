"""使用随软件分发的 QQ 表情，不加载消息内任意图片地址。"""

from pathlib import Path

from PySide6.QtCore import QUrl

EMOJI_DIRECTORY = Path(__file__).parent / "assets" / "qq_emoji"


def display_segments(message: dict) -> list[dict]:
    result = []
    for segment in message.get("segments") or [{"type": "text", "text": message.get("text", "")}]:
        if segment.get("type") == "text":
            result.append({"type": "text", "text": segment.get("text", "")})
        elif segment.get("type") == "emoji":
            emoji_id = str(segment.get("id", ""))
            file = EMOJI_DIRECTORY / f"{emoji_id}.png"
            if emoji_id.isascii() and emoji_id.isdecimal() and file.is_file():
                result.append({"type": "emoji", "url": QUrl.fromLocalFile(str(file)).toString()})
    return result
