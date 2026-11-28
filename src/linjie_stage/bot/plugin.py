from datetime import datetime

from nonebot import get_driver, get_plugin_config, on_message
from nonebot.adapters.qq import Bot
from nonebot.adapters.qq.event import GroupMessageCreateEvent
from nonebot.log import logger
from nonebot.plugin import PluginMetadata

from linjie_stage.application.runtime import StageRuntime
from linjie_stage.bot.adapter import normalize_group_message
from linjie_stage.core.config import StageConfig
from linjie_stage.interfaces.api import install_api

__plugin_meta__ = PluginMetadata(
    name="LinJie 舞台互动",
    description="官方 QQ 群弹幕与口令抽奖",
    usage="在舞台中控桌面程序中使用弹幕和抽奖。",
    supported_adapters={"~qq"},
    config=StageConfig,
)

config = get_plugin_config(StageConfig)
runtime = StageRuntime(config)
driver = get_driver()
install_api(driver.server_app, runtime)
driver.on_startup(runtime.start)
driver.on_shutdown(runtime.close)


@driver.on_bot_connect
async def connected(bot: Bot):
    runtime.set_bot_state("connected", bot.self_id)


@driver.on_bot_disconnect
async def disconnected(bot: Bot):
    runtime.set_bot_state("connecting" if config.stage_qq_enabled else "stopped")


@driver.on_startup
async def initial_bot_state():
    runtime.set_bot_state("connecting" if config.stage_qq_enabled else "stopped")


if not config.stage_api_token.get_secret_value():
    logger.warning("互动服务未收到桌面程序的令牌，本机接口未开启。")

group_messages = on_message(priority=20, block=False)


@group_messages.handle()
async def receive_group(bot: Bot, event: GroupMessageCreateEvent):
    message = normalize_group_message(bot.self_id, event)
    if message is None or message.is_bot:
        return
    if not config.stage_allow_all_groups and message.group_id not in config.stage_enabled_groups:
        return
    if message.text == "/启用弹幕":
        now = runtime.raffles.now()
        if not runtime.repo.claim_message(message.dedup_key, now):
            return
        role = getattr(event.author, "member_role", None)
        if role not in {"owner", "admin"}:
            await bot.send(
                event, "仅群主或管理员可启用弹幕。" if role else "未收到群管理身份，无法启用。"
            )
            return
        expires = now + 24 * 60 * 60 * 1000
        runtime.repo.activate_group(message.bot_id, message.group_id, expires)
        runtime.publish_group()
        until = datetime.fromtimestamp(expires / 1000).strftime("%Y-%m-%d %H:%M:%S")
        await bot.send(event, f"已启用，有效期至{until}。")
        return
    await runtime.processor.process(message)
