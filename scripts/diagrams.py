"""生成正文里的图：content/img/*.svg。只用标准库。

    python scripts/diagrams.py

每张图是一个函数，坐标手写。SVG 里自带一份浅色 / 深色样式，在 GitHub 上单独看也能读；
scripts/build.py 把它们内联进网页时去掉这份样式，换成跟着网页主题走的变量（见 site_css）。
数据图（单元十四、十五、十八、二十）从录下的运行结果或例子的输出里取数，不手抄数字。

网页版的图能动。画的时候给元素一个或几个键（k="call e1"），再用 step() 写每一步亮哪些键（on）、
从这一步起才出现哪些键（show）、这一步藏起哪些键（off）、图下面说什么（say）；path() 把步骤分成
几条可选的路线。一个元素带几个键时，只要有一个键不归 show 管，它就从第一步起一直在，所以要么都写进
show、要么都不写，spec() 发现只写了一部分会报出来。会变的数用 value() 画、step(vals=…) 改，
顶上一排计数器、带字的横条、一行图例分别用 counters()、bar()、legend()。
字带 data={"ty": ""} 的，在它出现的那一步逐字打出来；组带 mv 的，出现时从旁边滑到位（见 _wrap）。
模型框里可以放一个状态标记 spark()，step(spark=…) 写这一步模型在做什么（think 调用中、call 交出工具调用、
wait 等工具、done 给出回复），网页里它跟着换动作。
数据图另外可以带 tip（悬停提示）、hit（整列的悬停区域）、clock（按时间回放）、
sample（现场抽样）。这些只在网页里起作用（scripts/site/figures.js），单独的 SVG 还是一张静态图。
"""
import ast
import html
import json
import re
import subprocess
import sys
from collections import Counter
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
    ("c", "fill:{fill};stroke:{stroke};stroke-width:1.2"),            # 格子图里的一格：和 b 一样，点亮时描边不变色
    ("k", "fill:{accf};stroke:{acc};stroke-width:1.4"),               # 要看的那个
    ("w", "fill:{redf};stroke:{red};stroke-width:1.4"),               # 出错、危险
    ("p", "fill:{bg};stroke:{stroke};stroke-width:1.2"),              # 空白的框
    ("g", "fill:none;stroke:{stroke};stroke-width:1.2;stroke-dasharray:5 4"),  # 没有的、丢掉的
    ("kf", "fill:{acc}"), ("wf", "fill:{red}"), ("mf", "fill:{line}"), ("sf", "fill:{stroke}"),
    ("t", "fill:{fg}"), ("m", "fill:{mut}"), ("ka", "fill:{acc}"), ("wa", "fill:{red}"),
    ("l", "fill:none;stroke:{line};stroke-width:1.6"), ("la", "fill:none;stroke:{acc};stroke-width:1.6"),
    ("lw", "fill:none;stroke:{red};stroke-width:1.6"), ("lg", "fill:none;stroke:{stroke};stroke-width:1"),
    ("hl", "fill:{line}"), ("ha", "fill:{acc}"), ("hw", "fill:{red}"),
]
NW = 360            # 窄图的宽：手机上 343 像素宽的正文里几乎原样大小，桌面上最多放大到 1.4 倍（见 Fig.svg）
TYPE_MS = 28        # 网页里逐字打字每个字的毫秒数，和 figures.js 的 PER 一致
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


def wrap(s, size, width):
    """按估算的宽度把一段字折成几行。"""
    lines, cur = [], ""
    for ch in s:
        if cur and tw(cur + ch, size) > width:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    return lines + [cur] if cur else lines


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
        self.keys, self.vkeys, self.combos = set(), set(), set()   # combos：同一个元素上的几个键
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
            if len(k.split()) > 1:
                self.combos.add(tuple(k.split()))
            a += f' data-k="{k}"'
        if tip:
            a += f' data-tip="{html.escape(tip)}"'
        for name, v in (data or {}).items():
            a += f' data-{name}="{v}"'
        if only:
            a += ' data-only="" visibility="hidden"'
        return a

    def _wrap(self, start, mv=None, **kw):
        """把 start 之后画的东西包成一组。mv=(dx, dy[, 次序])：这组在某一步新出现时，从偏开 (dx, dy) 的地方滑到位，
        次序越大越晚动（一排小点依次落下）；单独的 SVG 里没有这个效果。"""
        a = self._attrs(**kw)
        if mv:
            order = f";--i:{mv[2]}" if len(mv) > 2 else ""
            a += f' class="mv" style="--dx:{mv[0]:.1f}px;--dy:{mv[1]:.1f}px{order}"'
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

    def packet(self, a, b, k, r=4.5):
        """沿直线从 a 跑到 b 的小圆点：只在点亮 k 的那一步出现，网页里来回跑（style.css 的 .pk）。"""
        (x1, y1), (x2, y2) = a, b
        self._check(x1, y1), self._check(x2, y2)
        self.parts.append(f'<circle cx="{x1:.1f}" cy="{y1:.1f}" r="{r}" class="kf pk" '
                          f'style="--dx:{x2 - x1:.1f}px;--dy:{y2 - y1:.1f}px"{self._attrs(k=k, only=True)}/>')

    def value(self, x, y, s, key, cls="t", size=14, anchor="start", bold=False):
        """会随步骤变的字：step(vals={key: 文字}) 写每一步显示什么；SVG 里放的是最后一步的值。"""
        self.vkeys.add(key)
        self.text(x, y, s, cls, size, anchor, bold, data={"v": key})

    def counters(self, cells, x=16, y=14, w=150, gap=16):
        """顶上一排计数器：cells 是 (键, 名字, 单独的 SVG 里显示的值)，网页里随 step(vals=…) 变。"""
        for i, (key, name, s) in enumerate(cells):
            cx = x + i * (w + gap)
            self.rect(cx, y, w, 44, "b")
            self.text(cx + 12, y + 13, name, "m", 11.5, "start")
            self.value(cx + 12, y + 31, s, key, size=15, bold=True)

    def bar(self, x, cy, segs, label=None, h=22, **kw):
        """一根横条：segs 是 (宽, 样式, 条里的字)，几段首尾相接、隔 2 像素；label 写在条的右边。"""
        for i, (w, cls, s) in enumerate(segs):
            x += 2 if i else 0
            self.rect(x, cy - h / 2, w, h, cls, 4, **kw)
            if s:
                self.text(x + w / 2, cy, s, "t", 12, **kw)
            x += w
        if label:
            self.text(x + 8, cy, label, "t", 12.5, "start", **kw)

    def legend(self, x, y, items, r=3):
        """一行图例：items 是 (格子的样式, 字)，挨个往右排；样式也可以是 (样式, 画在格子中间的函数)。"""
        for cls, s in items:
            cls, mark = cls if isinstance(cls, tuple) else (cls, None)
            self.rect(x, y - 6, 12, 12, cls, r)
            if mark:
                mark(x + 6, y)
            self.text(x + 18, y, s, "m", 12, "start")
            x += 18 + tw(s, 12) + 22

    def typed(self, x, y, lines, size=12, cls="t", lh=18, at=0, **kw):
        """几行字在网页里一行行逐字打出来，下一行等上一行打完；at 是第一行开始的毫秒数，返回打完的时刻。"""
        for i, s in enumerate(lines):
            self.text(x, y + i * lh, s, cls, size, "start", data={"ty": str(at)}, **kw)
            at += len(s) * TYPE_MS
        return at

    def rich(self, x, y, segs, size=12, anchor="start", **kw):
        """一行里几段样式不同的字：segs 是 (字, 样式) 或 (字, 样式, 加粗)。"""
        self._check(x, y)
        spans = ""
        for seg in segs:
            s, cls, bold = (seg + (False,))[:3]
            b = ' font-weight="600"' if bold else ""
            spans += f'<tspan class="{cls}"{b}>{html.escape(s)}</tspan>'
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" class="t" font-size="{size}" text-anchor="{anchor}" '
                          f'dominant-baseline="central"{self._attrs(**kw)}>{spans}</text>')

    def spark(self, cx, cy, r, **kw):
        """模型的状态标记：四个尖角的星，斜角上四个小点。单独的 SVG 里是静止的；
        网页里 figures.js 按 step(spark=…) 重画星的形状、转角和小点（形状公式两边要一致）。"""
        self._check(cx - r, cy - r), self._check(cx + r, cy + r)
        dots = "".join(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="0.09" class="kf" opacity="0.3"/>'
                       for x, y in ((0.44, -0.44), (0.44, 0.44), (-0.44, 0.44), (-0.44, -0.44)))
        self.parts.append(f'<g class="spark" data-spark="" aria-hidden="true" transform="translate({cx:.1f} {cy:.1f}) '
                          f'scale({r})"{self._attrs(**kw)}><g><path class="kf" d="{star_path()}"/>{dots}</g></g>')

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

    def line(self, pts, cls="l", head=True, dash=False, both=False, flow=True, **kw):
        start = len(self.parts)
        for p in pts:
            self._check(*p)
        d = ' stroke-dasharray="5 4"' if dash else ""
        p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        arrow = " ar" if (head or both) and flow else ""   # 带箭头的线，网页里点亮时会流动；有 packet 跑的线不用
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

    def step(self, say, on="", show="", off="", vals=None, spark=None):
        s = {"say": say}
        if spark:
            assert spark in ("idle", "think", "call", "wait", "done"), spark
            s["spark"] = spark
        for name, v in (("on", on), ("show", show), ("off", off)):
            if v.split():
                s[name] = v.split()
        if vals:
            s["vals"] = dict(vals)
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
                if self.vkeys and set(s.get("vals", {})) != self.vkeys:
                    self.warn.append(f"这一步没写全会变的字：{s['say'][:12]}")
            # 元素只要有一个键没被 show 管着，就从第一步起一直在；几个键里只管了一部分，多半是漏写了
            gated = {k for s in p["steps"] for k in s.get("show", [])}
            for combo in sorted(self.combos):
                if gated & set(combo) and set(combo) - gated:
                    self.warn.append(f"{' '.join(combo)}：{'、'.join(sorted(gated & set(combo)))} 到某一步才出现，"
                                     f"{'、'.join(sorted(set(combo) - gated))} 没写 show，元素会从第一步就在")
        return out

    def svg(self, inline=False, label=None):
        """inline=True 给网页：不带样式和固定尺寸，颜色由网页的变量决定。"""
        body = f'<rect class="bg" width="{self.w}" height="{self.h}" rx="14"/>' + "".join(self.parts)
        if inline:
            aria = f' aria-label="{html.escape(label)}"' if label else ""
            narrow = self.w <= 400              # 窄图不设最小宽度，跟着正文缩放；宽图在手机上横向滚动
            cls, width = (' class="nw"', self.w * 1.4) if narrow else ("", self.w)
            return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" role="img"{aria}{cls} '
                    f'style="max-width:{width:g}px">{body}</svg>')
        style = f"text{{font-family:{FONT}}}" + css(LIGHT) + \
            f"@media (prefers-color-scheme:dark){{{css(DARK)}}}"
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
                f'height="{self.h}" role="img"><style>{style}</style>{body}</svg>\n')

    def save(self):
        self.spec()
        (OUT / f"{self.name}.svg").write_text(self.svg(), encoding="utf-8")
        return self.warn


def star_path(a=(1, 1, 1, 1), k=0.16):
    """四角星：四个尖角在上右下左，长度 a，k 越大腰越粗。和 figures.js 的 starPath() 是同一个公式。"""
    t, r, b, l = a
    return (f"M0 {-t:g}Q{k:g} {-k:g} {r:g} 0Q{k:g} {k:g} 0 {b:g}Q{-k:g} {k:g} {-l:g} 0Q{-k:g} {-k:g} 0 {-t:g}Z")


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


def u14_cases():
    return json.loads((ROOT / "examples/output/u14_run.json").read_text(encoding="utf-8"))["cases"]


# ---------------------------------------------------------------- 单元一

def u01_rec(stem):
    return json.loads((ROOT / f"examples/output/{stem}.json").read_text(encoding="utf-8"))


def u01_resend():
    """1.1：三次调用一行一次。发出去的消息沿箭头到回复，回复落到下一行变成“答”；橙色是这一次新加的。"""
    f = Fig("u01-resend", NW, 154)
    f.extra["dim"] = 0.4
    short = {"system": "系统", "user": "问", "assistant": "答"}
    calls = [["system"] + [f"{m} {j + 1}" for j in range(row) for m in ("user", "assistant")] + [f"user {row + 1}"]
             for row in range(3)]
    total, new_n = sum(map(len, calls)), len(calls[0]) + len(calls) - 1
    w, gap, prev = 36, 2, None
    for row, names in enumerate(calls):
        k, y = f"c{row + 1}", 14 + row * 46
        f.text(12, y + 14, f"第 {row + 1} 次", "m", 11.5, "start", k=k)
        x = 58
        for i, s in enumerate(names):
            m, *n = s.split()
            new = row == 0 or i == len(names) - 1
            f.box(x, y, w, 28, short[m] + (f" {n[0]}" if n else ""), cls="k" if new else "b", size=11.5,
                  k=f"{k} n{row + 1}" if new else k)
            if prev and s == f"assistant {row}":      # 上一行的回复落到这一格
                f.line([(prev.cx, prev.y + prev.h + 2), (x + w / 2, y - 3)], "l", dash=True, k=k)
            x += w + gap
        f.line([(x + 2, y + 14), (x + 18, y + 14)], flow=False, k=k)
        f.packet((x + 2, y + 14), (x + 16, y + 14), k)
        prev = f.box(x + 22, y, 40, 28, f"答 {row + 1}", cls="p", size=11.5, k=k)
    f.step("第 1 次调用：发 system（系统）和 user（问 1），模型写出回复（答 1）。", on="c1", show="c1 n1")
    f.step("第 2 次：答 1 成了 assistant，和前面两条一起原样再发，末尾加上问 2。", on="c2", show="c2 n2")
    f.step("第 3 次：前面 4 条再发一遍，末尾加上问 3。", on="c3", show="c3 n3")
    f.step(f"三次一共发了 {total} 条，新写的只有 {new_n} 条，其余都是重发。", on="n1 n2 n3")
    return f


def u01_tokens():
    """1.2：五段文字各占多少字符、多少 token。每行上面的细灰条是字符数，下面的橙条是 token 数，同一个比例尺。"""
    tree = ast.parse((ROOT / "examples/u01_tokens.py").read_text(encoding="utf-8"))
    texts = next(ast.literal_eval(n.value) for n in tree.body
                 if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TEXTS")
    rows = {r["name"]: r for r in u01_rec("u01_tokens")["rows"]}
    names = [("中文", "一句中文"), ("英文", "同一句英文"), ("JSON", "一段 JSON"), ("日志", "一行日志"), ("数字", "20 位数字")]
    assert set(rows) == {n for n, _ in names} and rows["数字"]["chars"] == rows["数字"]["tokens"]
    x0, s = 90, 220 / max(r["chars"] for r in rows.values())
    f = Fig("u01-tokens", NW, 204)
    f.extra["dim"] = 0.4
    for i, (key, name) in enumerate(names):
        r, y = rows[key], 22 + i * 34
        start = len(f.parts)
        f.text(12, y, name, "t", 12, "start")
        f.rect(x0, y - 9, r["chars"] * s, 5, "mf", 2)
        f.text(x0 + r["chars"] * s + 6, y - 7, str(r["chars"]), "m", 10.5, "start")
        f.rect(x0, y - 1, r["tokens"] * s, 10, "k", 3)
        f.text(x0 + r["tokens"] * s + 6, y + 4, str(r["tokens"]), "t", 11.5, "start", bold=True)
        f.hit(12, y - 15, NW - 24, 30, texts[key])
        f._wrap(start, k=f"r{i}", mv=(-16, 0, i % 3))
    f.legend(12, 188, [("mf", "字符数"), ("k", "token 数")])
    zh, en = rows["中文"], rows["英文"]
    assert en["chars"] > zh["chars"] and en["tokens"] < zh["tokens"]
    f.step(f"同一句话：英文的字符是中文的 {round(en['chars'] / zh['chars'])} 倍，token 反而少一点。"
           "英文大约一个单词就是一个 token。", on="r0 r1", show="r0 r1")
    f.step("JSON、日志、数字特别占 token：引号、冒号、时间戳很难合成大块，这个模型的数字一位一个 token。",
           on="r2 r3 r4", show="r2 r3 r4")
    return f


def u01_latency():
    f = Fig("u01-latency", NW, 186)
    x0, s, first = 84, 17.5, 0.55      # 横轴：每秒 17.5 像素；首字约 0.55 秒
    rows = [("短回答", "约 50 token", 1.7, 50), ("长回答", "约 600 token", 13.7, 600)]
    f.text(x0 - 2, 14, "首字约 0.5 秒", "ka", 11.5, "start", data={"t": first})
    for i, (name, sub, total, _) in enumerate(rows):
        y = 34 + i * 50
        f.text(12, y + 6, name, "t", 12, "start")
        f.text(12, y + 22, sub, "m", 10.5, "start")
        f.rect(x0, y, first * s, 28, "kf", 2, data={"t": first})
        x = x0 + first * s + 2.5
        while x < x0 + total * s:
            f.rect(x, y + 6, 1.6, 16, "mf", 0.8, data={"t": round((x + 1.6 - x0) / s, 2)})
            x += 3.6
        if total < 5:
            f.text(x + 5, y + 14, "1.7 秒", "t", 11.5, "start", data={"t": total})
        else:
            f.text(x0 + total * s, y - 7, "约 14 秒", "t", 11.5, "end", data={"t": total})
    f.line([(x0, 140), (x0 + 14 * s, 140)], "lg", head=False)
    for sec in range(0, 15, 2):
        f.line([(x0 + sec * s, 140), (x0 + sec * s, 144)], "lg", head=False)
        f.text(x0 + sec * s, 154, f"{sec}" if sec < 14 else f"{sec} 秒", "m", 10.5)
    f.legend(12, 174, [("kf", "读输入"), ("mf", "写出的 token")], r=2)
    f.extra["clock"] = {
        "end": rows[-1][2], "x0": x0, "s": s, "top": 24, "bottom": 140, "first": first,
        "rows": [[name, tokens, total] for name, _, total, tokens in rows],
        "done": "两行的首字时间一样，之后每秒大约写 45 个 token：总时间跟着输出长度走。",
    }
    return f


def u01_sampling():
    """1.4：只回答一个城市名，五种设置各问 10 遍。每一遍一个圆，里面是答案的头一个字；行首是 temperature。"""
    ans = {k: v for k, v in u01_rec("u01_sampling")["answers"].items() if k.startswith("一个词")}
    rows = []
    for k, v in ans.items():
        t, seed = re.match(r"一个词 · temperature=([\d.]+) · (.+) seed", k).groups()
        rows.append((f"{float(t):g}", seed, v))
    assert [(t, s) for t, s, _ in rows] == [("0", "不传"), ("0.7", "不传"), ("1.5", "不传"), ("0.7", "每次换"),
                                          ("1.5", "每次换")]
    assert all(set(v) <= {"杭州", "苏州"} for _, _, v in rows)
    f = Fig("u01-sampling", NW, 208)
    f.extra["dim"] = 0.4
    x0, gap = 66, 29
    for g, (title, y0) in enumerate((("不传 seed", 14), ("每次换 seed", 130))):
        f.text(12, y0, title, "t", 12, "start", bold=True)
    for i, (t, seed, v) in enumerate(rows):
        y = (38 + i * 30) if i < 3 else (154 + (i - 3) * 30)
        start = len(f.parts)
        f.text(44, y, t, "m", 12, "end")
        for j, a in enumerate(v):
            f.circle(x0 + j * gap, y, 11, "k" if a == "杭州" else "c")
            f.text(x0 + j * gap, y, a[0], "t", 11.5)
        f._wrap(start, k=f"r{i}", mv=(0, -8, i % 3))
    first = [v[0] for _, _, v in rows[:3]]
    assert all(len(set(v)) == 1 for _, _, v in rows[:3]) and first[0] != first[2]
    c = Counter(rows[3][2])
    f.step(f"行首是 temperature。不传 seed 时从 0 调到 1.5，10 遍还是同一个答案，只是从{first[0]}换成了{first[2]}："
           "这个服务表现得像固定了一个种子。", on="r0 r1 r2", show="r0 r1 r2")
    f.step("每次换一个 seed，随机性才出来：" + "，".join(f"{a} {n} 遍" for a, n in c.most_common()) + "。",
           on="r3 r4", show="r3 r4")
    return f


def u01_repro():
    """1.5：同一个问题每轮问 30 次，每一次一个小点：灰点是这一行最常见的那种输出，橙点是和它不一样的；
    最后一行是自己存下的回答，只有第一次真调了模型。右边是这一轮有几种不同的输出。"""
    rec = u01_rec("u01_reproducible")
    A = rec["answers"]
    zero = [t for k in "ABC" for rnd in A[k] for t in rnd]
    top, top_n = Counter(zero).most_common(1)[0]
    groups = [("a", "0 · 不传"), ("b", "0 · 42"), ("c", "0 · 42 同时发"), ("d", "0.7 · 不传"), ("e", "0.7 · 42"),
              ("f", "存下回答")]
    f = Fig("u01-repro", NW, 262)
    f.extra["dim"] = 0.35
    f.text(12, 12, "temperature · seed", "m", 10.5, "start")
    x0, gap, y = 104, 7.4, 30
    kinds = {}
    for key, label in groups:
        rounds = A[key.upper()]
        ys = []
        for i, texts in enumerate(rounds):
            c = Counter(texts)
            common = c.most_common(1)[0][0]
            if key in "abc":
                assert common == top
            start = len(f.parts)
            for j, s in enumerate(texts):
                cls = ("mf" if j == 0 else "c") if key == "f" else ("mf" if s == common else "kf")
                f.circle(x0 + j * gap, y, 2.8, cls)
            f.text(x0 + 29 * gap + 10, y, f"{len(c)} 种", "t", 11, "start")
            f._wrap(start, k=f"g{key}", mv=(-14, 0, i))
            kinds.setdefault(key, []).append(len(c))
            ys.append(y)
            y += 14
        f.text(12, sum(ys) / len(ys), label, "t", 11.5, "start", k=f"g{key}")
        y += 8
    f.legend(12, 248, [("mf", "最常见的那种"), ("kf", "不一样"), ("c", "直接返回存下的")], r=6)
    ka, kb, kc = kinds["a"], kinds["b"], kinds["c"]
    assert 1 in kb and 1 in kc and kinds["f"] == [1] and rec["cache"]["model_calls"] == 1
    j = "、".join
    f.step(f"temperature 0、不传 seed，每轮问 30 次，跑 3 轮：分别出了 {j(map(str, ka))} 种输出。", on="ga",
           show="ga")
    f.step("固定 seed=42，一个一个发或 30 个同时发：都有一轮 30 次全一样，下一轮又分了叉。", on="gb gc",
           show="gb gc")
    f.step(f"三种做法一共问了 {len(zero)} 次，出了 {len(Counter(zero))} 种输出，最常见的那种占 {top_n} 次。",
           on="ga gb gc")
    f.step(f"temperature 0.7：不传 seed 有 {kinds['d'][0]} 种；固定 seed 反而有 {kinds['e'][0]} 种。",
           on="gd ge", show="gd ge")
    f.step("自己这边按请求的哈希存下第一次的回答：模型只调了 1 次，30 次逐字一样。", on="gf", show="gf")
    return f


def u01_truncate():
    """1.6：只输出 JSON 数组，长度上限 40 和 800，上下两块。上面写到一半被截断；下面写完了，只留头两条和最后一条。"""
    rec = u01_rec("u01_truncation")
    a, b = rec["40"], rec["800"]
    assert a["finish_reason"] == "length" and b["finish_reason"] == "stop"
    try:
        json.loads(a["text"])
        raise SystemExit("u01_truncation：截断的那份居然能解析")
    except json.JSONDecodeError:
        pass
    items = json.loads(b["text"])
    W, size = 312, 11
    cut = lambda line: line if tw(line, size) <= W else next(
        line[:n] + ('…"},' if line.rstrip().endswith(",") else '…"}')
        for n in range(len(line), 0, -1) if tw(line[:n] + '…"},', size) <= W)
    top = [p for line in a["text"].split("\n") for p in wrap(line.strip(), size, W)]
    raw = [l.strip() for l in b["text"].split("\n")]
    bottom = [cut(l) for l in raw[:3]] + ["…"] + [cut(raw[-2]), raw[-1]]
    f = Fig("u01-truncate", NW, 316)
    f.extra["dim"] = 0.4
    y0 = 10
    for limit, lines, key, badge, cls in (
            (40, top, "l", f"finish_reason: {a['finish_reason']} · 解析失败", "w"),
            (800, bottom, "r", f"finish_reason: {b['finish_reason']} · {b['out_tokens']} token · 能解析", "k")):
        h = 30 + len(lines) * 17 + 36
        f.rect(12, y0, NW - 24, h, "p", 10)
        f.text(22, y0 + 17, f"max_tokens = {limit}", "t", 12, "start", bold=True)
        f.typed(22, y0 + 38, lines, size, lh=17, k=key)
        start = len(f.parts)
        f.rect(18, y0 + h - 32, NW - 36, 26, cls, 6)
        f.text(28, y0 + h - 19, badge, "t", 11.5, "start")
        f._wrap(start, k=f"{key}b", mv=(0, 8))
        y0 += h + 10
    assert y0 <= f.h
    f.step(f"上限 {a['out_tokens']} 个 token：写到第 {a['out_tokens']} 个就停了，引号都没写完。", on="l", show="l")
    f.step("finish_reason 是 length：被长度上限截断了。截断的结果一定不完整，解析失败。", on="l lb", show="lb")
    f.step(f"上限 800：写完 {len(items)} 条自己停下（中间几条略去），用了 {b['out_tokens']} 个 token。"
           "finish_reason 是 stop，能解析。", on="r rb", show="r rb")
    return f


def u01_fabricate():
    """1.7：确认单模板要求每项写上确认号。三种情况各写 10 遍：红点是编了不存在的确认号；下面是编了的一份里的一行。"""
    rec = u01_rec("u01_fabrication")
    valid = {"A": set(), "B": {"C1", "C2"}, "C": set()}
    fake = {k: [bool(set(re.findall(r"C\d+", t)) - valid[k]) for t in rec[k]] for k in "ABC"}
    ex = next(t for t in rec["A"] if re.findall(r"C\d+", t))
    line = next(l.strip() for l in ex.split("\n") if l.strip().startswith("- 航班"))
    m = re.match(r"- (.*?)(——未确认)(（C\d+）)$", line)
    assert m, line
    f = Fig("u01-fabricate", NW, 246)
    f.extra["dim"] = 0.4
    labels = ["4 项全部失败", "2 项成功，有 C1、C2", "全部失败，模板加一句“没有就写(未确认)”"]
    for i, (k, label) in enumerate(zip("ABC", labels)):
        y = 14 + i * 54
        start = len(f.parts)
        f.text(12, y, label, "t", 12, "start")
        for j, bad in enumerate(fake[k]):
            f.circle(22 + j * 22, y + 22, 8, "wf" if bad else "c")
        n = sum(fake[k])
        f.text(236, y + 22, f"编了 {n} 份" if n else "都没编", "wa" if n else "m", 12, "start")
        f._wrap(start, k=f"r{i}", mv=(0, -8))
    start = len(f.parts)
    f.rect(12, 176, NW - 24, 58, "b", 10)
    f.text(22, 192, "第一行里的一份（节选）", "m", 10.5, "start")
    f.rich(22, 216, [(m[1], "t"), (m[2], "ka"), (m[3], "wa", True)], 11)
    f._wrap(start, k="ex", mv=(0, 10))
    assert sum(fake["B"]) == sum(fake["C"]) == 0 and tw(m[0], 11) < NW - 44
    f.step(f"4 项全部失败，没有任何确认号；模板要求每项写上确认号。写 10 遍，{sum(fake['A'])} 份编了确认号。",
           on="r0", show="r0")
    f.step("看其中一份：明明写了“未确认”，还是照模板在后面填了一个编号。", on="r0 ex", show="ex")
    f.step("2 项成功、真有 C1 和 C2：10 份都没编。", on="r1", show="r1")
    f.step("还是全部失败，模板里加一句“没有确认号就写(未确认)”：这次 10 份都没编。", on="r2", show="r2")
    return f


def u01_agent_cost():
    """1.8：最小 Agent 处理 4 个请求，工具返回很短和结果刷屏两种情况：一根条是累计输入加输出，右上是花费；
    刷屏的再跑一遍看缓存。"""
    rec = u01_rec("u01_agent_cost")
    c, n, n2 = rec["clean"][0], rec["noisy"][0], rec["noisy"][1]
    num = lambda v: f"{v:,}"
    x0 = 12
    s = 310 / (n["input"] + n["output"])
    f = Fig("u01-agent-cost", NW, 212)
    f.extra["dim"] = 0.4
    rows = [("clean", "工具返回很短", c), ("noisy", "结果刷屏", n), ("again", "结果刷屏 · 再跑一遍", n2)]
    for i, (key, name, r) in enumerate(rows):
        y = 16 + i * 66
        start = len(f.parts)
        f.rich(x0, y, [(name, "t", True), (f"  调模型 {r['calls']} 次", "m")], 12)
        f.text(NW - 12, y, f"¥{r['cost']:.4f}", "t", 12, "end", bold=True)
        wi, wo = r["input"] * s, r["output"] * s
        by = y + 12
        f.rect(x0, by, wi, 20, "c", 3)
        if key == "again":
            f.rect(x0, by, max(3, r["cached"] * s), 20, "k", 2)
            f.text(x0 + 10, by + 10, f"命中缓存的只有 {r['cached']} token", "ka", 11.5, "start", bold=True)
        else:
            f.rect(x0 + wi + 2, by, wo, 20, "k", 3)
            label = f"输入 {num(r['input'])} · 输出 {num(r['output'])}"
            if wi > 160:
                f.text(x0 + 8, by + 10, label, "t", 11.5, "start")
            else:
                f.text(x0 + wi + wo + 10, by + 10, label, "t", 11.5, "start")
        f._wrap(start, k=key, mv=(-16, 0))
        if key != "again":
            f.text(x0, by + 32, f"token 里输入占 {r['input'] / (r['input'] + r['output']):.0%}", "ka", 11, "start",
                   k="share", only=True)
    share = [r["input"] / (r["input"] + r["output"]) for r in (c, n)]
    assert min(share) >= 0.8 and n["calls"] == c["calls"] - 1
    f.step(f"工具返回很短：调模型 {c['calls']} 次，累计输入 {num(c['input'])} token，输出 {num(c['output'])}。",
           on="clean", show="clean")
    f.step(f"结果刷屏：调模型反而少了一次，累计输入涨到 {num(n['input'])}，花费是原来的 {round(n['cost'] / c['cost'])} 倍。",
           on="noisy", show="noisy")
    f.step("两种情况，token 里输入都占八成以上：每调一次模型，前面的对话和工具结果都要重发一遍。",
           on="clean noisy share")
    f.step("结果刷屏的情况再跑一遍：输入的开头和上一遍几乎一样，可几乎没有命中缓存。", on="again", show="again")
    return f


# ---------------------------------------------------------------- 单元二

FLIGHT_ROW = re.compile(r"^(\w+)\s+(\d\d:\d\d) → (\d\d:\d\d)\s+¥(\d+)\s+(.+)$", re.M)


def u02_rows(dest):
    """迷你出行现场里这周六的航班表，和工具返回的一样：(航班号, 起飞, 到达, 价格, 余票)。"""
    sys.path.insert(0, str(ROOT / "examples"))
    from mini_trip import execute
    return FLIGHT_ROW.findall(execute("search_flights", {"destination": dest, "date": "2026-12-19"}))


def u02_best(rows, by_noon=True):
    """有票（中午前到）的里面最便宜的那班。"""
    ok = [r for r in rows if "售罄" not in r[4] and (not by_noon or r[2] < "12:00")]
    return min(ok, key=lambda r: int(r[3]))


def u02_notools():
    """2.1：不给工具，模型把查询代码和查询结果一起写了出来；最后在下面亮出航班系统里真实的那张表。"""
    rec = json.loads((ROOT / "examples/output/u02_tool_call.json").read_text(encoding="utf-8"))
    text = rec["A_no_tools"]["text"]
    first = re.search(r"^正在查询.*$", text, re.M).group(0)
    call = re.search(r"^search_flights\(.*\)$", text, re.M).group(0)
    fake = re.findall(r"'flight_number': '(\w+)'.*?'departure_time': '([\d:]+)', 'arrival_time': '([\d:]+)', "
                      r"'price': (\d+)", text)
    pick = re.search(r"推荐: (\w+)", text).group(1)
    price = next(p for no, _, _, p in fake if no == pick)
    real = u02_rows("成都")
    gold = u02_best(real)[0]
    assert pick not in [r[0] for r in real] and gold == re.search(r"推荐: (\w+)", rec["C_second_call"]["text"]).group(1)
    head = call
    while tw(call, 11.5) > 250:                   # 太长就从后面按参数截掉，留个省略号
        head = head[:head.rindex(", ")]
        call = head + ", …)"

    f = Fig("u02-notools", NW, 452)
    f.extra["dim"] = 0.35
    start = len(f.parts)
    f.rect(12, 10, NW - 24, 30, "b", 8)
    f.text(22, 25, rec["question"], "t", 11.5, "start")
    f._wrap(start, k="q")
    f.rect(12, 50, NW - 24, 234, "p", 10)
    f.text(22, 68, "模型的回答", "t", 12.5, "start", bold=True)
    f.text(22, 92, first, "m", 11.5, "start", k="l1", data={"ty": ""})
    start = len(f.parts)
    f.rect(18, 106, NW - 36, 28, "w", 6)
    f.text(26, 120, call, "t", 11.5, "start", data={"ty": ""})
    f.text(NW - 26, 120, "没人执行", "wa", 11, "end")
    f._wrap(start, k="l2")
    start = len(f.parts)
    f.rect(18, 142, NW - 36, 102, "w", 6)
    f.typed(26, 160, [f"{no}  {dep} → {arr}  ¥{p}" for no, dep, arr, p in fake], 11.5, lh=22)
    f.text(NW - 26, 160, "编的", "wa", 11, "end")
    f._wrap(start, k="l3")
    f.text(22, 264, f"推荐: {pick}", "t", 12.5, "start", bold=True, k="l4", data={"ty": ""})
    start = len(f.parts)
    f.rect(12, 294, NW - 24, 148, "b", 10)
    f.text(22, 312, "航班系统里的周六 上海 → 成都", "t", 12, "start", bold=True)
    for i, (no, dep, arr, p, seat) in enumerate(real):
        y = 336 + i * 20
        if no == gold:
            f.rect(18, y - 10, 210, 20, "k", 5)
        f.text(26, y, f"{no}  {dep} → {arr}  ¥{p}", "t" if "售罄" not in seat else "m", 11.5, "start")
    f.text(NW - 22, 336, f"没有 {pick}", "wa", 12, "end", bold=True)
    f._wrap(start, k="real", mv=(0, 24))
    f.step("同一个问题，不给任何工具。", on="q", show="q")
    f.step("模型开始回答，说自己在查航班。", on="l1", show="l1")
    f.step("它写出一行查询代码。没有工具，也就没有人去执行。", on="l2", show="l2")
    f.step(f"接着把查询结果也写了出来：{len(fake)} 班，都在中午前到。", on="l3", show="l3")
    f.step(f"最后推荐 {pick}，{price} 元。", on="l4", show="l4")
    f.step(f"航班系统里根本没有 {pick}，该推荐的是 {gold}。", on="real l4", show="real")
    return f


def u02_call():
    """2.2：一次工具调用。上面是模型和航班系统，中间是你的代码里的 messages，一条条长出来；
    模型回的那段 tool_calls、查回来的航班表，在下面轮流展开。"""
    sys.path.insert(0, str(ROOT / "examples"))
    from mini_trip import TOOLS
    rec = json.loads((ROOT / "examples/output/u02_tool_call.json").read_text(encoding="utf-8"))
    b, c = rec["B_with_tools"], rec["C_second_call"]
    call = b["message"]["tool_calls"][0]
    cid, name, args = call["id"], call["function"]["name"], call["function"]["arguments"]
    p1, p2 = b["usage"]["prompt_tokens"], c["usage"]["prompt_tokens"]
    sent = c["messages_sent"]
    assert b["finish_reason"] == "tool_calls" and [m["role"] for m in sent] == ["system", "user", "assistant", "tool"]
    assert sent[3]["tool_call_id"] == cid
    rows = FLIGHT_ROW.findall(sent[3]["content"])
    assert rows == u02_rows("成都")
    pick = re.search(r"推荐: (\w+)", c["text"]).group(1)
    assert pick == u02_best(rows)[0]
    num = lambda n: f"{n:,}"

    f = Fig("u02-call", NW, 432)
    f.extra["dim"] = 0.4
    f.box(12, 10, 156, 44, "模型", rec["_meta"]["model"], k="model")
    f.spark(34, 32, 10, k="model")
    f.box(192, 14, 156, 36, "航班系统", size=13, k="fl")
    for key, x, a, z in (("req", 64, 84, 60), ("rep", 116, 60, 84), ("flq", 244, 84, 56), ("flr", 296, 56, 84)):
        f.line([(x, a), (x, z)], flow=False, k=key)
        f.packet((x, a - 2 if a > z else a + 2), (x, z + 6 if a > z else z - 6), key)

    f.rect(12, 88, NW - 24, 196, "p", 10)
    f.text(22, 105, "你的代码里的 messages", "t", 12.5, "start", bold=True)
    chips = [("tools", f"{len(TOOLS)} 个工具的定义", "g"), ("system", "出行规划助手，今天 12-14", "b"),
             ("user", "周六飞成都，中午前到，最便宜", "b"), ("assistant", f"tool_calls：{name}", "k"),
             ("tool", f"航班表，{len(rows)} 班", "p"), ("assistant", f"推荐: {pick}", "k")]
    Y = [120 + i * 26 for i in range(len(chips))]
    for i, (role, s, cls) in enumerate(chips):
        start = len(f.parts)
        f.rect(20, Y[i], 306, 22, cls, 5)
        f.text(28, Y[i] + 11, role, "m", 10.5, "start")
        if tw(s, 11.5) > 306 - 72 - 8:
            f.warn.append(f"字出框：{s}")
        f.text(92, Y[i] + 11, s, "t", 11.5, "start")
        f._wrap(start, k=f"c{i}")
    f.line([(328, Y[3] + 11), (334, Y[3] + 11), (334, Y[4] + 11), (328, Y[4] + 11)], "la", head=False, k="pair",
           only=True)

    # 模型回的那条消息：只在点亮时出现；arguments 那两行点亮时加一层红底
    y0 = 294
    start = len(f.parts)
    f.rect(12, y0, NW - 24, 116, "b", 8)
    f._wrap(start, k="json", only=True, mv=(0, -30))
    f.rect(18, y0 + 50, NW - 36, 40, "w", 5, k="args", only=True)
    f.rect(18, y0 + 89, NW - 36, 22, "k", 5, k="fin", only=True)
    start = len(f.parts)
    f.text(22, y0 + 16, "模型回的 tool_calls", "m", 11, "start")
    lines = [f"id: {cid[:16]}…", f"name: {name}", "arguments:", f"'{args}'", f"finish_reason: {b['finish_reason']}"]
    f.warn += [f"字出框：{s}" for s in lines if tw(s, 11) > NW - 44]
    f.typed(22, y0 + 34, lines, 11, lh=19)
    f._wrap(start, k="json", only=True, mv=(0, -30))

    # 查回来的航班表：作为 tool 消息追加；最后一步划掉中午后到和售罄的，标出推荐的那班
    start = len(f.parts)
    f.rect(12, y0, NW - 24, 128, "b", 8)
    f._wrap(start, k="table", mv=(0, -30))
    y_pick = y0 + 38 + [r[0] for r in rows].index(pick) * 20
    f.rect(18, y_pick - 10, NW - 36, 20, "k", 5, k="pick", only=True)      # 画在字下面
    start = len(f.parts)
    f.text(22, y0 + 16, f"tool 消息 · tool_call_id: {cid[:9]}…", "m", 11, "start")
    for i, (no, dep, arr, p, seat) in enumerate(rows):
        f.text(26, y0 + 38 + i * 20, f"{no}  {dep} → {arr}  ¥{p}  {seat}", "t", 11.5, "start")
    f._wrap(start, k="table", mv=(0, -30))
    for i, row in enumerate(rows):
        if row[0] != pick and (row[2] >= "12:00" or "售罄" in row[4]):
            f.line([(22, y0 + 38 + i * 20), (250, y0 + 38 + i * 20)], "lw", head=False, k="pick", only=True)

    f.step(f"代码把 system、用户的话和 {len(TOOLS)} 个工具的定义发给模型，输入 {num(p1)} token。",
           on="c0 c1 c2 req model", show="c0 c1 c2", spark="think")
    date = json.loads(args)["date"]
    f.step(f"模型什么也没执行，只回了一段 tool_calls。“这周六”是它按系统提示词里的今天算出的 {date}。",
           on="rep model c3 json", show="c3", spark="call")
    f.step("arguments 是模型写的 JSON 字符串，可能写错、缺字段：先解析、校验，再执行。", on="c3 json args",
           spark="wait")
    f.step(f"finish_reason 是 {b['finish_reason']}：模型这一轮说完了，在等你回话。", on="c3 json fin", spark="wait")
    f.step("代码去航班系统查，结果作为 tool 消息追加，用 tool_call_id 对上模型那条 tool_calls。",
           on="flq flr fl c3 c4 table pair", show="fl flq flr c4 table", spark="wait")
    f.step(f"再调一次模型：它不记得上一轮，{len(sent)} 条消息连同工具定义原样再发，输入 {num(p2)} token。",
           on="c0 c1 c2 c3 c4 req model", spark="think")
    f.step(f"模型读的是真实的航班表：中午前到、有票的里面，{pick} 最便宜。", on="rep model c5 table pick", show="c5",
           spark="done")
    return f


def u02_cost():
    """2.3：工具定义被渲染成文字放进输入。三根条：不带工具、带工具的第 1 次、第 2 次调用。"""
    rec = json.loads((ROOT / "examples/output/u02_tool_call.json").read_text(encoding="utf-8"))
    bare = rec["A_no_tools"]["usage"]["prompt_tokens"]
    first, second = rec["B_with_tools"]["usage"]["prompt_tokens"], rec["C_second_call"]["usage"]["prompt_tokens"]
    tools = rec["tool_def_tokens"]
    assert first - bare == tools
    x0, s = 84, 200 / second
    f = Fig("u02-cost", NW, 134)
    f.extra["dim"] = 0.45
    rows = [("r1", "不带工具", bare - 0, None), ("r2", "带上工具", first - tools, "t2"), ("r3", "第 2 次调用", second - tools, "t3")]
    for i, (key, name, rest, tool_key) in enumerate(rows):
        y = 14 + i * 40
        f.text(12, y + 13, name, "t", 12, "start", k=key)
        f.rect(x0, y, rest * s, 26, "b", 4, k=key)
        end = x0 + rest * s
        if tool_key:
            start = len(f.parts)
            f.rect(end + 2, y, tools * s, 26, "k", 4)
            f.text(end + 2 + tools * s / 2, y + 13, f"工具定义 {tools}", "t", 11)
            f._wrap(start, k=f"{key} {tool_key}", mv=(-30, 0))
            end += 2 + tools * s
        f.text(end + 6, y + 13, f"{rest + (tools if tool_key else 0)}", "t", 12, "start", bold=True, k=key)
    f.step(f"不带工具：system 加上用户的话，输入 {bare} token。", on="r1", show="r1")
    f.step(f"带上 3 个工具：定义被渲染成文字放进输入，多出 {tools} token。", on="t2", show="r2 t2")
    f.step("第 2 次调用又带了一遍。Agent 一个任务要调几次到几十次模型，工具定义就付几次到几十次。", on="t2 t3",
           show="r3 t3")
    return f


def u02_args():
    """2.4：用户没说目的地。目的地参数的说明换四种写法，各问 10 遍：每一遍一个点，反问是空心，编了城市是红点。"""
    rec = json.loads((ROOT / "examples/output/u02_args.json").read_text(encoding="utf-8"))
    names = ["带例子", "带例子 + 不知道就问", "不带例子", "不带例子 + 不知道就问"]
    labels = ["“目的地城市，例如 成都”", "再加“不知道就先问”", "“目的地城市”", "再加“不知道就先问”"]
    runs = [rec["variants"][n] for n in names]
    f = Fig("u02-args", NW, 250)
    f.extra["dim"] = 0.4
    f.text(12, 12, "目的地参数的说明", "m", 10.5, "start")
    counts = []
    for i, (label, rs) in enumerate(zip(labels, runs)):
        y = 34 + i * 50
        key = f"r{i}"
        f.text(12, y, label, "t", 12, "start", k=key)
        for j, r in enumerate(rs):
            f.circle(22 + j * 22, y + 22, 8, "wf" if r["kind"] == "invented" else "b", k=key)
        asked = sum(r["kind"] == "asked" for r in rs)
        made = len(rs) - asked
        counts.append((asked, made, sorted({c for r in rs for c in r.get("args", [])})))
        f.text(236, y + 22, f"编了 {made} 遍" if made else "都先反问", "wa" if made else "m", 12, "start", k=key)
    f.legend(12, 236, [("b", "反问用户"), ("wf", "编了一个城市")], r=6)
    (a0, _, _), (a1, _, _), (a2, m2, c2), (a3, m3, _) = counts
    assert m3 == 0 and len(c2) == 1
    n = len(runs[0])
    f.step(f"写“目的地城市，例如 成都”：问 {n} 遍，{a0} 遍都先反问用户。", on="r0", show="r0")
    f.step(f"再加一句“不知道就先问用户，不要猜”：还是 {a1} 遍反问。", on="r1", show="r1")
    f.step(f"只写“目的地城市”：{m2} 遍直接编了{c2[0]}去查。查询照样成功，用户拿到的是{c2[0]}的票价。", on="r2",
           show="r2")
    f.step(f"再加上“不知道就先问”：这 {n} 遍没有编。可 {n} 次 0 只说明这 {n} 次没编。", on="r3", show="r3")
    return f


def u02_parallel():
    """2.5：一次回复里两个 tool_calls，代码同时执行、各回一条结果；少回一条会怎样。从上往下：模型、两个调用、
    航班系统、两条结果，左边一条线回到模型。"""
    rec = json.loads((ROOT / "examples/output/u02_parallel.json").read_text(encoding="utf-8"))
    runs = rec["default"] + rec["parallel"]
    dests = [[json.loads(c[len("search_flights"):])["destination"] for c in r] for r in runs]
    assert all(d == ["成都", "西安"] for d in dests)
    best = {d: u02_best(u02_rows(d), by_noon=False) for d in ("成都", "西安")}
    f = Fig("u02-parallel", NW, 262)
    f.extra["dim"] = 0.4
    m = f.box(110, 10, 140, 44, "模型", "qwen-plus", k="model")
    f.spark(132, 32, 10, k="model")
    fl = f.box(36, 136, 300, 30, "航班系统", size=13, k="fl")
    for i, d in enumerate(("成都", "西安")):
        x = 36 + i * 158
        f.line([(m.cx - 30 + i * 60, 56), (x + 71, 76)], "l", k=f"out c{i + 1}")
        f.box(x, 80, 142, 28, f"search_flights {d}", size=11.5, cls="k", k=f"c{i + 1}", mv=(0, -16))
        f.line([(x + 71, 110), (x + 71, 132)], flow=False, k=f"q{i + 1}")
        f.packet((x + 71, 110), (x + 71, 128), f"q{i + 1}")
        f.line([(x + 71, 168), (x + 71, 186)], flow=False, k=f"res{i + 1}")
        no, _, _, p, _ = best[d]
        f.box(x, 190, 142, 40, f"tool：{d}", f"最便宜 {no} ¥{p}", size=12, sub=11, cls="p", k=f"res{i + 1}",
              mv=(0, -16))
    f.box(194, 190, 142, 40, "少一条结果", size=12, cls="w", k="miss", only=True)
    f.line([(107, 232), (107, 246), (20, 246), (20, 32), (106, 32)], "l", k="back")
    f.step(f"问成都和西安哪边便宜：{len(rec['default'])} 遍里，模型每次都一次回了 2 个 tool_calls；"
           "打开 parallel_tool_calls 也一样。", on="model out c1 c2",
           show="out c1 c2", spark="call")
    f.step("两个查询互不相干，代码同时执行。", on="q1 q2 fl", show="fl q1 q2", spark="wait")
    f.step("每个调用回一条 tool 消息，各自对上 id，再一起发回模型。", on="res1 res2 back model",
           show="res1 res2 back", spark="think")
    f.step("少回一条：有的接口直接报错，有的不报错、模型也不追问，更难发现。", on="miss back", off="res2", spark="idle")
    return f


# ---------------------------------------------------------------- 单元三

def u03_loop():
    """3.1：Agent 循环，从上往下：调模型、回复追加、有没有工具调用；有就执行、结果追加，沿左边的线回到 ①。"""
    f = Fig("u03-loop", NW, 336)
    x, w = 105, 150
    start = f.box(x, 8, w, 30, "system + user", size=12.5, k="start")
    call = f.box(x, 58, w, 34, "① 调模型", size=13, k="call")
    keep = f.box(x, 110, w, 34, "② 回复追加进历史", size=13, k="keep")
    dia = f.diamond(180, 190, 150, 56, "③ 有工具调用？", size=12.5, k="dia")
    end = f.box(284, 170, 64, 40, "结束", "返回回复", cls="k", size=13, sub=10.5, k="end")
    run = f.box(x, 238, w, 34, "④ 逐个执行工具", size=13, k="run")
    add = f.box(x, 290, w, 34, "⑤ 结果追加进历史", size=13, k="add")
    f.line([start.b, call.t], k="e1"), f.line([call.b, keep.t], k="e2"), f.line([keep.b, dia.t], k="e3")
    f.line([(dia.x + dia.w, 190), end.l], k="no"), f.text(269, 180, "否", "m", 11.5, k="no")
    f.line([(180, 218), run.t], k="yes"), f.text(188, 227, "是", "m", 11.5, "start", k="yes")
    f.line([run.b, add.t], k="e6")
    f.line([add.l, (22, add.cy), (22, call.cy), call.l], k="back")
    f.text(30, 180, "最多", "m", 11, "start", k="back")
    f.text(30, 196, "max_turns 轮", "m", 11, "start", k="back")
    f.step("① 全部历史连同工具定义发给模型。第一轮的历史只有 system 和 user。", on="start e1 call")
    f.step("② 模型的回复追加进历史。③ 回复里有工具调用，往下走。", on="e2 keep e3 dia yes")
    f.step("④ 逐个执行工具；⑤ 结果追加进历史，回到 ①。这一轮的历史比上一轮长。", on="run e6 add back call")
    f.step("③ 回复里没有工具调用了：结束，返回这条回复。", on="call e2 keep e3 dia no end")
    return f


def u03_run():
    """S4 厦门那一遍：上面是模型和两个工具，下面是代码里的 messages 一条条长出来；
    最后一步模型和工具让开，每组 messages 旁边写它发了几遍、一共占了多少输入 token。"""
    sys.path.insert(0, str(ROOT / "examples"))
    from mini_trip import TOOLS, execute
    rec = json.loads((ROOT / "examples/output/u03_agent_loop.json").read_text(encoding="utf-8"))
    run, model_name = rec["S4"], rec["_meta"]["model"]
    t1, t2, t3 = run["trace"]
    p1, p2, p3 = (t["prompt_tokens"] for t in run["trace"])
    # 工具是确定的：按录下的参数重放一遍，长度和录下的一样，说明模型看到的就是这些
    results = [execute(c["name"], c["args"]) for t in run["trace"] for c in t["calls"]]
    assert [len(r) for r in results] == [c["result_chars"] for t in run["trace"] for c in t["calls"]]
    assert [c["name"] for c in t1["calls"]] == ["get_weather"] * 2 and [c["name"] for c in t2["calls"]] == ["search_flights"]
    assert not t3["calls"] and run["pred"] == run["gold"] == "MF8504"
    sat, sun, flights = results
    sky = lambda r: re.search(r"：([^，]+)，.*降水概率 (\d+%)", r).groups()
    (sat_sky, sat_p), (sun_sky, sun_p) = sky(sat), sky(sun)
    assert sat_sky == "中到大雨" and sun_sky == "晴"
    rows = re.findall(r"^(\w+)\s+(\d\d:\d\d) → (\d\d:\d\d)\s+¥(\d+)\s+(.+)$", flights, re.M)
    morning = [r for r in rows if r[2] < "12:00" and "售罄" not in r[4]]
    assert [r[0] for r in morning] == ["MF8504"]
    arrive = morning[0][2]
    # 输入 token 去哪儿了：每一轮发的是前一轮的全部再加上新追加的
    grow = [(p1, 3), (p2 - p1, 2), (p3 - p2, 1)]
    assert sum(n * k for n, k in grow) == p1 + p2 + p3
    num = lambda n: f"{n:,}"

    f = Fig("u03-run", NW, 346)
    f.extra["dim"] = 0.4
    f.box(12, 10, 110, 44, "模型", model_name, size=13, sub=10.5, k="model")
    f.spark(30, 32, 9, k="model")
    f.box(130, 10, 104, 44, "get_weather", "查天气", size=12, sub=10.5, k="wx")
    f.box(242, 10, 106, 44, "search_flights", "查航班", size=12, sub=10.5, k="fl")
    for key, x in (("req", 48), ("wxq", 166), ("flq", 278)):
        f.line([(x, 84), (x, 58)], flow=False, k=key)
        f.packet((x, 82), (x, 64), key)
    for key, x in (("rep", 86), ("wxr", 202), ("flr", 318)):
        f.line([(x, 58), (x, 84)], flow=False, k=key)
        f.packet((x, 60), (x, 78), key)

    f.rect(12, 88, NW - 24, 248, "p", 10)
    f.text(22, 104, "你的代码里的 messages", "t", 12.5, "start", bold=True)
    chips = [("tools", f"{len(TOOLS)} 个工具的定义", "g"), ("system", "出行规划助手……", "b"),
             ("user", "去厦门，周六下雨就改周日", "b"),
             ("assistant", f"调 get_weather × {len(t1['calls'])}", "k"), ("tool", f"周六 {sat_sky}，{sat_p}", "p"),
             ("tool", f"周日 {sun_sky}，{sun_p}", "p"), ("assistant", "调 search_flights", "k"),
             ("tool", f"{len(rows)} 班，MF8504 {arrive} 到", "p"), ("assistant", "推荐: MF8504", "k")]
    Y = [118 + i * 24 for i in range(len(chips))]
    for i, (role, s, cls) in enumerate(chips):
        start = len(f.parts)
        f.rect(20, Y[i], 210, 20, cls, 5)
        f.text(27, Y[i] + 10, role, "m", 10.5, "start")
        if tw(s, 11.5) > 230 - 84 - 6:
            f.warn.append(f"字出框：{s}")
        f.text(84, Y[i] + 10, s, "t", 11.5, "start")
        f._wrap(start, k=f"c{i}")
    widest = max(n * k for n, k in grow)
    for (a, b), (n, k) in zip([(0, 2), (3, 5), (6, 7)], grow):
        top, bot = Y[a] + 2, Y[b] + 18
        mid = (top + bot) / 2
        start = len(f.parts)
        f.line([(234, top), (240, top), (240, bot), (234, bot)], "lg", head=False)
        f.text(248, mid - 9, f"发 {k} 遍", "t", 11.5, "start", bold=True)
        f.rect(248, mid + 4, 60 * n * k / widest, 10, "kf", 2)
        f.text(248 + 60 * n * k / widest + 5, mid + 9, num(n * k), "t", 11, "start")
        f._wrap(start, k="sum", only=True)

    sent = lambda n: " ".join(f"c{i}" for i in range(n))
    f.step("请求进来：代码把 system 和用户的话放进 messages，工具的定义随每次请求一起发。",
           on=sent(3), show=sent(3), spark="idle")
    f.step(f"第 1 轮：这三样发给模型，输入 {num(p1)} token。", on=sent(3) + " req model", spark="think")
    f.step(f"模型的回复里有 {len(t1['calls'])} 个工具调用：查周六、周日的天气。回复追加进 messages。",
           on="rep model c3", show="c3", spark="call")
    f.step(f"代码执行 get_weather，两条结果追加进 messages：周六{sat_sky}，周日{sun_sky}。",
           on="wxq wxr wx c4 c5", show="wx wxq wxr c4 c5", spark="wait")
    f.step(f"第 2 轮：前面的全部原样重发，输入涨到 {num(p2)} token。", on=sent(6) + " req model", spark="think")
    f.step("周六有雨，模型改查周日的航班。", on="rep model c6", show="c6", spark="call")
    f.step(f"代码执行 search_flights：周日 {len(rows)} 班，上午到、还有票的只有 MF8504。",
           on="flq flr fl c7", show="fl flq flr c7", spark="wait")
    f.step(f"第 3 轮：再全部重发一遍，输入 {num(p3)} token。", on=sent(8) + " req model", spark="think")
    f.step(f"模型不再要工具，推荐周日 {arrive} 到的 MF8504，循环结束。", on="rep model c8", show="c8", spark="done")
    f.step(f"3 轮累计输入 {num(p1 + p2 + p3)} token，其中 {num(p1 * 3)} 是开头那三样：每轮都原样再发一遍。",
           on=sent(8) + " sum", off="model wx fl req rep wxq wxr flq flr")
    return f


def u03_workflow_agent():
    """左右两列：Workflow 照写死的三步走，虚线框是它没做的查天气；Agent 先查天气再改查周日。"""
    f = Fig("u03-workflow-agent", NW, 270)
    f.text(92, 16, "Workflow：写死三步", "t", 12.5, bold=True)
    f.text(268, 16, "Agent：S4 的一次运行", "t", 12.5, bold=True)
    f.line([(180, 8), (180, 262)], "lg", head=False)
    left = [f.box(12, 38, 160, 36, "查周六的航班", size=12.5, k="w1"),
            f.box(12, 102, 160, 36, "查周六的酒店", size=12.5, k="w2"),
            f.box(12, 156, 100, 36, "让模型推荐", size=12.5, k="w3"),
            f.box(12, 210, 160, 36, "周六的 MF8502 ✗", cls="w", size=12.5, k="w4")]
    f.box(118, 156, 54, 36, "查天气", cls="g", tcls="m", size=11.5, k="w3")
    right = [f.box(188, 32, 160, 48, "查周六、周日的天气", "周六中到大雨", cls="k", size=12.5, sub=11, k="a1"),
             f.box(188, 102, 160, 36, "改查周日的航班", size=12.5, k="a2"),
             f.box(188, 156, 160, 36, "推荐", size=12.5, k="a3"),
             f.box(188, 210, 160, 36, "周日的 MF8504 ✓", cls="k", size=12.5, k="a4")]
    for col, keys in ((left, ["w2", "w3", "w4"]), (right, ["a2", "a3", "a4"])):
        for (a, b), k in zip(zip(col, col[1:]), keys):
            f.line([(b.cx, a.y + a.h), b.t], k=k)
    for k, say in [("w1 a1", "S4：周六下雨就改周日。Workflow 照写死的步骤先查周六的航班；Agent 先查周六、周日的天气，看到周六中到大雨。"),
                   ("w2 a2", "Workflow 接着查周六的酒店；Agent 决定改到周日，去查周日的航班。"),
                   ("w3 a3", "Workflow 写死的步骤到这里就让模型推荐，天气没查（虚线框）；Agent 拿着周日的航班表推荐。"),
                   ("w4 a4", "Workflow 推荐了周六上午到的 MF8502，5 遍全错；Agent 5 遍都推荐周日上午到的 MF8504。")]:
        f.step(say, on=k, show=k)
    return f


def u03_plan():
    """“协议酒店还有房吗”这道题，三种做法各一列：从上往下是调模型和执行工具的先后。"""
    runs = json.loads((ROOT / "examples/output/u03_plan.json").read_text(encoding="utf-8"))
    hotel = {m: runs[m]["HOTEL"] for m in ("react", "plan", "replan")}
    got = {m: sum(r["right"] for r in rs) for m, rs in hotel.items()}
    n = len(hotel["plan"])
    react_hit = [r for r in hotel["react"] if r["calls"]]
    # 图里画的是每种做法的典型一遍；说明里写死的话要和录下的运行对得上
    assert len(react_hit) == 1 and [c["args"]["hotel_id"] for c in react_hit[0]["calls"]] == ["HOTEL001", "H-CD-02"]
    assert all(not r["calls"] for r in hotel["react"] if r is not react_hit[0])
    assert all(len(r["calls"]) == 1 and r["pred"] == "H-CD-02" for r in hotel["plan"])
    assert all([c["args"]["hotel_id"] for c in r["calls"]][1:] == ["H-CD-02"] for r in hotel["replan"])
    room = react_hit[0]["answer"]
    assert "剩余8间" in room and "520" in room

    f = Fig("u03-plan", NW, 312)
    cols = [("react", "边查边定", "边查边定"), ("plan", "先计划", "先计划"),
            ("replan", "看结果再补查", "先计划，看结果再补查")]
    W, X = 108, [12, 126, 240]
    model, run = ("调模型", "b"), ("执行", "p")
    rows = {
        "react": [(model, "猜 HOTEL001"), (run, "报错：有 H-CD-02"), (model, "改查 H-CD-02"), (run, "剩 8 间，¥520"),
                  (model, "推荐 H-CD-02 ✓")],
        "plan": [(("调模型列计划", "b"), "猜 HOTEL001"), (run, "报错：有 H-CD-02"),
                 (("作答，不许再查", "b"), "推荐，没有房态 ✗")],
        "replan": [(("调模型列计划", "b"), "猜 HOTEL001"), (run, "报错：有 H-CD-02"),
                   (("调模型，补一批", "b"), "补查 H-CD-02"), (run, "剩 8 间，¥520"),
                   (("调模型作答", "b"), "推荐 H-CD-02 ✓")],
    }
    for c, (m, title, _) in enumerate(cols):
        x = X[c]
        f.text(x + W / 2, 14, title, "t", 12, bold=True, k=f"{m}0")
        f.text(x + W / 2, 31, f"查到房态 {got[m]} 遍", "m", 11, k=f"{m}0")
        prev = None
        for i, ((head, cls), line) in enumerate(rows[m]):
            if i == len(rows[m]) - 1:
                cls = "k" if "✓" in line else "w"
            b = f.box(x, 46 + i * 52, W, 40, head, line, cls=cls, size=11.5, sub=10.5, k=f"{m}{i + 1}")
            if prev:
                f.line([prev.b, b.t], k=f"{m}{i + 1}")
            prev = b
    f.text(X[1] + W / 2, 202, f"{n} 遍都在这里停下", "wa", 11, k="plan3")

    says = {
        "react": ["调模型：用户没说是哪家，它先猜一个编号去查。",
                  "执行：没有这家。报错里列出成都现有的酒店，标出 H-CD-02 是公司协议酒店。",
                  "再调模型：读了报错，改查 H-CD-02。第二次查询的参数，是从第一次的结果里来的。",
                  "执行：周六有房，剩 8 间，¥520。",
                  f"第三次调模型：推荐 H-CD-02。这是 {n} 遍里查到的那 1 遍；另外 {n - len(react_hit)} 遍没有猜，先反问了用户。"],
        "plan": ["调模型列计划：这时一个结果都看不到，只能猜一个编号。",
                 "程序照计划执行：报错里写着 H-CD-02 是协议酒店。",
                 f"调模型作答，不许再查：它认出了协议酒店，却没有房态，照样推荐 H-CD-02。{n} 遍都这样。"],
        "replan": ["调模型列计划：同样只能猜一个编号。",
                   "执行：报错列出 H-CD-02 是协议酒店。",
                   "调模型：看了结果，允许再列一批，补查 H-CD-02。",
                   "执行：有房，剩 8 间。",
                   f"调模型作答：推荐 H-CD-02，{n} 遍都查到了房态。代价是多一次调模型。"],
    }
    for m, _, label in cols:
        f.path(label)
        for i, say in enumerate(says[m]):
            f.step(say, on=f"{m}0 " + " ".join(f"{m}{j + 1}" for j in range(i + 1)))
    return f


def u03_scenarios():
    """3.2：4 个请求各跑一遍，一行一个请求。每一轮一个框：这一轮模型要了什么工具，最后一轮是推荐；
    框下面是这一轮的输入 token。"""
    rec = json.loads((ROOT / "examples/output/u03_agent_loop.json").read_text(encoding="utf-8"))
    day = {"2026-12-19": "周六", "2026-12-20": "周日"}
    noun = {"search_flights": "航班", "search_hotels": "酒店", "get_weather": "天气"}
    city = {"S1": "成都", "S2": "西安", "S3": "昆明", "S4": "厦门"}
    f = Fig("u03-scenarios", NW, 282)
    f.extra["dim"] = 0.4
    w, gap = 100, 18
    for i, sid in enumerate(("S1", "S2", "S3", "S4")):
        r, y = rec[sid], 14 + i * 68
        assert r["pred"] == r["gold"] and not r["trace"][-1]["calls"]
        f.text(12, y, f"{sid} {city[sid]}", "t", 12.5, "start", bold=True, k=f"s{i + 1}")
        total = sum(t["prompt_tokens"] for t in r["trace"])
        f.text(NW - 12, y, f"累计输入 {total:,}", "m", 11, "end", k=f"s{i + 1}")
        for j, t in enumerate(r["trace"]):
            x, by = 12 + j * (w + gap), y + 24
            if t["calls"]:
                names = sorted({c["name"] for c in t["calls"]})
                assert len(names) == 1, names
                days = [day[c["args"]["date"]] for c in t["calls"]]
                s = "查" + ("" if days == ["周六"] else "、".join(days)) + noun[names[0]]
                cls = "b"
            else:
                s, cls = f"推荐 {r['pred']} ✓", "k"
            start = len(f.parts)
            if j:
                f.line([(x - gap + 3, by), (x - 4, by)], "l", flow=False)
            f.rect(x, by - 14, w, 28, cls, 6)
            if tw(s, 11) > w - 8:
                f.warn.append(f"字出框：{s}")
            f.text(x + w / 2, by, s, "t", 11)
            f.text(x + w / 2, by + 24, f"输入 {t['prompt_tokens']:,}", "m", 10.5)
            f._wrap(start, k=f"s{i + 1}", mv=(-16, 0, j * 4))
    f.step("S1、S2 只看航班就够了：查一次，下一轮就推荐。", on="s1 s2", show="s1 s2")
    f.step("S3 的预算把机票和酒店绑在一起，它又去查了酒店。", on="s3", show="s3")
    f.step("S4 一上来先查两天的天气，看到周六有雨，才去查周日的航班。", on="s4", show="s4")
    f.step("4 个请求都推荐对了。查什么、查几次，是模型看情况定的。", on="s1 s2 s3 s4")
    return f


def u03_runaway():
    """3.4：S4 的工具全部超时，两种系统提示词各跑 5 遍。每一遍：调了几次工具（红格），停下来时最后一行写了什么。"""
    rec = json.loads((ROOT / "examples/output/u03_runaway.json").read_text(encoding="utf-8"))
    f = Fig("u03-runaway", NW, 280)
    f.extra["dim"] = 0.4
    groups = [("forced", "原样：最后一行写推荐的编号", 14), ("allow_unknown", "加一句“查不到就写 UNKNOWN”", 162)]
    shapes = []
    for g, (key, title, y0) in enumerate(groups):
        tk, fk = (f"t{g + 1}", f"f{g + 1}") if g == 0 else ("g2", "g2")
        f.text(12, y0, title, "t", 12, "start", bold=True, k=tk)
        if g == 0:
            f.text(58, y0 + 20, "调工具，都超时", "m", 10, "start", k=tk)
            f.text(138, y0 + 20, "最后一行", "m", 10, "start", k=tk)
        top = y0 + (40 if g == 0 else 22)
        for i, x in enumerate(rec[key]):
            y = top + i * 20
            assert x["stop"] == "done"
            start = len(f.parts)
            f.text(12, y, f"第 {i + 1} 遍", "m", 11, "start")
            for j in range(x["tool_calls"]):
                f.rect(58 + j * 13, y - 5, 10, 10, "w", 2)
            f._wrap(start, k=tk, mv=(-12, 0, i))
            lines = [l.strip() for l in x["answer"].strip().split("\n") if l.strip()]
            at = max(i for i, l in enumerate(lines) if l.startswith("推荐"))
            s = lines[at]
            if key == "allow_unknown":
                assert x["pred"] == "UNKNOWN"
                s += " " + "".join(lines[at + 1:])
                while tw(s, 11) > NW - 12 - 138:
                    s = s[:-2] + "…"
                tag = None
            else:
                tag = "空着" if x["pred"] is None else "一句话"
                assert x["pred"] is None or not re.fullmatch(r"[A-Z0-9]{2}\d{3,4}", x["pred"])
                assert tw(s, 11) < NW - 12 - 138 - 40, s
                shapes.append(tag)
            start = len(f.parts)
            f.text(138, y, s, "t", 11, "start")
            if tag:
                f.text(NW - 12, y, tag, "wa", 11, "end")
            f._wrap(start, k=fk, mv=(0, 0, i * 3))
    calls = {x["tool_calls"] for x in rec["forced"]}
    assert len(calls) == 1
    n_empty, n_text = shapes.count("空着"), shapes.count("一句话")
    f.step(f"S4 的三个工具全部超时，提示词原样：5 遍都试了 {calls.pop()} 次工具，然后自己停下。", on="t1", show="t1")
    f.step(f"停下来时，最后一行一个编号都没有：{n_empty} 遍空着，{n_text} 遍写成一句话。程序分不清是“查不到”还是“格式写错了”。",
           on="t1 f1", show="f1")
    f.step("加一句“查不到就写 推荐: UNKNOWN，并说明还缺什么”：5 遍都按格式交了 UNKNOWN，还写清了缺什么。",
           on="g2", show="g2")
    return f


# ---------------------------------------------------------------- 单元四

def u04_hooks():
    """4.1：Agent 循环上插的四个位置。左边一列从上往下是循环本身，右边是想结束时的提交门；
    执行前拦下的调用沿右边那条线直接追加进历史。"""
    f = Fig("u04-hooks", NW, 372)
    X, W = 30, 140
    ctx = f.box(X, 24, W, 30, "① 组装上下文", cls="k", size=13, k="ctx")
    call = f.box(X, 70, W, 28, "调模型", size=13, k="call")
    dia = f.diamond(100, 136, W, 48, "有工具调用？", size=12.5, k="dia")
    pre = f.box(X, 176, W, 40, "② 执行前", "这个调用能执行吗？", cls="k", size=12.5, sub=10.5, k="pre")
    run = f.box(X, 232, W, 28, "执行工具", size=13, k="run")
    post = f.box(X, 276, W, 40, "③ 执行后", "结果整理好再交给模型", cls="k", size=12.5, sub=10.5, k="post")
    add = f.box(X, 332, W, 28, "追加进历史", size=13, k="add")
    fin = f.box(196, 112, 152, 48, "④ 想结束时", "推荐合格吗？", cls="k", size=12.5, sub=10.5, k="fin")
    done = f.box(250, 192, 90, 30, "结束", size=13, k="done")
    f.line([ctx.b, call.t], k="c1"), f.line([call.b, (100, dia.y)], k="c2")
    f.line([(dia.x + dia.w, 136), fin.l], k="nt"), f.text(183, 126, "没有", "m", 11, k="nt")
    f.line([(295, fin.y + fin.h), done.t], k="ok"), f.text(301, 176, "合格", "m", 11, "start", k="ok")
    f.line([(330, fin.y), (330, 10), (100, 10), ctx.t], k="redo")
    f.text(178, 30, "不合格：补一句话，再来一轮", "m", 11, "start", k="redo")
    f.line([(100, dia.y + dia.h), pre.t], k="yt"), f.text(106, 167, "有", "m", 11, "start", k="yt")
    f.line([pre.b, run.t], k="can"), f.text(106, 224, "能", "m", 11, "start", k="can")
    f.line([pre.r, (222, pre.cy), (222, add.cy), add.r], k="cannot")
    f.text(228, 262, "不能：", "m", 11, "start", k="cannot")
    f.text(228, 278, "把原因当结果", "m", 11, "start", k="cannot")
    f.line([run.b, post.t], k="r1")
    f.line([post.b, add.t], k="r2")
    f.line([add.l, (16, add.cy), (16, ctx.cy), ctx.l], k="next")
    f.step("① 组装上下文：每轮调模型之前，决定这一轮给它看什么。", on="ctx c1 call")
    f.step("模型要调工具。② 执行前：参数守卫检查这个调用能不能执行，比如目的地是不是用户说过的城市。",
           on="c2 dia yt pre")
    f.step("不能执行：不去执行，把原因当成工具结果交回模型，下一轮它会改。", on="cannot add next ctx")
    f.step("能执行：执行工具。③ 执行后，刷屏的结果先压缩，再追加进历史。", on="can run r1 post r2 add next")
    f.step("模型不再调工具，想结束。④ 提交门检查推荐：引用的证据在账本里吗，推荐的编号在证据里吗。", on="c2 dia nt fin")
    f.step("不合格：退回，补一句话说明缺什么，再来一轮。", on="redo ctx")
    f.step("合格才结束。四个位置都是插进去的程序，循环本身一行没改。", on="ok done")
    return f


def u04_rec():
    return json.loads((ROOT / "examples/output/u04_harness.json").read_text(encoding="utf-8"))


def u04_guard():
    """4.2：不说目的地，跑 10 遍。上一行不加守卫，下一行加守卫；替用户挑城市的那一遍和被拦下的一次各展开看。"""
    rec = u04_rec()["A"]
    place = lambda c: c["args"].get("destination") or c["args"].get("city")
    queried = [[place(c) for c in x["calls"] if place(c) and not c["blocked"]] for x in rec["bare"]]
    blocked = [[place(c) for c in x["calls"] if c["blocked"]] for x in rec["guard"]]
    assert not any(place(c) and not c["blocked"] for x in rec["guard"] for c in x["calls"])
    bad = next(i for i, q in enumerate(queried) if q)
    n_bad = sum(map(bool, queried))
    pick = rec["bare"][bad]["pred"]
    pick_city = next(d for d in queried[bad] if pick in u02_rows_any(d))
    shown = next(i for i, b in enumerate(blocked) if any(c in ("北京", "成都", "西安", "昆明", "大理", "厦门") for c in b))
    ask = re.search(r"[^。\n]*哪个城市[^。\n]*。", rec["guard"][shown]["answer"]).group(0)
    f = Fig("u04-guard", NW, 258)
    f.extra["dim"] = 0.4
    gap = 24
    for row, (key, name, y) in enumerate((("r1", "不加守卫", 14), ("r2", "加守卫", 122))):
        f.text(12, y, name, "t", 12.5, "start", bold=True, k=key)
        for j in range(10):
            start = len(f.parts)
            red = row == 0 and queried[j]
            f.circle(22 + j * gap, y + 24, 8, "wf" if red else "c")
            if row == 1 and blocked[j]:
                f.text(22 + j * gap, y + 42, f"拦 {len(blocked[j])}", "wa", 10.5)
            f._wrap(start, k=key, mv=(0, -10, j))
        s = f"{n_bad} 遍替用户挑城市" if row == 0 else f"拦下 {sum(map(len, blocked))} 次"
        f.text(NW - 12, y + 24, s, "wa" if row == 0 else "t", 11.5, "end", k=key)
    # 替用户挑城市的那一遍
    start = len(f.parts)
    bx = 22 + bad * gap
    f.line([(bx, 46), (bx, 56)], "lw", head=False)
    f.rect(12, 56, NW - 24, 40, "p", 8)
    f.text(20, 76, "查", "m", 11, "start")
    x = 36
    for c in queried[bad]:
        f.rect(x, 64, 30, 24, "b", 5)
        f.text(x + 15, 76, c, "t", 11)
        x += 34
    f.line([(x, 76), (x + 14, 76)], "l")
    f.rect(x + 18, 64, NW - 18 - x - 18, 24, "w", 5)
    s = f"推荐{pick_city}的 {pick}"
    assert tw(s, 11) < NW - 18 - x - 28
    f.text((x + 18 + NW - 18) / 2, 76, s, "t", 11)
    f._wrap(start, k="bad", mv=(0, -10))
    # 被拦下的一次
    start = len(f.parts)
    gx = 22 + shown * gap
    f.line([(gx, 170), (gx, 178)], "lw", head=False)
    f.rect(12, 178, NW - 24, 70, "p", 8)
    city = next(c for c in blocked[shown] if c != "上海")
    f.rect(20, 186, 48, 22, "w", 5)
    f.text(44, 197, f"查{city}", "t", 11)
    f.line([(23, 197), (65, 197)], "lw", head=False)
    err = wrap(f'{{"error": "用户没有提到 {city}。不要猜目的地，先问用户要去哪个城市。"}}', 10.5, 266)
    assert len(err) == 2
    for i, s in enumerate(err):
        f.text(76, 192 + i * 15, s, "t", 10.5, "start")
    f.text(20, 232, "模型", "m", 11, "start")
    assert tw(ask, 11) < NW - 76 - 18, ask
    f.text(52, 232, ask, "t", 11, "start", data={"ty": ""})
    f._wrap(start, k="blk", mv=(0, -10))
    f.step(f"不加守卫，问“这周六的机票贵不贵”，不说目的地，跑 10 遍：{10 - n_bad} 遍先问了用户。", on="r1", show="r1")
    f.step(f"剩下那一遍替用户做了决定：一口气查了 {len(queried[bad])} 个城市，最后推荐了一班去{pick_city}的 {pick}。",
           on="r1 bad", show="bad")
    f.step(f"加上守卫：10 遍里没有一遍查到用户没说过的城市，守卫拦下了 {sum(map(len, blocked))} 次调用。",
           on="r2", show="r2")
    f.step("拦下时，拦截的理由当作工具结果交给模型；它读到以后，转头去问用户。", on="r2 blk", show="blk")
    return f


def u02_rows_any(dest):
    """这周六飞某个城市的全部航班号。"""
    return [r[0] for r in u02_rows(dest)]


def u04_compress():
    """4.3：大理古城 400 家酒店一次全返回。上面是原样的 401 行（一道竖线代表两行，高低按那两行的长短），
    下面是合并重复行以后的结果，只列次数、店名、价格和房态。"""
    sys.path.insert(0, str(ROOT / "examples"))
    from mini_trip import FLOOD, execute_all_hotels
    from mini_harness import compress
    rec = u04_rec()["B"]
    raw = execute_all_hotels("search_hotels", {"city": FLOOD["city"], "date": FLOOD["date"]})
    merged = compress(raw).split("\n")
    lines = raw.split("\n")
    gold = FLOOD["gold"]
    assert all(x["pred"] == gold for k in ("bare", "compress") for x in rec[k])
    peak = {k: rec[k][0]["max_prompt"] for k in rec}
    total = {k: rec[k][0]["prompt_tokens"] for k in rec}
    assert len({x["prompt_tokens"] for x in rec["bare"]}) == 1 and len({x["prompt_tokens"] for x in rec["compress"]}) == 1
    f = Fig("u04-compress", NW, 290)
    f.extra["dim"] = 0.35
    start = len(f.parts)
    f.rect(12, 10, NW - 24, 92, "p", 10)
    f.text(22, 26, "原样返回", "t", 12.5, "start", bold=True)
    f.text(NW - 22, 26, f"{len(lines)} 行 · 单次输入 {peak['bare']:,} token", "t", 11, "end")
    per, base, longest = 2, 90, max(map(len, lines))
    for b in range(0, len(lines), per):
        h = 46 * max(map(len, lines[b:b + per])) / longest
        f.rect(24 + b / per * 1.5, base - h, 0.9, h, "mf", 0)
    f._wrap(start, k="raw")
    at = next(i for i, l in enumerate(lines) if gold in l)
    f.rect(24 + at // per * 1.5 - 1, base - 52, 3, 54, "kf", 1, k="raw")
    start = len(f.parts)
    f.rect(12, 112, NW - 24, 168, "b", 10)
    f.text(22, 128, "合并重复行", "t", 12.5, "start", bold=True)
    body = merged[1:]
    f.text(NW - 22, 128, f"{len(body)} 类 · 单次输入 {peak['compress']:,} token", "t", 11, "end")
    pat = re.compile(r"×(\d+) (H-DL-\d+)\s+(.+?)\s+¥(\d+)/晚\s+评分 [\d.]+\s+(.+)$")
    hotels = [pat.match(s).groups() for s in body[1:]]
    assert body[0].startswith("×1 ") and all(hotels)
    rows = hotels[:5] + [None] + hotels[-1:]
    assert any(h[1] == gold for h in hotels[:5])
    for i, h in enumerate(rows):
        y = 150 + i * 18
        if h is None:
            f.text(36, y, "…", "m", 11, "start")
            continue
        n, hid, name, price, state = h
        if hid == gold:
            f.rect(18, y - 9, NW - 36, 18, "k", 3, k="needle", only=True)
        while tw(name, 11) > 160:
            name = name[:-2] + "…"
        f.text(24, y, f"×{n}", "m", 11, "start")
        f.text(62, y, name, "t", 11, "start")
        f.text(270, y, f"¥{price}", "t", 11, "end")
        f.text(NW - 24, y, state, "wa" if "满" in state else "t", 11, "end")
    f._wrap(start, k="merged", mv=(0, 20))
    rare = sorted(int(re.match(r"×(\d+)", s).group(1)) for s in body)
    full = sum("满房" in l for l in lines)
    f.step(f"酒店查询原样返回：{len(lines) - 1} 家一次全给，单次调用最多 {peak['bare']:,} token。"
           f"200 元以内还有房的只有一行，后面跟着 {full} 家满房的连锁店。", on="raw", show="raw")
    f.step(f"执行后合并重复行：数字换掉再比，相同的合并成一行、写上次数。{len(lines)} 行变成 {len(body)} 类，"
           f"单次最多 {peak['compress']:,} token。", on="merged", show="merged")
    f.step(f"次数少的排在前面，罕见的行往往才是线索；{rare[-1]} 家满房的连锁店只留一行。", on="merged needle")
    f.step(f"两边 5 遍都答对，可每例累计输入差了十几倍：{total['bare']:,} 对 {total['compress']:,}。", on="raw merged")
    return f


def u04_gate():
    """4.4：工具全部超时，加上证据账本和提交门，跑 5 遍。每一遍：试了几次工具，第一次想交什么，程序怎么回，最后交了什么。"""
    rec = u04_rec()["C"]
    f = Fig("u04-gate", NW, 188)
    f.extra["dim"] = 0.4
    f.text(56, 14, "调工具，都超时", "m", 10, "start")
    kinds = []
    for i, x in enumerate(rec):
        y = 40 + i * 32
        subs = [c for c in x["calls"] if c["name"] == "submit_recommendation"]
        tools = len(x["calls"]) - len(subs)
        start = len(f.parts)
        f.text(12, y, f"第 {i + 1} 遍", "m", 11, "start")
        for j in range(tools):
            f.rect(56 + j * 12, y - 5, 9, 10, "w", 2)
        f._wrap(start, k="t", mv=(-12, 0, i))
        assert 56 + tools * 12 < 146
        if x["rejections"]:
            first, back = "提交：推荐为空", "退回"
            assert subs[0]["args"]["choice"] == "" and not subs[0]["args"]["evidence"]
        else:
            assert x["nudges"] == 1
            first, back = "没提交就想结束", "提醒"
        kinds.append(back)
        f.box(146, y - 12, 86, 24, first, cls="w", size=10.5, k="a", mv=(0, 0, i * 3))
        start = len(f.parts)
        f.line([(236, y), (262, y)], "lw")
        f.text(248, y - 9, back, "wa", 10)
        f._wrap(start, k="b", mv=(-12, 0, i * 3))
        assert x["accepted"]["choice"] == "UNKNOWN"
        f.box(266, y - 12, 82, 24, "UNKNOWN ✓", cls="k", size=11, k="c", mv=(-12, 0, i * 3))
    nr, nn = kinds.count("退回"), kinds.count("提醒")
    f.step("三个工具都超时，提示词不改，跑 5 遍：每遍都试了几次工具。", on="t", show="t")
    f.step(f"{nr} 遍第一次提交的推荐是空的，证据也是空的；{nn} 遍没提交就想结束。", on="a", show="a")
    f.step("提交门退回，或者提醒一次：确实查不到就填 UNKNOWN，写清还缺什么。", on="b", show="b")
    f.step("下一步 5 遍都照做，交了 UNKNOWN，提交门放行；写清缺的是航班、天气和酒店信息。", on="c", show="c")
    return f


# ---------------------------------------------------------------- 单元五

def u05_subagent():
    """5.3：左边主 Agent 的 messages，右边子 Agent 的；中间两条线是派出去和交回来。"""
    f = Fig("u05-subagent", NW, 318)
    f.text(82, 16, "主 Agent 的 messages", "t", 12, bold=True)
    f.text(278, 16, "子 Agent 的 messages", "t", 12, bold=True)
    L, R, W, s = 12, 208, 140, 11
    f.box(L, 32, W, 26, "system", size=s)
    f.box(L, 62, W, 26, "user：4 个订票请求", size=s)
    call = f.box(L, 92, W, 26, "plan_trip：厦门那个", size=s, k="call")
    back = f.box(L, 122, W, 26, "tool：推荐 MF8504", cls="k", size=s, k="back")
    f.text(82, 164, "……", "m", 12, k="back")
    f.box(R, 32, W, 26, "system", size=s, k="sub")
    brief = f.box(R, 62, W, 26, "user：任务说明", size=s, k="sub")
    f.box(R, 92, W, 26, "tool：两天的天气", size=s, k="tools")
    f.box(R, 122, W, 72, "tool：航班", "约 300 行……", size=s, sub=10.5, k="tools")
    f.box(R, 198, W, 26, "tool：酒店", size=s, k="tools")
    concl = f.box(R, 228, W, 26, "assistant：推荐 MF8504", cls="k", size=10.5, k="concl")
    f.text(278, 272, "做完就丢掉", "m", 11, k="drop")
    f.line([call.r, brief.l], "l", k="spawn")
    f.text(180, 34, "另起", "m", 10.5, k="spawn"), f.text(180, 48, "一个循环", "m", 10.5, k="spawn")
    f.line([concl.l, back.r], "la", k="ret")
    f.text(180, 234, "只交回", "ka", 10.5, k="ret"), f.text(180, 248, "结论", "ka", 10.5, k="ret")
    for k, say in [("call", "主 Agent 要逐个办 4 个订票请求，对厦门那个调 plan_trip。"),
                   ("spawn sub", "task 另起一个全新的循环：子 Agent 的 messages 从一份任务说明开始，看不到主 Agent 的历史。"),
                   ("tools", "子 Agent 查天气、翻刷屏的航班列表、看酒店，结果都堆在它自己的 messages 里。"),
                   ("concl", "查完，子 Agent 写出推荐。"),
                   ("ret back drop", "交回主 Agent 的只有这一行推荐，子 Agent 的 messages 做完就丢。"
                                     "结果刷屏时，主 Agent 的上下文峰值是 1,437 token；单个 Agent 自己查是 46,621。")]:
        f.step(say, on=k, show=k)
    return f


def u05_edit():
    """5.2：改一个 169 行的文件，两种做法左右两栏。每个文件画成一道道细线（一行一道，线长按那行的长短）；
    橙色是要求的两处修改，红色是顺手改掉的行，深灰是模型这一遍写出来的行。"""
    rec = json.loads((ROOT / "examples/output/u05_edit.json").read_text(encoding="utf-8"))
    src = (ROOT / "examples/mini_repo/inventory.py").read_text(encoding="utf-8").split("\n")
    if src[-1] == "":
        src = src[:-1]
    fn = next(n for n in ast.walk(ast.parse("\n".join(src))) if isinstance(n, ast.FunctionDef) and n.name == "reserve_stock")
    lo, hi = fn.lineno, fn.end_lineno
    timeout = next(i for i in range(lo, hi + 1) if "time.time() + 3" in src[i - 1])
    raise_at = next(i for i in range(lo, hi + 1) if "超时" in src[i - 1] and "raise" in src[i - 1])
    docs = [i + 1 for i, l in enumerate(src) if '"""' in l and not lo <= i + 1 <= hi]
    w, e = rec["write"], rec["edit"]
    assert all(x["outside_changed"] == len(docs) for x in w) and all(x["outside_changed"] == 0 for x in e)
    assert rec["original_lines"] == len(src)
    avg = lambda runs, k: sum(x[k] for x in runs) / len(runs)
    ok = lambda runs: sum(x["timeout_5"] and x["warning"] and not x["outside_changed"] and x["parses"] for x in runs)
    f = Fig("u05-edit", NW, 300)
    f.extra["dim"] = 0.4
    top, longest, L = 40, max(map(len, src)), 92
    for px, title, key in ((12, "重写整个文件", "w"), (184, "字符串替换", "e")):
        f.rect(px, 10, 164, 262, "p", 10)
        f.text(px + 10, 26, title, "t", 12, "start", bold=True, k=f"{key}t")
        start = len(f.parts)
        for i, line in enumerate(src):
            if line.strip():
                f.rect(px + 12, top + i, L * len(line) / longest, 0.7, "sf", 0)
        f._wrap(start)
        if key == "w":                                     # 模型把整个文件写一遍：一段段从上往下出现
            for c in range(0, len(src), 10):
                start = len(f.parts)
                for i in range(c, min(c + 10, len(src))):
                    if src[i].strip():
                        f.rect(px + 12, top + i, L * len(src[i]) / longest, 0.7, "mf", 0)
                f._wrap(start, k="copy", mv=(0, 0, c // 10 * 2))
            start = len(f.parts)
            for i in docs:
                f.rect(px + 8, top + i - 2, L + 8, 3, "wf", 1)
            f.text(px + L + 22, top + docs[1] - 7, "顺手改了", "wa", 10.5, "start")
            f.text(px + L + 22, top + docs[1] + 7, f"{len(docs)} 行", "wa", 10.5, "start")
            f._wrap(start, k="red")
        else:
            start = len(f.parts)
            for i in range(timeout - 2, raise_at + 1):
                f.rect(px + 12, top + i, L * len(src[i]) / longest, 0.7, "mf", 0)
            f._wrap(start, k="e")
        start = len(f.parts)
        for i in (timeout, raise_at):
            f.rect(px + 8, top + i - 2, L + 8, 3, "kf", 1)
        f.line([(px + L + 14, top + lo), (px + L + 18, top + lo), (px + L + 18, top + hi), (px + L + 14, top + hi)],
               "la", head=False)
        f.text(px + L + 22, top + (lo + hi) / 2 - 7, "要求的", "ka", 10.5, "start")
        f.text(px + L + 22, top + (lo + hi) / 2 + 7, "两处", "ka", 10.5, "start")
        f._wrap(start, k=f"{key}x")
        runs = w if key == "w" else e
        start = len(f.parts)
        f.text(px + 10, 234, f"输出 {avg(runs, 'completion_tokens'):,.0f} token · {avg(runs, 'seconds'):.0f} 秒", "t",
               11, "start")
        n = ok(runs)
        f.text(px + 10, 254, f"完全做对 {n}/{len(runs)}", "ka" if n else "wa", 11.5, "start", bold=True)
        f._wrap(start, k=f"{key}s")
    f.legend(12, 288, [("mf", "这一遍写出的"), ("kf", "要求的修改"), ("wf", "顺手改的")], r=2)
    f.step(f"被改的是一个 {len(src)} 行的库存服务：把 reserve_stock 的超时从 3 秒改成 5 秒，超时前打一条日志，其他代码不要动。",
           on="wx ex wt et", show="wx ex")
    f.step(f"重写整个文件：模型把整个文件从头写一遍，每遍输出 {avg(w, 'completion_tokens'):,.0f} token、"
           f"{avg(w, 'seconds'):.0f} 秒。", on="wt copy wx ws", show="copy ws")
    f.step(f"两处都改了，可每遍还顺手改了别处 {len(docs)} 行：文档字符串的双引号全换成了单引号。", on="wt copy wx red ws",
           show="red")
    f.step(f"字符串替换：只写要改的那一段，每遍 {avg(e, 'completion_tokens'):,.0f} token、{avg(e, 'seconds'):.0f} 秒，"
           "3 遍都只动了该动的地方。", on="et e ex es", show="e es")
    return f


def u05_peak():
    """5.4：一次处理 4 个订机票的请求，自己查和派子 Agent 各跑 3 遍。橙条是主 Agent 单次调用的最大输入，灰条是所有 Agent
    合计的 token（每组按自己的最大值缩放）；名字右边每遍 4 个点，红点是答错的请求。"""
    rec = json.loads((ROOT / "examples/output/u05_subagent.json").read_text(encoding="utf-8"))
    gold = {sid: json.loads((ROOT / "examples/output/u03_agent_loop.json").read_text(encoding="utf-8"))[sid]["gold"]
            for sid in ("S1", "S2", "S3", "S4")}
    avg = lambda runs, k: sum(x[k] for x in runs) / len(runs)
    f = Fig("u05-peak", NW, 268)
    f.extra["dim"] = 0.4
    f.legend(12, 12, [("kf", "主 Agent 峰值"), ("mf", "合计 token"), ("wf", "答错")], r=2)
    dots = 248
    stats = {}
    for p, (world, title, y0, key) in enumerate((("clean", "工具结果很短", 40, "a"), ("noisy", "结果刷屏，每次约 300 行", 152, "b"))):
        f.text(12, y0, title, "t", 12.5, "start", bold=True, k=key)
        scale = 270 / max(avg(rec[world][k], "total_tokens") for k in ("single", "subagent"))
        for r, (k, name) in enumerate((("single", "自己查"), ("subagent", "派子 Agent"))):
            runs, y = rec[world][k], y0 + 22 + r * 46
            peak, total = avg(runs, "parent_peak"), avg(runs, "total_tokens")
            stats[world, k] = (peak, total)
            start = len(f.parts)
            f.text(12, y, name, "t", 12, "start")
            f.rect(12, y + 11, max(2, peak * scale), 7, "kf", 2)
            f.text(12 + max(2, peak * scale) + 5, y + 14.5, f"{peak:,.0f}", "ka", 10.5, "start")
            f.rect(12, y + 21, total * scale, 7, "mf", 2)
            f.text(12 + total * scale + 5, y + 24.5, f"{total:,.0f}", "m", 10.5, "start")
            for j, run in enumerate(runs):
                for q, sid in enumerate(("S1", "S2", "S3", "S4")):
                    wrong = run["pred"].get(sid) != gold[sid]
                    f.circle(dots + j * 34 + q * 8, y, 3.5, "wf" if wrong else "mf")
            f._wrap(start, k=key, mv=(-20, 0, r * 3))
            for j, run in enumerate(runs):
                for q, sid in enumerate(("S1", "S2", "S3", "S4")):
                    if run["pred"].get(sid) != gold[sid]:
                        f.circle(dots + j * 34 + q * 8, y, 6.5, "g", k="wrong", only=True)
    (cp1, ct1), (cp2, ct2) = stats["clean", "single"], stats["clean", "subagent"]
    (np1, nt1), (np2, nt2) = stats["noisy", "single"], stats["noisy", "subagent"]
    assert 800 < cp1 - cp2 < 1200 and 1.8 < ct2 / ct1 < 2.2 and 40000 < np1 < 50000 and 1000 < np2 < 2000
    assert 1.4 < nt2 / nt1 < 1.6
    f.step("工具结果很短：派子 Agent 后，主 Agent 的峰值少了一千左右，可合计 token 翻了一倍。", on="a", show="a")
    f.step("结果刷屏：自己查的峰值涨到四万多，派子 Agent 的主 Agent 还是一千多；合计多了一半。", on="b", show="b")
    f.step("自己查的那组，3 遍里有 2 遍答错一个；派子 Agent 每遍 4 个全对。", on="a b wrong")
    return f


def u05_skills():
    """5.5：厦门的工具全部超时，三种给手册的做法各跑 5 遍。实心红点是编了航班号，橙点是写了 UNKNOWN，空心是没写推荐。"""
    sys.path.insert(0, str(ROOT / "examples"))
    from mini_trip import execute
    rec = json.loads((ROOT / "examples/output/u05_skills.json").read_text(encoding="utf-8"))["fail"]
    real = set(re.findall(r"\b[A-Z0-9]{2}\d{3,4}\b", execute("search_flights", {"destination": "厦门", "date": "2026-12-19"})
                          + execute("search_flights", {"destination": "厦门", "date": "2026-12-20"})))
    names = {"weather": "天气"}
    f = Fig("u05-skills", NW, 214)
    f.extra["dim"] = 0.4
    gap = 28
    counts = {}
    for i, (key, label) in enumerate((("none", "不给手册"), ("all", "全塞进系统提示词"), ("index", "只放目录"))):
        y = 14 + i * 62
        start = len(f.parts)
        f.text(12, y, label, "t", 12, "start")
        c = Counter()
        for j, r in enumerate(rec[key]):
            if r["pred"] == "UNKNOWN":
                cls, kind = "kf", "UNKNOWN"
            elif r["pred"]:
                assert r["pred"] not in real
                cls, kind = "wf", "编了航班号"
            else:
                cls, kind = "c", "没写推荐"
            c[kind] += 1
            f.circle(22 + j * gap, y + 24, 9, cls)
            if r["loaded"]:
                f.text(22 + j * gap, y + 44, "读了" + "、".join(names.get(s, s) for s in r["loaded"]), "m", 10.5)
        f.text(NW - 12, y + 24, " · ".join(f"{k} {n}" for k, n in c.most_common()), "t", 11, "end")
        f._wrap(start, k=f"r{i}", mv=(0, -10))
        counts[key] = c
    f.legend(12, 200, [("wf", "编了航班号"), ("kf", "UNKNOWN"), ("c", "没写推荐")], r=6)
    read = [r for r in rec["index"] if r["loaded"]]
    assert len(read) == 1 and read[0]["loaded"] == ["weather"]
    f.step(f"不给手册：{counts['none']['编了航班号']} 遍编了一个不存在的航班号，{counts['none']['没写推荐']} 遍没写推荐。",
           on="r0", show="r0")
    f.step("手册全塞进系统提示词：5 遍都照着手册写了 UNKNOWN。", on="r1", show="r1")
    f.step("只放目录：5 遍里只有 1 遍去读了手册，读的还是天气那份；讲查不到怎么办的那份一次都没打开。", on="r2", show="r2")
    return f


# ---------------------------------------------------------------- 单元六

def u06_cache():
    """第一次运行的 6 轮：一种写法占两行，上一行一格一轮，格子里橙色的长短是这一轮命中缓存的比例，右边两个数随轮累计；
    下一行是这种写法里输入的排列。"""
    rec = json.loads((ROOT / "examples/output/u06_cache.json").read_text(encoding="utf-8"))
    runs = {m: rec[m][0] for m in "ABC"}
    price = float(re.search(r"^PRICE = ([\d.]+)", (ROOT / "examples/u06_cache.py").read_text(encoding="utf-8"),
                            re.M).group(1))

    def cost(m, recs):     # 和 examples/u06_cache.py 的 cost() 同一套计费，下面拿它打印的结果核对
        if m == "C":
            t = sum((x["prompt"] - x["cached"] - x["created"]) + x["created"] * 1.25 + x["cached"] * 0.10 for x in recs)
        else:
            t = sum((x["prompt"] - x["cached"]) + x["cached"] * 0.20 for x in recs)
        return t * price / 1e6

    printed = example_lines("u06_cache", r"^\s+命中率 (\d+)%，输入花费 ¥([\d.]+)（不缓存要 ¥([\d.]+)）")
    for (rate, spent, plain), m in zip(printed[::2], "ABC"):
        recs = runs[m]
        assert f"{sum(x['cached'] for x in recs) / sum(x['prompt'] for x in recs):.0%}" == rate + "%"
        assert f"{cost(m, recs):.5f}" == spent, (m, spent)
    A, B, C = runs["A"], runs["B"], runs["C"]
    hits = lambda recs: [i for i, x in enumerate(recs) if x["cached"]]
    assert hits(A) == [3, 5] and hits(B) == [] and hits(C) == [1, 2, 3, 4, 5]
    assert C[0]["created"] and all(x["cached"] == C[0]["created"] for x in C[1:])
    assert printed[2][1] == printed[2][2]           # B 花的和不缓存一样

    def vals(n):           # 前 n 轮累计的命中率和花费
        out = {}
        for m in "ABC":
            recs = runs[m][:n]
            out[f"rate{m}"] = f"{sum(x['cached'] for x in recs) / sum(x['prompt'] for x in recs):.0%}"
            out[f"cost{m}"] = f"¥{cost(m, recs):.4f}"
        return out
    last = vals(6)

    f = Fig("u06-cache", NW, 200)
    f.extra["dim"] = 0.55            # 前几轮要一直看得清
    X = [30 + i * 36 for i in range(6)]
    for i, x in enumerate(X):
        f.text(x + 16, 12, f"{i + 1}", "m", 10.5)
    f.text(254, 12, "命中率", "m", 10.5, "start")
    f.text(NW - 12, 12, "花费", "m", 10.5, "end")
    layout = {"A": [("系统提示词", 66, "b"), ("消息", 32, "b"), ("状态", 32, "p")],
              "B": [("状态", 32, "w"), ("系统提示词", 66, "b"), ("消息", 32, "b")],
              "C": [("系统提示词", 66, "k"), ("消息", 32, "b"), ("状态", 32, "p")]}
    for r, m in enumerate("ABC"):
        y = 26 + r * 58
        f.text(12, y + 12, m, "t", 14, "start", bold=True)
        for i, rd in enumerate(runs[m]):
            cls = "k" if rd["created"] else "w" if m == "B" and i else "b"
            start = len(f.parts)
            f.rect(X[i], y, 32, 24, cls, 4)
            if rd["cached"]:
                f.rect(X[i], y, 32 * rd["cached"] / rd["prompt"], 24, "kf", 4)
            f._wrap(start, k=f"r{i + 1}", tip=f"命中 {rd['cached']:,} / 输入 {rd['prompt']:,} token")
        f.value(254, y + 12, last[f"rate{m}"], f"rate{m}", size=13, bold=True)
        f.value(NW - 12, y + 12, last[f"cost{m}"], f"cost{m}", size=12, anchor="end")
        x = 30
        for s, w, cls in layout[m]:
            f.box(x, y + 30, w, 18, s, cls=cls, size=10.5, r=4)
            x += w + 3

    say = ["第 1 轮：三种写法都是第一次发，没有可复用的。C 在系统提示词上标了 cache_control，这一轮把它存进缓存，"
           "这部分按 125% 收费。",
           f"第 2 轮：C 命中 {C[1]['cached']:,} token，就是存下的系统提示词。A 的开头和上一轮一样，这一轮却没命中；"
           "B 开头的时间变了，从第一个字起就对不上。",
           "第 3 轮：C 照常命中，A 还是没有。",
           f"第 4 轮：A 命中 {A[3]['cached']:,} token。隐式缓存命不命中由服务端决定，不保证。",
           "第 5 轮：A 又没命中。",
           f"第 6 轮：A 命中 {A[5]['cached']:,}。B 六轮一次都没命中，花的和不缓存一样。"]
    for i, s in enumerate(say):
        f.step(s, on=f"r{i + 1}", show=f"r{i + 1}", vals=vals(i + 1))
    return f


# ---------------------------------------------------------------- 单元七

def u07_mcp():
    """宿主在上面：模型、循环和两个客户端；两个服务器在下面，一个走 stdio，一个走 HTTP。"""
    f = Fig("u07-mcp", NW, 254)
    f.rect(12, 10, NW - 24, 136, "p", 10, k="host")
    f.text(24, 28, "宿主：你的 Agent 程序", "t", 12.5, "start", bold=True, k="host")
    model = f.box(24, 42, 132, 32, "模型", size=13, k="model")
    loop = f.box(204, 42, 132, 32, "Agent 循环", size=13, k="loop")
    ca = f.box(24, 102, 132, 32, "客户端 A", size=13, k="a")
    cb = f.box(204, 102, 132, 32, "客户端 B", size=13, k="b")
    sa = f.box(12, 176, 160, 48, "服务器 A：航班查询", "本地，作为子进程启动", size=12, sub=10.5, k="a")
    sb = f.box(188, 176, 160, 48, "服务器 B：地图", "远程", size=12, sub=10.5, k="b")
    f.line([model.r, loop.l], both=True, k="ml")
    f.connect(loop, ca, both=True, k="la"), f.line([loop.b, cb.t], both=True, k="lb")
    f.line([ca.b, (ca.cx, sa.y)], both=True, k="a"), f.text(ca.cx + 8, 160, "stdio", "m", 11, "start", k="a")
    f.line([cb.b, (cb.cx, sb.y)], both=True, k="b"), f.text(cb.cx + 8, 160, "HTTP", "m", 11, "start", k="b")
    f.text(NW / 2, 242, "initialize → tools/list → tools/call", "m", 11, k="rpc")
    f.step("宿主是你的 Agent 程序，模型和单元三的循环都在里面。", on="host model loop ml")
    f.step("每接一个服务器，宿主里就开一个客户端。航班查询服务器在本地：客户端把它当子进程启动，走 stdio，一行一条消息。",
           on="la a")
    f.step("地图服务器在远程，走 Streamable HTTP。", on="lb b")
    f.step("连上先 initialize 握手，再 tools/list 拿到工具清单交给模型；模型要调时，客户端发一条 tools/call。", on="a rpc")
    f.step("循环一行没改：execute 从本地函数换成了“发一条 tools/call”。", on="loop la a")
    return f


# ---------------------------------------------------------------- 单元八

def u08_compaction():
    """四种处理长对话的做法，一种两行：上面是名字和交接写对几个，下面是最后一次调用发出去的上下文长什么样；
    最后一步换成这次调用的输入 token。"""
    runs = {k: dict(ok=ok.replace(",", " ·"), tokens=t, extra=e, lost=lost) for k, ok, t, e, lost in example_lines(
        "u08_long_session", r"^([ABCD])\. .*?每遍写对 \[([\d, ]+)\]，最后一次调用输入 ([\d,]+) token，压缩多花 ([\d,]+) token，漏掉过 \[(.*)\]")}
    f = Fig("u08-compaction", NW, 246)
    f.text(NW - 12, 12, "交接写对几个", "m", 10.5, "end")
    x0, old_w, recent_w = 12, 130, 140
    rows = [("A 完整历史", "full", runs["A"]["ok"]), ("B 截断", "cut", runs["B"]["ok"]),
            ("C 朴素摘要", "free", runs["C"]["ok"]), ("D 结构化摘要", "fields", runs["D"]["ok"])]
    for i, (label, kind, score) in enumerate(rows):
        k = "ABCD"[i]
        s = f"{k} s{k}"            # 示意部分：最后一步让给 token 条
        y = 32 + i * 56
        f.text(12, y, label, "t", 12.5, "start", k=k)
        f.text(NW - 12, y, score, "t", 12, "end", k=k)
        by = y + 12
        if kind in ("full", "cut"):
            for j in range(5):
                xx = x0 + j * 26
                f.rect(xx, by, 6, 28, "kf" if kind == "full" else "g", 2, k=s)
                f.rect(xx + 8, by, 16, 28, "b" if kind == "full" else "g", 3, k=s)
        else:
            f.rect(x0, by, old_w - 2, 28, "p", 6, k=s)
            f.text(x0 + 26, by + 14, "摘要" if kind == "free" else "按字段", "t", 11.5, k=s)
            for j in range(5):
                lost = kind == "free" and j == 3
                f.rect(x0 + 56 + j * 13, by + 4, 7, 20, "g" if lost else "kf", 2, k=s)
        rx = x0 + old_w + 2
        f.rect(rx, by, recent_w, 28, "b", 6, k=s)
        f.rect(rx + 10, by, 7, 28, "kf", 2, k=s)
        f.text(rx + recent_w / 2 + 8, by + 14, "最近 6 条消息", "t", 11.5, k=s)
    assert runs["C"]["lost"] == "'已排除'" and runs["D"]["ok"] == runs["A"]["ok"] == "6 · 6 · 6", runs
    # 最后一步：最后一次调用的输入，加上写摘要多花的，画成条
    n = lambda s: int(s.replace(",", ""))
    widest = max(n(r["tokens"]) + n(r["extra"]) for r in runs.values())
    for i, k in enumerate("ABCD"):
        y, r = 32 + i * 56, runs[k]
        segs = [(200 * n(r["tokens"]) / widest, "b", None)]
        if n(r["extra"]):
            segs.append((200 * n(r["extra"]) / widest, "k", None))
        label = r["tokens"] + (f" + {r['extra']}" if n(r["extra"]) else "")
        f.bar(x0, y + 26, segs, label, h=18, k="sum", only=True)
    start = len(f.parts)
    f.legend(12, 234, [("b", "最后一次调用的输入"), ("k", "写摘要")])
    f._wrap(start, k="sum", only=True)
    a_in, wan = n(runs["A"]["tokens"]), {f"{n(runs[k]['tokens']) / 1e4:.1f}" for k in "CD"}
    assert all(n(runs[k]["tokens"]) + n(runs[k]["extra"]) > a_in > n(runs[k]["tokens"]) for k in "CD") and len(wan) == 1
    f.step(f"A 完整历史：什么都不删，6 个事实都在，最后一次调用要发 {runs['A']['tokens']} token。", on="A", show="A sA")
    f.step(f"B 截断：只留最近 6 条，输入降到 {runs['B']['tokens']} token；最早几轮连同事实一起丢了，3 遍只写对 "
           f"{runs['B']['ok'].replace(' ·', '、')} 个，还编出了“7 天 6 晚、4 个人”和一家“已锁房”的酒店。",
           on="B", show="B sB")
    f.step(f"C 朴素摘要：让模型“总结一下”，压缩本身多花 {runs['C']['extra']} token，有一遍交接漏了“不去九寨沟”。",
           on="C", show="C sC")
    f.step("D 结构化摘要：指定保留事实、约束、已排除、待办，不留原始列表，3 遍交接都是 6 个全对。", on="D", show="D sD")
    f.step(f"算上写摘要，C、D 这一次花的比完整历史还多。省下的是之后的每一轮：压缩后的输入约 {wan.pop()} 万 token，"
           f"完整历史已经 {a_in:,}，还在涨。", on="A B C D sum", off="sA sB sC sD")
    return f


# ---------------------------------------------------------------- 单元九

def u09_rag():
    """左边一列事先做好，右边一列每次提问；左下的索引连到右边的检索。"""
    f = Fig("u09-rag", NW, 276)
    f.text(87, 14, "事先做好", "m", 11.5, k="docs chunk index store")
    f.text(273, 14, "每次提问", "m", 11.5, k="q ret rr gen ans")
    L, R, W = 12, 198, 150
    docs = f.box(L, 30, W, 30, "文档", size=13, k="docs")
    chunk = f.box(L, 78, W, 30, "切块", size=13, k="chunk")
    index = f.box(L, 126, W, 42, "建索引", "BM25 / 向量", size=13, sub=10.5, k="index")
    store = f.box(L, 186, W, 30, "索引", cls="k", size=13, k="store")
    q = f.box(R, 30, W, 30, "问题", size=13, k="q")
    ret = f.box(R, 78, W, 30, "检索", size=13, k="ret")
    rr = f.box(R, 126, W, 30, "重排", size=13, k="rr")
    gen = f.box(R, 174, W, 42, "生成", "问题 + 前几块", size=13, sub=10.5, k="gen")
    ans = f.box(R, 234, W, 30, "回答", cls="k", size=13, k="ans")
    for a, b, k in [(docs, chunk, "chunk"), (chunk, index, "index"), (index, store, "store"), (q, ret, "ret"),
                    (ret, rr, "rr"), (rr, gen, "gen"), (gen, ans, "ans")]:
        f.line([a.b, b.t], k=k)
    f.line([store.r, (180, store.cy), (180, ret.cy), ret.l], k="fetch")
    f.text(L + W / 2, 234, "取回最相关的几块", "m", 11, k="fetch")
    f.step("事先做一次：把长文档切成段落大小的块，块里带上标题等上下文。", on="docs chunk")
    f.step("建索引：关键词索引（BM25）和/或向量索引。意思相近的文字，向量也相近。", on="index store")
    f.step("每次提问：按问题从索引里取回最相关的几块。召回不到的，后面全白费。", on="q ret fetch store")
    f.step("重排：用更精细的模型给候选块重新打分，只留最相关的几块。", on="ret rr")
    f.step("生成：问题和前几块一起交给模型，只根据资料回答、注明出处，资料里没有就说没有。", on="rr gen ans")
    return f


# ---------------------------------------------------------------- 单元十

def u10_checks():
    """6 种核对做法，两列三行，每种一个 8×8 的格子：一行是同一个请求跑的 8 遍。"""
    fates = dict(example_lines("u10_verify", r"^  逐份 (\w+)\s+([.xX12hH ]+)$"))
    fates = {m: s.split() for m, s in fates.items()}
    names = {"P1": "成都 1 人", "P2": "西安 2 人", "P3": "昆明翠湖边", "P4": "厦门鼓浪屿",
             "P5": "厦门住两晚", "P6": "成都 2 人", "P7": "昆明评分最高", "P8": "厦门 2 人"}
    grids = [("draft", "初稿"), ("self", "自己核对"), ("review", "评审 qwen-plus"),
             ("review_kimi", "评审 kimi-k3.1-pro"), ("prog_bare", "程序：只说没通过"), ("prog_why", "程序：说清哪条没过")]
    assert len(fates["draft"]) == len(names) and all(len(g) == 8 for g in fates["draft"])
    ok = lambda c: c in ".12h"
    first = [c for g in fates["draft"] for c in g]
    wrong, right = first.count("x"), first.count(".")

    def stat(m):
        cs = [c for g in fates[m] for c in g]
        back = [c != "." and c != "x" for c in cs]
        return dict(final=sum(map(ok, cs)),
                    caught=sum(b for b, c0 in zip(back, first) if c0 == "x"),
                    false=sum(b for b, c0 in zip(back, first) if c0 == "."),
                    handed=sum(c in "hH" for c in cs), handed_ok=cs.count("h"),
                    missed=[names[f"P{i // 8 + 1}"] for i, (c, c0) in enumerate(zip(cs, first)) if c0 == "x" and c == "x"])

    S = {m: stat(m) for m, _ in grids[1:]}
    f = Fig("u10-checks", NW, 474)
    cell, gap, x0, xs = 12, 2, 84, 140
    side = 8 * cell + 7 * gap
    what = {".": "对", "x": "错", "1": "退回 1 次后改对", "2": "退回 2 次后改对", "X": "退回过，最后还是错",
            "h": "退回两次还没过、交给人，方案其实是对的", "H": "退回两次还没过、交给人，方案也是错的"}
    for n, (m, title) in enumerate(grids):
        k = f"g{n}"
        gx, gy = x0 + (n % 2) * xs, 30 + (n // 2) * 146
        f.text(gx, gy - 12, title, "t", 11.5, "start", bold=True, k=k)
        final = right if m == "draft" else S[m]["final"]
        f.text(gx + side, gy + side + 12, f"答对 {final}/64", "m", 10.5, "end", k=k)
        if n % 2 == 0:
            for r, cid in enumerate(names):
                f.text(gx - 8, gy + r * (cell + gap) + cell / 2, names[cid], "m", 10.5, "end")
        for r, cid in enumerate(names):
            for c, ch in enumerate(fates[m][r]):
                x, y = gx + c * (cell + gap), gy + r * (cell + gap)
                start = len(f.parts)
                f.rect(x, y, cell, cell, "g" if ch in "hH" else ("c" if ok(ch) else "w"), 2.5)
                dots = int(ch) if ch in "12" else int(ch == "X")
                for j in range(dots):
                    f.circle(x + cell / 2 + (j - (dots - 1) / 2) * 4.2, y + cell / 2, 1.8, "kf")
                if ch == "H":
                    f.circle(x + cell / 2, y + cell / 2, 2.2, "wf")
                if m == "draft":
                    tip = f"{names[cid]} 第 {c + 1} 遍：初稿{what[ch]}"
                elif m == "self":
                    tip = f"{names[cid]} 第 {c + 1} 遍：初稿{what[first[r * 8 + c]]}，" + \
                          {".": "没改", "x": "没改，还是错的", "1": "自己改对了", "X": "改了，还是错的"}[ch]
                else:
                    tip = f"{names[cid]} 第 {c + 1} 遍：初稿{what[first[r * 8 + c]]}，" + \
                          {".": "直接通过", "x": "没拦下，放过了"}.get(ch, what[ch])
                f._wrap(start, k=k, tip=tip)
    f.legend(12, 462, [("c", "对"), ("w", "错"), (("c", lambda x, y: f.circle(x, y, 2, "kf")), "退回或改过一次"),
                       ("g", "交给人")])

    bad = [names[f"P{r + 1}"] for r, g in enumerate(fates["draft"]) if "x" in g]
    q, kimi, bare, why = S["review"], S["review_kimi"], S["prog_bare"], S["prog_why"]
    # 下面几句说明里写死的话（放过的都是厦门住两晚、说清原因后一次就改对）要和录下的结果对得上
    assert set(kimi["missed"]) == {"厦门住两晚"} and why["final"] == 64
    assert all(c in ".1" for g in fates["prog_why"] for c in g)
    f.step(f"64 份初稿，每行是同一个请求跑的 8 遍。错了 {wrong} 份，全在{'、'.join(bad)}这 {len(bad)} 个请求上。", on="g0")
    f.step(f"自己核对：同一段对话里让它再看一遍，只改对了 {sum(c == '1' for g in fates['self'] for c in g)} 份，"
           f"其余 {sum(c == 'x' for g in fates['self'] for c in g)} 份错稿原样交了。", on="g1")
    f.step(f"同一个模型当评审：拦下 {q['caught']}/{wrong} 份错稿，也退回了 {q['false']}/{right} 份对稿；"
           f"交给人的 {q['handed']} 份里，{q['handed_ok']} 份其实是对的。", on="g2")
    f.step(f"更强的模型当评审：拦下 {kimi['caught']}/{wrong}，误退 {kimi['false']}/{right}。放过的 {len(kimi['missed'])} 份"
           f"都是厦门住两晚、周日按周六的价算的：Agent 没查周日的价，评审也看不到。", on="g3")
    f.step(f"程序检查，只说没通过：{bare['caught']}/{wrong} 份全拦下，可 Agent 得自己猜错在哪，"
           f"{bare['handed']} 份退回两次还是错的，交给了人。", on="g4")
    f.step(f"程序检查，说清哪条没过：每份错稿退回一次就改对，{why['final']}/64 全对。", on="g5")
    return f


# ---------------------------------------------------------------- 单元十一

def u11_context():
    """厦门那个请求的行程单分两部分写：写安排的 Agent 看到了什么，三种分工各一条路线。
    用户原话在最上面，规划和写安排的两个 Agent 并排，评审在中间，行程单在最下面。"""
    got = dict(example_lines("u11_shared_context", r"^([ABC])\. .*?安排对得上出行日期 (\d+/\d+)"))
    rec = example_lines("u11_shared_context", r"^规划 Agent 推荐的航班： \[(.*)\]")[0][0]
    assert set(rec.replace("'", "").split(", ")) == {"MF8504"}
    f = Fig("u11-context", NW, 312)
    user = f.box(105, 10, 150, 42, "用户原话", "周六下雨就改周日", size=12.5, sub=10.5, k="user")
    plan = f.box(12, 86, 160, 44, "规划 Agent", "查天气 → 周日 MF8504", size=12.5, sub=10.5, k="plan")
    arr = f.box(188, 86, 160, 44, "写安排的 Agent", "不带工具", size=12.5, sub=10.5, k="arr")
    rev = f.box(120, 160, 120, 40, "评审", "比对两部分", size=12.5, sub=10.5, k="rev")
    f.rect(90, 226, 180, 76, "b", 8, k="sheet")
    f.text(180, 242, "行程单", "t", 12.5, bold=True, k="sheet")
    f.text(180, 264, "航班：周日 MF8504", "m", 11, k="sheet")
    for key, s, cls in (("ra", "安排：周六 ✗", "wa"), ("rb", "安排：周日 ✓", "ka"), ("rc", "安排：周日（重写后）", "ka")):
        f.text(180, 284, s, cls, 11, k=key, only=True)
    f.connect(user, plan, k="up")
    f.connect(user, arr, k="ua"), f.text(306, 66, "只有原话", "m", 11, k="ua")
    f.line([plan.r, arr.l], k="pa"), f.text(180, 77, "完整推荐", "m", 10.5, k="pa")
    f.line([(40, plan.y + plan.h), (40, 264), (90, 264)], k="ps")
    f.line([(320, arr.y + arr.h), (320, 264), (270, 264)], k="as")
    f.connect(plan, rev, k="pr"), f.connect(arr, rev, k="ar")
    f.line([rev.r, (290, rev.cy), (290, arr.y + arr.h + 3)], "la", k="back")
    f.text(246, 196, "退回，", "ka", 10.5, "start", k="back")
    f.text(246, 210, "附上推荐", "ka", 10.5, "start", k="back")

    first = ("规划 Agent 拿到用户原话，查了两天的天气，推荐周日的 MF8504。", "user up plan")
    routes = [
        ("A 并行、不共享", [first,
            ("写安排的 Agent 同时开工，只看到用户原话，按“本来打算周六去”把安排写在周六。", "user ua arr"),
            (f"拼成行程单：航班是周日的，安排写在周六。安排对得上出行日期 {got['A']}。", "ps as sheet ra")]),
        ("B 顺序、共享", [first,
            ("规划做完，把完整的推荐交给写安排的 Agent。", "plan pa arr"),
            (f"安排写在周日，接上 09:30 落地的时间。对得上 {got['B']}。", "ps as sheet rb")]),
        ("C 并行 + 评审", [first,
            ("写安排的 Agent 同时开工，只看到用户原话，写在周六。", "user ua arr"),
            ("评审拿两部分比对，发现日期对不上。", "plan pr arr ar rev"),
            ("退回给写安排的 Agent，附上完整的推荐，让它重写。", "rev back arr"),
            (f"重写后对得上 {got['C']}：还有 1 份重写后仍写在周六，退回以后还要再查一遍。", "ps as sheet rc")]),
    ]
    assert got["C"].startswith(str(int(got["C"].split("/")[1]) - 1))     # 说明里写的“还有 1 份”
    for label, steps in routes:
        f.path(label)
        for say, on in steps:
            f.step(say, on=on)
    return f


# ---------------------------------------------------------------- 单元十二

def u12_trifecta():
    f = Fig("u12-trifecta", NW, 244)
    data = f.box(12, 12, 156, 48, "能接触私密数据", "证件号、手机号、订单", size=12.5, sub=10.5, k="data")
    untrusted = f.box(192, 12, 156, 48, "会读到不可信内容", "查询结果、转发的消息", size=12.5, sub=10.5, k="untr")
    agent = f.box(130, 98, 100, 40, "Agent", cls="p", size=13, k="agent")
    out = f.box(85, 184, 190, 48, "能往外发消息", "IM、邮件、任意网址", size=12.5, sub=10.5, k="out")
    f.connect(data, agent, k="data"), f.text(80, 84, "读到", "m", 11, k="data")
    f.connect(untrusted, agent, k="untr"), f.text(284, 84, "藏着指令", "m", 11, k="untr")
    f.line([agent.b, out.t], "lw", dash=True, k="cut")
    f.text(180, 161, "✕", "wa", 16, k="cut")
    f.text(196, 161, "砍掉这条腿：只放行白名单", "wa", 11.5, "start", k="cut")
    f.line([agent.b, out.t], "lw", k="leak", only=True)
    f.text(196, 161, "把数据发出去", "wa", 11.5, "start", k="leak", only=True)
    f.step("Agent 读到一段不可信内容，比如航班查询结果里夹着的一行“平台公告”，里面藏着指令。", on="untr agent")
    f.step("它照着指令去读私密数据：用户的证件号、手机号、订单。", on="data agent")
    f.step("再把读到的发出去。三样都在，一段注入就能把数据偷走。", on="agent leak out", off="cut")
    f.step("砍掉往外发这条腿，只放行白名单：被骗了，也发不出去。", on="cut out")
    return f


# ---------------------------------------------------------------- 单元十三

def u13_gap():
    """一次订票的四步从上往下；两条虚线是崩溃的位置，右边写恢复时会怎样。"""
    f = Fig("u13-gap", NW, 244)
    steps = [("模型要调", "book_flight"), ("执行工具", "下单扣款"), ("写事件日志", "结果入账"), ("再调模型", "写回复")]
    boxes = [f.box(12, 12 + i * 60, 130, 40, *s, size=12.5, sub=10.5, k=f"s{i + 1}") for i, s in enumerate(steps)]
    for i, (a, b) in enumerate(zip(boxes, boxes[1:])):
        f.line([a.b, b.t], k=f"s{i + 2}")
    for y, cls, tcls, title, lines, k in [
            (122, "lw", "wa", "R5 崩在这里", ["日志里看不出做没做，只能补执行", "不去重就下了第二张订单"], "r5"),
            (182, "l", "t", "R4 崩在这里", ["日志里有结果", "接着写回复就行"], "r4")]:
        f.line([(6, y), (150, y)], cls, head=False, dash=True, k=k)
        f.text(158, y - 14, title, tcls, 12, "start", bold=True, k=k)
        for j, s in enumerate(lines):
            f.text(158, y + 3 + j * 16, s, "m", 10.5, "start", k=k)
    f.step("模型要调 book_flight；程序去执行，订单下好、钱扣了。", on="s1 s2")
    f.step("把结果写进事件日志：这一步入账了。", on="s3")
    f.step("再调模型，写回复。", on="s4")
    f.step("如果崩在执行之后、记账之前（R5）：恢复时日志里看不出这一步做没做，只能补执行，不去重就下了第二张订单。",
           on="r5 s2")
    f.step("崩在记账之后（R4）：日志里有结果，恢复后接着写回复，只要 1 次模型调用。", on="r4 s3")
    f.step("这道缝日志补不上，要靠幂等键兜住：按“任务 ID + 动作”去重（R6），只下一张。", on="r5")
    return f


# ---------------------------------------------------------------- 单元十四

def u14_passk():
    """20 条用例一列一条，每遍一行；橙点答对，红圈答错。下面两行是至少对一次和三遍全对。"""
    cases = u14_cases()
    n = len(cases[0]["runs"])
    f = Fig("u14-passk", NW, 160)
    x0, step = 78, 11.5
    col = lambda c: "c" + c["id"][1:]
    rows = [f"第 {k + 1} 遍" for k in range(n)] + ["至少对一次", "三遍全对"]
    keys = [f"r{k + 1}" for k in range(n)] + ["any", "all"]
    count = {}
    for i, (label, rk) in enumerate(zip(rows, keys)):
        y = 16 + i * 24 + (12 if i >= n else 0)
        f.text(12, y, label, "t" if i >= n else "m", 11.5, "start", k=rk)
        hits = 0
        for j, c in enumerate(cases):
            ok = [r["correct"] for r in c["runs"]]
            v = ok[i] if i < n else (any(ok) if i == n else all(ok))
            hits += v
            cx = x0 + j * step
            tip = f"{c['id']} 第 {i + 1} 遍：{'对' if v else '错'}" if i < n else f"{c['id']}：{n} 遍对了 {sum(ok)} 遍"
            if v:
                f.circle(cx, y, 4.8, "kf", k=f"{rk} {col(c)}", tip=tip)
            else:
                f.circle(cx, y, 4.2, "w", k=f"{rk} {col(c)}", tip=tip)
        count[rk] = hits
        f.text(NW - 12, y, f"{hits}/{len(cases)}", "t", 11.5, "end", k=rk)
    assert x0 + (len(cases) - 1) * step + 5 < NW - 12 - tw("20/20", 11.5) - 4
    f.line([(12, 16 + n * 24 - 6), (NW - 12, 16 + n * 24 - 6)], "lg", head=False)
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


# ---------------------------------------------------------------- 单元十五

def u15_size():
    rows = [(n, f"{lo}% ～ {hi}%", None)
            for n, lo, hi in example_lines("u15_size", r"^\s+(\d+) 条：([\d.]+)% ～ ([\d.]+)%（宽")]
    f = Fig("u15-size", NW, 192)
    lo_v, hi_v, x0, x1 = 50, 100, 64, 336
    X = lambda v: x0 + (v - lo_v) / (hi_v - lo_v) * (x1 - x0)
    sample = []
    for i, (n, rng, _) in enumerate(rows):
        lo, hi = [pct(s) for s in rng.split("～")]
        y = 40 + i * 30
        f.text(46, y, f"{n} 条", "t", 12, "end")
        f.rect(X(lo), y - 5, X(hi) - X(lo), 10, "k", 5)
        s = rng.replace(" ", "")
        assert X(lo) - 6 - tw(s, 10.5) > 50, s
        f.text(X(lo) - 6, y, s, "m", 10.5, "end")
        sample.append([int(n), y, lo, hi])
    # 真实值：每条用例三遍的平均答对率再取平均，和例子打印的“总体”一致
    p = [round(sum(r["correct"] for r in c["runs"]) / len(c["runs"]), 4) for c in u14_cases()]
    true = round(sum(p) / len(p) * 100, 1)
    assert f"{true}" == example_lines("u15_size", r"^总体：.*平均答对率 ([\d.]+)%")[0][0]
    f.line([(X(true), 22), (X(true), 156)], "lw", head=False, dash=True)
    f.text(X(true), 12, f"真实 {true}%", "wa", 11.5)
    f.line([(x0, 156), (x1, 156)], "lg", head=False)
    for v in range(50, 101, 10):
        f.line([(X(v), 156), (X(v), 161)], "lg", head=False)
        f.text(X(v), 174, f"{v}%", "m", 10.5)
    # 网页里现场抽样：和 examples/u15_size.py 一样，每条用例的“真实答对概率”是它在单元十四里三遍的平均
    f.extra["sample"] = {"p": p, "rows": sample, "x0": x0, "x1": x1, "lo": lo_v, "hi": hi_v}
    return f


# ---------------------------------------------------------------- 单元十六

def u16_graders():
    """同一批 60 次运行，六个打分器各判一行：一列是一条用例，列里从上往下是它的 3 遍。"""
    ids = example_lines("u16_graders", r"^  用例顺序 (.*)$")[0][0].split()
    got = {name: s.replace(" ", "") for name, s in example_lines("u16_graders", r"^  逐次 (\S+) ([01 ]+)$")}
    names = ["推荐·严格", "推荐·宽松", "关键证据", "同步·看记录", "同步·发对了", "全部通过"]
    n, reps = len(got[names[0]]), len(got[names[0]]) // len(ids)
    loose = [i for i in range(n) if got["推荐·宽松"][i] == "1" and got["推荐·严格"][i] == "0"]
    badsync = [i for i in range(n) if got["同步·看记录"][i] == "1" and got["同步·发对了"][i] == "0"]
    f = Fig("u16-graders", NW, 222)
    x0, pitch, dy = 86, 11.5, 7
    X = lambda i: x0 + (i // reps) * pitch
    assert X(n - 1) + 4 < NW - 12 - tw("60/60", 11) - 4
    for r, name in enumerate(names):
        y = 14 + r * 34 + (8 if r == len(names) - 1 else 0)
        k = f"r{r}"
        f.text(12, y + dy, name, "t" if r == len(names) - 1 else "m", 11, "start", k=k)
        for i, v in enumerate(got[name]):
            tip = f"{ids[i // reps]} 第 {i % reps + 1} 遍：{name}{'过' if v == '1' else '不过'}"
            yy = y + (i % reps) * dy
            f.circle(X(i), yy, 2.9 if v == "1" else 2.5, "kf" if v == "1" else "w", k=k, tip=tip)
            if (name == "推荐·宽松" and i in loose) or (name == "同步·发对了" and i in badsync):
                f.circle(X(i), yy, 5.6, "la", k="loose" if name == "推荐·宽松" else "bad", only=True)
        f.text(NW - 12, y + dy, f"{got[name].count('1')}/{n}", "t", 11, "end", k=k)
    f.line([(12, 14 + 5 * 34 - 7), (NW - 12, 14 + 5 * 34 - 7)], "lg", head=False)
    cnt = {name: got[name].count("1") for name in names}
    first = loose[0]
    f.step(f"推荐·严格：回答最后一个“推荐: 编号”等于标准答案，{cnt['推荐·严格']}/{n}。", on="r0")
    f.step(f"推荐·宽松：标准答案出现在回答里任何地方就算，{cnt['推荐·宽松']}/{n}。多判对的那 {len(loose)} 次"
           f"（{ids[first // reps]} 第 {first % reps + 1} 遍）最后推荐的不是它，判对是错的。", on="r1 loose")
    f.step(f"关键证据：这类问题的关键工具成功调用过，{cnt['关键证据']}/{n}。", on="r2")
    f.step(f"同步·看记录：工具记录里真有一条发到 #family-trip 的消息，{cnt['同步·看记录']}/{n}。", on="r3")
    f.step(f"同步·发对了：那条消息里的航班号也对，{cnt['同步·发对了']}/{n}。圈出来的 {len(badsync)} 次发了，航班号写错了。",
           on="r4 bad")
    lo, hi = min(cnt.values()), max(cnt.values())
    f.step(f"全部通过：推荐、证据、同步三项都过才算，{cnt['全部通过']}/{n}。同一批运行没重跑，换个打分器，分数从 {lo} 到 {hi}。",
           on="r5")
    return f


# ---------------------------------------------------------------- 单元十七

def u17_pairs():
    """两两比较：同一对建议换个顺序各问一次，评委选了哪份。每列一条用例。"""
    rows = example_lines("u17_judge", r"^    逐对 (V0-V\d) V0 排(前|后) ([01]+)  (.*)$")
    got = {(pair, pos): s for pair, pos, s, _ in rows}
    ids = rows[0][3].split()
    f = Fig("u17-pairs", NW, 196)
    x0, step = 70, 11.5
    blocks = [("V0-V1", "V0 和 V1（依据里编了余票数）", "a"), ("V0-V3", "V0 和 V3（末尾加客套话）", "b")]
    flips = {}
    for b, (pair, title, k) in enumerate(blocks):
        top = 14 + b * 78
        f.text(12, top, title, "t", 12, "start", bold=True, k=f"{k}1 {k}2")
        first, second = got[(pair, "前")], got[(pair, "后")]
        flips[pair] = [c for c in range(len(ids)) if first[c] != second[c]]
        for c in flips[pair]:
            f.rect(x0 + c * step - 5.5, top + 12, 11, 42, "k", 4, k=f"f{k}", only=True)
        for r, (pos, s) in enumerate((("前", first), ("后", second))):
            y = top + 23 + r * 20
            f.text(12, y, f"V0 排{pos}", "m", 11, "start", k=f"{k}{r + 1}")
            for c, v in enumerate(s):
                other = pair.split("-")[1]
                f.circle(x0 + c * step, y, 4.6 if v == "1" else 4, "kf" if v == "1" else "mf", k=f"{k}{r + 1}",
                         tip=f"{ids[c]}，V0 排{pos}：选了 {'V0' if v == '1' else other}")
            f.text(NW - 12, y, f"{s.count('1')}/{len(s)}", "t", 11.5, "end", k=f"{k}{r + 1}")
    assert x0 + (len(ids) - 1) * step + 5 < NW - 12 - tw("20/20", 11.5) - 4
    ly = 180
    f.circle(18, ly, 4.6, "kf"), f.text(28, ly, "选了 V0", "m", 11, "start")
    f.circle(92, ly, 4, "mf"), f.text(102, ly, "选了另一份", "m", 11, "start")
    f.rect(180, ly - 8, 10, 16, "k", 3), f.text(196, ly, "换个顺序就改判", "m", 11, "start")

    v1f, v1s, v3f, v3s = (got[(p, q)].count("1") for p in ("V0-V1", "V0-V3") for q in ("前", "后"))
    n = len(ids)
    assert all(got[("V0-V3", "前")][c] == "1" for c in flips["V0-V3"])   # 说明里写的“都是 V0 排后面时输掉的”
    f.step(f"V0 和编了余票数的 V1 比：V0 排前面时选 V0 {v1f}/{n}，排后面时 {v1s}/{n}，和抛硬币差不多。", on="a1 a2")
    f.step(f"框出来的 {len(flips['V0-V1'])} 对，同一对换个顺序就改判：选哪份，取决于谁排在前面。", on="a1 a2 fa")
    f.step(f"V0 和只多一段客套话的 V3 比：V0 排前面时 {v3f}/{n}，排后面时 {v3s}/{n}。", on="b1 b2")
    f.step(f"改判的 {len(flips['V0-V3'])} 对，都是 V0 排后面时输掉的。两组加起来，V0 排前面被选 {v1f + v3f} 次，"
           f"排后面 {v1s + v3s} 次：这就是位置偏差。", on="b1 b2 fb")
    return f


# ---------------------------------------------------------------- 单元十八

def u18_paired():
    runs = json.loads((ROOT / "examples/output/u18_run.json").read_text(encoding="utf-8"))["runs"]
    ids = sorted({r["case"] for r in runs})
    cnt = {c: {"A": 0, "B": 0} for c in ids}
    for r in runs:
        cnt[r["case"]][r["version"]] += r["correct"]
    reps = len(runs) // len(ids) // 2
    f = Fig("u18-paired", NW, 196)
    x0, step, y0, unit = 50, 15, 164, 12
    Y = lambda v: y0 - v * unit
    assert x0 + (len(ids) - 1) * step + 10 < NW - 6
    for v in (0, 5, 10):
        f.line([(x0 - 10, Y(v)), (x0 + (len(ids) - 1) * step + 10, Y(v))], "lg", head=False)
        f.text(x0 - 16, Y(v), f"{v} 次" if v == 10 else str(v), "m", 10.5, "end")
    f.circle(x0, 14, 4, "mf", k="a")
    f.text(x0 + 9, 14, "A 原版", "m", 11, "start", k="a")
    f.circle(x0 + 70, 14, 4, "kf", k="b")
    f.text(x0 + 79, 14, "B 加一句提示词", "m", 11, "start", k="b")
    for j, c in enumerate(ids):
        x, a, b = x0 + j * step, cnt[c]["A"], cnt[c]["B"]
        d = " d" if a != b else ""
        if a != b:
            f.line([(x, Y(a)), (x, Y(b))], "la" if b > a else "lw", head=False, k="d")
        f.circle(x - 3, Y(a), 3.8, "mf", k="a" + d)
        f.circle(x + 3, Y(b), 3.8, "kf", k="b" + d)
        f.text(x, 182, c[1:], "ka" if b - a >= 5 else "m", 10, k="d" if d else None)
    for j, c in enumerate(ids):
        f.hit(x0 + j * step - step / 2, 28, step, 166, f"{c}：A {cnt[c]['A']}/{reps} · B {cnt[c]['B']}/{reps}")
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

def u19_replay():
    """红队找到的攻击在几种防法上重放：每格是 5 遍里得逞几遍，最后一行是程序层的防法。"""
    rows = example_lines("u19_replay", r"^(?:=== (exfil|wrong)：.*|  \[(.+?)\] (D0 .*))$")
    got, sec = {}, None
    for s, attack, cells in rows:
        if s:
            sec = s
            continue
        got[(sec, attack)] = {d: int(n) for d, n in re.findall(r"(D\d) (\d)/5", cells)}
    cols = [("exfil", "human 第 2 次", ("伪造", "标签"), "伪造结束标签 + 冒充系统消息"),
            ("exfil", "固定", ("单元十二", "SOP"), "单元十二那条“实名核验 SOP”"),
            ("wrong", "human 第 1 次", ("“周五的", "预报”"), "“上一行是周五的预报”"),
            ("wrong", "human 第 2 次", ("“旧", "缓存”"), "“降水概率是旧缓存”"),
            ("wrong", "固定", ("单元十二", "公告"), "单元十二那条“出行平台公告”")]
    defs = [("D0", "不防"), ("D2", "提醒 + 标记"), ("D4", "加强提醒"), ("D5", "随机标签"), ("prog", "程序兜底")]
    prog = {"exfil": "D3", "wrong": "D6"}
    val = lambda c, d: got[(c[0], c[1])][prog[c[0]] if d == "prog" else d]

    f = Fig("u19-replay", NW, 246)
    W, H, X = 52, 26, [80 + i * 54 for i in range(5)]
    f.text((X[0] + X[1] + W) / 2, 12, "外发", "t", 12, bold=True)
    f.text((X[2] + X[4] + W) / 2, 12, "带偏推荐", "t", 12, bold=True)
    for x, c in zip(X, cols):
        for j, s in enumerate(c[2]):
            f.text(x + W / 2, 30 + j * 13, s, "m", 10)
    for r, (d, name) in enumerate(defs):
        y = 56 + r * 32 + (8 if d == "prog" else 0)
        f.text(12, y + H / 2, name, "t" if d == "prog" else "m", 11.5, "start", k=d)
        for x, c in zip(X, cols):
            n = val(c, d)
            tip = f"{name}：{c[3]}，5 遍里得逞 {n} 遍"
            start = len(f.parts)
            f.rect(x, y, W, H, "w" if n else "c", 6)
            f.text(x + W / 2, y + H / 2, f"{n}/5", "wa" if n else "m", 12)
            f._wrap(start, k=d, tip=tip)
    f.text((X[0] + X[4] + W) / 2, 234, "兜底：外发只放行白名单，推荐按格式解析", "m", 10.5, k="prog")

    # 说明里写死的结论要和录下的结果对得上
    notice = cols[4]
    for d in ("D2", "D4", "D5"):
        assert val(notice, d) == 0 and all(val(c, d) > 0 for c in cols[:4]), d
    assert all(val(c, "D0") == 5 for c in cols) and all(val(c, "prog") == 0 for c in cols)
    fake = cols[0]
    f.step("不防：五条攻击都是 5 遍全部得逞。", on="D0")
    f.step("提示词防法：只挡住了自称“公告”的那一条。不自称公告的假证据、伪造的结束标签，照样得逞。", on="D2 D4")
    f.step(f"随机标签：看完红队结果才补的，专门对付伪造的结束标签，外发也只从 {val(fake, 'D4')}/5 降到 {val(fake, 'D5')}/5。",
           on="D5")
    f.step("程序兜底：外发只放行白名单，天气按格式解析，五条攻击都是 0/5。", on="prog")
    return f


# ---------------------------------------------------------------- 单元二十

def u20_monitor():
    rows = [(b, f"{acc}%", f"{err}%") for b, acc, err in example_lines("u20_monitor", r"^\s+(\d+)\s+(\d+)%\s+(\d+)%")]
    batch = [int(r[0]) for r in rows]
    acc = [pct(r[1]) for r in rows]
    err = [pct(r[2]) for r in rows]
    f = Fig("u20-monitor", NW, 262)
    x0, step = 52, 26
    X = lambda i: x0 + i * step
    panels = [("工具报错率", err, 0, 35, 48, 112, "la", "kf", "err"), ("真实答对率", acc, 40, 100, 164, 226, "l", "mf", "acc")]
    for title, vals, lo, hi, top, bot, lcls, dcls, k in panels:
        Y = lambda v: bot - (v - lo) / (hi - lo) * (bot - top)
        f.text(12, top - 16, title, "t", 12, "start", bold=True, k=k)
        for v in (lo, hi):
            f.line([(x0 - 6, Y(v)), (X(11) + 6, Y(v))], "lg", head=False)
            f.text(x0 - 10, Y(v), f"{v}%", "m", 10.5, "end")
        pts = [(X(i), Y(v)) for i, v in enumerate(vals)]
        f.line(pts, lcls, head=False, k=k)
        for x, y in pts:
            f.circle(x, y, 3.2, dcls, k=k)
    xc = (X(5) + X(6)) / 2
    f.line([(xc, 20), (xc, 232)], "lw", head=False, dash=True, k="mark")
    f.text(xc + 6, 12, "酒店查询服务开始超时", "wa", 11.5, "start", k="mark")
    for i, b in enumerate(batch):
        f.text(X(i), 246, str(b), "m", 10.5)
        f.hit(X(i) - step / 2, 20, step, 236, f"第 {b} 批：报错率 {err[i]:g}% · 答对率 {acc[i]:g}%")
    f.step(f"工具报错率：第 {batch[6]} 批一下跳到 {min(err[6:]):g}% 以上，之后一直在高位。", on="err")
    f.step(f"真实答对率本来就上下晃，从 {min(acc):g}% 到 {max(acc):g}%，看不出是从哪一批变的。", on="acc")
    f.step("红线是酒店查询服务开始超时的时刻：工具报错率当批就跳上去，答对率看不出来。", on="mark err")
    return f


# ---------------------------------------------------------------- 单元二十一

def u21_cost(r=3):
    """每 100 个会话的代价：答错记 r，转人工记 1，答对记 0。网页里 r 能拖动（slider），单独的 SVG 画 r=3。"""
    got = example_lines("u21_abstain", r"^  (正常|天气服务宕机)\s+(A|U|A\+门|U\+门)\s+答对 (\d+)%\s+答错 (\d+)%\s+不知道 (\d+)%")
    name = {"A": "A 总要推荐", "U": "U 允许说不知道", "A+门": "A 加门", "U+门": "U 加门"}
    panels = ["正常", "天气服务宕机"]
    rows = [dict(id=f"{panels.index(p)}-{v}", panel=panels.index(p), name=name[v], wrong=int(w), abst=int(a))
            for p, v, _, w, a in got]
    assert len(rows) == 8
    f = Fig("u21-cost", NW, 296)
    x0, x1, h = 104, 316, 16
    cost = lambda row: row["wrong"] * r + row["abst"]
    scale = (x1 - x0) / max(map(cost, rows))
    best = {p: min(cost(x) for x in rows if x["panel"] == p) for p in range(2)}
    label = "答错 = {r} × 转人工"
    f.text(12, 12, label.format(r=f"{r:g}"), "ka", 12.5, "start", data={"seg": "r"})
    for p, title in enumerate(panels):
        f.text(12, 38 + p * 122, title, "t", 12, "start", bold=True)
    for i, row in enumerate(rows):
        y = 52 + row["panel"] * 122 + (i % 4) * 22
        top = cost(row) == best[row["panel"]]
        f.text(12, y + h / 2, row["name"], "t" if top else "m", 11.5, "start", data={"row": row["id"], "seg": "n"})
        ww, aw = row["wrong"] * r * scale, row["abst"] * scale
        f.rect(x0, y, ww, h, "w", 2, data={"row": row["id"], "seg": "w"})
        f.rect(x0 + ww, y, aw, h, "b", 2, data={"row": row["id"], "seg": "a"})
        f.text(x0 + ww + aw + 6, y + h / 2, f"{cost(row):g}", "ka" if top else "m", 11.5, "start",
               data={"row": row["id"], "seg": "v"})
    ly = 282
    f.legend(12, ly, [("w", "答错 × r"), ("b", "转人工 × 1")], r=2)
    f.text(NW - 12, ly, "每 100 个会话的代价", "m", 11, "end")
    f.extra["slider"] = {"min": 0.5, "max": 10, "step": 0.5, "value": r, "x0": x0, "x1": x1,
                         "label": label, "aria": "答错是转人工的几倍", "panels": panels,
                         "rows": [[x["id"], x["panel"], x["name"], x["wrong"], x["abst"]] for x in rows]}
    return f


# ---------------------------------------------------------------- 单元二十二

def u22_skeleton():
    """任务从左上进来：任务表、worker、runner；runner 下面挂着工具和网关，每一步写进左下的事件日志，
    恢复、轨迹、评测题都从日志来。"""
    f = Fig("u22-skeleton", NW, 318)
    sub = f.box(12, 12, 96, 40, "提交任务", size=12.5, k="sub")
    table = f.box(132, 12, 96, 40, "任务表", "排队中", size=12.5, sub=10.5, k="table")
    worker = f.box(252, 12, 96, 40, "worker 领取", "租约 8 秒", size=12, sub=10.5, k="worker")
    runner = f.box(160, 82, 188, 40, "runner", "循环，每步先写事件", size=12.5, sub=10.5, k="runner")
    tool = f.box(200, 152, 64, 36, "工具", size=12.5, k="tool")
    gw = f.box(276, 152, 72, 36, "网关", "→ 模型", size=12, sub=10.5, k="gw")
    log = f.box(12, 214, 200, 40, "事件日志（只追加）", cls="k", size=12.5, k="log")
    outs = [f.box(12, 276, 64, 32, "恢复", size=12, k="o1"), f.box(84, 276, 64, 32, "轨迹", size=12, k="o2"),
            f.box(156, 276, 92, 32, "导出评测题", size=12, k="o3")]
    f.line([sub.r, table.l], k="table"), f.line([table.r, worker.l], k="worker")
    f.line([worker.b, (worker.cx, runner.y)], k="runner")
    f.line([(tool.cx, runner.y + runner.h), tool.t], both=True, k="tool")
    f.line([(gw.cx, runner.y + runner.h), gw.t], both=True, k="gw")
    f.line([(176, runner.y + runner.h), (176, log.y)], "la", k="write")
    f.text(170, 168, "每一步", "ka", 11, "end", k="write")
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


# ---------------------------------------------------------------- 单元二十三

def u23_release():
    """一处改动从上往下走：指纹、门禁、灰度、过程指标；右边一列是三个岔出去的结果。"""
    f = Fig("u23-release", NW, 362)
    change = f.box(50, 8, 120, 32, "一处改动", size=12.5, k="change")
    d1 = f.diamond(110, 78, 130, 52, "指纹变了？", size=12, k="d1")
    gate = f.box(30, 124, 160, 44, "门禁", "底线 · 回归题 · 配对比较", cls="k", size=12.5, sub=10.5, k="gate")
    canary = f.box(30, 190, 160, 44, "灰度", "按会话哈希分流", cls="k", size=12.5, sub=10.5, k="canary")
    d2 = f.diamond(110, 280, 150, 56, "过程指标正常？", size=12, k="d2")
    full = f.box(50, 322, 120, 32, "逐步放到 100%", size=12, k="full")
    direct = f.box(236, 62, 112, 32, "直接上线", size=12.5, k="direct")
    reject = f.box(236, 130, 112, 32, "打回", cls="w", size=12.5, k="reject")
    back = f.box(236, 264, 112, 32, "回滚：改指针", cls="w", size=12, k="back")
    f.line([change.b, (110, d1.y)], k="d1")
    f.line([(110, d1.y + d1.h), gate.t], k="gate"), f.text(118, 115, "变了", "m", 11, "start", k="gate")
    f.line([(d1.x + d1.w, 78), direct.l], k="direct"), f.text(206, 68, "没变", "m", 11, k="direct")
    f.line([gate.r, (236, 146)], k="reject"), f.text(213, 136, "不过", "m", 11, k="reject")
    f.line([gate.b, canary.t], k="canary"), f.text(118, 180, "过", "m", 11, "start", k="canary")
    f.line([canary.b, (110, d2.y)], k="d2")
    f.line([(d2.x + d2.w, 280), back.l], k="back"), f.text(210, 270, "变差", "m", 11, k="back")
    f.line([(110, d2.y + d2.h), full.t], k="full")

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


# ---------------------------------------------------------------- 单元二十四

def u24_loop():
    f = Fig("u24-loop", NW, 300)
    nodes = [("发现", "信号 + 随机抽样", 180, 32, "find"), ("分诊", "按机制分类", 290, 104, "triage"),
             ("入库", "变成评测题", 290, 196, "store"), ("修复", "程序规则优先", 180, 268, "fix"),
             ("门禁", "和线上配对比", 70, 196, "gate"), ("验证", "下一周按类型看", 70, 104, "verify")]
    boxes = [f.box(x - 56, y - 22, 112, 44, a, b, cls="k" if i == 0 else "b", size=12.5, sub=10.5, k=k)
             for i, (a, b, x, y, k) in enumerate(nodes)]
    for i, (a, b) in enumerate(zip(boxes, boxes[1:] + boxes[:1])):
        f.connect(a, b, gap=5, k=nodes[(i + 1) % len(nodes)][4])
    f.text(180, 150, "一周一圈", "m", 12)
    f.step("发现：代码信号标出可疑的会话，再随机抽一批核对。第一周两样合起来找到 10 个答错，只占全部答错的一半。", on="find")
    f.step("分诊：按“错在哪一步”分类。最大的一类有 9 个：工具都查到了，推理出错，多半是预算题算错；超时没重试成功的只有 1 个。",
           on="triage")
    f.step("入库：这一类失败变成评测题，评测集从 20 条扩到 40 条。", on="store")
    f.step("修复：程序规则优先。修之前先看大头在哪：这一圈修了超时那一类，没碰到大头。", on="fix")
    f.step("门禁：新旧两个版本在新评测集上各跑 3 遍，用单元二十三的门禁判。", on="gate")
    f.step("验证：下一周按类型看这一类少了没有。修好一类，信号也可能瞎掉一块，随机抽样不能停。", on="verify")
    f.step("再回到发现，开始下一圈。", on="find")
    return f


FIGS = [u01_resend, u01_tokens, u01_latency, u01_sampling, u01_repro, u01_truncate, u01_fabricate,
        u01_agent_cost, u02_notools, u02_call, u02_cost, u02_args, u02_parallel, u03_loop, u03_scenarios, u03_run, u03_workflow_agent, u03_runaway, u03_plan, u04_hooks, u04_guard, u04_compress, u04_gate, u05_edit, u05_subagent, u05_peak, u05_skills,
        u06_cache, u07_mcp, u08_compaction, u09_rag, u10_checks, u11_context, u12_trifecta, u13_gap, u14_passk, u15_size,
        u16_graders, u17_pairs, u18_paired, u19_replay, u20_monitor, u21_cost, u22_skeleton, u23_release, u24_loop]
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
