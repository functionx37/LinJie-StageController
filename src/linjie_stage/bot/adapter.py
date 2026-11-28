"""官方 QQ 消息边界：可选字段不用于推断身份和管理权限。"""

import base64
import json
import re
from html import unescape
from pathlib import Path
from typing import Literal

from nonebot.adapters.qq import Adapter
from nonebot.adapters.qq.event import GroupAtMessageCreateEvent, GroupMessageCreateEvent
from nonebot.adapters.qq.models import GroupMemberAuthor

from linjie_stage.interaction.models import GroupMessage


class OfficialGroupAuthor(GroupMemberAuthor):
    id: str | None = None
    bot: bool | None = None
    member_role: Literal["member", "admin", "owner"] | None = None


class OfficialGroupMessage(GroupMessageCreateEvent):
    group_id: str | None = None
    author: OfficialGroupAuthor


class OfficialGroupAtMessage(GroupAtMessageCreateEvent):
    group_id: str | None = None
    author: OfficialGroupAuthor


class StageQQAdapter(Adapter):
    @staticmethod
    def payload_to_event(payload):
        if payload.type == "GROUP_MESSAGE_CREATE":
            return OfficialGroupMessage.model_validate({"event_id": payload.id, **payload.data})
        if payload.type == "GROUP_AT_MESSAGE_CREATE":
            return OfficialGroupAtMessage.model_validate({"event_id": payload.id, **payload.data})
        return Adapter.payload_to_event(payload)


COLOR = re.compile(r"^\[color=(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|#[0-9a-fA-F]{8}|[a-zA-Z]{1,24})\]")
ASSETS = Path(__file__).resolve().parents[1] / "desktop" / "assets"
FACE_IDS = {file.stem for file in (ASSETS / "qq_emoji").glob("*.png")}
FACE_NAMES = json.loads((ASSETS / "qq_emoji_aliases.json").read_text("utf8"))
TOKENS = re.compile(
    r"<(?:emoji:|faceType\s*=|qqbot-(?:face|emoji)\b)[^<>]*>"
    r"|\[CQ:(?:face|mface|emoji),[^\]]*\]|<@!?\w+>|<qqbot-at-\w+\b[^>]*>",
    re.IGNORECASE,
)
FACE_ID = re.compile(r"""(?:\bfaceId|\bid)\s*=\s*["']?(\d+)\b""", re.IGNORECASE)
EXT = re.compile(r"""\bext\s*=\s*["']([^"']{1,8192})["']""", re.IGNORECASE)


def face_id(token: str) -> str | None:
    if token.startswith("<@") or token.lower().startswith("<qqbot-at-"):
        return None
    if token.lower().startswith("<emoji:"):
        value = token[7:-1]
        return value if value in FACE_IDS else FACE_NAMES.get(value)
    match = FACE_ID.search(token)
    if match and match[1] in FACE_IDS:
        return match[1]
    # Some QQ faces carry only a display name in a base64 JSON extension.
    if match := EXT.search(token):
        try:
            data = json.loads(base64.b64decode(match[1] + "==", altchars=b"-_"))
        except (ValueError, UnicodeError, RecursionError):
            return None
        name = data.get("text") if isinstance(data, dict) else None
        if isinstance(name, str):
            return FACE_NAMES.get(name.strip("[]/"))
    return None


def normalize_group_message(bot_id: str, event: GroupMessageCreateEvent) -> GroupMessage | None:
    if event.attachments:
        return None
    segments = []
    position = 0
    # 从原始正文读取，保留 QQ 表情；SDK 1.7.3 会漏掉 <emoji:ID>。
    content = unescape(event.content)
    for match in TOKENS.finditer(content):
        if match.start() > position:
            segments.append({"type": "text", "text": content[position : match.start()]})
        if emoji_id := face_id(match[0]):
            segments.append({"type": "emoji", "id": emoji_id})
        position = match.end()
    if position < len(content):
        segments.append({"type": "text", "text": content[position:]})
    color = None
    if segments and segments[0]["type"] == "text":
        text = segments[0]["text"].lstrip()
        if match := COLOR.match(text):
            color = match[1]
            text = text[match.end() :].lstrip()
        segments[0]["text"] = text
    # 表情不参与口令匹配；显示文本另外保留表情标记供审核与长度限制使用。
    text = "".join(s["text"] for s in segments if s["type"] == "text").strip()
    name = event.author.username or f"观众{event.author.member_openid[-4:].upper()}"
    return GroupMessage(
        bot_id=bot_id,
        group_id=event.group_openid,
        user_id=event.author.member_openid,
        message_id=event.id,
        name=name,
        text=text,
        segments=segments,
        color=color,
        is_bot=event.author.bot is True,
    )
