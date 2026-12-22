# learn-agent · Agent 学习手册

**[在线阅读（GitHub Pages）](https://erha1499.github.io/learn-agent/)**　·　[完整目录](content/README.md)　·　[面试高频题速查](https://erha1499.github.io/learn-agent/#u30)

用一个出行助手串起 30 个单元，从第一次调用大模型，到让 Agent 查航班、选酒店、核对预算，再到评测、上线和持续改进。会 Python、调过大模型 API 就能读。

**实验已经跑好，结果和图解都在正文里。** 打开网页就能学，无需安装依赖、配置 API Key 或自己跑实验。图解默认展示完整结果，想看过程时可以逐步播放。

## 从哪开始

| 你想做什么 | 从这里读起 | 主要内容 |
| --- | --- | --- |
| 看懂 Agent 怎么工作 | [01–07 · Agent 基础](https://erha1499.github.io/learn-agent/#u01) | 工具调用、Agent 循环、Workflow、Harness、Coding Agent |
| 改进已有的 Agent | [08–16 · Agent 工程](https://erha1499.github.io/learn-agent/#u08) | 缓存、MCP、技能、记忆、RAG、多 Agent 协作与安全 |
| 判断一次改动有没有用 | [17–23 · Agent 评测](https://erha1499.github.io/learn-agent/#u17) | 评测集、打分器、大模型评委、置信区间与线上评测 |
| 把 Agent 交给真实用户 | [24–27 · 从立项到上线](https://erha1499.github.io/learn-agent/#u24) | 成功标准、任务队列、故障恢复、灰度发布与回滚 |
| 准备技术面试 | [28–30 · 面试专题](https://erha1499.github.io/learn-agent/#u28) | 模型选型、微调、系统设计与高频问题 |

想按目标挑着读，可以在[学习路线图](https://erha1499.github.io/learn-agent/#roadmap)筛选「搭建」「评测上线」或「面试」路线。熟悉工具调用和 Agent 循环的读者，可以从[一次发布决定](https://erha1499.github.io/learn-agent/#u17)直接进入评测。

## 先读一个例子

出行助手挑好航班后，还要把推荐发到家庭群。评测时只看助手回复里的航班号，够不够？

不够。60 次模拟任务中，有 3 次助手只在回答里写了发送命令，程序没有执行；其余 57 次有发送记录，其中 12 次没发对航班号。

所以，**先查有没有发到指定群，再查发的内容对不对。** 这两项都通过的有 45 次。

[看这 60 次运行的结果 → 19.3 判状态，不判说法](https://erha1499.github.io/learn-agent/#u19-19-3-判状态-不判说法)

## 源码与维护

<details>
<summary>按学习顺序看核心代码</summary>

| 对应单元 | 代码 |
| --- | --- |
| 01–03 | [模型调用](examples/_llm.py) · [模拟出行场景和工具](examples/mini_trip.py) |
| 04–06 | [最小 Agent 循环](examples/mini_agent.py) · [参数检查、结果压缩和提交检查](examples/mini_harness.py) |
| 17–19 | [评测集](examples/mini_eval.py) · [打分器](examples/u19_graders.py) |
| 25–27 | [事件日志、队列、网关与发布流程](examples/skeleton/) |

各单元的示例放在 [examples/](examples/)，按 `u01_`、`u02_` 等前缀区分单元。模型调用的原始记录保存在 [examples/output/](examples/output/)。

</details>

<details>
<summary>在本地回放实验或调用模型</summary>

在仓库根目录运行以下命令，可以对比 Workflow 和 Agent 的表现，或查看同一个 Agent 连跑三遍的统计结果。两条命令都读取已有记录，无需 API Key。

```bash
python examples/u05_workflow_vs_agent.py --replay
python examples/u17_repeats.py
```

要重新调用模型，可在仓库根目录的 `.env` 中设置 `OPENAI_API_KEY`，再去掉第一条命令的 `--replay`。默认使用阿里云百炼的 OpenAI 兼容接口和 `qwen-plus`，可通过 `OPENAI_BASE_URL` 和 `LLM_MODEL` 更换。实际调用可能产生费用。

</details>

<details>
<summary>修改手册并生成网页</summary>

正文和自测答案在 [content/](content/)，页面模板、样式和交互脚本在 [scripts/site/](scripts/site/)。修改后，在仓库根目录依次检查示例和正文数字、生成图解、构建网页。

```bash
python scripts/check.py
python scripts/diagrams.py
python scripts/build.py
```

本地打开 [docs/index.html](docs/index.html) 即可预览。提交时一并包含更新的 [图解](content/img/) 和网页，GitHub Actions 会检查生成结果是否与源码一致。

</details>

## 系列手册

[learn-juc · Java 并发](https://github.com/erha1499/learn-juc)　·　[learn-jvm · JVM](https://github.com/erha1499/learn-jvm)
