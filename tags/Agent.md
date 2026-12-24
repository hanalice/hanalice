# Posts Tagged With: #Agent

Total: 35 posts

---

- [2026-12-24] [服务器连不上了，Python MCP 客户端却报「任务被取消」](../posts/mcp_streamable_http_post_failure_looks_cancelled.md)
- [2026-12-18] [SSE 断线带着 Last-Event-ID 重连，服务端把读过的那条又发了一遍](../posts/mcp_sse_resume_replays_last_event.md)
- [2026-12-15] [工具跑了五分钟还没返回，旧版服务端把会话收掉，客户端收不到结果](../posts/mcp_session_keep_alive_evicts_inflight.md)
- [2026-12-11] [工具回了超过 16 MiB 的结果，旧版客户端会一直等到超时；3.13.0 只修好能认出编号的那部分](../posts/mcp_stdio_max_line_length_no_reply.md)
- [2026-12-08] [确认框还没弹：带 outputSchema 的工具，input_required 被当成缺了 structuredContent](../posts/mcp_call_tool_output_schema_rejects_input_required.md)
- [2026-11-30] [MCP 请求头写错或漏传版本号，服务端静默降级还回 200](../posts/mcp_protocol_version_header_selects_era.md)
- [2026-11-27] [服务端回了 202，回答被丢掉，调用一直挂着](../posts/mcp_input_required_replaces_server_request.md)
- [2026-11-25] [两个请求同时刷新登录，旧令牌被重复使用，整次授权作废](../posts/mcp_oauth_rotating_refresh_token_race.md)
- [2026-11-20] [工具列表只拉了第一页就当完整，后面的工具从没注册上](../posts/mcp_list_pagination_cursor_not_drained.md)
- [2026-11-18] [MCP 回复发错了请求：数字和字符串编号被当成同一个](../posts/mcp_request_stream_id_key_collision.md)
- [2026-11-09] [服务端重启后一直 404：Streamable HTTP 会话失效，重试却还带着旧 session id](../posts/mcp_streamable_http_404_session_stuck.md)
- [2026-11-06] [工具列表一更新就卡死，本来成功的调用被报成失败](../posts/mcp_list_changed_reload_blocks_receive_loop.md)
- [2026-11-02] [上次点过同意，这次没问就执行了：审批没绑到这一轮](../posts/tool_approval_cross_run_transfer.md)
- [2026-10-30] [进度和结果挤在同一个包里，客户端误当成断连](../posts/mcp_progress_same_chunk_unknown_token.md)
- [2026-10-28] [工具报错被当成格式错误吞掉，模型拿不到真正的失败原因](../posts/mcp_output_schema_validation_swallows_tool_errors.md)
- [2026-10-26] [换了个模型，会话就 400：工具调用编号被改写，和结果对不上](../posts/tool_call_id_rewrite_cross_provider.md)
- [2026-10-23] [客户端超时了，工具还在跑：MCP 取消没过线，迟到的取消又把连接打断](../posts/mcp_cancellation_not_propagated.md)
- [2026-10-22] [一个 MCP 服务连了两个客户端，回复和通知发错了人](../posts/mcp_server_instance_reuse_cross_client_leak.md)
- [2026-10-19] [并行的流式工具调用被拼成一条坏记录，进历史之前就已经坏了](../posts/streaming_tool_call_index_collision.md)
- [2026-10-16] [对话被压缩摘要后，Agent 忘了「先给我看计划」](../posts/compaction_drops_pinned_instructions.md)
- [2026-10-14] [一个 429 打出成倍的上游请求：Agent 自己重试，SDK 又自动重试](../posts/layered_retry_amplification.md)
- [2026-10-12] [一次中断，整个会话永远 400：工具调用和结果没有配成对](../posts/orphan_tool_call_session_wedge.md)
- [2026-10-09] [父会话只读，派出去的子代理却能改文件](../posts/subagent_delegation_envelope.md)
- [2026-09-30] [工具策略「滤完了」：MCP/LSP 却在过滤之后才拼进来](../posts/host_tool_policy_merge_after_filter.md)
- [2026-09-28] [静默截断：工具「成功返回」了半截，模型却自信答完](../posts/silent_tool_result_truncation.md)
- [2026-09-23] [用户点了同意，登录令牌却发到了别人的客户端](../posts/mcp_consent_binding_confused_deputy.md)
- [2026-09-22] [专员互相转交都显示成功，结果绕成死循环](../posts/multi_agent_closed_loop_handoff.md)
- [2026-09-22] [OAuth 登录成功了，令牌却没绑到这台 MCP，换个服务也能用](../posts/mcp_auth_identity_not_intent.md)
- [2026-09-21] [不该记住的话进了长期记忆，隔天新会话也被悄悄改了行为](../posts/agent_memory_poisoning.md)
- [2026-09-18] [长跑 Agent 宕机能续上，但审批丢了，副作用还做了两次](../posts/durable_agent_execution.md)
- [2026-09-17] [长程 Agent：第一个错 ≠ 决定性错误](../posts/long_horizon_decisive_error.md)
- [2026-09-16] [Agent 写操作的幂等：超时之后凭什么敢重试](../posts/agent_write_idempotency.md)
- [2026-09-15] [最终答案对了，评估却是假绿：过程在乱调工具](../posts/trajectory_eval_false_green.md)
- [2026-09-15] [MCP 工具设计：为什么 Agent 总发出「合法但错误」的调用](../posts/mcp_tool_design_valid_but_wrong.md)
- [2017-08-07] [使用ssh-agent 管理多个ssh key](../posts/ssh-agent.md)

---
[← Back to Home](../README.md)