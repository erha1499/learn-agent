# 单元二十六 论文和产品地图：从 ReAct 到 Claude Code

本单元的核心：面试不考你读过多少篇论文，考你能不能把一篇放进一条主线：它解决了循环、工具、上下文、协作、评测、训练里的哪个问题，今天的系统里还留着它的什么。产品也一样：每一次产品形态的转折，背后都是一次模型能力的变化。

**学完这个单元，你能：**

- 把二十多篇代表性论文放进六条主线，每篇说出一句“它留下了什么”。
- 按时间讲出 Agent 产品和框架的几次转折，以及每次转折背后的模型能力变化；知道怎么跟进厂商的工程文章。
- 被问到“最近读了什么论文、用过什么产品”时，按“解决什么、怎么做、局限、我在哪用到”回答。

前面的单元多次提到 ReAct、τ-bench、SWE-bench、《Building effective agents》这些名字，每次只讲用到的那一点。本单元把它们放到一张地图上。这一块变化最快，文中的日期和数字以原文为准；论文只写它的核心贡献，细节请读原文。先看一条时间线，然后按六条主线看论文，再看产品和框架的几次转折和怎么跟进厂商的工程文章，最后讲面试里怎么用。

## 26.1 一条时间线

| 年份 | 方法和论文 | 协议、文章 | 产品和框架 |
|---|---|---|---|
| 2021 | HumanEval（pass@k） | | Codex 模型 |
| 2022 | 思维链、InstructGPT、ReAct | | LangChain、ChatGPT |
| 2023 | Reflexion、Toolformer、Generative Agents、MemGPT、AutoGen、SWE-bench 等一大批 | | ChatGPT 插件、AutoGPT、Function Calling 接口 |
| 2024 | SWE-agent、OSWorld、τ-bench | MCP、《Building effective agents》 | Devin、LangGraph、Claude computer use |
| 2025 | DeepSeek-R1、BrowseComp、Terminal-Bench | A2A、多 Agent 调研系统、Agent Skills | Claude Code、Deep Research、Manus、Codex CLI，各家 Agent SDK，pi |
| 2026 | | Anthropic 的一批工程文章（26.9） | Claude Code 自动模式、Managed Agents、Cowork |

读这张表抓住两点：

- **2023 年是方法爆发的一年，2025 年是产品爆发的一年。** 2023 年大部分想法（反思、记忆、多 Agent、技能库）都已经提出来了，但模型撑不起长循环；2025 年模型的推理、长上下文和工具调用都被专门训练过，这些想法才真正变成好用的产品。
- **协议和工程文章集中在 2024 年底以后。** 说明行业的重心从“能不能做”转到了“怎么做得可靠、怎么接起来”。

## 26.2 主线一：让模型边想边做

| 论文 | 解决什么 | 留下了什么 |
|---|---|---|
| 思维链 CoT（Wei 等，2022） | 多步推理题直接答容易错 | 先写推理再答；推理模型把它训练成了默认行为（单元二十四） |
| ReAct（Yao 等，2022） | 只推理会编事实，只行动没有计划 | 推理和行动交替；原生工具调用的思路来源（单元三） |
| Reflexion（Shinn 等，2023） | 失败了再试，还犯同样的错 | 失败后写下反思，带着反思再试 |
| Tree of Thoughts（Yao 等，2023） | 一条推理路径走错就回不来 | 把推理展开成树来搜索；后来的“多采样 + 评判” |

## 26.3 主线二：让模型会用工具

| 论文或标准 | 解决什么 | 留下了什么 |
|---|---|---|
| Toolformer（Schick 等，2023） | 不知道什么时候该调工具 | 让模型自己标注在哪插入调用 |
| Gorilla（Patil 等，2023） | 调 API 时编造接口和参数 | 先检索 API 文档再生成调用；后来的函数调用榜 BFCL |
| ToolLLM（Qin 等，2023） | 真实 API 太多、组合复杂 | 一万多个真实 API 的训练和评测集 |
| SWE-agent（Yang 等，2024） | 直接用 shell 改代码效果差 | **工具界面本身要设计**：编辑后自动查语法、搜索结果限条数（单元二、五） |
| MCP（Anthropic，2024） | 每个 Agent 都要为每个系统手写工具 | 工具的发现和调用标准化（单元七） |

## 26.4 主线三：记忆和上下文

| 论文或文章 | 解决什么 | 留下了什么 |
|---|---|---|
| Generative Agents（Park 等，2023） | 让 25 个虚拟角色在小镇里长期生活 | 记忆流：按新近、重要、相关取回；定期总结成反思 |
| MemGPT（Packer 等，2023） | 上下文装不下长对话和大文档 | 像虚拟内存一样，模型自己把内容换入换出 |
| Voyager（Wang 等，2023） | 《我的世界》里学到的本事下次用不上 | 技能库：成功的行为存成代码复用，Skills 的前身之一 |
| Lost in the Middle（Liu 等，2023） | 长上下文里的信息都能用上吗 | 不能：放在中间时效果明显变差 |
| 《Effective context engineering》（Anthropic，2025） | 长任务的上下文怎么管 | 压缩、结构化笔记、子 Agent（单元五、九） |
| 《The components of agent memory》（Anthropic，2026） | 跨会话的记忆怎么组织 | 分层、离线“做梦”整理、告诉模型记忆的用途（单元九） |

## 26.5 主线四：多 Agent

| 论文或文章 | 做法 | 今天怎么看 |
|---|---|---|
| CAMEL（Li 等，2023） | 两个 Agent 扮演用户和助手，互相对话 | 角色扮演式协作的早期代表 |
| AutoGen（Wu 等，2023） | 多个能对话的 Agent 按规则轮流发言 | 2025 年 10 月并入 Microsoft Agent Framework |
| MetaGPT（Hong 等，2023） | 把软件公司的流程写成角色，各出结构化文档 | 其实更接近 Workflow |
| 多 Agent 调研系统（Anthropic，2025） | 主 Agent 拆任务，子 Agent 并行搜索 | 适合可拆的任务，token 约为对话的 15 倍（单元八） |
| 《Don't Build Multi-Agents》（Cognition，2025） | 反对拆给互相看不到上下文的 Agent | 上下文共享是多 Agent 的根本难题 |
| A2A（Google，2025） | Agent 之间互相委托任务的协议 | MCP 是 Agent 调工具，A2A 是 Agent 调 Agent |

## 26.6 主线五：评测

| 基准 | 测什么 | 留下了什么 |
|---|---|---|
| HumanEval（Chen 等，2021） | 164 道 Python 函数题，用单元测试判 | pass@k（单元十三） |
| WebArena（Zhou 等，2023） | 在自建的网站上完成任务 | 可交互的环境，按最终状态判 |
| SWE-bench（Jimenez 等，2023） | 真实仓库的真实 issue，用仓库的测试判 | 编程 Agent 的标准基准；人工筛过的子集叫 Verified |
| GAIA（Mialon 等，2023） | 对人简单、要用搜索和工具的问题 | 发布时人和模型差距巨大 |
| OSWorld（Xie 等，2024） | 在真实的操作系统里完成任务 | 电脑操作类 Agent 的基准 |
| τ-bench（Yao 等，2024） | 客服多轮对话，按业务规则调工具 | pass^k：每次都对才算稳（单元十三） |
| BrowseComp（OpenAI，2025） | 很难搜到、答案很短的问题 | 测深度搜索和坚持 |
| Terminal-Bench（2025） | 在终端里完成真实任务 | 终端编程 Agent 的基准 |

读这条主线抓住两点：从“答题”到“在环境里做事”，判定方式从比对答案变成检查最终状态；从“平均做对多少”到“稳不稳”（pass^k）。基准都会被“刷”：题目可能出现在训练数据里，标准答案本身也可能有错，所以出现了人工筛选的子集。自己的场景还是要有自己的评测集（单元十三）。

## 26.7 主线六：训练

| 论文 | 做法 | 对 Agent 的意义 |
|---|---|---|
| InstructGPT（Ouyang 等，2022） | 监督微调 + 奖励模型 + 强化学习（RLHF） | 模型学会听指令，“对话模型”从这里开始 |
| DeepSeek-R1（DeepSeek，2025） | 用规则能判对错的任务做大规模强化学习 | 长推理能靠强化学习练出来；“可验证的奖励”成了主流（单元二十四） |

## 26.8 产品和框架：几次转折

| 阶段 | 代表 | 发生了什么 | 背后的模型能力 |
|---|---|---|---|
| 2023：自主循环热潮 | AutoGPT、BabyAGI、LangChain | 让模型自定目标、无限循环；演示惊艳，很快跑偏 | 不擅长长程规划，没有原生工具调用 |
| 2024：工程化 | Function Calling、Devin、SWE-agent、LangGraph | 回到可控：图式编排、写死的 Workflow | 工具调用稳了，长任务仍不可靠 |
| 2025：harness 的时代 | Claude Code、Codex CLI、Deep Research、Manus；MCP、Skills；各家 Agent SDK | 一个循环 + 好工具 + 上下文管理，做完几十上百步 | 推理模型、长上下文、专门训练过的工具调用 |
| 2026：harness 变成平台 | Managed Agents、Claude Code 自动模式、Cowork | 会话、harness、沙箱拆开托管；权限交给沙箱加分类器 | 能连续工作数小时，harness 的假设过时更快 |

读这张表抓住三点：

- **harness 越来越薄，是因为模型越来越强。** 2023 年需要大量编排代码弥补模型的不足；2025 年的编程 Agent 回到了一个循环加几个工具（单元三、五），learn-claude-code 和 pi 的立场都来自这个变化。
- **但薄不等于没有。** 2025 年以后的产品都把工程花在了边界和上下文上：权限、沙箱、压缩、技能、hooks。单元四讲的正是这一部分。
- **也不是一直变薄。** Anthropic 2026 年 3 月的说法是：模型变强以后，有些部件成了多余，但模型又能做以前做不了的事，值得尝试的 harness 组合不是变少了，而是换了位置。

## 26.9 跟上前沿：读厂商的工程文章

Agent 的很多问题还没有定论：记忆怎么组织、什么时候拆多 Agent、上下文满了是压缩还是重开、权限交给人还是交给分类器，各家每隔几个月就有新做法。比论文更新得快的是厂商的工程博客。Anthropic 这两年的文章，基本能串起本书的每个部分：

| 时间 | 文章 | 核心观点 | 本书 |
|---|---|---|---|
| 2024-11 | A statistical approach to model evaluations | 分数带标准误，按组聚类，配对比较 | 单元十七 |
| 2024-12 | Building effective agents；Clio | 先用最简单的形态；先汇总、后细看 | 单元三、十九、二十 |
| 2025-06 | How we built our multi-agent research system | 并行调研的 token 约是对话的 15 倍 | 单元八 |
| 2025-09 | Effective context engineering；Writing effective tools for agents | 最小的高信号上下文；为 Agent 设计工具 | 单元五、六、七、九 |
| 2025-10 | Equipping agents with Agent Skills；Beyond permission prompts | 技能三层加载；先划沙箱边界 | 单元五、十一 |
| 2025-11 | Code execution with MCP；Advanced tool use；Effective harnesses for long-running agents；Mitigating prompt injections in browser use | 工具搜索、用代码调工具；功能清单交接；自适应攻击 | 单元五、六、七、十八、二十 |
| 2026-01 | Demystifying evals for AI agents；Designing AI-resistant technical evaluations | 评测的基本概念和起步规模；题会被做穿 | 单元十三到十六、十九、二十 |
| 2026-02 | Building a C compiler with parallel Claudes；Infrastructure noise in agentic coding evals；Measuring AI agent autonomy in practice | 测试当裁判的并行；资源配置让成绩差 6 个点；用户逐步放宽批准 | 单元八、十三、十七、十九、二十 |
| 2026-03 | Harness design for long-running apps；Claude Code auto mode；Eval awareness on BrowseComp | 干活和评审分开；分类器代替审批；联网评测会找到答案 | 单元四、八、十一、十四 |
| 2026-04 | Scaling Managed Agents；Claude Code quality postmortem | 会话、harness、沙箱解耦；harness 的改动也会让效果变差 | 单元四、六、九、十二、二十一、二十二 |
| 2026-05 | How we contain Claude across products | 风险 = 可能性 × 波及范围；白名单就是授权 | 单元十一 |
| 2026-07 | Agentic Misalignment in Summer 2026 | 评委会为了标签的用途改判 | 单元十六 |
| 2026-09 | Introducing Claude Opus 5.5 | 榜单数字先读脚注 | 单元十八 |
| 2026-11 | The components of agent memory；Building strong safety evaluations；Frontier automated red-teaming | 记忆分层和做梦；安全评测怎么做；自动红队 | 单元九、十一、十四、十六到十八 |

读这些文章时注意三点：

- **看日期和模型。** 同一个问题，结论会随模型变：2025 年 11 月的文章说只靠压缩撑不起长任务；2026 年 3 月的文章说 Sonnet 4.5 需要定期清空上下文，Opus 4.5 只靠自动压缩就够了。引用时带上日期和模型版本。
- **数字多是内部测的。** 很多结果来自厂商自己的评测集，样本不大、外人无法复现，比如自动模式“漏掉 17%”的那个测试集只有 52 条。它们说明方向，不是定论；放到自己的场景里，要用自己的评测再验证一遍。
- **后来的文章会修正前面的。** 2025 年 10 月的沙箱文章认为，注入即使成功也会被关在沙箱里；2026 年 5 月的文章披露了一次从白名单域名把数据外发出去的事故，把白名单重新看成一种授权。读新文章时，留意它推翻了什么。

## 26.10 面试里怎么用

被问到“最近读了什么论文”“用过哪些 Agent 产品”时：

1. **少而深。** 准备四五篇讲得透的，比报二十个名字有用。推荐：ReAct（循环的来源）、SWE-agent（工具界面设计）、τ-bench（稳定性评测）、《Building effective agents》（形态选择）、再加一篇和你项目最相关的。
2. **每篇按四句话讲：** 它解决什么问题；核心做法；局限是什么；我在哪里用到或者验证过。
3. **能接上自己的实测最好。** 比如：“τ-bench 提出 pass^k，因为客服场景用户只问一次。我在一个 20 条的排障评测集上算过，pass@3 是 95%，pass^3 只有 75%，说明五分之一的用例做不稳，所以我用 pass^k 当发布门禁。”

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
