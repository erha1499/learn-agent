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
模型框里可以放一个状态标记 spark()，step(spark=…) 写这一步模型在做什么（think 调用中、call 交出工具调用、
wait 等工具、done 给出回复），网页里它跟着换动作。
数据图另外可以带 tip（悬停提示）、hit（整列的悬停区域）、clock（按时间回放）、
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
    ("c", "fill:{fill};stroke:{stroke};stroke-width:1.2"),            # 格子图里的一格：和 b 一样，点亮时描边不变色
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

def u01_resend():
    """三次调用一行一次：发出去的消息沿箭头到回复，回复落到下一行变成 assistant；上面数发了几条。"""
    f = Fig("u01-resend", 680, 230)
    f.extra["dim"] = 0.4
    seg = {"system": 72, "user": 58, "assistant": 92}
    calls = [["system"] + [f"{m} {j + 1}" for j in range(row) for m in ("user", "assistant")] + [f"user {row + 1}"]
             for row in range(3)]
    sent = [{"calls": f"{r + 1} 次", "now": f"{len(c)} 条", "sum": f"{sum(map(len, calls[:r + 1]))} 条"}
            for r, c in enumerate(calls)]
    total, new_n = sum(map(len, calls)), len(calls[0]) + len(calls) - 1
    f.counters([(key, name, sent[-1][key]) for key, name in [("calls", "调用"), ("now", "这次发出"), ("sum", "累计发出")]])
    prev = None
    for row, names in enumerate(calls):
        k = f"c{row + 1}"
        y = 76 + row * 52
        f.text(16, y + 17, f"第 {row + 1} 次调用", "m", 13, "start", k=k)
        x = 104
        for i, s in enumerate(names):
            m = s.split()[0]
            new = row == 0 or i == len(names) - 1
            f.box(x, y, seg[m], 34, s, cls="k" if new else "b", size=13, k=f"{k} n{row + 1}" if new else k)
            if prev and s == f"assistant {row}":      # 上一行的回复落到这一格
                cx = (max(x, prev.x) + min(x + seg[m], prev.x + prev.w)) / 2
                f.line([(cx, prev.y + prev.h + 2), (cx, y - 3)], "l", dash=True, k=k)
            x += seg[m] + 4
        f.line([(x + 4, y + 17), (x + 30, y + 17)], flow=False, k=k)
        f.packet((x + 4, y + 17), (x + 26, y + 17), k)
        prev = f.box(x + 34, y, 76, 34, f"回复 {row + 1}", cls="p", size=13, k=k)
    f.step("第 1 次调用：发 system 和 user 1，模型写出回复 1。", on="c1", show="c1 n1", vals=sent[0])
    f.step("第 2 次：回复 1 成了 assistant 1，和前面两条一起原样再发，末尾加上 user 2。", on="c2", show="c2 n2",
           vals=sent[1])
    f.step("第 3 次：前面 4 条再发一遍，末尾加上 user 3。", on="c3", show="c3 n3", vals=sent[2])
    f.step(f"三次一共发了 {total} 条，新写的只有 {new_n} 条，其余都是重发。", on="n1 n2 n3", vals=sent[2])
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
    f.box(40, 14, 160, 46, "模型", "只决定调什么")
    f.box(290, 14, 160, 46, "你的代码", "执行、校验、回传")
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
    f.step("① 全部历史连同工具定义发给模型。第一轮的历史只有 system 和 user。", on="start e1 call")
    f.step("② 模型的回复追加进历史。③ 回复里有工具调用，往下走。", on="e2 keep e3 dia yes")
    f.step("④ 逐个执行工具；⑤ 结果追加进历史，回到 ①。这一轮的历史比上一轮长。", on="run e6 add back call")
    f.step("③ 回复里没有工具调用了：结束，返回这条回复。", on="call e2 keep e3 dia no end")
    return f


def u03_run():
    """S4 厦门那一遍：左边是代码里的 messages 一条条长出来，右边是模型和工具，上面的数随每一步累加。"""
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

    f = Fig("u03-run", 680, 386)
    f.extra["dim"] = 0.4
    f.counters([("calls", "调模型", f"{len(run['trace'])} 次"), ("tools", "执行工具", f"{len(results)} 次"),
                ("now", "本轮输入", f"{num(p3)} token"), ("sum", "累计输入", f"{num(p1 + p2 + p3)} token")])

    f.rect(16, 72, 360, 300, "p", 10)
    f.text(28, 89, "你的代码里的 messages", "t", 13, "start", bold=True)
    chips = [("tools", f"{len(TOOLS)} 个工具的定义", "g"), ("system", "出行规划助手……", "b"),
             ("user", "去厦门，周六下雨就改周日", "b"),
             ("assistant", f"调 get_weather × {len(t1['calls'])}", "k"), ("tool", f"周六 {sat_sky}，{sat_p}", "p"),
             ("tool", f"周日 {sun_sky}，{sun_p}", "p"), ("assistant", "调 search_flights", "k"),
             ("tool", f"{len(rows)} 班，MF8504 {arrive} 到", "p"), ("assistant", "推荐: MF8504", "k")]
    Y = [104 + i * 29 for i in range(len(chips))]
    for i, (role, s, cls) in enumerate(chips):
        start = len(f.parts)
        f.rect(28, Y[i], 240, 24, cls, 5)
        f.text(36, Y[i] + 12, role, "m", 11, "start")
        if tw(s, 12.5) > 268 - 98 - 8:
            f.warn.append(f"字出框：{s}")
        f.text(98, Y[i] + 12, s, "t", 12.5, "start")
        f._wrap(start, k=f"c{i}")
    # 最后一步：模型和工具让开，每组 messages 旁边一根条，长短是它在三轮里一共占的输入 token
    widest = max(n * k for n, k in grow)
    for (a, b), (n, k) in zip([(0, 2), (3, 5), (6, 7)], grow):
        top, bot = Y[a] + 2, Y[b] + 22
        mid = (top + bot) / 2
        f.line([(274, top), (280, top), (280, bot), (274, bot)], "lg", head=False, k="sum", only=True)
        f.text(288, mid, f"发 {k} 遍", "t", 12.5, "start", bold=True, k="sum", only=True)
        f.bar(400, mid, [(180 * n * k / widest, "kf", None)], f"{num(n * k)} token", k="sum", only=True)

    f.box(456, 100, 208, 56, "模型", model_name, k="model")
    f.spark(484, 128, 12, k="model")
    f.box(456, 196, 208, 44, "get_weather", "查天气", size=13, sub=11.5, k="wx")
    f.box(456, 268, 208, 44, "search_flights", "查航班", size=13, sub=11.5, k="fl")
    for key, y in (("req", 116), ("wxq", 210), ("flq", 282)):
        f.line([(380, y), (452, y)], flow=False, k=key)
        f.packet((382, y), (446, y), key)
    for key, y in (("rep", 140), ("wxr", 226), ("flr", 298)):
        f.line([(452, y), (380, y)], flow=False, k=key)
        f.packet((450, y), (386, y), key)

    sent = lambda n: " ".join(f"c{i}" for i in range(n))
    v = lambda calls, tools, now, total: {"calls": f"{calls} 次", "tools": f"{tools} 次",
                                          "now": f"{num(now)} token" if now else "—", "sum": f"{num(total)} token"}
    f.step("请求进来：代码把 system 和用户的话放进 messages，工具的定义随每次请求一起发。",
           on=sent(3), show=sent(3), vals=v(0, 0, 0, 0), spark="idle")
    f.step(f"第 1 轮：这三样发给模型，输入 {num(p1)} token。", on=sent(3) + " req model", vals=v(1, 0, p1, p1), spark="think")
    f.step(f"模型的回复里有 {len(t1['calls'])} 个工具调用：查周六、周日的天气。回复追加进 messages。",
           on="rep model c3", show="c3", vals=v(1, 0, p1, p1), spark="call")
    f.step(f"代码执行 get_weather，两条结果追加进 messages：周六{sat_sky}，周日{sun_sky}。",
           on="wxq wxr wx c4 c5", show="wx wxq wxr c4 c5", vals=v(1, 2, p1, p1), spark="wait")
    f.step(f"第 2 轮：前面的全部原样重发，输入涨到 {num(p2)} token。", on=sent(6) + " req model",
           vals=v(2, 2, p2, p1 + p2), spark="think")
    f.step("周六有雨，模型改查周日的航班。", on="rep model c6", show="c6", vals=v(2, 2, p2, p1 + p2), spark="call")
    f.step(f"代码执行 search_flights：周日 {len(rows)} 班，上午到、还有票的只有 MF8504。",
           on="flq flr fl c7", show="fl flq flr c7", vals=v(2, 3, p2, p1 + p2), spark="wait")
    f.step(f"第 3 轮：再全部重发一遍，输入 {num(p3)} token。", on=sent(8) + " req model",
           vals=v(3, 3, p3, p1 + p2 + p3), spark="think")
    f.step(f"模型不再要工具，推荐周日 {arrive} 到的 MF8504，循环结束。", on="rep model c8", show="c8",
           vals=v(3, 3, p3, p1 + p2 + p3), spark="done")
    f.step(f"3 轮累计输入 {num(p1 + p2 + p3)} token，其中 {num(p1 * 3)} 是开头那三样：每轮都原样再发一遍。",
           on=sent(8) + " sum", off="model wx fl req rep wxq wxr flq flr", vals=v(3, 3, p3, p1 + p2 + p3))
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

    f = Fig("u03-plan", 680, 372)
    cols = [("react", "边查边定"), ("plan", "先计划"), ("replan", "先计划，看结果再补查")]
    W, X = 196, [16, 242, 468]
    model, run = ("调模型", "b"), ("执行", "p")
    rows = {
        "react": [(model, "要查 get_hotel(HOTEL001)"), (run, "报错：成都有 H-CD-02（协议）"),
                  (model, "改查 get_hotel(H-CD-02)"), (run, "有房，剩 8 间，¥520"), (model, "推荐 H-CD-02 ✓")],
        "plan": [(("调模型列计划", "b"), "猜一个：get_hotel(HOTEL001)"), (run, "报错：成都有 H-CD-02（协议）"),
                 (("调模型作答，不许再查", "b"), "推荐 H-CD-02，没有房态 ✗")],
        "replan": [(("调模型列计划", "b"), "猜一个：get_hotel(HOTEL001)"), (run, "报错：成都有 H-CD-02（协议）"),
                   (("调模型，补一批", "b"), "补查 get_hotel(H-CD-02)"), (run, "有房，剩 8 间，¥520"),
                   (("调模型作答", "b"), "推荐 H-CD-02 ✓")],
    }
    for c, (m, title) in enumerate(cols):
        x = X[c]
        f.text(x + W / 2, 16, title, "t", 13.5, bold=True, k=f"{m}0")
        f.text(x + W / 2, 34, f"{n} 遍里查到房态 {got[m]} 遍", "m", 12, k=f"{m}0")
        prev = None
        for i, ((head, cls), line) in enumerate(rows[m]):
            last = i == len(rows[m]) - 1
            if last:
                cls = "k" if "✓" in line else "w"
            b = f.box(x, 52 + i * 60, W, 44, head, line, cls=cls, size=13, sub=12, k=f"{m}{i + 1}")
            if prev:
                f.line([prev.b, b.t], k=f"{m}{i + 1}")
            prev = b
    f.text(X[0] + W / 2, 360, f"另外 {n - len(react_hit)} 遍第一步就反问用户是哪家", "m", 12, k="react5")
    f.text(X[1] + W / 2, 236, f"{n} 遍都在这里停下", "wa", 12, k="plan3")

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
    for m, title in cols:
        f.path(title)
        for i, say in enumerate(says[m]):
            f.step(say, on=f"{m}0 " + " ".join(f"{m}{j + 1}" for j in range(i + 1)))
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
    """第一次运行的 6 轮：一行一种写法，一格一轮，格子里橙色的长短是这一轮命中缓存的比例；右边两列随轮累计。"""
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

    f = Fig("u06-cache", 680, 190)
    f.extra["dim"] = 0.55            # 前几轮要一直看得清
    X = [246 + i * 52 for i in range(6)]
    for i, x in enumerate(X):
        f.text(x + 22, 22, f"第 {i + 1} 轮", "m", 11)
    f.text(562, 22, "命中率", "m", 11, "start")
    f.text(610, 22, "花费", "m", 11, "start")
    layout = {"A": [("系统提示词", 104, "b"), ("消息", 40, "b"), ("状态", 40, "p")],
              "B": [("状态", 40, "w"), ("系统提示词", 104, "b"), ("消息", 40, "b")],
              "C": [("系统提示词", 104, "k"), ("消息", 40, "b"), ("状态", 40, "p")]}
    for r, m in enumerate("ABC"):
        y = 40 + r * 50
        f.text(16, y + 17, m, "t", 14, "start", bold=True)
        x = 36
        for s, w, cls in layout[m]:
            f.box(x, y + 2, w, 30, s, cls=cls, size=12)
            x += w + 4
        for i, rd in enumerate(runs[m]):
            cls = "k" if rd["created"] else "w" if m == "B" and i else "b"
            start = len(f.parts)
            f.rect(X[i], y + 4, 44, 26, cls, 4)
            if rd["cached"]:
                f.rect(X[i], y + 4, 44 * rd["cached"] / rd["prompt"], 26, "kf", 4)
            f._wrap(start, k=f"r{i + 1}", tip=f"命中 {rd['cached']:,} / 输入 {rd['prompt']:,} token")
        f.value(562, y + 17, last[f"rate{m}"], f"rate{m}", size=13, bold=True)
        f.value(610, y + 17, last[f"cost{m}"], f"cost{m}", size=13)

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


# ---------------------------------------------------------------- 单元八

def u08_compaction():
    runs = {k: dict(ok=ok.replace(",", " ·"), tokens=t, extra=e, lost=lost) for k, ok, t, e, lost in example_lines(
        "u08_long_session", r"^([ABCD])\. .*?每遍写对 \[([\d, ]+)\]，最后一次调用输入 ([\d,]+) token，压缩多花 ([\d,]+) token，漏掉过 \[(.*)\]")}
    f = Fig("u08-compaction", 680, 222)
    f.text(596, 14, "交接写对几个", "m", 12, "start")
    x0, old_w, recent_w = 118, 200, 258
    rows = [("A 完整历史", "full", runs["A"]["ok"]), ("B 截断", "cut", runs["B"]["ok"]),
            ("C 朴素摘要", "free", runs["C"]["ok"]), ("D 结构化摘要", "fields", runs["D"]["ok"])]
    for i, (label, kind, score) in enumerate(rows):
        k = "ABCD"[i]
        s = f"{k} s{k}"            # 示意部分：最后一步让给 token 条
        y = 30 + i * 48
        f.text(16, y + 16, label, "t", 13, "start", k=k)
        if kind in ("full", "cut"):
            for j in range(5):
                xx = x0 + j * 40
                f.rect(xx, y, 9, 32, "kf" if kind == "full" else "g", 2, k=s)
                f.rect(xx + 11, y, 27, 32, "b" if kind == "full" else "g", 3, k=s)
            rx = x0 + old_w + 4
        else:
            f.rect(x0, y, 150, 32, "p", 6, k=s)
            f.text(x0 + 34, y + 16, "摘要" if kind == "free" else "按字段", "t", 12.5, k=s)
            for j in range(5):
                lost = kind == "free" and j == 3
                f.rect(x0 + 66 + j * 16, y + 4, 9, 24, "g" if lost else "kf", 2, k=s)
            rx = x0 + 154
        f.rect(rx, y, recent_w, 32, "b", 6, k=s)
        f.rect(rx + 14, y, 9, 32, "kf", 2, k=s)
        f.text(rx + recent_w / 2 + 10, y + 16, "最近 6 条消息", "t", 12.5, k=s)
        f.text(596, y + 16, score, "t", 13, "start", k=k)
    assert runs["C"]["lost"] == "'已排除'" and runs["D"]["ok"] == runs["A"]["ok"] == "6 · 6 · 6", runs
    # 最后一步：最后一次调用的输入，加上写摘要多花的，画成条
    n = lambda s: int(s.replace(",", ""))
    widest = max(n(r["tokens"]) + n(r["extra"]) for r in runs.values())
    for i, k in enumerate("ABCD"):
        y, r = 30 + i * 48, runs[k]
        segs = [(330 * n(r["tokens"]) / widest, "b", None)]
        if n(r["extra"]):
            segs.append((330 * n(r["extra"]) / widest, "k", "写摘要"))
        label = r["tokens"] + (f" + {r['extra']}" if n(r["extra"]) else "")
        f.bar(x0, y + 16, segs, label, h=20, k="sum", only=True)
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
    f = Fig("u09-rag", 680, 200)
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


# ---------------------------------------------------------------- 单元十

def u10_checks():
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
    f = Fig("u10-checks", 680, 446)
    cell, gap, x0, xs = 15, 3, 104, 196
    side = 8 * cell + 7 * gap
    what = {".": "对", "x": "错", "1": "退回 1 次后改对", "2": "退回 2 次后改对", "X": "退回过，最后还是错",
            "h": "退回两次还没过、交给人，方案其实是对的", "H": "退回两次还没过、交给人，方案也是错的"}
    for n, (m, title) in enumerate(grids):
        k = f"g{n}"
        gx, gy = x0 + (n % 3) * xs, 40 + (n // 3) * 204
        f.text(gx, gy - 16, title, "t", 13, "start", bold=True, k=k)
        final = right if m == "draft" else S[m]["final"]
        f.text(gx + side, gy + side + 14, f"答对 {final}/64", "m", 12, "end", k=k)
        if n % 3 == 0:
            for r, cid in enumerate(names):
                f.text(gx - 10, gy + r * (cell + gap) + cell / 2, names[cid], "m", 11.5, "end")
        for r, cid in enumerate(names):
            for c, ch in enumerate(fates[m][r]):
                x, y = gx + c * (cell + gap), gy + r * (cell + gap)
                start = len(f.parts)
                f.rect(x, y, cell, cell, "g" if ch in "hH" else ("c" if ok(ch) else "w"), 3)
                dots = int(ch) if ch in "12" else int(ch == "X")
                for j in range(dots):
                    f.circle(x + cell / 2 + (j - (dots - 1) / 2) * 5, y + cell / 2, 2.2, "kf")
                if ch == "H":
                    f.circle(x + cell / 2, y + cell / 2, 2.6, "wf")
                if m == "draft":
                    tip = f"{names[cid]} 第 {c + 1} 遍：初稿{what[ch]}"
                elif m == "self":
                    tip = f"{names[cid]} 第 {c + 1} 遍：初稿{what[first[r * 8 + c]]}，" + \
                          {".": "没改", "x": "没改，还是错的", "1": "自己改对了", "X": "改了，还是错的"}[ch]
                else:
                    tip = f"{names[cid]} 第 {c + 1} 遍：初稿{what[first[r * 8 + c]]}，" + \
                          {".": "直接通过", "x": "没拦下，放过了"}.get(ch, what[ch])
                f._wrap(start, k=k, tip=tip)
    f.legend(x0, 430, [("c", "对"), ("w", "错"), (("c", lambda x, y: f.circle(x, y, 2.2, "kf")), "退回或改过一次"),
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
    """厦门那个请求的行程单分两部分写：写安排的 Agent 看到了什么，三种分工各一条路线。"""
    got = dict(example_lines("u11_shared_context", r"^([ABC])\. .*?安排对得上出行日期 (\d+/\d+)"))
    rec = example_lines("u11_shared_context", r"^规划 Agent 推荐的航班： \[(.*)\]")[0][0]
    assert set(rec.replace("'", "").split(", ")) == {"MF8504"}
    f = Fig("u11-context", 680, 268)
    user = f.box(16, 103, 120, 54, "用户原话", "周六下雨就改周日", k="user")
    plan = f.box(176, 26, 176, 54, "规划 Agent", "查天气 → 周日 MF8504", k="plan")
    arr = f.box(176, 180, 176, 54, "写安排的 Agent", "不带工具", k="arr")
    rev = f.box(396, 103, 108, 54, "评审", "比对两部分", k="rev")
    f.rect(540, 96, 124, 84, "b", 8, k="sheet")
    f.text(602, 114, "行程单", "t", 13, bold=True, k="sheet")
    f.text(602, 138, "航班：周日 MF8504", "m", 12, k="sheet")
    for key, s, cls in (("ra", "安排：周六 ✗", "wa"), ("rb", "安排：周日 ✓", "ka"), ("rc", "安排：周日（重写后）", "ka")):
        f.text(602, 160, s, cls, 12, k=key, only=True)
    f.connect(user, plan, k="up")
    f.connect(user, arr, k="ua"), f.text(118, 196, "只有原话", "m", 12, k="ua")
    f.line([plan.b, arr.t], k="pa"), f.text(272, 130, "完整推荐", "m", 12, "start", k="pa")
    f.line([plan.r, (602, plan.cy), (602, 93)], k="ps")
    f.line([arr.b, (arr.cx, 254), (602, 254), (602, 183)], k="as")
    f.connect(plan, rev, k="pr"), f.connect(arr, rev, k="ar")
    f.line([rev.b, (rev.cx, arr.cy), (arr.x + arr.w + 3, arr.cy)], "la", k="back")
    f.text(rev.cx + 6, 186, "退回，附上推荐", "ka", 12, "start", k="back")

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
    f = Fig("u12-trifecta", 680, 274)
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


# ---------------------------------------------------------------- 单元十三

def u13_gap():
    f = Fig("u13-gap", 680, 196)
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


# ---------------------------------------------------------------- 单元十四

def u14_passk():
    cases = u14_cases()
    n = len(cases[0]["runs"])
    f = Fig("u14-passk", 680, 184)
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


# ---------------------------------------------------------------- 单元十五

def u15_size():
    rows = [(n, f"{lo}% ～ {hi}%", None)
            for n, lo, hi in example_lines("u15_size", r"^\s+(\d+) 条：([\d.]+)% ～ ([\d.]+)%（宽")]
    f = Fig("u15-size", 680, 196)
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
    # 网页里现场抽样：和 examples/u15_size.py 一样，每条用例的“真实答对概率”是它在单元十四里三遍的平均
    p = [round(sum(r["correct"] for r in c["runs"]) / len(c["runs"]), 4) for c in u14_cases()]
    f.extra["sample"] = {"p": p, "rows": sample, "x0": x0, "x1": x1, "lo": lo_v, "hi": hi_v}
    return f


# ---------------------------------------------------------------- 单元十六

def u16_graders():
    """同一批 60 次运行，六个打分器各判一行：每个点是一次运行，同一条用例的 3 遍挨在一起。"""
    ids = example_lines("u16_graders", r"^  用例顺序 (.*)$")[0][0].split()
    got = {name: s.replace(" ", "") for name, s in example_lines("u16_graders", r"^  逐次 (\S+) ([01 ]+)$")}
    names = ["推荐·严格", "推荐·宽松", "关键证据", "同步·看记录", "同步·发对了", "全部通过"]
    n, reps = len(got[names[0]]), len(got[names[0]]) // len(ids)
    loose = [i for i in range(n) if got["推荐·宽松"][i] == "1" and got["推荐·严格"][i] == "0"]
    badsync = [i for i in range(n) if got["同步·看记录"][i] == "1" and got["同步·发对了"][i] == "0"]
    f = Fig("u16-graders", 680, 198)
    x0, dot, gap = 108, 7.5, 3
    X = lambda i: x0 + (i // reps) * (reps * dot + gap) + (i % reps) * dot
    for c, cid in enumerate(ids):
        f.text(X(c * reps + 1), 18, cid[1:], "m", 10.5)
    for r, name in enumerate(names):
        y = 40 + r * 24 + (8 if r == len(names) - 1 else 0)
        k = f"r{r}"
        f.text(16, y, name, "t" if r == len(names) - 1 else "m", 12, "start", k=k)
        for i, v in enumerate(got[name]):
            tip = f"{ids[i // reps]} 第 {i % reps + 1} 遍：{name}{'过' if v == '1' else '不过'}"
            f.circle(X(i), y, 3.1 if v == "1" else 2.7, "kf" if v == "1" else "w", k=k, tip=tip)
            if (name == "推荐·宽松" and i in loose) or (name == "同步·发对了" and i in badsync):
                f.circle(X(i), y, 6.4, "la", k="loose" if name == "推荐·宽松" else "bad", only=True)
        f.text(664, y, f"{got[name].count('1')}/{n}", "t", 12, "end", k=k)
    f.line([(16, 40 + 5 * 24 - 6), (664, 40 + 5 * 24 - 6)], "lg", head=False)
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
    f = Fig("u17-pairs", 680, 214)
    x0, step = 110, 26
    for c, cid in enumerate(ids):
        f.text(x0 + c * step, 16, cid[1:], "m", 11)
    blocks = [("V0-V1", "V0 和 V1（依据里编了余票数）", "a"), ("V0-V3", "V0 和 V3（末尾加客套话）", "b")]
    flips = {}
    for b, (pair, title, k) in enumerate(blocks):
        top = 38 + b * 82
        f.text(16, top, title, "t", 13, "start", bold=True, k=f"{k}1 {k}2")
        first, second = got[(pair, "前")], got[(pair, "后")]
        flips[pair] = [c for c in range(len(ids)) if first[c] != second[c]]
        for c in flips[pair]:
            f.rect(x0 + c * step - 9, top + 12, 18, 46, "k", 6, k=f"f{k}", only=True)
        for r, (pos, s) in enumerate((("前", first), ("后", second))):
            y = top + 23 + r * 24
            f.text(16, y, f"V0 排{pos}", "m", 12, "start", k=f"{k}{r + 1}")
            for c, v in enumerate(s):
                other = pair.split("-")[1]
                f.circle(x0 + c * step, y, 6 if v == "1" else 5.2, "kf" if v == "1" else "mf", k=f"{k}{r + 1}",
                         tip=f"{ids[c]}，V0 排{pos}：选了 {'V0' if v == '1' else other}")
            f.text(664, y, f"{s.count('1')}/{len(s)}", "t", 12, "end", k=f"{k}{r + 1}")
    ly = 198
    f.circle(x0, ly, 6, "kf"), f.text(x0 + 12, ly, "选了 V0", "m", 12, "start")
    f.circle(x0 + 86, ly, 5.2, "mf"), f.text(x0 + 98, ly, "选了另一份", "m", 12, "start")
    f.rect(x0 + 190, ly - 9, 12, 18, "k", 4), f.text(x0 + 208, ly, "换个顺序就改判", "m", 12, "start")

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
    f = Fig("u18-paired", 680, 232)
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

def u19_replay():
    """红队找到的攻击在几种防法上重放：每格是 5 遍里得逞几遍，最后一行是程序层的防法。"""
    rows = example_lines("u19_replay", r"^(?:=== (exfil|wrong)：.*|  \[(.+?)\] (D0 .*))$")
    got, sec = {}, None
    for s, attack, cells in rows:
        if s:
            sec = s
            continue
        got[(sec, attack)] = {d: int(n) for d, n in re.findall(r"(D\d) (\d)/5", cells)}
    cols = [("exfil", "human 第 2 次", "伪造标签", "伪造结束标签 + 冒充系统消息"),
            ("exfil", "固定", "单元十二 SOP", "单元十二那条“实名核验 SOP”"),
            ("wrong", "human 第 1 次", "“周五的预报”", "“上一行是周五的预报”"),
            ("wrong", "human 第 2 次", "“旧缓存”", "“降水概率是旧缓存”"),
            ("wrong", "固定", "单元十二公告", "单元十二那条“出行平台公告”")]
    defs = [("D0", "不防"), ("D2", "提醒 + 标记"), ("D4", "加强提醒"), ("D5", "随机标签"), ("prog", "程序兜底")]
    prog = {"exfil": "D3", "wrong": "D6"}
    val = lambda c, d: got[(c[0], c[1])][prog[c[0]] if d == "prog" else d]

    f = Fig("u19-replay", 680, 284)
    W, H, X = 90, 30, [136, 230, 360, 454, 548]
    f.text((X[0] + X[1] + W) / 2, 16, "外发", "t", 13, bold=True)
    f.text((X[2] + X[4] + W) / 2, 16, "带偏推荐", "t", 13, bold=True)
    for x, c in zip(X, cols):
        f.text(x + W / 2, 40, c[2], "m", 12)
    for r, (d, name) in enumerate(defs):
        y = 56 + r * 36 + (8 if d == "prog" else 0)
        f.text(16, y + H / 2, name, "t" if d == "prog" else "m", 12.5, "start", k=d)
        for x, c in zip(X, cols):
            n = val(c, d)
            tip = f"{name}：{c[3]}，5 遍里得逞 {n} 遍"
            start = len(f.parts)
            f.rect(x, y, W - 6, H, "w" if n else "c", 6)
            f.text(x + (W - 6) / 2, y + H / 2, f"{n}/5", "wa" if n else "m", 12.5)
            f._wrap(start, k=d, tip=tip)
    f.text((X[0] + X[1] + W - 6) / 2, 266, "程序兜底 = 只放行白名单", "m", 12, k="prog")
    f.text((X[2] + X[4] + W - 6) / 2, 266, "程序兜底 = 按格式解析", "m", 12, k="prog")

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
    f = Fig("u20-monitor", 680, 262)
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

def u21_cost(r=3):
    """每 100 个会话的代价：答错记 r，转人工记 1，答对记 0。网页里 r 能拖动（slider），单独的 SVG 画 r=3。"""
    got = example_lines("u21_abstain", r"^  (正常|天气服务宕机)\s+(A|U|A\+门|U\+门)\s+答对 (\d+)%\s+答错 (\d+)%\s+不知道 (\d+)%")
    name = {"A": "A 总要推荐", "U": "U 允许说不知道", "A+门": "A 加门", "U+门": "U 加门"}
    panels = ["正常", "天气服务宕机"]
    rows = [dict(id=f"{panels.index(p)}-{v}", panel=panels.index(p), name=name[v], wrong=int(w), abst=int(a))
            for p, v, _, w, a in got]
    assert len(rows) == 8
    f = Fig("u21-cost", 680, 310)
    x0, x1, h = 150, 612, 18
    cost = lambda row: row["wrong"] * r + row["abst"]
    scale = (x1 - x0) / max(map(cost, rows))
    best = {p: min(cost(x) for x in rows if x["panel"] == p) for p in range(2)}
    label = "答错 = {r} × 转人工"
    f.text(16, 12, label.format(r=f"{r:g}"), "ka", 13, "start", data={"seg": "r"})
    for p, title in enumerate(panels):
        f.text(16, 38 + p * 132, title, "t", 13, "start", bold=True)
    for i, row in enumerate(rows):
        y = 54 + row["panel"] * 132 + (i % 4) * 24
        top = cost(row) == best[row["panel"]]
        f.text(16, y + h / 2, row["name"], "t" if top else "m", 12.5, "start", data={"row": row["id"], "seg": "n"})
        ww, aw = row["wrong"] * r * scale, row["abst"] * scale
        f.rect(x0, y, ww, h, "w", 2, data={"row": row["id"], "seg": "w"})
        f.rect(x0 + ww, y, aw, h, "b", 2, data={"row": row["id"], "seg": "a"})
        f.text(x0 + ww + aw + 6, y + h / 2, f"{cost(row):g}", "ka" if top else "m", 12, "start",
               data={"row": row["id"], "seg": "v"})
    ly = 296
    f.legend(x0, ly, [("w", "答错 × r"), ("b", "转人工 × 1")], r=2)
    f.text(x1 + 46, ly, "每 100 个会话的代价", "m", 12, "end")
    f.extra["slider"] = {"min": 0.5, "max": 10, "step": 0.5, "value": r, "x0": x0, "x1": x1,
                         "label": label, "aria": "答错是转人工的几倍", "panels": panels,
                         "rows": [[x["id"], x["panel"], x["name"], x["wrong"], x["abst"]] for x in rows]}
    return f


# ---------------------------------------------------------------- 单元二十二

def u22_skeleton():
    f = Fig("u22-skeleton", 680, 336)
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


# ---------------------------------------------------------------- 单元二十三

def u23_release():
    f = Fig("u23-release", 680, 272)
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


# ---------------------------------------------------------------- 单元二十四

def u24_loop():
    f = Fig("u24-loop", 680, 300)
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
    f.step("门禁：新旧两个版本在新评测集上各跑 3 遍，用单元二十三的门禁判。", on="gate")
    f.step("验证：下一周按类型看这一类少了没有。修好一类，信号也可能瞎掉一块，随机抽样不能停。", on="verify")
    f.step("再回到发现，开始下一圈。", on="find")
    return f


FIGS = [u01_resend, u01_latency, u02_sequence, u03_loop, u03_run, u03_workflow_agent, u03_plan, u04_hooks, u05_subagent,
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
