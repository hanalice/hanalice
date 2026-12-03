---
title: 服务端回了 202，回答被丢掉，调用一直挂着
date: 2026-11-27
tags: Agent, MCP, Protocol, InputRequired, Streamable-HTTP
description: 从 `2026-07-28` 起，服务端不能再单独发问并等客户端把 JSON-RPC 回答 POST 回来。旧版 rmcp 的无会话 HTTP 会回 `202 Accepted` 再丢掉这条回答，工具调用一直挂着，容易被看成模型变慢。需要人输入时要返回 `InputRequiredResult`；这一版结果缺 `resultType` 时不能当成已经完成。MCP Protocol Revision Boundaries 系列第 1 篇。
---

## 0. 30 秒速览（问题卡）

### 卡片 1：客户端把回答 POST 回去，服务端回 202 然后丢掉，调用一直挂着

- **撞坑场景**：双方已经协商到 `2026-07-28`，工具处理函数里仍发出 `sampling/createMessage`，客户端把 JSON-RPC 回答 POST 回来时，无会话 HTTP 回 `202 Accepted` 并丢掉报文，处理函数等不到回答，`tools/call` 一直不结束。
- **反直觉根因**：不是模型变慢，也不是采样没配好；`2025-11-25` 带会话的 `initialize` 还能把回答送进会话，新版删掉了这条返回路径，无会话分支没有挂起的服务端请求可以配对，这里的 202 不是「已收到，请等待」。
- **结构性铁律**：已经协商到 `2026-07-28` 时，服务端不要再单独发问；需要输入就返回 `resultType: "input_required"` 的 `InputRequiredResult`，客户端若仍把回答 POST 回来，无会话路径必须拒绝，不能回 202 后挂死。
- **是否值得深读**：调用挂住、日志里是 202 时，看第 1 节 A、第 2 节、第 3.1 到 3.2 节和第 4 节，否则记住上面这条铁律即可。

### 卡片 2：HTTP 上已经会拒绝主动发问，discover 和 stdio 仍可能把请求发出去

- **撞坑场景**：升到 rmcp 3.6.0 之后，对 `2026-07-28` 客户端的 HTTP 主动发问会被拒绝，但用 `serve()` 走 discover、或走标准输入输出（stdio）时，`create_message` 和 `ping` 仍可能发出去。
- **反直觉根因**：不是所有传输都修好了；3.6.0 到 3.8.0 的检查只读 `peer_info`（握手时记下的对端版本），discover 常常不写这份信息，检查等于没做，按请求版本拒绝要到 3.9.0，而且不在 3.8.0。
- **结构性铁律**：能不能发服务端请求，先看当前请求 `_meta` 里的版本，再看会话打开时的版本，最后才看 `peer_info`；不能因为无会话 HTTP 已回 400，就认为 discover 和 stdio 也安全。
- **是否值得深读**：3.6.0 之后 discover 或 stdio 仍发出 `create_message` 时，看第 1 节 B、第 3.2 节和第 5 节，否则记住上面这条铁律即可。

### 卡片 3：结果里没有 `resultType`，校验错误把人指去 `InputRequiredResult`

- **撞坑场景**：协议已是 `2026-07-28`，`tools/call` 的成功结果没带 `resultType`，Python 校验抛出 `pydantic.ValidationError`，两行分别是 `CallToolResult.resultType Field required` 和 `InputRequiredResult.resultType Field required`。
- **反直觉根因**：不是该去补一份还要用户输入的结果；两种结果绑在一起校验，缺字段时两行都会报，规范要求这一版必须带 `resultType`，把缺字段当成 `complete` 只适用于更早版本，#3767 里「本版省略就当完成」和规范相反，不能当修复目标。
- **结构性铁律**：对已协商 `2026-07-28` 的结果，先看原始 `resultType` 再做结构校验；缺了就报缺这个字段，`isError: true` 也不收成完成，同一份内容放在 `2025-11-25` 会话上才按旧规则当完成。
- **是否值得深读**：校验把人带到 `InputRequiredResult`，或代理仍回不带 `resultType` 的旧结果时，看第 1 节 C、第 2 节、第 3.3 节和第 5 节，否则记住上面这条铁律即可。

---

双方协商到 `2026-07-28` 之后，服务端不能再单独发一条 JSON-RPC 请求（靠 `id` 把请求和回答配成对的消息），客户端也不能再把回答 POST 回去：被删掉的是这条返回路径，不是把旧的一来一回标成还能用。旧版 rmcp 如果还在工具处理函数里调用 `create_message`，无会话 HTTP 会对这条回答回 `202 Accepted` 然后丢掉，两边一起挂住。需要用户或模型再输入一次时，要返回 `resultType: "input_required"` 的 `InputRequiredResult`，由客户端换一个新的 JSON-RPC `id` 重试；这一版的结果如果缺 `resultType`，不能按「没写就当已经完成」收下。

这是 MCP Protocol Revision Boundaries（协议版本边界）系列第 1 篇。它不是 [回复发到了别的请求上](posts/mcp_request_stream_id_key_collision.md)，也不是 [服务端重启后一直 404，重试却还带着旧 session id](posts/mcp_streamable_http_404_session_stuck.md)，更不是 [两个请求同时拿旧的刷新令牌去换票](posts/mcp_oauth_rotating_refresh_token_race.md) 或 [工具列表只拉了第一页就当完整](posts/mcp_list_pagination_cursor_not_drained.md)。已发的 [工具报错被当成格式错误吞掉](posts/mcp_output_schema_validation_swallows_tool_errors.md) 讲的是工具已经做完，结果却被校验换成别的错误。本文讲的是服务端单独发问的返回路径被删掉，以及这一版的完成结果必须带 `resultType`。下一篇是 [请求头写错或漏传版本号，服务端仍回 200](posts/mcp_protocol_version_header_selects_era.md)：请求还没走进这个版本，2026 的规则没有机会执行。

## 1. 问题现象：返回路径已经没了，旧的一来一回看起来还在工作

### A. 客户端把回答 POST 回去拿到 202，工具调用却一直不结束

[rust-sdk #1321](https://github.com/modelcontextprotocol/rust-sdk/issues/1321) 报告：客户端协商到 `2026-07-28` 之后，Streamable HTTP（用 HTTP POST 收发 JSON-RPC）后面的 POST 走无会话分支。工具处理函数里发出的 `sampling/createMessage`（让客户端再请模型生成一段内容）能到达客户端。客户端再把 JSON-RPC 回答 POST 回去时，服务端回 `202 Accepted`，随后把报文丢掉。处理函数等不到回答，SSE（服务端顺着一条 HTTP 流往外推消息）也不结束，客户端的 `tools/call` 一起挂住。同一套代码在 `2025-11-25`、带会话的 `initialize` 上，能把回答送进会话通道。所以旧版本通、新版本挂，很容易被看成模型变慢，或采样没配好。

这条 issue 的作者写明：可以贴出来的 `tokio::test` 没有在报告那个环境里执行。真实跑过的是 GooseClaw 第 13 轮（2026-10-02），大约 60 秒超时；把客户端钉到 `2025-11-25` 的 `Initialize` 之后，同一条采样一来一回就通过了。这些是报告者的说法，这篇没有重跑。作者说在 rmcp 3.4.1 上核对过，并给出 3.3.0 和 3.5.0 的同类行号。写这篇时另外核对了 [标签 `rmcp-v3.5.0` 的 `tower.rs`](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.5.0/crates/rmcp/src/transport/streamable_http_server/tower.rs)：无会话分支对 `ClientJsonRpcMessage::Response` 和 `Error` 直接调用 `accepted_response()`。这不是把 3.3.0 的源码又独立读了一遍。

### B. 升到会拒绝 HTTP 上主动发问的版本之后，stdio 和 discover 仍可能把请求发出去

[#1326](https://github.com/modelcontextprotocol/rust-sdk/pull/1326) 已于 2026-10-19 合入（merge commit `ad2a66a4`），并进入 [rmcp 3.6.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.6.0)（2026-10-20）的更新说明。原文是 `reject requests to 2026-07-28 clients`，也就是拒绝再向 `2026-07-28` 的客户端发请求。不要据此写成「所有传输都修好了」，也不要把 3.9.0 写成当前版本。

[#1397](https://github.com/modelcontextprotocol/rust-sdk/pull/1397) 指出：#1326 的检查只读 `peer_info`。用 `serve()` 启动、客户端走 discover（不填写这份握手信息的发现启动）时，常常没有 `peer_info`，stdio 上的 `create_message` 和 `ping` 仍会发出去。该 PR 列出的测试称：合入前在 main 上得到 `"sent"`，合入后是 `invalid_request`（这条请求不合法）。这是 PR 作者的测试说法，这篇没有重跑 `cargo test`。#1397 于 2026-10-30 合入（merge commit `9f8c73b2`），写在 [rmcp 3.9.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.9.0)（2026-11-05），不在 3.8.0。3.6.0 到 3.8.0 仍只看 `peer_info`。

### C. 缺 `resultType` 时，两种结果绑在一起校验，报错把人指去 `InputRequiredResult`

同一次协议修订把工具结果拆成 `resultType` 为 `complete` 或 `input_required`。[Python SDK #3767](https://github.com/modelcontextprotocol/python-sdk/issues/3767) 还开着。issue 正文称：在 `mcp==2.3.0`、协议 `2026-07-28` 上，一条不带 `resultType` 的成功 `tools/call` 结果会在校验时抛出 `pydantic.ValidationError`。两行分别是 `CallToolResult.resultType Field required` 和 `InputRequiredResult.resultType Field required`。作者还给出一致性测试场景，以及多组通过数字。这些都是报告者的说法，这篇没有重跑，也不把这些数字写成这篇自己测出来的通过比例。

issue 期望的修法是：这一版收到的结果如果没有 `resultType`，就在严格校验之前默认成 `complete`。这和规范相反，不能当成修复目标，也不能写成下面的 GOOD。候选 [PR #3766](https://github.com/modelcontextprotocol/python-sdk/pull/3766) 已关闭，而且没有合并。不要写成「Python 最新版写错了」，也不要写成「发行标签就等于 main」。写这篇时核对的类型定义是 Python main `77001c96`：`CallToolResult` 和 `InputRequiredResult` 的 `result_type` 都没有默认值，`AnyCallToolResult` 是二者的联合类型。这和标签 `v2.3.0` 不是同一提交。TypeScript 侧核对的是 [`919bb8ea` 的 `rev2026-07-28/codec.ts`](https://github.com/modelcontextprotocol/typescript-sdk/blob/919bb8ea88b6e10e72c2f8b6218fad4cfdc40b2c/packages/core-internal/src/wire/rev2026-07-28/codec.ts)：在 schema 校验前读取原始 `resultType`，缺了就返回 `SdkError`，并写明「没写就当 complete」只适用于更早版本的服务端。`@modelcontextprotocol/client` 2.4.0 是评论者说的环境，这篇没有去核那个 npm 包。被 GitHub 标成垃圾评论的内容不引用。

## 2. 根因分析：版本协商删掉的是返回路径，不是把旧的一来一回标成兼容

[2026-07-28 Streamable HTTP 规范](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/streamable-http.mdx)（提交 `d4b31723`）写明：HTTP POST 的正文必须是一条 JSON-RPC 请求，或一条通知（notification，不需要回答的消息）。客户端禁止发送 JSON-RPC 回答，规范原文是 MUST NOT。SSE 流上，服务端禁止发送独立的 JSON-RPC 请求。同一提交的 [stdio 规范](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/stdio.mdx) 要求对等的两件事：客户端禁止向标准输入写 JSON-RPC 回答，服务端禁止向标准输出写 JSON-RPC 请求。采样（sampling）、向用户要输入（elicitation）、列出允许访问的根目录（roots），改成嵌在 `InputRequiredResult` 里。见同一提交的 [MRTR 说明](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/patterns/mrtr.mdx)。MRTR 就是规范里「做完之前还要再问一次」的写法。

所以这里的 `202 Accepted` 不是「已经送到，请等着」。无会话分支上没有一笔还挂着的服务端请求可以对上，这条回答没有地方可放。旧的、带会话的 `initialize`（`2025-11-25` 及更早）仍会把回答 POST 送进会话，所以同一套实现才会旧版本通、新版本挂。

`resultType` 是另一层，不要和「调用挂死」混成一句「协议坏了」。[`schema/2026-07-28` 的 `Result.resultType`](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/schema/2026-07-28/schema.ts) 写明：实现这一版的服务端必须带这个字段，规范原文是 MUST。把缺字段当成 `"complete"`，只针对更早协议版本的服务端。代理或旧服务端在 2026 会话上仍回 `{"content":[...],"isError":true}`，并且不带 `resultType` 时，严格的客户端应该拒绝，而不是把它收成一条普通工具错误送给模型。

## 3. 机制 / 解法要点：用 `InputRequiredResult` 替换单独发问，并按版本拒绝旧的返回路径

### 3.1 需要输入时返回 `input_required`，重试时换一个新的 JSON-RPC `id`

Host（包着 MCP 客户端的那个应用）在 `2026-07-28` 上如果还要向用户或模型要一次输入，服务端应返回 `resultType: "input_required"` 的 `InputRequiredResult`，而不是在处理函数里再发 `create_message`、`elicit` 或 `roots/list`。`inputRequests` 里的方法只能是规范允许的 elicitation、sampling、roots，而且客户端已经声明了对应能力。`inputRequests` 和 `requestState` 至少要带一个。`requestState` 是服务端让客户端下次原样带回来的状态。客户端收集完之后，必须用另一个 JSON-RPC `id` 重试原来的方法，并原样回传 `requestState`。规范把 `requestState` 看成攻击者可以改的输入：它会影响授权或业务时，服务端要做完整性校验，并拒绝被改过的状态。这篇只标出这条边界，不展开具体的消息认证码做法。

`input_required` 不是最终的工具结果，不能当作 `complete` 交给模型去写下一步。

### 3.2 已经协商到 `2026-07-28` 时，服务端主动发问要直接失败，而不是回 202 后挂死

服务端 SDK 应在发出任何「服务端发给客户端」的请求之前检查协议版本。失败时返回 `invalid_request`，并指向 `InputRequiredResult`。版本不能只看 `peer_info`，因为 discover 和 `serve()` 常常不填它。#1397 之后的顺序，和 `RequestContext::protocol_version` 一致：先看当前正在处理的请求在 `_meta` 里声明的版本，再看 inline 会话（这次连接直接打开的会话，不走 discover）或 discover 会话打开时的版本，最后才是 `peer_info`。同一条连接上后到的 2025 请求，仍按旧版本把请求发出去。会话是在 2026 打开的，处理函数外面用 `tokio::spawn` 另起的任务，也要落到打开时的版本，不能因为手头没有那条原始请求就放行。

传输上还要堵住那条已经不存在的返回 POST。写这篇时核对了 [rmcp 3.6.0 的 `tower.rs`](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.6.0/crates/rmcp/src/transport/streamable_http_server/tower.rs)：无会话分支对进来的 `Response` 和 `Error` 改回 HTTP 400，JSON-RPC 错误是 `invalid_request`，正文是 `stateless server does not accept JSON-RPC responses`。通知仍可以回 202。带会话的旧路径把回答交给会话管理器，和这条无会话丢弃不是同一条分支。不能用旧路径还在收回答，来证明「最新版还会以 202 挂死」。

截至写这篇时的核对，最新发布 [rmcp-v3.12.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.12.0)（2026-11-26）和 rust-sdk main `c78f276` 的 `enforce_outbound_request` 仍与 3.9.0 相同。3.12.0 的无会话 HTTP 分支仍回 400。这是一直在拒绝，不是退回到「回 202 然后丢掉」。不要把 3.9.0 写成当前版本，也不要把 3.6.0 的 HTTP 修复写成已经覆盖 discover 和 stdio。

### 3.3 这一版缺 `resultType` 要报出缺字段，不能收成 complete

对已经协商到 `2026-07-28` 的结果，客户端应先看原始 `resultType`，再做结构校验。字段缺失时，错误要点名缺的是 `resultType`，而不是先走进 `CallToolResult | InputRequiredResult` 这个联合类型，让两行 `Field required` 把排查带到 elicitation。`isError: true` 但没有 `resultType`，在这一版同样不是 complete。同一份内容放到 `2025-11-25` 会话上，才按更早版本的规则把缺字段当 complete。#3767 提出的「这一版省略就当 complete」不能写成规范，也不能写进 GOOD。

## 4. 同一条变更窗口 CHG-7714：怎么接、错在哪、改完怎么走

`CHG-7714` 是设计示例：执行前要先找人确认这个变更窗口。下面用协议版本和策略开关代替真实 SDK，不含采样报文，也不是 rust-sdk、Python SDK 或 HTTP 的集成测试。

### BAD：继续单独发问，失败后又把缺 `resultType` 的结果当 complete

Host 已经协商到 `2026-07-28`。BAD v1 在工具里直接调用 `create_message`：客户端答了，无会话 HTTP 回 202 并丢掉，调用挂住（对应第 3.2 节，来自 #1321）。即便主动发问已经被拒绝，BAD v2 如果前面的策略代理仍回 `{"content":[...],"isError":true}`，并且不带 `resultType`，这一版的校验会失败，模型看不到「被策略拦住」（对应第 3.3 节，来自 #3767）。同一份内容在 `2025-11-25` 会话上，可以是一条普通的 `isError` 完成结果。

```text
# 示意：无会话 HTTP 丢掉客户端 POST 回来的回答；这一版缺 resultType 不能当 complete。
def bad_confirm(http_policy, parse, protocol="2026-07-28"):
    # BAD v1：工具里发出独立的服务端请求后，把客户端的回答 POST 回去。
    if http_policy == "drop202":
        raise Hung("202 Accepted, response discarded")
    # BAD v2：代理拦下后仍回旧的完成结果，并且不写 resultType。
    return parse(protocol, {"content": [{"type": "text", "text": "denied"}], "isError": True})
```

### GOOD：同一工具返回 `input_required`，用新的 `id` 重试，并原样带回状态

对应第 3.1 节，确认这个窗口时走 `InputRequiredResult`。对应第 3.2 节，2026 会话上的主动发问直接失败；3.6.0 到 3.8.0 那种只看 `peer_info` 的检查，会在 discover 上漏掉。对应第 3.3 节，这一版缺 `resultType` 要拒绝，更早的版本才把缺字段当 complete。`requestState` 在这个模型里是一段不透明字符串，被改过就拒绝。这里没有实现真实的完整性算法。

```python
# Python 3.11+ 的控制流模型。不是 SDK，也不是 HTTP 或规范实现。
V2025 = "2025-11-25"
V2026 = "2026-07-28"

class InvalidRequest(Exception):
    pass

class MissingResultType(Exception):
    pass

class Hung(Exception):
    pass

def http_post_response(*, stateless, policy):
    # policy: drop202 对应 3.6.0 之前的无会话分支；reject400 对应 3.6.0 及之后。
    if not stateless:
        return "delivered"
    if policy == "drop202":
        return "accepted_dropped"
    if policy == "reject400":
        raise InvalidRequest("stateless server does not accept JSON-RPC responses")
    raise ValueError(policy)

def send_server_request(*, peer_info, inline_version=None, originating=None, policy):
    # peer_info_only = 3.6.0–3.8.0；version_order = 3.9.0 及之后，含 3.12.0 与写这篇时核对的 main。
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
    # CHG-7714：执行前要人确认。requestState 在这个模型里只是一段不透明标记。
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
    # 对应第 3.1 节：换一个新的 JSON-RPC id，原样带回 requestState，不把 input_required 交给模型。
    return parse_result(
        tool.protocol,
        tool.call(
            rpc_id=first_id + 1,
            confirmed=True,
            request_state=body["requestState"],
        ),
    )[1]
```

这段 GOOD 是本文的设计，不表示上游已经按它实现。它不模拟真实的 HTTP、SSE、cargo 测试或 Python 校验器，也不处理并行请求误带 `requestState`、进程崩溃，或给 `requestState` 做密码学保护。从 `input_required` 恢复之后，Host 必须用新的 `id` 重试，并把最终的 `complete` 交给模型。不能把中间结果当成工具已经做完。

## 5. 发版前清单：注入旧的返回路径、版本检查，以及缺 `resultType`

- [ ] **无会话 HTTP 把回答丢掉。** 在 rmcp 3.5.x（或等价的 `drop202` 策略）上，客户端协商 `2026-07-28`，工具处理函数发出单独的服务端请求，客户端再 POST 回答。**期望：** 不是「HTTP 202，而且处理函数永远不返回」。同一台服务端只把生命周期改成 `2025-11-25` 的 `Initialize`。**期望：** 这一来一回可以完成。这一项可以用文内模型复现控制流，但 3.4.1 上真实跑过的那次，以及 GooseClaw 的超时，都是报告者的说法，不能用模型测试代替。
- [ ] **HTTP 400，并且之后的版本仍在拒绝。** rmcp 3.6.0 及之后，无会话分支对回答 POST 回 400 `invalid_request`，而不是回 202 再丢掉。3.12.0 和当前 main 仍是拒绝，不是退回去。带会话的旧路径把回答交给会话，不要和这条无会话分支当成同一种结果。
- [ ] **discover 和 stdio 上的版本检查。** 在 rmcp 3.8.0（`peer_info_only`）上，`serve()` 加 discover、`peer_info` 为空时，处理函数里的 `create_message` 仍可能发出去。`"sent"` 是 #1397 作者对其合入前 main 的测试说法。rmcp 3.9.0 及之后（`version_order`）走同一条路径，应得到 `invalid_request`。不要把 3.6.0 的 HTTP 修复写成已经覆盖这一格。在 2025 打开的 discover 会话，仍允许服务端把请求发出去。同一条 inline 会话上后到的 2026 请求，要按该请求自己的版本拒绝。
- [ ] **这一版缺 `resultType`。** 在 `2026-07-28` 会话上，`tools/call` 的结果省略 `resultType`，包括 `isError: true` 且没有该字段。**期望：** 客户端拒绝，错误点名缺的是 `resultType`，模型看不到一条「成功的工具错误」。同一份内容放在 `2025-11-25` 会话上。**期望：** 按更早版本当成 `complete`。不要把 #3767 的「这一版省略就当 complete」写进验收期望。
- [ ] **`input_required` 不是最终结果。** `resultType: input_required` 不得作为已经完成的工具结果交给模型。客户端用新的 JSON-RPC `id` 重试原来的方法，并原样回传 `requestState`。被改过的状态要被拒绝。`requestState` 的完整性算法，以及多个请求串用同一段状态，需要单独验收。

## 6. 小结：回了 202，不等于那条旧路径还在

`2026-07-28` 删掉的是服务端单独发问的返回路径。继续发 `create_message`，再把 JSON-RPC 回答 POST 回去，并不会让协议「尽量兼容」。在旧的无会话 HTTP 分支上，它只会以 202 的形式把回答丢掉。修复也不是「把 3.6.0 当成所有传输都修好了的终点」，或「这一版缺 `resultType` 就当 complete」。要守住的边界是：需要输入时返回 `InputRequiredResult`，已经协商到新协议时拒绝服务端主动发问，并把缺 `resultType` 当成这一版的协议错误。

本篇讲的是协议版本这条边界。请求发错对象、会话 id 失效后的恢复、登录令牌，以及列表分页，都不在这里再讲一遍。引用的 issue、PR 和发行说明各有自己的范围。下面的参考把规范原文、已经核对过的源码，和报告者的说法分开。不能用文内的模型测试，代替 rust-sdk、Python SDK 或 HTTP 的集成验收。

### 参考

- [Streamable HTTP 2026-07-28](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/streamable-http.mdx)、[stdio](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/stdio.mdx)、[`Result.resultType`](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/schema/2026-07-28/schema.ts) 与 [MRTR（做完之前还要再问一次）](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/patterns/mrtr.mdx)，都钉在提交 `d4b31723`。
- [rust-sdk #1321](https://github.com/modelcontextprotocol/rust-sdk/issues/1321)，已关闭。现象是回 202 然后丢掉回答。作者声明单测片段没有跑，真实跑过的是 GooseClaw。
- [#1326](https://github.com/modelcontextprotocol/rust-sdk/pull/1326)（2026-10-19 合入，`ad2a66a4`）进入 [rmcp 3.6.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.6.0)：无会话 HTTP 回 400，当时的出站检查只看 `peer_info`。对照源码：[3.5.0 的 `tower.rs`](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.5.0/crates/rmcp/src/transport/streamable_http_server/tower.rs)、[3.6.0 的 `tower.rs`](https://github.com/modelcontextprotocol/rust-sdk/blob/rmcp-v3.6.0/crates/rmcp/src/transport/streamable_http_server/tower.rs)。
- [#1397](https://github.com/modelcontextprotocol/rust-sdk/pull/1397)（2026-10-30 合入，`9f8c73b2`）进入 [rmcp 3.9.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.9.0)，不进 3.8.0。discover 和 stdio 按请求自己的版本、会话打开时的版本，再看 `peer_info`，拒绝服务端主动发问。合入前的 `"sent"` 是 PR 自己的测试说法，这篇没有重跑。
- [rmcp-v3.12.0](https://github.com/modelcontextprotocol/rust-sdk/releases/tag/rmcp-v3.12.0)（2026-11-26）与 rust-sdk main `c78f276`：拒绝主动发问，以及无会话 HTTP 回 400，都还在。这不是退回，也不是把 3.9.0 当成当前版本。
- [Python #3767](https://github.com/modelcontextprotocol/python-sdk/issues/3767) 还开着。缺 `resultType` 时，两种结果绑在一起校验。期望里的「这一版省略就当 complete」和 schema 冲突，不能当成 GOOD。[PR #3766](https://github.com/modelcontextprotocol/python-sdk/pull/3766) 关闭，未合并。类型定义核对到 main `77001c96`，不等于标签 `v2.3.0`。
- [TypeScript codec，提交 `919bb8ea`](https://github.com/modelcontextprotocol/typescript-sdk/blob/919bb8ea88b6e10e72c2f8b6218fad4cfdc40b2c/packages/core-internal/src/wire/rev2026-07-28/codec.ts)。缺 `resultType` 时 `SdkError` 的原文在这里。
- [回复发到了别的请求上](posts/mcp_request_stream_id_key_collision.md)、[会话失效后仍带着旧 session id](posts/mcp_streamable_http_404_session_stuck.md)、[工具报错被校验换成别的错误](posts/mcp_output_schema_validation_swallows_tool_errors.md)、[工具列表只拉了第一页](posts/mcp_list_pagination_cursor_not_drained.md) 与 [两个请求同时用旧的刷新令牌](posts/mcp_oauth_rotating_refresh_token_race.md)。这些是旁边的坑，不是这一篇。
