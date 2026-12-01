# Posts Tagged With: #MCP

Total: 17 posts

---

- [2026-11-30] ["`MCP-Protocol-Version` 把 2026 请求判成旧代际：header 和 body 各写一个版本，HTTP 只看了 header"](../posts/mcp_protocol_version_header_selects_era.md)
- [2026-11-27] [202 Accepted 把回答丢掉了：2026-07-28 起 server 不能再发独立 JSON-RPC 请求](../posts/mcp_input_required_replaces_server_request.md)
- [2026-11-25] [两个 401 同时刷新：旋转 refresh token 的并发重用会让授权失效](../posts/mcp_oauth_rotating_refresh_token_race.md)
- [2026-11-20] [第一次 list 成功 ≠ 目录完整：nextCursor 没跟完，后页工具从未注册](../posts/mcp_list_pagination_cursor_not_drained.md)
- [2026-11-18] [MCP 响应流错投：str(id) 合并了整数、字符串与 GET 哨兵](../posts/mcp_request_stream_id_key_collision.md)
- [2026-11-09] [服务端重启后一直 404：Streamable HTTP 会话失效，重试却还带着旧 session id](../posts/mcp_streamable_http_404_session_stuck.md)
- [2026-11-06] [list_changed 一来就卡死：通知 handler 里 await list_tools，成功结果变成 "Error: Function failed."](../posts/mcp_list_changed_reload_blocks_receive_loop.md)
- [2026-10-30] [进度通知和结果同一包到了：客户端先删 handler，再把「未知 token」当成断连](../posts/mcp_progress_same_chunk_unknown_token.md)
- [2026-10-28] [工具报了错，模型却只看到 -32602：MCP outputSchema 校验把 tool error 吞成协议错误](../posts/mcp_output_schema_validation_swallows_tool_errors.md)
- [2026-10-23] [客户端超时了，工具还在跑：MCP 取消没过线，迟到的取消又把连接打断](../posts/mcp_cancellation_not_propagated.md)
- [2026-10-22] [MCP Server 实例复用：一个 McpServer 连两个客户端，响应、elicitation 与通知各按自己的条件发错地方](../posts/mcp_server_instance_reuse_cross_client_leak.md)
- [2026-09-30] [工具策略「滤完了」：MCP/LSP 却在过滤之后才拼进来](../posts/host_tool_policy_merge_after_filter.md)
- [2026-09-25] [Host 渐进发现：工具「搜不到」≠「没这个能力」](../posts/mcp_progressive_disclosure.md)
- [2026-09-23] [MCP Consent Binding：Consent 绿了，IdP callback 没绑到同意过的浏览器（Confused Deputy）](../posts/mcp_consent_binding_confused_deputy.md)
- [2026-09-22] [MCP Auth：Identity ≠ Audience——OAuth 绿了，token 没绑到这台 MCP](../posts/mcp_auth_identity_not_intent.md)
- [2026-09-16] [Agent 写操作的幂等：超时之后凭什么敢重试](../posts/agent_write_idempotency.md)
- [2026-09-15] [MCP 工具设计：为什么 Agent 总发出「合法但错误」的调用](../posts/mcp_tool_design_valid_but_wrong.md)

---
[← Back to Home](../README.md)