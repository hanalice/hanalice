---
title: "服务器连不上了，Python MCP 客户端却报「任务被取消」"
date: 2026-12-24
tags: [agent, mcp, streamable-http, python-sdk, reliability]
description: "Python MCP 客户端默认关闭 keep_open_on_network_error，单次 POST 遇网络错误时异常逃进传输任务组，把网络故障报成 CancelledError 并连带取消同会话其他在途调用。"
---

> 本篇归属 **Agent Runtime Failure Handling** 专题，与 [取消未透传](mcp_cancellation_not_propagated.md) 和 [Streamable HTTP 404 卡死](mcp_streamable_http_404_session_stuck.md) 互为边界：前者讲「调用方主动取消但服务端不知道」，后者讲「服务端回了 404 但客户端不重连」；本篇讲的是「根本没人取消，单次 POST 在拿到响应前就断了，客户端却把它报成了任务被取消」。

## 0. 30 秒速览（问题卡）

### 卡 1：网络失败被报成取消
- **撞坑场景：** Streamable HTTP 调工具遇到服务端停掉或断连，调用方收到的不是连接错误，而是和外部取消同类的 `CancelledError`。
- **反直觉根因：** `v2.4.1` 默认 `keep_open_on_network_error=False`，单次 POST 异常逃进共用任务组，触发全组取消。
- **结构性铁律：** 传输失败须只结束单条请求并抛 `MCPError`，把 `CancelledError` 留给外部取消。
- **是否值得深读：** 用 Python MCP 客户端做重试或超时控制时必读。

### 卡 2：一条 POST 出错连带拆掉整条会话
- **撞坑场景：** 同一 HTTP 会话并发跑多条调用，其中一条读超时或断连，其余在途调用也跟着被取消。
- **反直觉根因：** 拿到响应的 4xx/5xx 会按单条请求返回错误，拿不到响应的网络异常却打爆了整个传输任务组。
- **结构性铁律：** `v2.4.0+` 显式传 `keep_open_on_network_error=True`，且钩子不对 5xx 强抛 `HTTPStatusError`。
- **是否值得深读：** 并发复用单条 MCP 会话时看第 3、5 节即可。

---

## 1. 问题现象

线上用 Python MCP SDK 通过 Streamable HTTP 调工具时，遇到服务端重启、连接被拒、读超时或连接中途断开，调用方看到的异常往往让人走偏：

- 等结果的业务代码收到的不是网络异常，而是 `CancelledError`，它的前置异常（`__context__`）是 `WouldBlock`。
- 真正的连接错误（例如 `ConnectError('All connection attempts failed')`）没有送到这次工具调用手上，而是等到退出 `async with streamable_http_client(...)` 时，才包在一个 `ExceptionGroup` 里抛出来。
- 如果同一条会话上同时还有多条正在执行的工具调用，它们会被一起拆掉，调用方收到 `CancelledError` 或 `MCPError: Connection closed`，而服务端日志里往往显示其中几条其实已经执行完了。

在原主线问题单 [python-sdk #3560](https://github.com/modelcontextprotocol/python-sdk/issues/3560)（2026-12-11 已作为重复单并入仍未关闭的 [#915](https://github.com/modelcontextprotocol/python-sdk/issues/915) 统一跟踪）中，报告者记录了一组直接对照（以下为报告者与评论者在问题单中的复现陈述，本文作者未重跑其脚本）：

1. 在 `mcp 2.2.0` 上先完成 `initialize` 并成功调用一次 `echo`，随后杀掉服务端进程再调 `echo`：调用方拿到 `CancelledError: CancelledError('Cancelled via cancel scope ...')`，其下是 `WouldBlock`；退出 `streamable_http_client` 时才看到 `ExceptionGroup('unhandled errors in a TaskGroup', [ConnectError('All connection attempts failed')])`。
2. 对照场景下，服务端正常，由外部主动取消一条正在执行的慢调用：调用方同样拿到 `CancelledError`，其下同样是 `WouldBlock`（两组输出的异常类和上下文相同，提示文字不完全一样）。
3. 同一问题单下的两位评论者分别补充了连带杀伤：一位在 `1.30.0` 与 `2.3.0` 上复现到单条慢调用的 HTTP 读超时会取消同时在途的其他调用；另一位在 `2.3.0` 上用 `502`（配合客户端对 5xx 抛错的响应钩子）和连接断开复现到 10 条并行调用全部失败（`siblings ok: 0/10`），并提到下游一周内 2,742 次 `502` 连带导致 79,424 条在途请求失败。

结果调用方立刻陷入两难：按常规把 `CancelledError` 当作「任务被取消」直接上抛，网络故障就永远得不到重试；反过来捕获 `CancelledError` 去重试，又会把真正的外部取消一起吞掉。

需要划清两类相邻问题，避免混为一谈：

- **不是服务端退出后一直挂住：** [python-sdk #1577](https://github.com/modelcontextprotocol/python-sdk/issues/1577)（已于 2026-12-11 以 `completed` 关闭，响应流中途断开导致的挂住在 `2.0.0` 已修）写的是等不到回复一直卡住；本篇是服务端还没开始响应时连接失败，调用方很快收到 `CancelledError`。
- **不是服务端回了 404 后不重新握手：** [Streamable HTTP 404 卡死](mcp_streamable_http_404_session_stuck.md) 至少拿到了 HTTP 404 响应；本篇出问题的是 POST 在拿到任何 HTTP 响应之前就抛出了异常。

---

## 2. 根因

核心原因一句话：**每条请求的 POST 跑在传输层共用的 `anyio` 任务组里；只要异常没在这条请求自己的任务里接住，任务组就会取消所有同组任务、关闭读流，等结果的调用方因此只看到 `CancelledError`，看不到底层的网络错误。**

直接核对截至 2026-12-22 最新正式版 [`python-sdk v2.4.1`](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.4.1)（2026-12-21 21:12 北京时间发布，标签 `8472c8a243`；其 `src/mcp/client/streamable_http.py` 与 2026-12-19 发布的 `v2.4.0` 字节一致，均保持 `keep_open_on_network_error=False` 的默认关闭状态，上游 [#915](https://github.com/modelcontextprotocol/python-sdk/issues/915) 与 [#3025](https://github.com/modelcontextprotocol/python-sdk/pull/3025) 仍未关闭或合入），整条链路分三段：

### 2.1 所有请求共用一个传输层任务组

在 `streamable_http_client`（`streamable_http.py` 第 899–918 行）中，客户端建立了一个共用任务组 `anyio.create_task_group() as tg`，把 `post_writer`、单独的 GET 流以及每条请求的 POST 任务都挂在同一个 `tg` 下。每来一条 JSON-RPC 请求，`post_writer` 调用 `tg.start_soon(self._run_request_post, handle_request_async, post, message.id)`（第 792 行）。而 `_run_request_post`（第 377–392 行）只有 `try / finally`（负责按对象身份清理在途登记表），没有 `except`。

### 2.2 拿到 HTTP 响应的错误按请求隔离，没拿到响应的默认逃出任务组

对比 `_handle_post_request`（第 394–434 行）与 `handle_request_async`（第 763–774 行）就能看出差别：

- **拿到响应时：** 不管服务端回 `202`、未跟随的重定向，还是 `>= 400` 的错误状态码，代码都会调用 `_resolve_abandoned_request` 或直接往 `read_stream_writer` 写回一条对应 `message.id` 的 JSON-RPC 错误。只影响这一条请求，任务组安然无恙。
- **没拿到响应时：** `stream_within_origin(...)` 在连不上、读超时或断连时直接抛出 `httpx2.RequestError`。`v2.3.0` 及 `v1.30.0` 没有网络错误保活开关；`v2.4.0`（PR #4078、#4123 改名）引入了 `keep_open_on_network_error` 并在 `v2.4.1` 沿用，但它在 `StreamableHTTPTransport.__init__`（第 128 行）和 `streamable_http_client`（第 844 行）里**默认仍是 `False`**。于是默认配置走到第 771–773 行：

```python
except httpx2.RequestError as exc:
    if not self._keep_open_on_network_error:
        raise
    await self._report_send_error(ctx, exc)
```

默认分支直接 `raise`，异常穿过没有 `except` 的 `_run_request_post`，落进共用任务组 `tg`。

### 2.3 任务组一拆，调用方只剩 `CancelledError`

在 `anyio` 里，任务组中任意一个子任务抛出未捕获异常，任务组就会立刻取消同组其他任务并退出上下文，读流随之关闭。正在读流上等结果的调用方先碰到读流关闭产生的 `WouldBlock`，紧接着收到任务组下发的 `CancelledError`。真正的 `ConnectError` 被留在了任务组退出时的 `ExceptionGroup` 里；同会话其他在途请求也跟着陪葬。（注：原 `#915` 标题描述的是连接阶段在 `ClientSessionGroup` 里触发的取消作用域 `RuntimeError`，不要把它和会话建立后单次 POST 失败时调用方收到的 `CancelledError` 混为一谈。）

---

## 3. 机制与解法要点

要让「网络失败」和「外部取消」彻底分开，并保住同会话上其他在途请求，必须同时守住四条要点（第 4 节的改法逐条对应）：

1. **升级到 `python-sdk v2.4.0` 及以上（截至 2026-12-22 最新正式版为 `v2.4.1`），并显式传入 `keep_open_on_network_error=True`。** 打开这个开关后，`handle_request_async` 捕获到 `httpx2.RequestError` 不再重新抛出，而是走 `_report_send_error` → `_resolve_abandoned_request`（第 580–593 行），只给失败的那条 `message.id` 写入一条 `ConnectionClosedError`（`MCPError` 的子类，并保留原始异常 `cause=exc`）。传输任务组不被拆掉，同一会话上其他在途调用不受波及。
2. **明确区分异常类型：只对可重试的 `MCPError` / `ConnectionClosedError` 做有界重试，绝不捕获 `CancelledError` 去重试。** 这样业务层的取消和超时语义保持干净，不会因为「想重试网络错误」而吞掉外部取消（重试层数与预算归属另见 [一个 429 打出成倍请求](layered_retry_amplification.md)）。
3. **盯紧 `keep_open_on_network_error=True` 的边界：不要在自定义 `httpx2` 响应钩子里对 5xx 抛 `HTTPStatusError`。** `streamable_http.py` 第 771 行接住的是 `httpx2.RequestError`（连接错误、超时等），而 `HTTPStatusError` 继承自 `HTTPError`、不是 `RequestError`。如果自定义客户端钩子在收到 `502` 时调用 `raise_for_status()`，这个异常仍会绕过第 771 行、逃出 `_run_request_post` 并打爆整个任务组。把非 2xx 交给 SDK 自己在 `_handle_post_request` 里按单请求处理，不要在钩子里抢先抛错。
4. **若暂时停留在 `v2.3.0` / `v1.30.0`（没有该开关），不要把整条会话当成「永不损坏的共享通道」。** 在传输上下文外层单独捕获 `ExceptionGroup` 提取根因日志，并在工具调用层对高并发长会话做会话隔离或故障后重建会话，避免一条慢调用超时把整批并发请求一锅端。

---

## 4. 同一条业务链：错法→改法

用同一条订单查询业务链 `ORDER-LOOKUP-42` 对照改前和改后。场景：Python 客户端通过 Streamable HTTP 完成 `initialize` 并成功执行过一次查询；随后并发发起 `ORDER-LOOKUP-42` 与其他在途查询，途中服务端重启或单次 POST 连不上。

### 4.1 错法（默认配置：`v2.3.0`、`v1.30.0`，以及未传开关的 `v2.4.0` / `v2.4.1`）

客户端按默认参数打开 `streamable_http_client(url)`（`keep_open_on_network_error` 默认为 `False`），业务代码甚至为了兜底网络波动去抓 `CancelledError`：

```python
# BAD: v2.4.1 默认 keep_open_on_network_error=False；异常逃进共用任务组
async with streamable_http_client(server_url) as (read_stream, write_stream):
    async with ClientSession(read_stream, write_stream) as session:
        await session.initialize()
        # 服务端停掉后再发 ORDER-LOOKUP-42：
        # 1) 本次调用收到 CancelledError（__context__ 为 WouldBlock），看不到 ConnectError
        # 2) 同会话上其他在途请求全部被连带取消
        # 3) 若业务层捕获 CancelledError 做重试，会把真正的外部取消一并吞掉
        result = await session.call_tool("lookup_order", {"order_id": "ORDER-LOOKUP-42"})
```

此外，如果给 `http_client` 配了「收到 5xx 就 `raise_for_status()`」的响应钩子，哪怕开着 `keep_open_on_network_error=True`，一次 `502` 也会因为抛出的是 `HTTPStatusError` 而打穿任务组。

### 4.2 改法（对应第 3 节四条要点：`v2.4.0` / `v2.4.1` 显式保活 + 异常分流 + 钩子不抛 5xx）

显式开启 `keep_open_on_network_error=True`，不让响应钩子对 5xx 抛异常，并在业务层把 `ConnectionClosedError`（网络/连接失败）和 `CancelledError`（外部取消）彻底分开处理：

```python
# GOOD: python-sdk v2.4.0 / v2.4.1 显式开启 keep_open_on_network_error=True
from mcp.shared.exceptions import ConnectionClosedError, MCPError

async with streamable_http_client(
    server_url,
    keep_open_on_network_error=True,  # 仅让出错的这一条 POST 失败，不拆共用任务组
) as (read_stream, write_stream):
    async with ClientSession(read_stream, write_stream) as session:
        await session.initialize()
        try:
            result = await session.call_tool("lookup_order", {"order_id": "ORDER-LOOKUP-42"})
        except ConnectionClosedError as exc:
            # 可识别为单次传输失败：记录原因链（exc.__cause__），按只读查询策略做有界重试
            # 同会话上其他在途请求继续正常运行，不被连带取消
            raise
        # 外部取消仍自然抛出 asyncio.CancelledError，不在此处拦截吞掉
```

在这条 `ORDER-LOOKUP-42` 链路上：

- 服务端在两次调用之间停掉时，这次查询以 `ConnectionClosedError` 结束，原因链里能追到原始网络异常；同会话若还有其他未受影响的在途请求，不会被任务组连带杀掉。
- 服务端正常而外部主动取消这次查询时，调用方依然收到 `CancelledError`，取消语义完全保留。
- 即使客户端收到 `502`，因为没有在自定义响应钩子里强行抛 `HTTPStatusError`，错误会由 `_handle_post_request` 按单条请求写回 JSON-RPC 错误，不会波及同会话其他请求。

> 核验说明：本文未重跑上游问题单 `#3560` 或评论者的真实复现脚本；除逐行核对 `python-sdk v2.3.0`、`v2.4.0` 与 `v2.4.1` 的 `src/mcp/client/streamable_http.py` 源码外，本地已用独立的 Python `anyio` 控制流模型（非真实 SDK 集成测试）验证了默认路径连带取消、开启 `keep_open_on_network_error=True` 隔离单请求、外部取消保持 `CancelledError` 以及 `HTTPStatusError` 绕过 `RequestError` 捕获四组断言。

---

## 5. 发版清单

上线或升级 Python MCP Streamable HTTP 客户端前，逐项检查并注入以下失败点：

- [ ] **版本与开关核对：** 确认 `mcp` 已升至 `v2.4.0` 及以上（截至 2026-12-22 最新正式版为 `v2.4.1`），并在 `streamable_http_client(...)` 或 `Client(...)` 调用处显式传入 `keep_open_on_network_error=True`（不要依赖默认值 `False`）。
- [ ] **注入点 1（请求前服务端被杀）：** 初始化并成功调用一次工具后停掉服务端，再发一次工具调用。验证调用方收到的是 `ConnectionClosedError`（`MCPError` 子类），且能追到底层连接错误，而不是 `CancelledError`。
- [ ] **注入点 2（外部主动取消）：** 服务端正常响应时，由外部取消一条在途调用。验证调用方收到的仍是 `CancelledError`，重试逻辑没有把外部取消误吞或改写成网络错误。
- [ ] **注入点 3（并发会话中单条 502 / 断连不连坐）：** 同一会话并发发起多条工具调用，让其中一条在拿到响应前断开或返回 `502`。验证只有故障那一条失败，其余在途调用正常拿到结果（不出现整批取消）。
- [ ] **注入点 4（单条读超时不连坐）：** 让同一会话中一条慢调用触发 HTTP 读超时，验证同时在途的快调用正常返回，不被任务组拆掉。
- [ ] **自定义 HTTP 客户端钩子检查：** 排查传给 `http_client` 的自定义事件钩子或中间件，确认不会对 5xx 响应直接调用 `raise_for_status()` 抛出 `HTTPStatusError`（该异常不是 `httpx2.RequestError`，会绕过 `keep_open_on_network_error` 直接打爆任务组）。

---

## 6. 小结与参考

在异步任务组里，最容易把排障带进死胡同的不是「报错」，而是「错误在逃逸过程中换了马甲」：单次 POST 没在自己的任务边界里接住网络异常，就会让共用任务组用取消风暴把现场抹平，既藏起了真实的 `ConnectError`，又连带杀死了同一条会话上无辜的在途调用。升级到 `python-sdk v2.4.1` 并显式开启 `keep_open_on_network_error=True`、清掉钩子里的 5xx 强抛，再把上面 4 个注入点放进回归测试，就能把网络错误和外部取消重新划清界线。

### 相关已发文（边界对照）
- [取消未透传](mcp_cancellation_not_propagated.md) — 调用方主动取消后没有通知服务端；本篇方向相反，无人取消却把网络错误报成了取消。
- [Streamable HTTP 404 卡死](mcp_streamable_http_404_session_stuck.md) — 服务端返回了 404 响应但客户端死扛旧会话；本篇是 POST 尚未拿到任何响应即失败。
- [一个 429 打出成倍请求](layered_retry_amplification.md) — 失败后多层重试如何叠加放大；本篇解决的是重试前「分清能不能重试」的前提。
- [SSE 断线带 Last-Event-ID 重连，已读事件又发了一遍](mcp_sse_resume_replays_last_event.md) — 服务端断线续传重放起点错一格；本篇是客户端单次 POST 失败拆掉传输任务组。
- [长调用跑满五分钟，会话被当成空闲收掉](mcp_session_keep_alive_evicts_inflight.md) — 服务端空闲计时器拆掉活会话；本篇是客户端侧传输任务组自我拆毁。
- [超过 16 MiB 的工具结果被丢掉](mcp_stdio_max_line_length_no_reply.md) — stdio 单行超限被丢弃导致调用方干等；本篇是 HTTP POST 失败后调用方立刻收到 `CancelledError`。

### 参考资料
- [python-sdk #915](https://github.com/modelcontextprotocol/python-sdk/issues/915) — 当前合并跟踪主线（仍未关闭，原 `#3560` 与 `#3522` 已于 2026-12-11 作为重复单并入此处）
- [python-sdk #3560](https://github.com/modelcontextprotocol/python-sdk/issues/3560) — 原一手复现记录（2026-12-11 以 `duplicate` 并入 `#915`，非已修复）
- [python-sdk #3025](https://github.com/modelcontextprotocol/python-sdk/pull/3025) — 在 `post_writer` 捕获传输错误的候选 PR（截至 2026-12-22 仍未合入）
- [python-sdk v2.4.1 正式版发布页](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.4.1) — 截至 2026-12-22 最新正式版（2026-12-21 21:12 北京时间发布，标签 `8472c8a243`，沿用 `v2.4.0` 的 `keep_open_on_network_error=False` 默认值）
- [streamable_http.py (v2.4.1)](https://github.com/modelcontextprotocol/python-sdk/blob/v2.4.1/src/mcp/client/streamable_http.py) — 核对 `keep_open_on_network_error` 默认值（第 128、844 行）、`_run_request_post`（第 377–392 行）与 `handle_request_async`（第 763–774 行）
- [python-sdk #1577](https://github.com/modelcontextprotocol/python-sdk/issues/1577) — 边界参考（响应流中断后挂住，已于 2026-12-11 关闭，与本篇拿到响应前即失败不同）
