# 单元二十七 论文和产品

面试不考你读过多少篇论文，考你能不能把一篇放进一条主线：它解决了循环、工具、上下文、协作、评测、训练里的哪个问题，今天的系统里还留着它的什么。产品也一样：每一次产品形态的转折，背后都是一次模型能力的变化。

前面的单元多次提到 ReAct、τ-bench、SWE-bench 这些名字，每次只讲用到的那一点。本单元把它们放到一张地图上。这一块变化最快，日期和数字以原文为准。

## 27.1 时间线

| 年份 | 方法和论文 | 产品、协议和文章 |
|---|---|---|
| 2021 | HumanEval（pass@k） | Codex 模型 |
| 2022 | 思维链、InstructGPT、ReAct | LangChain、ChatGPT |
| 2023 | Reflexion、Toolformer、Generative Agents、MemGPT、AutoGen、SWE-bench | ChatGPT 插件、AutoGPT、Function Calling 接口 |
| 2024 | SWE-agent、OSWorld、τ-bench | MCP、《Building effective agents》、Devin、LangGraph |
| 2025 | DeepSeek-R1、BrowseComp、Terminal-Bench | Claude Code、Deep Research、Codex CLI、A2A、Agent Skills、各家 Agent SDK |
| 2026 | | Managed Agents、Claude Code 自动模式、Anthropic 的一批工程文章 |

2023 年是方法爆发的一年：反思、记忆、多 Agent、技能库都已经提出来了，但模型撑不起长循环。2025 年是产品爆发的一年：推理、长上下文和工具调用都被专门训练过，这些想法才真正变成好用的产品。

## 27.2 边想边做

| 论文 | 解决什么 | 留下了什么 |
|---|---|---|
| 思维链（2022） | 多步推理题直接答容易错 | 先写推理再答；推理模型把它训练成了默认行为 |
| ReAct（2022） | 只推理会编事实，只行动没有计划 | 推理和行动交替；原生工具调用的思路来源 |
| Reflexion（2023） | 失败了再试，还犯同样的错 | 失败后写下反思，带着反思再试 |
| Tree of Thoughts（2023） | 一条推理路径走错就回不来 | 把推理展开成树来搜索 |

## 27.3 工具

| 论文或标准 | 解决什么 | 留下了什么 |
|---|---|---|
| Toolformer（2023） | 不知道什么时候该调工具 | 让模型自己标注在哪插入调用 |
| Gorilla（2023） | 调 API 时编造接口和参数 | 先检索 API 文档再生成调用 |
| SWE-agent（2024） | 直接用 shell 改代码效果差 | **工具界面本身要设计**：编辑后自动查语法、搜索结果限条数 |
| MCP（2024） | 每个 Agent 都要为每个系统手写工具 | 工具的发现和调用标准化 |

## 27.4 记忆和上下文

| 论文或文章 | 解决什么 | 留下了什么 |
|---|---|---|
| Generative Agents（2023） | 让虚拟角色在小镇里长期生活 | 记忆流：按新近、重要、相关取回 |
| MemGPT（2023） | 上下文装不下长对话 | 像虚拟内存一样，模型自己把内容换入换出 |
| Voyager（2023） | 学到的本事下次用不上 | 技能库：成功的行为存成代码复用，Skills 的前身之一 |
| Lost in the Middle（2023） | 长上下文里的信息都能用上吗 | 不能：放在中间时效果明显变差 |
| Anthropic 的上下文和记忆文章（2025、2026） | 长任务的上下文、跨会话的记忆怎么管 | 压缩、笔记、子 Agent；记忆分层和离线整理 |

## 27.5 多 Agent

| 论文或文章 | 做法 | 今天怎么看 |
|---|---|---|
| AutoGen（2023） | 多个能对话的 Agent 按规则轮流发言 | 后来并入 Microsoft Agent Framework |
| MetaGPT（2023） | 把软件公司的流程写成角色 | 其实更接近 Workflow |
| Anthropic 多 Agent 调研系统（2025） | 主 Agent 拆任务，子 Agent 并行搜索 | 适合可拆的任务，token 约为对话的 15 倍 |
| Cognition《Don't Build Multi-Agents》（2025） | 反对拆给互相看不到上下文的 Agent | 上下文共享是多 Agent 的根本难题 |
| A2A（2025） | Agent 之间互相委托任务的协议 | MCP 是 Agent 调工具，A2A 是 Agent 调 Agent |
| Anthropic《When to fold subagents》（2026） | 企业部署里把子 Agent 并回主循环，靠技能和工具按需加载 | 按上下文拆，别照着组织架构拆 |
| Anthropic 千个 Agent 的形式化证明（2026） | 1 个主管加 999 个帮手，共享数据库协作，证明检查器当裁判 | 程序能判对错、又拆得开的任务，规模才堆得上去 |

## 27.6 评测

| 基准 | 测什么 | 留下了什么 |
|---|---|---|
| HumanEval（2021） | 164 道 Python 函数题，用单元测试判 | pass@k |
| WebArena（2023） | 在自建的网站上完成任务 | 可交互的环境，按最终状态判 |
| SWE-bench（2023） | 真实仓库的真实 issue，用测试判 | 编程 Agent 的标准基准 |
| GAIA（2023） | 对人简单、要用搜索和工具的问题 | 发布时人和模型差距巨大 |
| OSWorld（2024） | 在真实的操作系统里完成任务 | 电脑操作类 Agent 的基准 |
| τ-bench（2024） | 客服多轮对话，按业务规则调工具 | pass^k：每次都对才算稳 |
| BrowseComp、Terminal-Bench（2025） | 深度搜索；终端里的真实任务 | |

两个变化：从“答题”到“在环境里做事”，判定方式从比对答案变成检查最终状态；从“平均做对多少”到“稳不稳”。基准都会坏（单元十九），自己的场景要有自己的评测集。

## 27.7 训练

| 论文 | 做法 | 对 Agent 的意义 |
|---|---|---|
| InstructGPT（2022） | 监督微调 + 奖励模型 + 强化学习（RLHF） | 模型学会听指令 |
| DeepSeek-R1（2025） | 用规则能判对错的任务做大规模强化学习 | 长推理能靠强化学习练出来（单元二十五） |

## 27.8 产品的几次转折

| 阶段 | 代表 | 发生了什么 | 背后的模型能力 |
|---|---|---|---|
| 2023 自主循环热潮 | AutoGPT、LangChain | 让模型自定目标、无限循环；演示惊艳，很快跑偏 | 不擅长长程规划，没有原生工具调用 |
| 2024 工程化 | Function Calling、Devin、LangGraph | 回到可控：图式编排、写死的 Workflow | 工具调用稳了，长任务仍不可靠 |
| 2025 harness 的时代 | Claude Code、Codex CLI、Deep Research；MCP、Skills | 一个循环 + 好工具 + 上下文管理，做完几十上百步 | 推理、长上下文、专门训练过的工具调用 |
| 2026 harness 变成平台 | Managed Agents、Claude Code 自动模式 | 会话、harness、沙箱拆开托管；权限交给沙箱加分类器 | 能连续工作数小时 |

- **harness 越来越薄，是因为模型越来越强。** 2025 年的编程 Agent 回到了一个循环加几个工具，learn-claude-code 和 pi 的立场都来自这个变化。
- **但薄不等于没有。** 2025 年以后的产品都把工程花在了边界和上下文上：权限、沙箱、压缩、技能、hooks。
- **也不是一直变薄。** 模型变强以后有些部件成了多余，但模型又能做以前做不了的事，值得尝试的 harness 组合换了位置。

## 27.9 厂商的工程文章

Agent 的很多问题还没有定论，各家每隔几个月就有新做法。比论文更新得快的是厂商的工程博客。Anthropic 这两年的文章，基本能串起本书的每个部分：

| 时间 | 文章 | 核心观点 |
|---|---|---|
| 2024-09 | Introducing Contextual Retrieval | 给每块加上下文再建索引 |
| 2024-11 | A statistical approach to model evaluations | 分数带标准误，按组聚类，配对比较 |
| 2024-12 | Building effective agents | 先用最简单的形态 |
| 2025-06 | How we built our multi-agent research system | 并行调研，token 约是对话的 15 倍 |
| 2025-09 | Effective context engineering；Writing effective tools | 最小的高信号上下文；为 Agent 设计工具 |
| 2025-10 | Agent Skills；Beyond permission prompts | 技能三层加载；先划沙箱边界 |
| 2025-11 | Advanced tool use；Effective harnesses for long-running agents | 工具搜索、用代码调工具；功能清单交接 |
| 2026-01 | Demystifying evals for AI agents | 评测的基本概念和起步规模 |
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

读这些文章时注意三点：

- **看日期和模型。** 同一个问题，结论会随模型变：Sonnet 4.5 需要定期清空上下文，Opus 4.5 只靠自动压缩就够了。引用时带上日期和模型版本。
- **数字多是内部测的。** 样本不大、外人无法复现。它们说明方向，不是定论，要用自己的评测再验证。
- **后来的文章会修正前面的。** 2025 年的沙箱文章认为注入即使成功也会被关在沙箱里；2026 年的文章披露了一次从白名单域名外发数据的事故，把白名单重新看成一种授权。工具例子也一样：2025-11 建议每个工具给几个调用例子，2026-07 说对新一代模型，例子反而会把它限制住。

## 27.10 面试里怎么用

被问到“最近读了什么论文”“用过哪些 Agent 产品”时：

1. **少而深。** 准备四五篇讲得透的：ReAct（循环的来源）、SWE-agent（工具界面设计）、τ-bench（稳定性评测）、《Building effective agents》（形态选择），再加一篇和你项目最相关的。
2. **每篇按四句话讲**：解决什么问题；核心做法；局限；我在哪里用到或验证过。
3. **能接上自己的实测最好。** 比如：“τ-bench 提出 pass^k，因为客服场景用户只问一次。我在一个 20 条的出行评测集上算过，pass@3 和 pass^3 差了一大截，所以我用 pass^k 当发布门禁。”

产品也一样：说你用过 Claude Code，最好能说出它的一个设计和你看到的效果，比如“它改文件用字符串替换，我测过比重写整个文件少了约三分之二的输出，也不会顺手改别的地方”。

## 自测

1. ReAct 解决了什么问题？今天的原生工具调用和它是什么关系？
2. SWE-agent 提出的“Agent-计算机接口”是什么意思？和本书里改文件用字符串替换有什么联系？
3. Generative Agents、MemGPT、Voyager 分别用什么办法处理“记忆”？哪一个是今天 Skills 的前身？
4. Lost in the Middle 发现了什么？对上下文工程意味着什么？
5. 从 HumanEval 到 τ-bench，Agent 评测发生了哪两个变化？
6. Agent 产品经历了哪几个阶段？为什么 2025 年的编程 Agent 反而回到了“一个简单循环”？
7. 面试时怎么讲一篇论文？用 τ-bench 举一个例子。
8. 读厂商的工程文章时要注意哪三点？举一个后来的文章修正前面文章的例子。
