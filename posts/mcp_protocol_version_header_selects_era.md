---
title: "`MCP-Protocol-Version` 把 2026 请求判成旧代际：header 和 body 各写一个版本，HTTP 只看了 header"
date: 2026-11-30
tags: Agent, MCP, Protocol, Streamable-HTTP, Protocol-Version
description: "header 为旧代际或缺失时，Python HTTP 把已带 2026 envelope 的请求送进 legacy 并回 200。代际应由 body 决定，header 只做交叉校验，不一致要 400。MCP Protocol Revision Boundaries 系列第 2 篇。"
---

## 0. 30 秒速览（问题卡）

### 卡片 1：header 为旧代际，Python HTTP 把 2026 请求送进 legacy

- **撞坑场景**：body 已带 2026 envelope，但版本头仍是 `2025-11-25`，Python HTTP 对 `tools/list` 回 200 旧形状（缺 `resultType`）。
- **反直觉根因**：不是没写校验，而是入口在进梯子前只按 header 分流，直接绕过了已有的 `-32020` 拒绝路径。
- **结构性铁律**：代际由 body envelope 决定，header 只做交叉校验；不一致必须回 400 / `-32020`，绝不降级成 200。
- **是否值得深读**：排查 2026 请求回旧结构或对比 Python 与 TS 分流时看 §1A/C、§2、§3.1、§4；否则记住铁律即可。

### 卡片 2：漏发或剥掉 header，2026 请求被按 `2025-03-26` 播种

- **撞坑场景**：2026 body 缺 `MCP-Protocol-Version`，`tools/list` 回 200 旧目录，`server/discover` 误报 `-32601`。
- **反直觉根因**：规范允许省略头当 `2025-03-26` 只针对旧客户端，Python stateless 却对 2026 envelope 照样播种旧版。
- **结构性铁律**：剥掉头不得改写代际；带 2026 envelope 且缺头必须回 400 / `-32020`，不得回 200 或 `-32601`。
- **是否值得深读**：过代理/网关或遇 `server/discover` 误报 `-32601` 时看 §1B、§2、§3.2–§3.3、§5；否则记住铁律即可。

---

body 已经带上 `2026-07-28` 的 envelope，代际其实写在请求体里。Python 的 Streamable HTTP 入口却只读 `MCP-Protocol-Version`：header 落在 handshake 代际，或整段缺失，请求就被送进 legacy。`tools/list` 仍以 HTTP 200 回来，但结果是 2025 形状，没有本版的 `resultType`；同一 body 上的 `server/discover` 会在 legacy 路径上变成 JSON-RPC `-32601`。规范要求 header 与 body 不一致时回 `400 Bad Request` 和 `HeaderMismatch`（`-32020`）。代际应由 body envelope 决定，header 只做交叉校验，不能当开关。

这是 MCP Protocol Revision Boundaries 系列第 2 篇。第 1 篇 [202 Accepted 把回答丢掉了](posts/mcp_input_required_replaces_server_request.md) 从双方已经协商到 `2026-07-28` 写起；本文停在分流之前：header 一旧或一缺，那套 2026 规则没有机会执行。这也不是 [一次 list 没把游标排空](posts/mcp_list_pagination_cursor_not_drained.md)，不是 [Session ID 的 404](posts/mcp_streamable_http_404_session_stuck.md)，更不是请求 id 串台、outputSchema 吞掉 `isError`，或 OAuth 旋转。

## 1. 问题现象：同一份 2026 body，header 一旧就按旧代际成功返回

### A. `tools/list` 拿到 200，目录却没有本版形状

[Python SDK #3863](https://github.com/modelcontextprotocol/python-sdk/issues/3863) 仍 open，标签是 `bug` / `v2` / `spec-2026-07-28`。作者对同一条已带 `2026-07-28` envelope 的 `tools/list`，只改 `MCP-Protocol-Version` 打了三枪，环境写的是 mcp 2.3.0 与 main `77001c96`。作者打印的前缀是：header 为 `2026-07-28` 时 HTTP 200，结果里有 `resultType":"complete"`；header 为 `2025-11-25` 或 `None` 时也是 HTTP 200，结果从 `{"tools":[` 起，打印片段里没有 `resultType`。这三行打印是报告者陈述，本轮未重跑该脚本，只核对了分流代码与常量。不要把发行标签 `v2.3.0` 写成就是 `77001c96`：本轮核到的 `v2.3.0` 是轻量 tag，对象 SHA 为 `2118f14f8a19bc158d8a1cf90af58d85d187f849`。

值班侧很容易把这份 200 当成「目录拉成功了」。问题不在 list 有没有下一页，而在这次回答根本走了另一个协议代际。

### B. 同一分流把 `server/discover` 说成方法不存在

同一 issue 里 [andrevegas 在 2026-11-17 的评论](https://github.com/modelcontextprotocol/python-sdk/issues/3863#issuecomment-6961087849)（未被 minimized）称：在 FastMCP 4.1.7、`http_app(stateless_http=True)`、mcp 2.3.0 上，header 为 `2025-11-25`、body 已是 2026 envelope 时，`server/discover` 回 HTTP 200，body 是 `{"error":{"code":-32601,"message":"Method not found","data":"server/discover"}}`。FastMCP 版本与这条 `-32601` 是评论者陈述，本轮未重跑。源码能解释的是：handshake 代际的 header 不会进入 modern 入口，legacy 路径上没有 `server/discover` 这种现代方法。

这不像「方法没实现」或「客户端还停在旧协议」，也不该再把版本降一档。先分错代际，才会把发现请求伪装成方法不存在。

### C. 反向已经会拒绝，正向却仍会放行

同一条评论称：header 已是 `2026-07-28`、envelope 仍是 `2025-11-25` 时，当前实现已经回 400 / `-32020`。这一点与分流代码一致——`2026-07-28` 不在 handshake 集合里，请求会先进入 modern，再由已有的 `classify_inbound_request` 做 header 与 envelope 的交叉校验——但本轮没有重跑这条 HTTP。要锁住的是：反向已经拒绝，不能说明正向（header 旧、body 新）也是安全的。

## 2. 根因分析：代际写在 body 里，HTTP 却在进梯子之前只看了 header

[2026-07-28 Streamable HTTP 规范](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/862397cec702e8f828713071da501cf56158e8fc/docs/specification/2026-07-28/basic/transports/streamable-http.mdx)（本轮读到的 spec 提交 `862397ce`；同一 MUST 句在先前钉过的 [`d4b31723` 同路径](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/streamable-http.mdx) 仍在）写明：每个发到 MCP 端点的 POST **MUST** 带 `MCP-Protocol-Version`；header 的值 **MUST** 等于 body `_meta` 里的 `io.modelcontextprotocol/protocolVersion`；两者不一致时，server **MUST** 以 `400 Bad Request` 和 `HeaderMismatch` JSON-RPC 错误拒绝。对早于 `2025-06-18`、当时还没有这个 header 的客户端，server **MAY** 把「省略 header」当成协议版本 `2025-03-26`。这条例外覆盖的是没有该 header、也谈不上 2026 envelope 的旧客户端，并不覆盖 body 已经带 2026 envelope 的请求。

Python 在跑这项交叉校验之前，就已经用 header 做了代际分流。本轮核到的 python-sdk main 仍是 `77001c96`。[`StreamableHTTPSessionManager._handle_request`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/server/streamable_http_manager.py) 里有 `TODO(L49): header-only era-routing for now; body-primary classification is a follow-up.` 只有 `pv is not None and pv not in HANDSHAKE_PROTOCOL_VERSIONS` 才会进入 `handle_modern_request`。[`HANDSHAKE_PROTOCOL_VERSIONS`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/version.py) 是 `2024-11-05` / `2025-03-26` / `2025-06-18` / `2025-11-25`，不含 `2026-07-28`。header 缺失时，stateless 路径用 [`DEFAULT_NEGOTIATED_VERSION = "2025-03-26"`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/_types.py) 给连接播种。

同一仓库的 [`classify_inbound_request`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/shared/inbound.py) 在拿到 headers 时，header 缺失或与 envelope 不相等，就返回 `HEADER_MISMATCH`（[`jsonrpc.py` 中为 `-32020`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/jsonrpc.py)），消息原文是 `mcp-protocol-version header does not match the request envelope's protocol version`，`ERROR_CODE_HTTP_STATUS` 把它映射为 HTTP 400。但这条梯子只有先被送进 modern 入口才会跑。header 是 `2025-11-25` 或缺失时，请求根本不会走到这里。

同一份 JSON 在 stdio 上的路径不同。[`serve_dual_era_loop`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/server/runner.py) 用 `_has_modern_envelope` 看 body 的 `_meta` 是否带有保留键 `io.modelcontextprotocol/protocolVersion`（光有 `_meta`、只有 `progressToken` 不算），并且 opening 方法不是 `initialize`，就开 modern 连接。它不看 HTTP header。所以同一份 2026 envelope，在 stdio 上会开 modern，在这份 HTTP 入口上会开 legacy。

TypeScript 侧已经按 body 定代际。本轮核到的 typescript-sdk main 仍是 `5ee54ee3`。[`createMcpHandler`](https://github.com/modelcontextprotocol/typescript-sdk/blob/5ee54ee30ddc00a914a3d981880f87fdce0e6246/packages/server/src/server/createMcpHandler.ts) 调用 `classifyInboundRequest`，再按 `modern` / `legacy` / `reject` 分发。[`inboundClassification.ts`](https://github.com/modelcontextprotocol/typescript-sdk/blob/5ee54ee30ddc00a914a3d981880f87fdce0e6246/packages/core-internal/src/shared/inboundClassification.ts) 的注释写明这是 body-primary 的代际谓词，交叉校验「never upgrades or downgrades a body-derived classification」；缺 header 的存在性检查放在后续的 `validateStandardRequestHeaders`，原文是 “a proxy stripping the header must not change the era”。header 与 envelope 不一致时，走 `header-body-version-mismatch`，消息模板是 `the body envelope names protocol version ${claimedVersion} but the MCP-Protocol-Version header names ${headerVersion}`。缺 header 被拒绝，但代际不会被改写成 legacy。

不要把这件事写成「Python HTTP 已经修好了」。[#3863](https://github.com/modelcontextprotocol/python-sdk/issues/3863) 仍 open。[PR #3868](https://github.com/modelcontextprotocol/python-sdk/pull/3868) 与 [PR #3873](https://github.com/modelcontextprotocol/python-sdk/pull/3873) 都已关闭，`merged_at` 为空，打开后不久因 `missing-issue-link` 被关掉，不是已经合入 main 的修复。不要把 PR 作者自述的测试数字写成已在 main 上复现。本轮没有读 Rust SDK，下面的改法也不写成「所有 SDK」。

## 3. 机制 / 解法要点：先按 envelope 定代际，再用已有梯子拒绝不一致的 header

### 3.1 代际由 body 决定，header 只做交叉校验

请求进哪一个代际，应由 body `_meta` 里的 `io.modelcontextprotocol/protocolVersion` 决定。header 是对照，不是开关。Python 并不缺少拒绝能力：`classify_inbound_request` 已经会在 header 缺失或与 envelope 不一致时返回 `-32020` 并映射为 HTTP 400。缺的是在选择 legacy 分支之前，做一次与 stdio `_has_modern_envelope`、与 TypeScript `classifyInboundRequest` 相同的 body 判定。body 已是 2026 envelope 时，即使 header 写成 `2025-11-25` 或整段缺失，也应进入 modern，再由现有梯子拒绝，而不是以 HTTP 200 回一份 2025 形状的成功结果。

### 3.2 「省略 header 可当 2025-03-26」不能用到已经带 2026 envelope 的请求上

规范允许 server 把「省略 header」当成 `2025-03-26`，只为了兼容早于 `2025-06-18`、当时还没有这个头的客户端。当前 Python stateless 路径对任何缺失的 header 都用 `DEFAULT_NEGOTIATED_VERSION` 播种，包括 body 已经声明 `2026-07-28` 的请求。这会把本应被 400 拒绝的现代请求，变成一份播种在 `2025-03-26` 上的 legacy 成功响应。没有 envelope、也没有 header 的旧流量，仍可以按这条 MAY 处理；有 2026 envelope 的请求不行。

### 3.3 已有的 TypeScript 入口说明「改代际」不是唯一出路

`createMcpHandler` 对已分类请求走 `modern` / `legacy` / `reject`。代理剥掉 header，不应改变代际；不一致或缺失是拒绝，不是降级后的 200。Python HTTP 若先按 envelope 分流，再跑已经写好的梯子，就能落到同一份契约：header 与 envelope 都是 `2026-07-28` 时仍走 modern；只是 header 旧了或没了，得到 400 / `-32020`，而不是一份旧目录或 `-32601`。

## 4. 同一条发布门禁 REL-4410：错法 → 改法 → 失败点

发布门禁 REL-4410 约定：先 `tools/list` 确认窗口工具还在，再 `server/discover` 看缓存提示，然后才允许执行。下面的网关是设计示例；[#3863](https://github.com/modelcontextprotocol/python-sdk/issues/3863) 本身是直接 POST。这段代码是独立的控制流模型，不是 SDK，也不是 HTTP / FastMCP / stdio 集成测试。

### BAD：body 留在 2026，HTTP 只看 header，200 被当成发布通过

**BAD v1**：网关或客户端把 body 留在 `2026-07-28`，header 写成 `2025-11-25`。按 Python HTTP 当前的 header-only 分流，这份 `tools/list` 会以 200 回来，目录没有 `resultType`。值班把这份 2025 形状当成 2026 目录，门禁放行（回扣 §3.1；作者在 #3863 里的三行打印是报告者陈述，模型只锁分流结果）。

**BAD v2**：同一 body 把 header 整段拿掉。stateless 路径按 `2025-03-26` 播种，`server/discover` 在 legacy 上变成 `-32601`。值班以为 server 没实现发现，去关发现或再降一档协议（回扣 §3.1–§3.2；`-32601` 是评论者陈述，模型锁的是「handshake / 缺失的 header 不进 modern，现代方法会变成 method not found」）。

```text
# BAD v1 / v2：只按 header 选代际（对应 python-sdk 77001c96 的 TODO(L49) 分流）。
# 这是控制流示意，不是 SDK 源码。

if header is not None and header not in HANDSHAKE_PROTOCOL_VERSIONS:
    return classify_once_in_modern(body, header)  # 只有这时才会走到 -32020
seeded = header if header is not None else "2025-03-26"
return legacy_success(body, seeded)  # tools/list → 200 且无 resultType
                                  # server/discover → 200 / -32601
```

### GOOD：先按 envelope 定代际，不一致就 400，不发布一份旧目录

同一 body 在 TypeScript `createMcpHandler` 上，或在 Python 先按 envelope 分流再跑现有梯子时，应得到 400 / `-32020`，不把旧形状目录或「方法不存在」当成门禁通过。stdio 上同一份 JSON 已经按 envelope 开 modern。header 与 envelope 都是 `2026-07-28` 的对照请求仍走 modern，结果带本版字段。header 为 `2026-07-28`、envelope 为 `2025-11-25` 的反向请求，两种策略都应当是 400 / `-32020`（回扣 §3.1–§3.3）。

```python
# GOOD：代际由 body envelope 决定，header 只做交叉校验。
# 独立控制流模型，不是 SDK / HTTP 集成。完整 24 项测试见同目录 sidecar。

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

## 5. 发版前清单：注入旧 header、缺失 header，以及反向与 stdio 对照

- [ ] **注入：** 在与 python-sdk main `77001c96` 相同的分流前提下（以及发版时再核一次最新 main），向 stateless HTTP 发送 `tools/list`，body 带 `io.modelcontextprotocol/protocolVersion: 2026-07-28`，header 为 `2025-11-25`。**期望：** HTTP 400，JSON-RPC `-32020`，不回 200，结果里不出现一份被当成完整的、没有 `resultType` 的 2025 形状 `tools` 列表。
- [ ] **注入：** 同一 body，不送 `MCP-Protocol-Version`。**期望：** 同样 400 / `-32020`，而不是把连接播种成 `2025-03-26` 后回 200。同一 body 改打 `server/discover`。**期望：** 不是 `-32601` `Method not found` 把「代际分错」伪装成「方法不存在」。
- [ ] **注入：** header 与 envelope 都是 `2026-07-28`。**期望：** 走 modern，结果带本版要求的字段（如 `resultType`）。header 为 `2026-07-28`、envelope 为 `2025-11-25`。**期望：** 400 / `-32020`（评论者称当前已如此，测试用来锁住，不要写成「反向也坏」）。同一 2026 body 走该 SDK 的 stdio。**期望：** 按 envelope 进 modern，而不是一份 handshake 代际的成功结果。没有 envelope 也没有 header 的旧流量，仍可按规范 MAY 播种为 `2025-03-26`；这条例外不能用到已经带 2026 envelope 的请求上。

## 6. 小结：200 的旧形状目录，不是 2026 已经生效

header 和 body 各写一个版本时，该听的是 body 里的 envelope。Python Streamable HTTP 若只在入口看 `MCP-Protocol-Version`，就会把已经声明 `2026-07-28` 的请求送进 legacy，以 200 回旧形状，或把 `server/discover` 说成方法不存在。正确的切法是先按 envelope 定代际，再用已经写好的梯子做交叉校验：不一致就 `400` / `-32020`，不要发布一份旧目录。这不是 list 分页，也不是已经进入 2026 之后的 `InputRequiredResult` 判别符问题——请求还没走进那个代际。

### 参考

- [2026-07-28 Streamable HTTP：Protocol Version Header](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/862397cec702e8f828713071da501cf56158e8fc/docs/specification/2026-07-28/basic/transports/streamable-http.mdx)（spec 提交 `862397ce`）。每个 POST **MUST** 带 `MCP-Protocol-Version`，且 **MUST** 等于 body envelope；不一致则 **MUST** `400` + `HeaderMismatch`。先前钉过的 [`d4b31723` 同路径](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/d4b317231161ee96d3eefb2448bda4230c76f4c6/docs/specification/2026-07-28/basic/transports/streamable-http.mdx) 仍有同一 MUST 句。省略 header 可当 `2025-03-26` 的 MAY，不覆盖已带 2026 envelope 的请求。
- [python-sdk `streamable_http_manager.py`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/server/streamable_http_manager.py)（main `77001c96`）：`TODO(L49)` header-only 分流。握手版本集合见 [version.py](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/version.py)；缺失 header 的默认播种见 [_types.py](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/_types.py)。
- [python-sdk `inbound.py`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/shared/inbound.py)：`classify_inbound_request` 已会返回 `-32020` 并映射 HTTP 400，但要先进入 modern 入口。[`HEADER_MISMATCH = -32020`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp-types/mcp_types/jsonrpc.py)。
- [python-sdk `runner.py`](https://github.com/modelcontextprotocol/python-sdk/blob/77001c96f9507be0f4d009b83210a384a5e08bda/src/mcp/server/runner.py)：stdio `serve_dual_era_loop` / `_has_modern_envelope` 按 body 定代际。
- [typescript-sdk `createMcpHandler.ts`](https://github.com/modelcontextprotocol/typescript-sdk/blob/5ee54ee30ddc00a914a3d981880f87fdce0e6246/packages/server/src/server/createMcpHandler.ts)（main `5ee54ee3`）与 [inboundClassification.ts](https://github.com/modelcontextprotocol/typescript-sdk/blob/5ee54ee30ddc00a914a3d981880f87fdce0e6246/packages/core-internal/src/shared/inboundClassification.ts)：body-primary，不一致走 `header-body-version-mismatch`，剥掉 header 不得改变代际。
- [Python #3863](https://github.com/modelcontextprotocol/python-sdk/issues/3863) 仍 open。作者的三行 HTTP 打印，以及评论里的 `-32601` / FastMCP 4.1.7，都是报告者或评论者陈述，本轮未重跑。[PR #3868](https://github.com/modelcontextprotocol/python-sdk/pull/3868) 与 [PR #3873](https://github.com/modelcontextprotocol/python-sdk/pull/3873) 关闭未合，`merged_at` 为空。标签 `v2.3.0` 的对象 SHA 是 `2118f14f8a19bc158d8a1cf90af58d85d187f849`，不等于 main `77001c96`。
