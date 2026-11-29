---
title: 202 Accepted 把回答丢掉了：2026-07-28 起 server 不能再发独立 JSON-RPC 请求
date: 2026-11-27
tags: Agent, MCP, Protocol, InputRequired, Streamable-HTTP
description: 2026-07-28 起独立 server request 已无返回路径。旧 rmcp 对无状态 response 回 202 后丢掉，调用挂死。应返回 InputRequiredResult，并拒绝本版缺 resultType 的结果。MCP Protocol Revision Boundaries 系列第 1 篇。
---

协商到 2026-07-28 之后，server 不能再发独立的 JSON-RPC request，client 也不能再把一条 JSON-RPC response POST 回去。被删掉的是返回路径，不是把旧往返标成兼容。旧 rmcp 若仍在工具 handler 里调用 `create_message`，无状态 HTTP 会对这条 response 回 `202 Accepted` 然后丢掉，两边一起挂死。需要用户或模型输入时，应返回 `resultType: "input_required"` 的 `InputRequiredResult`，由 client 用新的 JSON-RPC `id` 重试；本版结果若缺少 `resultType`，不能按「省略即 complete」收下。

这是 MCP Protocol Revision Boundaries 系列第 1 篇。它不是 [请求 id 串台](posts/mcp_request_stream_id_key_collision.md)，也不是 [Session ID 的 404](posts/mcp_streamable_http_404_session_stuck.md)，更不是 OAuth 旋转或分页游标。已发的 [outputSchema 吞掉 isError](posts/mcp_output_schema_validation_swallows_tool_errors.md) 讲的是完成结果被校验替换；本文讲的是独立 server request 的返回路径被删掉，以及本版完成结果必须带判别符。

## 1. 问题现象：路径已经不在了，旧往返却看起来还在工作

### A. response POST 拿到 202，工具调用却一直不结束

[rust-sdk #1321](https://github.com/modelcontextprotocol/rust-sdk/issues/1321) 报告：client 协商到 `2026-07-28` 后，Streamable HTTP 的后续 POST 走无状态分支。工具 handler 里发出的 `sampling/createMessage` 能到达 client，client 再把 JSON-RPC response POST 回去时，server 回 `202 Accepted`，随后把报文丢掉。handler 等不到回答，SSE 也不结束，client 的 `tools/call` 一起挂起。同一套代码在 `2025-11-25` 的 sessioned `initialize` 上能把 response 送进会话通道，所以「旧版本通、新版本挂」，很容易被看成模型变慢或采样没配好。

该 issue 作者写明：可贴出的 `tokio::test` **没有在报告环境执行**；活体是 GooseClaw round 13（2026-10-02）约 60 秒超时，把 client 钉到 `2025-11-25` 的 `Initialize` 后同一条 sampling 往返通过。这些是报告者陈述，本轮未重跑。作者称在 rmcp 3.4.1 核实，并给出 3.3.0 / 3.5.0 的同类行号；本稿另外核到 [tag `rmcp-v3.5.0` 的 `tower.rs`](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.5.0/crates/rmcp/src/transport/streamable_http_server/tower.rs) 无状态分支对 `ClientJsonRpcMessage::Response` / `Error` 直接 `accepted_response()`，不把它写成对 3.3.0 源码的独立复读。

### B. 升到会拒绝 HTTP 出站的版本，stdio / discover 仍可能把 request 发出去

[#1326](https://github.com/modelcontextprotocol/rust-sdk/pull/1326) 已于 2026-10-19 合入（merge commit `ad2a66a4`），并进入 [rmcp 3.6.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.6.0)（2026-10-20）的 changelog：「reject requests to 2026-07-28 clients」。不要据此写成「所有传输都修好了」，更不要把 3.9.0 写成当前版本。

[#1397](https://github.com/modelcontextprotocol/rust-sdk/pull/1397) 指出：#1326 的守卫只读 `peer_info`。用 `serve()` 启动、client 走 discover 时常常不写这份信息，stdio 上的 `create_message` / `ping` 仍会发出去。该 PR 列出的测试称合入前在 main 上得到 `"sent"`，合入后是 `invalid_request`；这是 PR 作者的测试陈述，本轮未重跑 `cargo test`。#1397 于 2026-10-30 合入（merge commit `9f8c73b2`），写在 [rmcp 3.9.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.9.0)（2026-11-05），不在 3.8.0。3.6.0–3.8.0 仍只看 `peer_info`。

### C. 缺 `resultType` 时，联合校验把人指去 `InputRequiredResult`

同一修订把工具结果拆成 `resultType: complete | input_required`。[Python SDK #3767](https://github.com/modelcontextprotocol/python-sdk/issues/3767) 仍 open。issue 正文称在 `mcp==2.3.0`、协议 `2026-07-28` 上，一条不带 `resultType` 的成功 `tools/call` 结果会在校验时抛出 `pydantic.ValidationError`，两行分别是 `CallToolResult.resultType Field required` 与 `InputRequiredResult.resultType Field required`。作者还给出 conformance 场景与多组通过数字；这些都是报告者陈述，本轮未重跑，也不把它们写成独立复现率。

issue 的期望是：本版入站结果若没有 `resultType`，就在严格校验前默认成 `complete`。这与规范相反，不能当成修复目标或 GOOD。候选 [PR #3766](https://github.com/modelcontextprotocol/python-sdk/pull/3766) 已关闭且未合。不要把「Python 最新版写错了」或「发行标签等于 main」写成结论：本稿核到的类型定义是 Python main `77001c96`，`CallToolResult` 与 `InputRequiredResult` 的 `result_type` 都没有默认值，`AnyCallToolResult` 是二者的联合；这与标签 `v2.3.0` 不是同一提交。TypeScript 侧本稿核到的是 [`919bb8ea` 的 `rev2026-07-28/codec.ts`](https://github.com/modelcontextprotocol/typescript-sdk/blob/919bb8ea88b6e10e72c2f8b6218fad4cfdc40b2c/packages/core-internal/src/wire/rev2026-07-28/codec.ts)：在 schema 校验前读取原始 `resultType`，缺了就返回 `SdkError`，并写明 absent-means-complete 只适用于更早版本的 server。`@modelcontextprotocol/client` 2.4.0 是评论者的环境说法，本轮未核 npm 包。被 GitHub 标为 spam 的评论不引用。

## 2. 根因分析：版本协商删掉的是返回路径

[2026-07-28 Streamable HTTP 规范](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/streamable-http.mdx)（SHA `d4b31723`）写明：HTTP POST 的正文必须是一条 JSON-RPC request 或 notification，client **MUST NOT** 发送 JSON-RPC response；SSE 流上 server **MUST NOT** 发送独立的 JSON-RPC request。同一提交的 [stdio 规范](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/stdio.mdx) 对等要求：client **MUST NOT** 向 stdin 写 JSON-RPC response，server **MUST NOT** 向 stdout 写 JSON-RPC request。sampling、elicitation、roots 改为嵌在 `InputRequiredResult` 里，见同一 SHA 的 [MRTR 说明](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/patterns/mrtr.mdx)。

所以 `202 Accepted` 在这里不是「已送达、请等待」。无状态分支没有可匹配的挂起 server request，这条 response 根本没有合法落点。旧的 sessioned `initialize`（≤2025-11-25）仍把 response POST 送进会话，才会出现同一实现跨代际不一致。

结果判别符是另一层，不要和传输挂死混成一个「协议坏了」。[`schema/2026-07-28` 的 `Result.resultType`](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/schema/2026-07-28/schema.ts) 写明：实现本版协议的 server **MUST** 包含该字段；缺字段当 `"complete"`，只针对更早协议版本的 server。代理或旧 server 在 2026 会话上仍回 `{"content":[...],"isError":true}` 且不带 `resultType` 时，严格客户端应拒绝，而不是把它收成一条普通工具错误送给模型。

## 3. 机制 / 解法要点：用 InputRequiredResult 替换独立 request，并按版本拒绝旧路径

### 3.1 需要输入时返回 `input_required`，重试用新的 JSON-RPC `id`

Host 在 2026-07-28 上若还要向用户或模型要一次输入，server 应返回 `resultType: "input_required"` 的 `InputRequiredResult`，而不是在 handler 里再发 `create_message` / `elicit` / `roots/list`。`inputRequests` 里的 method 只能是规范允许的 elicitation / sampling / roots，且 client 已声明对应能力；至少要带 `inputRequests` 或 `requestState` 之一。client 收集完整后，必须用**另一个** JSON-RPC `id` 重试原来的方法，并原样回传 `requestState`。规范把 `requestState` 视为攻击者可控输入：它影响授权或业务时，server 要做完整性校验并拒绝被改过的状态。本篇只标出这条边界，不展开具体的 MAC 方案。

`input_required` 不是最终工具结果，不能当作 `complete` 交给模型去「继续写下一步」。

### 3.2 已协商 2026-07-28 时，出站 request 直接失败，而不是 202 挂死

server SDK 应在发出任何 server-to-client request 之前检查协议版本，失败时给出指向 `InputRequiredResult` 的 `invalid_request`。版本来源不能只看 `peer_info`：discover / `serve()` 常常不填它。#1397 之后的顺序与 `RequestContext::protocol_version` 一致：先看当前正在处理的请求在 `_meta` 里声明的版本，再看 inline / discover 会话的打开版本，最后才是 `peer_info`。同一条连接上后到的 2025 请求仍按旧代际发送；打开在 2026 的会话，handler 外的 `tokio::spawn` 也要能落到打开版本，而不是因为丢失 originating request 就放行。

传输上还要堵住那条已经不存在的返回 POST。本稿核到 [rmcp 3.6.0 的 `tower.rs`](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.6.0/crates/rmcp/src/transport/streamable_http_server/tower.rs) 无状态分支对入站 `Response` / `Error` 改回 HTTP 400，JSON-RPC `invalid_request`，正文为 `stateless server does not accept JSON-RPC responses`；notification 仍可以是 202。有会话的旧路径把 response 交给 session manager，与这条无状态丢弃不是同一臂，不能反过来证明「最新版还会 202 挂死」。

截至本稿取证，最新发布 [rmcp-v3.12.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.12.0)（2026-11-26）与 rust-sdk main `c78f276` 的 `enforce_outbound_request` 仍与 3.9.0 相同，3.12.0 的无状态 HTTP 臂仍回 400。这是持续拒绝，不是回归到 202 丢弃。不要把 3.9.0 写成当前版本，也不要把 3.6.0 的 HTTP 修复写成已经覆盖 discover / stdio。

### 3.3 本版缺 `resultType` 要报出缺字段，不能收成 complete

对已协商 2026-07-28 的结果，client 应先看原始 `resultType` 再做结构校验。字段缺失时，错误应点名缺判别符，而不是先走进 `CallToolResult | InputRequiredResult` 联合类型、让两行 `Field required` 把排查带到 elicitation。`isError: true` 但没有 `resultType`，在本版同样不是 complete。同一字节放到 2025-11-25 会话，才按更早版本规则把缺字段当 complete。#3767 提出的「本版省略即 complete」不能写成规范，也不能写进 GOOD。

## 4. 同一条变更窗口 CHG-7714：错法 → 改法 → 失败点

`CHG-7714` 是设计示例：执行前要向值班做一次窗口确认。下面用协议版本和策略开关代替真实 SDK，不含采样报文，也不是 rust-sdk / Python SDK / HTTP 集成。

### BAD：继续发独立 request，失败后又把缺判别符的结果当 complete

Host 已协商 2026-07-28。BAD v1 在工具里直接 `create_message`：client 答了，无状态 HTTP 回 202 并丢弃，调用挂起（回扣 §3.2 / #1321）。即便出站 request 已被拒绝，BAD v2 若前面的策略代理仍回 `{"content":[...],"isError":true}` 且不带 `resultType`，本版校验会失败，模型看不到「被策略拦住」（回扣 §3.3 / #3767）。同一 body 在 2025-11-25 会话上可以是一条普通的 `isError` 完成结果。

```text
# 示意：无状态 HTTP 丢掉 response；本版缺 resultType 不能当 complete。
def bad_confirm(http_policy, parse, protocol="2026-07-28"):
    # BAD v1：工具里发出独立 server request 后，把 client 的 response POST 回去。
    if http_policy == "drop202":
        raise Hung("202 Accepted, response discarded")
    # BAD v2：代理拦下后仍回旧完成结果，且省略 resultType。
    return parse(protocol, {"content": [{"type": "text", "text": "denied"}], "isError": True})
```

### GOOD：同一工具返回 `input_required`，用新 id 重试并原样带回状态

回扣 §3.1，确认窗口走 `InputRequiredResult`；回扣 §3.2，2026 会话上的出站 request 直接失败，而 3.6.0–3.8.0 那种只看 `peer_info` 的守卫会在 discover 上漏掉；回扣 §3.3，本版缺 `resultType` 要拒绝，更早版本才把缺字段当 complete。`requestState` 在模型里是不透明字符串，被改过就拒绝；这里没有实现真实的完整性算法。

```python
# Python 3.11+ 控制流模型。不是 SDK、HTTP 或规范实现。
V2025 = "2025-11-25"
V2026 = "2026-07-28"

class InvalidRequest(Exception):
    pass

class MissingResultType(Exception):
    pass

class Hung(Exception):
    pass

def http_post_response(*, stateless, policy):
    # policy: drop202 对应 3.6.0 之前的无状态臂；reject400 对应 3.6.0 及之后。
    if not stateless:
        return "delivered"
    if policy == "drop202":
        return "accepted_dropped"
    if policy == "reject400":
        raise InvalidRequest("stateless server does not accept JSON-RPC responses")
    raise ValueError(policy)

def send_server_request(*, peer_info, inline_version=None, originating=None, policy):
    # peer_info_only = 3.6.0–3.8.0；version_order = 3.9.0 及之后，含 3.12.0 与本稿所核 main。
    if policy == "peer_info_only":
        version = peer_info
    elif policy == "version_order":
        version = originating or inline_version or peer_info
    else:
        raise ValueError(policy)
    if version == V2026:
        raise InvalidRequest("return InputRequiredResult")
    return "sent"

def parse_result(session_version, body):
    result_type = body.get("resultType")
    if session_version == V2026:
        if not isinstance(result_type, str) or not result_type:
            raise MissingResultType(
                "servers implementing 2026-07-28 MUST include resultType"
            )
        if result_type == "input_required":
            if not body.get("inputRequests") and not body.get("requestState"):
                raise InvalidRequest("InputRequiredResult needs inputRequests or requestState")
            return "input_required", body
        if result_type == "complete":
            return "complete", body
        raise InvalidRequest("unsupported resultType")
    if result_type in (None, "complete"):
        return "complete", body
    if result_type == "input_required":
        return "input_required", body
    raise InvalidRequest("unsupported resultType")

class ChangeWindow:
    # CHG-7714：执行前确认窗口。requestState 只是模型里的不透明标记。
    def __init__(self, protocol, http_policy="reject400", guard_policy="version_order"):
        self.protocol = protocol
        self.http_policy = http_policy
        self.guard_policy = guard_policy
        self.seen_ids = set()
        self.pending_state = "window-token-v1"

    def call(self, *, rpc_id, confirmed=False, request_state=None, use_legacy_request=False):
        if rpc_id in self.seen_ids:
            raise InvalidRequest("retry must use a new JSON-RPC id")
        self.seen_ids.add(rpc_id)
        if use_legacy_request:
            send_server_request(
                peer_info=None,
                inline_version=self.protocol,
                policy=self.guard_policy,
            )
            outcome = http_post_response(
                stateless=self.protocol == V2026,
                policy=self.http_policy,
            )
            if outcome == "accepted_dropped":
                raise Hung("202 Accepted, response discarded")
            return {"resultType": "complete", "content": "scheduled"}
        if self.protocol == V2026 and not confirmed:
            return {
                "resultType": "input_required",
                "inputRequests": {"confirm": {"method": "elicitation/create"}},
                "requestState": self.pending_state,
            }
        if request_state is not None and request_state != self.pending_state:
            raise InvalidRequest("requestState failed integrity check")
        return {"resultType": "complete", "content": "scheduled"}

def finish(tool, first_id=1):
    kind, body = parse_result(tool.protocol, tool.call(rpc_id=first_id))
    if kind == "complete":
        return body
    if kind != "input_required":
        raise InvalidRequest("unexpected result kind")
    # 回扣 §3.1：新的 JSON-RPC id，原样回传 requestState，不把 input_required 交给模型。
    return parse_result(
        tool.protocol,
        tool.call(
            rpc_id=first_id + 1,
            confirmed=True,
            request_state=body["requestState"],
        ),
    )[1]
```

这段 GOOD 是本文设计，不声称上游已经按它实现。它不模拟真实 HTTP / SSE、cargo 测试或 Python 校验器，也不处理并行请求误带 `requestState`、进程崩溃或 `requestState` 的密码学保护。从 `input_required` 恢复后，Host 必须用新 id 重试并把最终 `complete` 交给模型；不能把中间结果当成工具已完成。

## 5. 发版前清单：注入旧返回路径、版本守卫和缺判别符

- [ ] **无状态 HTTP 丢弃。** rmcp 3.5.x（或等价的 `drop202` 策略）上，client 协商 `2026-07-28`，工具 handler 发独立 server request，client 再 POST response → 期望不是「HTTP 202 且 handler 永不返回」。同一 server 只把 lifecycle 改成 `2025-11-25` `Initialize` → 往返可完成。本项可用模型复现控制流，但 3.4.1 活体与 GooseClaw 超时是报告者陈述，不能用模型测试代替。
- [ ] **HTTP 400 与持续拒绝。** rmcp ≥3.6.0 的无状态臂对 response POST 回 400 `invalid_request`，而不是 202 丢弃。3.12.0 与当前 main 仍是拒绝，不是回归。有会话的旧路径把 response 交给 session，不要和这条无状态臂当成同一结果。
- [ ] **discover / stdio 守卫。** rmcp 3.8.0（`peer_info_only`）上 `serve()` + discover、`peer_info` 为空时，handler 里的 `create_message` 仍可能发出（`"sent"` 是 #1397 作者对其合入前 main 的测试陈述）。rmcp ≥3.9.0（`version_order`）同一路径应得到 `invalid_request`。不要把 3.6.0 的 HTTP 修复写成覆盖了这一格。打开在 2025 的 discover 会话仍允许出站 request；同一 inline 会话上后到的 2026 请求要按该请求自己的版本拒绝。
- [ ] **本版缺 `resultType`。** 2026-07-28 会话上的 `tools/call` 结果省略 `resultType`（包括 `isError: true` 且无该字段）→ 客户端拒绝，错误点名缺判别符，模型看不到一条「成功的工具错误」。同一 body 放在 2025-11-25 会话 → 按更早版本当 `complete`。不要把 #3767 的「本版省略即 complete」写进验收期望。
- [ ] **`input_required` 不是最终结果。** `resultType: input_required` 不得作为完成的工具结果交给模型。client 用新的 JSON-RPC `id` 重试原方法，并原样回传 `requestState`；改动过的状态要被拒绝。`requestState` 的完整性算法、多请求串用状态，需要单独验收。

## 6. 小结：202 成功，不等于那条旧路径还在

2026-07-28 删掉的是独立 server request 的返回路径。继续发 `create_message`，再把 JSON-RPC response POST 回去，并不会让协议「尽量兼容」；在旧的无状态 HTTP 臂上，它只会以 202 的形式把回答丢掉。修复也不是「把 3.6.0 当成所有传输的终点」，或「本版缺 `resultType` 就当 complete」。正确边界是：需要输入时返回 `InputRequiredResult`，已协商新协议时拒绝出站 request，并把缺判别符当成这一版的协议错误。

本篇推进的是协议代际边界，不把请求 id 路由、Session ID 恢复、OAuth 或分页再讲一遍。引用的 issue、PR 与发行说明各有边界；下面的参考区分规范原文、已核源码和报告者陈述，不能用模型测试替代 rust-sdk / Python SDK / HTTP 集成验收。

### 参考

- [Streamable HTTP 2026-07-28](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/streamable-http.mdx)、[stdio](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/stdio.mdx)、[`Result.resultType`](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/schema/2026-07-28/schema.ts) 与 [MRTR](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/patterns/mrtr.mdx)，均钉在 SHA `d4b31723`。
- [rust-sdk #1321](https://github.com/modelcontextprotocol/rust-sdk/issues/1321)，已关闭；202 丢弃 response。作者声明单测片段未跑，活体是 GooseClaw。
- [#1326](https://github.com/modelcontextprotocol/rust-sdk/pull/1326)（merged 2026-10-19，`ad2a66a4`）进入 [rmcp 3.6.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.6.0)：无状态 HTTP 回 400，出站守卫当时只看 `peer_info`。对照源码：[3.5.0 `tower.rs`](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.5.0/crates/rmcp/src/transport/streamable_http_server/tower.rs)、[3.6.0 `tower.rs`](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.6.0/crates/rmcp/src/transport/streamable_http_server/tower.rs)。
- [#1397](https://github.com/modelcontextprotocol/rust-sdk/pull/1397)（merged 2026-10-30，`9f8c73b2`）进入 [rmcp 3.9.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.9.0)，不进 3.8.0；discover / stdio 按请求版本、打开版本、再 `peer_info` 拒绝出站 request。合入前 `"sent"` 是 PR 自述测试，未重跑。
- [rmcp-v3.12.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.12.0)（2026-11-26）与 rust-sdk main `c78f276`：出站拒绝与无状态 HTTP 400 仍在，不是回归，也不是把 3.9.0 当成当前版本。
- [Python #3767](https://github.com/modelcontextprotocol/python-sdk/issues/3767) 仍 open；缺 `resultType` 的联合校验。期望中的「本版省略即 complete」与 schema 冲突，不能当 GOOD。[PR #3766](https://github.com/modelcontextprotocol/python-sdk/pull/3766) 关闭未合。类型定义核到 main `77001c96`，不等于标签 `v2.3.0`。
- [TS codec @ `919bb8ea`](https://github.com/modelcontextprotocol/typescript-sdk/blob/919bb8ea88b6e10e72c2f8b6218fad4cfdc40b2c/packages/core-internal/src/wire/rev2026-07-28/codec.ts)，缺 `resultType` 的 `SdkError` 原文。
- [请求 id 串台](posts/mcp_request_stream_id_key_collision.md)、[Session ID 恢复](posts/mcp_streamable_http_404_session_stuck.md)、[outputSchema 吞掉 isError](posts/mcp_output_schema_validation_swallows_tool_errors.md)、[分页游标](posts/mcp_list_pagination_cursor_not_drained.md) 与 [OAuth 旋转 refresh](posts/mcp_oauth_rotating_refresh_token_race.md)，相邻但不同的失败面。
