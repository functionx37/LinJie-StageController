import os
from pathlib import Path


def initialize(directory: Path, options: dict) -> None:
    os.chdir(directory)

    import nonebot
    from nonebot.adapters.qq.config import Config as QQConfig

    from linjie_stage.bot.adapter import StageQQAdapter
    from linjie_stage.core.config import StageConfig

    nonebot.init(**options)
    if options.get("stage_log_file"):
        from nonebot.log import logger

        logger.add(
            options["stage_log_file"], rotation="2 MB", retention=3, level="WARNING", diagnose=False
        )
    driver = nonebot.get_driver()
    stage = nonebot.get_plugin_config(StageConfig)
    if stage.stage_qq_enabled:
        qq = nonebot.get_plugin_config(QQConfig)
        if not qq.qq_bots or any(
            not bot.id
            or not bot.secret
            or bot.id.startswith("YOUR_")
            or bot.secret.startswith("YOUR_")
            for bot in qq.qq_bots
        ):
            raise RuntimeError("请在桌面程序的「QQ」页填写 AppID 和 AppSecret。")
        if any(not bot.use_websocket for bot in qq.qq_bots):
            raise RuntimeError("当前使用 WebSocket 直连，请将 use_websocket 设为 true。")
        driver.register_adapter(StageQQAdapter)
    plugin = nonebot.load_plugin("linjie_stage.bot.plugin")
    if plugin is None:
        raise RuntimeError("舞台互动插件加载失败，请检查启动日志。")
