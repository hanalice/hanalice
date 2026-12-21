---
title: "SSE 断线带着 Last-Event-ID 重连，服务端把读过的那条又发了一遍"
date: 2026-12-18
tags: [agent, mcp, streamable-http, sse, reliability]
description: "MCP Streamable HTTP 断线带 Last-Event-ID 重连时，rmcp 3.12.1 把该序号原样传给含起点的重放函数，导致已读事件重复投递；从 3.13.0 起（截至 3.16.0 沿用）改为从下一条重放并错开单独流编号 0。"
---

> 本篇归属 **MCP Server Runtime Boundaries** 专题，与 [长调用跑满五分钟，会话被当成空闲收掉](mcp_session_keep_alive_evicts_inflight.md) 和 [Streamable HTTP 404 卡死](mcp_streamable_http_404_session_stuck.md) 互为边界：前两篇写的是会话被拆掉或 404 后卡住，本篇写的是会话还在、重连也成功了，但服务端重放起点错了一格，把客户端刚读过的那条事件又发了一遍。

## 0. 30 秒速览（问题卡）

### 卡 1：重放起点错一格，已读事件再投一遍
- **撞坑场景：** SSE 断线后客户端带 `Last-Event-ID` 重连，恢复流却把刚读过的那条又发了一遍，导致通知和反向请求重复跑。
- **反直觉根因：** `rmcp 3.12.1` 把序号原样传给含起点的 `CachedTx::sync`，把已读位置当成了重放起点。
- **结构性铁律：** 续传须从 `Last-Event-ID` 下一条开始；`sync` 保留含起点语义，由调用方 `+1`。
- **是否值得深读：** 排查 SSE 续传或升级 `rmcp` 时必读。

### 卡 2：单独通知流编号 `0` 撞车
- **撞坑场景：** 单独 `GET /mcp` 流只读到开头空事件（编号 `0`）就断线，带 `Last-Event-ID: 0` 重连时分不清是否读过首条业务事件。
- **反直觉根因：** 开头空事件不进缓存却占了 `0`，`rmcp 3.12.1` 的 `new_common` 也从 `0` 起编，两类事件撞号。
- **结构性铁律：** 同会话事件编号须全局唯一；单独流缓存从 `1` 起编，把 `0` 留给开头空事件。
- **是否值得深读：** 自建多流 SSE 编号重放时看第 2、5 节即可。

---

## 1. 问题现象

线上用 MCP Streamable HTTP 跑长任务时，连接在代理切换或网络抖动后断开，客户端自动重连，表面上一切顺利：会话还在，恢复连接返回 HTTP 200，后续事件也陆续到达。但业务日志里出现了重复动作：

- 一条进度通知被客户端的处理函数执行了两次，界面或计费埋点里出现一模一样的进度记录。
- 更危险的是，如果断线前客户端刚收到的不是普通通知，而是挂在这条请求流上的服务端反向请求——例如向用户追问输入的 `elicitation`（信息补充请求）或让客户端代调模型的 `sampling`（采样请求）——重连后客户端会再次收到同一条请求并重新执行一次。
- 排障时很容易把锅甩给业务层：「是不是服务端把通知发了两遍？」或者「是不是客户端自己发起了重试？」查服务端业务日志，那条进度或请求明明只产生过一次；查抓包才会发现，重复的那条正是在重连的恢复流里，带着和断线前完全相同的 `id` 又发了一遍。

在 [rust-sdk #1577](https://github.com/modelcontextprotocol/rust-sdk/issues/1577) 中，报告者给出了清晰现象（以下为报告者与修复 PR 作者在问题单与修复 PR 中的陈述，本文作者未重跑其 `cargo test`）：默认配置下，请求流依次发出 `0/0`（开头空事件，规范里叫 `priming` 事件，用于下发重试间隔和初始编号）、`1/0`、`2/0`。客户端读到 `1/0` 后断线，带着 `Last-Event-ID: 1/0` 重连，修复前的服务端在恢复流里返回了 `1/0` 和 `2/0`，而不是只返回 `2/0`。客户端按正常逻辑记录最后收到的事件编号并在重连时回传，且不会自动按事件编号做去重，结果刚处理完的 `1/0` 又跑了一遍。

需要提前划清两类容易混淆的邻近现象：

- **不是客户端丢了续传位置导致漏事件：** 例如 [typescript-sdk #2499](https://github.com/modelcontextprotocol/typescript-sdk/issues/2499)（仍未关闭）里，续传流在还没收到新的带编号事件时又断开了，客户端本地没把打开这条流时的续传标记写回 `lastEventId`，下次重连不带 `Last-Event-ID`，结果是**漏掉事件**。本文的问题方向正好相反：客户端正确带上了 `Last-Event-ID`，但服务端把已经读过的那条**多发了一遍**。
- **不是同一次读取里的乱序或路由错位：** [进度和结果同包被当成断连](mcp_progress_same_chunk_unknown_token.md) 发生在同一次读取内，[回复发错了请求](mcp_request_stream_id_key_collision.md) 是 JSON-RPC 请求编号撞键；本篇出问题的是跨连接重放时的 **SSE 事件编号** 偏移。

---

## 2. 根因

核心原因只有一句话：**协议把 `Last-Event-ID` 定义为「客户端已经收到的最后一条」，但服务端重放时把它当成了「包含本条在内的重放起点」；同时在单独 `GET /mcp` 流上，开头空事件和第一条缓存事件共用了编号 `0`。**

按规范和源码拆成三层核对（本文直接核对了 `rmcp-v3.12.1`、`rmcp-v3.13.0` 与截至 2026-12-18 最新正式版 `rmcp-v3.16.0` 的 `crates/rmcp/src/transport/streamable_http_server/session/local.rs`）：

### 2.1 规范层：`Last-Event-ID` 是已读边界，重放必须在其之后

MCP 2025-11-25 传输规范 [Resumability and Redelivery](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/8ac6f19d8ba53dde4860021ab9e7f3e1187f120f/docs/specification/2025-11-25/basic/transports.mdx) 明确写了两条约束：

1. 客户端带 `Last-Event-ID` 重连，是用来标明**它收到的最后一条事件编号**（"to indicate the last event ID it received"）；服务端可以重放**在那条事件之后**本应发往该断线流的消息（"replay messages that would have been sent after the last event ID, *on the stream that was disconnected*"）。
2. 事件编号在该会话的所有流之间必须全局唯一。

也就是说，收到 `Last-Event-ID: 1/0` 时，`1/0` 已经在客户端手里了，服务端只能发 `1/0` 之后的事件，不能把 `1/0` 再送一遍。

### 2.2 已发布的 `rmcp 3.12.1`（及更早）：把 `last_event_id.index` 原样喂给含起点的 `sync`

查看 标签 `rmcp-v3.12.1`（提交 `f68d9017`）的 `local.rs`：

- `CachedTx::sync(&mut self, index: usize)`（第 331–353 行）先取缓存队头事件的序号 `front_event_id.index`，算出跳过条数 `sync_index = index.saturating_sub(front_event_id.index)`，再执行 `self.cache.iter().skip(sync_index)`。假设缓存里是 `[0/0, 1/0, 2/0]`，队头序号为 `0`，传入 `index = 1` 时，`sync_index = 1`，跳过第 0 条（`0/0`），从索引 1（也就是 `1/0` 本身）开始发。
- `LocalSessionWorker::resume`（第 669–704 行）在请求流分支直接写 `let index = last_event_id.index; request_wise.tx.sync(index).await?;`；在单独 `GET /mcp` 流分支直接写 `self.resume_or_shadow_common(Some(last_event_id.index)).await`。

两条路径都把「最后已读序号」原封不动传给了「从该序号起（含本条）重放」的 `sync`。于是客户端读到 `1/0` 重连，服务端重放 `1/0` 和 `2/0`；客户端读到末尾 `2/0` 后断线重连，服务端仍把 `2/0` 再发一遍。

### 2.3 同一修复里的第二处：单独 `GET /mcp` 流的编号 `0` 撞车

在 `rmcp-v3.12.1` 的 `local.rs` 第 267–273 行，`CachedTx::new_common` 把单独通知流的 `starting_index` 设成了 `0`。但单独 `GET /mcp` 流刚建立时，上层发出的开头空事件（不进缓存）编号也是 `0`。结果：

- 缓存里第一条真正的业务事件编号同样是 `0`，违反了「会话内事件编号全局唯一」。
- 服务端收到 `Last-Event-ID: 0` 时，无法判断客户端是「刚收到开头空事件就断了，第一条业务事件还没读」，还是「第一条业务事件已经读完了」。

---

## 3. 机制与解法要点

PR [#1578](https://github.com/modelcontextprotocol/rust-sdk/pull/1578)（于 2026-12-08 合入 `rust-sdk` `main`，合并提交 `dc678036`）已经把这两处一起修好，并随 `rmcp-v3.13.0` 正式发布。截至 2026-12-18，最新正式版 `rmcp-v3.16.0`（2026-12-18 04:06 北京时间发布，标签 `f774ca2dc7`）的 `local.rs` 完整沿用了这一实现。

把解法拆成四个必须同时守住的要点（第 4 节改法直接对应这四条）：

1. **在边界处把「已读编号」显式转成「下一条重放起点」（`EventId::next_index`）。** `rmcp 3.13.0` 起在 `EventId` 上新增 `next_index(&self) -> usize`，实现为 `self.index.saturating_add(1)`，注释明确写明 `Last-Event-ID` 是客户端已收到的最后一条，重放必须从它之后开始。请求流与单独 `GET /mcp` 流两条 `resume` 路径统一改传 `last_event_id.next_index()`。
2. **不要改坏 `CachedTx::sync` 的「含起点重放」语义。** `sync(from_index)` 本身仍是从序号 `>= from_index` 的事件开始发，因为新打开的单独通知流（`establish_common_channel`）还没有读过任何事件，它靠传 `from_index = Some(0)` 把整份缓存从头重放出来。如果误把 `sync` 改成「不含起点」，新开流就会漏掉第一条缓存事件。
3. **单独 `GET /mcp` 流把 `0` 留给不进缓存的开头空事件，缓存事件从 `1` 起编。** `new_common` 把 `starting_index` 从 `0` 改为 `1`。事件编号对客户端是不透明字符串，改成从 `1` 起编不会破坏客户端协议兼容性，却彻底消除了 `Last-Event-ID: 0` 的二义性：收到 `0` 时 `next_index()` 得 `1`，刚好从第一条缓存业务事件开始全量重放。
4. **看清路径边界，别改错地方，也别把外部存储当成同病。** 在 `LocalSessionManager::resume`（`local.rs` 第 136–151 行）里，如果服务端配置了外部 `EventStore`，会直接走 `event_store.replay_events_after(&last_event_id)` 并返回，这个接口的语义本来就是「重放该编号**之后**的事件」，#1578 没有改这条路径，也不存在本文的重复重放缺陷。

---

## 4. 同一条业务链：错法→改法

用同一条长任务业务链 `JOB-SSE-9` 对照改前和改后。场景：客户端通过 Streamable HTTP 发起一次长任务调用，服务端在请求流上先下发开头空事件 `0/0`，随后发出第 1 条进度通知 `1/0`（或一条挂在该请求流上的反向确认请求）和第 2 条后续事件 `2/0`。客户端读完 `1/0` 并执行完处理函数后网络闪断，随即带着 `Last-Event-ID: 1/0` 发起重连。

### 4.1 错法（已发布的 `rmcp 3.12.1` 及更早）

服务端 `LocalSessionWorker::resume` 直接把 `last_event_id.index` 传给含起点的 `sync`，同时单独通知流 `new_common` 从 `0` 起编：

```rust
// BAD: rmcp 3.12.1 (tag f68d9017) local.rs
// 1) 请求流 resume 直接传 last_event_id.index，而 sync 包含该序号本身
let index = last_event_id.index;
request_wise.tx.sync(index).await?;

// 2) 单独 GET /mcp 流 resume 同样原样传 index
None => {
    self.resume_or_shadow_common(Some(last_event_id.index)).await
}

// 3) 单独 GET /mcp 流缓存也从 0 起编，与不进缓存的 priming 事件编号 0 撞号
fn new_common(...) -> Self {
    Self::new(tx, None, 0, format!("{session_id}:common"), event_store)
}
```

在这条 `JOB-SSE-9` 链路上会发生三件坏事：

- 客户端带 `Last-Event-ID: 1/0` 重连，恢复流发回 `1/0` 和 `2/0`；`1/0` 对应的进度处理函数再跑一次，如果 `1/0` 是 `elicitation` 或 `sampling` 反向请求，客户端会再执行一次。
- 客户端就算已经读到了缓存末尾 `2/0`，断线后带 `Last-Event-ID: 2/0` 重连，服务端还是会把 `2/0` 再发一遍。
- 单独 `GET /mcp` 流上收到 `Last-Event-ID: 0` 时，服务端分不清客户端是只读了开头空事件，还是已经读过第一条业务事件。

### 4.2 改法（`rmcp 3.13.0` 起，截至最新正式版 `rmcp-v3.16.0` 沿用）

对应第 3 节的四条要点，把「已读位置」在 `resume` 入口转换成「下一条重放起点」，保持 `sync(from_index)` 的含起点语义，并把单独通知流缓存起点挪到 `1`：

```rust
// GOOD: rmcp 3.13.0 (#1578, dc678036) 起至 rmcp-v3.16.0 (tag f774ca2dc7) local.rs
impl EventId {
    /// Last-Event-ID 指向客户端已收到的最后一条，重放必须从下一条开始
    fn next_index(&self) -> usize {
        self.index.saturating_add(1)
    }
}

// 1) 请求流 resume 改传 next_index()；sync 仍保持「从 from_index 起（含）重放」
request_wise.tx.sync(last_event_id.next_index()).await?;

// 2) 单独 GET /mcp 流 resume 同样改传 next_index()
None => {
    self.resume_or_shadow_common(Some(last_event_id.next_index())).await
}

// 3) 单独 GET /mcp 流把 0 留给不进缓存的开头空事件，缓存业务事件从 1 起编
fn new_common(...) -> Self {
    Self::new(tx, None, 1, format!("{session_id}:common"), event_store)
}
```

同样跑 `JOB-SSE-9`：

- 客户端读完 `1/0` 后带 `Last-Event-ID: 1/0` 重连，`next_index()` 为 `2`，恢复流只发 `2/0`，`1/0` 不再重复触发。
- 客户端读完末尾 `2/0` 后带 `Last-Event-ID: 2/0` 重连，`next_index()` 为 `3`，跳过整份 3 条缓存，恢复流不再重发 `2/0`（直接返回空重放并等待后续新事件）。
- 单独 `GET /mcp` 流上，开头空事件是 `0`，缓存事件从 `1` 起编：带 `Last-Event-ID: 0` 重连时 `next_index()` 为 `1`，准确重放全部缓存业务事件；带 `Last-Event-ID: 1` 重连时只从 `2` 开始重放。

> 核验说明：本文未重跑上游 `rust-sdk` 的 `cargo test`；除直接逐行核对 `rmcp-v3.12.1`、`rmcp-v3.13.0` 与 `rmcp-v3.16.0` 的 `local.rs` 源码外，本地已用独立的 Python 控制流模型（非真实 SDK 集成测试）验证了上述请求流、单独通知流、末尾续传、无效编号与外部 `EventStore` 路径的全部断言。

---

## 5. 发版清单

发布使用内置内存会话缓存的 MCP Streamable HTTP 服务端（或升级 `rmcp` 依赖）前，逐项核对并注入以下失败点：

- [ ] **版本核对：** 若项目依赖 `rmcp` 且使用内置内存会话（未配外部 `EventStore`），确认版本已升至 `rmcp 3.13.0` 及以上（截至 2026-12-18 最新正式版为 `rmcp-v3.16.0`），不要停留在 `3.12.1` 及更早版本。
- [ ] **注入点 1（请求流中间断线）：** 请求流上依次产生 `0/0`（开头空事件）、`1/0`、`2/0`，客户端带 `Last-Event-ID: 1/0` 重连。验证恢复流**只包含 `2/0`**，不包含 `1/0`。
- [ ] **注入点 2（请求流末尾断线）：** 同一请求流，客户端读完最后一条 `2/0` 后带 `Last-Event-ID: 2/0` 重连。验证恢复流**不再重发 `2/0`**。
- [ ] **注入点 3（单独 `GET /mcp` 流编号 0 不撞车）：** 建立单独 `GET /mcp` 通知流（开头空事件编号 `0`），产生至少 2 条业务事件。验证第一条缓存业务事件编号**不是 `0`**（从 `1` 起），且带 `Last-Event-ID: 0` 重连能重放全部缓存业务事件，带第一条业务事件编号重连时不再重复发第一条。
- [ ] **注入点 4（新开单独流不漏首条）：** 在客户端尚未打开单独 `GET /mcp` 流前先产生 2 条缓存事件，再首次打开单独流。验证 `sync` 仍保持含起点语义，2 条事件全部到达，没有因为改动误漏第一条。
- [ ] **边界确认（外部 `EventStore` 与客户端幂等）：** 若使用外部 `EventStore`，确认其 `replay_events_after` 严格排除传入的 `last_event_id` 本身；同时对可能由客户端主动重试或代理重放触发的敏感业务操作保留幂等键，不把传输层不重复当成唯一防线。

---

## 6. 小结与参考

断线续传里最容易栽的跟头，不是「忘了做重放」，而是「把已读边界当成重放起点」：`Last-Event-ID` 少加这一个 `1`，就会让每一次网络闪断都变成对最后一条事件的二次投递；单独通知流少让出这个 `0`，就会让「刚连上就断」和「已读首条」无法区分。把 `rmcp` 升到 `3.13.0` 及以上（当前最新正式版 `3.16.0`），并把上面 4 个注入点放进回归测试，就能把这类静默重复挡在发版前。

### 相关已发文（边界对照）
- [长调用跑满五分钟，会话被当成空闲收掉](mcp_session_keep_alive_evicts_inflight.md) — 会话被空闲计时拆掉，重连可能 404；本篇会话仍在，问题出在恢复流的重放起点。
- [Streamable HTTP 404 卡死](mcp_streamable_http_404_session_stuck.md) — 收到 404 后客户端不重新初始化；本篇重连返回正常流，但多发了一条已读事件。
- [进度和结果同包被当成断连](mcp_progress_same_chunk_unknown_token.md) — 同一次读取内的顺序与未知令牌问题；本篇是跨连接重放的重复投递。
- [回复发错了请求](mcp_request_stream_id_key_collision.md) — JSON-RPC 请求编号路由键冲突；本篇涉及的是 SSE 事件编号。

### 参考资料
- [rust-sdk #1577](https://github.com/modelcontextprotocol/rust-sdk/issues/1577) — 主线问题单（`LocalSessionWorker::resume` 重放包含 `Last-Event-ID` 本身，2026-12-08 以 `completed` 关闭）
- [rust-sdk #1578](https://github.com/modelcontextprotocol/rust-sdk/pull/1578) — 修复 PR（新增 `EventId::next_index` 并将 `new_common` 的 `starting_index` 改为 `1`，2026-12-08 合入，`dc678036`）
- [rmcp-v3.16.0 正式版发布页](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.16.0) — 截至 2026-12-18 最新正式版（2026-12-18 04:06 北京时间发布，标签 `f774ca2dc7`，沿用 #1578 修复）
- [MCP 2025-11-25 传输规范：Resumability and Redelivery](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/8ac6f19d8ba53dde4860021ab9e7f3e1187f120f/docs/specification/2025-11-25/basic/transports.mdx) — 定义 `Last-Event-ID` 语义与会话内事件编号全局唯一要求
- [typescript-sdk #2499](https://github.com/modelcontextprotocol/typescript-sdk/issues/2499) — 反向边界案例（客户端未把续传标记写回 `lastEventId` 导致重连漏事件，与本文服务端多发事件相反）
