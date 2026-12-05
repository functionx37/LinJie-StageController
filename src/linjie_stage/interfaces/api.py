"""桌面中控使用的本机互动接口与展示资源。"""

import asyncio
import json
import secrets
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles

from linjie_stage.application.runtime import StageRuntime
from linjie_stage.interaction.models import RaffleAction, RaffleSettings
from linjie_stage.interaction.raffle import RaffleError
from linjie_stage.interaction.voting import PollError
from linjie_stage.interaction.voting_models import PollAction, PollSettings

bearer = HTTPBearer(auto_error=False)


class StageRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                return await handler(request)
            except (RaffleError, PollError) as error:
                return JSONResponse(status_code=409, content={"detail": str(error)})

        return handle


def install_api(app: FastAPI, runtime: StageRuntime) -> None:
    token = runtime.config.stage_api_token.get_secret_value()
    display_token = runtime.config.stage_display_token.get_secret_value()

    @app.get("/healthz")
    async def health():
        return {"status": "ok", "transport": "websocket", "api_enabled": bool(token)}

    if not token:
        return

    web = Path(__file__).parent / "web"
    app.mount("/stage/raffle", StaticFiles(directory=web / "raffle"), name="raffle-display")
    app.mount("/stage/voting", StaticFiles(directory=web / "voting"), name="voting-display")

    @app.get("/stage/danmaku", include_in_schema=False)
    async def danmaku_layer():
        return FileResponse(web / "danmaku.html")

    @app.get("/stage/emoji/{emoji_id}.png", include_in_schema=False)
    async def emoji_image(emoji_id: str):
        if not emoji_id.isascii() or not emoji_id.isdecimal():
            raise HTTPException(404)
        file = Path(__file__).parents[1] / "desktop" / "assets" / "qq_emoji" / f"{emoji_id}.png"
        if not file.is_file():
            raise HTTPException(404)
        return FileResponse(file)

    async def authorize(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> None:
        if credentials is None or not secrets.compare_digest(
            credentials.credentials.encode(),
            token.encode(),
        ):
            raise HTTPException(
                401, "需要有效的集成接口令牌", headers={"WWW-Authenticate": "Bearer"}
            )

    router = APIRouter(
        prefix="/api/stage/v1",
        dependencies=[Depends(authorize)],
        route_class=StageRoute,
    )

    @router.get("/state")
    async def state():
        return runtime.snapshot()

    @router.get("/raffles")
    async def list_raffles():
        return runtime.raffles.list_raffles()

    @router.post("/raffles", status_code=201)
    async def create_raffle(settings: RaffleSettings):
        raffle = runtime.raffles.create(settings)
        return runtime.raffles.detail(raffle.id)

    @router.delete("/raffles", status_code=204)
    async def clear_raffles():
        runtime.raffles.clear()

    @router.get("/raffles/{raffle_id}")
    async def get_raffle(raffle_id: str):
        return runtime.raffles.detail(raffle_id)

    @router.put("/raffles/{raffle_id}")
    async def update_raffle(raffle_id: str, settings: RaffleSettings):
        runtime.raffles.update(raffle_id, settings)
        return runtime.raffles.detail(raffle_id)

    @router.delete("/raffles/{raffle_id}", status_code=204)
    async def delete_raffle(raffle_id: str):
        runtime.raffles.delete(raffle_id)

    @router.get("/raffles/{raffle_id}/entrants")
    async def entrants(raffle_id: str):
        runtime.raffles.get(raffle_id)
        return [e.model_dump() for e in runtime.repo.entrants(raffle_id)]

    @router.post("/raffles/{raffle_id}/actions")
    async def raffle_action(raffle_id: str, action: RaffleAction):
        raffle = runtime.raffles.command(raffle_id, action)
        return runtime.raffles.detail(raffle.id)

    @router.get("/polls")
    async def list_polls():
        return runtime.polls.list_polls()

    @router.post("/polls", status_code=201)
    async def create_poll(settings: PollSettings):
        record = runtime.polls.create(settings)
        return runtime.polls.detail(record.id)

    @router.delete("/polls", status_code=204)
    async def clear_polls():
        runtime.polls.clear()

    @router.get("/polls/{poll_id}")
    async def get_poll(poll_id: str):
        return runtime.polls.detail(poll_id)

    @router.put("/polls/{poll_id}")
    async def update_poll(poll_id: str, settings: PollSettings):
        runtime.polls.update(poll_id, settings)
        return runtime.polls.detail(poll_id)

    @router.delete("/polls/{poll_id}", status_code=204)
    async def delete_poll(poll_id: str):
        runtime.polls.delete(poll_id)

    @router.post("/polls/{poll_id}/actions")
    async def poll_action(poll_id: str, action: PollAction):
        record = runtime.polls.command(poll_id, action)
        return runtime.polls.detail(record.id)

    app.include_router(router)

    @app.websocket("/api/stage/v1/events")
    async def events(websocket: WebSocket):
        await websocket.accept()
        try:
            auth = await asyncio.wait_for(websocket.receive_json(), timeout=5)
            if (
                not isinstance(auth, dict)
                or not isinstance(auth.get("token"), str)
                or not (
                    secrets.compare_digest(auth["token"].encode(), token.encode())
                    or (
                        display_token
                        and secrets.compare_digest(
                            auth["token"].encode(),
                            display_token.encode(),
                        )
                    )
                )
            ):
                await websocket.close(code=1008)
                return
        except WebSocketDisconnect:
            return
        except (TimeoutError, ValueError, KeyError, TypeError):
            await websocket.close(code=1008)
            return
        # 先订阅再读快照；所有服务操作均在同一事件循环，不漏掉订阅期间的更新。
        tasks = set()
        with runtime.events.subscribe() as queue:
            try:
                await websocket.send_json(runtime.snapshot())
                incoming = asyncio.create_task(websocket.receive())
                outgoing = asyncio.create_task(queue.get())
                tasks = {incoming, outgoing}
                while True:
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    if incoming in done:
                        if incoming.result()["type"] == "websocket.disconnect":
                            break
                        tasks.remove(incoming)
                        incoming = asyncio.create_task(websocket.receive())
                        tasks.add(incoming)
                    if outgoing in done:
                        event = outgoing.result()
                        if event is None:
                            await websocket.close(code=1013, reason="resync required")
                            break
                        await websocket.send_text(json.dumps(event, ensure_ascii=False))
                        tasks.remove(outgoing)
                        outgoing = asyncio.create_task(queue.get())
                        tasks.add(outgoing)
            except WebSocketDisconnect:
                pass
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
