"""生成正文里的图：content/img/*.svg。只用标准库。

    python scripts/diagrams.py

每张图是一个函数，坐标手写。SVG 里自带一份浅色 / 深色样式，在 GitHub 上单独看也能读；
scripts/build.py 把它们内联进网页时去掉这份样式，换成跟着网页主题走的变量（见 site_css）。
数据图（单元十三、十四、十七、十九）从录下的运行结果或正文的表格里取数，不手抄数字。
"""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "content" / "img"

LIGHT = dict(bg="#ffffff", fill="#f5f7fa", stroke="#c6ccd6", acc="#2f6bff", accf="#edf2ff",
             red="#d14343", redf="#fdeeee", fg="#1d2129", mut="#6b7280", line="#8a93a3")
DARK = dict(bg="#0f1115", fill="#181c23", stroke="#3b424e", acc="#6b97ff", accf="#1a2238",
            red="#f06a6a", redf="#351b1e", fg="#e6e8eb", mut="#9aa1ad", line="#7b8494")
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
    """给 build.py 用：网页里的图跟着网页的深浅色切换。"""
    var = {k: f"var(--dg-{k})" for k in LIGHT}
    light = ";".join(f"--dg-{k}:{v}" for k, v in LIGHT.items())
    dark = ";".join(f"--dg-{k}:{v}" for k, v in DARK.items())
    return (f":root{{{light}}}"
            f"@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{{dark}}}}}"
            f":root[data-theme=dark]{{{dark}}}"
            "figure.dg{margin:1.4em 0 .6em;overflow-x:auto}"
            "figure.dg svg{display:block;width:100%;height:auto;min-width:520px}"
            "figure.dg text{font-family:inherit}" + css(var, "figure.dg "))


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

    def _check(self, x, y):
        if not (-1 <= x <= self.w + 1 and -1 <= y <= self.h + 1):
            self.warn.append(f"出界 ({x:.0f},{y:.0f})")

    def text(self, x, y, s, cls="t", size=14, anchor="middle", bold=False):
        self._check(x, y)
        b = ' font-weight="600"' if bold else ""
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" font-size="{size}" text-anchor="{anchor}" '
                          f'dominant-baseline="central"{b}>{html.escape(s)}</text>')

    def rect(self, x, y, w, h, cls="b", r=8):
        self._check(x, y), self._check(x + w, y + h)
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" class="{cls}"/>')
        return Box(x, y, w, h)

    def box(self, x, y, w, h, *lines, cls="b", size=14, sub=12, r=8, tcls="t"):
        """一个框，里面一到两行字：第一行是名字，第二行是小一号的说明。"""
        b = self.rect(x, y, w, h, cls, r)
        rows = [(s, size, tcls, True) if i == 0 else (s, sub, "m", False) for i, s in enumerate(lines)]
        heights = [sz * 1.3 for _, sz, _, _ in rows]
        yy = b.cy - sum(heights) / 2
        for (s, sz, c, bold), hh in zip(rows, heights):
            if tw(s, sz) > w - 10:
                self.warn.append(f"字出框：{s}")
            self.text(b.cx, yy + hh / 2, s, c, sz, bold=bold and len(rows) > 1)
            yy += hh
        return b

    def diamond(self, cx, cy, w, h, s, cls="b", size=13):
        pts = f"{cx},{cy - h / 2} {cx + w / 2},{cy} {cx},{cy + h / 2} {cx - w / 2},{cy}"
        self.parts.append(f'<polygon points="{pts}" class="{cls}"/>')
        if tw(s, size) > w * 0.68:
            self.warn.append(f"字出菱形：{s}")
        self.text(cx, cy, s, "t", size)
        b = Box(cx - w / 2, cy - h / 2, w, h)
        return b

    def line(self, pts, cls="l", head=True, dash=False, both=False):
        for p in pts:
            self._check(*p)
        d = ' stroke-dasharray="5 4"' if dash else ""
        p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        self.parts.append(f'<polyline points="{p}" class="{cls}"{d}/>')
        hc = {"l": "hl", "la": "ha", "lw": "hw"}.get(cls, "hl")
        if head:
            self._head(pts[-2], pts[-1], hc)
        if both:
            self._head(pts[1], pts[0], hc)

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

    def save(self):
        style = f"text{{font-family:{FONT}}}" + css(LIGHT) + \
            f"@media (prefers-color-scheme:dark){{{css(DARK)}}}"
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
               f'height="{self.h}" role="img"><style>{style}</style>'
               f'<rect class="bg" width="{self.w}" height="{self.h}" rx="10"/>' + "".join(self.parts) + "</svg>\n")
        (OUT / f"{self.name}.svg").write_text(svg, encoding="utf-8")
        return self.warn


def md_table(unit_file, header_start):
    """从正文里取一张表：第一列以 header_start 开头的那张。返回去掉表头的各行。"""
    lines = (ROOT / "content" / unit_file).read_text(encoding="utf-8").split("\n")
    for i, line in enumerate(lines):
        if line.startswith("| " + header_start):
            rows = []
            for row in lines[i + 2:]:
                if not row.startswith("|"):
                    break
                rows.append([c.strip() for c in row.strip().strip("|").split("|")])
            return rows
    raise SystemExit(f"{unit_file} 里没找到以 {header_start} 开头的表")


def pct(s):
    return float(re.search(r"[\d.]+", s).group())


# ---------------------------------------------------------------- 单元一

def u01_resend():
    f = Fig("u01-resend", 680, 176)
    seg = {"system": 72, "user": 58, "assistant": 92}
    for row in range(3):
        y = 20 + row * 52
        f.text(16, y + 17, f"第 {row + 1} 次调用", "m", 13, "start")
        x = 104
        msgs = ["system"] + [m for k in range(row) for m in ("user", "assistant")] + ["user"]
        names = ["system"] + [f"{m} {k + 1}" for k in range(row) for m in ("user", "assistant")] + [f"user {row + 1}"]
        for i, (m, s) in enumerate(zip(msgs, names)):
            new = row == 0 or i == len(msgs) - 1
            f.box(x, y, seg[m], 34, s, cls="k" if new else "b", size=13)
            x += seg[m] + 4
        f.line([(x + 4, y + 17), (x + 30, y + 17)])
        f.box(x + 34, y, 76, 34, f"回复 {row + 1}", cls="p", size=13)
    return f


def u01_latency():
    f = Fig("u01-latency", 680, 172)
    x0, s = 122, 41            # 横轴：每秒 41 像素
    rows = [("短回答", "约 50 token", 1.7), ("长回答", "约 560 token", 12.8)]
    f.text(x0 - 2, 16, "首字约 0.5 秒", "ka", 12, "start")
    for i, (name, sub, total) in enumerate(rows):
        y = 32 + i * 54
        f.text(16, y + 6, name, "t", 13, "start")
        f.text(16, y + 24, sub, "m", 11.5, "start")
        f.rect(x0, y, 0.55 * s, 30, "kf", 3)
        x = x0 + 0.55 * s + 3
        while x < x0 + total * s:
            f.rect(x, y + 6, 2.2, 18, "mf", 1)
            x += 5
        label = "1.7 秒" if total < 5 else "约 13 秒"
        if total < 5:
            f.text(x + 6, y + 15, label, "t", 12.5, "start")
        else:
            f.text(x0 + total * s, y - 8, label, "t", 12.5, "end")
    f.line([(x0, 140), (x0 + 13 * s, 140)], "lg", head=False)
    for sec in range(0, 14, 2):
        f.line([(x0 + sec * s, 140), (x0 + sec * s, 145)], "lg", head=False)
        f.text(x0 + sec * s, 156, f"{sec}" if sec < 12 else "12 秒", "m", 11)
    return f


# ---------------------------------------------------------------- 单元二

def u02_sequence():
    f = Fig("u02-sequence", 680, 328)
    M, C, D = 120, 370, 592
    f.box(40, 14, 160, 46, "模型", "屋里的专家")
    f.box(290, 14, 160, 46, "你的代码", "门外的跑腿")
    f.box(532, 14, 120, 46, "数据库", "迷你值班现场")
    for x in (M, C, D):
        f.line([(x, 62), (x, 316)], "lg", head=False, dash=True)
    msgs = [(C, M, 96, "① messages + 3 个工具定义", False),
            (M, C, 140, "② tool_calls：get_metrics", False),
            (C, D, 184, "③ 解析、校验、执行", False),
            (D, C, 214, "监控指标", True),
            (C, M, 258, "④ 全部消息再发一遍", False),
            (M, C, 302, "⑤ tool_calls：query_slow_log", False)]
    for a, b, y, s, ret in msgs:
        f.line([(a, y), (b, y)], "l", dash=ret)
        f.text((a + b) / 2, y - 10, s, "m" if ret else "t", 12.5)
    return f


# ---------------------------------------------------------------- 单元三

def u03_loop():
    f = Fig("u03-loop", 680, 216)
    start = f.box(16, 30, 110, 44, "system + user", size=13)
    call = f.box(150, 30, 112, 44, "① 调模型")
    keep = f.box(286, 30, 130, 44, "② 回复追加进历史")
    dia = f.diamond(495, 52, 150, 66, "③ 有工具调用？")
    end = f.box(602, 30, 64, 44, "结束", "返回回复", cls="k")
    run = f.box(430, 150, 130, 44, "④ 逐个执行工具")
    add = f.box(140, 150, 132, 44, "⑤ 结果追加进历史")
    f.line([start.r, call.l]), f.line([call.r, keep.l]), f.line([keep.r, (dia.x, 52)])
    f.line([(dia.x + dia.w, 52), end.l]), f.text(586, 40, "否", "m", 12)
    f.line([(495, 85), run.t]), f.text(505, 118, "是", "m", 12, "start")
    f.line([run.l, add.r])
    f.line([add.t, call.b]), f.text(216, 112, "最多 max_turns 轮", "m", 12, "start")
    return f


def u03_workflow_agent():
    f = Fig("u03-workflow-agent", 680, 322)
    f.text(175, 20, "Workflow：写死三步", "t", 14, bold=True)
    f.text(520, 20, "Agent：S4 的一次运行", "t", 14, bold=True)
    f.line([(352, 12), (352, 310)], "lg", head=False)
    left = [f.box(65, 44, 170, 38, "查指标"), f.box(65, 96, 170, 38, "查慢日志"),
            f.box(65, 148, 170, 38, "让模型下结论"), f.box(65, 200, 170, 38, "答成锁等待 ✗", cls="w")]
    f.box(248, 96, 92, 38, "查错误日志", cls="g", tcls="m", size=12.5)
    right = [f.box(435, 44, 170, 38, "查指标"), f.box(435, 96, 170, 38, "查慢日志"),
             f.box(435, 148, 170, 50, "查错误日志", "No space left on device", cls="k"),
             f.box(435, 214, 170, 38, "下结论"), f.box(435, 266, 170, 38, "磁盘写满 ✓", cls="k")]
    for col in (left, right):
        for a, b in zip(col, col[1:]):
            f.line([a.b, b.t])
    return f


# ---------------------------------------------------------------- 单元四

def u04_hooks():
    f = Fig("u04-hooks", 680, 284)
    dy = 18
    ctx = f.box(20, 40 + dy, 156, 40, "① 组装上下文", cls="k")
    call = f.box(206, 40 + dy, 94, 40, "调模型")
    dia = f.diamond(390, 60 + dy, 140, 64, "有工具调用？")
    fin = f.box(488, 36 + dy, 176, 48, "④ 想结束时", "结论合格吗？", cls="k")
    done = f.box(530, 130 + dy, 92, 40, "结束")
    pre = f.box(316, 124 + dy, 148, 44, "② 执行前", "这个调用能执行吗？", cls="k")
    run = f.box(330, 206 + dy, 120, 40, "执行工具")
    post = f.box(96, 202 + dy, 184, 48, "③ 执行后", "结果整理好再交给模型", cls="k")
    add = f.box(20, 124 + dy, 150, 44, "追加进历史")
    f.line([ctx.r, call.l]), f.line([call.r, (dia.x, dia.cy)])
    f.line([(dia.x + dia.w, dia.cy), fin.l]), f.text(474, 50 + dy, "没有", "m", 12)
    f.line([fin.b, done.t]), f.text(584, 110 + dy, "合格", "m", 12, "start")
    f.line([(540, fin.y), (540, 16), (60, 16), (60, ctx.y)])
    f.text(300, 8 + 1, "不合格：补一句话，再来一轮", "m", 12)
    f.line([(390, dia.y + dia.h), pre.t]), f.text(398, 110 + dy, "有", "m", 12, "start")
    f.line([pre.b, run.t]), f.text(398, 190 + dy, "能", "m", 12, "start")
    f.line([pre.l, add.r]), f.text(243, 136 + dy, "不能：把原因当结果", "m", 12)
    f.line([run.l, post.r])
    f.line([(130, post.y), (130, add.y + add.h)])
    f.line([(98, add.y), (98, ctx.y + ctx.h)])
    return f


# ---------------------------------------------------------------- 单元五

def u05_subagent():
    f = Fig("u05-subagent", 680, 322)
    f.text(150, 18, "主 Agent 的 messages", "t", 13, bold=True)
    f.text(530, 18, "子 Agent 的 messages", "t", 13, bold=True)
    f.box(50, 36, 200, 28, "system", size=12.5)
    f.box(50, 68, 200, 28, "user：这 4 台库逐台查一下", size=12.5)
    call = f.box(50, 100, 200, 28, "task：查 order-mysql-01", size=12.5)
    back = f.box(50, 132, 200, 28, "tool：结论，连接数打满", cls="k", size=12.5)
    f.text(150, 176, "……", "m", 13)
    f.box(410, 36, 240, 28, "system", size=12.5)
    brief = f.box(410, 68, 240, 28, "user：任务说明", size=12.5)
    f.box(410, 100, 240, 28, "tool：监控指标", size=12.5)
    f.box(410, 132, 240, 84, "tool：错误日志", "300 行刷屏的告警……", size=12.5)
    f.box(410, 220, 240, 40, "tool：慢查询日志", size=12.5)
    concl = f.box(410, 264, 240, 28, "assistant：结论，连接数打满", cls="k", size=12.5)
    f.text(530, 308, "做完就丢掉", "m", 12)
    f.line([call.r, brief.l], "l"), f.text(330, 82, "另起一个循环", "m", 12)
    f.line([concl.l, back.r], "la"), f.text(316, 236, "只交回结论", "ka", 12)
    return f


# ---------------------------------------------------------------- 单元六

def u06_cache():
    f = Fig("u06-cache", 680, 204)
    W = {"sys": 200, "old": 84, "new": 84, "state": 64, "time": 64}
    name = {"sys": "系统提示词和 5 份手册", "old": "旧工具结果", "new": "新工具结果", "state": "当前状态", "time": "当前时间"}
    rows = [("A 第 1 轮", 20, [("sys", "b"), ("old", "b"), ("state", "b")], None),
            ("A 第 2 轮", 58, [("sys", "k"), ("old", "k"), ("new", "p"), ("state", "p")], ("命中缓存", "ka")),
            ("B 第 1 轮", 118, [("time", "b"), ("sys", "b"), ("old", "b")], None),
            ("B 第 2 轮", 156, [("time", "w"), ("sys", "w"), ("old", "w"), ("new", "p")], ("全部重算", "wa"))]
    for label, y, segs, note in rows:
        f.text(16, y + 15, label, "m", 13, "start")
        x = 96
        for key, cls in segs:
            f.box(x, y, W[key], 30, name[key], cls=cls, size=12.5)
            x += W[key] + 4
        if note:
            f.text(x + 8, y + 15, note[0], note[1], 12.5, "start")
    return f


# ---------------------------------------------------------------- 单元七

def u07_mcp():
    f = Fig("u07-mcp", 680, 252)
    f.rect(16, 16, 324, 206, "p", 10)
    f.text(32, 36, "宿主：你的 Agent 程序", "t", 13, "start", bold=True)
    model = f.box(36, 60, 116, 40, "模型")
    loop = f.box(36, 140, 116, 40, "Agent 循环")
    ca = f.box(206, 76, 116, 40, "客户端 A")
    cb = f.box(206, 156, 116, 40, "客户端 B")
    sa = f.box(440, 66, 220, 56, "服务器 A：数据库查询", "本地，作为子进程启动")
    sb = f.box(440, 150, 220, 56, "服务器 B：Jira", "远程")
    f.line([model.b, loop.t], both=True)
    f.connect(loop, ca, both=True), f.connect(loop, cb, both=True)
    f.line([ca.r, sa.l], both=True), f.text(381, 86, "stdio", "m", 12)
    f.line([cb.r, sb.l], both=True), f.text(381, 166, "HTTP", "m", 12)
    f.text(550, 236, "initialize → tools/list → tools/call", "m", 12)
    return f


# ---------------------------------------------------------------- 单元九

def u09_compaction():
    f = Fig("u09-compaction", 680, 222)
    f.text(596, 14, "交接写对几个", "m", 12, "start")
    x0, old_w, recent_w = 118, 200, 258
    rows = [("A 完整历史", "full", "6 · 6 · 6"), ("B 截断", "cut", "2 · 2 · 3"),
            ("C 朴素摘要", "free", "6 · 5 · 5"), ("D 结构化摘要", "fields", "6 · 6 · 6")]
    for i, (label, kind, score) in enumerate(rows):
        y = 30 + i * 48
        f.text(16, y + 16, label, "t", 13, "start")
        if kind in ("full", "cut"):
            for j in range(5):
                xx = x0 + j * 40
                f.rect(xx, y, 9, 32, "kf" if kind == "full" else "g", 2)
                f.rect(xx + 11, y, 27, 32, "b" if kind == "full" else "g", 3)
            rx = x0 + old_w + 4
        else:
            f.rect(x0, y, 150, 32, "p", 6)
            f.text(x0 + 34, y + 16, "摘要" if kind == "free" else "按字段", "t", 12.5)
            for j in range(5):
                lost = kind == "free" and j == 3
                f.rect(x0 + 66 + j * 16, y + 4, 9, 24, "g" if lost else "kf", 2)
            rx = x0 + 154
        f.rect(rx, y, recent_w, 32, "b", 6)
        f.rect(rx + 14, y, 9, 32, "kf", 2)
        f.text(rx + recent_w / 2 + 10, y + 16, "最近 6 条消息", "t", 12.5)
        f.text(596, y + 16, score, "t", 13, "start")
    return f


# ---------------------------------------------------------------- 单元十

def u10_rag():
    f = Fig("u10-rag", 680, 200)
    f.text(16, 50, "事先做好", "m", 12.5, "start")
    f.text(16, 150, "每次提问", "m", 12.5, "start")
    docs = f.box(80, 30, 80, 40, "文档")
    chunk = f.box(190, 30, 80, 40, "切块")
    index = f.box(300, 26, 130, 48, "建索引", "BM25 / 向量")
    store = f.box(460, 30, 90, 40, "索引", cls="k")
    q = f.box(80, 130, 80, 40, "问题")
    ret = f.box(190, 130, 90, 40, "检索")
    rr = f.box(310, 130, 80, 40, "重排")
    gen = f.box(420, 126, 130, 48, "生成", "问题 + 前几块")
    ans = f.box(580, 130, 84, 40, "回答", cls="k")
    for a, b in [(docs, chunk), (chunk, index), (index, store), (q, ret), (ret, rr), (rr, gen), (gen, ans)]:
        f.line([a.r, b.l])
    f.line([store.b, (store.cx, 100), (ret.cx, 100), ret.t])
    f.text(372, 92, "取回最相关的几块", "m", 12)
    return f


# ---------------------------------------------------------------- 单元十一

def u11_trifecta():
    f = Fig("u11-trifecta", 680, 274)
    data = f.box(40, 26, 190, 54, "能接触私密数据", "监控、日志、会话里的 SQL")
    untrusted = f.box(450, 26, 190, 54, "会读到不可信内容", "转发的消息、错误日志")
    agent = f.box(290, 112, 100, 44, "Agent", cls="p")
    out = f.box(245, 206, 190, 54, "能往外发消息", "IM、邮件、任意网址")
    f.connect(data, agent), f.text(250, 108, "读到", "m", 12)
    f.connect(untrusted, agent), f.text(430, 108, "藏着指令", "m", 12)
    f.line([agent.b, out.t], "lw", dash=True)
    f.text(340, 181, "✕", "wa", 18)
    f.text(360, 181, "砍掉这条腿：只放行白名单", "wa", 12.5, "start")
    return f


# ---------------------------------------------------------------- 单元十二

def u12_gap():
    f = Fig("u12-gap", 680, 196)
    steps = [("模型要调", "create_ticket"), ("执行工具", "工单建好"), ("写事件日志", "结果入账"), ("再调模型", "写回复")]
    boxes = [f.box(16 + i * 170, 30, 140, 48, *s) for i, s in enumerate(steps)]
    for a, b in zip(boxes, boxes[1:]):
        f.line([a.r, b.l])
    for x, cls, tcls, title, lines in [
            (341, "lw", "wa", "R5 崩在这里", ["日志里看不出做没做，只能补执行", "不去重就建了第二张工单"]),
            (511, "l", "t", "R4 崩在这里", ["日志里有结果", "接着写回复就行"])]:
        f.line([(x, 20), (x, 112)], cls, head=False, dash=True)
        f.text(x, 128, title, tcls, 13, bold=True)
        for j, s in enumerate(lines):
            f.text(x, 150 + j * 20, s, "m", 12.5)
    return f


# ---------------------------------------------------------------- 单元十三

def u13_passk():
    cases = json.loads((ROOT / "examples/output/u13_run.json").read_text(encoding="utf-8"))["cases"]
    n = len(cases[0]["runs"])
    f = Fig("u13-passk", 680, 184)
    x0, step = 132, 25
    f.text(16, 18, "用例", "m", 12, "start")
    for j, c in enumerate(cases):
        f.text(x0 + j * step, 18, c["id"][1:], "m", 11)
    rows = [f"第 {k + 1} 遍" for k in range(n)] + ["至少对一次", "三遍全对"]
    for i, label in enumerate(rows):
        y = 42 + i * 24 + (12 if i >= n else 0)
        f.text(16, y, label, "t" if i >= n else "m", 12.5, "start")
        hits = 0
        for j, c in enumerate(cases):
            ok = [r["correct"] for r in c["runs"]]
            v = ok[i] if i < n else (any(ok) if i == n else all(ok))
            hits += v
            cx = x0 + j * step
            if v:
                f.parts.append(f'<circle cx="{cx}" cy="{y}" r="7" class="kf"/>')
            else:
                f.parts.append(f'<circle cx="{cx}" cy="{y}" r="6.3" class="w"/>')
        f.text(x0 + len(cases) * step, y, f"{hits}/{len(cases)}", "t", 12.5, "start")
    f.line([(16, 42 + n * 24 - 6), (664, 42 + n * 24 - 6)], "lg", head=False)
    return f


# ---------------------------------------------------------------- 单元十四

def u14_size():
    rows = md_table("14-eval-sets.md", "用例数 | 90% 的结果落在")
    f = Fig("u14-size", 680, 196)
    lo_v, hi_v, x0, x1 = 50, 100, 110, 650
    X = lambda v: x0 + (v - lo_v) / (hi_v - lo_v) * (x1 - x0)
    for i, (n, rng, _) in enumerate(rows):
        lo, hi = [pct(s) for s in rng.split("～")]
        y = 40 + i * 32
        f.text(70, y, f"{n} 条", "t", 13, "end")
        f.rect(X(lo), y - 5, X(hi) - X(lo), 10, "k", 5)
        f.text(X(lo) - 8, y, rng.replace(" ", ""), "m", 11, "end")
    true = 83.3
    f.line([(X(true), 22), (X(true), 160)], "lw", head=False, dash=True)
    f.text(X(true), 12, f"真实 {true}%", "wa", 12)
    f.line([(x0, 160), (x1, 160)], "lg", head=False)
    for v in range(50, 101, 10):
        f.line([(X(v), 160), (X(v), 165)], "lg", head=False)
        f.text(X(v), 178, f"{v}%", "m", 11)
    return f


# ---------------------------------------------------------------- 单元十七

def u17_paired():
    runs = json.loads((ROOT / "examples/output/u17_run.json").read_text(encoding="utf-8"))["runs"]
    ids = sorted({r["case"] for r in runs})
    cnt = {c: {"A": 0, "B": 0} for c in ids}
    for r in runs:
        cnt[r["case"]][r["version"]] += r["correct"]
    f = Fig("u17-paired", 680, 232)
    x0, step, y0, unit = 92, 29, 192, 15
    Y = lambda v: y0 - v * unit
    for v in (0, 5, 10):
        f.line([(x0 - 14, Y(v)), (x0 + 19 * step + 14, Y(v))], "lg", head=False)
        f.text(x0 - 22, Y(v), f"{v} 次" if v == 10 else str(v), "m", 11, "end")
    f.parts.append(f'<circle cx="{x0 + 380}" cy="16" r="5" class="mf"/>')
    f.text(x0 + 390, 16, "A 原版", "m", 12, "start")
    f.parts.append(f'<circle cx="{x0 + 460}" cy="16" r="5" class="kf"/>')
    f.text(x0 + 470, 16, "B 加一句提示词", "m", 12, "start")
    for j, c in enumerate(ids):
        x, a, b = x0 + j * step, cnt[c]["A"], cnt[c]["B"]
        if a != b:
            f.line([(x, Y(a)), (x, Y(b))], "la" if b > a else "lw", head=False)
        f.parts.append(f'<circle cx="{x - 4}" cy="{Y(a):.1f}" r="5" class="mf"/>')
        f.parts.append(f'<circle cx="{x + 4}" cy="{Y(b):.1f}" r="5" class="kf"/>')
        f.text(x, 214, c[1:], "ka" if b - a >= 5 else "m", 11)
    return f


# ---------------------------------------------------------------- 单元十九

def u19_monitor():
    rows = md_table("19-online-eval.md", "批 | 真实答对")
    batch = [int(r[0]) for r in rows]
    acc = [pct(r[1]) for r in rows]
    err = [pct(r[2]) for r in rows]
    f = Fig("u19-monitor", 680, 262)
    x0, step = 110, 46
    X = lambda i: x0 + i * step
    panels = [("工具报错率", err, 0, 35, 28, 104, "la", "kf"), ("真实答对率", acc, 40, 100, 150, 226, "l", "mf")]
    for title, vals, lo, hi, top, bot, lcls, dcls in panels:
        Y = lambda v: bot - (v - lo) / (hi - lo) * (bot - top)
        f.text(x0 - 10, top - 14, title, "t", 13, "start", bold=True)
        for v in (lo, hi):
            f.line([(x0 - 6, Y(v)), (X(11) + 6, Y(v))], "lg", head=False)
            f.text(x0 - 12, Y(v), f"{v}%", "m", 11, "end")
        pts = [(X(i), Y(v)) for i, v in enumerate(vals)]
        f.line(pts, lcls, head=False)
        for x, y in pts:
            f.parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.6" class="{dcls}"/>')
    xc = (X(5) + X(6)) / 2
    f.line([(xc, 18), (xc, 232)], "lw", head=False, dash=True)
    f.text(xc + 6, 14, "错误日志服务开始超时", "wa", 12, "start")
    for i, b in enumerate(batch):
        f.text(X(i), 246, str(b), "m", 11)
    return f


# ---------------------------------------------------------------- 单元二十一

def u21_skeleton():
    f = Fig("u21-skeleton", 680, 336)
    sub = f.box(16, 24, 100, 44, "提交任务")
    table = f.box(146, 24, 120, 44, "任务表", "排队中")
    worker = f.box(296, 24, 130, 44, "worker 领取", "租约 8 秒")
    runner = f.box(456, 24, 208, 44, "runner", "循环，每步先写事件")
    tool = f.box(486, 122, 80, 40, "工具")
    gw = f.box(584, 122, 80, 40, "网关", "→ 模型", size=13, sub=11.5)
    log = f.box(146, 210, 280, 44, "事件日志（只追加）", cls="k")
    outs = [f.box(146, 290, 80, 36, "恢复", size=13), f.box(246, 290, 80, 36, "轨迹", size=13),
            f.box(346, 290, 80, 36, "导出评测题", size=13)]
    f.line([sub.r, table.l]), f.line([table.r, worker.l]), f.line([worker.r, runner.l])
    f.line([(tool.cx, 68), tool.t], both=True), f.line([(gw.cx, 68), gw.t], both=True)
    f.line([(466, 68), (466, 232), log.r], "la")
    f.text(474, 196, "每一步", "ka", 12, "start")
    for o in outs:
        f.line([(o.cx, log.y + log.h), o.t])
    return f


# ---------------------------------------------------------------- 单元二十二

def u22_release():
    f = Fig("u22-release", 680, 272)
    change = f.box(16, 30, 100, 44, "一处改动")
    d1 = f.diamond(205, 52, 130, 64, "指纹变了？")
    gate = f.box(300, 28, 170, 48, "门禁", "底线 · 回归题 · 配对比较", cls="k")
    canary = f.box(508, 28, 156, 48, "灰度", "按会话哈希分流", cls="k")
    direct = f.box(150, 140, 110, 40, "直接上线")
    reject = f.box(316, 140, 90, 40, "打回", cls="w")
    d2 = f.diamond(586, 160, 140, 66, "过程指标正常？")
    back = f.box(380, 222, 120, 40, "回滚：改指针", cls="w")
    full = f.box(530, 222, 112, 40, "逐步放到 100%")
    f.line([change.r, (d1.x, 52)])
    f.line([(d1.x + d1.w, 52), gate.l]), f.text(285, 42, "变了", "m", 12)
    f.line([(205, 84), direct.t]), f.text(213, 112, "没变", "m", 12, "start")
    f.line([(361, gate.y + gate.h), reject.t]), f.text(369, 108, "不过", "m", 12, "start")
    f.line([gate.r, canary.l]), f.text(489, 42, "过", "m", 12)
    f.line([(586, canary.y + canary.h), (586, d2.y)])
    f.line([(d2.x, 160), (440, 160), back.t]), f.text(448, 192, "变差", "m", 12, "start")
    f.line([(586, d2.y + d2.h), full.t])
    return f


# ---------------------------------------------------------------- 单元二十三

def u23_loop():
    f = Fig("u23-loop", 680, 300)
    nodes = [("发现", "信号 + 随机抽样", 340, 40), ("分诊", "按机制分类", 560, 100),
             ("入库", "变成评测题", 560, 206), ("修复", "程序规则优先", 340, 262),
             ("门禁", "和线上配对比", 120, 206), ("验证", "下一周按类型看", 120, 100)]
    boxes = [f.box(x - 64, y - 24, 128, 48, a, b, cls="k" if i == 0 else "b") for i, (a, b, x, y) in enumerate(nodes)]
    for a, b in zip(boxes, boxes[1:] + boxes[:1]):
        f.connect(a, b, gap=5)
    f.text(340, 152, "一周一圈", "m", 13)
    return f


FIGS = [u01_resend, u01_latency, u02_sequence, u03_loop, u03_workflow_agent, u04_hooks, u05_subagent,
        u06_cache, u07_mcp, u09_compaction, u10_rag, u11_trifecta, u12_gap, u13_passk, u14_size,
        u17_paired, u19_monitor, u21_skeleton, u22_release, u23_loop]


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
