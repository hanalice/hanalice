---
title: 服务端在 initialize 里顺手发了一条通知，客户端就永久连不上了
date: 2026-12-25
tags: [agent, mcp, rust-sdk, handshake, reliability]
description: rmcp 3.15.0 及更早在 initialize 处理函数里通过 context.peer 发送通知或请求会永久卡死，因消费 peer_rx 的服务循环尚未启动；3.16.0 起（截至 3.17.0 沿用）改为握手期先排空排队、先发 InitializeResult 再重放通知并立刻拒绝握手期请求。
---

> 本篇归属 **MCP Server Runtime Boundaries** 专题，与 [列表一更新就卡死](mcp_list_changed_reload_blocks_receive_loop.md) 和 [长调用跑满五分钟，会话被当成空闲收掉](mcp_session_keep_alive_evicts_inflight.md) 互为边界：前者讲的是服务已经跑起来后、接收循环被通知处理函数卡住；后者讲的是会话建好后被空闲计时拆掉；本篇讲的是服务循环**还没启动**，在 `initialize` 握手阶段顺手往外发消息，客户端就永久连不上且没有任何报错。

## 0. 30 秒速览（问题卡）

### 卡 1：握手期发通知导致静默死锁
- **撞坑场景：** 服务端在 `initialize` 处理函数里 `await` `context.peer` 发通知，客户端连接一直超时且无任何报错。
- **反直觉根因：** `rmcp 3.15.0` 等 `InitializeResult` 发出后才启动服务循环，但发通知要等该循环消费 `peer_rx` 才返回，双方互等。
- **结构性铁律：** 升级到 `rmcp 3.16.0+`（最新 `3.17.0`），或把通知移到 `on_initialized` 再发。
- **是否值得深读：** 写自定义 `initialize` 握手逻辑或查无日志超时时必读。

### 卡 2：首包顺序与握手期反向请求边界
- **撞坑场景：** 试图提前把 `initialize` 放进服务循环，或在握手里通过 `context.peer` 发请求，仍会乱序或卡死。
- **反直觉根因：** Streamable HTTP 会话模式要求首包必须是 `InitializeResult`，且重放排队通知时不顺带读入站消息会堵死双工通道。
- **结构性铁律：** 握手通知先入队、待响应写出后边读边重放；握手期反向请求必须立刻报错拒绝。
- **是否值得深读：** 自建 MCP 握手状态机或核对升级行为时看第 3、5 节即可。

---

## 1. 问题现象

写 MCP 服务端时，一个非常顺手的做法是在 `initialize` 处理函数里加载或刷新工具目录，顺便通过 `context.peer.notify_tool_list_changed().await` 通知客户端更新列表。代码编译通过，也没有任何警告，但客户端一连上来就卡住：

- 客户端发出 `initialize` 请求后，一直等不到 `InitializeResult`，最终只能触发连接超时。
- 服务端进程既没有崩溃，也没有打印任何错误日志，看起来像是「网络没通」或者「Streamable HTTP 会话没建起来」。
- 在 [rust-sdk #1646](https://github.com/modelcontextprotocol/rust-sdk/issues/1646)（2026-12-16 以 `completed` 关闭）中，报告者在 `41f804f` 上分别用内存双工传输和带 `LocalSessionManager` 的 Streamable HTTP 复现了同一现象：两条传输都在 5 秒后超时，服务端始终没有发出 `InitializeResult`（上述复现与后续修复 PR 中的测试结果均为报告者与 PR 作者陈述，本文作者未重跑其 `cargo test`）。

这个坑最容易和 [列表一更新就卡死](mcp_list_changed_reload_blocks_receive_loop.md) 搞混，但发生时机完全不同：那一篇发生在握手完成后，正在运转的接收循环因为通知处理函数里 `await` 了 `list_tools` 而回不去；本篇发生时，**接收与服务循环根本还没启动**，服务端在把 `InitializeResult` 写出去之前就把自己锁死了。它也不同于 [Streamable HTTP 404 卡死](mcp_streamable_http_404_session_stuck.md)——那里客户端至少收到了 HTTP 404，而本篇客户端连一个字节的错误响应都拿不到。

---

## 2. 根因

核心原因只有一句话：**通过 `context.peer`（对端句柄）发出的通知要等服务端主循环把内部通道 `peer_rx` 里的消息取走并确认后才返回，而负责消费 `peer_rx` 的主循环 `serve_inner` 偏偏要等 `initialize` 处理函数返回、发出 `InitializeResult` 之后才启动。**

直接逐行核对 `rmcp-v3.15.0`（标签 `64dcfe7c`）与修复后的 `rmcp-v3.16.0`（标签 `f774ca2d`）、截至 2026-12-25 最新正式版 [`rmcp-v3.17.0`](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.17.0)（2026-12-22 21:53 北京时间发布，标签 `e447c074e8`，其 `crates/rmcp/src/service/server.rs` 与 `3.16.0` 字节完全一致），可以清楚看到这层死锁以及为什么不能简单照搬旧修法：

### 2.1 `rmcp 3.15.0` 及更早：同步 `await` 锁死了未启动的 `serve_inner`

查看 `rmcp-v3.15.0` 的 `crates/rmcp/src/service/server.rs`：

- 第 615 行创建 `(peer, peer_rx)` 通道。
- 第 754 行直接 `match service.handle_request(request, context).await` 执行 `initialize` 处理函数。
- 第 773–778 行才会把 `InitializeResult` 写给传输层，第 789 行才进入 `serve_inner(...)` 主循环；而真正读取 `peer_rx` 并给发送方回执的代码，在 `crates/rmcp/src/service.rs` 的 `serve_inner` 循环里。

于是只要 `initialize` 处理函数里 `await` 了 `context.peer.notify_tool_list_changed()`（或任何通过 `context.peer` 发往 `peer_rx` 的调用），就会卡成闭环：`initialize` 等 `peer_rx` 被消费 → `peer_rx` 等 `serve_inner` 启动 → `serve_inner` 等 `initialize` 返回并发出 `InitializeResult`。没有一方报错，也没有一方能推进。

### 2.2 为什么 `initialize` 不能照搬「直接丢进服务循环」

在同一个 `server.rs` 的第 713–716 行，针对第一条非 `initialize` 请求，早期修复（`#1263`）曾把请求直接塞进队列交给 `serve_inner` 派发，注释也明确写了原因：处理函数可能通过 `peer` 发通知，只有服务循环开始消费 `peer_rx` 后通知才能完成。

但 `initialize` 不能照搬这套做法。PR [#1647](https://github.com/modelcontextprotocol/rust-sdk/pull/1647) 正文明确指出了原因：在 Streamable HTTP 会话模式下，`LocalSessionWorker` 会把传输层写出的**第一条消息**当成 `initialize` 响应。如果在 `InitializeResult` 之前就把 `tools/list_changed` 之类通知写到传输层，会话初始化协议本身就会错乱。

---

## 3. 机制与解法要点

PR [#1647](https://github.com/modelcontextprotocol/rust-sdk/pull/1647)（2026-12-16 合并，提交 `8544d2d3`）已随 `rmcp-v3.16.0` 发布，最新正式版 `rmcp-v3.17.0` 完整保留了这一实现。对照 `server.rs` 第 751–848 行，解法同时守住了四条要点（第 4 节改法直接对应）：

1. **握手处理期间用 `tokio::select!` 边跑 `handle_request` 边排空 `peer_rx`。** 服务端在等待 `service.handle_request(request, context)` 完成的同时监听 `peer_rx.recv()`：
   - 收到通知（`PeerSinkMessage::Notification`）时，立刻通过 `responder.send(Ok(()))` 放行调用方，并把通知暂存进 `early_notifications` 队列，不提前写往传输层。
   - 收到反向请求（`PeerSinkMessage::Request`）时，立刻通过 `responder.send(Err(...))` 返回 `invalid_request` 错误，原文为 `"requests cannot be sent until the initialize response has been sent"`，避免无限挂起。
2. **先写出 `InitializeResult`，再按原顺序重放暂存通知。** 第 797–805 行先向传输层发出 `InitializeResult`，保证 Streamable HTTP 会话模式下第一条消息严格是初始化响应；随后第 810–832 行在进入 `serve_inner` 之前把 `early_notifications` 依次写出，既不打乱首包顺序，也保证这批通知排在后续后台任务发送的消息之前。
3. **重放排队通知期间继续读取客户端入站消息，防止双工阻塞。** 重放循环里用 `tokio::select!` 同时监听 `transport.send(...)` 与 `transport.receive()`，把客户端抢先发来的消息（例如 `notifications/initialized` 或首条业务请求）暂存进 `received_during_replay`，随后一并交给 `serve_inner` 优先处理。源码第 825 行注释点明了原因：如果客户端「先写后读」，服务端只顾着写通知而不读入站消息，双工通道会把两端一起堵死。
4. **业务侧把「绕开」和「修好」分清。** 在 `rmcp 3.16.0` 及以上（当前 `3.17.0`）直接受益于上述机制；从业务设计看，更稳妥的做法是把非必要的状态变更通知放到收到客户端 `notifications/initialized` 之后再发。如果暂时卡在 `3.15.0` 无法升级，把发送放进 `tokio::spawn` 可以让 `initialize` 函数先返回，但这只是**绕开死锁的做法**，不是修复——排队的通知仍要等到 `serve_inner` 启动后才真正写出，且对 `peer` 反向请求仍无法给出明确拒绝。

---

## 4. 同一条业务链：错法→改法

用同一条服务端启动业务链 `CATALOG-BOOT-7` 对照改前和改后。场景：一台基于 `rmcp` 的 MCP 服务端在握手阶段从配置加载动态工具目录，希望客户端一连上就能看到最新的工具清单。

### 4.1 错法（`rmcp 3.15.0` 及更早在 `initialize` 里直接 `await` `context.peer`）

在 `rmcp 3.15.0` 上，业务代码在 `initialize` 处理函数里顺手调用 `context.peer.notify_tool_list_changed().await`：

```rust
// BAD: rmcp 3.15.0 及更早，server.rs 第 754 行直接 await handle_request，
// 此时消费 peer_rx 的 serve_inner 尚未启动，整个握手永久挂死且无报错
async fn initialize(
    &self,
    request: InitializeRequestParams,
    context: RequestContext<RoleServer>,
) -> Result<InitializeResult, McpError> {
    self.load_catalog_for_client(&request.client_info).await?;
    // 这里会一直等待 peer_rx 被消费，导致 InitializeResult 永远发不出去
    context.peer.notify_tool_list_changed().await?;
    context.peer.set_peer_info(request.clone());
    self.negotiate_initialize(&request)
}
```

在这条 `CATALOG-BOOT-7` 链路上：

- 无论是内存双工传输还是 Streamable HTTP，客户端都在发完 `initialize` 后一直干等到超时。
- 如果改在 `initialize` 里通过 `context.peer` 向客户端发起采样或信息补充请求，同样会永久挂起，没有任何错误提示。

### 4.2 改法（对应第 3 节要点：升级到 `rmcp 3.16.0+` / `3.17.0`，或改在 `on_initialized` 发送）

两条合规改法（优先同时升级依赖版本并把通知时机收口）：

1. **升级到 `rmcp 3.16.0` 及以上（截至 2026-12-25 最新正式版 `rmcp-v3.17.0`）：** `server.rs` 会在握手期间边执行 `handle_request` 边排空 `peer_rx`。上面的 `notify_tool_list_changed().await` 会立刻拿到确认并进入 `early_notifications`，服务端先写出 `InitializeResult`，再按顺序发出 `notifications/tools/list_changed`，同时不会漏读客户端发来的消息；如果在 `initialize` 里误调了 `context.peer` 反向请求，会立刻收到明确的 `invalid_request` 报错而不是干等。
2. **业务侧更干净的时机选择：** 不在 `initialize` 响应之前发变更通知，改为在收到客户端 `notifications/initialized` 的回调里触发通知：

```rust
// GOOD: 依赖升级至 rmcp 3.16.0+（当前最新 3.17.0），
// 且业务侧把非握手必需的列表变更通知放在 initialized 阶段发送
async fn initialize(
    &self,
    request: InitializeRequestParams,
    context: RequestContext<RoleServer>,
) -> Result<InitializeResult, McpError> {
    self.load_catalog_for_client(&request.client_info).await?;
    // 专注完成握手，第一时间返回 InitializeResult
    context.peer.set_peer_info(request.clone());
    self.negotiate_initialize(&request)
}

async fn on_initialized(&self, context: NotificationContext<RoleServer>) {
    // 此时 InitializeResult 已写出、serve_inner 主循环已运行，发送安全且顺序清晰
    let _ = context.peer.notify_tool_list_changed().await;
}
```

> 核验说明：本文未重跑上游 PR `#1647` 作者在 `rust-sdk` 上报告的两个 `cargo test` 用例（`initialize_handler_using_its_peer_does_not_hang` 与 `initialize_handler_using_its_peer_completes_an_http_session`）；除逐行核对 `rmcp-v3.15.0`、`rmcp-v3.16.0` 与 `rmcp-v3.17.0` 的 `crates/rmcp/src/service/server.rs` 源码差异外，本地已用独立的 Python `asyncio` 控制流模型（非真实 Rust SDK 集成测试）验证了 `3.15.0` 死锁、`3.16.0+` 先发 `InitializeResult` 再重放通知、握手期反向请求立刻返回 `invalid_request` 以及重放期间边写边读不阻塞全部断言。

---

## 5. 发版清单

发布自定义 `initialize` 逻辑的 `rmcp` MCP 服务端前，逐项核对并注入以下检查点：

- [ ] **版本核对：** 检查 `Cargo.lock` 中的 `rmcp` 版本，确认已升至 `3.16.0` 及以上（截至 2026-12-25 最新正式版为 `rmcp-v3.17.0`），不要停留在 `3.15.0` 及更早版本。
- [ ] **注入点 1（握手期发通知超时排查）：** 若仍需排查旧版 `3.15.0` 的连接超时问题，在 `initialize` 处理函数里调用 `context.peer.notify_tool_list_changed().await`，核对服务端是否根本没写出 `InitializeResult`。
- [ ] **注入点 2（`tokio::spawn` 边界确认）：** 若旧版代码里曾用 `tokio::spawn` 包住通知发送，确认团队清楚这只是让 `initialize` 返回的**临时绕开做法**，并非修复，且排队的通知仍要等服务循环启动后才会写出；升级 `3.16.0+` 后应去掉不必要的绕行或改到 `on_initialized`。
- [ ] **注入点 3（升级后消息顺序验收）：** 在 `rmcp 3.16.0+` / `3.17.0` 上运行同一个握手发通知用例，验证握手正常完成，且客户端收包顺序严格为先 `InitializeResult`、后 `notifications/tools/list_changed`（同时覆盖内存传输与 Streamable HTTP 会话模式）。
- [ ] **注入点 4（握手期反向请求快速失败）：** 在 `rmcp 3.16.0+` / `3.17.0` 的 `initialize` 处理函数里通过 `context.peer` 发一条请求，验证立刻返回 `invalid_request`（原文 `"requests cannot be sent until the initialize response has been sent"`），不会把连接挂死。

---

## 6. 小结与参考

MCP 服务端的启动不是「一进处理函数就能随便双向发消息」：`InitializeResult` 写出之前，既要守住传输层首包顺序，又要面对消费 `peer_rx` 的主循环尚未启动的现实。把 `rmcp` 升到 `3.16.0` 及以上（当前最新正式版 `3.17.0`），并尽量把动态通知放到 `on_initialized` 阶段，就能彻底避开「连不上还没任何报错」的静默死锁。

### 相关已发文（边界对照）
- [列表一更新就卡死](mcp_list_changed_reload_blocks_receive_loop.md) — 接收循环已经运行，但通知处理函数里 `await` 拉取列表把它卡住；本篇是服务循环尚未启动，`initialize` 等一个没人消费的发送通道。
- [长调用跑满五分钟，会话被当成空闲收掉](mcp_session_keep_alive_evicts_inflight.md) — 会话已建好后被服务端空闲计时器拆掉；本篇是在握手阶段就根本连不上。
- [Streamable HTTP 404 卡死](mcp_streamable_http_404_session_stuck.md) — 会话丢失后服务端返回 HTTP 404；本篇没有返回任何错误响应，客户端直接等到超时。

### 参考资料
- [rust-sdk #1646](https://github.com/modelcontextprotocol/rust-sdk/issues/1646) — 主线问题单（`initialize` 处理函数使用 `context.peer` 导致握手挂死，2026-12-16 以 `completed` 关闭）
- [rust-sdk #1647](https://github.com/modelcontextprotocol/rust-sdk/pull/1647) — 修复 PR（`fix(server): unblock peer use in initialize`，2026-12-16 合入，提交 `8544d2d3`，正文说明了 Streamable HTTP 首包必须是 `initialize` 响应的原因）
- [rmcp-v3.16.0 正式版发布页](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.16.0) — 首次包含 `#1647` 修复的正式版（2026-12-18 04:06 北京时间发布）
- [rmcp-v3.17.0 正式版发布页](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.17.0) — 截至 2026-12-25 最新正式版（2026-12-22 21:53 北京时间发布，标签 `e447c074e8`，`server.rs` 与 `3.16.0` 一致并完整保留该修复）
