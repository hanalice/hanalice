# Agent / MCP / Host 工程踩坑速查表

[← 返回仓库主页](../README.md) · [全部长文](../posts) · [标签索引](../tags) · [在线博客](https://hanalice.github.io/hanalice/) · [Discussions 讨论区](https://github.com/hanalice/hanalice/discussions)

> 把 [`posts/`](../posts) 中 2026-09 起的深度技术长文（共 37 篇）按主题压成「症状 → 一句话铁律」字典。平时无需通读长文，遇到对应症状再点链接查阅原文。  
> 写作与维护规范见 [`docs/skills/agent_blog_writing.md`](./skills/agent_blog_writing.md)。

---

## 一、会话状态与工具调用完整性（5 篇）

| 文章 | 踩坑症状 | 一句话核心铁律 |
| :--- | :--- | :--- |
| [会话中断后永久 400](../posts/orphan_tool_call_session_wedge.md) | 中断或历史切错后，整个会话永远 400 | 工具调用和结果必须在**写入时**配成对，发送前再双向核对 |
| [压缩后忘了规则](../posts/compaction_drops_pinned_instructions.md) | 对话被摘要压缩后，Agent 忘了「先给计划」等规则 | 规则原文重新放回、门控交给状态机、进度账本由外层来写，**别全交给摘要** |
| [并行流式调用被拼坏](../posts/streaming_tool_call_index_collision.md) | 并行的流式工具调用被拼成坏 JSON，下一轮才爆 | 流式组装不能只靠序号唯一定位，坏调用必须在**进历史前**拦住 |
| [换模型会话就 400](../posts/tool_call_id_rewrite_cross_provider.md) | 换成另一个模型重放历史时 400，或悄悄停住不回答 | 改写工具调用编号必须**按目标模型、同一输入结果稳定、不同调用不撞号**，调用和结果一起改 |
| [上次同意这次没再问](../posts/tool_approval_cross_run_transfer.md) | 上次点过同意，新的一轮没问就直接执行 | 审批必须绑到**这一轮任务**，不能只凭调用编号当成下一轮的通行证 |

---

## 二、MCP 协议、发现与运行时边界（20 篇）

| 文章 | 踩坑症状 | 一句话核心铁律 |
| :--- | :--- | :--- |
| [合法但错误的调用](../posts/mcp_tool_design_valid_but_wrong.md) | 参数过 schema 校验，但业务语义全错 | 消除工具定义混淆/膨胀，严格区分协议错误与业务 `isError` |
| [Host 渐进发现](../posts/mcp_progressive_disclosure.md) | 工具有但「搜不到」，模型误判无此能力 | 走 `Catalog → Inspect → Execute` 链路，收到 `list_changed` 后强制刷新 |
| [列表只拉了第一页](../posts/mcp_list_pagination_cursor_not_drained.md) | 第一页拉取成功，后面几页的工具从没注册上 | 只有响应里不再给出下一页游标才算结束；空游标继续拉，超限要失败告警，不能发布半份目录 |
| [静默截断](../posts/silent_tool_result_truncation.md) | Trace 全绿但答案错，因结果被悄悄裁了半截 | 不能「静默丢溢出继续跑」，超限必须 spill/分页并给模型明确截断 marker |
| [超过 16 MiB 的工具结果被丢掉](../posts/mcp_stdio_max_line_length_no_reply.md) | stdio 工具回了一行超过 16 MiB 的结果，旧版客户端把这行丢掉，调用一直等到自己超时 | 行长上限可以丢掉超长的一行，但不能让还在等的调用一直没有回复；3.13.0 只在能认出响应 id 时立刻失败 |
| [子进程 stdout 混进坏字节导致后续调用永久卡死](../posts/mcp_stdio_undecodable_byte_hangs_client.md) | 子进程 `stdout` 混进非法 UTF-8 字节后，`python-sdk v2.3.0` 读循环在关流前先排空管道，导致后续所有工具调用永久挂起 | 升级到 `python-sdk v2.4.0+`（最新 `v2.4.1`），先关读流再排空管道，默认 `replace` 容错，显式 `strict` 下只单行报 `PARSE_ERROR` |
| [一个服务连了两个客户端](../posts/mcp_server_instance_reuse_cross_client_leak.md) | 多个客户端共用同一个服务实例，回复和通知发错人 | 强制**每个连接一个独立实例**，发现被第二个连接复用就立刻失败 |
| [回复发错了请求](../posts/mcp_request_stream_id_key_collision.md) | 数字和字符串编号被当成同一个，回复发到了别的请求上 | 编号必须保留原本类型、内外部分开、拒绝重复注册，并按所属连接清理 |
| [长调用跑满五分钟，会话被当成空闲收掉](../posts/mcp_session_keep_alive_evicts_inflight.md) | 工具调用超过默认 5 分钟、中间不发事件时，rmcp 3.12.0 和 3.12.1 把还在执行的会话拆掉，客户端收不到结果 | 空闲超时到点时先看客户端是否还连着未完成请求的流：还连着就延长会话，离开再回收，不能无条件拆会话也不能关掉超时 |
| [SSE 断线带 Last-Event-ID 重连，已读事件又发了一遍](../posts/mcp_sse_resume_replays_last_event.md) | SSE 断线后客户端带 `Last-Event-ID` 重连，rmcp 3.12.1 把刚读过的最后一条事件重放了一遍，客户端不自动去重导致重复处理 | 断线续传必须从 `Last-Event-ID` 的下一条开始重放，同时保证单独流的起始编号与真实事件序号错开，并在接收端按事件序号幂等去重 |
| [取消未透传](../posts/mcp_cancellation_not_propagated.md) | 客户端超时了，服务端工具还在跑，迟到取消还断连 | 放弃即发 `notifications/cancelled`，收到取消后不再回包，保证单一终态 |
| [POST 网络失败被报成任务取消](../posts/mcp_streamable_http_post_failure_looks_cancelled.md) | 服务器连不上或建连超时，Python MCP 客户端却报 `CancelledError` 并把同会话其他在途调用一起取消 | 单次 POST 的网络错误必须只影响当次调用，开启 `keep_open_on_network_error=True`（`python-sdk v2.4.0+`）并在客户端区分网络失败与外部取消 |
| [工具报错被当成格式错误吞掉](../posts/mcp_output_schema_validation_swallows_tool_errors.md) | 工具报错被当成格式错误吞掉，模型拿不到真正的失败原因 | 先看这是不是失败结果，**失败分支不要拿成功结构去做校验**，把能改错的信息留住 |
| [进度和结果同包被当成断连](../posts/mcp_progress_same_chunk_unknown_token.md) | 进度和结果挤在同一个包里，客户端把不认识的进度当成断连 | 包里的先后不等于处理顺序；不要用进度通知当完成信号，不认识的进度只记日志，不要断开连接 |
| [列表一更新就卡死](../posts/mcp_list_changed_reload_blocks_receive_loop.md) | 一收到列表变更通知就当场再拉列表，正在进行的调用被卡死 | 通知处理只安排后台刷新，不在收包回调里干等；下一轮开始前再对齐 |
| [在 initialize 里顺手发通知导致连不上](../posts/mcp_initialize_handler_peer_use_hangs_connect.md) | 服务端在 `initialize` 处理函数里通过 `context.peer` 发通知或请求，客户端连接永久挂起且无报错 | 升级到 `rmcp 3.16.0+`（最新 `3.17.0`），或把通知移到 `on_initialized` 再发，握手期禁止发起服务端到客户端请求 |
| [Streamable HTTP 404 卡死](../posts/mcp_streamable_http_404_session_stuck.md) | 服务端重启后客户端死扛旧 session id 一直 404 | 带会话 404 触发无 session id 重初始化，但工具调用须按安全性有界重放 |
| [回了 202 回答被丢](../posts/mcp_input_required_replaces_server_request.md) | 服务端另发请求去要回答，被 202 收下后丢掉，调用一直挂着 | 要补充输入时在本次结果里返回，不要另发请求；缺结果类型的跨版本结果直接拒绝 |
| [MCP 请求头写错或漏传版本号，服务端静默降级还回 200](../posts/mcp_protocol_version_header_selects_era.md) | 请求头里的版本号写错或没传，服务端按旧协议静默处理，仍然回 200 | 协议代际看请求体里的版本，请求头只用来核对；对不上，或新请求漏了版本头，必须回 400，不能降级成 200 |
| [确认框还没弹：带 outputSchema 的工具，input_required 被当成缺了 structuredContent](../posts/mcp_call_tool_output_schema_rejects_input_required.md) | 工具带了 `outputSchema`，服务器先回确认用的 `input_required`，客户端却按完成结果检查 `structuredContent` 并抛 `-32600`，确认框出不来 | 完成结果的 outputSchema 门不能跑在 `input_required` 上；中间结果先交回确认请求 |

---

## 三、安全、权限与记忆治理（6 篇）

| 文章 | 踩坑症状 | 一句话核心铁律 |
| :--- | :--- | :--- |
| [不该记的话改了新会话](../posts/agent_memory_poisoning.md) | 当天正常，隔天新会话的行为被悄悄改掉 | **写入前先拦，信任不能自己升高**；长期记忆绝不能写进系统指令 |
| [登录成功，令牌没绑这台 MCP](../posts/mcp_auth_identity_not_intent.md) | 登录成功了，同一张令牌换一台 MCP 或另一个应用还能用 | 令牌必须绑到这台 MCP 的地址，禁止把令牌原样转给别的服务 |
| [点了同意，令牌给了别人](../posts/mcp_consent_binding_confused_deputy.md) | 用户点了同意，令牌却落到了别人的客户端 | 同意必须和**当时那个浏览器会话**绑在一起，不能只核对回调里的 state 和授权码 |
| [同时刷新把授权作废](../posts/mcp_oauth_rotating_refresh_token_race.md) | 多个请求同时 401、一起刷新，被当成重放，授权全部作废 | 同一张凭证同时只刷新一次，新令牌保存成功后再放行；授权失效后禁止再用旧令牌重试 |
| [工具策略装配顺序洞](../posts/host_tool_policy_merge_after_filter.md) | 策略「滤完了」，但 MCP/LSP 在过滤后才拼进来 | 在所有工具来源合并完毕后，做统一的 **final effective policy pass** |
| [父会话只读，子代理却能改文件](../posts/subagent_delegation_envelope.md) | 父会话只读，派出去的子代理却能写文件，或一层层无限嵌套 | 派出去时写明权限：子代理能做的 = 它声明的 ∩ 父会话上限，并且带上嵌套深度预算 |

---

## 四、可靠性、重试与多智能体编排（4 篇）

| 文章 | 踩坑症状 | 一句话核心铁律 |
| :--- | :--- | :--- |
| [写操作幂等](../posts/agent_write_idempotency.md) | 超时后 Host 一重试就双写/重复扣款 | `idempotentHint` 不是幂等实现，写路径必须有真实的 **idempotency key** 与错误码分支 |
| [有检查点也不等于能安全接着跑](../posts/durable_agent_execution.md) | 有检查点能接着跑，但宕机丢了人工审批，或把副作用做了两次 | 把进度快照、事件回放、工具幂等拆成三层；等人审批的等待不能只放在内存里 |
| [互相转交转成死循环](../posts/multi_agent_closed_loop_handoff.md) | 每次转交都成功，但转成一个环，把额度烧光 | 不靠提示词，靠**能判定的停止条件、转交账本和单独的转交预算** |
| [一个 429 打出成倍请求](../posts/layered_retry_amplification.md) | 一个 429 让 Agent 和 SDK 两层重试叠在一起，请求成倍打出去 | 每条调用链**只留一处负责重试**，共用预算，并分清继续等、到顶、停止 |

---

## 五、评估与轨迹排障（2 篇）

| 文章 | 踩坑症状 | 一句话核心铁律 |
| :--- | :--- | :--- |
| [答案对了，评估却是假绿](../posts/trajectory_eval_false_green.md) | 最终答案对了，但过程乱调工具、空转，或者成本爆炸 | 不能只看最终答案，必须补上**过程指标**（工具有没有用对、步数有没有超、有没有不该有的副作用） |
| [长程错误归因](../posts/long_horizon_decisive_error.md) | 长链条失败时，修了第一个报错仍救不了终局 | 第一个错 ≠ 决定性错误，用**反事实可修复性与 Point-of-Commitment** 定位根因步 |

---

## 觉得有用 / 遇到新坑？

- **收藏持续更新**：本速查表随新文章持续增补，欢迎给 [hanalice/hanalice](https://github.com/hanalice/hanalice) 点个 **Star** 方便回查。
- **补充案例或提问**：如果遇到表里没覆盖的 Agent / MCP 边界故障，或对某条铁律有不同实践，欢迎在 [Discussions](https://github.com/hanalice/hanalice/discussions) 留言交流。
- **更多内容**：[返回仓库主页](../README.md) · [浏览全部文章](../posts) · [在线阅读（Blog Site）](https://hanalice.github.io/hanalice/)
