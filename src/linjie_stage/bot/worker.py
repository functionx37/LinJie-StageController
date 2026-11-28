"""桌面程序管理的互动服务进程；播放不在此进程内。"""

import os
import sys
from pathlib import Path


def run_worker(directory: Path, port: int, enabled: bool) -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    from loguru import logger

    from linjie_stage.desktop.settings import Settings

    from .bootstrap import initialize

    settings = Settings(directory)
    logger.remove()
    logger.add(directory / "service.log", rotation="2 MB", retention=3, level="INFO")
    options = {
        "driver": "~fastapi+~httpx+~websockets",
        "host": "127.0.0.1",
        "port": port,
        "log_level": "WARNING",
        "stage_data_dir": str(directory / "interaction"),
        "stage_api_token": os.environ.pop("LINJIE_WORKER_TOKEN", "")
        or settings.secret("service_token"),
        "stage_allow_all_groups": True,
        "stage_use_raffle_group_filter": False,
        "stage_control_raffle_output": True,
        "stage_qq_enabled": enabled,
        "stage_log_file": str(directory / "service.log"),
        "qq_bots": [],
    }
    if enabled:
        options["qq_bots"] = [
            {
                "id": settings.data.get("app_id", ""),
                "secret": settings.secret("app_secret"),
                "use_websocket": True,
                "intent": {
                    "guilds": False,
                    "guild_members": False,
                    "at_messages": False,
                    "guild_message_reactions": False,
                    "message_audit": False,
                    "c2c_group_at_messages": True,
                },
            }
        ]
    initialize(directory, options)
    import nonebot

    nonebot.run()
