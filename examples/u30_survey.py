"""单元三十 · 面经里问什么：牛客上 2026 年的 Agent 面经，每道题有几篇问到？

来源是一份公开的牛客面经汇总（1390 篇，2026 年 1 到 11 月，汇总者已经去掉付费专栏、二手整理和更早的帖子），
用飞书导出成 Markdown。原文带发帖人的学校等信息，不放进仓库；这里只放统计规则，录下的结果只有数字。

做法：
  1. 按“### 【公司 编号】标题”切成一篇篇面经，每行一道题；
  2. 一篇里 agent、智能体、MCP、ReAct、Function Call、工具调用、Harness、LangGraph、A2A、Skill 这些词出现两次以上，算 Agent 面经；
  3. 把问法相近的题归成一道“标准题”（规则在 RULES 里，每条都抽原话核对过），数 Agent 面经里有几篇问到；
     有些规则容易撞上后端八股（Redis、分布式锁、短链设计），要求同一句里还出现 Agent、模型、工具这类词；
  4. 按发帖或面试月份分成两组（1 至 6 月和 7 至 11 月），比每道题的占比。

    python examples/u30_survey.py 汇总文档.md     # 从汇总文档重新统计
    python examples/u30_survey.py --replay       # 读录下的结果
"""
import json
import os
import re
import sys
from collections import defaultdict

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", "u30_survey.json")
AGENT = re.compile(r"agent|智能体|mcp|react\b|function[ _-]?call|工具调用|tool[ _]?call|harness|langgraph|a2a|多智能体|skill", re.I)
CTX = re.compile(r"agent|智能体|模型|llm|ai|tool|工具|token|prompt|提示词|rag|mcp|skill|推理|生成|检索|向量|上下文|记忆|对话|助手|客服|评测|langgraph", re.I)
AGX = re.compile(r"agent|智能体|worker|工具|模型", re.I)

# (分组, 标准题, 匹配的正则, 排除的正则)；分组后面带 @ctx 的，同一句里还要有 CTX 的词，带 @agent 的要有 AGX 的词
RULES = [
    ("概念", "Agent 是什么、由哪些部分组成", r"什么是\s*agent|(理解|看待).{0,6}agent(?!\s*harness)|agent\s*(是什么|由什么|包括哪些|包含哪些|有哪些(核心)?(组件|模块))|agent.{0,8}(核心)?(组成|组件|模块拆解|核心模块)|拆解.{0,8}agent", None),
    ("概念", "Agent 和 Workflow（或普通问答/Chatbot）的区别、何时用哪个", r"(workflow|工作流).{0,25}(区别|对比|优缺点|差异|替代|vs|什么时候|选择)|(区别|对比|优缺点|差异|替代|vs).{0,15}(workflow|工作流)|(chatbot|问答系统|普通对话).{0,15}(区别|不同)|固定流程.{0,15}(替代|不行|能不能)", None),
    ("概念", "ReAct 的原理和运行过程", r"react(?!\s*(hooks?|组件|fiber|native|框架的|18|19|\.js))", r"前端|vue|hooks|虚拟\s*dom|fiber|jsx|usestate|useeffect"),
    ("概念", "ReAct 和 Plan-and-Execute 的区别、各自适用场景", r"plan.{0,4}(and|&|与|和|-|\s)?\s*-?\s*exe|plan[- ]?execute|plan\s*模式|replan|planner", None),
    ("概念", "Harness 是什么、包含哪些部分", r"harness", None),
    ("工具", "Function Calling 的原理和完整流程（模型怎么知道调哪个工具）", r"function[ _-]?call|tool[ _-]?call|工具调用.{0,8}(原理|流程|过程|怎么实现|如何实现|全流程)|(模型|大模型|llm).{0,10}(知道|决定|判断|选择).{0,8}(调用)?(哪个)?工具|底层如何调用工具", None),
    ("工具", "MCP 和 Function Calling 的区别、MCP 解决什么问题", r"mcp.{0,25}(function|fc\b|工具调用|tool\s*call|普通.{0,4}(工具|调用))|(function|fc\b|工具调用|tool\s*call).{0,25}mcp|mcp.{0,12}(解决|优势|好处|意义|为什么|作用)", None),
    ("工具", "MCP 是什么、协议和通信方式", r"什么是\s*mcp|mcp\s*(是什么|协议|的通信|通信|传输|server|client|服务端|客户端|调用过程|怎么实现|如何实现|原理)|了解\s*mcp|stdio|streamable", None),
    ("工具", "Skill 是什么、怎么加载执行、和 MCP 的边界", r"skill", None),
    ("工具", "Skill 和 MCP、工具、Workflow 的边界", r"skill.{0,30}(mcp|function|tool|工具|workflow|工作流|子\s*agent|subagent).{0,25}(区别|边界|必要|什么时候|选择|定位|对比|替代|vs|不同|关系|优缺点)|(mcp|function|tool|工具|workflow|工作流|子\s*agent|subagent).{0,25}skill.{0,25}(区别|边界|必要|什么时候|选择|定位|对比|替代|vs|不同|关系|优缺点)|(区别|边界|对比|选择).{0,10}(skill.{0,15}mcp|mcp.{0,15}skill)", None),
    ("工具", "Skill 怎么被选中、怎么加载", r"skill.{0,25}(选|筛|触发|加载哪|路由|router|匹配|召回|命中|调用方式|怎么调用|何时|什么时候|渐进|按需)|(选|筛|触发|加载|匹配|召回).{0,10}skill", None),
    ("工具", "一个 Skill 好不好怎么评", r"skill.{0,25}(评测|评估|评价|测试|好不好|效果|好的|质量)|(评测|评估|评价|判断).{0,15}skill", None),
    ("工具", "工具很多时怎么选、怎么检索、怎么不撑爆上下文", r"(工具|tool|mcp|skill|技能).{0,15}(太多|过多|很多|多了|几十|上百|几百|数量|膨胀)|(工具|tool|mcp|skill).{0,6}(检索|路由|选择|筛选|发现)|(选择|选对|选错).{0,4}(工具|tool)|(几十|上百|几百|大量).{0,8}(工具|tool|mcp|skill)", None),
    ("工具", "工具参数填错、不调工具、调用失败或超时怎么办", r"参数.{0,10}(错|编|幻觉|准确|不对|规范|校验|含义)|(工具|tool|mcp).{0,10}(失败|报错|异常|超时|出错)|调用失败|不调(用)?工具|该调工具|调用.{0,6}可靠", None),
    ("工具", "工具（描述、粒度、返回值）怎么设计", r"(工具|tool).{0,6}(设计|描述|粒度|返回|description|协议)|description", None),
    ("循环", "Agent Loop 怎么实现、什么时候停", r"agent\s*loop|(循环|loop).{0,10}(怎么|如何)?(实现|执行|设计|运转)|终止条件|停止条件|退出条件|(什么时候|何时|哪些条件下?).{0,6}(结束|停止|终止|停)|出口", None),
    ("循环@ctx", "死循环、反复调同一个工具、无限推理怎么防", r"死循环|无限(循环|调用|推理|检索|增长)|反复(调用|执行|检索)|重复调用|跑飞|最大(轮|步|次|迭代)", r"spring|循环依赖"),
    ("循环@ctx", "长任务的取消、中断、断点恢复", r"取消|中断|(点击|用户).{0,4}停止|停止.{0,6}任务|断点|恢复|checkpoint|宕机|挂了", r"spring|事务"),
    ("上下文", "上下文越来越长 / 超出窗口怎么办，压缩怎么做", r"上下文.{0,12}(超|过长|超出|溢出|爆|膨胀|越来越|窗口|无限|限制|长度)|(上下文|记忆|对话|会话|历史).{0,6}压缩|压缩.{0,6}(上下文|记忆|对话|历史)|上下文压缩|摘要压缩|滑动窗口|滑窗|token.{0,8}(超|过多|太多|爆)", r"状态压缩|图片|视频|gzip"),
    ("上下文", "上下文工程是什么", r"上下文工程|context\s*engineering", None),
    ("记忆", "长短期记忆怎么设计、存什么、怎么取", r"(长期|短期|长短期|跨会话|分层|三层).{0,4}记忆|记忆.{0,10}(设计|实现|分类|分层|存储|模块|系统|机制|召回|检索|读取|抽取|提取)|agent\s*memory|memory\s*(模块|机制|设计|分类)", r"memory\s*leak|内存"),
    ("记忆", "记忆和当前指令冲突、记忆的更新和遗忘", r"记忆.{0,25}(冲突|矛盾|遗忘|删除|更新|过期|错误)|(冲突|矛盾).{0,15}记忆|历史.{0,12}冲突", None),
    ("RAG", "RAG 的完整流程", r"rag.{0,10}(流程|是什么|原理|链路|架构|pipeline|怎么做|实现)|什么是\s*rag|介绍.{0,6}rag", None),
    ("RAG", "文档分块（chunk）策略", r"分块|chunk|切分|切片", r"分片上传|大文件"),
    ("RAG", "混合检索、BM25 和向量检索的配合", r"bm25|混合检索|多路召回|关键词检索|稀疏(向量|检索)|全文检索", None),
    ("RAG", "Rerank 的作用和原理", r"rerank|重排", None),
    ("RAG", "召回不准 / RAG 效果怎么优化", r"召回.{0,10}(不准|不好|低|差|优化|提升|改进|效果)|检索.{0,10}(不准|效果|优化|质量|提升)|rag.{0,15}(优化|改进|效果|提升)", None),
    ("RAG", "RAG 和检索怎么评测", r"rag.{0,15}(评估|评测|指标|work)|(评估|评测).{0,12}(rag|检索|召回|知识库)|ragas|recall@|mrr|ndcg|召回率", None),
    ("RAG", "向量库和向量相似度", r"向量(库|数据库)|milvus|faiss|余弦|相似度计算|距离(计算)?的?方法|embedding\s*模型|向量化", None),
    ("RAG", "Agentic RAG、GraphRAG", r"agentic\s*(rag|search)|graph\s*rag|知识图谱", None),
    ("多Agent", "为什么要用多 Agent、和单 Agent 比的利弊", r"(单|一个|single)[- ]?\s*agent.{0,25}(多|multi)|(多|multi)[- ]?\s*agent.{0,25}(单|single|优势|好处|收益|为什么|代价|缺点|劣势|适合|什么场景)|为什么.{0,10}(多|multi)[- ]?\s*agent|agent\s*\+\s*多", None),
    ("多Agent", "多 Agent 怎么通信、共享或隔离上下文、谁来编排", r"(agent|智能体).{0,6}(之间|间).{0,10}(通信|协作|共享|传递|交互)|上下文.{0,4}(共享|隔离|污染|传递)|(子|sub)[- ]?\s*agent.{0,15}(上下文|拿到|继承)|主\s*agent|master|supervisor|编排\s*agent|多\s*agent.{0,10}(协作|协同|通信|编排|交互)", None),
    ("多Agent@agent", "多个 Agent 并发操作同一资源、重复领取任务", r"(并发|同时).{0,15}(冲突|修改|抢|领取|操作同一|同一(份|个))|重复(领取|执行)|(多个|多).{0,6}agent.{0,10}(同一|冲突)", None),
    ("可靠性", "幻觉怎么发现、怎么降低", r"幻觉", None),
    ("可靠性", "结构化输出、JSON 格式不稳定", r"结构化输出|json.{0,10}(格式|输出|解析|schema|校验|约束|不稳定)|输出格式|格式.{0,6}(不稳定|错误|不对|约束)", None),
    ("可靠性", "怎么验证 Agent 做对了（校验、反思、验收）", r"(校验|验证|验收).{0,8}(结果|输出|agent|正确|是否)|(结果|输出).{0,8}(校验|验证|验收)|反思|reflection|critic|self[- ]?check|自我(纠错|检查|验证)|怎么知道.{0,8}(做对|完成|正确)", None),
    ("评测", "怎么评估一个 Agent 的效果", r"(评估|评测|衡量|评价|评判).{0,12}(agent|智能体|效果|系统|质量|好坏|好不好|输出|轨迹)|(agent|智能体).{0,10}(评估|评测|效果)|效果.{0,6}(怎么|如何)?(评估|衡量|证明|量化)|怎么证明.{0,10}(有效|效果|好)", r"显存|gpu|技术方案"),
    ("评测", "评测集从哪来、怎么标注", r"(评测|测试|评估)(集|数据|数据集|样本|用例).{0,10}(来源|从哪|怎么|如何|构建|标注|规模|多少)|(构建|搭建|造).{0,6}(评测集|测试集|数据集)|标注", None),
    ("评测", "用大模型当评委、和人工的一致性", r"judge|裁判|(大模型|llm|模型).{0,6}(打分|评分|评判|自动评估|当评委)|人工.{0,10}一致|一致性.{0,8}(人工|评估)", None),
    ("评测", "Bad case 怎么分析和修", r"bad\s*case|badcase|失败(案例|模式|样本)|错误(案例|样本)|case\s*分析", None),
    ("评测@ctx", "改动以后怎么证明真的变好了（A/B、显著性、回归）", r"(?<![a-z])a/?b(?![a-z])|显著性|回归测试|离线.{0,6}(评测|评估)|线上.{0,6}(评测|评估|效果|指标)|上线.{0,10}(数据|指标|效果)", None),
    ("安全", "Prompt 注入怎么防", r"(prompt|提示词|指令|间接)\s*(注入|injection)|injection|越狱|注入攻击", None),
    ("安全", "权限、沙箱、高风险操作的人工确认", r"沙箱|sandbox|越权|(高风险|危险|敏感).{0,6}(操作|工具|数据|动作)|人工(介入|确认|审批|审核)|human[- ]in|权限(控制|隔离|管控|校验)", None),
    ("工程@ctx", "流式输出：SSE 还是 WebSocket", r"\bsse\b|websocket|流式|streamable", None),
    ("工程@ctx", "Agent 太慢：耗时怎么排查和优化", r"(耗时|延迟|时延|响应时间|首字|ttft|慢|速度).{0,12}(优化|排查|怎么|如何|降低|变长|增加|提升)|(优化|降低|排查).{0,8}(耗时|延迟|时延|响应)", None),
    ("工程", "Token 成本怎么控制", r"成本|token.{0,8}(消耗|用量|开销|成本|省|节省|降低|太快|过快)|省\s*token|费用|计费", r"人力成本|学习成本"),
    ("工程@ctx", "高并发下的限流、超时、重试、降级", r"限流|降级|熔断|超时|重试|高并发|并发量", None),
    ("工程@ctx", "可观测：日志、Trace、监控记什么", r"trace|可观测|链路追踪|日志|监控|埋点", None),
    ("Prompt", "Prompt 怎么写、怎么优化和管理", r"(prompt|提示词).{0,12}(写|设计|优化|技巧|调优|管理|版本|模板|构建|工程)|(写|设计|优化).{0,6}(prompt|提示词)", None),
    ("模型", "微调（SFT/LoRA）以及什么时候微调而不是 RAG/Prompt", r"微调|\bsft\b|lora", None),
    ("模型", "强化学习（PPO/DPO/GRPO、奖励设计）", r"grpo|\bppo\b|\bdpo\b|rlhf|强化学习|奖励(函数|模型|设计)|reward", None),
    ("模型", "Transformer / Attention / KV Cache 八股", r"transformer|attention|注意力|kv\s*cache", None),
    ("模型", "模型选型、换模型的影响", r"模型选型|(模型|基座).{0,4}(怎么|如何|为什么)?选|为什么(选|用).{0,10}(模型|qwen|deepseek|gpt|千问|基座)|换.{0,6}(模型|基座)|多模型|模型.{0,6}(对比|切换|路由)", None),
    ("框架", "LangChain / LangGraph 等框架", r"langchain|langgraph|llamaindex|autogen|crewai|spring\s*ai|eino|adk", None),
    ("产品", "你怎么用 AI 编程工具、代码有多少是 AI 写的", r"(ai|AI)\s*(coding|编程|辅助|工具)|编程(工具|助手)|用(什么|哪些).{0,6}(ai|coding)|cursor|copilot|trae", r"claude\s*code.{0,10}(架构|原理|实现|机制|亮点|记忆|loop)"),
    ("产品", "Claude Code / Codex 等编程 Agent 的架构和机制", r"(claude\s*code|codex|coding\s*agent|编程\s*agent|openclaw).{0,20}(架构|原理|实现|机制|亮点|记忆|loop|做得|设计|区别|处理|上下文|压缩)|(了解|理解).{0,6}(claude\s*code|codex)", None),
    ("产品", "最近关注哪些 Agent 前沿（OpenClaw、Manus 等）", r"openclaw|manus|hermes|前沿|最新.{0,6}(技术|进展|论文|项目)|关注.{0,10}(哪些|什么).{0,6}(agent|技术|框架|论文)", None),
    ("项目", "为什么这个项目要用 Agent（而不是固定流程）", r"为什么.{0,8}(用|要用|做成|选择?|采用).{0,6}(agent|智能体)|(不用|不需要).{0,4}agent|agent.{0,10}(优势|价值|收益|必要)", None),
    ("项目@ctx", "项目完整链路：从用户输入到输出经过什么", r"完整(链路|流程|执行链路|过程)|从用户.{0,15}(到|输入|提交)|端到端.{0,6}(流程|链路)|数据流", None),
    ("意图", "意图识别和路由（分到哪个 Agent / 流程）", r"意图|路由到|路由错|分流", None),
    ("设计@ctx", "场景设计题：让你设计一个某某 Agent", r"设计一个.{0,10}(agent|智能体|系统|助手|客服)|让你(设计|做|开发|实现).{0,15}(agent|智能体|系统|助手)|从零.{0,6}(设计|搭)|场景(设计)?题", None),
]

# 单元三十里各类话题的统计分组
SECTION = {"工具": "工具和协议", "上下文": "上下文和记忆", "记忆": "上下文和记忆", "概念": "循环和架构", "循环": "循环和架构",
           "框架": "循环和架构", "意图": "循环和架构", "RAG": "RAG", "评测": "评测", "多Agent": "多 Agent 和验证",
           "可靠性": "调用、安全和生产", "安全": "调用、安全和生产", "工程": "调用、安全和生产", "Prompt": "调用、安全和生产",
           "模型": "模型侧", "产品": "项目和经历", "项目": "项目和经历", "设计": "项目和经历"}
SECTION_OF = {"怎么验证 Agent 做对了（校验、反思、验收）": "多 Agent 和验证"}


def parse(text):
    """切成一篇篇面经：[{tag, meta, questions}]。"""
    posts, cur, cat = [], None, None
    for line in text.split("\n"):
        if re.match(r"^# (一|二|三|四)、\S+?类面经", line):
            cat = True
            continue
        if line.startswith("# 附录"):
            cat, cur = None, None
            continue
        m = re.match(r"^### 【(.+?)】(.*)", line)
        if m and cat:
            cur = {"tag": m.group(1), "title": m.group(2), "meta": "", "questions": [], "body": ""}
            posts.append(cur)
            continue
        if cur is None:
            continue
        s = re.sub(r"^>\s?", "", line)
        if "**岗位分类**" in s:
            cur["meta"] = s
            continue
        cur["body"] += s + "\n"
        s = re.sub(r"^(\d+[.、)]|[-*•]|\d+\.\s*\*\*)\s*", "", s.strip()).replace("**", "").strip()
        if len(s) >= 6 and not s.startswith(("|", "#", "*", "来源说明", "面试官评价")) and not re.match(r"^[一二三四五六七八九十]+、", s):
            cur["questions"].append(s)
    return posts


def month(p):
    m = re.search(r"(?:发帖时间|面试时间)\*\*：(20\d\d)-(\d\d)", p["meta"]) or re.search(r"(2026)[-/年](\d{1,2})", p["meta"])
    return int(m.group(2)) if m and m.group(1) == "2026" else None


def asks(p, group, rx, ex):
    for q in p["questions"]:
        if group.endswith("@ctx") and not CTX.search(q):
            continue
        if group.endswith("@agent") and not AGX.search(q):
            continue
        if rx.search(q) and not (ex and ex.search(q)):
            return True
    return False


def survey(path):
    posts = parse(open(path, encoding="utf-8").read())
    agent = [p for p in posts if len(AGENT.findall(p["title"] + p["body"])) >= 2]
    halves = {"H1": [p for p in agent if month(p) and month(p) <= 6], "H2": [p for p in agent if month(p) and month(p) >= 7]}
    rules = [(g, q, re.compile(i, re.I), re.compile(x, re.I) if x else None) for g, q, i, x in RULES]
    rows, by_section = [], defaultdict(set)
    for g, q, rx, ex in rules:
        hit = [i for i, p in enumerate(agent) if asks(p, g, rx, ex)]
        sec = SECTION_OF.get(q, SECTION[g.split("@")[0]])
        by_section[sec].update(hit)
        rows.append({"section": sec, "question": q, "posts": len(hit), "share": round(len(hit) / len(agent), 3),
                     **{h: round(sum(asks(p, g, rx, ex) for p in ps) / len(ps), 3) for h, ps in halves.items()}})
    rows.sort(key=lambda r: -r["posts"])
    sections = sorted(({"section": s, "posts": len(v), "share": round(len(v) / len(agent), 3)} for s, v in by_section.items()),
                      key=lambda r: -r["posts"])
    return {"posts": len(posts), "agent_posts": len(agent), "dated": {h: len(ps) for h, ps in halves.items()},
            "rows": rows, "sections": sections}


if "--replay" in sys.argv:
    r = json.load(open(OUT, encoding="utf-8"))
elif len(sys.argv) > 1:
    r = survey(sys.argv[1])
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
else:
    sys.exit("用法：python examples/u30_survey.py 汇总文档.md，或者加 --replay 读录下的结果")

pct = lambda x: f"{x * 100:.1f}%"  # noqa: E731
print(f"面经 {r['posts']} 篇，其中 Agent 面经 {r['agent_posts']} 篇（有日期的：1 至 6 月 {r['dated']['H1']} 篇，7 至 11 月 {r['dated']['H2']} 篇）\n")
print("--- 小节：问到这一节任意一道题的 Agent 面经")
for s in r["sections"]:
    print(f"{s['posts']:>5} 篇 {pct(s['share']):>6}  {s['section']}")
print("\n--- 标准题：有几篇涉及这个话题，两个时段各占多少")
for x in r["rows"]:
    print(f"{x['posts']:>5} 篇 {pct(x['share']):>6}   1 至 6 月 {pct(x['H1']):>6} 7 至 11 月 {pct(x['H2']):>6}  [{x['section']}] {x['question']}")
