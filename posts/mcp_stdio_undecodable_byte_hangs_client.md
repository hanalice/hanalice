---
title: 子进程标准输出混进一个坏字节，Python MCP 客户端后续所有调用永久卡死
date: 2026-12-29
tags: [agent, mcp, python-sdk, stdio, reliability]
description: python-sdk v2.3.0 的 stdio 读循环遇非法 UTF-8 字节后，在读流未关时先进入 _drain_stdout 排空管道，导致后续调用永久卡死；v2.4.0 起（v2.4.1 沿用）先关读流再排空，默认 replace 容错，strict 下仅单行报 PARSE_ERROR。
---

服务端子进程往标准输出（`stdout`）里漏出一个非法 UTF-8 字节，在 `modelcontextprotocol/python-sdk` `v2.3.0` 里不会让客户端立刻报错退出，而是让后续每一次工具调用都永久卡死。根因不是解码失败本身，而是读取循环在退出收尾时把顺序写反了：它在关闭会话读流之前就进入了排空管道的 `_drain_stdout`，会话因此一直以为连接还活着。

修复提交 PR #4091（merge commit `2f088a0681`，关闭 Issue #2454）已从 `v2.4.0` 起生效，当前最新正式版 `v2.4.1` 沿用不变；`v1.x` 最新正式版 `v1.30.0` 未回移该修复，且 `v1.30.0` 的表现与 `v2.3.0` 不同，下文会按版本拆开说明。

## 0. 30 秒速览（问题卡）

### 卡片 1：stdout 混进坏字节，v2.3.0 后续调用永久卡死

- **撞坑场景**：`v2.3.0` 客户端经 `stdio` 连子进程，输出混进一个非法 UTF-8 字节后，后续所有调用只剩超时且无断连报错。
- **反直觉根因**：默认 `"strict"` 解码抛错后，内层 `finally` 先调 `_drain_stdout` 排空，但读流未关闭，会话以为连接仍在，子进程也在等新请求。
- **结构性铁律**：读循环异常退出时，必须先关会话读流，再排空子进程残余输出，禁止持流死等管道关闭。
- **是否值得深读**：在用 `v2.3.0` 或自研 `stdio` 传输层的看第 2.1 节与第 3.2 节第 1 点，其余升到 `v2.4.1` 即可。

### 卡片 2：v2.4.0+ 严查乱码设 strict，不会再拖死整条连接

- **撞坑场景**：升到 `v2.4.0`/`v2.4.1` 后业务不接受静默替换乱码，改回 `"strict"`，担心一行脏字节又打断整条会话。
- **反直觉根因**：新版把 `"strict"` 映射成 `"surrogateescape"` 继续读流，把损坏隔离在单行，再由 `_undecodable_response_error` 提取 `id` 精准回 `PARSE_ERROR`。
- **结构性铁律**：严格校验应隔离到单次调用，坏响应回 `PARSE_ERROR`，无关杂音和通知记日志跳过。
- **是否值得深读**：有数据完整性硬要求的看第 3.2 节第 3、4 点与第 4 节，默认容错场景记住铁律即可。

### 卡片 3：新版只放宽接收侧，stdin 仍 strict 且 v1.x 未回移

- **撞坑场景**：看到 `v2.4.0` 默认改成 `"replace"`，误以为发往服务端的 `stdin` 也自动放宽，或以为 `v1.30.0` 同享修复。
- **反直觉根因**：`stdin_writer` 未显式传参时仍按 `"strict"` 编码；而 `v1.30.0` 未回移 PR #4091，且无 `_drain_stdout`，表现与 `v2.3.0` 不同。
- **结构性铁律**：接收容错与发送严格必须分开，绝不静默改写调用方入参；跨大版本排查先核对 SDK 分支。
- **是否值得深读**：仍在维护 `v1.x` 或需传复杂文本参数的看第 2.2 节与第 3.2 节第 5 点，否则记住铁律即可。
## 1. 问题现象：一个非法字节让后续所有工具调用石沉大海

我们在生产里接本地 `stdio` MCP 服务端时，最容易遇到三类看起来完全正常、却把整条连接悄悄拖死的现场：

- **案例 A（子进程启动横幅或底层工具漏出非 UTF-8 字节）**：子进程里调了一个历史命令行工具，或者打印了本地 Latin-1 / GBK 编码的文件路径，往 `stdout` 写出了一行包含 `\xff\xfe` 的杂音。之后客户端发的第一个业务 `call_tool` 一直不返回，直到业务层超时。
- **案例 B（单条历史数据带坏字节，连累同一连接后续正常调用）**：工单同步工具从老库里读出一条带 Latin-1 字节 `0xe9` 的备注并写回响应 JSON。不只这一单永远等不到结果，紧接着在同一会话上发起、完全正常的 `list_tools` 和下一条工单查询也全部挂起。
- **案例 C（排障时把客户端卡死误判成服务端死锁）**：值班工程师看子进程状态，发现它既没退出也没占 CPU，正在乖乖等 `stdin` 新消息；客户端日志里也没有抛出连接断开异常。团队顺着「服务端卡死」「工具实现超时」查了半天，却没意识到客户端的读协程早就退出了正常解析循环。

注意区分这一篇和同系列另外两篇的边界：单行 JSON 超过 16 MiB 导致无回复，属于帧长度超限（见 [MCP stdio 单行超过 16 MiB，服务端吞帧不回导致客户端干等](posts/mcp_stdio_max_line_length_no_reply.md)）；调用超时后客户端走了、服务端工具还在后台继续跑，属于取消信号未下发（见 [MCP 工具调用超时后取消信号没传下去，服务端还在偷偷跑](posts/mcp_cancellation_not_propagated.md)）。本文只讲一件事：Python 客户端在 `stdio` 读取循环里遇到一个无法解码的字节后，因为收尾顺序写反，导致整条会话再也收不到任何回复。

## 2. 根因：先排空 stdout 再关读流，会话以为连接还活着

### 2.1 v2.3.0 的致命嵌套顺序

直接看 `modelcontextprotocol/python-sdk` `v2.3.0`（tag `2118f14f8a`）的 `src/mcp/client/stdio.py`：

1. **默认严格解码（第 110、145 行）**：`StdioServerParameters.encoding_error_handler` 默认为 `"strict"`，`stdout_reader` 用这个值初始化 `TextReceiveStream(process.stdout, encoding=server.encoding, errors=server.encoding_error_handler)`。只要子进程往 `stdout` 写出一个不合法的 UTF-8 字节，`async for chunk in stdout:` 就会立刻抛出 `UnicodeDecodeError`，中断读取循环。
2. **排空逻辑包在读流作用域里面（第 147–160 行）**：`stdout_reader` 先进入 `async with read_stream_writer:`，再在内层 `try ... finally:` 里调用 `await _drain_stdout(process)`。这意味着只要 `_drain_stdout` 没返回，`read_stream_writer` 就不会退出上下文管理器，也不会关闭。
3. **排空函数屏蔽取消且一直读到管道关闭（第 229–246 行）**：`_drain_stdout` 在 `anyio.CancelScope(shield=True)` 里循环执行 `await process.stdout.receive()`，把子进程后面写出的原始字节全部吞掉丢弃，直到操作系统管道返回 `EndOfStream` 或被关闭。

这三步拼在一起，就形成了一个谁也不先动的死等闭环：

```text
子进程 stdout 写出坏字节（如 \xff\xfe）
        │
        ▼
stdout_reader 的 TextReceiveStream 抛出 UnicodeDecodeError，跳出读取循环
        │
        ▼
进入内层 finally：执行 _drain_stdout(process)
  ├─ 动作：持续丢弃子进程之后写出的所有字节（包括后续合法 JSON-RPC 响应）
  ├─ 状态：还在 async with read_stream_writer: 里面，读流保持打开！
  └─ 退出条件：等子进程关闭 stdout
        │
        ▼
客户端会话（ClientSession）一直等 read_stream 来消息，收不到断连信号
        │
        ▼
子进程依然存活，正在等客户端从 stdin 发下一条请求，不会关闭 stdout
        │
        ▼
结果：当前调用与之后每一次调用全部永久卡死
```

所以 PR #4091 正文一句话点得很准：`"One invalid UTF-8 byte on a server's stdout hung every call from then on."` 坏字节本身只是引子，真正把客户端锁死的是「读流还没关，读协程就先去死等子进程关管道」。

### 2.2 版本对照：为什么 v1.30.0 报错崩溃，而 v2.3.0 反而永久卡死

排查时很容易把历史 Issue #2454 标题里的 `"crashes"` 直接套到 `v2.3.0` 上，或者以为 `v1.30.0` 也会永久挂起。对照源码能看出两者的真实差异：

| SDK 版本 | 关键源码路径 | 默认编码策略 | 读循环退出后是否有 `_drain_stdout` | 遇到非法 UTF-8 字节的表现 |
| --- | --- | --- | --- | --- |
| `v1.30.0`（`v1.x` 最新正式版） | `src/mcp/client/stdio/__init__.py`（第 96、145–164 行） | `"strict"` | 无 | 源码推断：`UnicodeDecodeError` 直接退出 `async with read_stream_writer:` 关闭读流，并向上层传输任务组抛出异常（与 Issue #2454 描述的 `ExceptionGroup` 崩溃一致；注：该结论来自源码对照，本轮未对 `v1.30.0` 做运行实测） |
| `v2.3.0` | `src/mcp/client/stdio.py`（第 110、145–160、229–246 行） | `"strict"` | 有，且在内层 `finally`（`read_stream_writer` 内部） | 读流不关、后续输出全被 `_drain_stdout` 吞掉，所有调用永久卡死，不会立刻报错 |
| `v2.4.0` / `v2.4.1`（当前最新正式版） | `src/mcp/client/stdio.py`（`v2.4.1` 第 122、164–190、196–201、244–265 行） | `"replace"`（仅接收侧默认） | 有，已移到外层 `finally`（`read_stream_writer` 外部） | 不再卡死：默认替换坏字节继续读；显式 `"strict"` 时仅坏响应行报 `PARSE_ERROR`，连接保持可用 |

这里有两个容易踩错的口径边界：第一，不要把 Issue #2454 标题里的 `"crashes"` 往 `v2.3.0` 上套，`v2.3.0` 引入内层 `_drain_stdout` 后已经把「崩溃」变成了更隐蔽的「静默卡死」；第二，`v1.x` 分支没有回移 PR #4091，停留在 `v1.30.0` 的项目不会自动获得新版容错能力。

## 3. 机制与解法：先拆掉三个越改越糟的思路，再看五条正确防线

### 3.1 为什么不能简单修

看到 `_drain_stdout` 挡住了读流关闭，工程师第一反应往往会冒出三个「快修方案」，但这三条路都会引入新故障：

- **错路 1：直接删掉 `_drain_stdout(process)`。** `_drain_stdout` 原本是为了正常关停（`shutdown()`）服务的：客户端关停时会先关闭 `read_stream` 与 `write_stream`，再发信号让子进程退出；如果子进程当时正好被写满的操作系统 `stdout` 管道卡住，它连 `stdin` 关闭都读不到，根本没机会优雅退出，只能等到强杀超时。直接删掉排空，会让正常关闭频繁退化成超时强杀。
- **错路 2：只把 `_drain_stdout` 移到 `read_stream_writer` 外面，保留 `TextReceiveStream(..., errors="strict")`。** 这样确实不再永久卡死，但一旦子进程往 `stdout` 漏出一行无关的脏字节，整条 `stdio` 连接依然立刻断开，同连接上正在跑的其它请求和后续调用全军覆没。
- **错路 3：把接收和发送两边一起改成 `"replace"`。** 放宽接收侧是为了避免子进程偶发乱码拖死客户端；如果把客户端发往子进程的 `stdin` 也默认改成 `"replace"`，调用方传进来的不可编码字符会被静默篡改，服务端收到的是改坏后的参数，排查成本反而更高。

### 3.2 正确修复的五条原子要点（v2.4.0 起生效，v2.4.1 沿用）

`python-sdk` 在 PR #4091（merge commit `2f088a0681`，随 `v2.4.0` 发布，当前最新正式版 `v2.4.1` 完整沿用；以下行号按 `v2.4.1` 的 `src/mcp/client/stdio.py` 标注，`v2.4.0` 因少一段 5 行类注释整体前移 5 行）把这件事拆成了五条彼此独立的防线：

1. **先把 `read_stream_writer` 关掉，再进入 `_drain_stdout`（`v2.4.1` 第 167–190 行，`v2.4.0` 第 162–185 行）。** 把 `finally: await _drain_stdout(process)` 移出 `async with read_stream_writer:` 到最外层 `try ... finally`，源码注释写得很明确：`After the read stream has closed: the drain can last as long as the server does.` 只要读循环退出，会话第一时间收到读流关闭信号，绝不会在排空期继续干等。
2. **把 `StdioServerParameters.encoding_error_handler` 的默认值改为 `"replace"`（`v2.4.1` 第 122 行，`v2.4.0` 第 117 行）。** 默认场景下，服务端子进程 `stdout` 里的非法 UTF-8 字节会被替换成 `U+FFFD`（替代字符），读取循环不会中断。
3. **显式设为 `"strict"` 时，底层改用 `"surrogateescape"` 解码（`v2.4.1` 第 164–165 行，`v2.4.0` 第 159–160 行）。** 当调用方要求严格拒绝坏字节时，SDK 不再把 `"strict"` 直接交给 `TextReceiveStream`，而是映射为 `"surrogateescape"`，把非法字节暂时转成代理码位（surrogate code points，Python 用来无损保留非法字节的内部码位）。这样整条字节流不会在第一个坏字节处断开，只有包含代理码位的那一行在 JSON 校验阶段失败。
4. **对坏响应精准合成 `PARSE_ERROR`，无关杂音行与通知记日志后跳过（`v2.4.1` 第 244–265 行，`v2.4.0` 第 239–260 行）。** `_parse_line` 在 JSON 校验抛出 `ValueError` 后，会调用 `_undecodable_response_error(line)`：它先用 `re.sub(r"\\.", "", line).encode(errors="replace")` 去掉转义序列和无法编码的代理码位，只为了提取原响应里的 `id`。如果剥离后是一条合法的 `JSONRPCResponse` 或 `JSONRPCError`，就合成一条同 `id`、`code=PARSE_ERROR`、报错原文为 `"Server response contains undecodable text"` 的 `JSONRPCError` 发给会话，只让这一次调用报错；否则返回原异常，由会话记日志后跳过。注意：如果响应里包含非法 JSON 转义（例如 JavaScript 服务端截断了半个 emoji 留下孤立转义），在默认和 `"strict"` 两种设置下都会走这条路径返回同样的 `PARSE_ERROR`。
5. **发出方向 `stdin_writer` 默认保持 `"strict"`，不随接收侧一起放宽（`v2.4.1` 第 196、201 行，`v2.4.0` 第 191、196 行）。** `stdin_writer` 通过 `"encoding_error_handler" in server.model_fields_set` 判断调用方是否显式设置了该选项；没显式传时，发往服务端 `stdin` 的文本一律按 `"strict"` 编码，避免静默改写调用方入参。

把第 2–4 点合起来，不同坏输入在 `v2.4.0` / `v2.4.1` 下的行为边界非常清晰：

| 子进程 `stdout` 里的坏输入位置 | 默认模式（未显式传，接收侧 `"replace"`） | 显式 `encoding_error_handler="strict"` |
| --- | --- | --- |
| 无关杂音行（如启动日志含 `\xff\xfe`） | 记日志后跳过，后续调用照常 | 记日志后跳过，后续调用照常 |
| 响应文本里含非法 UTF-8 字节（如 `0xe9`） | 坏字节变成 `U+FFFD`，调用正常返回 | 仅该次调用以 `PARSE_ERROR` 失败，后续调用照常 |
| 通知或服务端请求里含非法 UTF-8 字节 | 坏字节变成 `U+FFFD` 后正常解析 | 记日志后跳过，不打断连接 |
| 响应里含非法 JSON 转义（如截断的半个 emoji） | 该次调用以 `PARSE_ERROR` 失败 | 该次调用以 `PARSE_ERROR` 失败 |

## 4. 同一条业务链：工单同步服务 `SYNC-STDIO-42` 的错法与改法

看同一条业务线 `SYNC-STDIO-42`：一个本地 Python Agent 客户端通过 `stdio` 启动历史工单同步子进程，依次调用 `fetch_ticket("T-101")` 和 `fetch_ticket("T-102")`。其中 `T-101` 的历史备注来自老系统，在 `stdout` 响应里带了一个 Latin-1 字节 `0xe9`（`caf\xe9`），或者子进程启动时往 `stdout` 漏了一行带 `\xff\xfe` 的提示。

### 错法（`v2.3.0` 默认配置，一次坏字节锁死整条工单流）

```python
# BAD: python-sdk v2.3.0 默认配置
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

server = StdioServerParameters(
    command="python",
    args=["legacy_ticket_sync_server.py"],
    # v2.3.0 默认 encoding_error_handler="strict"
    # 且 stdout_reader 的 _drain_stdout 写在 async with read_stream_writer: 内部
)

async with stdio_client(server) as (read_stream, write_stream):
    async with ClientSession(read_stream, write_stream) as session:
        await session.initialize()
        # T-101 返回含 0xe9 的响应（或此前 stdout 漏出 \xff\xfe）：
        # 1) TextReceiveStream 抛 UnicodeDecodeError 退出读取循环
        # 2) 内层 finally 进入 _drain_stdout(process)，读流未关闭
        # 3) T-101 永久挂起；即便外层给 T-101 加了超时，T-102 也会继续永久挂起
        r1 = await session.call_tool("fetch_ticket", {"ticket_id": "T-101", "batch": "SYNC-STDIO-42"})
        r2 = await session.call_tool("fetch_ticket", {"ticket_id": "T-102", "batch": "SYNC-STDIO-42"})
```

### 改法（升级到 `v2.4.1`，按业务严格度选择默认容错或单行严格拒收）

先把依赖升到 `mcp>=2.4.0`（当前最新正式版 `v2.4.1`），拿到外层排空与单行隔离能力；再按业务是否允许备注出现 `U+FFFD` 决定是否显式传入 `"strict"`：

```python
# GOOD: python-sdk v2.4.1，按业务边界配置 SYNC-STDIO-42
from mcp import ClientSession, MCPError, StdioServerParameters, stdio_client

# 方案 A（默认容错，对应第 3.2 节第 1、2、5 点）：
# - 不显式传 encoding_error_handler：接收侧默认 "replace"，发出侧 stdin 保持 "strict"
# - 坏字节在备注里变成 U+FFFD，T-101 与 T-102 都能正常完成
lenient_server = StdioServerParameters(
    command="python",
    args=["legacy_ticket_sync_server.py"],
)

# 方案 B（严格拒收脏数据，对应第 3.2 节第 1、3、4、5 点）：
# - 显式传 "strict"：底层用 "surrogateescape" 隔离单行，仅 T-101 报 PARSE_ERROR
# - 同连接上的 T-102 照常返回，不会拖死整条会话
strict_server = StdioServerParameters(
    command="python",
    args=["legacy_ticket_sync_server.py"],
    encoding_error_handler="strict",
)

async with stdio_client(strict_server) as (read_stream, write_stream):
    async with ClientSession(read_stream, write_stream) as session:
        await session.initialize()
        try:
            r1 = await session.call_tool("fetch_ticket", {"ticket_id": "T-101", "batch": "SYNC-STDIO-42"})
        except MCPError as exc:
            # 对应第 3.2 节第 4 点：只捕获 T-101 的 PARSE_ERROR（"Server response contains undecodable text"）
            # 将该工单转入人工修复队列，而不是重启整条连接
            record_corrupted_ticket("T-101", exc.error.code, exc.error.message)

        # 对应第 3.2 节第 1、3、4 点：T-102 在同一条连接上照常返回
        r2 = await session.call_tool("fetch_ticket", {"ticket_id": "T-102", "batch": "SYNC-STDIO-42"})
```

把上面每一处改动回扣到第 3.2 节：

| 改动动作 | 回扣第 3.2 节要点 | 在 `SYNC-STDIO-42` 里解决的问题 |
| --- | --- | --- |
| 升级到 `v2.4.1` 获取外层 `finally: await _drain_stdout(process)` | 第 3.2 节第 1 点 | 即使读循环异常退出，也先关闭 `read_stream_writer`，会话不再死等 |
| 方案 A 不传 `encoding_error_handler` | 第 3.2 节第 2、5 点 | 接收侧把 `0xe9` 换成 `U+FFFD` 继续跑，同时发往子进程的入参仍按 `"strict"` 校验 |
| 方案 B 显式传 `encoding_error_handler="strict"` 并捕获 `MCPError` | 第 3.2 节第 3、4 点 | 只有 `T-101` 收到 `PARSE_ERROR`，无关杂音行跳过，同连接的 `T-102` 正常返回 |

说明：我们基于 `v2.3.0` 与 `v2.4.1` `src/mcp/client/stdio.py` 的状态机写了独立的本地 Python 控制流模型测试（8/8 断言通过，覆盖内层排空挂起、外层排空先关流、默认 `replace`、`strict` 下 `PARSE_ERROR` 与杂音跳过、非法转义、以及 `stdin_writer` 发出侧默认严格编码）；它用于核验控制流不变量，不是上游 `python-sdk` 仓库的完整集成测试套件。

## 5. 发版前清单：上线前可注入的验收点

每条都对应第 0 节问题卡或第 3 节的失败面与修复边界，发版前请逐条注入验证，不要只看正常用例跑绿：

- [ ] **核对 SDK 版本基线**：确认生产依赖已升至 `python-sdk` `v2.4.0` 或最新正式版 `v2.4.1`；若项目仍停在 `v1.30.0`，明确标注 PR #4091 未回移，制定升 2.x 计划或先在子进程出口加 UTF-8 清洗包装（对应卡片 3、第 2.2 节）。
- [ ] **注入脏字节无关行**：让测试子进程先往 `stdout` 写一行 `\xff\xfe\n`，再回一条合法 JSON-RPC 响应，确认客户端不会卡死、脏行记日志跳过且后续工具调用正常返回（对应卡片 1、第 3.2 节第 1–2 点）。
- [ ] **注入响应体坏字节（默认模式）**：子进程响应文本含 Latin-1 字节 `0xe9`，不显式传 `encoding_error_handler`，确认客户端将其替换为 `U+FFFD` 返回且连接不断（对应第 3.2 节第 2 点）。
- [ ] **注入响应体坏字节（显式 `"strict"` 模式）**：显式传 `encoding_error_handler="strict"`，对同一输入确认只有这一次调用收到 `PARSE_ERROR`（原文 `"Server response contains undecodable text"`），且同一连接上下一次正常调用照常成功（对应卡片 2、第 3.2 节第 3–4 点）。
- [ ] **注入通知坏字节与非法 JSON 转义**：分别往服务端通知里注入 `0xe9`、往响应里注入非法 JSON 转义（如截断的半个 emoji），确认 `"strict"` 下通知记日志跳过，而非法 JSON 转义在默认和 `"strict"` 两种模式下都返回 `PARSE_ERROR`（对应第 3.2 节第 4 点）。
- [ ] **注入不可编码的客户端入参**：在未显式设置 `encoding_error_handler` 时向服务端发送含孤立代理码位的字符串参数，确认 `stdin_writer` 仍按 `"strict"` 抛错，不会静默替换调用方参数（对应卡片 3、第 3.2 节第 5 点）。
- [ ] **注入管道写满场景下的正常关停**：让测试子进程持续写满 `stdout` 后由客户端发起正常关闭，确认先关闭读流再通过 `_drain_stdout` 排空，子进程能按预期退出而不是每次都拖到强杀超时（对应第 3.1 节错路 1、第 3.2 节第 1 点）。

## 6. 小结与参考

这条坑最值得记住的工程原则只有两句：**第一，传输层收尾时「通知会话断连」永远排在「排空底层管道」之前**，否则排空会把崩溃藏成永久卡死；**第二，接收侧容错要做到单行隔离，同时不要顺手放宽发出侧编码**，这样才既不被子进程一行脏输出拖死，也不静默改坏自己的请求参数。

本文属于 **MCP Client Transport Robustness** 系列；如果你也在排查客户端等不到回复或报错形态失真的问题，可以顺手对照同系列三篇：单行超限导致的吞帧干等、超时取消未下发、以及 Streamable HTTP 里 POST 失败被伪装成取消。下一坑我们会看 JSON-RPC 错误响应带了 `id: null` 时，调用方为何同样拿不到错误而一直干等。

### 参考

- [modelcontextprotocol/python-sdk Issue #2454: stdio_client crashes on malformed UTF-8 from child stdout instead of surfacing parse error](https://github.com/modelcontextprotocol/python-sdk/issues/2454)（2026-12-14 关闭）
- [modelcontextprotocol/python-sdk PR #4091: Stop undecodable server output from hanging the stdio client](https://github.com/modelcontextprotocol/python-sdk/pull/4091)（2026-12-14 合入，merge commit `2f088a0681`）
- [modelcontextprotocol/python-sdk Release v2.4.0](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.4.0) · [Release v2.4.1](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.4.1)（最新正式版，2026-12-21 发布）
- [python-sdk v2.3.0 `src/mcp/client/stdio.py`](https://github.com/modelcontextprotocol/python-sdk/blob/v2.3.0/src/mcp/client/stdio.py) · [v2.4.1 `src/mcp/client/stdio.py`](https://github.com/modelcontextprotocol/python-sdk/blob/v2.4.1/src/mcp/client/stdio.py) · [v1.30.0 `src/mcp/client/stdio/__init__.py`](https://github.com/modelcontextprotocol/python-sdk/blob/v1.30.0/src/mcp/client/stdio/__init__.py)
- 站内相关：[MCP stdio 单行超过 16 MiB，服务端吞帧不回导致客户端干等](posts/mcp_stdio_max_line_length_no_reply.md)
- 站内相关：[MCP 工具调用超时后取消信号没传下去，服务端还在偷偷跑](posts/mcp_cancellation_not_propagated.md)
- 站内相关：[Streamable HTTP POST 请求失败却报成客户端取消，真正错误被吞掉了](posts/mcp_streamable_http_post_failure_looks_cancelled.md)
