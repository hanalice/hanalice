---
title: OpenAI Skydive 是什么？把鼠标交给 AI 前先看懂这几件事
date: 2026-12-24
tags: Computer-Use, Desktop-Tools, Skydive
description: OpenAI Skydive 能看着你的屏幕、听你说话，替你点鼠标、敲键盘。本文用新手视角讲清它是什么、和云端电脑、本地工作区等同类 AI 助手有什么不同，以及怎么开始、怎么真正喊停、多少钱、怎么免费试用。
---

想象一个普通的下午：你在赶周报，网页、表格、文档来回切。复制、粘贴、核对，半小时过去，文档才写了一半。

这时你对着电脑说一句：“把后台这周的数据填进表格，和上个月比一下，差异大的标红。”话音刚落，鼠标自己动了——点开后台、复制数字、切回表格，一格一格往里填。

第一次看到这一幕，多数人的反应都很矛盾：**挺爽，又有点慌。** 爽的是活真有人干了，慌的是鼠标不在自己手里。

**Skydive 是 OpenAI 在 ChatGPT 桌面端推出的功能：你说话或打字，它看着你的屏幕，替你点击、输入、切换应用。** 它不只会代劳，还能在屏幕上画圈、做标注，告诉你某个功能在哪里。它 12 月 14 日先上了 Mac，12 月 18 日上了 Windows。

想先直观看看效果，可以看这段官方原速演示：

▶ [Introducing Skydive（2 分 53 秒官方原速演示）](https://www.youtube.com/watch?v=OA4coY6IbQ4)

## 它和其他能动手的 AI 有什么不同？

到 2026 年底，能替你动手干活的 AI 已经不少。真正的差别不在于“能不能点鼠标”，而在于**它在哪儿干活，以及它干活时，你还能不能用这台电脑**。

| 类型 | 代表产品 | 在哪里干活 | 能不能并行干别的 |
| --- | --- | --- | --- |
| 云端独立电脑派 | Grok Bot、Meta Muse、Claude Duet | AI 在云端一台独立电脑里干活 | **可以并行**：不占你本机的鼠标，合上电脑也能继续跑 |
| 本地工作区 + 多步执行派 | Kimi Work、Claude Desktop（连接器 / 本地工具模式） | 在本地项目文件夹或连接器里自主拆步骤，交付文档、表格、PPT | 大部分时间不占鼠标；只有切到直接操控屏幕时才占桌面 |
| 本机实时同屏接管派 | OpenAI Skydive 等 | 把你桌面的实时画面和你的语音持续传给模型，响应最快、不用配置 | **不能并行**：它独占你的鼠标键盘，你没法同时在这台电脑上干别的 |
| 自写脚本 + 接大模型派 | 自己搭的自动化 | 脚本负责执行，模型负责判断下一步，不写死步骤 | 取决于怎么写；成本最低、最可控，但要自己搭环境、接接口 |

Skydive 最突出的地方是**边说边做**，代价是它干活时会独占你的鼠标键盘。它火，不是因为“AI 第一次能操作电脑”，而是因为不用提前配流程，张嘴就能让它动手。就像请了个手特别快的人坐到你工位上，握着你的鼠标干活：速度很快，但你没法跟它抢电脑。

所以，想让它在后台跑、自己接着用电脑，选云端独立电脑派；想把整件活交出去、收一份成品，选本地工作区派；想让它立刻把当前屏幕上的事办了，选 Skydive。

## 怎么开始？

- **先看门槛**：Mac 需要 macOS 26 或更高版本；Windows 需要 Windows 10 2004 或更高版本。正式使用需要 ChatGPT Pro 或 Business Premium。
- **再启动**：打开最新版 ChatGPT 桌面应用，点侧边栏底部头像旁的 **Skydive**，按提示授权看屏幕、操作电脑。之后打字或点麦克风说话都行。快捷键记一下：Mac 默认 `Control + Space`，Windows 默认 `Ctrl+Shift+Space`。它干活时，你还能接着补要求，比如“图例放右边”。

## 怎么真正喊停，什么时候别放手？

要真正停下，点 **Stop**，或在 1 秒内连按两次 `Esc`（要在输入框以外按，否则可能清空你写了一半的内容）。

**动鼠标不等于喊停。** 你一动鼠标或敲键盘，它只是短暂暂停，有些动作可能还会继续；你一停手，它可能又把鼠标接管回去。

除了停得下来，还要知道什么时候不能放手：

1. **发出去收不回的**，比如发消息、永久删除文件。OpenAI 说它在这类操作前会请你看一眼，但它可能在你反应之前就开始动手，所以发消息或分享敏感信息时，一定得盯着。
2. **涉及付款、密码、私人资料的**。屏幕上开着什么，它就看得到什么。开始前，先把这些窗口关掉。

## 多少钱，怎么免费试？

Skydive 和 ChatGPT、Codex 共用同一份套餐额度。如果把全部额度都用在 Skydive 上，每周大约能用这么久：

| 套餐 | 全部额度用于 Skydive 时每周约可用 |
| --- | --- |
| Pro 100（每月 100 美元） | 5 小时 |
| Pro 200（每月 200 美元） | 10 小时 |
| Pro 500（每月 500 美元，Default 速度） | 25 小时 |
| Business Premium | 5 小时 |

想先免费试？节日促销期间，ChatGPT Plus（欧洲经济区、英国、瑞士除外）和 Business Standard 用户每周可免费试用 1 小时，不用报名。这 1 小时单独计算，不占 Codex 额度；第一周从你第一次使用时开始算，之后每 7 天重置一次。活动到**北京时间 2027 年 1 月 3 日凌晨 2 点**结束。

## 两个必避小坑

1. **别找错 Skydive。** skydive.com 和一个 2021 年的开源网络分析项目 `skydive-project/skydive` 只是跟它重名，和 OpenAI 无关。OpenAI 的 Skydive 就在 ChatGPT 桌面应用里，不用另外下载。
2. **不用时关掉语音。** 它在后台听着也算额度，哪怕你没说话。用完点 **Stop**，把麦克风静音，不然额度会悄悄溜走。

把鼠标暂时交给 AI 很爽，知道怎么拿回来，才敢放心用。接下来还会写 Skydive 的失控案例与排坑、开源平替横评和平替避坑，欢迎关注后续。

## 参考

- [OpenAI：Meet Skydive](https://openai.com/index/meet-skydive/)
- [OpenAI 帮助中心：Using Skydive on Mac and Windows](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows)
- [OpenAI 帮助中心：Skydive holiday promo](https://help.openai.com/en/articles/20001753-skydive-holiday-promo)
- [ChatGPT 文档：Skydive](https://learn.chatgpt.com/docs/features/skydive)
- [Grok Bot 文档：Use the computer and apps](https://x.ai/docs/grok-bot/computer-and-apps)
- [Meta 帮助中心：Muse](https://www.meta.com/help/artificial-intelligence/1126304576638594/)
- [Anthropic：Introducing Claude Duet](https://claude.com/resources/articles/claude-duet)
- [Kimi 帮助中心：Kimi Work 是什么](https://www.kimi.com/help/kimi-work/overview)
- [Claude 帮助中心：Let Claude use your computer](https://support.claude.com/en/articles/14128542-let-claude-use-your-computer-in-cowork)
