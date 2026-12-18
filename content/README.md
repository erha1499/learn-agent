# Agent 学习手册：基础、工程、评测和面试

## 导读

先看出行助手怎样在预算内安排一次天津之行。

![一句话交给 Agent：模型决定先查航班，查酒店超时后又查了一次，算完预算给出结论；同一句话问 3 遍，第 3 遍为了上午到破了预算](img/guide-run.svg)

第一次，酒店查询超时了。助手重查后找到一套符合预算的方案。同样的请求问了三遍，第三遍却为了上午到超出了预算。

这就是一个 **Agent**。模型决定下一步做什么，程序执行后把结果交还给模型，直到它给出答案。

模型以外的部分，循环、工具、权限、上下文，叫 **harness**。这本书讲两件事：

- **Agent 工程**：把 harness 搭好，让一个会答错的模型可靠地干活；
- **Agent 评测**：用数据回答它到底好不好、改了有没有变好。

全书用同一个模拟出行场景讲解。航班、酒店和天气数据固定，实验结果已经整理在文中，直接往下读就可以。

### 从哪读

会 Python、调过大模型 API 就能读。统计只在用到时交代，不推公式。[查看交互式学习路线图 →](#roadmap)

| 你现在 | 从哪读 |
|---|---|
| 只会调模型 API | 第一部分，按顺序（全部路线） |
| 想把 Agent 搭好并补齐工程机制 | 第一、二部分（搭建路线，01–16） |
| 手上有 Agent，专注评测和上线 | 单元二、四、十六 → 第三、四部分（评测上线路线） |
| 准备技术面试 | 第一部分 → 单元十七 → 第五部分（面试路线） |

### 第一部分 Agent 基础

写给会 Python、调过大模型 API 的读者。导读里那次天津出行任务，助手自己查航班、重查酒店、算预算并给出推荐——这一部分把那次运行拆开重做一遍：从单次调用出发，依次补上工具调用、Agent 循环、流程分工、Harness 护栏，最后拆开一个真实的 Coding Agent。

| 单元 | 讲什么 |
|---|---|
| [一 大模型调用](01-llm-basics.md) | 为什么模型不记事，多轮运行为何主要花在输入上 |
| [二 随机性和幻觉](02-randomness-and-hallucination.md) | 为什么同一句话问几遍会变，输出为何要由程序查 |
| [三 工具调用](03-tool-calling.md) | 模型只说调什么，程序怎样接上真实查询 |
| [四 Agent 循环](04-agent-loop.md) | 怎样把模型和工具接成循环，让助手自己决定下一步 |
| [五 Agent 和 Workflow](05-agent-and-workflow.md) | 什么时候把步骤写死，什么时候交给模型决定 |
| [六 Harness](06-harness.md) | 怎样在循环四个位置加护栏，拦住编参数、刷屏和瞎猜 |
| [七 Coding Agent](07-coding-agent.md) | 几十轮长任务里，循环外还要挂哪些机制 |

### 第二部分 Agent 工程

写给读完第一部分、或已经用框架搭过 Agent 的读者。把单元六的出行助手交给真实业务后，它会依次撞上三层工程难题：接口与能力（调用、工具、技能）、信息与正确性（上下文、RAG、验证、多 Agent）、安全与线上运行（防注入、恢复、并发、网关）。这一部分逐个讲清做法、代价和取舍。

| 单元 | 讲什么 |
|---|---|
| [八 调用工程](08-calling-engineering.md) | 怎样把单次调用调稳、调省、按步开思考 |
| [九 工具和 MCP](09-tools-and-mcp.md) | 工具出错怎么指路，几十个第三方工具怎么管 |
| [十 技能和 A2A](10-skills-and-a2a.md) | 什么时候写成按需技能，什么时候整件事交给别的 Agent |
| [十一 上下文和记忆](11-context-and-memory.md) | 对话变长怎么压缩不丢约束，跨会话记忆记什么 |
| [十二 RAG](12-rag.md) | 怎样接入公司内部文档，检索和生成为何要分开评 |
| [十三 验证](13-verification.md) | 做完不等于做对，怎样把检查放在 Agent 改不到的地方 |
| [十四 多 Agent](14-orchestration.md) | 什么时候值得拆成多 Agent，怎样防止信息断开 |
| [十五 安全](15-security.md) | 模型会被外部内容骗，怎样让它被骗也做不成坏事 |
| [十六 走向生产](16-production.md) | 下单请求中途崩了、并发来了、接口慢了怎么扛 |

### 第三部分 Agent 评测

写给手上已有 Agent、要回答“改动有没有变好”的读者（前置只需单元二和单元四）。团队准备发布新版出行助手：酒店超时会自动重试，仍查不到就转人工。为了决定这次能不能发，这一部分用这次发布决定串起选题、打分、评委、噪声判断、红队和线上监控。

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

写给要把 Agent 交给真实用户的读者（默认有后端部署、日志和 CI 经验）。这一部分沿着“值不值得做 → 怎么跑得稳 → 改动敢不敢发 → 发完怎么越改越好”四道上线决定，把出行助手落到 `examples/skeleton/` 这个只用标准库、五百多行的可运行骨架上。

| 单元 | 讲什么 |
|---|---|
| [二十四 立项](24-kickoff.md) | 写代码前先量最简单方案，把答错代价和标准写在一页上 |
| [二十五 搭骨架](25-skeleton.md) | 怎样用事件日志、租约和队列让骨架抗崩抗高峰 |
| [二十六 上线](26-shipping.md) | 改提示词和换模型过同一道门禁，怎样灰度和回滚 |
| [二十七 上线以后](27-after-launch.md) | 上线两周如何发现、分诊、修复并验证是否真改善 |

### 第五部分 面试专题

写给准备 Agent 相关岗位面试的读者（建议先读第一部分）。把全书按面试的追问方式重新收拢，补上前面未展开但常考的两块——模型侧（能力来源、微调与选型）和系统设计五步法，最后附按 545 篇真实面经频率排的高频速查。

| 单元 | 讲什么 |
|---|---|
| [二十八 模型侧](28-model-side.md) | 判断力来自训练，什么时候微调、怎么选模型 |
| [二十九 系统设计题](29-system-design.md) | 先问清任务和出错代价，五步推出架构、评测与上线 |
| [三十 高频题速查](30-interview-cheatsheet.md) | 按 545 篇真实面经频率排的高频题速查 |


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
