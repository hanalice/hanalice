# Agent / MCP / Host 工程踩坑速查表

> 把 [`posts/`](../posts) 中 2026-09 起的深度技术长文（共 30 篇）按主题压成「症状 → 一句话铁律」字典。平时无需通读长文，遇到对应症状再点链接查阅原文。  
> 写作与维护规范见 [`docs/skills/agent_blog_writing.md`](./skills/agent_blog_writing.md)。

---

## 一、会话状态与工具调用完整性（5 篇）

| 文章 | 踩坑症状 | 一句话核心铁律 |
| :--- | :--- | :--- |
| [配对不变量](../posts/orphan_tool_call_session_wedge.md) | 中断/切错历史后，整个会话永久 400 | `tool_use` 与 `tool_result` 必须在**写入侧**闭合配对，并在发送前做双向校验 |
| [Compaction 丢约束](../posts/compaction_drops_pinned_instructions.md) | 摘要压缩后，Agent 忘了「先给计划」等规则 | 规则原文重注入、门控交给状态机、进度账本由 harness 写，**别全交给摘要** |
| [流式调用键坍缩](../posts/streaming_tool_call_index_collision.md) | 并行流式 tool call 被拼成坏 JSON，下轮才爆 | 流式组装不能只靠 `index` 唯一定位，坏 call 必须在**入历史前**拦住 |
| [跨 Provider ID 改写](../posts/tool_call_id_rewrite_cross_provider.md) | 切模型重放历史时 400 或静默 `stop` | 翻译层改写 tool call id 必须**按目标、确定性、单射**，且 call/result 同源改写 |
| [审批跨 Run 串联](../posts/tool_approval_cross_run_transfer.md) | 上次点过同意，新一次 Run 没问就直接执行 | 审批记录必须绑定 **run 谱系**，不能只按 `call_id` 当跨 run 通行证 |

---

## 二、MCP 协议、发现与运行时边界（13 篇）

| 文章 | 踩坑症状 | 一句话核心铁律 |
| :--- | :--- | :--- |
| [合法但错误的调用](../posts/mcp_tool_design_valid_but_wrong.md) | 参数过 schema 校验，但业务语义全错 | 消除工具定义混淆/膨胀，严格区分协议错误与业务 `isError` |
| [Host 渐进发现](../posts/mcp_progressive_disclosure.md) | 工具有但「搜不到」，模型误判无此能力 | 走 `Catalog → Inspect → Execute` 链路，收到 `list_changed` 后强制刷新 |
| [分页游标未拉完](../posts/mcp_list_pagination_cursor_not_drained.md) | `list` 成功但后页工具从未注册 | 只有响应省略 `nextCursor` 才算结束，空串继续拉、超限 fail-loud，不发布半份目录 |
| [静默截断](../posts/silent_tool_result_truncation.md) | Trace 全绿但答案错，因结果被悄悄裁了半截 | 不能「静默丢溢出继续跑」，超限必须 spill/分页并给模型明确截断 marker |
| [Server 实例复用串台](../posts/mcp_server_instance_reuse_cross_client_leak.md) | 多客户端共用 `McpServer`，响应/通知发错人 | 强制**每连接一个独立实例**并加 fail-fast 守卫 |
| [响应流键碰撞](../posts/mcp_request_stream_id_key_collision.md) | `str(id)` 合并整数/字符串与 GET 哨兵致响应错投 | 流键必须保留类型、隔离命名空间、拒绝重复注册并按所有者清理 |
| [取消未透传](../posts/mcp_cancellation_not_propagated.md) | 客户端超时了，服务端工具还在跑，迟到取消还断连 | 放弃即发 `notifications/cancelled`，收到取消后不再回包，保证单一终态 |
| [outputSchema 吞错](../posts/mcp_output_schema_validation_swallows_tool_errors.md) | 工具返回 `isError:true`，模型却只看到 `-32602` | 先按结果类型门控，**错误分支不走成功 `outputSchema` 校验**，保留纠错信息 |
| [进度与结果同包断连](../posts/mcp_progress_same_chunk_unknown_token.md) | 进度通知排到 result 后，触发未知 token 断连 | 线上包序 ≠ 派发序，不要把终端 progress 当完成闸门，Host 对未知 token 只打 debug 不断连 |
| [list_changed 回调死锁](../posts/mcp_list_changed_reload_blocks_receive_loop.md) | 通知 handler 里 `await list_tools` 把在途调用卡死 | 通知 handler 只调度后台刷新，不在 receive 回调里同步等，下一 turn 前再汇合 |
| [Streamable HTTP 404 卡死](../posts/mcp_streamable_http_404_session_stuck.md) | 服务端重启后客户端死扛旧 session id 一直 404 | 带会话 404 触发无 session id 重初始化，但工具调用须按安全性有界重放 |
| [202 Accepted 丢回答](../posts/mcp_input_required_replaces_server_request.md) | 新版规范下 server 发独立请求被 202 丢弃挂死 | 改用 `InputRequiredResult` 返回，并拒绝缺 `resultType` 的跨版本结果 |
| [Header 错选协议代际](../posts/mcp_protocol_version_header_selects_era.md) | body 已是 2026 envelope，header 为旧代际或缺失时被送进 legacy 回 200 或 `-32601` | 代际由 **body envelope** 决定，header 只做交叉校验；不一致或 2026 缺头必须回 400 / `-32020`，绝不降级成 200 |

---

## 三、安全、权限与记忆治理（6 篇）

| 文章 | 踩坑症状 | 一句话核心铁律 |
| :--- | :--- | :--- |
| [跨会话记忆投毒](../posts/agent_memory_poisoning.md) | 当天正常，隔天新会话被静默篡改行为 | **写时门控 + 信任不自抬**，长期记忆绝不拼进 `system` 指令槽 |
| [OAuth 受众绑定](../posts/mcp_auth_identity_not_intent.md) | OAuth 绿了，但 token 可跨 MCP/跨应用重放 | 按 RFC 8707 严格校验 `resource → aud` 绑定，禁止 token passthrough |
| [Consent 混淆代理](../posts/mcp_consent_binding_confused_deputy.md) | 受害者点了同意，token 却落到攻击者 client | OAuth Proxy 必须把 **consent 与浏览器会话强绑定**，不能只验 `state+code` |
| [旋转 Refresh Token 竞态](../posts/mcp_oauth_rotating_refresh_token_race.md) | 多请求同时 401 并发刷新，触发重放检测致授权全废 | 按凭证单飞（single-flight）刷新、持久化新版本后放行，`invalid_grant` 禁止重发旧令牌 |
| [工具策略装配顺序洞](../posts/host_tool_policy_merge_after_filter.md) | 策略「滤完了」，但 MCP/LSP 在过滤后才拼进来 | 在所有工具来源合并完毕后，做统一的 **final effective policy pass** |
| [子代理权限信封](../posts/subagent_delegation_envelope.md) | 父会话只读，派出的子代理却能写文件/无限嵌套 | 委派时落盘 Delegation Envelope：子权限 = `declared ∩ 父天花板`，且传递深度预算 |

---

## 四、可靠性、重试与多智能体编排（4 篇）

| 文章 | 踩坑症状 | 一句话核心铁律 |
| :--- | :--- | :--- |
| [写操作幂等](../posts/agent_write_idempotency.md) | 超时后 Host 一重试就双写/重复扣款 | `idempotentHint` 不是幂等实现，写路径必须有真实的 **idempotency key** 与错误码分支 |
| [Durable Execution](../posts/durable_agent_execution.md) | 有 checkpoint 能 resume，但宕机丢门控或重复副作用 | 拆清图快照、事件回放、工具幂等三层，HITL 等待不能只放内存 |
| [多 Agent 转交死循环](../posts/multi_agent_closed_loop_handoff.md) | 每次转交都成功，但全局成环烧光 token | 不靠提示词，靠**可判定终止谓词 + handoff 账本 + 独立转交预算** |
| [分层重试放大](../posts/layered_retry_amplification.md) | 一个 429 触发 Agent × SDK 乘积级请求风暴 | 每条调用链**只留唯一 retry owner**，共享预算并区分 WAIT/CAP/STOP |

---

## 五、评估与轨迹排障（2 篇）

| 文章 | 踩坑症状 | 一句话核心铁律 |
| :--- | :--- | :--- |
| [轨迹评估假绿](../posts/trajectory_eval_false_green.md) | 最终答对了，但过程乱调工具/空转/成本爆炸 | 不能只评 outcome，必须补**轨迹级指标**（工具正确率、步数预算、副作用检查） |
| [长程错误归因](../posts/long_horizon_decisive_error.md) | 长链条失败时，修了第一个报错仍救不了终局 | 第一个错 ≠ 决定性错误，用**反事实可修复性与 Point-of-Commitment** 定位根因步 |
