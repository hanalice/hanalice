---
title: 工具跑了五分钟还没返回，旧版服务端把会话收掉，客户端收不到结果
date: 2026-12-15
tags: Agent, MCP, Streamable-HTTP, Session, Keep-Alive
description: 工具调用超过默认 5 分钟的空闲时间、中间又没有发出事件时，rmcp 3.12.0 和 3.12.1 会把还在执行的会话拆掉，客户端那条流干净结束，拿不到结果。3.13.0 起，截止时间到点时会先看客户端是否还连着这条未完成请求的流；还连着就延长会话。最新正式版 3.15.0 仍是这个判断。
---

## 0. 30 秒速览（问题卡）

### 卡片 1：长调用中间没有事件，旧版服务端把还在跑的会话收掉

- **撞坑场景**：工具跑过默认 5 分钟，中间不发进度。rmcp 3.12.0 和 3.12.1 把还在执行的会话拆掉。客户端那条流干净结束，里面没有工具结果。
- **反直觉根因**：不是网关先断，也不是工具崩了。空闲计时只在收到事件时重开。工具在跑但没有事件时，服务端把「没有事件」当成「会话空闲」。
- **结构性铁律**：空闲回收可以拆掉没人等的会话，但不能在客户端还等这条结果时拆掉会话。
- **是否值得深读**：长调用在约 5 分钟断流、流里没有结果时，看 §1A、§2、§3.1、§4；否则记住铁律即可。

### 卡片 2：关掉空闲超时，或只要请求还在就停表，会留下没人等的会话

- **撞坑场景**：为了让长调用跑完，把 `keep_alive` 设成 `None`，或让「只要还有在途请求就暂停计时」。长调用保住了，客户端已离开的会话却可能一直留着。
- **反直觉根因**：`keep_alive` 本来用来回收静默断连。旧会话里，客户端断开不一定取消工具。只要登记还在就停表，会话会一直占着。
- **结构性铁律**：截止时间一直计时。到点时，只有客户端还连着未完成请求的流，才延长会话；已经离开就照旧回收。
- **是否值得深读**：准备改空闲配置，或会话在客户端离开后不释放时，看 §1B、§3.2、§3.3、§4；否则记住铁律即可。

---

工具调用超过默认 5 分钟、中间又没有发出事件时，rmcp 3.12.0 和 3.12.1 的 Streamable HTTP 服务端会把还在执行的会话拆掉。客户端那条请求流干净结束，拿不到工具结果。值班容易判断成网关或代理的 5 分钟超时，或者工具无声崩溃。

结论先行：**空闲计时看到的是「事件循环有没有消息」，不是「这次调用还在不在跑」。** 3.13.0 起，截止时间到点时会再看一眼：客户端还连着一条还没应答的请求流，就延长会话；客户端已经离开，就照旧超时。写稿时最新正式版是 **rmcp 3.15.0**，发布于 2026-12-15 23:48（北京时间）。3.14.0 和 3.15.0 的 `local.rs` 相同，仍用同一条判断。这是 MCP Server Runtime Boundaries 系列第 3 篇。第 1 篇 [一个 MCP 服务连了两个客户端](posts/mcp_server_instance_reuse_cross_client_leak.md) 是多连接共用实例导致回复发错人。第 2 篇 [数字和字符串编号被当成同一个](posts/mcp_request_stream_id_key_collision.md) 是活会话里的响应路由键冲突。本篇是会话在结果回来之前就被空闲计时拆掉。

## 1. 问题现象：调用还在跑，流已经结束

### A. 旧版：工具超过空闲时间且中间没有事件，请求流干净结束

`SessionConfig::keep_alive` 默认是 `DEFAULT_KEEP_ALIVE`，300 秒。文档写明，它用来清理 HTTP 连接已经静默断开的会话，例如 HTTP/2 的 `RST_STREAM`。默认配置下，一次超过 5 分钟、中间不发事件的工具调用，会撞上这个计时。

[#1509](https://github.com/modelcontextprotocol/rust-sdk/issues/1509) 的标题是 “LocalSessionManager's keep_alive closes a session while a request is still in flight”。报告者在 rmcp 3.12.0 上用一个要跑 3 秒的 `slow` 工具，并把 `keep_alive` 设成 1 秒。报告者称 `curl -N` 在 1 秒时结束，流里只剩：

```text
data: 
id: 0/0
retry: 3000
```

同一份报告还写：把 `keep_alive` 设成 10 秒时，这个 3 秒的调用能拿到 `done`；用默认 300 秒时，超过 300 秒的调用在 300.0 秒同样断流。**这些输出是报告者的记录，本轮没有重跑。** #1509 已在 2026-12-02 以 completed 关闭。

成员 jokemanfire 在 2026-11-28 的评论里称，不用 HTTP 客户端也能复现：请求已经登记、还没有应答时，会话后台任务以 `IdleTimeout` 退出。那条测试在当时的 main `c78f2764` 上失败，错误是 `SessionServiceTerminated`。**这也是评论里的记录，本轮没有重跑。**

连接在客户端这一侧看起来是正常结束，不是报错。所以更容易被看成代理超时，而不是服务端自己把会话收了。

### B. 两种看起来能修好、其实会留下会话的做法

报告者的临时办法是把 `keep_alive` 设成 `None`，再自己统计还开着的流。长调用可以跑完。文档同时警告：关掉这个超时，不建议用在代理后面的长期服务上。静默断连之后，没有别的计时来收掉会话。

另一种是「只要还有在途请求，就暂停空闲计时」。#1535 的第一稿就是这样做的。维护者 connor4312 在 2026-12-02 要求修改：登记里的请求编号只在三种情况下被拿掉：处理函数回了响应或错误，或者客户端发了 `notifications/cancelled`。客户端断开不会把它拿掉。于是一个永远不结束的请求，会把会话、会话后台任务和会话表里的条目一起钉住。

### C. 3.13.0 之后：客户端还连着这条请求流时，会话留下

修复是已合并的 [#1535](https://github.com/modelcontextprotocol/rust-sdk/pull/1535)，标题 “fix(transport): keep session alive while a request is in flight”。它不在 3.12.0，也不在 3.12.1。3.13.0 的 release notes 列出了 #1535。

3.13.0 到 3.15.0 的空闲分支都是：截止时间到点时，只有 `!self.has_standalone_listener() && !self.has_awaited_request()` 才返回 `WorkerQuitReason::IdleTimeout`。否则重新设定下一段截止时间，继续等。

`has_awaited_request` 看的是：登记里还有 `ResourceKey::McpRequestId(_)`，并且这条请求对应的发送端还没关闭，也就是客户端还连着这条请求的流。客户端已经丢掉这条流时，即使处理这次调用的函数还在跑，到点仍会超时。

3.13.0 还包含 [#1598](https://github.com/modelcontextprotocol/rust-sdk/pull/1598)：客户端仍连着单独的 `GET /mcp` 流时，会话也保持存活。这是另一处改动。#1535 本身只处理还没应答的请求流。不要把单独开着的 GET 流，写成 #1535 修好的内容。

## 2. 根因：没有事件，不等于会话空闲，也不等于客户端还在等

根因不是「没配 `keep_alive`」，而是把三件不同的事说成了一句「会话闲着就该收」：

| 层 | 实际做了什么 | 没有保证什么 | 常见误判 |
| --- | --- | --- | --- |
| (1) 旧版空闲计时 | 进入事件循环时设定截止时间，之后只在收到事件时重新开始 | 工具正在执行时，会话不会被拆 | 「流干净结束 = 网关超时」 |
| (2) 在途登记 | 收到客户端请求时，把 `ResourceKey::McpRequestId` 记下来；响应、错误或取消时拿掉 | 旧版的 `IdleTimeout` 会看这条登记 | 「已经登记了在途请求 = 空闲判断会留下它」 |
| (3) 到点再看连接 | 3.13.0 起，截止时间仍在走；到点时看客户端是否还连着未完成请求的流 | 客户端离开后，处理函数还在跑也能一直留着会话 | 「修好 = 只要有在途请求就停表」 |

3.12.0 和 3.12.1 的 `local.rs` 内容相同。空闲分支到点就直接退出：

```rust
// rmcp-v3.12.0 与 rmcp-v3.12.1
_ = async {
    match idle_deadline {
        Some(deadline) => tokio::time::sleep_until(deadline).await,
        None => std::future::pending().await,
    }
} => {
    return Err(WorkerQuitReason::IdleTimeout(
        self.session_config.keep_alive.unwrap_or(Duration::MAX),
    ))
}
```

收到事件之后，截止时间才被重设。已经完成的通道缓存到期时走 `continue`，故意不续期。单测 `idle_cache_eviction_does_not_extend_keep_alive_timeout` 锁的是这一点。处理这次调用的函数安静地算过一个 `keep_alive`，期间没有进也没有出，会话后台任务就自己退出。

请求其实已经登记了。`register_request` 把 `ResourceKey::McpRequestId(request.id.clone())` 写入 `resource_router`。处理函数回了响应或错误之后，`unregister_resource` 才把它拿掉。收到取消通知时，`catch_cancellation_notification` 也会拿掉。3.12.0 和 3.12.1 的空闲分支不读这份登记。

3.13.0 起，到点不再直接退出：

```rust
// rmcp-v3.13.0 到 rmcp-v3.15.0，判断相同
if !self.has_standalone_listener() && !self.has_awaited_request() {
    return Err(WorkerQuitReason::IdleTimeout(
        self.session_config.keep_alive.unwrap_or(Duration::MAX),
    ))
}
idle_deadline = self.next_idle_deadline();
continue;
```

```rust
/// Whether a client is still connected to the stream of an unanswered request.
fn has_awaited_request(&self) -> bool {
    self.resource_router.iter().any(|(resource, id)| {
        matches!(resource, ResourceKey::McpRequestId(_))
            && self
                .tx_router
                .get(id)
                .is_some_and(|channel| !channel.tx.tx.is_closed())
    })
}
```

截止时间没有停。到点时如果客户端还连着，就再给一段完整的 `keep_alive`。客户端已经不在这条流上，发送端已关闭，`has_awaited_request` 为假，会话照旧退出。

走 `StreamableHttpService` 时，会话后台任务退出后会调用 `close_session`，把会话从表里拿掉。后面再带同一个 `Mcp-Session-Id` 的请求，会因为会话不在表里而得到 404。这和客户端收到 404 之后不重新初始化，是两件事。本篇先发生的是服务端拆掉还在跑的会话；那条流里没有工具结果。

## 3. 机制与解法要点

### 3.1 旧版：不要靠加长超时，把「没有事件」当成空闲

3.12.0 和 3.12.1 只在事件出现时重新开始空闲计时。工具如果能在执行中发出进度，事件会续上计时。这不能当成保活办法：有的调用本来就不发进度，而且进度通知不是为了维持会话。

旧版上要让超过 `keep_alive` 的调用拿到结果，需要升级，或者接受 §3.2 里关掉超时的代价。加长客户端自己的等待，救不回已经被服务端拆掉的会话。

### 3.2 不要把 `keep_alive` 设成 `None`，也不要豁免所有开着的流

`keep_alive = None` 之后，空闲截止时间不再触发。长调用不会被这段计时拆掉。静默断连留下的会话也不会被这段计时收掉。

把所有开着的 SSE 流都当成「会话还活着」，同样会碰到静默断连：连接已经没了，服务端这一层未必立刻知道。jokemanfire 在 #1509 里把这种做法列成方案对比，不是已经合入的修复。

### 3.3 已合入的判断：截止时间一直走，到点再看客户端还在不在

[#1535](https://github.com/modelcontextprotocol/rust-sdk/pull/1535) 合入后的语义，以审阅通过时的说明为准：截止时间保持计时；到点时，只有客户端还连着一条还没应答的请求流，才延长会话。客户端已经离开的请求，会在 `keep_alive` 内被收掉。最后一条响应之后，整段窗口重新计。3.15.0 的测试 `keep_alive_should_not_close_session_when_client_awaits_request`、`keep_alive_should_close_session_when_client_abandons_request`、`keep_alive_should_restart_when_awaited_request_completes` 分别覆盖这三件事。本轮读的是测试源码，没有运行这些测试。

不要把「只要有在途请求就暂停空闲计时」写成已经合入的做法。那是被要求修改的第一稿。也不要把评论里提到的单独上限 `max_request_age` 写成 3.13.0 到 3.15.0 已经有的配置。

[#1325](https://github.com/modelcontextprotocol/rust-sdk/issues/1325) 已在 2026-12-13 以 not planned 关闭。维护者写明按预期行为关闭：协商到 `2026-07-28` 的请求走无状态路径，断连时已经会取消；旧会话里，更早的规范说断连不算取消。这不改变本篇的空闲判断。不要把这次关闭写成旧会话里的断连已经会取消在途工具调用。

### 3.4 版本边界

| 版本 | 请求在途、中间没有事件、客户端还连着这条请求流 |
| --- | --- |
| 3.12.0、3.12.1 | 到点返回 `IdleTimeout`，会话被拆，结果写不回去 |
| 3.13.0 | 到点时若 `has_awaited_request` 为真，延长会话，结果仍可写回这条流 |
| 3.14.0、3.15.0 | 与 3.13.0 相同。两个版本的 `local.rs` 一致，没有改这条空闲判断 |

3.14.0、3.15.0 的 `local.rs` 与当前 main 上的同一文件一致。#1256 只让客户端在 `2026-07-28` 不再带着会话和 `GET` 流。#1602 是关闭会话时等会话后台任务结束。这两项都不改变上表的对照。

## 4. 同一条业务链：批处理分析单 AUDIT-301S

同一条批处理分析单 `AUDIT-301S`：工具要跑 360 秒，中间不打进度，部署在 Streamable HTTP 服务端上，默认 `keep_alive = 300` 秒。下面是设计示例，用来对照 §3，不是线上复盘。

### BAD v1：3.12.0 / 3.12.1 在第 300 秒拆掉会话

客户端发出 `tools/call`，并一直开着这条请求的流。工具在第 360 秒才算出结果。第 300 秒时，事件循环没有收到消息，会话后台任务返回 `IdleTimeout`。这条流在结果写回之前结束，客户端只看到开头的空事件（回扣 §1A、§3.1）。

```text
# 控制流示意，不是 SDK 源码，也不是本轮跑出来的日志
# rmcp 3.12.0 / 3.12.1，AUDIT-301S，工具 360 秒，keep_alive 300 秒
tools/call 登记为在途请求
处理函数执行中，没有事件
idle_deadline 到点
return IdleTimeout
# 客户端那条流结束，没有工具结果
```

### BAD v2：关掉超时，或只要在途就停表

把 `keep_alive` 设成 `None`，`AUDIT-301S` 能跑完。代理侧如果发生静默断连，这个会话不再被空闲计时回收（回扣 §3.2）。

如果改成「只要登记里还有在途请求就暂停计时」，客户端已经离开、处理函数还没结束时，会话也会留下。这正是 #1535 第一稿被要求修改的原因（回扣 §1B、§3.3）。

### GOOD：3.13.0 到 3.15.0 到点时看请求流还在不在

同一张分析单，服务端换成 3.13.0 到 3.15.0。第 300 秒截止时间到点。客户端还连着这条未完成请求的流，`has_awaited_request` 为真，会话延长。第 360 秒结果写回原来的流。结果写回之后，整段 `keep_alive` 重新计（回扣 §3.3、§3.4）。

如果客户端在结果回来之前已经离开这条流，到点时 `has_awaited_request` 为假。没有单独的 GET 流连着时，会话仍被回收。不要因为处理函数还在跑，就让被放弃的会话一直留下。

```text
# 控制流示意，对应 3.13.0 到 3.15.0 的空闲分支
if idle deadline reached:
    if client still connected to unanswered request stream
       or client still holds a standalone GET stream:
        rearm idle deadline
        continue
    else:
        return IdleTimeout
```

## 5. 发版清单

写稿时按 tag `rmcp-v3.12.0`、`rmcp-v3.12.1`、`rmcp-v3.13.0`、`rmcp-v3.14.0`、`rmcp-v3.15.0` 的源码分支做了独立控制流模型：**12/12 通过**。这不是 Rust SDK 集成测试，也没有重跑 issue 作者的脚本。

- [ ] **注入：** 服务端是 rmcp 3.12.0 或 3.12.1，工具耗时大于 `keep_alive`，期间没有任何事件，客户端仍连着该请求的流 → **期望：** 会话被 `IdleTimeout` 拆掉，这条流在结果写回前结束。不要写成这两个版本已经修好
- [ ] **注入：** 服务端是 rmcp 3.13.0 到 3.15.0，同样的长调用，客户端仍连着该请求的流 → **期望：** 到点后续期，结果能写回原来的请求流
- [ ] **注入：** 服务端是 rmcp 3.13.0 到 3.15.0，客户端已经离开那条还没应答的请求流，并且没有仍连着的单独 GET 流，时钟推进超过 `keep_alive` → **期望：** 会话仍被回收。不要因为处理函数还在就永不回收
- [ ] **注入：** 最后一条响应已经写回，之后没有任何事件 → **期望：** 从这次响应之后重新计一整段 `keep_alive`，到点后回收
- [ ] **注入：** 把 `keep_alive` 设成 `None` → **期望：** 这段空闲计时不再拆会话。不要把它写成推荐的修复
- [ ] **回归锁：** 不要把「只要有在途请求就暂停空闲计时」写进实现或文档。已合入的检查是到点再看客户端是否还连着
- [ ] **回归锁：** 单独开着的 `GET /mcp` 流由 3.13.0 的 `has_standalone_listener` 处理，来自 #1598。不要写成 #1535 修的

## 6. 小结与参考

- **3.12.0 和 3.12.1：** 空闲截止时间到点就拆会话。工具超过这段时间、中间没有事件时，客户端还在等，也拿不到结果。
- **3.13.0 起：** 截止时间仍在走。到点时，客户端还连着未完成请求的流，就延长会话；客户端已经离开，就照旧回收。
- **3.14.0 与 3.15.0：** 这条判断没有改。写稿时最新正式版是 rmcp 3.15.0。
- **不要当成修复：** `keep_alive = None`，以及「只要有在途请求就停表」。

系列位置：MCP Server Runtime Boundaries 第 3 篇。相邻的 [404 会话卡住](posts/mcp_streamable_http_404_session_stuck.md) 是客户端在服务端返回 404 之后不重新初始化。[取消没有传到服务端](posts/mcp_cancellation_not_propagated.md) 是客户端主动取消没有传到工具。本篇没有人发取消，是空闲回收拆掉了正常的长调用。下一篇以选题库里的 ready 为准，不在这里预写。

### 参考

- [rust-sdk#1509](https://github.com/modelcontextprotocol/rust-sdk/issues/1509) — 在途请求被 `keep_alive` 拆掉；2026-12-02 以 completed 关闭。报告者的 `curl -N` 输出和 300.0 秒，以及成员的单元测试记录，本轮没有重跑
- [rust-sdk#1535](https://github.com/modelcontextprotocol/rust-sdk/pull/1535) — 到点时，客户端还连着未完成请求的流才延长会话；在 3.13.0，不在 3.12.0 或 3.12.1
- [rust-sdk#1598](https://github.com/modelcontextprotocol/rust-sdk/pull/1598) — 客户端仍连着单独的 GET 流时保持会话；在 3.13.0。不是本篇主线
- [rmcp-v3.13.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.13.0) — release notes 列出 #1535 和 #1598
- [rmcp-v3.15.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.15.0) — 写稿时的最新正式版，发布于 2026-12-15 23:48（北京时间）
- [local.rs @ rmcp-v3.12.1](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.12.1/crates/rmcp/src/transport/streamable_http_server/session/local.rs) — 空闲到点直接 `IdleTimeout`；与 3.12.0 的该文件相同
- [local.rs @ rmcp-v3.15.0](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.15.0/crates/rmcp/src/transport/streamable_http_server/session/local.rs) — `has_awaited_request` 与到点判断（与 3.14.0 一致）
- [站内：404 之后会话卡住](posts/mcp_streamable_http_404_session_stuck.md)
- [站内：取消没有传到服务端](posts/mcp_cancellation_not_propagated.md)
- [站内：响应流键冲突](posts/mcp_request_stream_id_key_collision.md)
