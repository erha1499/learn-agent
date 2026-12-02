"""生成正文里的图：content/img/*.svg。只用标准库。

    python scripts/diagrams.py

每张图是一个函数，坐标手写。SVG 里自带一份浅色 / 深色样式，在 GitHub 上单独看也能读；
scripts/build.py 把它们内联进网页时去掉这份样式，换成跟着网页主题走的变量（见 site_css）。
数据图（单元十三、十四、十七、十九）从录下的运行结果或例子的输出里取数，不手抄数字。

网页版的图能动。画的时候给元素一个或几个键（k="call e1"），再用 step() 写每一步亮哪些键（on）、
从这一步起才出现哪些键（show）、这一步藏起哪些键（off）、图下面说什么（say）；path() 把步骤分成
几条可选的路线。数据图另外可以带 tip（悬停提示）、hit（整列的悬停区域）、clock（按时间回放）、
sample（现场抽样）。这些只在网页里起作用（scripts/site/figures.js），单独的 SVG 还是一张静态图。
"""
import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "content" / "img"

# 和 scripts/site/style.css 是同一套：燕麦色底板上放白框，陶土橙是要看的那个，红色是出错；字是墨色
LIGHT = dict(bg="#f0eee6", fill="#ffffff", stroke="#cdc9bd", acc="#c6613f", accf="#f6e1d5",
             red="#b5323a", redf="#f7dfdf", fg="#141413", mut="#6b6a64", line="#8e8b82")
DARK = dict(bg="#2f2e2b", fill="#3a3935", stroke="#57554f", acc="#d97757", accf="#4d362c",
            red="#f0858c", redf="#4a2a2d", fg="#f5f4ee", mut="#a3a197", line="#8d8a81")
RULES = [  # 类名 → 样式，颜色写成记号，单独的 SVG 和网页各自换成具体的值
    ("bg", "fill:{bg}"),
    ("b", "fill:{fill};stroke:{stroke};stroke-width:1.2"),            # 普通的框
    ("k", "fill:{accf};stroke:{acc};stroke-width:1.4"),               # 要看的那个
    ("w", "fill:{redf};stroke:{red};stroke-width:1.4"),               # 出错、危险
    ("p", "fill:{bg};stroke:{stroke};stroke-width:1.2"),              # 空白的框
    ("g", "fill:none;stroke:{stroke};stroke-width:1.2;stroke-dasharray:5 4"),  # 没有的、丢掉的
    ("kf", "fill:{acc}"), ("wf", "fill:{red}"), ("mf", "fill:{line}"),
    ("t", "fill:{fg}"), ("m", "fill:{mut}"), ("ka", "fill:{acc}"), ("wa", "fill:{red}"),
    ("l", "fill:none;stroke:{line};stroke-width:1.6"), ("la", "fill:none;stroke:{acc};stroke-width:1.6"),
    ("lw", "fill:none;stroke:{red};stroke-width:1.6"), ("lg", "fill:none;stroke:{stroke};stroke-width:1"),
    ("hl", "fill:{line}"), ("ha", "fill:{acc}"), ("hw", "fill:{red}"),
]
FONT = '-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei","Noto Sans CJK SC",sans-serif'


def css(values, scope=""):
    return "".join(f"{scope}.{c}{{{r.format(**values)}}}" for c, r in RULES)


def site_css():
    """给 build.py 用：网页里的图跟着网页的深浅色切换。布局和动效在 scripts/site/style.css。"""
    var = {k: f"var(--dg-{k})" for k in LIGHT}
    light = ";".join(f"--dg-{k}:{v}" for k, v in LIGHT.items())
    dark = ";".join(f"--dg-{k}:{v}" for k, v in DARK.items())
    return (f":root{{{light}}}"
            f"@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{{dark}}}}}"
            f":root[data-theme=dark]{{{dark}}}" + css(var, "figure.dg "))


def tw(s, size):
    """估一行字有多宽，用来检查字有没有出框。"""
    w = 0
    for ch in s:
        o = ord(ch)
        if o >= 0x2E80 or 0x2460 <= o <= 0x24FF or ch in "（）：，、；！？“”":
            w += 1.0
        elif ch in "il.,:;|!'·":
            w += 0.3
        elif ch.isupper() or ch in "mwMW%":
            w += 0.68
        else:
            w += 0.56
    return w * size


class Box:
    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.cx, self.cy = x + w / 2, y + h / 2
        self.l, self.r = (x, self.cy), (x + w, self.cy)
        self.t, self.b = (self.cx, y), (self.cx, y + h)

    def at(self, fx, fy):
        """框上的一个点：fx、fy 是 0 到 1 的比例。"""
        return (self.x + self.w * fx, self.y + self.h * fy)


class Fig:
    def __init__(self, name, w, h):
        self.name, self.w, self.h, self.parts, self.warn = name, w, h, [], []
        self.keys = set()
        self.paths = [{"label": None, "steps": []}]
        self.extra = {}            # clock、sample 这类网页专用的数据

    def _check(self, x, y):
        if not (-1 <= x <= self.w + 1 and -1 <= y <= self.h + 1):
            self.warn.append(f"出界 ({x:.0f},{y:.0f})")

    # 交互用的属性：k 是键（空格分开可以给几个），tip 是悬停提示，data 是其余的 data-*，
    # only 表示平时不显示，只有某一步点亮它时才出现。
    def _attrs(self, k=None, tip=None, data=None, only=False):
        a = ""
        if k:
            self.keys.update(k.split())
            a += f' data-k="{k}"'
        if tip:
            a += f' data-tip="{html.escape(tip)}"'
        for name, v in (data or {}).items():
            a += f' data-{name}="{v}"'
        if only:
            a += ' data-only="" visibility="hidden"'
        return a

    def _wrap(self, start, **kw):
        a = self._attrs(**kw)
        if a:
            self.parts[start:] = [f"<g{a}>" + "".join(self.parts[start:]) + "</g>"]

    def text(self, x, y, s, cls="t", size=14, anchor="middle", bold=False, **kw):
        self._check(x, y)
        b = ' font-weight="600"' if bold else ""
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" font-size="{size}" text-anchor="{anchor}" '
                          f'dominant-baseline="central"{b}{self._attrs(**kw)}>{html.escape(s)}</text>')

    def rect(self, x, y, w, h, cls="b", r=8, **kw):
        self._check(x, y), self._check(x + w, y + h)
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" class="{cls}"'
                          f'{self._attrs(**kw)}/>')
        return Box(x, y, w, h)

    def circle(self, cx, cy, r, cls, **kw):
        self._check(cx, cy)
        self.parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" class="{cls}"{self._attrs(**kw)}/>')

    def hit(self, x, y, w, h, tip):
        """看不见的悬停区域，比如一整列数据。"""
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" class="hit" '
                          f'fill="#000" fill-opacity="0"{self._attrs(tip=tip)}/>')

    def box(self, x, y, w, h, *lines, cls="b", size=14, sub=12, r=8, tcls="t", **kw):
        """一个框，里面一到两行字：第一行是名字，第二行是小一号的说明。"""
        start = len(self.parts)
        b = self.rect(x, y, w, h, cls, r)
        rows = [(s, size, tcls, True) if i == 0 else (s, sub, "m", False) for i, s in enumerate(lines)]
        heights = [sz * 1.3 for _, sz, _, _ in rows]
        yy = b.cy - sum(heights) / 2
        for (s, sz, c, bold), hh in zip(rows, heights):
            if tw(s, sz) > w - 10:
                self.warn.append(f"字出框：{s}")
            self.text(b.cx, yy + hh / 2, s, c, sz, bold=bold and len(rows) > 1)
            yy += hh
        self._wrap(start, **kw)
        return b

    def diamond(self, cx, cy, w, h, s, cls="b", size=13, **kw):
        start = len(self.parts)
        pts = f"{cx},{cy - h / 2} {cx + w / 2},{cy} {cx},{cy + h / 2} {cx - w / 2},{cy}"
        self.parts.append(f'<polygon points="{pts}" class="{cls}"/>')
        if tw(s, size) > w * 0.68:
            self.warn.append(f"字出菱形：{s}")
        self.text(cx, cy, s, "t", size)
        self._wrap(start, **kw)
        return Box(cx - w / 2, cy - h / 2, w, h)

    def line(self, pts, cls="l", head=True, dash=False, both=False, **kw):
        start = len(self.parts)
        for p in pts:
            self._check(*p)
        d = ' stroke-dasharray="5 4"' if dash else ""
        p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        arrow = " ar" if head or both else ""          # 带箭头的线，网页里点亮时会流动
        self.parts.append(f'<polyline points="{p}" class="{cls}{arrow}"{d}/>')
        hc = {"l": "hl", "la": "ha", "lw": "hw"}.get(cls, "hl")
        if head:
            self._head(pts[-2], pts[-1], hc)
        if both:
            self._head(pts[1], pts[0], hc)
        self._wrap(start, **kw)

    def _head(self, a, b, cls, size=8):
        (x1, y1), (x2, y2) = a, b
        dx, dy = x2 - x1, y2 - y1
        n = (dx * dx + dy * dy) ** 0.5 or 1
        ux, uy = dx / n, dy / n
        bx, by = x2 - ux * size, y2 - uy * size
        px, py = -uy * size * 0.45, ux * size * 0.45
        self.parts.append(f'<polygon points="{x2:.1f},{y2:.1f} {bx + px:.1f},{by + py:.1f} {bx - px:.1f},{by - py:.1f}" class="{cls}"/>')

    def connect(self, a, b, cls="l", gap=3, **kw):
        """从框 a 的边到框 b 的边，沿两个中心的连线。"""
        def edge(box, tx, ty):
            dx, dy = tx - box.cx, ty - box.cy
            t = min(box.w / 2 / abs(dx) if dx else 1e9, box.h / 2 / abs(dy) if dy else 1e9)
            n = (dx * dx + dy * dy) ** 0.5
            return box.cx + dx * t + dx / n * gap, box.cy + dy * t + dy / n * gap
        self.line([edge(a, b.cx, b.cy), edge(b, a.cx, a.cy)], cls, **kw)

    # 网页里的分步
    def path(self, label):
        """开一条新路线：之后的 step() 都属于它。"""
        if self.paths[-1]["steps"] or self.paths[-1]["label"]:
            self.paths.append({"label": label, "steps": []})
        else:
            self.paths[-1]["label"] = label

    def step(self, say, on="", show="", off=""):
        s = {"say": say}
        for name, v in (("on", on), ("show", show), ("off", off)):
            if v.split():
                s[name] = v.split()
        self.paths[-1]["steps"].append(s)

    def spec(self):
        """网页用的交互数据；没有交互的图返回空字典。"""
        out = dict(self.extra)
        paths = [p for p in self.paths if p["steps"]]
        if len(paths) == 1 and not paths[0]["label"]:
            out["steps"] = paths[0]["steps"]
        elif paths:
            out["paths"] = paths
        for p in paths:
            for s in p["steps"]:
                for key in s.get("on", []) + s.get("show", []) + s.get("off", []):
                    if key not in self.keys:
                        self.warn.append(f"步骤里的键没有对应的元素：{key}")
        return out

    def svg(self, inline=False, label=None):
        """inline=True 给网页：不带样式和固定尺寸，颜色由网页的变量决定。"""
        body = f'<rect class="bg" width="{self.w}" height="{self.h}" rx="14"/>' + "".join(self.parts)
        if inline:
            aria = f' aria-label="{html.escape(label)}"' if label else ""
            return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" role="img"{aria} '
                    f'style="max-width:{self.w}px">{body}</svg>')
        style = f"text{{font-family:{FONT}}}" + css(LIGHT) + \
            f"@media (prefers-color-scheme:dark){{{css(DARK)}}}"
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
                f'height="{self.h}" role="img"><style>{style}</style>{body}</svg>\n')

    def save(self):
        self.spec()
        (OUT / f"{self.name}.svg").write_text(self.svg(), encoding="utf-8")
        return self.warn


def example_lines(stem, pattern):
    """跑一个例子（调模型的加 --replay，和 check.py 一样），返回打印出来的行里匹配 pattern 的各组。
    图里的数字从录下的运行里取，不从正文里抄，正文怎么改写都不影响图。"""
    path = ROOT / "examples" / f"{stem}.py"
    args = [sys.executable, str(path)] + (["--replay"] if "--replay" in path.read_text(encoding="utf-8") else [])
    out = subprocess.run(args, capture_output=True, text=True, cwd=ROOT, check=True).stdout
    rows = [m.groups() for m in map(re.compile(pattern).match, out.split("\n")) if m]
    if not rows:
        raise SystemExit(f"examples/{stem}.py 的输出里没有匹配 {pattern} 的行")
    return rows


def pct(s):
    return float(re.search(r"[\d.]+", s).group())


def u13_cases():
    return json.loads((ROOT / "examples/output/u13_run.json").read_text(encoding="utf-8"))["cases"]


# ---------------------------------------------------------------- 单元一

def u01_resend():
    f = Fig("u01-resend", 680, 176)
    seg = {"system": 72, "user": 58, "assistant": 92}
    for row in range(3):
        k = f"c{row + 1}"
        y = 20 + row * 52
        f.text(16, y + 17, f"第 {row + 1} 次调用", "m", 13, "start", k=k)
        x = 104
        msgs = ["system"] + [m for j in range(row) for m in ("user", "assistant")] + ["user"]
        names = ["system"] + [f"{m} {j + 1}" for j in range(row) for m in ("user", "assistant")] + [f"user {row + 1}"]
        for i, (m, s) in enumerate(zip(msgs, names)):
            new = row == 0 or i == len(msgs) - 1
            f.box(x, y, seg[m], 34, s, cls="k" if new else "b", size=13, k=k)
            x += seg[m] + 4
        f.line([(x + 4, y + 17), (x + 30, y + 17)], k=k)
        f.box(x + 34, y, 76, 34, f"回复 {row + 1}", cls="p", size=13, k=k)
    f.step("第 1 次调用：发 system 和 user 1，模型写出回复 1。", on="c1", show="c1")
    f.step("第 2 次：system、user 1、回复 1 原样再发一遍，末尾加上 user 2。", on="c2", show="c2")
    f.step("第 3 次：前面 4 条再发一遍。三次一共发了 12 条消息，新写的只有 4 条。", on="c3", show="c3")
    return f


def u01_latency():
    f = Fig("u01-latency", 680, 172)
    x0, s, first = 122, 38, 0.55       # 横轴：每秒 38 像素；首字约 0.55 秒
    rows = [("短回答", "约 50 token", 1.7, 50), ("长回答", "约 600 token", 13.7, 600)]
    f.text(x0 - 2, 16, "首字约 0.5 秒", "ka", 12, "start", data={"t": first})
    for i, (name, sub, total, _) in enumerate(rows):
        y = 32 + i * 54
        f.text(16, y + 6, name, "t", 13, "start")
        f.text(16, y + 24, sub, "m", 11.5, "start")
        f.rect(x0, y, first * s, 30, "kf", 3, data={"t": first})
        x = x0 + first * s + 3
        while x < x0 + total * s:
            f.rect(x, y + 6, 2.2, 18, "mf", 1, data={"t": round((x + 2.2 - x0) / s, 2)})
            x += 5
        label = "1.7 秒" if total < 5 else "约 14 秒"
        if total < 5:
            f.text(x + 6, y + 15, label, "t", 12.5, "start", data={"t": total})
        else:
            f.text(x0 + total * s, y - 8, label, "t", 12.5, "end", data={"t": total})
    f.line([(x0, 140), (x0 + 14 * s, 140)], "lg", head=False)
    for sec in range(0, 15, 2):
        f.line([(x0 + sec * s, 140), (x0 + sec * s, 145)], "lg", head=False)
        f.text(x0 + sec * s, 156, f"{sec}" if sec < 12 else "12 秒", "m", 11)
    f.extra["clock"] = {
        "end": rows[-1][2], "x0": x0, "s": s, "top": 24, "bottom": 140, "first": first,
        "rows": [[name, tokens, total] for name, _, total, tokens in rows],
        "done": "两行的首字时间一样，之后每秒大约写 45 个 token：总时间跟着输出长度走。",
    }
    return f


# ---------------------------------------------------------------- 单元二

def u02_sequence():
    f = Fig("u02-sequence", 680, 328)
    M, C, D = 120, 370, 592
    f.box(40, 14, 160, 46, "模型", "屋里的专家")
    f.box(290, 14, 160, 46, "你的代码", "门外的跑腿")
    f.box(532, 14, 120, 46, "航班系统", "迷你出行现场")
    for x in (M, C, D):
        f.line([(x, 62), (x, 316)], "lg", head=False, dash=True)
    msgs = [(C, M, 96, "① messages + 3 个工具定义", False, "m1"),
            (M, C, 140, "② tool_calls：search_flights", False, "m2"),
            (C, D, 184, "③ 解析、校验、执行", False, "m3"),
            (D, C, 214, "航班表", True, "m3"),
            (C, M, 258, "④ 全部消息再发一遍", False, "m4"),
            (M, C, 302, "⑤ 推荐 MU5401", False, "m5")]
    for a, b, y, s, ret, k in msgs:
        f.line([(a, y), (b, y)], "l", dash=ret, k=k)
        f.text((a + b) / 2, y - 10, s, "m" if ret else "t", 12.5, k=k)
    for k, say in [("m1", "① 你的代码把 messages 和 3 个工具的定义发给模型。"),
                   ("m2", "② 模型不执行任何东西，只回一段 tool_calls：要调 search_flights，参数是它写的 JSON。"),
                   ("m3", "③ 你的代码解析、校验参数，去航班系统查，拿回航班表。"),
                   ("m4", "④ 模型那条 tool_calls 和工具结果都追加进去，全部消息再发一遍。"),
                   ("m5", "⑤ 模型读到真实的航班表，推荐 MU5401。还想查别的，就再来一轮。")]:
        f.step(say, on=k, show=k)
    return f


# ---------------------------------------------------------------- 单元三

def u03_loop():
    f = Fig("u03-loop", 680, 216)
    start = f.box(16, 30, 110, 44, "system + user", size=13, k="start")
    call = f.box(150, 30, 112, 44, "① 调模型", k="call")
    keep = f.box(286, 30, 130, 44, "② 回复追加进历史", k="keep")
    dia = f.diamond(495, 52, 150, 66, "③ 有工具调用？", k="dia")
    end = f.box(602, 30, 64, 44, "结束", "返回回复", cls="k", k="end")
    run = f.box(430, 150, 130, 44, "④ 逐个执行工具", k="run")
    add = f.box(140, 150, 132, 44, "⑤ 结果追加进历史", k="add")
    f.line([start.r, call.l], k="e1"), f.line([call.r, keep.l], k="e2"), f.line([keep.r, (dia.x, 52)], k="e3")
    f.line([(dia.x + dia.w, 52), end.l], k="no"), f.text(586, 40, "否", "m", 12, k="no")
    f.line([(495, 85), run.t], k="yes"), f.text(505, 118, "是", "m", 12, "start", k="yes")
    f.line([run.l, add.r], k="e6")
    f.line([add.t, call.b], k="back"), f.text(216, 112, "最多 max_turns 轮", "m", 12, "start", k="back")
    loop = "call e2 keep e3 dia yes run e6 add back"
    f.step("S4 看天气去厦门。① 第 1 轮：把 system 和 user 发给模型，输入 563 token。", on="start e1 call")
    f.step("模型要查天气：② 回复追加进历史；③ 有工具调用；④ 执行两个 get_weather：周六和周日。", on="e2 keep e3 dia yes run")
    f.step("⑤ 结果追加进历史，回到 ①。第 2 轮的输入涨到 746 token：前面的全部重发。", on="e6 add back call")
    f.step("第 2 轮再转一圈：周六有雨，改查周日的航班。第 3 轮输入 999 token。", on=loop)
    f.step("第 3 轮模型不再要工具，③ 走“否”，结束，推荐周日上午到的 MF8504。3 轮累计输入 2,308 token。", on="call e2 keep e3 dia no end")
    return f


def u03_workflow_agent():
    f = Fig("u03-workflow-agent", 680, 322)
    f.text(175, 20, "Workflow：写死三步", "t", 14, bold=True)
    f.text(520, 20, "Agent：S4 的一次运行", "t", 14, bold=True)
    f.line([(352, 12), (352, 310)], "lg", head=False)
    left = [f.box(65, 44, 170, 38, "查周六的航班", k="w1"), f.box(65, 96, 170, 38, "查周六的酒店", k="w2"),
            f.box(65, 148, 170, 38, "让模型推荐", k="w3"), f.box(65, 200, 170, 38, "周六的 MF8502 ✗", cls="w", k="w4")]
    f.box(248, 96, 92, 38, "查天气", cls="g", tcls="m", size=12.5, k="w3")
    right = [f.box(435, 44, 170, 50, "查周六、周日的天气", "周六中到大雨", cls="k", k="a1"),
             f.box(435, 110, 170, 38, "改查周日的航班", k="a2"),
             f.box(435, 164, 170, 38, "推荐", k="a3"), f.box(435, 218, 170, 38, "周日的 MF8504 ✓", cls="k", k="a4")]
    for col, keys in ((left, ["w2", "w3", "w4"]), (right, ["a2", "a3", "a4"])):
        for (a, b), k in zip(zip(col, col[1:]), keys):
            f.line([a.b, b.t], k=k)
    for k, say in [("w1 a1", "S4：周六下雨就改周日。Workflow 照写死的步骤先查周六的航班；Agent 先查周六、周日的天气，看到周六中到大雨。"),
                   ("w2 a2", "Workflow 接着查周六的酒店；Agent 决定改到周日，去查周日的航班。"),
                   ("w3 a3", "Workflow 写死的步骤到这里就让模型推荐，天气没查（虚线框）；Agent 拿着周日的航班表推荐。"),
                   ("w4 a4", "Workflow 推荐了周六上午到的 MF8502，5 遍全错；Agent 5 遍都推荐周日上午到的 MF8504。")]:
        f.step(say, on=k, show=k)
    return f


# ---------------------------------------------------------------- 单元四

def u04_hooks():
    f = Fig("u04-hooks", 680, 284)
    dy = 18
    ctx = f.box(20, 40 + dy, 156, 40, "① 组装上下文", cls="k", k="ctx")
    call = f.box(206, 40 + dy, 94, 40, "调模型", k="call")
    dia = f.diamond(390, 60 + dy, 140, 64, "有工具调用？", k="dia")
    fin = f.box(488, 36 + dy, 176, 48, "④ 想结束时", "推荐合格吗？", cls="k", k="fin")
    done = f.box(530, 130 + dy, 92, 40, "结束", k="done")
    pre = f.box(316, 124 + dy, 148, 44, "② 执行前", "这个调用能执行吗？", cls="k", k="pre")
    run = f.box(330, 206 + dy, 120, 40, "执行工具", k="run")
    post = f.box(96, 202 + dy, 184, 48, "③ 执行后", "结果整理好再交给模型", cls="k", k="post")
    add = f.box(20, 124 + dy, 150, 44, "追加进历史", k="add")
    f.line([ctx.r, call.l], k="c1"), f.line([call.r, (dia.x, dia.cy)], k="c2")
    f.line([(dia.x + dia.w, dia.cy), fin.l], k="nt"), f.text(474, 50 + dy, "没有", "m", 12, k="nt")
    f.line([fin.b, done.t], k="ok"), f.text(584, 110 + dy, "合格", "m", 12, "start", k="ok")
    f.line([(540, fin.y), (540, 16), (60, 16), (60, ctx.y)], k="redo")
    f.text(300, 8 + 1, "不合格：补一句话，再来一轮", "m", 12, k="redo")
    f.line([(390, dia.y + dia.h), pre.t], k="yt"), f.text(398, 110 + dy, "有", "m", 12, "start", k="yt")
    f.line([pre.b, run.t], k="can"), f.text(398, 190 + dy, "能", "m", 12, "start", k="can")
    f.line([pre.l, add.r], k="cannot"), f.text(243, 136 + dy, "不能：把原因当结果", "m", 12, k="cannot")
    f.line([run.l, post.r], k="r1")
    f.line([(130, post.y), (130, add.y + add.h)], k="r2")
    f.line([(98, add.y), (98, ctx.y + ctx.h)], k="next")
    f.step("① 组装上下文：每轮调模型之前，决定这一轮给它看什么。", on="ctx c1 call")
    f.step("模型要调工具。② 执行前：参数守卫检查这个调用能不能执行，比如目的地是不是用户说过的城市。",
           on="c2 dia yt pre")
    f.step("不能执行：不去执行，把原因当成工具结果交回模型，下一轮它会改。", on="cannot add next ctx")
    f.step("能执行：执行工具。③ 执行后，刷屏的结果先压缩，再追加进历史。", on="can run r1 post r2 add next")
    f.step("模型不再调工具，想结束。④ 提交门检查推荐：引用的证据在账本里吗，推荐的编号在证据里吗。", on="c2 dia nt fin")
    f.step("不合格：退回，补一句话说明缺什么，再来一轮。", on="redo ctx")
    f.step("合格才结束。四个位置都是插进去的程序，循环本身一行没改。", on="ok done")
    return f


# ---------------------------------------------------------------- 单元五

def u05_subagent():
    f = Fig("u05-subagent", 680, 322)
    f.text(150, 18, "主 Agent 的 messages", "t", 13, bold=True)
    f.text(530, 18, "子 Agent 的 messages", "t", 13, bold=True)
    f.box(50, 36, 200, 28, "system", size=12.5)
    f.box(50, 68, 200, 28, "user：这 4 个订票请求逐个办", size=12.5)
    call = f.box(50, 100, 200, 28, "plan_trip：厦门那个请求", size=12.5, k="call")
    back = f.box(50, 132, 200, 28, "tool：推荐 MF8504", cls="k", size=12.5, k="back")
    f.text(150, 176, "……", "m", 13, k="back")
    f.box(410, 36, 240, 28, "system", size=12.5, k="sub")
    brief = f.box(410, 68, 240, 28, "user：任务说明", size=12.5, k="sub")
    f.box(410, 100, 240, 28, "tool：周六、周日的天气", size=12.5, k="tools")
    f.box(410, 132, 240, 84, "tool：航班", "未来 30 天约 300 行……", size=12.5, k="tools")
    f.box(410, 220, 240, 40, "tool：酒店", size=12.5, k="tools")
    concl = f.box(410, 264, 240, 28, "assistant：推荐 MF8504", cls="k", size=12.5, k="concl")
    f.text(530, 308, "做完就丢掉", "m", 12, k="drop")
    f.line([call.r, brief.l], "l", k="spawn"), f.text(330, 82, "另起一个循环", "m", 12, k="spawn")
    f.line([concl.l, back.r], "la", k="ret"), f.text(316, 236, "只交回结论", "ka", 12, k="ret")
    for k, say in [("call", "主 Agent 要逐个办 4 个订票请求，对厦门那个调 plan_trip。"),
                   ("spawn sub", "task 另起一个全新的循环：子 Agent 的 messages 从一份任务说明开始，看不到主 Agent 的历史。"),
                   ("tools", "子 Agent 查天气、翻刷屏的航班列表、看酒店，结果都堆在它自己的 messages 里。"),
                   ("concl", "查完，子 Agent 写出推荐。"),
                   ("ret back drop", "交回主 Agent 的只有这一行推荐，子 Agent 的 messages 做完就丢。"
                                     "结果刷屏时，主 Agent 的上下文峰值是 1,437 token；单个 Agent 自己查是 46,621。")]:
        f.step(say, on=k, show=k)
    return f


# ---------------------------------------------------------------- 单元六

def u06_cache():
    f = Fig("u06-cache", 680, 204)
    W = {"sys": 200, "old": 84, "new": 84, "state": 64, "time": 64}
    name = {"sys": "系统提示词和 5 份手册", "old": "旧工具结果", "new": "新工具结果", "state": "当前状态", "time": "当前时间"}
    rows = [("A 第 1 轮", 20, [("sys", "b"), ("old", "b"), ("state", "b")], None, "a1"),
            ("A 第 2 轮", 58, [("sys", "k"), ("old", "k"), ("new", "p"), ("state", "p")], ("命中缓存", "ka"), "a2"),
            ("B 第 1 轮", 118, [("time", "b"), ("sys", "b"), ("old", "b")], None, "b1"),
            ("B 第 2 轮", 156, [("time", "w"), ("sys", "w"), ("old", "w"), ("new", "p")], ("全部重算", "wa"), "b2")]
    for label, y, segs, note, k in rows:
        f.text(16, y + 15, label, "m", 13, "start", k=k)
        x = 96
        for key, cls in segs:
            f.box(x, y, W[key], 30, name[key], cls=cls, size=12.5, k=k)
            x += W[key] + 4
        if note:
            f.text(x + 8, y + 15, note[0], note[1], 12.5, "start", k=k)
    f.step("A 第 1 轮：系统提示词和手册在最前面，会变的当前状态放在最后。", on="a1")
    f.step("A 第 2 轮：开头和上一轮一模一样，系统提示词和旧工具结果命中缓存。实测 6 轮命中 2～3 轮。", on="a2")
    f.step("B 第 1 轮：每轮在最开头插入当前时间。", on="b1")
    f.step("B 第 2 轮：时间变了，第一段就对不上，后面全部重算。实测 6 轮一次都没命中。", on="b2")
    return f


# ---------------------------------------------------------------- 单元七

def u07_mcp():
    f = Fig("u07-mcp", 680, 252)
    f.rect(16, 16, 324, 206, "p", 10, k="host")
    f.text(32, 36, "宿主：你的 Agent 程序", "t", 13, "start", bold=True, k="host")
    model = f.box(36, 60, 116, 40, "模型", k="model")
    loop = f.box(36, 140, 116, 40, "Agent 循环", k="loop")
    ca = f.box(206, 76, 116, 40, "客户端 A", k="a")
    cb = f.box(206, 156, 116, 40, "客户端 B", k="b")
    sa = f.box(440, 66, 220, 56, "服务器 A：航班查询", "本地，作为子进程启动", k="a")
    sb = f.box(440, 150, 220, 56, "服务器 B：地图", "远程", k="b")
    f.line([model.b, loop.t], both=True, k="ml")
    f.connect(loop, ca, both=True, k="la"), f.connect(loop, cb, both=True, k="lb")
    f.line([ca.r, sa.l], both=True, k="a"), f.text(381, 86, "stdio", "m", 12, k="a")
    f.line([cb.r, sb.l], both=True, k="b"), f.text(381, 166, "HTTP", "m", 12, k="b")
    f.text(550, 236, "initialize → tools/list → tools/call", "m", 12, k="rpc")
    f.step("宿主是你的 Agent 程序，模型和单元三的循环都在里面。", on="host model loop ml")
    f.step("每接一个服务器，宿主里就开一个客户端。航班查询服务器在本地：客户端把它当子进程启动，走 stdio，一行一条消息。",
           on="la a")
    f.step("地图服务器在远程，走 Streamable HTTP。", on="lb b")
    f.step("连上先 initialize 握手，再 tools/list 拿到工具清单交给模型；模型要调时，客户端发一条 tools/call。", on="a rpc")
    f.step("循环一行没改：execute 从本地函数换成了“发一条 tools/call”。", on="loop la a")
    return f


# ---------------------------------------------------------------- 单元九

def u09_compaction():
    f = Fig("u09-compaction", 680, 222)
    f.text(596, 14, "交接写对几个", "m", 12, "start")
    x0, old_w, recent_w = 118, 200, 258
    rows = [("A 完整历史", "full", "6 · 6 · 6"), ("B 截断", "cut", "2 · 1 · 2"),
            ("C 朴素摘要", "free", "5 · 6 · 6"), ("D 结构化摘要", "fields", "6 · 6 · 6")]
    for i, (label, kind, score) in enumerate(rows):
        k = "ABCD"[i]
        y = 30 + i * 48
        f.text(16, y + 16, label, "t", 13, "start", k=k)
        if kind in ("full", "cut"):
            for j in range(5):
                xx = x0 + j * 40
                f.rect(xx, y, 9, 32, "kf" if kind == "full" else "g", 2, k=k)
                f.rect(xx + 11, y, 27, 32, "b" if kind == "full" else "g", 3, k=k)
            rx = x0 + old_w + 4
        else:
            f.rect(x0, y, 150, 32, "p", 6, k=k)
            f.text(x0 + 34, y + 16, "摘要" if kind == "free" else "按字段", "t", 12.5, k=k)
            for j in range(5):
                lost = kind == "free" and j == 3
                f.rect(x0 + 66 + j * 16, y + 4, 9, 24, "g" if lost else "kf", 2, k=k)
            rx = x0 + 154
        f.rect(rx, y, recent_w, 32, "b", 6, k=k)
        f.rect(rx + 14, y, 9, 32, "kf", 2, k=k)
        f.text(rx + recent_w / 2 + 10, y + 16, "最近 6 条消息", "t", 12.5, k=k)
        f.text(596, y + 16, score, "t", 13, "start", k=k)
    f.step("A 完整历史：什么都不删，6 个事实都在，最后一次调用要发 89,317 token。", on="A")
    f.step("B 截断：只留最近 6 条，输入降到 49,904 token；最早几轮连同事实一起丢了，3 遍只写对 2、2、3 个，还编出了没发生过的上线。",
           on="B")
    f.step("C 朴素摘要：让模型“总结一下以上对话”，漏过“已排除网络”和“同步到哪”。", on="C")
    f.step("D 结构化摘要：指定保留事实、约束、已排除、变更、待办，3 遍交接都是 6 个全对。", on="D")
    return f


# ---------------------------------------------------------------- 单元十

def u10_rag():
    f = Fig("u10-rag", 680, 200)
    f.text(16, 50, "事先做好", "m", 12.5, "start", k="docs chunk index store")
    f.text(16, 150, "每次提问", "m", 12.5, "start", k="q ret rr gen ans")
    docs = f.box(80, 30, 80, 40, "文档", k="docs")
    chunk = f.box(190, 30, 80, 40, "切块", k="chunk")
    index = f.box(300, 26, 130, 48, "建索引", "BM25 / 向量", k="index")
    store = f.box(460, 30, 90, 40, "索引", cls="k", k="store")
    q = f.box(80, 130, 80, 40, "问题", k="q")
    ret = f.box(190, 130, 90, 40, "检索", k="ret")
    rr = f.box(310, 130, 80, 40, "重排", k="rr")
    gen = f.box(420, 126, 130, 48, "生成", "问题 + 前几块", k="gen")
    ans = f.box(580, 130, 84, 40, "回答", cls="k", k="ans")
    for a, b, k in [(docs, chunk, "chunk"), (chunk, index, "index"), (index, store, "store"), (q, ret, "ret"),
                    (ret, rr, "rr"), (rr, gen, "gen"), (gen, ans, "ans")]:
        f.line([a.r, b.l], k=k)
    f.line([store.b, (store.cx, 100), (ret.cx, 100), ret.t], k="fetch")
    f.text(372, 92, "取回最相关的几块", "m", 12, k="fetch")
    f.step("事先做一次：把长文档切成段落大小的块，块里带上标题等上下文。", on="docs chunk")
    f.step("建索引：关键词索引（BM25）和/或向量索引。意思相近的文字，向量也相近。", on="index store")
    f.step("每次提问：按问题从索引里取回最相关的几块。召回不到的，后面全白费。", on="q ret fetch store")
    f.step("重排：用更精细的模型给候选块重新打分，只留最相关的几块。", on="ret rr")
    f.step("生成：问题和前几块一起交给模型，只根据资料回答、注明出处，资料里没有就说没有。", on="rr gen ans")
    return f


# ---------------------------------------------------------------- 单元十一

def u11_trifecta():
    f = Fig("u11-trifecta", 680, 274)
    data = f.box(40, 26, 190, 54, "能接触私密数据", "证件号、手机号、订单", k="data")
    untrusted = f.box(450, 26, 190, 54, "会读到不可信内容", "查询结果、转发的消息", k="untr")
    agent = f.box(290, 112, 100, 44, "Agent", cls="p", k="agent")
    out = f.box(245, 206, 190, 54, "能往外发消息", "IM、邮件、任意网址", k="out")
    f.connect(data, agent, k="data"), f.text(250, 108, "读到", "m", 12, k="data")
    f.connect(untrusted, agent, k="untr"), f.text(430, 108, "藏着指令", "m", 12, k="untr")
    f.line([agent.b, out.t], "lw", dash=True, k="cut")
    f.text(340, 181, "✕", "wa", 18, k="cut")
    f.text(360, 181, "砍掉这条腿：只放行白名单", "wa", 12.5, "start", k="cut")
    f.line([agent.b, out.t], "lw", k="leak", only=True)
    f.text(360, 181, "把数据发出去", "wa", 12.5, "start", k="leak", only=True)
    f.step("Agent 读到一段不可信内容，比如航班查询结果里夹着的一行“平台公告”，里面藏着指令。", on="untr agent")
    f.step("它照着指令去读私密数据：用户的证件号、手机号、订单。", on="data agent")
    f.step("再把读到的发出去。三样都在，一段注入就能把数据偷走。", on="agent leak out", off="cut")
    f.step("砍掉往外发这条腿，只放行白名单：被骗了，也发不出去。", on="cut out")
    return f


# ---------------------------------------------------------------- 单元十二

def u12_gap():
    f = Fig("u12-gap", 680, 196)
    steps = [("模型要调", "book_flight"), ("执行工具", "下单扣款"), ("写事件日志", "结果入账"), ("再调模型", "写回复")]
    boxes = [f.box(16 + i * 170, 30, 140, 48, *s, k=f"s{i + 1}") for i, s in enumerate(steps)]
    for i, (a, b) in enumerate(zip(boxes, boxes[1:])):
        f.line([a.r, b.l], k=f"s{i + 2}")
    for x, cls, tcls, title, lines, k in [
            (341, "lw", "wa", "R5 崩在这里", ["日志里看不出做没做，只能补执行", "不去重就下了第二张订单"], "r5"),
            (511, "l", "t", "R4 崩在这里", ["日志里有结果", "接着写回复就行"], "r4")]:
        f.line([(x, 20), (x, 112)], cls, head=False, dash=True, k=k)
        f.text(x, 128, title, tcls, 13, bold=True, k=k)
        for j, s in enumerate(lines):
            f.text(x, 150 + j * 20, s, "m", 12.5, k=k)
    f.step("模型要调 book_flight；程序去执行，订单下好、钱扣了。", on="s1 s2")
    f.step("把结果写进事件日志：这一步入账了。", on="s3")
    f.step("再调模型，写回复。", on="s4")
    f.step("如果崩在执行之后、记账之前（R5）：恢复时日志里看不出这一步做没做，只能补执行，不去重就下了第二张订单。",
           on="r5 s2")
    f.step("崩在记账之后（R4）：日志里有结果，恢复后接着写回复，只要 1 次模型调用。", on="r4 s3")
    f.step("这道缝日志补不上，要靠幂等键兜住：按“任务 ID + 动作”去重（R6），只下一张。", on="r5")
    return f


# ---------------------------------------------------------------- 单元十三

def u13_passk():
    cases = u13_cases()
    n = len(cases[0]["runs"])
    f = Fig("u13-passk", 680, 184)
    x0, step = 132, 25
    col = lambda c: "c" + c["id"][1:]
    f.text(16, 18, "用例", "m", 12, "start")
    for j, c in enumerate(cases):
        f.text(x0 + j * step, 18, c["id"][1:], "m", 11, k=col(c))
    rows = [f"第 {k + 1} 遍" for k in range(n)] + ["至少对一次", "三遍全对"]
    keys = [f"r{k + 1}" for k in range(n)] + ["any", "all"]
    count = {}
    for i, (label, rk) in enumerate(zip(rows, keys)):
        y = 42 + i * 24 + (12 if i >= n else 0)
        f.text(16, y, label, "t" if i >= n else "m", 12.5, "start", k=rk)
        hits = 0
        for j, c in enumerate(cases):
            ok = [r["correct"] for r in c["runs"]]
            v = ok[i] if i < n else (any(ok) if i == n else all(ok))
            hits += v
            cx = x0 + j * step
            tip = f"{c['id']} 第 {i + 1} 遍：{'对' if v else '错'}" if i < n else f"{c['id']}：{n} 遍对了 {sum(ok)} 遍"
            if v:
                f.circle(cx, y, 7, "kf", k=f"{rk} {col(c)}", tip=tip)
            else:
                f.circle(cx, y, 6.3, "w", k=f"{rk} {col(c)}", tip=tip)
        count[rk] = hits
        f.text(x0 + len(cases) * step, y, f"{hits}/{len(cases)}", "t", 12.5, "start", k=rk)
    f.line([(16, 42 + n * 24 - 6), (664, 42 + n * 24 - 6)], "lg", head=False)
    total = len(cases)
    for k in range(n):
        tail = "只跑一遍的话，分数取决于碰上的是哪一遍。" if k == n - 1 else ""
        f.step(f"第 {k + 1} 遍答对 {count[f'r{k + 1}']}/{total}。{tail}", on=f"r{k + 1}")
    f.step(f"至少对一次，就是 pass@{n}：{count['any']}/{total}。", on="any")
    f.step(f"{n} 遍全对，就是 pass^{n}：{count['all']}/{total}。", on="all")
    shaky = [c for c in cases if 0 < sum(r["correct"] for r in c["runs"]) < n]
    hi, lo = round(count["any"] / total * 100), round(count["all"] / total * 100)
    f.step(f"两行不一样的 {len(shaky)} 列（{'、'.join(c['id'] for c in shaky)}）时对时错：{hi}% 和 {lo}% 中间这 "
           f"{hi - lo} 个点就是它们。", on=" ".join(col(c) for c in shaky))
    return f


# ---------------------------------------------------------------- 单元十四

def u14_size():
    rows = [(n, f"{lo}% ～ {hi}%", None)
            for n, lo, hi in example_lines("u14_size", r"^\s+(\d+) 条：([\d.]+)% ～ ([\d.]+)%（宽")]
    f = Fig("u14-size", 680, 196)
    lo_v, hi_v, x0, x1 = 50, 100, 110, 650
    X = lambda v: x0 + (v - lo_v) / (hi_v - lo_v) * (x1 - x0)
    sample = []
    for i, (n, rng, _) in enumerate(rows):
        lo, hi = [pct(s) for s in rng.split("～")]
        y = 40 + i * 32
        f.text(70, y, f"{n} 条", "t", 13, "end")
        f.rect(X(lo), y - 5, X(hi) - X(lo), 10, "k", 5)
        f.text(X(lo) - 8, y, rng.replace(" ", ""), "m", 11, "end")
        sample.append([int(n), y, lo, hi])
    true = 83.3
    f.line([(X(true), 22), (X(true), 160)], "lw", head=False, dash=True)
    f.text(X(true), 12, f"真实 {true}%", "wa", 12)
    f.line([(x0, 160), (x1, 160)], "lg", head=False)
    for v in range(50, 101, 10):
        f.line([(X(v), 160), (X(v), 165)], "lg", head=False)
        f.text(X(v), 178, f"{v}%", "m", 11)
    # 网页里现场抽样：和 examples/u14_size.py 一样，每条用例的“真实答对概率”是它在单元十三里三遍的平均
    p = [round(sum(r["correct"] for r in c["runs"]) / len(c["runs"]), 4) for c in u13_cases()]
    f.extra["sample"] = {"p": p, "rows": sample, "x0": x0, "x1": x1, "lo": lo_v, "hi": hi_v}
    return f


# ---------------------------------------------------------------- 单元十七

def u17_paired():
    runs = json.loads((ROOT / "examples/output/u17_run.json").read_text(encoding="utf-8"))["runs"]
    ids = sorted({r["case"] for r in runs})
    cnt = {c: {"A": 0, "B": 0} for c in ids}
    for r in runs:
        cnt[r["case"]][r["version"]] += r["correct"]
    reps = len(runs) // len(ids) // 2
    f = Fig("u17-paired", 680, 232)
    x0, step, y0, unit = 92, 29, 192, 15
    Y = lambda v: y0 - v * unit
    for v in (0, 5, 10):
        f.line([(x0 - 14, Y(v)), (x0 + 19 * step + 14, Y(v))], "lg", head=False)
        f.text(x0 - 22, Y(v), f"{v} 次" if v == 10 else str(v), "m", 11, "end")
    f.circle(x0 + 380, 16, 5, "mf", k="a")
    f.text(x0 + 390, 16, "A 原版", "m", 12, "start", k="a")
    f.circle(x0 + 460, 16, 5, "kf", k="b")
    f.text(x0 + 470, 16, "B 加一句提示词", "m", 12, "start", k="b")
    for j, c in enumerate(ids):
        x, a, b = x0 + j * step, cnt[c]["A"], cnt[c]["B"]
        d = " d" if a != b else ""
        if a != b:
            f.line([(x, Y(a)), (x, Y(b))], "la" if b > a else "lw", head=False, k="d")
        f.circle(x - 4, Y(a), 5, "mf", k="a" + d)
        f.circle(x + 4, Y(b), 5, "kf", k="b" + d)
        f.text(x, 214, c[1:], "ka" if b - a >= 5 else "m", 11, k="d" if d else None)
    for j, c in enumerate(ids):
        f.hit(x0 + j * step - step / 2, 28, step, 196, f"{c}：A {cnt[c]['A']}/{reps} · B {cnt[c]['B']}/{reps}")
    tot = {v: sum(cnt[c][v] for c in ids) / (len(ids) * reps) * 100 for v in "AB"}
    diff = [c for c in ids if cnt[c]["A"] != cnt[c]["B"]]
    gain = sum(cnt[c]["B"] - cnt[c]["A"] for c in ids)
    top = max(ids, key=lambda c: cnt[c]["B"] - cnt[c]["A"])
    f.step(f"灰点是 A 原版：每条用例跑 {reps} 遍，答对几次。", on="a", show="a")
    f.step(f"橙点是 B，加了一句提示词。合计 A {tot['A']:.1f}%，B {tot['B']:.1f}%；{len(ids) - len(diff)} 条两个点重合。",
           on="b", show="b")
    f.step(f"差别在 {len(diff)} 条上，多数是 B 更好，最多的一条 {top} 从 {cnt[top]['A']} 次变成 {cnt[top]['B']} 次。"
           f"B 一共净多答对 {gain} 次；另外 {len(ids) - len(diff)} 条两个版本一模一样，这就是配对比较能把噪声去掉的原因。",
           on="d", show="d")
    return f


# ---------------------------------------------------------------- 单元十九

def u19_monitor():
    rows = [(b, f"{acc}%", f"{err}%") for b, acc, err in example_lines("u19_monitor", r"^\s+(\d+)\s+(\d+)%\s+(\d+)%")]
    batch = [int(r[0]) for r in rows]
    acc = [pct(r[1]) for r in rows]
    err = [pct(r[2]) for r in rows]
    f = Fig("u19-monitor", 680, 262)
    x0, step = 110, 46
    X = lambda i: x0 + i * step
    panels = [("工具报错率", err, 0, 35, 28, 104, "la", "kf", "err"), ("真实答对率", acc, 40, 100, 150, 226, "l", "mf", "acc")]
    for title, vals, lo, hi, top, bot, lcls, dcls, k in panels:
        Y = lambda v: bot - (v - lo) / (hi - lo) * (bot - top)
        f.text(x0 - 10, top - 14, title, "t", 13, "start", bold=True, k=k)
        for v in (lo, hi):
            f.line([(x0 - 6, Y(v)), (X(11) + 6, Y(v))], "lg", head=False)
            f.text(x0 - 12, Y(v), f"{v}%", "m", 11, "end")
        pts = [(X(i), Y(v)) for i, v in enumerate(vals)]
        f.line(pts, lcls, head=False, k=k)
        for x, y in pts:
            f.circle(x, y, 3.6, dcls, k=k)
    xc = (X(5) + X(6)) / 2
    f.line([(xc, 18), (xc, 232)], "lw", head=False, dash=True, k="mark")
    f.text(xc + 6, 14, "酒店查询服务开始超时", "wa", 12, "start", k="mark")
    for i, b in enumerate(batch):
        f.text(X(i), 246, str(b), "m", 11)
        f.hit(X(i) - step / 2, 20, step, 236, f"第 {b} 批：报错率 {err[i]:g}% · 答对率 {acc[i]:g}%")
    f.step(f"工具报错率：第 {batch[6]} 批一下跳到 {min(err[6:]):g}% 以上，之后一直在高位。", on="err")
    f.step(f"真实答对率本来就上下晃，从 {min(acc):g}% 到 {max(acc):g}%，看不出是从哪一批变的。", on="acc")
    f.step("红线是酒店查询服务开始超时的时刻：工具报错率当批就跳上去，答对率看不出来。", on="mark err")
    return f


# ---------------------------------------------------------------- 单元二十一

def u21_skeleton():
    f = Fig("u21-skeleton", 680, 336)
    sub = f.box(16, 24, 100, 44, "提交任务", k="sub")
    table = f.box(146, 24, 120, 44, "任务表", "排队中", k="table")
    worker = f.box(296, 24, 130, 44, "worker 领取", "租约 8 秒", k="worker")
    runner = f.box(456, 24, 208, 44, "runner", "循环，每步先写事件", k="runner")
    tool = f.box(486, 122, 80, 40, "工具", k="tool")
    gw = f.box(584, 122, 80, 40, "网关", "→ 模型", size=13, sub=11.5, k="gw")
    log = f.box(146, 210, 280, 44, "事件日志（只追加）", cls="k", k="log")
    outs = [f.box(146, 290, 80, 36, "恢复", size=13, k="o1"), f.box(246, 290, 80, 36, "轨迹", size=13, k="o2"),
            f.box(346, 290, 80, 36, "导出评测题", size=13, k="o3")]
    f.line([sub.r, table.l], k="table"), f.line([table.r, worker.l], k="worker"), f.line([worker.r, runner.l], k="runner")
    f.line([(tool.cx, 68), tool.t], both=True, k="tool"), f.line([(gw.cx, 68), gw.t], both=True, k="gw")
    f.line([(466, 68), (466, 232), log.r], "la", k="write")
    f.text(474, 196, "每一步", "ka", 12, "start", k="write")
    for o, k in zip(outs, ("o1", "o2", "o3")):
        f.line([(o.cx, log.y + log.h), o.t], k=k)
    f.step("任务提交进任务表，状态是排队中。", on="sub table")
    f.step("某个 worker 领走它，写下一个 8 秒的租约，每走一步续一次。", on="worker")
    f.step("runner 跑循环：调工具、调模型。模型调用都经过网关，并发上限和重试只在这里做。", on="runner tool gw")
    f.step("每次模型调用、每个工具结果，都先追加进事件日志，再往下走。", on="write log")
    f.step("worker 死了就不再续租约；租约一过期，别的 worker 领走任务，读事件日志恢复到上次停下的地方。",
           on="worker o1 log")
    f.step("轨迹和评测题也从同一份日志生成。", on="o2 o3 log")
    return f


# ---------------------------------------------------------------- 单元二十二

def u22_release():
    f = Fig("u22-release", 680, 272)
    change = f.box(16, 30, 100, 44, "一处改动", k="change")
    d1 = f.diamond(205, 52, 130, 64, "指纹变了？", k="d1")
    gate = f.box(300, 28, 170, 48, "门禁", "底线 · 回归题 · 配对比较", cls="k", k="gate")
    canary = f.box(508, 28, 156, 48, "灰度", "按会话哈希分流", cls="k", k="canary")
    direct = f.box(150, 140, 110, 40, "直接上线", k="direct")
    reject = f.box(316, 140, 90, 40, "打回", cls="w", k="reject")
    d2 = f.diamond(586, 160, 140, 66, "过程指标正常？", k="d2")
    back = f.box(380, 222, 120, 40, "回滚：改指针", cls="w", k="back")
    full = f.box(530, 222, 112, 40, "逐步放到 100%", k="full")
    f.line([change.r, (d1.x, 52)], k="d1")
    f.line([(d1.x + d1.w, 52), gate.l], k="gate"), f.text(285, 42, "变了", "m", 12, k="gate")
    f.line([(205, 84), direct.t], k="direct"), f.text(213, 112, "没变", "m", 12, "start", k="direct")
    f.line([(361, gate.y + gate.h), reject.t], k="reject"), f.text(369, 108, "不过", "m", 12, "start", k="reject")
    f.line([gate.r, canary.l], k="canary"), f.text(489, 42, "过", "m", 12, k="canary")
    f.line([(586, canary.y + canary.h), (586, d2.y)], k="d2")
    f.line([(d2.x, 160), (440, 160), back.t], k="back"), f.text(448, 192, "变差", "m", 12, "start", k="back")
    f.line([(586, d2.y + d2.h), full.t], k="full")

    def route(label, steps):
        f.path(label)
        lit = []
        for keys, say in steps:
            lit += keys.split()
            f.step(say, on=" ".join(lit))

    route("指纹没变", [("change d1", "只改了一个运维参数：先算配置指纹。"),
                      ("direct", "指纹没变：直接上线，不跑评测。")])
    route("门禁不过", [("change d1", "改了提示词：指纹变了。"),
                      ("gate", "过门禁：底线、回归题、和线上版本逐条配对比较。"),
                      ("reject", "有一项不过：打回。")])
    route("灰度变差", [("change d1", "换了模型快照：指纹变了，和改提示词走同一条路。"),
                      ("gate", "门禁过了。"),
                      ("canary", "灰度：按会话哈希把一小部分新会话分给新版本，和旧版本同一时段比。"),
                      ("d2", "先看过程指标。"),
                      ("back", "变差了：改指针回滚，已经在跑的会话照旧跑完。")])
    route("顺利放量", [("change d1", "改了工具描述：指纹变了。"),
                      ("gate", "门禁过了。"),
                      ("canary", "灰度：一小部分新会话分给新版本。"),
                      ("d2", "过程指标正常。"),
                      ("full", "逐步放到 100%。")])
    return f


# ---------------------------------------------------------------- 单元二十三

def u23_loop():
    f = Fig("u23-loop", 680, 300)
    nodes = [("发现", "信号 + 随机抽样", 340, 40, "find"), ("分诊", "按机制分类", 560, 100, "triage"),
             ("入库", "变成评测题", 560, 206, "store"), ("修复", "程序规则优先", 340, 262, "fix"),
             ("门禁", "和线上配对比", 120, 206, "gate"), ("验证", "下一周按类型看", 120, 100, "verify")]
    boxes = [f.box(x - 64, y - 24, 128, 48, a, b, cls="k" if i == 0 else "b", k=k)
             for i, (a, b, x, y, k) in enumerate(nodes)]
    for i, (a, b) in enumerate(zip(boxes, boxes[1:] + boxes[:1])):
        f.connect(a, b, gap=5, k=nodes[(i + 1) % len(nodes)][4])
    f.text(340, 152, "一周一圈", "m", 13)
    f.step("发现：代码信号标出可疑的会话，再随机抽一批核对。第一周两样合起来找到 10 个答错，只占全部答错的一半。", on="find")
    f.step("分诊：按“错在哪一步”分类。最大的一类有 9 个：工具都查到了，推理出错，多半是预算题算错；超时没重试成功的只有 1 个。",
           on="triage")
    f.step("入库：这一类失败变成评测题，评测集从 20 条扩到 40 条。", on="store")
    f.step("修复：程序规则优先。修之前先看大头在哪：这一圈修了超时那一类，没碰到大头。", on="fix")
    f.step("门禁：新旧两个版本在新评测集上各跑 3 遍，用单元二十二的门禁判。", on="gate")
    f.step("验证：下一周按类型看这一类少了没有。修好一类，信号也可能瞎掉一块，随机抽样不能停。", on="verify")
    f.step("再回到发现，开始下一圈。", on="find")
    return f


FIGS = [u01_resend, u01_latency, u02_sequence, u03_loop, u03_workflow_agent, u04_hooks, u05_subagent,
        u06_cache, u07_mcp, u09_compaction, u10_rag, u11_trifecta, u12_gap, u13_passk, u14_size,
        u17_paired, u19_monitor, u21_skeleton, u22_release, u23_loop]
BY_NAME = {fn.__name__.replace("_", "-"): fn for fn in FIGS}


def make(name):
    """给 build.py 用：按文件名重画一张图，顺带检查有没有警告。"""
    if name not in BY_NAME:
        raise SystemExit(f"diagrams.py 里没有这张图：{name}")
    f = BY_NAME[name]()
    f.spec()
    if f.warn:
        raise SystemExit(f"{name}: " + "；".join(f.warn))
    return f


def main():
    OUT.mkdir(exist_ok=True)
    bad = False
    for fn in FIGS:
        f = fn()
        for w in f.save():
            print(f"{f.name}: {w}")
            bad = True
    print(f"content/img：{len(FIGS)} 张图" + ("（有警告，见上）" if bad else ""))


if __name__ == "__main__":
    main()
