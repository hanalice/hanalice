---
title: 服务端在 initialize 里顺手发了一条通知，客户端就永久连不上了
date: 2026-12-25
tags: [agent, mcp, rust-sdk, handshake, reliability]
description: rmcp 3.15.0 及更早在 initialize 处理函数里通过 context.peer 发送通知或请求会永久卡死，因消费 peer_rx 的服务循环尚未启动；3.16.0 起（截至 3.17.0 沿用）改为握手期先排空排队、先发 InitializeResult 再重放通知并立刻拒绝握手期请求。
---

本篇归属 **MCP Server Runtime Boundaries** 专题，与[列表一更新就卡死](mcp_list_changed_reload_blocks_receive_loop.md)和[长调用跑满五分钟，会话被当成空闲收掉](mcp_session_keep_alive_evicts_inflight.md)互为边界：前者发生在服务运行后，接收循环被通知处理函数卡住；后者发生在会话建立后，连接被空闲计时拆掉；本篇发生在服务循环**还没启动**时，`initialize` 握手阶段向外发消息，客户端便永久连不上且没有任何报错。

## 0. 30 秒速览（问题卡）

### 卡 1（原始故障）：`initialize` 后超时、无日志

- **撞坑场景：** 在 `initialize` 里通过 `context.peer` 发通知或反向请求，客户端 5 秒后超时，服务端没有错误日志。
- **反直觉根因：** 发送方等主循环消费 `peer_rx`，主循环却等 `InitializeResult` 发出后才启动，双方互等。
- **结构性铁律：** 升级到 `rmcp 3.16.0+`；通知尽量移到 `on_initialized`；握手期不要发反向请求，修复版应立即返回 `invalid_request`。
- **是否值得深读：** 排查无日志连接超时，或自定义 `initialize` 时，看第 1、2、4 节。

### 卡 2（修复边界一）：提前启动服务循环，首包顺序错了

- **撞坑场景：** 为避开死锁，把 `initialize` 提前放进服务循环，结果 Streamable HTTP 会话初始化错乱。
- **反直觉根因：** `LocalSessionWorker` 会把传输层写出的第一条消息当成初始化响应，通知不能排在 `InitializeResult` 前面。
- **结构性铁律：** 握手期通知先暂存，必须先发 `InitializeResult`，再按顺序重放通知。
- **是否值得深读：** 准备修改握手流程，或想理解为什么不能照搬 #1263 时，看第 3.1 节。

### 卡 3（修复边界二）：重放通知时，两端再次卡住

- **撞坑场景：** 已经做到“先响应、后重放”，但重放期间客户端发来 `notifications/initialized` 或首条业务请求，两端再次堵死。
- **反直觉根因：** 服务端只写不读；如果客户端也“先写后读”，双工通道会把两端一起堵死。
- **结构性铁律：** 重放时同时监听 `transport.send(...)` 和 `transport.receive()`，暂存入站消息，再交给 `serve_inner` 优先处理。
- **是否值得深读：** 修改通知重放逻辑时，看第 3.2 节第 5 点和发版清单。

## 1. 问题现象

写 MCP 服务端时，一个看似合理的做法是：在 `initialize` 处理函数里加载或刷新工具目录，顺便调用 `context.peer.notify_tool_list_changed().await`，让客户端一连上就更新列表。代码编译通过，也没有警告，但客户端一连上来就卡住。

rust-sdk #1646 的报告者在提交 `41f804f` 上复现了两种传输下的同一现象：

- **内存双工传输：** 客户端发出 `initialize` 后等不到 `InitializeResult`，5 秒后超时；服务端没有崩溃，也没有错误日志。
- **带 `LocalSessionManager` 的 Streamable HTTP：** 同样在 5 秒后超时，服务端始终没有发出 `InitializeResult`，客户端连一个字节的错误响应都拿不到。

上述复现与后续修复 PR 中的测试结果，均为报告者与 PR 作者陈述，本文作者未重跑其 `cargo test`。rust-sdk #1646 已于 2026-12-16 以 `completed` 关闭。

这个坑最容易和[列表一更新就卡死](mcp_list_changed_reload_blocks_receive_loop.md)混淆，但发生时机不同：那一篇是握手完成后，正在运转的接收循环因通知处理函数里 `await list_tools` 而回不去；本篇是**接收与服务循环根本还没启动**，服务端在写出 `InitializeResult` 之前就把自己锁死了。它也不同于 [Streamable HTTP 404 卡死](mcp_streamable_http_404_session_stuck.md)：后者至少返回 HTTP 404，本篇没有任何错误响应。

## 2. 根因：`initialize` 和主循环互等

核心原因只有一句话：**通过 `context.peer` 发出的通知，要等服务端主循环消费内部通道 `peer_rx` 并确认后才返回；负责消费的主循环 `serve_inner`，却要等 `initialize` 返回、发出 `InitializeResult` 后才启动。**

本文逐行核对了 `rmcp-v3.15.0`（标签 `64dcfe7c`）、`rmcp-v3.16.0`（标签 `f774ca2d`）和截至 2026-12-25 最新正式版 `rmcp-v3.17.0`（2026-12-22 21:53 北京时间发布，标签 `e447c074e8`）。`3.17.0` 的 `crates/rmcp/src/service/server.rs` 与 `3.16.0` 字节完全一致，完整保留修复。

在 `3.15.0` 的 `crates/rmcp/src/service/server.rs` 中：

- 第 615 行创建 `(peer, peer_rx)` 通道。
- 第 754 行直接 `match service.handle_request(request, context).await`，执行 `initialize` 处理函数。
- 第 773–778 行才把 `InitializeResult` 写给传输层，第 789 行才进入 `serve_inner(...)`。
- 真正读取 `peer_rx` 并给发送方回执的代码，位于 `crates/rmcp/src/service.rs` 的 `serve_inner` 循环。

因此，只要 `initialize` 里 `await` 了 `context.peer.notify_tool_list_changed()`，或其他通过 `context.peer` 发往 `peer_rx` 的调用，就会形成闭环：

`initialize` 等 `peer_rx` 被消费 → `peer_rx` 等 `serve_inner` 启动 → `serve_inner` 等 `initialize` 返回并发出 `InitializeResult`。

没有一方报错，也没有一方能继续推进。

## 3. 机制 / 解法要点

### 3.1 为什么不能简单修：首包必须是 `InitializeResult`

同一文件第 713–716 行显示，早期修复 #1263 曾把第一条非 `initialize` 请求直接塞进队列，交给 `serve_inner` 派发。注释也说明了原因：处理函数可能通过 `peer` 发通知，只有服务循环开始消费 `peer_rx`，通知才能完成。

但 `initialize` 不能照搬。PR #1647 正文指出，在 Streamable HTTP 会话模式下，`LocalSessionWorker` 会把传输层写出的**第一条消息**当成 `initialize` 响应。如果先把 `tools/list_changed` 等通知写到传输层，会话初始化协议就会错乱。

### 3.2 正确修复的六条要点

PR #1647 于 2026-12-16 合并，提交为 `8544d2d3`，并随 `rmcp-v3.16.0` 发布。对照修复版 `server.rs` 第 751–848 行，解法同时守住六条要点：

1. **握手期间边执行处理函数，边排空 `peer_rx`。** 服务端用 `tokio::select!` 同时等待 `service.handle_request(request, context)` 和 `peer_rx.recv()`，不再让通知发送方独自等待主循环启动。
2. **通知先确认、暂存，不提前写往传输层。** 收到 `PeerSinkMessage::Notification` 后，立刻通过 `responder.send(Ok(()))` 放行调用方，并把通知暂存到 `early_notifications` 队列。
3. **握手期反向请求立即失败。** 收到 `PeerSinkMessage::Request` 后，通过 `responder.send(Err(...))` 返回 `invalid_request`，原文为 `"requests cannot be sent until the initialize response has been sent"`，避免无限挂起。
4. **先写 `InitializeResult`，再按顺序重放通知。** 第 797–805 行先向传输层发出初始化响应，保证 Streamable HTTP 会话的首包顺序；第 810–832 行再依次写出暂存通知，使它们排在后续后台任务消息之前。
5. **重放通知时继续读取客户端入站消息。** 重放循环用 `tokio::select!` 同时监听 `transport.send(...)` 和 `transport.receive()`，把客户端抢先发来的 `notifications/initialized` 或首条业务请求暂存到 `received_during_replay`，随后交给 `serve_inner` 优先处理。源码第 825 行注释指出：如果客户端“先写后读”，服务端只顾写通知而不读入站消息，双工通道会把两端一起堵死。
6. **业务侧分清“绕开”和“修好”。** 升级到 `3.16.0+` 可直接获得上述修复；更稳妥的业务设计，是把非必要的状态变更通知放到收到 `notifications/initialized` 后再发。旧版中把发送放进 `tokio::spawn`，只能让 `initialize` 先返回，属于临时绕开：通知仍要等服务循环启动后才写出，反向请求也不会因此得到明确拒绝。

## 4. 同一条业务链：错法 → 改法 → 崩溃点

用业务链 `CATALOG-BOOT-7` 对照改前和改后：一台基于 `rmcp` 的 MCP 服务端在握手阶段从配置加载动态工具目录，希望客户端一连上就看到最新工具清单。

### 4.1 错法：旧版在 `initialize` 里直接 `await context.peer`

```rust
// BAD: rmcp 3.15.0 及更早。
// 此时消费 peer_rx 的 serve_inner 尚未启动。
async fn initialize(
    &self,
    request: InitializeRequestParams,
    context: RequestContext<RoleServer>,
) -> Result<InitializeResult, McpError> {
    self.load_catalog_for_client(&request.client_info).await?;
    // 对应第 2 节：等待 peer_rx 被消费，InitializeResult 无法写出。
    context.peer.notify_tool_list_changed().await?;
    context.peer.set_peer_info(request.clone());
    self.negotiate_initialize(&request)
}
```

在这条链路上，无论使用内存双工还是 Streamable HTTP，客户端都会在发完 `initialize` 后一直等到超时。如果改为在 `initialize` 里通过 `context.peer` 发起采样或信息补充请求，旧版同样会永久挂起且没有错误提示。

### 4.2 改法：升级依赖，并把非必要通知移到 `on_initialized`

优先同时做两件事：

1. **升级到 `rmcp 3.16.0+`。** 对应第 3.2 节第 1–5 点：握手期通知先得到确认并进入暂存队列，服务端先写出 `InitializeResult`，再按顺序发出 `notifications/tools/list_changed`，重放时也不漏读客户端消息；握手期反向请求立即返回 `invalid_request`。
2. **把业务通知收口到 `on_initialized`。** 对应第 3.2 节第 6 点：非握手必需的列表变更，不在初始化响应之前发送。

```rust
// GOOD: rmcp 3.16.0+；非握手必需通知放到 initialized 阶段。
async fn initialize(
    &self,
    request: InitializeRequestParams,
    context: RequestContext<RoleServer>,
) -> Result<InitializeResult, McpError> {
    self.load_catalog_for_client(&request.client_info).await?;
    // 对应第 3.2 节第 6 条：initialize 只完成握手。
    context.peer.set_peer_info(request.clone());
    self.negotiate_initialize(&request)
}

async fn on_initialized(&self, context: NotificationContext<RoleServer>) {
    // InitializeResult 已写出，serve_inner 已运行。
    let _ = context.peer.notify_tool_list_changed().await;
}
```

> 核验说明：本文未重跑上游 PR #1647 作者报告的两个 `cargo test` 用例：`initialize_handler_using_its_peer_does_not_hang` 与 `initialize_handler_using_its_peer_completes_an_http_session`。除逐行核对 `3.15.0`、`3.16.0` 与 `3.17.0` 的 `crates/rmcp/src/service/server.rs` 源码差异外，本地已用独立的 Python `asyncio` 控制流模型（非真实 Rust SDK 集成测试）验证：`3.15.0` 死锁、`3.16.0+` 先发 `InitializeResult` 再重放通知、握手期反向请求立即返回 `invalid_request`，以及重放期间边写边读不阻塞的全部断言。

## 5. 发版前清单

- [ ] **版本核对：** 检查 `Cargo.lock`，确认 `rmcp` 已升至 `3.16.0+`，不要停留在 `3.15.0` 及更早版本。
- [ ] **注入点 1——旧版超时复现：** 若需排查 `3.15.0`，在 `initialize` 里调用 `context.peer.notify_tool_list_changed().await`，核对服务端是否没有写出 `InitializeResult`。
- [ ] **注入点 2——`tokio::spawn` 边界：** 如果旧代码曾用 `tokio::spawn` 包住通知发送，确认团队清楚这只是临时绕开，并非修复；升级后去掉不必要的绕行，或改到 `on_initialized`。
- [ ] **注入点 3——消息顺序验收：** 在修复版运行同一个握手发通知用例，覆盖内存传输与 Streamable HTTP 会话模式，验证收包顺序严格为先 `InitializeResult`，后 `notifications/tools/list_changed`。
- [ ] **注入点 4——反向请求快速失败：** 在修复版的 `initialize` 里通过 `context.peer` 发一条请求，验证立即返回 `invalid_request`：`"requests cannot be sent until the initialize response has been sent"`，连接不再挂死。
- [ ] **注入点 5——重放期间双工验收：** 在暂存通知重放期间，让客户端立即发送 `notifications/initialized` 或首条业务请求，验证服务端继续读取入站消息；重放完成后双方仍能继续通信，不出现只写不读导致的阻塞。

## 6. 小结与参考

MCP 服务端启动时，不能假设“一进处理函数就能随便双向发消息”：`InitializeResult` 写出之前，既要守住传输层首包顺序，也要面对消费 `peer_rx` 的主循环尚未启动的现实。

把 `rmcp` 升到 `3.16.0+`，并尽量把动态通知放到 `on_initialized`，就能避开“连不上还没任何报错”的静默死锁。

### 相关已发文（边界对照）

- [列表一更新就卡死](mcp_list_changed_reload_blocks_receive_loop.md)：接收循环已经运行，但通知处理函数里 `await` 拉取列表把它卡住；本篇是服务循环尚未启动，`initialize` 等一个没人消费的发送通道。
- [长调用跑满五分钟，会话被当成空闲收掉](mcp_session_keep_alive_evicts_inflight.md)：会话建立后被服务端空闲计时器拆掉；本篇是在握手阶段就根本连不上。
- [Streamable HTTP 404 卡死](mcp_streamable_http_404_session_stuck.md)：会话丢失后服务端返回 HTTP 404；本篇没有任何错误响应，客户端直接等到超时。

### 参考资料

- [rust-sdk #1646](https://github.com/modelcontextprotocol/rust-sdk/issues/1646)：主线问题单，`initialize` 处理函数使用 `context.peer` 导致握手挂死，2026-12-16 以 `completed` 关闭。
- [rust-sdk #1647](https://github.com/modelcontextprotocol/rust-sdk/pull/1647)：修复 PR，`fix(server): unblock peer use in initialize`，2026-12-16 合入，提交 `8544d2d3`；正文说明了 Streamable HTTP 首包必须是 `initialize` 响应的原因。
- [rmcp-v3.16.0 正式版发布页](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.16.0)：首次包含 #1647 修复的正式版，2026-12-18 04:06 北京时间发布。
- [rmcp-v3.17.0 正式版发布页](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.17.0)：截至 2026-12-25 最新正式版，2026-12-22 21:53 北京时间发布，标签 `e447c074e8`；`server.rs` 与 `3.16.0` 一致并完整保留该修复。
