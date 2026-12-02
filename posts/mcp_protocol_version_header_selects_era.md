---
title: MCP 请求头写错或漏传版本号，服务端静默降级还回 200
date: 2026-11-30
tags: Agent, MCP, Protocol, Streamable-HTTP, Protocol-Version
description: 请求体 `_meta` 里已经是 `2026-07-28`，版本号请求头 `MCP-Protocol-Version` 却是旧版本或整段缺失时，Python 的 Streamable HTTP 按旧版本处理并回 200：工具目录没有 `resultType`，`server/discover` 还会变成 `-32601`。值班会把这份旧结构当成新版目录。版本应由请求体决定，请求头只做核对，不一致必须回 400 和 `-32020`。MCP Protocol Revision Boundaries 系列第 2 篇。
---

## 0. 30 秒速览（问题卡）

### 卡片 1：版本号请求头还是旧版本时，Python 把 2026 请求送进旧版处理

- **撞坑场景**：请求体 `_meta` 里已经写着协议版本 `2026-07-28`，版本号请求头 `MCP-Protocol-Version` 却仍是 `2025-11-25`，Python 的 Streamable HTTP 对 `tools/list` 回 HTTP 200，目录却是旧版结构，没有这一版要求的 `resultType`，值班会把这次成功当成新版目录已经拉全。
- **反直觉根因**：不是服务端没写校验，而是 HTTP 入口在进入已有拒绝逻辑之前只按请求头把请求分进旧版路径，本应返回的 HTTP 400 和 JSON-RPC `-32020` 根本走不到，而请求头写成新版本、请求体仍是旧版本时这条拒绝其实会触发，所以更容易误判成两边都有保护。
- **结构性铁律**：走新版还是旧版只由请求体里的协议版本字段决定，请求头只用来和请求体核对，两边不一致必须回 400 和 `-32020`，绝不能降级成一份 HTTP 200 的旧目录。
- **是否值得深读**：要查 2026 请求为什么回了旧结构，或要对比 Python 与 TypeScript 怎么分流时，看第 1 节 A 与 C、第 2 节、第 3.1 节和第 4 节，否则记住上面这条铁律即可。

### 卡片 2：没带或被删掉版本号请求头时，2026 请求被按 `2025-03-26` 解析

- **撞坑场景**：请求体已经是 2026 新版格式，但客户端没带版本号请求头 `MCP-Protocol-Version`，或这个头被网关剥掉时，`tools/list` 回 200 的旧目录，同一份请求体再调 `server/discover` 则被报成 JSON-RPC `-32601`，消息是 `Method not found`。
- **反直觉根因**：规范允许省略这个请求头并当成 `2025-03-26`，只针对早于 `2025-06-18`、当时还没有这个头的旧客户端；Python 在无会话模式（配置 `stateless_http=True`）下，却对请求体里已经声明 `2026-07-28` 的请求也套用这个默认值，按旧版本去解析。
- **结构性铁律**：网关或客户端把版本号请求头拿掉，不能改写请求体里已经声明的协议版本，请求体带 `2026-07-28` 且请求头缺失时必须回 400 和 `-32020`，不得回 200，也不得回 `-32601`。
- **是否值得深读**：请求会经过代理或网关，或者 `server/discover` 被误报成方法不存在时，看第 1 节 B、第 2 节、第 3.2 到 3.3 节和第 5 节，否则记住上面这条铁律即可。

---

请求体 `_meta` 里的 `io.modelcontextprotocol/protocolVersion` 已经是 `2026-07-28`，Python SDK 走 Streamable HTTP（用 HTTP POST 收 JSON-RPC）的入口却只读版本号请求头 `MCP-Protocol-Version`。这个头还是旧版本，或者整段缺失时，请求会被送进旧版处理：`tools/list` 仍回 HTTP 200，只是结果里没有 `resultType`；同一份请求体再调 `server/discover`，会变成 JSON-RPC `-32601`。规范要求请求头和请求体的版本不一致时回 `400 Bad Request` 和 `HeaderMismatch`（`-32020`）：走哪一版由请求体决定，请求头只用来核对两边是否一致。

这是 MCP Protocol Revision Boundaries（协议版本边界）系列第 2 篇。第 1 篇 [服务端回了 202，回答被丢掉，调用一直挂着](posts/mcp_input_required_replaces_server_request.md) 从双方已经协商到 `2026-07-28` 写起；本文停在分流之前：请求头一旧或一缺，那套 2026 规则没有机会执行。这也不是 [工具列表只拉了第一页就当完整](posts/mcp_list_pagination_cursor_not_drained.md)，不是 [服务端重启后一直 404，重试却还带着旧 session id](posts/mcp_streamable_http_404_session_stuck.md)，也不是 [回复发到了别的请求上](posts/mcp_request_stream_id_key_collision.md)、[`outputSchema` 把工具错误吞掉](posts/mcp_output_schema_validation_swallows_tool_errors.md)，或 [两个请求同时拿旧的刷新令牌去换票](posts/mcp_oauth_rotating_refresh_token_race.md)。

## 1. 问题现象：同一份 2026 请求体，版本号请求头一旧，就按旧版本成功返回

### A. `tools/list` 拿到 200，目录却不是这一版的结构

[Python SDK #3863](https://github.com/modelcontextprotocol/python-sdk/issues/3863) 还开着，标签是 `bug`、`v2`、`spec-2026-07-28`。issue 作者用同一份已经写着 `2026-07-28` 的 `tools/list` 请求体，只改请求头 `MCP-Protocol-Version`，发了三次。环境写的是 mcp 2.3.0 和 main 分支 `77001c96`。作者打印出来的开头分别是：请求头为 `2026-07-28` 时 HTTP 200，结果里有 `resultType":"complete"`；请求头为 `2025-11-25` 或 `None` 时也是 HTTP 200，结果从 `{"tools":[` 起，打印出来的片段里没有 `resultType`。这三行是报告者自己的打印，本文没有重跑那个脚本，只核对了分流代码和相关常量。不要把发行标签 `v2.3.0` 写成就是 `77001c96`。写这篇时核对到的 `v2.3.0` 是轻量标签（标签直接指向提交，没有单独附注），指向的提交是 `2118f14f8a19bc158d8a1cf90af58d85d187f849`。

值班很容易把这份 200 当成「工具目录拉成功了」。问题不在这一次 `tools/list` 后面还有没有下一页，而在这次回答走了另一套协议版本，返回的是旧版结构。

### B. 同一次分流把 `server/discover` 说成方法不存在

同一条 issue 里，[andrevegas 在 2026-11-17 的评论](https://github.com/modelcontextprotocol/python-sdk/issues/3863#issuecomment-6961087849)（没有被 GitHub 折叠）写的是：在 FastMCP 4.1.7、`http_app(stateless_http=True)`（无会话 HTTP）、mcp 2.3.0 上，请求头为 `2025-11-25`、请求体已经是 2026 版本时，`server/discover` 回 HTTP 200，响应体是 `{"error":{"code":-32601,"message":"Method not found","data":"server/discover"}}`。FastMCP 的版本和这条 `-32601` 是评论者的说法，本文没有重跑。源码能解释的是：请求头还是 `2025-11-25` 这种旧版本时，请求进不了新版入口；旧版路径上没有 `server/discover` 这种新方法。

这不像「方法没实现」，也不像「客户端还停在旧协议」。不该因此再把协议版本降一档。请求先被分进旧版路径，发现请求才会被伪装成方法不存在。

### C. 请求头是新版本、请求体是旧版本时已经会拒绝，反过来仍会放行

同一条评论说：请求头已是 `2026-07-28`、请求体里的版本仍是 `2025-11-25` 时，当前实现已经回 400 / `-32020`。这和分流代码对得上。`2026-07-28` 不在 `HANDSHAKE_PROTOCOL_VERSIONS` 里（只有 `2024-11-05`、`2025-03-26`、`2025-06-18`、`2025-11-25`），请求会先进入新版入口，再由已有的 `classify_inbound_request` 核对请求头和请求体里的版本。本文没有重跑这条 HTTP。要锁住的是另一头：请求头已经是新版本、请求体还是旧版本时，现在确实会拒绝；这不能说明反过来也安全。反过来是请求头还是旧版本、请求体已经是新版本，现在仍会被放行。

## 2. 根因分析：版本写在请求体里，HTTP 入口在校验之前只看了请求头

[2026-07-28 Streamable HTTP 规范](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/862397cec702e8f828713071da501cf56158e8fc/docs/specification/2026-07-28/basic/transports/streamable-http.mdx)（写这篇时读到的 spec 提交是 `862397ce`；同一句「必须」在先前钉过的 [`d4b31723` 同路径](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/streamable-http.mdx) 里还在）写明：每个发到 MCP 端点的 POST 都必须带 `MCP-Protocol-Version`，规范原文用的是 MUST。这个请求头的值必须等于请求体 `_meta` 里的 `io.modelcontextprotocol/protocolVersion`。两边不一致时，服务端必须以 `400 Bad Request` 和 `HeaderMismatch` 这个 JSON-RPC 错误拒绝。对早于 `2025-06-18`、当时还没有这个请求头的客户端，服务端可以把「省略请求头」当成协议版本 `2025-03-26`，规范原文用的是 MAY，表示可以，不是必须。这条例外只覆盖那些没有该请求头、请求体里也没有 2026 版本字段的旧客户端，不覆盖请求体已经声明 2026 的请求。

Python 在做这项核对之前，就已经用请求头把请求分成了新版和旧版。写这篇时核到的 python-sdk main 仍是 `77001c96`。[`StreamableHTTPSessionManager._handle_request`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/server/streamable_http_manager.py) 里留着一句待办，原文是 `TODO(L49): header-only era-routing for now; body-primary classification is a follow-up.` 意思是：现在只按请求头分流，先看请求体再定版本还没做。只有 `pv is not None and pv not in HANDSHAKE_PROTOCOL_VERSIONS` 才会进入 `handle_modern_request`：请求头有值，而且这个值不在握手版本集合里。[`HANDSHAKE_PROTOCOL_VERSIONS`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/version.py) 是 `2024-11-05` / `2025-03-26` / `2025-06-18` / `2025-11-25`，不含 `2026-07-28`。这些是还走旧 `initialize` 握手的版本。请求头缺失时，无会话路径用 [`DEFAULT_NEGOTIATED_VERSION = "2025-03-26"`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/_types.py) 给这条连接定版本，也就是按 `2025-03-26` 去处理。

同一仓库的 [`classify_inbound_request`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/shared/inbound.py) 在拿到请求头时，如果请求头缺失，或和请求体里的版本不相等，就返回 `HEADER_MISMATCH`（[`jsonrpc.py` 里是 `-32020`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/jsonrpc.py)）。消息原文是 `mcp-protocol-version header does not match the request envelope's protocol version`（其中 envelope 就是请求体里声明的协议版本）。`ERROR_CODE_HTTP_STATUS` 把这个错误映射成 HTTP 400。但这步核对只有请求先被送进新版入口才会跑。请求头是 `2025-11-25`，或者根本没有这个头时，请求根本走不到这里。

同一份 JSON 走标准输入输出（stdio）时，路径不一样。[`serve_dual_era_loop`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/server/runner.py) 用 `_has_modern_envelope` 看请求体的 `_meta` 里有没有保留键 `io.modelcontextprotocol/protocolVersion`。这个函数名里的 envelope，指的就是该字段。只写了 `_meta`、或里面只有 `progressToken`，不算。并且开头那条方法不是 `initialize` 时，就开新版连接。这条路径不看 HTTP 请求头。所以同一份带 2026 版本字段的请求，在 stdio 上会进新版，在这个 HTTP 入口上会进旧版。

TypeScript 这边已经按请求体定版本。写这篇时核到的 typescript-sdk main 仍是 `5ee54ee3`。[`createMcpHandler`](https://github.com/modelcontextprotocol/typescript-sdk/blob/5ee54ee30ddc00a914a3d981880f87fdce0e6246/packages/server/src/server/createMcpHandler.ts) 先调用 `classifyInboundRequest`，再按三个结果分发：`modern`（新版）、`legacy`（旧版）、`reject`（拒绝）。[`inboundClassification.ts`](https://github.com/modelcontextprotocol/typescript-sdk/blob/5ee54ee30ddc00a914a3d981880f87fdce0e6246/packages/core-internal/src/shared/inboundClassification.ts) 的注释写明，随后的核对不会把按请求体判出来的版本升上去或降下来，原文是 `never upgrades or downgrades a body-derived classification`。请求头缺不缺，放到后面的 `validateStandardRequestHeaders` 里查。注释还有一句原文 `a proxy stripping the header must not change the era`，意思是代理把请求头剥掉，不能因此把版本改掉（era 在这句里就是协议版本）。请求头和请求体里的版本不一致时，走 `header-body-version-mismatch`，消息模板是 `the body envelope names protocol version ${claimedVersion} but the MCP-Protocol-Version header names ${headerVersion}`（body envelope 就是请求体里的协议版本）。请求头缺失会被拒绝，但版本不会被改写成旧版。

不要把这件事写成「Python 的 HTTP 已经修好了」。[#3863](https://github.com/modelcontextprotocol/python-sdk/issues/3863) 仍开着。[PR #3868](https://github.com/modelcontextprotocol/python-sdk/pull/3868) 和 [PR #3873](https://github.com/modelcontextprotocol/python-sdk/pull/3873) 都已关闭，`merged_at` 为空。它们打开后不久因为标签 `missing-issue-link`（缺少关联 issue）被关掉，不是已经合进 main 的修复。不要把 PR 作者自己写的测试数字当成已经在 main 上复现。本文没有读 Rust SDK，下面的改法也不写成「所有 SDK 都这样」。

## 3. 机制 / 解法要点：先按请求体定版本，再用已有核对拒绝不一致的请求头

### 3.1 版本由请求体决定，请求头只用来核对

请求进新版还是旧版，应由请求体 `_meta` 里的 `io.modelcontextprotocol/protocolVersion` 决定。请求头只用来和请求体对一下，不能靠它决定走哪一版。Python 并不缺拒绝能力：`classify_inbound_request` 已经会在请求头缺失，或与请求体不一致时，返回 `-32020`，并映射成 HTTP 400。缺的是分流那一步：在决定走旧版之前，先看请求体，做法和 stdio 的 `_has_modern_envelope`、TypeScript 的 `classifyInboundRequest` 一样。请求体已经是 2026 版本时，即使请求头写成 `2025-11-25`，或整段缺失，也应先进入新版路径，再由现有核对拒绝，而不是以 HTTP 200 回一份 2025 结构的成功结果。

### 3.2 「省略请求头可以当成 2025-03-26」不能用到已经带 2026 版本的请求上

规范允许服务端把「省略请求头」当成 `2025-03-26`，只为了兼容早于 `2025-06-18`、当时还没有这个头的客户端。当前 Python 无会话路径对任何缺失的请求头都用 `DEFAULT_NEGOTIATED_VERSION`，包括请求体已经声明 `2026-07-28` 的请求。于是一条本应被 400 拒绝的新版请求，变成了一份按 `2025-03-26` 处理的旧版成功响应。没有版本字段、也没有请求头的旧流量，仍可以按这条「可以」处理。已经带 2026 版本字段的请求不行。

### 3.3 已有的 TypeScript 入口：剥掉请求头，也不能把请求改判成旧版

`createMcpHandler` 对已经分好类的请求走新版、旧版或拒绝。代理剥掉请求头，不应改变版本。不一致或缺失是拒绝，不是降级之后再回 200。Python 的 HTTP 如果先按请求体里的版本分流，再跑已经写好的核对，就能落到同一份约定：请求头和请求体都是 `2026-07-28` 时仍走新版；只是请求头旧了或没了，得到 400 / `-32020`，而不是一份旧目录，也不是 `-32601`。

## 4. 同一条发布门禁 REL-4410：怎么接、错在哪、改完怎么走

发布门禁 REL-4410 的约定是：先 `tools/list` 确认 `window_tool`（窗口工具）还在，再 `server/discover` 看缓存提示（示意里的字段是 `hints`），然后才允许执行。下面的网关是设计示例；[#3863](https://github.com/modelcontextprotocol/python-sdk/issues/3863) 本身是直接 POST。这段代码是独立的控制流模型，不是 SDK，也不是 HTTP、FastMCP 或 stdio 的集成测试。

### BAD：请求体留在 2026，HTTP 只看请求头，200 被当成发布通过

**BAD v1**：网关或客户端把请求体留在 `2026-07-28`，请求头写成 `2025-11-25`。按 Python HTTP 当前只看请求头的分流，这份 `tools/list` 会以 200 回来，目录里没有 `resultType`。值班把这份 2025 结构当成 2026 目录，门禁放行（对应第 3.1 节）。#3863 里作者的三行打印是报告者的说法。下面的代码只演示分流会走到哪，不表示本文重跑过那个脚本。

**BAD v2**：同一份请求体把请求头整段拿掉。无会话路径按 `2025-03-26` 处理，`server/discover` 在旧版路径上变成 `-32601`。值班以为服务端没实现发现，去关掉发现，或再把协议降一档（对应第 3.1 节到第 3.2 节）。`-32601` 是评论者的说法。这段示意锁的是：请求头落在握手版本里，或请求头缺失，都进不了新版入口，新方法会变成 `Method not found`。

```text
# BAD v1 / v2：只按请求头选版本（对应 python-sdk 77001c96 的 TODO(L49) 分流）。
# 这是控制流示意，不是 SDK 源码。

if header is not None and header not in HANDSHAKE_PROTOCOL_VERSIONS:
    return classify_once_in_modern(body, header)  # 只有这时才会走到 -32020
seeded = header if header is not None else "2025-03-26"  # 没带头时默认当成 2025-03-26
return legacy_success(body, seeded)  # tools/list → 200 且无 resultType
                                  # server/discover → 200 / -32601
```

### GOOD：先按请求体定版本，不一致就 400，不把旧目录当成发布通过

同一份请求体在 TypeScript 的 `createMcpHandler` 上，或在 Python 先按请求体分流、再跑现有核对时，应得到 400 / `-32020`。不要把旧结构的目录，或「方法不存在」，当成门禁通过。stdio 上同一份 JSON 已经按请求体里的版本开新版连接。用来对照的那条请求，请求头和请求体都是 `2026-07-28`，仍走新版，结果带这一版的字段。请求头为 `2026-07-28`、请求体里的版本为 `2025-11-25` 时，两种做法都应当是 400 / `-32020`（对应第 3.1 节到第 3.3 节）。

```python
# GOOD：版本由请求体里的协议版本字段决定，请求头只用来核对是否一致。
# 独立的控制流模型，不是 SDK，也不是 HTTP 集成。完整 24 项测试不在这段摘录里。

PROTOCOL_VERSION_META_KEY = "io.modelcontextprotocol/protocolVersion"
HANDSHAKE_PROTOCOL_VERSIONS = frozenset(
    {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
)
DEFAULT_NEGOTIATED_VERSION = "2025-03-26"
HEADER_MISMATCH = -32020
METHOD_NOT_FOUND = -32601
V_2026 = "2026-07-28"
V_2025_11 = "2025-11-25"


def has_modern_envelope(params):
    if not params:
        return False
    meta = params.get("_meta")
    return isinstance(meta, dict) and PROTOCOL_VERSION_META_KEY in meta


def envelope_version(body):
    params = body.get("params")
    if not isinstance(params, dict):
        return None
    meta = params.get("_meta")
    if not isinstance(meta, dict) or PROTOCOL_VERSION_META_KEY not in meta:
        return None
    value = meta[PROTOCOL_VERSION_META_KEY]
    return value if isinstance(value, str) else None


def mismatch():
    return {
        "status": 400,
        "era": "reject",
        "body": {
            "error": {
                "code": HEADER_MISMATCH,
                "message": "mcp-protocol-version header does not match the request envelope's protocol version",
            }
        },
    }


def classify_once_in_modern(body, header):
    claimed = envelope_version(body)
    if header is None or header != claimed:
        return mismatch()
    result = {"tools": [{"name": "window_tool"}], "resultType": "complete"}
    if body.get("method") == "server/discover":
        result = {"hints": ["cache-ok"], "resultType": "complete"}
    return {"status": 200, "era": "modern", "body": {"result": result}}


def body_primary_http(body, header):
    method = body.get("method")
    params = body.get("params") if isinstance(body.get("params"), dict) else None
    claimed = envelope_version(body)
    if method != "initialize" and has_modern_envelope(params):
        return classify_once_in_modern(body, header)
    if header is not None and claimed is not None and header != claimed:
        return mismatch()
    return {
        "status": 200,
        "era": "legacy",
        "seeded": header if header is not None else DEFAULT_NEGOTIATED_VERSION,
        "body": {"result": {"tools": [{"name": "window_tool"}]}},
    }


def stdio_era(body):
    params = body.get("params") if isinstance(body.get("params"), dict) else None
    if body.get("method") != "initialize" and has_modern_envelope(params):
        return "modern"
    return "legacy"


def req(method, version):
    params = {}
    if version is not None:
        params["_meta"] = {PROTOCOL_VERSION_META_KEY: version}
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}


list_2026 = req("tools/list", V_2026)
discover_2026 = req("server/discover", V_2026)
assert body_primary_http(list_2026, V_2025_11)["status"] == 400
assert body_primary_http(list_2026, V_2025_11)["body"]["error"]["code"] == HEADER_MISMATCH
assert body_primary_http(list_2026, None)["status"] == 400
assert body_primary_http(discover_2026, None)["body"]["error"]["code"] == HEADER_MISMATCH
assert body_primary_http(discover_2026, None)["body"]["error"]["code"] != METHOD_NOT_FOUND
matched = body_primary_http(list_2026, V_2026)
assert matched["status"] == 200 and matched["era"] == "modern"
assert matched["body"]["result"]["resultType"] == "complete"
assert body_primary_http(req("tools/list", V_2025_11), V_2026)["status"] == 400
assert stdio_era(list_2026) == "modern"
assert V_2026 not in HANDSHAKE_PROTOCOL_VERSIONS
print("extract-and-run ok")
```

## 5. 发版前清单：注入旧请求头、缺失请求头，再对照「请求头新、请求体旧」和 stdio

- [ ] **注入：** 在与 python-sdk main `77001c96` 相同的分流前提下（发版时再核一次最新 main），向无会话 HTTP 发送 `tools/list`。请求体带 `io.modelcontextprotocol/protocolVersion: 2026-07-28`，请求头为 `2025-11-25`。**期望：** HTTP 400，JSON-RPC `-32020`。不要回 200，结果里也不要出现一份被当成完整目录的、没有 `resultType` 的 2025 结构 `tools` 列表。
- [ ] **注入：** 同一份请求体，不送 `MCP-Protocol-Version`。**期望：** 同样是 400 / `-32020`，而不是把连接默认当成 `2025-03-26` 之后回 200。同一份请求体改打 `server/discover`。**期望：** 不是 `-32601` `Method not found` 把「版本分错」伪装成「方法不存在」。
- [ ] **注入：** 请求头和请求体里的版本都是 `2026-07-28`。**期望：** 走新版，结果带这一版要求的字段（如 `resultType`）。请求头为 `2026-07-28`、请求体里的版本为 `2025-11-25`。**期望：** 400 / `-32020`（评论者说当前已经是这样，测试用来锁住，不要写成「这一头也坏了」）。同一份 2026 请求体走该 SDK 的 stdio。**期望：** 按请求体里的版本进新版，而不是一份握手版本上的成功结果。没有版本字段、也没有请求头的旧流量，仍可按规范里的 MAY 当成 `2025-03-26`；这条例外不能用到已经带 2026 版本字段的请求上。

## 6. 小结：200 回来的旧目录，不代表 2026 已经生效

请求头和请求体各写一个版本时，该听的是请求体里的版本字段。Python 的 Streamable HTTP 如果只在入口看 `MCP-Protocol-Version`，就会把已经声明 `2026-07-28` 的请求送进旧版路径，以 200 回旧结构，或把 `server/discover` 说成方法不存在。正确的做法是先按请求体里的版本定路径，再用已经写好的核对：不一致就回 `400` / `-32020`，不要把一份旧目录当成发布通过。这不是 `tools/list` 的分页问题，也不是已经走在 `2026-07-28` 上时、结果缺 `resultType` 被指去 `InputRequiredResult` 的那个问题。请求还没走进那个版本，那些规则没有机会执行。

### 参考

- [2026-07-28 Streamable HTTP：Protocol Version Header（协议版本请求头）](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/862397cec702e8f828713071da501cf56158e8fc/docs/specification/2026-07-28/basic/transports/streamable-http.mdx)（spec 提交 `862397ce`）。每个 POST 都必须带 `MCP-Protocol-Version`（MUST），而且必须等于请求体里的协议版本；不一致则必须回 `400` 和 `HeaderMismatch`。先前钉过的 [`d4b31723` 同路径](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/streamable-http.mdx) 仍有同一句必须。省略请求头可以当成 `2025-03-26` 的 MAY，不覆盖已经带 2026 版本字段的请求。
- [python-sdk `streamable_http_manager.py`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/server/streamable_http_manager.py)（main `77001c96`）：`TODO(L49)` 只按请求头分流。握手版本集合见 [version.py](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/version.py)；请求头缺失时的默认版本见 [_types.py](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/_types.py)。
- [python-sdk `inbound.py`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/shared/inbound.py)：`classify_inbound_request` 已经会返回 `-32020` 并映射成 HTTP 400，但请求要先进入新版入口。[`HEADER_MISMATCH = -32020`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/jsonrpc.py)。
- [python-sdk `runner.py`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/server/runner.py)：stdio 的 `serve_dual_era_loop` / `_has_modern_envelope` 按请求体定版本。
- [typescript-sdk `createMcpHandler.ts`](https://github.com/modelcontextprotocol/typescript-sdk/blob/5ee54ee30ddc00a914a3d981880f87fdce0e6246/packages/server/src/server/createMcpHandler.ts)（main `5ee54ee3`）与 [inboundClassification.ts](https://github.com/modelcontextprotocol/typescript-sdk/blob/5ee54ee30ddc00a914a3d981880f87fdce0e6246/packages/core-internal/src/shared/inboundClassification.ts)：先按请求体定版本，不一致走 `header-body-version-mismatch`，剥掉请求头不得改版本。
- [Python #3863](https://github.com/modelcontextprotocol/python-sdk/issues/3863) 仍开着。作者的三行 HTTP 打印，以及评论里的 `-32601` 和 FastMCP 4.1.7，都是报告者或评论者的说法，本文没有重跑。[PR #3868](https://github.com/modelcontextprotocol/python-sdk/pull/3868) 与 [PR #3873](https://github.com/modelcontextprotocol/python-sdk/pull/3873) 关闭未合，`merged_at` 为空。标签 `v2.3.0` 指向的提交是 `2118f14f8a19bc158d8a1cf90af58d85d187f849`，不等于 main `77001c96`。
