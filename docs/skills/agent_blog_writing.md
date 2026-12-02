# Skill: Agent 技术博文写作规范

> 适用于 `hanalice/hanalice` 仓库 `posts/` 下的技术博文。  
> **结构标杆范文：** `posts/durable_agent_execution.md`（问题→根因→机制/解法→同一案例错对→清单→小结+参考）。  
> **语气与深度参考：** `posts/mcp_tool_design_valid_but_wrong.md`、`posts/agent_write_idempotency.md`（仍须含 `description`）。  
> 用语细则另见同目录 `github_profile_engineering.md` §8。  
> **选题来源：** 滚动文件 `docs/blog-backlog.md`（由选题 Agent 持续补充，**不是**本文内的固定列表）。

---

## 1. 定位与读者 (Positioning)

| 项 | 要求 |
| --- | --- |
| 作者人设 | **经验丰富的 Agent 架构师**：写生产里踩过的坑与可复用的设计决策，不是教程作者科普入门 |
| 读者 | 正在做 Agent / MCP / 工具调用 / 评估 / 长跑编排的工程师 |
| 文章类型 | **踩坑帖 / 排查帖** 优先；允许「对照实验 + 设计演进」 |
| 禁止 | 概念清单、「什么是 Agent」、无案例的框架对比、只有口号没有机制 |

一句话检验：删掉所有专有名词品牌名之后，文章是否仍在讲一个**可复现的失败机制**和**可落地的改法**？若否，重写。

---

## 2. 选题标准与滚动 Backlog (Topic Gate + Living Backlog)

### 2.1 准入门槛（每条选题必须满足）

1. **有失败形态**：能写成「现象 → 误判 → 根因 → 修复」  
2. **有机制可拆**：协议 / 运行时 / 评估至少一层说透  
3. **有对照或清单**：坏 vs 好、V1→Vn、checklist 至少一种  
4. **不与已发文或在审稿重复**：查 `posts/`、`tags/` 与 backlog 里的 `published` / `in_review`；同主题须推进到新失败面  

不满足则标为 `rejected`，并写一句原因，供选题 Agent 学习。

### 2.2 滚动 backlog（单一事实源）

- 文件：`docs/blog-backlog.md`  
- **禁止**把「当前热门选题列表」写死在本规范正文；规范只定义门槛与格式  
- 状态机：`idea` → `ready` → `writing` → `in_review` → `published` | `rejected` | `parked`  
- 选题 Agent：**只负责**调研并追加/更新 backlog（可改优先级，不直接写 `posts/`）  
- 写稿 Agent：只从状态为 `ready`、且已通过 §6.1 开写确认的条目里取最高优先级一条，改为 `writing`  
- **Ready ≥ 3 是库存目标，不是单篇写稿门槛。** 已有 `ready` 条目，只要 Scout 确认真实来源、机制深度、且不与已发文或 `in_review` 重复，就可以开写。不得仅因 Ready < 3 而 SKIP  
- Ready < 3 **自动触发** Scout 补库，包括一篇发布之后的库存复查。补库不放宽 §2.1，也不把浅题硬升 `ready` 来凑数  
- 审阅 Agent：对照本文 §3–§7 与验收清单；**Approve = ship-ready**（不够深则 request changes，不软通过）；通过后 Coordinator **立即**以普通 merge commit 发布，不重等 Alice「批准 push」

### 2.3 backlog 条目模板

```markdown
### [ready] 2026-09-16 | P0 | trajectory-eval-false-green
- **工作标题：** …
- **失败面：** …
- **为何够深（非科普）：** …
- **拟用案例 / 对照：** …
- **相关已发文：** 无 / 链接
- **参考线索：** URL 或关键词
- **备注：** …
```

---

## 3. 文章结构模板 (Structure)

**默认「顶部问题卡 + 六段深度正文」，以后所有新博文按此写**（方案 A：先完成完整六段深度研究，再反推压缩出顶部问题卡；长文**保留且不折叠**，不得缺「30 秒速览 / 现象 / 根因 / 机制解法 / 同一案例错对 / 清单 / 小结+参考」）：

```text
0. 30 秒速览（问题卡）
   — 先厚研、再薄出；按独立问题拆成 1～N 张独立小卡（单卡 200～300 字、固定 4 格）
1. 问题现象 (Problem Symptoms)
   — 先罗列 2～3 个短案例 A/B/C；每个「看起来合理」却失败
2. 根因分析 (Root Cause Analysis)
   — 可命名分层 / 对照表；说清误判（把多层保证叠成一个词）
3. 机制 / 解法要点 (Mechanism / Solutions)
   — 可复用的改法与边界（专名在前）；不是产品说明书，不是入门教程
4. 同一条业务链：怎么接、错在哪、改完怎么走
   — 案例+代码贯穿同一业务 ID；先错后对；每处改动回扣第 3 节哪条解法
5. 发版前清单 (Pre-Ship Checklist)
   — 可勾选；对准可注入的失败点，不靠「演示看起来绿」
6. 小结 (Takeaways) + 系列位置 / 下一坑预告
参考 (References) — 可追溯官方文档与站内互链
```

**结构标杆：** 对照 `posts/durable_agent_execution.md` 第 1–6 节与参考，顶部问题卡对照 `posts/mcp_progress_same_chunk_unknown_token.md` 第 0 节（MCP / 幂等篇只作语气与深度参考）。

### 3.0 30 秒速览（问题卡）硬规则

- **先深研、再压缩（方案 A）**：必须先写完完整六段深度长文，再提炼问题卡；禁止跳过深研直接写短卡，防止退化成浅层八股。
- **单卡一问，200～300 字**：每张卡片只绑定 **1 个明确问题**，总字数严格控制在 **200～300 汉字**。如果一篇长文拆出了多个独立的坑/根因，必须拆成**多张独立小卡**（`### 卡片 1：…`、`### 卡片 2：…`），禁止把多个问题硬塞进一张卡。
- **固定 4 格模板**（缺任一格不得进 `in_review`）：
  ```markdown
  ### 卡片 1：<一句话点明独立问题>
  - **撞坑场景**：…（1 句，何时遇到）
  - **反直觉根因**：…（1 句，为何常规直觉会错）
  - **结构性铁律**：…（1 句，可落地的硬防线）
  - **是否值得深读**：…（1 句，明确什么场景看原文第 X 节，否则记住铁律即可）
  ```
- **正文不折叠**：禁止用 `<details>` 折叠长文正文（`scripts/sync.py` 的 Python-Markdown 未开 `md_in_html`，折叠会破坏标题、表格、代码块、Mermaid 与侧边栏目录）。群推送与速查表以卡片为轻入口，附原文链接跳转深读。

### 3.1 第 4 节硬规则（连续性）

- **同一条业务线贯穿**：同一 `thread_id` / 业务主键（如退款单）从错法写到改法再到崩溃点  
- **先错后对**：读者必须能看出「错误长什么样」和「正确长什么样」  
- **解法可回溯**：每个修复点用表或旁注标明对应第 3 节哪一条（如「B / 3.1」）  
- **代码可对照**：BAD 与 GOOD 不是两套无关 demo；改动处要看得见  

### 3.2 Frontmatter 与 SEO

Frontmatter **必须**完整（缺任一字段不得进 `in_review`）：

```yaml
---
title: 通俗中文标题（一眼能看出遇到了什么问题）
date: YYYY-MM-DD
tags: Tag1, Tag2, Tag3
description: 一两句说清失败面 + 结论（约 80～160 字，供卡片摘要 / meta / OG）
---
```

- **`title` 必须通俗易懂**：不能弯弯绕，不能堆砌协议术语或内部代号；要让读者一眼看懂这篇文章讲的是什么，或者说清楚遇到了什么问题。
  - 正例：`MCP 请求头写错或漏传版本号，服务端静默降级还回 200`
  - 反例：`` `MCP-Protocol-Version` 把 2026 请求判成旧代际：header 和 body 各写一个版本，HTTP 只看了 header ``
- **`description` 必填**：失败现象 + 可检索结论；避免口号、避免复述标题；约 80～160 汉字  
- **开头**：正文前 2～3 句结论先行，可与 description 呼应但不必逐字相同  
- **互链**：文内/文末至少链到 1 篇相关已发文（仓库相对路径 `posts/….md`）

---

## 4. 人设与语气 (Voice)

| 要 | 不要 |
| --- | --- |
| 「我们在生产里看到…」 | 「本文将介绍基本概念」 |
| 承认 tradeoff | 「用了 XX 就完美」 |
| 专名在前、通行译名在后 | 自造隐喻顶替专名 |
| 结论先行 | 长铺垫 |

---

## 5. 证据与诚实度 (Evidence)

- 案例可复现；不编造论文数据与官方原话  
- BAD 例子须「看起来合理」  
- 安全边界写清（如 annotations ≠ ACL）  

---

## 6. 四 Agent 流水线 (Pipeline)

| 角色 | 职责 | 读写 |
| --- | --- | --- |
| **选题 Scout** | 调研 Agent 领域新坑；写入/更新 `docs/blog-backlog.md`；只开 backlog-only PR | 读写 backlog；只读 `posts/`。不自合并、不发布、不写 `posts/` |
| **写稿 Writer** | 取一条已确认的 `ready`；**按本文 §3「顶部问题卡 + 六段深度正文」**写 `posts/*.md`（含强制 `description`）；本地成稿。库存不足不是 SKIP 理由 | 读写 posts + backlog 状态 |
| **审阅 Reviewer** | 按 §7 验收；Approve = ship-ready；不够深或问题卡不合格则 request changes，不软通过 | 只读 posts；写 backlog 状态与审阅记录 |
| **协调 Coordinator** | 排期、拉通 Scout→Writer→Reviewer；质检并自动合并通过的 backlog-only PR；**Reviewer Approve 后立即发布**（不等 Alice「批准 push」）；更新 backlog→`published` 并同步补录 1 行到 `docs/agent_cheatsheet.md`；核对站点并在群里优先贴出 300 字问题卡 + 原文链接与 commit/PR | 编排；合并；不代替三人调研/写稿/审稿 |

**节奏：** 自动写稿日 **Tue/Fri（每周两篇，Asia/Shanghai）**；周末留给 Alice **审已推送正文**，她可手工改再提交。轻量补库与 §6.1 的 Ready < 3 规则是同一条，不另设更松门槛。  
**群聊：** 频道 `Blog Pipeline` = Scout + Writer + Reviewer + Coordinator。

### 6.1 库存与开写

- **Ready ≥ 3** 只衡量 `ready` 库存够不够下一轮写稿，不决定这一篇能不能写。
- 开写条件（三条都要有）：Scout 确认该条有**真实来源**、**机制深度**（过 §2.1），并且**不与已发文或 `in_review` 重复**。满足即可进入 Writer，即使当时 Ready < 3。
- Ready < 3 时 Scout 必须补库。触发点包括写作日前库存已不足，以及**每篇发布之后**再数一次剩余 `ready`。Tue/Thu 轻量补库走同一条：只补过 §2.1 的题，不稀释质量，不把浅题硬塞进 `ready`。
- 补不上不等于停写。已确认的 `ready` 照常开写；补库 PR 与当天的文章发布 PR 分开。

### 6.2 backlog-only PR（Scout 补库）

Scout 把选题改动做成 **backlog-only PR**，自己不合、不发布。

Coordinator 合并前逐项质检。任一项失败：先修复、再审，通过前不合。

1. **来源 / 版本 / 状态**与当前 issue、PR、advisory、规范原文一致  
2. **深度**过 §2.1，不是概念清单或浅题凑数  
3. **边界与去重**：对照 `published` 与 `in_review`，失败面不重复  
4. **队列**：`ready` 条数与 Writer 顺序写得清，且与 diff 一致  
5. **状态不回退**：`writing` / `in_review` / `published` 不得改回 `ready`。`mcp-streamable-http-404-session-stuck` 保持 `published`  
6. **文件范围**：通常只允许 `docs/blog-backlog.md`。不得改 `posts/`，不得夹带无关编辑  
7. **可合并**，且所需 CI / check 为通过

通过后 Coordinator **自动**以普通 merge commit 合入，不就这一份 PR 再向 Alice 要合并确认。

分支维护：diff 与上述状态已经对当前 `main` 核对干净时，不为无关的流量滚存反复 rebase。不得在未获必需确认时覆盖远端历史（force-push 或改写已推送提交）。

### 6.3 文章发布

文章发布门槛不变，详见 §8：必须有 Reviewer Approve；Coordinator 在 Approve 之后立即以普通 merge commit 发布，再核对 blog-sync / Pages / 站点并公告。backlog-only 的自动合并不代替这篇 Approve。

**发布硬规则：** Reviewer 未批准 → Coordinator 不得发布文章。Approve 之后 → **立即**以普通 merge commit 发布，不二次等人批准。

---

## 7. 验收清单 (Acceptance)

- [ ] 踩坑/排查/对照，非概念贴  
- [ ] 架构师经验之谈 + 具体失败案例  
- [ ] **问题卡合规**：顶部含 `## 0. 30 秒速览（问题卡）`；单卡一问、每张 200～300 字、4 格齐全（撞坑场景 / 反直觉根因 / 结构性铁律 / 是否值得深读）；多坑已拆多卡；长文正文未折叠  
- [ ] **结构齐全**：30 秒速览 → 现象 → 根因 → 机制/解法要点 → 同一案例错对 → 发版清单 → 小结 + 参考  
- [ ] **案例连续**：第 4 节同一业务线；先错后对；修复点回扣第 3 节解法  
- [ ] frontmatter 齐全：`title` / `date` / `tags` / **`description`**；路径在 `posts/`  
- [ ] `description` 含失败面 + 结论（非口号、非复述标题）  
- [ ] 开头 2～3 句可当 snippet；标题通俗易懂，一眼能看出问题，不堆砌协议术语或内部代号  
- [ ] 至少 1 条系列/相关已发文互链  
- [ ] 含可勾选发版清单（对准可注入失败点）  
- [ ] 规范专名；引用可追溯  
- [ ] 对应 backlog 条目已从 `ready` 推进，且已同步补录 1 行至 `docs/agent_cheatsheet.md`  
- [ ] Approve = ship-ready；通过后 Coordinator 立即以普通 merge commit 发布，并核对 blog-sync / Pages / 站点后公告  

---

## 8. 发布流程 (Publish)

1. Writer 本地成稿于 WSL `/home/alice/workspace/homepage`（或流水线约定路径）  
2. Reviewer 通过（Approve = ship-ready）。未 Approve 不得发布  
3. Coordinator 在 Approve 之后**立即**以普通 merge commit 合入 `hanalice/hanalice` `main`（不等 Alice「批准 push」；不直推 `main`）  
4. 核对 `blog-sync` / Pages / 站点已更新；backlog 标 `published`；群里公告题名 + commit/PR  
5. Alice 周末等人审已发文；有问题再手工改提交  
6. 不提交 `.cursor/`  

---

## 9. 文档关系

| 文档 | 管什么 |
| --- | --- |
| 本文 | 写什么、怎么写、库存/补库、backlog-only 合并、发布与验收 |
| `docs/blog-backlog.md` | **滚动选题**（持续变化） |
| `github_profile_engineering.md` | 仓库/Actions/用语 §8 |
| `posts/durable_agent_execution.md` | **结构标杆** |
