# 桌面互动服务协议 v1

桌面程序通过 `desktop/service.py` 启动互动子进程，并通过本机 HTTP 和 WebSocket 与它通信。互动服务负责 QQ 连接、抽奖状态和持久化，界面负责显示和发送操作。

## 地址与认证

互动服务监听 `127.0.0.1`。桌面程序每次启动子进程时选择一个可用端口，并生成本次连接使用的随机令牌。`/api/stage/v1/` 下的 HTTP 请求携带以下认证头；健康检查和静态展示资源不使用此认证头。

```http
Authorization: Bearer <token>
Content-Type: application/json
```

所有时间字段使用 **Unix 毫秒时间戳**。`duration_seconds` 和操作中的 `seconds` 以秒为单位。

## HTTP 接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/healthz` | 无认证健康检查 |
| GET | `/api/stage/v1/state` | 当前展示快照 |
| GET | `/api/stage/v1/raffles` | 所有抽奖详情，包含管理员可见结果 |
| POST | `/api/stage/v1/raffles` | 创建抽奖，返回详情和 `id` |
| DELETE | `/api/stage/v1/raffles` | 清空全部抽奖，成功返回 204 |
| GET | `/api/stage/v1/raffles/{id}` | 抽奖详情 |
| PUT | `/api/stage/v1/raffles/{id}` | 更新未开始的抽奖，提交完整设置 |
| DELETE | `/api/stage/v1/raffles/{id}` | 删除活动及报名记录，结束屏幕上的该场抽奖，成功返回 204 |
| GET | `/api/stage/v1/raffles/{id}/entrants` | 有效参与者，管理员可见原始用户标识 |
| POST | `/api/stage/v1/raffles/{id}/actions` | 执行操作，返回最新抽奖详情 |

创建示例：

```json
{
  "title": "迎新晚会幸运抽奖",
  "keyword": "临界加油",
  "match_mode": "exact",
  "group_ids": [],
  "show_keyword_danmaku": false,
  "duration_seconds": 180,
  "prizes": [
    {"id":"first","title":"一等奖","item":"纪念礼物","count":1},
    {"id":"second","title":"二等奖","item":"纪念徽章","count":3}
  ],
  "exclude_past_winners": true,
  "auto_draw": true,
  "auto_reveal": false,
  "reveal_order": "reverse"
}
```

创建后默认 `pending`，发送 `{"action":"start"}` 开始。定时开始需设置 `start_at`；指定截止时间需 `end_mode="at"` 与 `end_at`。默认按 `duration_seconds` 倒计时。桌面工作进程统一使用当前启用的活动群，不额外按 `group_ids` 过滤；独立集成启用 `stage_use_raffle_group_filter` 时，该字段才进一步缩小报名范围。

| action | 额外字段 | 效果 |
| --- | --- | --- |
| `start` | — | 开始报名 |
| `extend` | `seconds`：-3600 至 3600 | 调整截止时间，至少保留 5 秒 |
| `close` | — | 停止报名，等待手动开奖 |
| `draw` | — | 停止报名并一次性抽出所有奖项 |
| `next` | — | 未启用自动连续开奖时，在当前奖项动画与展示结束后手动开启下一个奖项 |
| `reveal_all` | — | 揭晓所有剩余奖项 |
| `redraw` | 可选 `prize_id`、`participant_id` | 不传参数重抽全部；仅传奖项重抽该奖项；两者均传则重抽该名额。原中奖者仍可再次抽中 |
| `remove_entrant` | `participant_id` | 移除参与者并阻止其再次报名 |
| `screen` | `visible`：布尔值 | 展示指定抽奖或隐藏它 |
| `cancel` | — | 取消尚未开奖的抽奖 |
| `duplicate` | — | 复制设置为新抽奖，清空原计划时间与报名，返回新 `id` |

状态顺序：`pending → open → closed → revealing → done`。自动开奖会从 `open` 直接进入 `revealing`；取消进入 `cancelled`。同一时刻只允许一场报名，时间冲突在创建、修改和手动开始时检查。同一个人单场最多中一个奖；人数不足时结果可少于设定人数，包括空列表。

参数无效返回 422；状态冲突或抽奖不存在返回 409，`detail` 提供原因；认证失败返回 401。

## 展示事件流

连接本机端口的 `/api/stage/v1/events` WebSocket 路径后，客户端在 5 秒内发送本次连接的令牌。

```json
{"token":"<token>"}
```

立即收到 `stage.snapshot`，随后推送变化。事件外层格式：

```json
{
  "version": 1,
  "instance_id": "服务本次运行的随机标识",
  "sequence": 12,
  "type": "danmaku.created",
  "timestamp": 1800000000000,
  "payload": {}
}
```

| type | payload | 处理方式 |
| --- | --- | --- |
| `stage.snapshot` | `{"raffle": 抽奖展示状态或null}` | 替换已有抽奖画面 |
| `bot.state` | `{"state": 连接状态}` | 更新机器人连接状态 |
| `group.changed` | `{"bot":机器人ID,"group":群ID,"expires":到期时间}` 或 `{}` | 更新或清除活动群 |
| `danmaku.created` | 下方弹幕对象 | 新增滚动弹幕 |
| `raffle.updated` | `{"stage": 抽奖展示状态或null}` | 更新或隐藏当前抽奖 |
| `raffle.error` | `{"id":抽奖ID,"message":原因}` | 向场控反馈调度问题 |

弹幕对象：

```json
{
  "id": "应用:群:消息的唯一标识",
  "group_id": "目标群openid",
  "sender": {"id":"参与者散列标识","name":"观众A"},
  "text": "临界加油[QQ表情419]",
  "segments": [{"type":"text","text":"临界加油"},{"type":"emoji","id":"419"}],
  "color": "#ff5733"
}
```

渲染层按 `emoji.id` 映射本地 QQ 表情素材，没有素材时显示 `text`。正文按纯文本渲染。没有用户名时使用匿名观众名，散列标识不是 QQ 号。

抽奖展示状态包含 `id`、`title`、`keyword`、`phase`、`prizes`、`closes_at`、`entrant_count`、最近参与者 `recent`、`reveal_order_ids`、`reveal_cursor`、`revealed_at`、`next_reveal_at`、中奖名单标志 `show_summary`、滚轮名单 `pool` 和 `results`。**只有已揭晓的奖项会进入展示事件的 `results`**。赢家包含散列 `participant_id`、`name`、`avatar`、短标签 `tag` 和可选重抽时间 `redrawn_at`。

管理员 HTTP 详情可读取完整结果，不能直接当作大屏状态广播。

`stage.snapshot.payload` 还包含 `bot_state` 和 `group`。群信息的 `expires` 为 Unix 毫秒时间戳。独立集成可配置只用于 WebSocket 展示的 `stage_display_token`；它不能调用管理员 HTTP 接口，桌面进程默认使用本次启动的服务令牌。

静态资源包含 `/stage/raffle/`、`/stage/danmaku` 和 `/stage/emoji/{数字ID}.png`。抽奖页面是桌面内嵌的展示组件，不是管理员控制台；服务仅监听本机，不应直接暴露到公网。

重连时读取新快照。`sequence` 仅在当前 `instance_id` 内递增，不是跨重启游标；快照不重放历史弹幕。慢消费者队列溢出时以 1013 关闭，需重连获取快照；认证失败以 1008 关闭。
