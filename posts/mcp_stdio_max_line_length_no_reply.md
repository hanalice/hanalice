---
title: 工具回了超过 16 MiB 的结果，旧版客户端会一直等到超时；3.13.0 只修好能认出编号的那部分
date: 2026-12-11
tags: Agent, MCP, Stdio, Transport, Line-Length
description: 工具通过 stdio 回了超过 16 MiB 的一行结果时，rmcp 3.12.1 及更早会把这行丢掉，调用方一直等到自己超时。3.13.0 只在能认出这条响应的 id 时立刻以 -32603 失败；认不出 id 的响应仍然没有回复。
---

## 0. 30 秒速览（问题卡）

### 卡片 1：超过 16 MiB 的工具结果被丢掉，调用一直等到超时

- **撞坑场景**：stdio 工具回了一行略大于 16 MiB 的结果。rmcp 3.12.1 及更早的客户端把这行丢掉，调用方收不到结果，也收不到错误，只能等到自己的超时。
- **反直觉根因**：不是服务端卡住，而是客户端读行时超过上限就把整行丢掉。3.12.1 只会给能认出 id 的超限请求回错误，超限响应仍被丢掉。
- **结构性铁律**：行长上限可以丢掉超长的一行，但不能让还在等这条结果的调用一直没有下文。
- **是否值得深读**：排查大结果调用一直等到超时、日志里只有丢弃记录时，看 §1B、§2、§3.2、§4；否则记住铁律即可。

### 卡片 2：3.13.0 没有把所有超限响应都改成立刻失败

- **撞坑场景**：升到 rmcp 3.13.0 后，有的超大结果会立刻报错，有的调用仍然等到超时，看起来像升级没生效。
- **反直觉根因**：3.13.0 只在能认出响应 id 时，才在本地用 `-32603` 结束这次等待。前缀和行尾都认不出 id 时，这一行仍被丢掉，调用方继续等。
- **结构性铁律**：按版本和能不能认出 id 分开判断。默认上限仍是 16 MiB；要收下更大的一行，用 3.13.0 的 builder 调高上限。
- **是否值得深读**：升级后仍有超时，或要调子进程行长时，看 §1C、§3.3、§3.4、§5；否则记住铁律即可。

---

工具通过 stdio 回了一行超过 16 MiB 的结果时，rmcp 3.12.1 及更早的客户端会把这一行丢掉。调用方既拿不到结果，也拿不到错误，只能等到自己的超时。值班容易判断成「服务端卡住了」「模型太慢」，于是加长超时或重试。rmcp 3.13.0 已经发布，并且带上了响应侧的修复，但只修了一半：能认出这条响应 `id` 的，调用会立刻以本地错误 `-32603` 失败；前缀和行尾都认不出 `id` 的，也就是 `LineRead::Oversized(None)`，3.13.0 仍然 `continue`，调用方照样沉默等待。

结论先行：**行长上限可以丢掉超长的一行，但不能让还在等的调用一直没有回复。** 已发布的 3.12.1 只给「能认出 id 的超限请求」补了 `-32600`；超限响应要到 3.13.0 才在能认出 id 时立刻失败。这是 MCP Transport Frame Limits 系列的一篇。相邻的 [静默截断](posts/silent_tool_result_truncation.md) 说的是结果已经到达之后，被 host 按长度裁掉。本篇的这一行在解析成 JSON-RPC 消息之前就被丢掉了，调用方一个结果块都没拿到。它也不是取消没有传到工具，不是 HTTP 会话 404，不是请求头把请求分进错误的协议版本，也不是 `outputSchema` 误伤 `input_required`。

## 1. 问题现象：大结果没有回来，调用却一直在等

### A. 历史：3.6.0 到 3.12.0，超限请求也没有回复

从 rmcp 3.6.0（[#1049](https://github.com/modelcontextprotocol/rust-sdk/pull/1049)）起，`AsyncRwTransport` 把单行 JSON-RPC 默认限制在 16 MiB，`DEFAULT_MAX_LINE_LENGTH = 16 * 1024 * 1024`。这样做是为了避免对端一直不换行，把进程内存撑爆。#1049 的说明写明：超过 16 MiB 的单条消息以前能送到，现在会被丢掉。

[#1395](https://github.com/modelcontextprotocol/rust-sdk/issues/1395) 记录了请求这一侧。作者称在 rmcp 3.7.0 上，stdio server 完成初始化后，收到一条参数里带大块内容、整行超过 16 MiB 的 `tools/call`。server 打出丢弃日志，这个 id 没有任何回复。**本轮没有重跑该复现。** #1395 已在 2026-12-01 以 completed 关闭。3.12.1 起，id 能从行首附近认出来的超限请求，会在整行读完后收到带这个 id 的 `-32600`（`Invalid Request`）。id 落在大段参数后面、认不出来的请求，在 3.12.1 上仍然没有回复。

### B. 仍在旧版上发生：客户端丢掉超限响应，调用等到超时

同一条传输反过来：server 已经生成了很大的 `content[].text`，客户端用 `TokioChildProcess` 读子进程的 stdout。这一行超过 16 MiB 时，3.12.1 及更早的客户端把它丢掉，正在等这个 id 的调用继续挂着。

[#1513](https://github.com/modelcontextprotocol/rust-sdk/issues/1513) 的标题是 “Client-side: oversized response hangs tool call until timeout”。作者称在 rmcp 3.12.0 和 3.11.0 上跑过：`12000000 bytes: ok in 127.65ms, 1 content items`，`17000000 bytes: no response after 30s`。**这些数字是作者的记录，本轮没有重跑，也不能写成 3.12.1 或 3.13.0 上的复跑。** #1513 已在 2026-12-08 以 completed 关闭。关闭评论里 “Neither change is in a release yet (latest is 3.12.1)” 是 2026-12-08 的状态。写稿时最新正式版是 **rmcp 3.13.0**，发布于 2026-12-09 22:54（北京时间），release notes 列出了 #1552 和 #1522。

连接本身没有断。超限之后，下一条普通请求仍可能成功。所以更容易被看成「这一次工具偶发卡住」，而不是「这一行被行长上限丢掉了」。

### C. 升到 3.13.0 之后：能认出 id 的会立刻失败，认不出的仍然等

3.13.0 的 `receive` 把超限行分成三种：

| 超限行 | 3.13.0 的处理 |
| --- | --- |
| 请求，并且能认出 id | 整行读完后，回带这个 id 的 `-32600` |
| 响应，并且能认出 id（行首附近，或内容后面、行尾扫描能找到） | 在本地返回 `-32603`，调用方看到 `ServiceError::ResponseTooLarge`，不写回对端 |
| `LineRead::Oversized(None)`：响应认不出 id，以及通知、非 JSON，还有认不出 id 的请求 | 仍然 `continue`，没有回复 |

所以不能把 3.13.0 写成「超限响应已经全部立刻失败」。

## 2. 根因：丢掉超长行，和结束正在等待的调用，不是同一件事

根因不是「没设上限」，而是把三件不同的事说成了一句「超长消息处理过了」：

| 层 | 实际做了什么 | 没有保证什么 | 常见误判 |
| --- | --- | --- | --- |
| (1) 行长上限 | 单行超过 16 MiB 就不再把整行交给解析 | 正在等这个 id 的调用会收到错误 | 「有上限 = 调用会失败返回」 |
| (2) 3.12.1 的请求回复 | 能认出 id 的超限**请求**，在整行读完后回 `-32600` | 超限**响应**也会通知正在等待的调用方 | 「请求侧已经会回错误 = 响应侧也不会挂」 |
| (3) 3.13.0 的响应失败 | 能认出 id 的超限响应，在本地以 `-32603` 结束等待 | 认不出 id 的响应也会失败 | 「升到 3.13.0 = 所有大结果都不会再等到超时」 |

3.12.0 的 `receive` 看到 `LineRead::Oversized` 时，只打日志 `Incoming message exceeded the maximum line length, discarding it`，然后 `continue`。请求和响应都走这一条，所以两边都可能没有回复。

3.12.1 的 `LineRead::Oversized` 带上一个可选的请求 id。`request_id_from_oversized_prefix` 要求前缀里同时有 `id` 和 `method`，才把它当成请求。响应没有 `method`，所以即使 id 在行首，3.12.1 也不会把它交给等待中的调用。`receive` 里是：

```rust
// rmcp-v3.12.1：只有认出请求 id 才排队回 -32600；响应走不到这里
LineRead::Oversized(id) => {
    if id.is_some() {
        self.pending_error_response = Some(PendingErrorResponse::Queue(id));
    }
    continue;
}
```

3.13.0 把认出的超限消息分成请求和响应。写稿时读的是 tag `rmcp-v3.13.0` 的 `crates/rmcp/src/transport/async_rw.rs`：

```rust
// rmcp-v3.13.0
LineRead::Oversized(Some(OversizedMessage::Request(id))) => {
    self.pending_error_response = Some(PendingErrorResponse::Queue(Some(id)));
    continue;
}
LineRead::Oversized(Some(OversizedMessage::Response(id))) => {
    return Some(RxJsonRpcMessage::<Role>::error(
        ErrorData::oversized_message(self.max_line_length),
        Some(id),
    ));
}
LineRead::Oversized(None) => {
    continue;
}
```

`ErrorData::oversized_message` 走 `internal_error`，错误码是 `-32603`。原文是：

`Incoming response exceeded the maximum line length ({max_line_length} bytes); raise it with AsyncRwTransport::with_max_line_length`

调用方再把这个本地错误映射成 `ServiceError::ResponseTooLarge { max_line_length }`。这不是写回对端的一条 JSON-RPC 回复，传输保持打开。不要把 #1552 开 PR 时正文里的 `-32600` / `ServiceError::McpError` 写成合入后的行为。

行首前缀认不出响应 id 时，3.13.0 还会用行尾扫描再找一次。两次都找不到，结果就是 `Oversized(None)`，仍然丢掉这一行。

```mermaid
flowchart TD
  L[读到超过上限的一行] --> V{客户端版本}
  V -->|3.12.1 及更早的响应| S[丢掉这一行，调用等到超时]
  V -->|3.13.0| I{能认出响应 id?}
  I -->|能| F[本地 -32603，调用立刻失败]
  I -->|不能 Oversized None| S
```

## 3. 机制与解法要点

### 3.1 先分清请求和响应，再分清版本

超限请求和超限响应不是同一次修复。3.12.1 已经包含请求侧的 #1471：能认出 id 的超限请求会得到 `-32600`。响应侧的 #1552 不在 3.12.1，在 3.13.0。排查时先看客户端版本，再看丢掉的是请求还是响应。

### 3.2 旧版上的超限响应：不要靠加长超时来“修好”

3.12.1 及更早把超限响应丢掉之后，没有本地错误交给等待中的调用。加长超时只会让这次等待更长。能改的是让结果不要挤在一行里：分块返回，或者把大内容放到资源里，让调用方按块取。这是业务上的规避，不是 3.12.1 客户端已经会立刻失败。

### 3.3 3.13.0：能认出 id 才立刻失败

升级到 3.13.0 后，能认出 id 的超限响应会让这次调用立刻以 `ServiceError::ResponseTooLarge` 失败。同一会话上，后面的普通调用仍可以成功。认不出 id 的响应仍然沉默。验收时要单独注入「认不出 id」这一格，不能只测行首带 id 的响应。

### 3.4 需要收下更大的一行时，用 3.13.0 的 builder 调高上限

3.13.0 给 `TokioChildProcessBuilder` 加了 `max_line_length`（#1522）。默认仍是 `DEFAULT_MAX_LINE_LENGTH`，也就是 16 MiB。`TokioChildProcess::new` 没有这个选项，行为不变。3.12.1 的 `TokioChildProcess` 没有这个 builder 选项。调高上限是为了让更大的一行能够被读进来；它不会让认不出 id 的超限行自动变成一条错误。

`AsyncRwTransport::with_max_line_length` 在更早的版本里就可以改传输自己的上限。子进程这条路径以前把传输建成 `AsyncRwTransport::new(stdout, stdin)`，没有把行长露出来。3.13.0 的 builder 才把这个上限接到子进程 stdout 上。

## 4. 同一条业务链：入库单 INGEST-17MIB

同一条入库单 `INGEST-17MIB`：工具 `ingest_file` 要把一份略大于 16 MiB 的内容写进仓库，或者工具回一份略大于 16 MiB 的文本。下面是设计示例，用来对照 §3，不是线上复盘。

### BAD：3.12.1 客户端读到超限响应，调用一直等到超时

host 用 rmcp 3.12.1 的 `TokioChildProcess` 调 `ingest_file`。server 已经把大段文本放进响应，这一行超过 16 MiB。客户端丢掉这一行，没有把错误交给正在等的调用。值班看到调用一直不返回，去加长超时或重试（回扣 §1B、§3.2）。

同一条业务如果反过来，是 host 发出一条超过 16 MiB 的请求：id 能在行首附近认出来时，3.12.1 的 server 会回带这个 id 的 `-32600`。那是请求侧，不要和这次响应挂起写成同一种结果。

```text
# 控制流示意，不是 SDK 源码，也不是本轮跑出来的日志
# 3.12.1 客户端，响应行 > 16 MiB
read oversized response line
discard the line
continue reading later lines
# 等待这个 id 的 call_tool 没有结果，也没有错误，直到调用方自己超时
```

### GOOD：3.13.0 上，能认出 id 的响应立刻失败；需要大行时调高上限

同一张入库单，客户端换成 3.13.0。响应行超过 16 MiB，并且能认出 id 时，客户端在本地结束这次等待，错误是 `-32603` / `ServiceError::ResponseTooLarge`，文案里带当前上限。host 据此改成分块或资源读取，而不是空等（回扣 §3.3）。

如果业务确实要在一行里收下更大的结果，用 `TokioChildProcessBuilder::max_line_length` 把上限调到足够大。不调的话，默认仍是 16 MiB（回扣 §3.4）。

如果这一行超限，但前缀和行尾都认不出 id，3.13.0 仍然 `continue`。这次调用仍可能等到超时。GOOD 不能写成「3.13.0 上所有超限响应都会立刻失败」。

```text
# 控制流示意，对应 3.13.0 源码分支
if oversized response and id recovered:
    fail locally with -32603 / ResponseTooLarge
    do not write back to the peer
elif oversized and id not recovered:
    continue   # 调用方仍可能等到超时
```

## 5. 发版清单

写稿时按 tag `rmcp-v3.12.0`、`rmcp-v3.12.1`、`rmcp-v3.13.0` 的源码分支做了独立控制流模型：**17/17 通过**（`/workspace/draft-out/stdio_max_line_length_model_tests.py`）。这不是 Rust SDK 集成测试，也没有重跑 issue 作者的脚本。

- [ ] **注入：** 客户端是 rmcp 3.12.1 或更早，stdio 响应一行略大于 16 MiB，id 能认出 → **期望：** 记录为这次调用会等到调用方自己的超时；不要期望立刻得到 `-32603`
- [ ] **注入：** 客户端是 rmcp 3.13.0，同样的超限响应，id 能认出（行首附近，或内容后面能被行尾扫描找到）→ **期望：** 立刻得到本地 `-32603` / `ServiceError::ResponseTooLarge`，文案含 `Incoming response exceeded the maximum line length`，不写回对端；同一会话随后一次普通调用仍能成功
- [ ] **注入：** 客户端是 rmcp 3.13.0，超限响应的 id 认不出来，对应 `LineRead::Oversized(None)` → **期望：** 仍然没有回复，调用方仍可能等到超时。不要写成 3.13.0 已经全部修好
- [ ] **注入：** 超限的 `tools/call` 请求，id 能认出 → **期望：** 3.12.1 和 3.13.0 在整行读完后回带这个 id 的 `-32600`。同一条请求在 3.6.0 到 3.12.0 上没有这条回复
- [ ] **注入：** 超限请求的 id 在大段参数后面，认不出来 → **期望：** 3.12.1 和 3.13.0 仍然没有回复
- [ ] **注入：** 超限之后再发一条普通请求 → **期望：** 连接仍能处理后面的请求。不要把「后面还活着」当成「上一次也成功了」
- [ ] **注入：** 用 3.13.0 的 `TokioChildProcessBuilder::max_line_length` 调高上限，再发一条原先超限、现在低于新上限的响应 → **期望：** 这一行能被读进来。不调用这个选项时，默认仍是 16 MiB。3.12.1 没有这个 builder 选项
- [ ] **回归锁：** 通知、非 JSON 的超限行保持沉默。不要为了修响应挂起，重新引出没有 id 的报错

## 6. 小结与参考

- **3.12.1 及更早：** 超限响应被丢掉，调用方等到自己的超时。3.12.1 补上的是能认出 id 的超限请求，回复 `-32600`。
- **3.13.0：** 能认出 id 的超限响应立刻以本地 `-32603` / `ServiceError::ResponseTooLarge` 失败。`LineRead::Oversized(None)` 仍然 `continue`。
- **调高上限：** 3.13.0 的 `TokioChildProcessBuilder::max_line_length` 可以调高子进程 stdout 的行长，默认仍是 16 MiB。
- **版本事实：** 最新正式版是 rmcp 3.13.0。#1513 已关闭。不要把 3.13.0 写成已经修好所有超限响应。

系列位置：MCP Transport Frame Limits。相邻的一篇是 [静默截断](posts/silent_tool_result_truncation.md)：那篇裁的是已经到达的内容，本篇是这一行在变成消息之前被丢掉。下一篇以选题库里的 ready 为准，不在这里预写。

### 参考

- [rust-sdk#1395](https://github.com/modelcontextprotocol/rust-sdk/issues/1395) — 超限请求没有回复；已关闭。这是 3.12.1 之前的请求侧问题
- [rust-sdk#1471](https://github.com/modelcontextprotocol/rust-sdk/pull/1471) — 请求侧修复，已在 rmcp 3.12.1
- [rust-sdk#1513](https://github.com/modelcontextprotocol/rust-sdk/issues/1513) — 超限响应让调用等到超时；2026-12-08 以 completed 关闭。作者打印的字节数和耗时，本轮没有重跑
- [rust-sdk#1552](https://github.com/modelcontextprotocol/rust-sdk/pull/1552) — 能认出 id 的超限响应改为本地失败；在 3.13.0，不在 3.12.1
- [rust-sdk#1522](https://github.com/modelcontextprotocol/rust-sdk/pull/1522) — `TokioChildProcessBuilder::max_line_length`；在 3.13.0，不在 3.12.1
- [rmcp-v3.13.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.13.0) — 写稿时的最新正式版，notes 列出 #1552 和 #1522
- [async_rw.rs @ rmcp-v3.13.0](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.13.0/crates/rmcp/src/transport/async_rw.rs) — 三种超限分支
- [async_rw.rs @ rmcp-v3.12.1](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.12.1/crates/rmcp/src/transport/async_rw.rs) — 只给认出的请求 id 排队回复
- [child_process.rs @ rmcp-v3.13.0](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.13.0/crates/rmcp/src/transport/child_process.rs) — builder 的 `max_line_length`，默认仍是 16 MiB
