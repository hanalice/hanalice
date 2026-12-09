---
title: 确认框还没弹：带 outputSchema 的工具，input_required 被当成缺了 structuredContent
date: 2026-12-08
tags: Agent, MCP, Tool-Result, OutputSchema, Input-Required
description: 工具带了 outputSchema，服务器先回确认用的 input_required，客户端却按完成结果检查 structuredContent 并抛 -32600，确认框出不来。中间结果不要跑这道门。MCP/Host Tool-Result Fidelity 系列第 3 篇。
---

## 0. 30 秒速览（问题卡）

### 卡片 1：有 outputSchema 时，确认请求被当缺字段扔掉

- **撞坑场景**：工具带 `outputSchema`，人工模式先拉工具列表再允许中间结果的 `callTool`，服务器回确认结果，客户端抛 `-32600`，确认框出不来。
- **反直觉根因**：不是确认没做，而是交结果前先跑完成结果规则：有 schema 就必须有 `structuredContent`，且不看 `resultType`。
- **结构性铁律**：`input_required` 是未完成中间结果，不能跑完成结果的 outputSchema 门；先交回确认请求。
- **是否值得深读**：Host 开人工确认或看到缺字段报错时看 §1A、§2、§3.2、§4；否则记住铁律即可。

### 卡片 2：别靠删掉 outputSchema 或关掉校验来绕过

- **撞坑场景**：同一工具去掉 `outputSchema` 后确认能出来，值班就准备删 schema，或关掉客户端校验。
- **反直觉根因**：无 schema 时本来不进这道门；问题在校验顺序。完成结果仍要校验，`-32602` 路径还在。
- **结构性铁律**：只对完成结果做 outputSchema 校验；`isError` 豁免不等于 `input_required` 豁免。冷缓存会跳过这道门，不能当成「有 schema 必抛」。
- **是否值得深读**：要区分本篇与 isError 被 schema 换掉时看 §1B、§3.1、§3.3、§5；否则记住铁律即可。

---

工具声明了 `outputSchema`，服务器已经按 `2026-07-28` 回了 `resultType: "input_required"` 和确认用的 `inputRequests`，这一包本来就没有 `structuredContent`。人工模式（`inputRequired.autoFulfill: false`，且 `callTool` 带了 `allowInputRequired: true`）下，TypeScript 客户端的 `callTool` 在把结果交给调用方之前，先用「有 outputSchema 就必须有 `structuredContent`，除非 `isError`」这条**完成结果**规则卡它，抛出 `ProtocolError` / `InvalidRequest`（`-32600`），文案是 `Tool <name> has an output schema but did not return structured content`。调用方读不到 `inputRequests`，确认框出不来。同一工具不声明 `outputSchema` 时，人工模式能拿到 `input_required`。默认自动履行不会在第一轮对调用方抛这句：客户端自己答完再交回完成结果。

结论先行：**完成结果的 outputSchema 门不能跑在 `input_required` 上。** 这是 MCP/Host Tool-Result Fidelity 系列第 3 篇。第 1 篇 [静默截断](posts/silent_tool_result_truncation.md) 裁的是已经返回的载荷长度；第 2 篇 [outputSchema 把 isError 换成 -32602](posts/mcp_output_schema_validation_swallows_tool_errors.md) 是工具已报错、校验层换了语义。本篇服务器已经回了合法的 `input_required`，断在 TS `callTool` 的完成结果门：调用方一个确认块都没拿到。这不是 [input_required 传输层把独立 server 请求换成带内确认](posts/mcp_input_required_replaces_server_request.md)，也不是 [请求头把会话分进错误协议版本](posts/mcp_protocol_version_header_selects_era.md)。

## 1. 问题现象：确认结果先被 -32600 吃掉

### A. 有 outputSchema 的人工模式：第一轮就抛 -32600

公开主证据：[typescript-sdk#3216](https://github.com/modelcontextprotocol/typescript-sdk/issues/3216)（open，写稿时仍 open）。作者在 `@modelcontextprotocol/client` 2.4.0、stdio、协议钉在 `2026-07-28` 上跑删除确认工具 `delete_item`：工具声明了 `outputSchema`（`id: number`），客户端设成人工履行，先 `listTools()`，再 `callTool(..., { allowInputRequired: true })`。服务器第一轮回的是：

```json
{
  "resultType": "input_required",
  "inputRequests": {
    "confirmation": {
      "method": "elicitation/create",
      "params": {
        "message": "Delete item 7?",
        "requestedSchema": { "type": "object", "properties": {} },
        "mode": "form"
      }
    }
  }
}
```

这一包没有 `structuredContent`，也没有 `isError`。作者打印的结果是：`RESULT (a): threw ProtocolError code=-32600: Tool delete_item has an output schema but did not return structured content`。这是 issue 作者的执行记录，**本轮没有重跑该脚本**；本轮只核对了源码里同一句文案的抛出点（见 §2）。

值班侧常见误判：「工具没实现确认」「schema 写错了」「把 outputSchema 删掉再说」。真正丢的是第一轮的 `inputRequests`：确认 UI 根本没机会画出来。

### B. 对照：无 schema 能拿到确认；有 schema 的自动模式交回完成结果

仍是 #3216 作者的对照，不是本轮复跑：

| 路径 | 作者报告的第一轮可见结果 |
| --- | --- |
| 有 `outputSchema` + 人工模式 | 抛 `-32600`，读不到 `input_required` |
| 无 `outputSchema` + 人工模式 | 第一轮就是 `input_required`；带上 `inputResponses` 再调一次才完成 |
| 有 `outputSchema` + 默认自动履行 | 调用方看到的是带 `structuredContent` 的**完成**结果；中间确认在客户端内部答完，**不要**写成第一轮也对调用方抛 `-32600` |

同一仓库还有第二份开放报告：[typescript-sdk#3249](https://github.com/modelcontextprotocol/typescript-sdk/issues/3249)（open，未标 duplicate），同样指向「有 outputSchema 时中间结果过不了完成结果门」。

### C. 冷缓存会跳过这道门——不能写成「有 schema 就必抛」

`callTool` 不会自己 `listTools()`。工具列表缓存是冷的、或调用方没先拉目录时，本地没有编译好的 validator，源码注释写明会跳过 outputSchema 校验。#3216 的复现脚本先 `listTools()`，所以门是开着的。生产 Host 几乎都会先拉目录；测试客户端常跳过——两边表现不一致，容易让人以为「偶发」。

## 2. 根因：完成结果规则压在中间结果上

根因不是「确认协议没做」，也不是「outputSchema 不该声明」，而是把两套结果形状叠进了同一句口语「工具结果已经校验过了」：

| 层 | 实际保证 | 不保证什么 | 本篇误判 |
| --- | --- | --- | --- |
| (1) 结果形状 | 规范允许服务器用 `InputRequiredResult` 表示**还没完成** | 中间结果也必须带完成结果的 `structuredContent` | 「有 outputSchema 就不能缺 structuredContent」盖过 `resultType` |
| (2) 客户端门 | 有 validator 时检查「缺 structuredContent 且非 isError」 | 这段会先读 `resultType` | 源码不读 `resultType`，直接 `-32600` |
| (3) 错误码 | `-32600` = 请求/结果形状不合客户端预期；`-32602` = 完成结果不符合 schema | 两种码可以互相替代 | 把本篇当成 isError 被换成 `-32602` 那篇 |

规范把两件事分在不同节里。spec main `2bbace55` 的 `docs/specification/2026-07-28/server/tools.mdx`：**Input Required Tool Results** 写明服务器 **MAY** 用 `InputRequiredResult` 表示还需要额外输入才能完成；**Output Schema** 写的是：若提供了 output schema，服务器 **MUST** 提供符合 schema 的结构化**结果**，客户端 **SHOULD** 校验。中间这包没有 `structuredContent`，不是那一节说的完成结果。规范没有另写一句「客户端必须跳过校验」——边界来自这两种结果形状，而不是再开一个开关。

TypeScript 客户端把「完成结果才该跑的门」放在了所有 `callTool` 返回之前。写稿时再核的 main tip `bb3111ff469c167e4ca1c770e9699714ce2dd6c1`（以及 tag `v2.4.0` / `951fe560`）里，`packages/client/src/client/client.ts` 在 validator 存在时：

```ts
// 示意：当前门不看 resultType（main tip bb3111ff / v2.4.0 同形）
if (result.structuredContent === undefined && !result.isError) {
  throw new ProtocolError(
    ProtocolErrorCode.InvalidRequest,
    `Tool ${params.name} has an output schema but did not return structured content`
  );
}
```

`enums.ts` 里 `InvalidRequest = -32600`，`InvalidParams = -32602`。`isError: true` 已经豁免，所以这**不是**「工具错误被校验吃掉」——那是第 2 篇。丢掉的是没有 `isError`、也还没有 `structuredContent` 的 `input_required`。

修复形状已经有人提了，但**还没合进发布**：[PR #3217](https://github.com/modelcontextprotocol/typescript-sdk/pull/3217)（open，`merged_at=null`）提议在 validator 前加 `!isInputRequiredResult(result)`，完成结果的重试仍校验。不要写成「2.4.0 已修」或「main 已合」——最新发布就是 2.4.0，main tip 上这道门仍在。本轮未核 Python 客户端，也不写「所有 SDK / 所有传输」。

```mermaid
flowchart LR
  S[服务器回 input_required] --> C{callTool 有 outputSchema 缓存?}
  C -->|否 冷缓存| OK[原样交回调用方]
  C -->|是| G{structuredContent 有吗?}
  G -->|无 且非 isError| E[-32600 确认框出不来]
  G -->|有| V[再按 schema 校验完成结果]
```

## 3. 机制与解法要点

### 3.1 只对完成结果跑 outputSchema

门控顺序应是：先认 `resultType`（或等价的结果形状），`input_required` 原样交回；只有完成结果才检查「有 schema → 必须有 `structuredContent`」以及 schema 是否匹配。匹配失败仍走 `-32602`——那是完成结果路径，不要为了放行中间结果把完成结果校验整段拿掉。

### 3.2 人工模式要把 `inputRequests` 交出来

Host 若把客户端设成 `autoFulfill: false`，就必须在 `callTool` 上带 `allowInputRequired: true`，并且**接得住**第一轮的 `input_required`。确认 UI 画在这一层：读 `inputRequests`，收齐答案后，用新的 `tools/call` 带上 `inputResponses` 和原样 `requestState` 再请求。服务器第一轮已经合法时，客户端不应先用完成结果规则把它扔掉。

### 3.3 自动履行 ≠ 修了这道门；`isError` 豁免 ≠ `input_required` 豁免

默认自动履行时，客户端在内部答完确认，调用方看到的是完成结果——所以 #3216 的自动模式路径不会以第一轮 `-32600` 的形式出现在调用方眼里。那只能说明中间结果没离开客户端，**不能**当成「有 schema 时中间结果已经合法通过了完成结果门」。同样：`isError` 豁免只覆盖工具已报错的完成结果；`input_required` 既不是错误，也还没完成，需要单独跳过这道门。

### 3.4 冷缓存与测试陷阱

没有先 `listTools()` 时，本地没有 validator，门不会开。单测若跳过拉目录，会绿；生产 Host 先拉目录，会炸。验收时要显式覆盖「暖缓存 + 人工模式 + 有 outputSchema」这一格，而不是只跑冷缓存或只跑自动履行。

## 4. 同一业务链：DEL-190 删除确认

同一条删除确认工单 `DEL-190`：工具 `delete_item` 声明 `outputSchema: { id: number }`，执行前要值班点确认。下面是设计示例，用来回扣 §3，不是线上复盘。

### BAD：人工模式 + 有 schema，确认框出不来

Host 把客户端设成人工履行，先 `listTools()` 再 `callTool("delete_item", …, { allowInputRequired: true })`。服务器回了确认用的 `input_required`。当前 TS `callTool` 在交结果前跑完成结果门，抛 `-32600`。界面没有确认框，值班以为工具坏了，或准备把 `outputSchema` 删掉（回扣 §1A、§3.2）。

```python
# BAD：有 validator 时不看 resultType（控制流示意，不是 SDK 源码）
def call_tool_bad(result, *, output_schema, cached):
    validator = output_schema if cached and output_schema is not None else None
    if validator is not None:
        if result.get("structuredContent") is None and not result.get("isError"):
            raise ProtocolError(-32600, "… did not return structured content")
    return result
```

同一次发布里的对照工具 `delete_item_no_schema` 能把 `inputRequests` 交出来——更容易让人误判「问题在 schema 本身」。

### GOOD：第一轮交回确认；完成结果仍校验

`DEL-190` 的第一轮把 `input_required` 交给 Host；值班接受后，下一次 `tools/call` 带 `inputResponses` 与原样 `requestState`；完成结果才过 outputSchema。完成结果缺字段或类型不对，仍应是 `-32602`，不要为了修中间结果把门拆掉（回扣 §3.1、§3.3）。

```python
# GOOD：input_required 跳过完成结果门；完成结果仍校验
# 独立控制流模型，不是 SDK 集成。完整 16 项测试见同目录 sidecar。

def call_tool_good(result, *, output_schema, cached):
    validator = output_schema if cached and output_schema is not None else None
    if validator is not None and result.get("resultType") != "input_required":
        if result.get("structuredContent") is None and not result.get("isError"):
            raise ProtocolError(-32600, "… did not return structured content")
        if result.get("structuredContent") is not None and not result.get("isError"):
            validate_complete(result, validator)  # 失败 → -32602
    return result
```

未合的 [#3217](https://github.com/modelcontextprotocol/typescript-sdk/pull/3217) 就是这个形状：`if (validator && !isInputRequiredResult(result))`。写稿时它仍 open、未合入发布；Host 在客户端修好之前，需要自己识别这句 `-32600` 文案，或暂时避开「暖缓存 + 人工模式 + 有 schema」组合，而不是删掉业务上该有的 `outputSchema`。

## 5. 发版清单

写稿时对 typescript-sdk main tip `bb3111ff` / tag `v2.4.0` 与规范 `2bbace55` 的独立控制流模型：**16/16 通过**（见 `/workspace/draft-out/output_schema_input_required_model_tests.py`）。下列是可注入失败点，不是「本机已接 SDK 跑通」：

- [ ] **注入：** `@modelcontextprotocol/client` 2.4.0（或写稿时再核的 main），协议 `2026-07-28`，先 `listTools()`，工具有 `outputSchema`，`autoFulfill: false`，`callTool` 带 `allowInputRequired: true`，服务器第一轮只回 `resultType: "input_required"` → **期望：** 调用方拿到这包结果（含 `inputRequests`），而不是 `-32600` / `has an output schema but did not return structured content`
- [ ] **注入：** 同一服务器、同一参数，工具不声明 `outputSchema` → **期望：** 人工模式第一轮就是 `input_required`
- [ ] **注入：** 默认 `autoFulfill` 且客户端有 elicitation handler → **期望：** 调用方看到的是完成结果，不是第一轮就对调用方抛 `-32600`
- [ ] **注入：** 完成结果的 `structuredContent` 不符合 `outputSchema` → **期望：** 仍是 `-32602`；不要为了放行 `input_required` 把完成结果校验拿掉
- [ ] **注入：** 冷缓存、还没 `listTools()` 的调用 → **期望：** 按 SDK 注释跳过 outputSchema 门；不要写成「只要有 schema 就一定先抛 -32600」
- [ ] **回归锁：** `isError: true` 且无 `structuredContent` 时仍豁免本道门（本篇不改第 2 篇的错误语义）；本篇修复不得把 `isError` 完成结果重新送进成功 schema

## 6. 小结与参考

- **完成结果的 outputSchema 门不能跑在 `input_required` 上。** 中间结果先交回 `inputRequests`；完成结果再校验 `structuredContent`。
- **`-32600`（缺 structuredContent）≠ `-32602`（schema 不匹配 / isError 被换）。** 本篇是前者；第 2 篇是后者。
- **无 schema 能确认、有 schema 不能确认**，说明断在客户端门控顺序，不说明业务不该声明 schema。
- **#3217 未合；2.4.0 未修。** 不要把未合 PR 写成已发布行为。本轮证据停在 TS 客户端与规范分节；未宣称 Python / HTTP 全覆盖。

系列位置：MCP/Host Tool-Result Fidelity #3。上篇是 [outputSchema 把 isError 换成协议错误](posts/mcp_output_schema_validation_swallows_tool_errors.md)；相邻传输篇是 [input_required 替换独立 server 请求](posts/mcp_input_required_replaces_server_request.md)。下一坑仍以 backlog `ready` 为准，不在本篇预写。

### 参考

- [typescript-sdk#3216](https://github.com/modelcontextprotocol/typescript-sdk/issues/3216) — 主证据（issue，open）；作者在 client 2.4.0 上的三路对照与 `-32600` 文案。本轮未重跑脚本
- [typescript-sdk#3217](https://github.com/modelcontextprotocol/typescript-sdk/pull/3217) — 修复 PR（open，`merged_at=null`）；未合，勿写成已发布
- [typescript-sdk#3249](https://github.com/modelcontextprotocol/typescript-sdk/issues/3249) — 第二份开放报告（open）
- [client.ts @ bb3111ff](https://github.com/modelcontextprotocol/typescript-sdk/blob/bb3111ff469c167e4ca1c770e9699714ce2dd6c1/packages/client/src/client/client.ts) — 写稿时 main tip；完成结果门不看 `resultType`
- [client.ts @ 951fe560 (v2.4.0)](https://github.com/modelcontextprotocol/typescript-sdk/blob/951fe5603a7ec0b2dcb6a0b95d92cd86f93ad9e5/packages/client/src/client/client.ts) — 发布标签上同一道门
- [enums.ts](https://github.com/modelcontextprotocol/typescript-sdk/blob/bb3111ff469c167e4ca1c770e9699714ce2dd6c1/packages/core-internal/src/types/enums.ts) — `InvalidRequest = -32600`，`InvalidParams = -32602`
- [tools.mdx @ 2bbace55](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/2bbace557bbf2cb5d03d6f9b48905415cd7607b0/docs/specification/2026-07-28/server/tools.mdx) — Input Required Tool Results 与 Output Schema 分节
