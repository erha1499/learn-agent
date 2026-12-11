# Agent 学习手册：基础、工程、评测和面试

## 导读

先看一个 Agent 干活：

![一句话交给 Agent：模型决定先查航班，查酒店超时后又查了一次，算完预算给出结论；同一句话问 3 遍，第 3 遍为了上午到破了预算](img/guide-run.svg)

这就是一个 **Agent**：模型说要做什么，程序去做，结果再给它看，直到它给出答案。

模型以外的部分，循环、工具、权限、上下文，叫 **harness**。这本书讲两件事：

- **Agent 工程**：把 harness 搭好，让一个会答错的模型可靠地干活；
- **Agent 评测**：用数据回答它到底好不好、改了有没有变好。

上面这次运行来自全书贯穿的例子 **迷你出行现场**（`examples/mini_trip.py`）：几条航线、几家酒店、两天天气、三个查询工具。书里的数字都来自仓库里能运行的代码，真实输出录在 `examples/output/`，没有 key 也能看。讲的机制对客服、编程、调研类的 Agent 同样适用。

### 从哪读

会 Python、调过大模型 API 就能读。统计只在用到时交代，不推公式。

| 你现在 | 从哪读 |
|---|---|
| 只会调模型 API | 第一部分，按顺序 |
| 用框架搭过 Agent | 第二部分 |
| 手上有 Agent，要知道它好不好 | 第三部分 |
| 要把它交给真实用户 | 第四部分 |
| 准备面试 | 第一部分 → 单元十七 → 第五部分 |

### 第一部分 Agent 基础

写给会调大模型 API、但不清楚 Agent 和 harness 是什么的人，会 Python、调过一次聊天接口就能读。从一次模型调用出发，一步步长出一个 Agent：工具调用、循环、harness，最后拆开一个真实的 Coding Agent。读完能自己写出一个最小 Agent，讲清 Claude Code 这样的 harness 由哪些部分组成、各自解决什么问题。

| 单元 | 讲什么 |
|---|---|
| [一 大模型调用](01-llm-basics.md) | 模型不记事，钱和时间都按 token 算 |
| [二 随机性和幻觉](02-randomness-and-hallucination.md) | 输出会变、会写错、会编，由程序检查 |
| [三 工具调用](03-tool-calling.md) | 模型只说调什么，执行全是你的代码 |
| [四 Agent 循环](04-agent-loop.md) | 要工具就执行、送回、再问，直到不再要 |
| [五 Agent 和 Workflow](05-agent-and-workflow.md) | 能写死的步骤就写死，要看结果才定的交给模型 |
| [六 Harness](06-harness.md) | 模型管判断，harness 管其余一切 |
| [七 Coding Agent](07-coding-agent.md) | 循环加 harness，再加上长任务的机制 |

### 第二部分 Agent 工程

写给读完第一部分、或者已经用框架搭过 Agent 的人。每个单元讲一类机制：为什么需要、怎么做、代价是什么、什么时候不该用。读完能为自己的场景选对机制，并说清取舍。

| 单元 | 讲什么 |
|---|---|
| [八 调用工程](08-calling-engineering.md) | 校验输出，管好提示词，用好缓存 |
| [九 工具和 MCP](09-tools-and-mcp.md) | 报错给模型指路，外来的内容都不可信 |
| [十 技能和 A2A](10-skills-and-a2a.md) | 技能教模型怎么做，整件事交出去用 A2A |
| [十一 上下文和记忆](11-context-and-memory.md) | 压缩而不截断，记忆只记查不到的 |
| [十二 RAG](12-rag.md) | 检索决定上限，检索和生成分开评 |
| [十三 验证](13-verification.md) | 做完不等于做对，检查放在 Agent 改不到的地方 |
| [十四 多 Agent](14-orchestration.md) | 买来并行和隔离，代价是信息断开 |
| [十五 安全](15-security.md) | 让它被骗了也做不成坏事 |
| [十六 走向生产](16-production.md) | 一份事件日志，恢复、轨迹、评测三处用 |

### 第三部分 Agent 评测

写给手上有一个 Agent、要回答“它到底好不好”的人。已经会写 Agent 的可以从这里直接开始，需要的前置只有单元二讲的输出随机性和单元四的循环。读完能设计评测集和打分器、跑实验、判断一个结论能不能信。

| 单元 | 讲什么 |
|---|---|
| [十七 Agent 为什么难评](17-why-eval-is-hard.md) | 评一批任务上多大比例能稳定做对 |
| [十八 评测集](18-eval-sets.md) | 来源混合，标准能判，规模够用 |
| [十九 打分器](19-graders-and-metrics.md) | 判最终状态，能用代码判就用代码 |
| [二十 大模型评委](20-llm-judge.md) | 评委也要评测 |
| [二十一 噪声和置信区间](21-noise-and-confidence.md) | 分数带区间，比较要配对 |
| [二十二 基准和红队](22-benchmarks-and-red-teaming.md) | 榜单先读脚注，红队要强攻击者 |
| [二十三 线上评测](23-online-eval.md) | 找错和估水平分开抽样 |

### 第四部分 做一个能上线的 Agent

写给要把 Agent 交给真实用户的人。默认你有后端工程的基本经验（部署、日志、CI），只讲和 Agent 有关的部分：从立项定标准，到上线后持续观察和改进。读完能为自己的 Agent 定好标准、搭起能恢复能观测的骨架、过门禁灰度上线，并在上线后按固定的节奏改进；例子都跑在 `examples/skeleton/` 这个只用标准库、五百多行的骨架上。

| 单元 | 讲什么 |
|---|---|
| [二十四 立项](24-kickoff.md) | 先量最简单的方案，标准写成记分卡 |
| [二十五 搭骨架](25-skeleton.md) | 只追加的事件日志，任务排队 |
| [二十六 上线](26-shipping.md) | 改了行为就是发布：门禁、灰度、回滚 |
| [二十七 上线以后](27-after-launch.md) | 发现、分诊、修复、验证转成一圈 |

### 第五部分 面试专题

写给准备 Agent 相关岗位面试的人，默认读过第一部分。把全书按面试的问法重新组织，补上前面没展开、但常考的两类问题：模型侧（能力从哪来、什么时候微调）和系统设计。

| 单元 | 讲什么 |
|---|---|
| [二十八 模型侧](28-model-side.md) | 判断力来自训练，微调先建评测 |
| [二十九 系统设计题](29-system-design.md) | 先问清任务和出错代价，再分给模型和程序 |
| [三十 高频题速查](30-interview-cheatsheet.md) | 按真实面经的频率排的速查 |


### 怎么用这份手册

- **实验都跑好了。** 读正文就够；实验末尾的「代码：」链到仓库里的例子，加 `--replay` 不调模型就能看录下的输出。
- **单元末尾**：「做项目时」是清单，「面试常问」是口述版，最后合上书做自测。标着「深入一层」的第一遍可以跳过。

如果想顺着代码自己搭一遍，按这五步读仓库里的核心文件就够：

| 步 | 看哪个文件 | 对应单元 |
|---|---|---|
| 1 最小调用与现场 | `examples/_llm.py`、`examples/mini_trip.py` | 单元一到三 |
| 2 最小 Agent 循环 | `examples/mini_agent.py` | 单元四 |
| 3 挂上 Harness | `examples/mini_harness.py` | 单元六 |
| 4 评测集与打分 | `examples/mini_eval.py`、`examples/u19_graders.py` | 单元十七到十九 |
| 5 上线骨架 | `examples/skeleton/` | 单元二十五到二十七 |

书里常拿三个现成的东西对照：**Claude Code**（Anthropic 的编程 Agent）、**pi**（开源的极简编程 Agent，源码适合对照着读）、**learn-claude-code**（开源教程，一章加一个机制，搭出 Claude Code 的主要结构）。

模型行为都在 qwen-plus 上实测（2026-11～12）；框架、基准、价格变化快，涉及时效的地方注明了日期。

### 深入一层（可跳过）：厂商的工程文章

书里引用的厂商工程文章（以 Anthropic 为主）都注明了日期，读的时候把它们当作某个时间点上的一种做法：

| 时间 | 文章 | 核心观点 |
|---|---|---|
| 2024-09 | [Introducing Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval) | 给每块加上下文再建索引 |
| 2024-11 | [A statistical approach to model evaluations](https://www.anthropic.com/research/statistical-approach-to-model-evals) | 分数带标准误，按组聚类，配对比较 |
| 2024-12 | [Building effective agents](https://www.anthropic.com/research/building-effective-agents) | 先用最简单的形态 |
| 2025-06 | [How we built our multi-agent research system](https://www.anthropic.com/research/multi-agent-research-system) | 并行调研，token 约是对话的 15 倍 |
| 2025-09 | [Effective context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)；[Writing effective tools](https://www.anthropic.com/research/writing-effective-tools-for-agents) | 最小的高信号上下文；为 Agent 设计工具 |
| 2025-10 | Agent Skills；Beyond permission prompts | 技能三层加载；先划沙箱边界 |
| 2025-11 | Advanced tool use；[Effective harnesses for long-running agents](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents) | 工具搜索、用代码调工具；功能清单交接 |
| 2026-01 | [Demystifying evals for AI agents](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) | 评测的基本概念和起步规模 |
| 2026-02 | C compiler with parallel Claudes；Infrastructure noise | 测试当裁判的并行；资源配置让成绩差 6 个点 |
| 2026-03 | Harness design for long-running apps；Claude Code auto mode | 干活和评审分开；分类器代替审批 |
| 2026-04 | Scaling Managed Agents；Claude Code quality postmortem | 会话、harness、沙箱解耦；harness 的改动也会让效果变差 |
| 2026-04 | Seeing like an agent；Prompt caching is everything | 加工具的门槛要高；harness 围着缓存设计 |
| 2026-05 | How we contain Claude across products | 风险 = 可能性 × 波及范围；白名单就是授权 |
| 2026-06 | Dynamic workflows in Claude Code | 模型当场写 workflow，对付做一半、偏爱自己、忘目标 |
| 2026-07 | The new rules of context engineering | 删掉八成系统提示词；新模型少给例子和硬规则 |
| 2026-09 | Automating eval design and hillclimbing | 好评测集的四个特征；爬坡别改出只对评测有用的东西 |
| 2026-10 | When to fold subagents；Agent automations | 按上下文拆，能并回主循环就并；定时 Agent 的读写规矩 |
| 2026-11 | Agent memory；Strong safety evaluations；Automated red-teaming | 记忆分层；安全评测怎么做；自动红队 |
| 2026-11 | Claude Code verification；Multi-agent teams with Fable 5.2；Which model | 检查放在改动够不着的地方；千个 Agent 靠共享数据库和程序裁判；先调强度再换模型 |

读的时候注意两点：

- **数字多是内部测的。** 样本不大、外人无法复现，说明方向，不是定论，要用自己的评测再验证。
- **后来的文章会修正前面的。** 2025 年的沙箱文章认为注入即使成功也会被关在沙箱里；2026 年的文章披露了一次从白名单域名外发数据的事故，把白名单重新看成一种授权。
