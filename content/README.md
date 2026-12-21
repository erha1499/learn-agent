# Agent 学习手册

[从头读](01-llm-basics.md) · [按问题选读](#guide-从哪读) · [学习路线图](#roadmap)

## 导读

“去天津住一晚，机票加酒店不超过 1000 元，最好上午到。”查酒店超时了，谁决定再查一次？

在这个 **Agent** 里，模型决定再查一次，程序执行查询，把结果交还给模型。

![天津出行助手先查航班，查酒店超时后又查了一次。相同请求问 3 遍，前两遍都选了 990 元的下午航班，第三遍为了上午到花了 1080 元，超出预算](img/guide-run.svg)

**该选下午到的，合计 990 元。** “不超过”是硬条件，“最好”是偏好。第三遍，助手查到了价格，却把这两件事排反了。

- **怎么防错？** 让程序先排除超预算的组合，再让模型按偏好挑选。
- **怎么知道改动有效？** 重测天津这道题，还要看原本答对的题有没有退步。这就是评测。

### 从哪读

| 遇到的问题 | 直接看 |
|---|---|
| 酒店超时后，程序怎么接着查？ | [04 · 循环](04-agent-loop.md) |
| 模型填了用户没说过的城市，怎么拦？ | [06 · 参数](06-harness.md) |
| 修好了超时，别的题却答错了，能发吗？ | [17 · 评测](17-why-eval-is-hard.md) |
| 业务真的需要一个 Agent 吗？ | [24 · 立项](24-kickoff.md) |
| 面试时，怎么从需求推到架构？ | [29 · 设计](29-system-design.md) |
| 面试前想按主题查一道题？ | [30 · 速查](30-interview-cheatsheet.md) |

想连续读，可以在目录里选「搭建」「评测上线」或「面试」。翻页会跟着路线走。中途点进路线外的章节，在页尾可以回到刚才读的位置。

### 怎么用这份手册

会 Python、调过大模型 API 就能跟上。第一遍只看正文和图，无需配置环境。想看实现，到单元末尾展开「示例源码与延伸阅读」。

**换到自己的项目怎么用？** 假设客服助手说“工单已建”，用户却没收到工单号。

1. **查结果。** 用请求编号查工单系统。助手说“已建”还不够，得有对应的记录。见 19.3 节。
2. **决定能否重试。** 已建就补发工单号。结果未知时，只有系统能按请求编号去重，才用原编号重试。见 16.1 节。
3. **留作测试。** 模拟建单成功但回执丢失，检查恢复后只建了一张工单，用户也拿到了正确的编号。见 27.3 节。

出行数据是固定的模拟数据。模型实验主要用 qwen-plus（2026 年 11–12 月），部分对比复用已有记录，统计模拟会另作说明。

### 第一部分 Agent 基础

一句追问怎么变成一次查询？从模型能看到的消息讲起，读到助手能自己查票、遇到超时再试一次。

| 单元 | 讲什么 |
|---|---|
| [一 大模型调用](01-llm-basics.md) | 为什么要带上前文，少调一次模型怎么反而更贵 |
| [二 随机性和幻觉](02-randomness-and-hallucination.md) | 为什么同一句话问几遍会变，输出为何要由程序查 |
| [三 工具调用](03-tool-calling.md) | 模型只说调什么，程序怎样接上真实查询 |
| [四 Agent 循环](04-agent-loop.md) | 怎样把模型和工具接成循环，让助手自己决定下一步 |
| [五 Agent 和 Workflow](05-agent-and-workflow.md) | 什么时候把步骤写死，什么时候交给模型决定 |
| [六 Harness](06-harness.md) | 检查参数、精简查询结果、核对推荐依据，分别放在哪一步 |
| [七 Coding Agent](07-coding-agent.md) | 修改库存接口的超时设置，怎样分工、验收和交接 |

### 第二部分 Agent 工程

助手已经能查票。填错日期、忘了预算、下单后没回音，看起来都是助手出错，修的却是三个地方。

| 单元 | 讲什么 |
|---|---|
| [八 调用工程](08-calling-engineering.md) | 怎样检查订单草稿，什么时候值得缓存或增加推理 |
| [九 工具和 MCP](09-tools-and-mcp.md) | 查错编号怎么补救，工具太多时怎样选 |
| [十 技能和 A2A](10-skills-and-a2a.md) | 什么时候写成按需技能，什么时候整件事交给别的 Agent |
| [十一 上下文和记忆](11-context-and-memory.md) | 对话变长怎么压缩不丢约束，跨会话记忆记什么 |
| [十二 RAG](12-rag.md) | 怎样接入公司内部文档，检索和生成为何要分开评 |
| [十三 验证](13-verification.md) | 漏算了一张票，让助手自查还是交给程序算 |
| [十四 多 Agent](14-orchestration.md) | 什么时候值得拆成多 Agent，怎样防止信息断开 |
| [十五 安全](15-security.md) | 外来消息要求转发个人信息，程序怎样拦住 |
| [十六 走向生产](16-production.md) | 下单中断怎样恢复，多个任务如何排队，慢在哪一步 |

### 第三部分 Agent 评测

酒店查询超时后，加一次自动重试，能帮多少人选对航班？先看团队怎么决定是否发布，再看用哪些题测、每道题怎样算做对。

| 单元 | 讲什么 |
|---|---|
| [十七 Agent 为什么难评](17-why-eval-is-hard.md) | 团队怎样评测一次改动，为什么同一道题要测几遍 |
| [十八 评测集](18-eval-sets.md) | 选哪些题，才能同时看出改进和退步 |
| [十九 打分器](19-graders-and-metrics.md) | 查到房价、选对航班、发对消息，分开判 |
| [二十 大模型评委](20-llm-judge.md) | 怎样判断一段行程建议有没有依据 |
| [二十一 噪声和置信区间](21-noise-and-confidence.md) | 新旧版答对率有差距，怎么判断是不是运气 |
| [二十二 基准和红队](22-benchmarks-and-red-teaming.md) | 选模型看什么，怎样找出可能泄露信息的操作 |
| [二十三 线上评测](23-online-eval.md) | 怎样发现酒店查询故障，自动重试能否上线 |

### 第四部分 做一个能上线的 Agent

前面用一批题决定要不要发布。把同样的办法用在项目开始时，还能帮团队决定值不值得做。后面会用到一些后端和自动化测试知识。

| 单元 | 讲什么 |
|---|---|
| [二十四 立项](24-kickoff.md) | 先测简单方案，权衡答错和暂不推荐的代价 |
| [二十五 搭骨架](25-skeleton.md) | 任务中断如何接手，高峰时怎样限制并发 |
| [二十六 上线](26-shipping.md) | 为什么答对 87% 的版本能试用，90% 的反而要停 |
| [二十七 上线以后](27-after-launch.md) | 分析两周的模拟记录，分清工具少报错和用户少遇到错答 |

### 第五部分 面试专题

面试官问“为什么这么做”，可以用一条失败记录解释选择。想练完整设计，读单元二十九。临近面试可以直接查[高频题](30-interview-cheatsheet.md)。

| 单元 | 讲什么 |
|---|---|
| [二十八 模型侧](28-model-side.md) | 缺资料还是行为不稳，什么时候微调、怎么选模型 |
| [二十九 系统设计题](29-system-design.md) | 从推荐到购票，哪些权限和验收条件要跟着变 |
| [三十 高频题速查](30-interview-cheatsheet.md) | 从 545 篇面经归纳问题，按主题查简答和追问 |

### 深入一层（可跳过）：按顺序读源码

想沿着出行助手的实现往下看，可以挑一个入口。

- **一次调用**（单元一到三）从 `examples/_llm.py` 开始，航班和酒店数据在 `examples/mini_trip.py`。
- **从循环到检查**（单元四、六）对照 `examples/mini_agent.py` 和 `examples/mini_harness.py`。
- **从题目到评分**（单元十七到十九）看 `examples/mini_eval.py` 和 `examples/u19_graders.py`。
- **中断恢复和上线**（单元二十五到二十七）看 `examples/skeleton/`。

支持 `--replay` 的示例可以回放录制结果。直接执行部分脚本会调用模型并覆盖记录。

### 深入一层（可跳过）：厂商的工程文章

下面按问题列出几篇 Anthropic 的文章。它们记录了特定时期、模型和任务上的做法。各单元末尾的「延伸阅读」还有对应章节的资料。

- **需不需要 Agent？** [Building effective agents](https://www.anthropic.com/research/building-effective-agents)（2024 年 12 月）比较固定流程和动态决策。
- **工具和输入怎么设计？** [Writing effective tools](https://www.anthropic.com/research/writing-effective-tools-for-agents) 和 [Effective context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)（2025 年 9 月）分别讨论返回什么、每轮保留什么。
- **文档切小后丢了上下文怎么办？** [Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval)（2024 年 9 月）介绍给片段补充背景再检索。
- **什么时候值得分工？** [How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)（2025 年 6 月）讨论并行调研的收益和用量。
- **长任务怎么接手？** [Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)（2025 年 11 月）介绍功能清单、进度记录和交接。
- **提分能不能信？** [A statistical approach to model evaluations](https://www.anthropic.com/research/statistical-approach-to-model-evals)（2024 年 11 月）解释同题配对和区间估计。
