"""把 content/ 生成一个单页网站 docs/index.html。只用标准库，正文以 content/ 为准，网页是生成的副本。

    python scripts/build.py

页面骨架、样式、脚本在 scripts/site/（page.html、style.css、app.js、figures.js、roadmap.js），构建时内联进一个文件。

支持正文用到的 Markdown 子集：标题、段落、粗体、行内代码、链接、反斜杠转义、无序 / 有序列表、表格、代码块、引用，
以及单独一行的图 ![说明](img/xx.svg)（图由 scripts/diagrams.py 生成，网页里能分步看，见 figures.js）。
- 「深入一层（可跳过）：标题」渲染成默认收起的折叠块，范围到下一个同级或更高级的标题为止；
- 「自测」里的每道题配上 answers.json 里的答案（键是题目原文），检查缺答、空答和删题后遗留的答案；
- 指向 NN-*.md 的链接变成页内跳转。支持「见 N.M」「N.M 节」和带名称的 [链接](#N.M)，找不到小节就报错。
- 单元号和 N.M 小节号包进 <span class="no">，宽屏时挂在正文左边距；表格里全是数字的列右对齐；
- 导航按导读里的「### 第X部分」分组：每个部分下面表格里链到的单元归这个部分；
  部分标题和表格之间的说明（写给谁、先要会什么），在网页里挪到这个部分第一个单元的开头，导读里不再重复。
- 实验末尾单独一行的「代码：`examples/uNN_*.py`」按小节归入文末折叠的示例源码；
  正文提到的例子不存在、或者有例子在正文里一次都没提到，就报错。例子的原始输出不上网页，正文自己讲清结果。
"""
import html
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import diagrams

ROOT = Path(__file__).resolve().parent.parent
CONTENT, SITE, OUT = ROOT / "content", ROOT / "scripts" / "site", ROOT / "docs" / "index.html"
NAV_SKIP = ("小结", "做项目时", "面试常问", "自测", "延伸阅读", "导读")   # 这些二级标题不进导航
CPM, FIGURE_SECONDS = 300, 30  # 粗估顺读时间，每张全图留半分钟，不计可选的逐步播放

BLOCK_START = re.compile(r"^(#{1,4} |```|\||>|!\[|\s*(-|\d+\.) )")
FIGURE = re.compile(r"^!\[([^\]]*)\]\((img/[\w.-]+\.svg)\)\s*$")
LIST_ITEM = re.compile(r"^\s*(-|\d+\.) (.+)$")
CODE = re.compile(r"`([^`]+)`")
ESCAPE = re.compile(r"\\([\\`*_\[\]()#|>-])")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
BOLD = re.compile(r"\*\*(.+?)\*\*")
XREF = re.compile(r"(见 ?)(\d{1,2}\.\d{1,2})(?![\d.])|(?<![\d.])(\d{1,2}\.\d{1,2})( ?节)(?!点)")
UREF = re.compile(r"单元([一二三四五六七八九十]+)((?:[、到][一二三四五六七八九十]+)*)")
A_TAG = re.compile(r"<a\b[^>]*>.*?</a>")
SECNUM = re.compile(r"^(\d{1,2}\.\d{1,2}) ")
UNITNAME = re.compile(r"^单元\S+ ")
# 一格里只有数字（可带单位、分数、区间、括号里的百分比）的列右对齐，方便上下比较
_N = r"[约~≈±+\-−]?\s?[¥$]?\d[\d,]*(?:\.\d+)?%?(?: ?(?:个 token|token|秒|次|个|倍|轮|条|元|ms|KB|MB|k))?"
NUMCELL = re.compile(rf"^{_N}(?: ?[/～~] ?{_N})*(?:（{_N}）)?$")
EXAMPLE = re.compile(r"`examples/(u\d\d_\w+)\.py`")
SOURCE = re.compile(r"^代码：(`examples/[\w/.-]+`(?:、`examples/[\w/.-]+`)*)$")
REPO = "https://github.com/erha1499/learn-agent/blob/main/"
STASH = re.compile(r"\x00(\d+)\x00")
CJK = re.compile(r"[　-〿一-鿿＀-￯]")

esc = html.escape


def cn_num(s):
    """中文数字（一到九十九）转整数，解析不了返回 None。"""
    d = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    if s == "十":
        return 10
    if "十" in s:
        a, b = s.split("十", 1)
        if (a and a not in d) or (b and b not in d):
            return None
        return (d[a] if a else 1) * 10 + (d[b] if b else 0)
    return d.get(s)


def slug(text):
    return re.sub(r"[^\w一-鿿]+", "-", text).strip("-").lower()


def plain(md):
    """标题里的 Markdown 去掉标记，给 title 属性和网页标题用。"""
    return BOLD.sub(r"\1", CODE.sub(r"\1", ESCAPE.sub(r"\1", md)))


def join_lines(lines):
    """段落里的折行：中文和中文之间直接接上，其余补一个空格。"""
    out = lines[0]
    for nxt in lines[1:]:
        out += nxt if CJK.match(out[-1:]) and CJK.match(nxt[:1]) else " " + nxt
    return out


@dataclass
class Unit:
    file: str
    uid: str
    md: str
    num: int = 0
    name: str = ""            # 「单元三」后面的完整标题
    short: str = ""           # 冒号前的部分，用在导航和翻页
    part: str | None = None
    thesis: str = ""          # 单元开篇第一段核心句（给路线图抽屉用）
    sections: list = field(default_factory=list)   # 导航里的二级标题 [(id, no, html)]
    sec_meta: list = field(default_factory=list)   # [(id, key, no, html, mins)]
    cost: dict = field(default_factory=dict)       # 导航里每一节的 id -> [可见正文字数, 图数]
    body: str = ""
    chars: int = 0            # 单元可见正文估字数（不含折叠块和末尾收起区）


class Book:
    """跨单元共享的东西：单元表、已用的 id、小节编号、答案。"""

    def __init__(self, units, answers):
        self.files = {u.file: u.uid for u in units}
        self.by_num = {u.num: u.uid for u in units if u.num}
        self.answers = answers
        self.cited = set()        # 正文提到过的 uNN_*.py
        self.questions = set()    # 正文实际使用的自测题
        self.missing = []         # 没有答案的自测题
        self.ids = set()
        self.secnum = {}          # "21.6" -> 那一节的 id
        self.xrefs = set()        # 正文里引用过的小节编号

    def new_id(self, base):
        hid, n = base, 2
        while hid in self.ids:
            hid, n = f"{base}-{n}", n + 1
        self.ids.add(hid)
        return hid

    def inline(self, text):
        """行内格式。代码和转义先存起来，剩下的文字转义后再处理链接、粗体、小节引用。"""
        stash = []

        def keep(s):
            stash.append(s)
            return f"\x00{len(stash) - 1}\x00"

        text = CODE.sub(lambda m: keep(f"<code>{esc(m.group(1))}</code>"), text)
        text = ESCAPE.sub(lambda m: keep(esc(m.group(1))), text)
        text = esc(text, quote=False)
        text = LINK.sub(self._link, text)
        text = BOLD.sub(r"<b>\1</b>", text)
        text = A_TAG.sub(lambda m: keep(m.group(0)), text)
        text = XREF.sub(self._xref, text)
        text = UREF.sub(self._uref, text)
        while STASH.search(text):
            text = STASH.sub(lambda m: stash[int(m.group(1))], text)
        return text

    def _link(self, m):
        label, href = m.group(1), m.group(2)
        if re.fullmatch(r"#\d{1,2}\.\d{1,2}", href):
            return self._section_link(href[1:], label)
        if href in self.files:
            return f'<a href="#{self.files[href]}">{label}</a>'
        if href.startswith("http"):
            return f'<a href="{href}" target="_blank" rel="noopener">{label}</a>'
        return f'<a href="{href}">{label}</a>'

    def _section_link(self, num, label):
        self.xrefs.add(num)
        return f'<a href="#\x01{num}\x01">{label}</a>'      # 全书渲染完再换成真实 id

    def _xref(self, m):
        num = m.group(2) or m.group(3)
        link = self._section_link(num, num)
        return f"{m.group(1)}{link}" if m.group(1) else f"{link}{m.group(4)}"

    def _uref(self, m):
        first, rest = m.group(1), m.group(2)
        n = cn_num(first)
        if n not in self.by_num:
            return m.group(0)
        out = f'<a href="#{self.by_num[n]}">单元{first}</a>'
        for sep, token in re.findall(r"([、到])([一二三四五六七八九十]+)", rest):
            k = cn_num(token)
            out += f'{sep}<a href="#{self.by_num[k]}">{token}</a>' if k in self.by_num else sep + token
        return out

    def resolve_xrefs(self, page):
        lost = sorted(self.xrefs - self.secnum.keys())
        if lost:
            sys.exit("这些小节引用找不到对应的小节：" + "、".join(lost))
        return re.sub(r"\x01([\d.]+)\x01", lambda m: self.secnum[m.group(1)], page)


class Renderer:
    """把一个单元的 Markdown 渲染成 HTML，顺带收集导航用的二级标题。"""

    def __init__(self, book, uid, num=0):
        self.book, self.uid, self.num = book, uid, num
        self.sections = []
        self.sources = {}         # 同一份源码可能在多节出现，保留每个关联小节
        self.cost, self.cur = {}, [0, 0]   # 开场计入第一节，小结计入最后一节
        self.out = []
        self.deep = None          # 当前折叠块所在的标题级别
        self.quiz = False

    def render(self, md):
        self.lines, self.i = md.split("\n"), 0
        while self.i < len(self.lines):
            line, start = self.lines[self.i], self.i
            if re.match(r"^#{1,4} ", line):
                self.heading(line)
                continue
            elif line.startswith("```"):
                self.code()
            elif line.startswith("|"):
                self.table()
            elif line.startswith(">"):
                self.quote()
            elif LIST_ITEM.match(line):
                self.list()
            elif FIGURE.match(line):
                self.figure()
            elif not line.strip():
                self.i += 1
            else:
                self.para()
            self.tally(self.lines[start:self.i])
        self.close_deep()
        if self.sources:
            sys.exit(f"{self.uid} 的示例源码之后需要有「延伸阅读」")
        return "\n".join(self.out)

    def tally(self, lines):
        """把一块正文的分量记到它所在的小节，导航里按它估阅读时间。「深入一层」可以跳过，不算。"""
        if self.cur is None or self.deep is not None or not lines or SOURCE.match(lines[0]):
            return
        if FIGURE.match(lines[0]):
            self.cur[1] += 1
            return
        text = re.sub(r"\]\([^)]*\)", "]", "\n".join(lines))
        self.cur[0] += len(re.sub(r"[\s|*`#>:\-]", "", text))

    def take_while(self, cond):
        start = self.i
        while self.i < len(self.lines) and cond(self.lines[self.i]):
            self.i += 1
        return self.lines[start:self.i]

    def close_deep(self, level=0):
        if self.deep is not None and level <= self.deep:
            self.out.append("</div></details>")
            self.deep = None

    def heading(self, line):
        hashes, title = line.split(" ", 1)
        level, title = len(hashes), title.strip()
        self.i += 1
        self.close_deep(level)
        self.quiz = title == "自测"
        deep = re.match(r"深入一层（可跳过）[:：]\s*(.+)", title)
        if deep:
            self.out.append(f'<details class="deep"><summary><span class="kind">深入一层</span>'
                            f'<span>{self.book.inline(deep.group(1))}</span></summary><div>')
            self.deep = level
            return
        if level == 2 and title in ("做项目时", "面试常问", "延伸阅读"):
            hid = self.book.new_id(f"{self.uid}-{slug(title)}")
            cls = "deep fold key" if title in ("做项目时", "面试常问") else "deep fold ref"
            with_code = title == "延伸阅读" and bool(self.sources)
            label = "示例源码与延伸阅读" if with_code else title
            self.out.append(f'<details class="{cls}" id="{hid}"><summary>'
                            f'<span>{self.book.inline(label)}</span></summary><div>')
            if with_code:
                self.out.append("<h4>示例源码</h4>")
                for path, sections in self.sources.items():
                    links = " ".join(f'<a href="#{sid}">{no} {name}</a>' for sid, no, name in sections)
                    self.out.append(f'<p class="src"><a href="{REPO}{path}" target="_blank" '
                                    f'rel="noopener">{esc(path)}</a> {links}</p>')
                self.sources.clear()
                self.out.append("<h4>延伸阅读</h4>")
            self.deep = level
            self.cur = None
            return
        hid = self.book.new_id(self.uid if level == 1 else f"{self.uid}-{slug(title)}")
        # 单元号和小节号单独包起来，宽屏时挂在正文左边距；「单元三」和导航里的 3 重复，换成数字
        num = SECNUM.match(title) if level == 2 else None
        if level == 1 and self.num and UNITNAME.match(title):
            no, rest = str(self.num), UNITNAME.sub("", title)
        elif num:
            no, rest = num.group(1), title[num.end():]
            self.book.secnum[no] = hid
        else:
            no, rest = None, title
        text = self.book.inline(rest)
        if level == 1 and "：" in rest:             # 冒号后面是副题，另起一行、字小一号；冒号留给读屏
            head, sub = rest.split("：", 1)
            text = (f'{self.book.inline(head)}<span class="sub"><span class="vh">：</span>'
                    f'{self.book.inline(sub)}</span>')
        body = f'<span class="no">{no}</span> {text}' if no else text
        self.out.append(f'<h{level} id="{hid}">{body}</h{level}>')
        if level == 2 and not title.startswith(NAV_SKIP):
            if self.sections or self.cur is None:
                self.cur = [0, 0]
            self.sections.append((hid, no, text))
            self.cost[hid] = self.cur
        elif level == 2 and title != "小结":
            self.cur = None

    def code(self):
        lang = self.lines[self.i][3:].strip()
        attr = f' class="language-{esc(lang)}"' if lang else ""
        self.i += 1
        body = self.take_while(lambda s: not s.startswith("```"))
        self.i += 1
        self.out.append(f'<div class="code"><pre><code{attr}>{esc(chr(10).join(body))}</code></pre></div>')

    def table(self):
        rows = [[c.strip() for c in line.strip().strip("|").split("|")]
                for line in self.take_while(lambda s: s.startswith("|"))]
        rows = [r for r in rows if not all(re.fullmatch(r":?-{3,}:?", c) for c in r)]
        num = set()
        for k in range(len(rows[0])):
            col = [r[k] for r in rows[1:] if k < len(r) and r[k] not in ("", "—", "-", "–")]
            if col and all(NUMCELL.match(c) for c in col):
                num.add(k)
        cls = lambda k: ' class="num"' if k in num else ""
        cells = lambda r, tag: "".join(f"<{tag}{cls(k)}>{self.book.inline(c)}</{tag}>" for k, c in enumerate(r))
        body = "".join(f"<tr>{cells(r, 'td')}</tr>" for r in rows[1:])
        self.out.append(f'<div class="tbl"><table><thead><tr>{cells(rows[0], "th")}</tr></thead>'
                        f"<tbody>{body}</tbody></table></div>")

    def figure(self):
        """单独一行的 ![说明](img/xx.svg)：按 diagrams.py 重画一遍内联进页面，颜色跟着网页的深浅色走，
        分步、悬停这些交互数据放在 data-play 里，由 scripts/site/figures.js 接手。"""
        alt, src = FIGURE.match(self.lines[self.i]).groups()
        self.i += 1
        fig = diagrams.make(Path(src).stem)
        spec = fig.spec()
        path = CONTENT / src
        if not path.exists() or path.read_text(encoding="utf-8") != fig.svg():
            sys.exit(f"{src} 不存在或和 diagrams.py 对不上，先跑 python scripts/diagrams.py")
        play = f' data-play="{esc(json.dumps(spec, ensure_ascii=False, separators=(",", ":")))}"' if spec else ""
        self.out.append(f'<figure class="dg"{play}><div class="dg-svg">{fig.svg(inline=True, label=alt)}</div></figure>')

    def quote(self):
        text = " ".join(s[1:].strip() for s in self.take_while(lambda s: s.startswith(">")))
        self.out.append(f"<blockquote>{self.book.inline(text)}</blockquote>")

    def list(self):
        ordered = LIST_ITEM.match(self.lines[self.i]).group(1) != "-"
        items = []
        while self.i < len(self.lines):
            m = LIST_ITEM.match(self.lines[self.i])
            if not m or (m.group(1) != "-") != ordered:
                break
            self.i += 1
            more = self.take_while(lambda s: s.startswith("  ") and not LIST_ITEM.match(s))
            items.append(" ".join([m.group(2)] + [s.strip() for s in more]))
        if self.quiz and ordered:
            self.out.append('<ol class="quiz">' + "".join(map(self.question, items)) + "</ol>")
        else:
            tag = "ol" if ordered else "ul"
            self.out.append(f"<{tag}>" + "".join(f"<li>{self.book.inline(x)}</li>" for x in items) + f"</{tag}>")

    def question(self, q):
        self.book.questions.add(q)
        a = self.book.answers.get(q)
        if not a or not a.strip():
            self.book.missing.append(q)
        return (f'<li><details class="qz"><summary><span>{self.book.inline(q)}</span></summary>'
                f'<div class="ans">{a or ""}</div></details></li>')

    def para(self):
        buf = [self.lines[self.i]]
        self.i += 1
        buf += self.take_while(lambda s: s.strip() and not BLOCK_START.match(s))
        text = join_lines(buf)
        for stem in EXAMPLE.findall(text):
            if not (ROOT / "examples" / f"{stem}.py").exists():
                sys.exit(f"正文提到的 examples/{stem}.py 不存在")
            self.book.cited.add(stem)
        src = SOURCE.match(text)
        if src:
            for path in re.findall(r"`([^`]+)`", src.group(1)):
                self.sources.setdefault(path, []).append(self.sections[-1])
        else:
            # 速查正文题标注频率和出处，补充题只标出处。
            note = re.search(r" （(?:\d+%|\d+\.\d+ 节|单元)[^）]*）$", text) if self.num == 30 else None
            if note and text.startswith("**"):
                answer = self.book.inline(text[:note.start()])
                self.out.append(f'<p>{answer} <small>{self.book.inline(note[0].strip())}</small></p>')
            else:
                self.out.append(f"<p>{self.book.inline(text)}</p>")


def parts(guide):
    """导读里「### 第X部分 名字」下面的表格链到哪些单元，就归哪个部分。
    返回 ({文件名: 部分名}, {部分名: 标题和表格之间的说明})。"""
    of, intro, cur, in_table = {}, {}, None, False
    for line in guide.split("\n"):
        h = re.match(r"^### (第.+?部分.*)$", line)
        if h:
            cur, in_table = h.group(1).strip(), False
            intro[cur] = []
        elif line.startswith("#"):
            cur = None
        elif cur:
            for href in re.findall(r"\]\((\d\d-[\w-]+\.md)\)", line):
                of[href] = cur
            in_table = in_table or line.startswith("|")
            if line.strip() and not in_table:          # 只收标题和表格之间的说明
                intro[cur].append(line)
    return of, {k: "\n".join(v) for k, v in intro.items()}


def load():
    guide = (CONTENT / "README.md").read_text(encoding="utf-8")
    part_of, intro = parts(guide)
    for part in set(part_of.values()):         # 有单元的部分：说明挪到部分开头，导读里删掉
        if intro[part]:
            assert guide.count(intro[part]) == 1, part
            guide = guide.replace(intro[part] + "\n", "", 1)
    units = [Unit("README.md", "guide", guide, name="导读", short="导读")]
    for f in sorted(CONTENT.glob("[0-9][0-9]-*.md")):
        md = f.read_text(encoding="utf-8")
        h1 = re.search(r"^# 单元\S+ (.+)$", md, re.M)
        assert h1, f"{f.name} 的一级标题要写成「# 单元X 标题」"
        name = plain(h1.group(1).strip())
        body_lines = md[h1.end():].lstrip("\n").split("\n")
        thesis_buf = []
        for ln in body_lines:
            if not ln.strip() or BLOCK_START.match(ln):
                if thesis_buf:
                    break
                continue
            thesis_buf.append(ln)
        thesis = join_lines(thesis_buf) if thesis_buf else ""
        units.append(Unit(f.name, f"u{f.name[:2]}", md, num=int(f.name[:2]), name=name,
                          short=name.split("：")[0], part=part_of.get(f.name), thesis=thesis))
    return units, intro


def render_units(units, intro, book):
    articles = []
    for k, u in enumerate(units):
        head = ""
        if u.part and u.part != units[k - 1].part:
            pid = book.new_id(f"part-{u.uid}")
            text = Renderer(book, pid).render(intro.get(u.part, ""))
            head = f'<div class="part-intro" id="{pid}"><div class="part-name">{esc(u.part)}</div>{text}</div>'
        r = Renderer(book, u.uid, u.num)
        body = r.render(u.md)
        u.sections, u.cost = r.sections, r.cost
        if u.num:
            raw_chars = sum(chars for chars, _ in u.cost.values())
            u.chars = max(100, round(raw_chars / 100) * 100)
            total_min = sum(minutes(*u.cost[hid]) for hid, _, _ in u.sections)
            part_span = f'<span>{esc(u.part)}</span>' if u.part and not head else ""
            meta = f'<div class="unit-meta">{part_span}<span>约 {u.chars:,} 字</span><span>约 {total_min} 分钟</span></div>'
            body = body.replace("</h1>", f"</h1>\n{meta}", 1)
        prev, nxt = units[k - 1] if k else None, units[k + 1] if k + 1 < len(units) else None
        key_hint = {"prev": "（[）", "next": "（]）"}
        page = lambda v, cls: (f'<a class="{cls}" href="#{v.uid}" title="{esc(v.name)}{key_hint[cls]}">'
                               f'{f"<span class=n>{v.num}</span>" if v.num else ""}{esc(v.short)}</a>')
        pager = (page(prev, "prev") if prev else "") + (page(nxt, "next") if nxt else "")
        label = f"{u.num} {u.short}" if u.num else u.short
        articles.append(f'<article class="unit" data-unit="{u.uid}" data-label="{esc(label)}">'
                        f'{head}{body}<div class="pager">{pager}</div></article>')
    return "\n".join(articles)


def minutes(chars, figures):
    return max(1, round(chars / CPM + figures * FIGURE_SECONDS / 60))


# 目标阅读路线：(id, 按钮短名, 单元列表或 None 表示全书, 提示文案)
TRACKS = [
    ("all", "全部", None, "全书 30 个单元，按顺序读完"),
    ("build", "搭建", [f"u{i:02d}" for i in range(1, 17)], "01–16 从一次调用到能安全执行任务的助手"),
    ("eval", "评测上线", [f"u{i:02d}" for i in range(1, 5)] + [f"u{i:02d}" for i in range(17, 28)],
     "01–04 看懂模型和工具怎样配合，17–27 评测一次改动、决定能否发布"),
    ("interview", "面试", [f"u{i:02d}" for i in range(1, 8)] + ["u17", "u28", "u29", "u30"],
     "01–07、17、28–30 从工作原理到评测、系统设计和面试追问"),
]


def assign_sec_meta(units):
    """为每个单元的小节分配稳定的进度键（优先小节号）与估读分钟数，导航和路线图共用。"""
    seen = set()
    for u in units:
        extra, meta = 0, []
        for hid, no, text in u.sections:
            m = minutes(*u.cost[hid])
            if u.num:
                key = no or f"{u.uid}:s{extra}"
                if not no:
                    extra += 1
                assert key not in seen, f"重复的小节键：{key}"
                seen.add(key)
            else:
                key = ""
            meta.append((hid, key, no, text, m))
        u.sec_meta = meta


def render_nav(units):
    """左侧目录按五部分分组折叠：每个部分带逐单元进度刻度，各单元支持原位预览小节与已读状态。"""
    groups = []
    for u in units:
        if not u.num:
            continue
        if not groups or groups[-1][0] != u.part:
            groups.append((u.part or "", []))
        groups[-1][1].append(u)

    out = []
    for idx, (part_name, items) in enumerate(groups, 1):
        m = re.match(r"^第([一二三四五六七八九十]+)部分\s*(.+)$", part_name)
        pn, pt = (m.group(1), m.group(2)) if m else (str(idx), part_name)
        pips = "".join(f'<i data-unit="{u.uid}"></i>' for u in items)
        rows = []
        for u in items:
            peek = ('<button type="button" class="u-peek" aria-label="展开小节" aria-expanded="false" '
                    'title="预览小节"><svg class="i" aria-hidden="true"><use href="#i-chevron"/></svg></button>'
                    if u.sec_meta else "")
            mark = (f'<button type="button" class="t" data-unit="{u.uid}" aria-label="整单元标为已读" '
                    f'title="整单元标为已读"></button>' if u.sec_meta else "")
            secs_html = ""
            if u.sec_meta:
                li = [
                    f'<li><a href="#{hid}" data-min="{mins}"'
                    f'{f" data-key=\"{esc(key)}\"" if key else ""}>'
                    f'{f"<span class=n>{no}</span>" if no else ""}<span>{text}</span></a>'
                    f'<button type="button" class="t" data-key="{esc(key)}" aria-label="标为已读" '
                    f'title="标为已读"></button></li>'
                    for hid, key, no, text, mins in u.sec_meta
                ]
                secs_html = (f'<div class="secs-wrap" data-unit="{u.uid}"><div class="secs-in">'
                             f'<ol class="secs" data-unit="{u.uid}">{"".join(li)}</ol></div></div>')
            rows.append(
                f'<div class="u-item" data-unit="{u.uid}">'
                f'<div class="u-row">'
                f'<a class="u" href="#{u.uid}" data-unit="{u.uid}" title="{esc(u.name)}">'
                f'<span class="n">{u.num}</span><span class="u-name">{esc(u.short)}</span></a>'
                f'{peek}{mark}</div>{secs_html}</div>'
            )
        out.append(
            f'<section class="part" data-part="p{idx}">'
            f'<button type="button" class="part-hd" aria-expanded="false" title="{esc(part_name)}">'
            f'<span class="pn">{esc(pn)}</span><span class="pt">{esc(pt)}</span>'
            f'<span class="part-pips" aria-hidden="true">{pips}</span>'
            f'<svg class="i part-chev" aria-hidden="true"><use href="#i-chevron"/></svg></button>'
            f'<div class="part-body"><div class="part-in">{"".join(rows)}</div></div>'
            f'</section>'
        )
    return "".join(out)


def render_tracks(units):
    """路线图筛选按钮（仅在 #roadmap 画布使用）。"""
    valid = {u.uid for u in units if u.num}
    btns = []
    for i, (tid, label, uids, tip) in enumerate(TRACKS):
        if uids is not None:
            bad = [u for u in uids if u not in valid]
            assert not bad, f"路线 {tid} 引用了不存在的单元：{bad}"
            assert uids == [u.uid for u in units if u.uid in uids], f"路线 {tid} 的单元重复或顺序错误"
        on = ' class="on"' if i == 0 else ""
        pressed = "true" if i == 0 else "false"
        uattr = f' data-units="{",".join(uids)}"' if uids is not None else ""
        btns.append(f'<button type="button" data-track="{esc(tid)}"{uattr}{on} '
                    f'aria-pressed="{pressed}" title="{esc(tip)}">{esc(label)}</button>')
    return "".join(btns)


def render_roadmap(units, book):
    """生成交互式 30 单元学习路线图画布（#roadmap）与详情抽屉元数据。"""
    by_uid = {u.uid: u for u in units if u.num}
    RM_W, RM_H = 1236, 828
    W, H = 160, 48
    PAD_X, PAD_TOP, PAD_BOT, GAP_X, GAP_Y = 12, 32, 12, 10, 10

    # 独立里程碑节点：(uid, x, y, w)
    standalone = [
        ("u01", 520, 18, W),
        ("u02", 396, 98, W),
        ("u03", 644, 98, W),
        ("u04", 520, 178, W),
        ("u17", 824, 286, 188),
    ]
    # 分组容器：(gid, label, x, y, cols, uids) —— 严整对齐左右主轴网格
    groups = [
        ("g1", "流程与执行", 20, 264, 3, ["u05", "u06", "u07"]),
        ("g2", "模型与工具", 20, 398, 1, ["u08", "u09", "u10"]),
        ("g3", "上下文与协作", 226, 398, 2, ["u11", "u12", "u13", "u14"]),
        ("g4", "安全与运行", 226, 584, 2, ["u15", "u16"]),
        ("g5", "离线评测", 620, 398, 1, ["u18", "u19", "u20"]),
        ("g6", "统计与线上", 826, 398, 1, ["u21", "u22", "u23"]),
        ("g8", "面试专题", 1032, 398, 1, ["u28", "u29", "u30"]),
        ("g7", "从立项到上线", 316, 718, 4, ["u24", "u25", "u26", "u27"]),
    ]

    boxes, nodes_html, groups_html = {}, [], []

    hubs = {"u01", "u04", "u17"}

    def node_btn(uid, x, y, w, gid=""):
        u = by_uid[uid]
        num = f"{u.num:02d}"
        gattr = f' data-group="{gid}"' if gid else ""
        cls = "rm-node hub" if uid in hubs else "rm-node"
        return (f'<button type="button" class="{cls}" data-unit="{uid}"{gattr} '
                f'data-cx="{x + w / 2:.1f}" data-cy="{y + H / 2:.1f}" '
                f'style="left:{x}px;top:{y}px;width:{w}px;height:{H}px" title="{esc(u.name)}（双击阅读）">'
                f'<span class="rm-num">{num}</span>'
                f'<span class="rm-title">{esc(u.short)}</span>'
                f'<span class="rm-ck" aria-hidden="true"><svg class="i"><use href="#i-check"/></svg></span>'
                f'<span class="rm-bar" aria-hidden="true"><i></i></span></button>')

    placed = set()
    for uid, x, y, w in standalone:
        boxes[uid] = (x, y, w, H)
        nodes_html.append(node_btn(uid, x, y, w))
        placed.add(uid)

    for gid, label, gx, gy, cols, uids in groups:
        cw = 172 if gid == "g1" else W
        rows = (len(uids) + cols - 1) // cols
        gw = PAD_X * 2 + cols * cw + (cols - 1) * GAP_X
        gh = PAD_TOP + rows * H + (rows - 1) * GAP_Y + PAD_BOT
        boxes[gid] = (gx, gy, gw, gh)
        span = f"{by_uid[uids[0]].num:02d}–{by_uid[uids[-1]].num:02d}"
        groups_html.append(
            f'<div class="rm-group" data-group="{gid}" data-units="{",".join(uids)}" '
            f'style="left:{gx}px;top:{gy}px;width:{gw}px;height:{gh}px">'
            f'<span class="rm-glabel">{esc(label)}</span>'
            f'<span class="rm-gspan">{span}</span></div>'
        )
        for idx, uid in enumerate(uids):
            r, c = divmod(idx, cols)
            nx = gx + PAD_X + c * (cw + GAP_X)
            ny = gy + PAD_TOP + r * (H + GAP_Y)
            nodes_html.append(node_btn(uid, nx, ny, cw, gid))
            placed.add(uid)

    assert placed == set(by_uid.keys()), f"路线图缺少或多余单元：{placed ^ set(by_uid.keys())}"

    def pt(key, side, fx=0.5, fy=0.5):
        x, y, w, h = boxes[key]
        if side == "t":
            return x + w * fx, y
        if side == "b":
            return x + w * fx, y + h
        if side == "l":
            return x, y + h * fy
        return x + w, y + h * fy

    def bezier(a, b, mode="v"):
        (x1, y1), (x2, y2) = a, b
        if mode == "h":
            dx = max(24.0, abs(x2 - x1) * 0.5)
            return f"M{x1:.1f},{y1:.1f} C{x1 + dx:.1f},{y1:.1f} {x2 - dx:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
        if mode == "bl":
            # 从上方组底边柔和转弯汇入右侧组左边
            return f"M{x1:.1f},{y1:.1f} C{x1:.1f},{y2:.1f} {x1 + (x2 - x1) * 0.45:.1f},{y2:.1f} {x2:.1f},{y2:.1f}"
        dy = max(24.0, abs(y2 - y1) * 0.5)
        return f"M{x1:.1f},{y1:.1f} C{x1:.1f},{y1 + dy:.1f} {x2:.1f},{y2 - dy:.1f} {x2:.1f},{y2:.1f}"

    # 16 条零交叉平滑贝塞尔连线：(src, src_side, src_f, dst, dst_side, dst_f, mode, dash, tracks)
    edge_defs = [
        ("u01", "b", 0.5, "u02", "t", 0.5, "v", False, "all build eval interview"),
        ("u01", "b", 0.5, "u03", "t", 0.5, "v", False, "all build eval interview"),
        ("u02", "b", 0.5, "u04", "t", 0.5, "v", False, "all build eval interview"),
        ("u03", "b", 0.5, "u04", "t", 0.5, "v", False, "all build eval interview"),
        ("u04", "b", 0.5, "g1", "t", 0.5, "v", False, "all build interview"),
        ("u04", "b", 0.5, "u17", "t", 0.5, "v", False, "all eval"),
        ("g1", "r", 0.5, "u17", "l", 0.5, "h", True, "all interview"),
        ("g1", "b", 0.28, "g2", "t", 0.5, "v", False, "all build"),
        ("g1", "b", 0.72, "g3", "t", 0.5, "v", False, "all build"),
        ("g2", "b", 0.5, "g4", "l", 0.5, "bl", False, "all build"),
        ("g3", "b", 0.5, "g4", "t", 0.5, "v", False, "all build"),
        ("u17", "b", 0.5, "g5", "t", 0.5, "v", False, "all eval"),
        ("g5", "r", 0.5, "g6", "l", 0.5, "h", False, "all eval"),
        ("u17", "b", 0.5, "g8", "t", 0.5, "v", False, "all interview"),
        ("g4", "b", 0.5, "g7", "t", 0.25, "v", False, "all"),
        ("g6", "b", 0.5, "g7", "t", 0.75, "v", False, "all eval"),
    ]
    paths_html = []
    for src, ss, sf, dst, ds, df, mode, dash, tracks in edge_defs:
        a = pt(src, ss, sf if ss in "tb" else 0.5, sf if ss in "lr" else 0.5)
        b = pt(dst, ds, df if ds in "tb" else 0.5, df if ds in "lr" else 0.5)
        # 终点留 2px 给箭头
        bx, by = b
        if ds == "t":
            by -= 2
        elif ds == "l":
            bx -= 2
        d = bezier(a, (bx, by), mode=mode)
        dcls = "rm-edge dash" if dash else "rm-edge"
        paths_html.append(
            f'<path class="{dcls}" d="{d}" data-from="{src}" data-to="{dst}" '
            f'data-tracks="{tracks}" marker-end="url(#rm-arr)"/>'
        )

    # 全书视图提供相关主题，选读视图按 TRACKS 翻页，不把相关单元当成必读前提。
    adj = {
        "u01": ["u02", "u03"], "u02": ["u04", "u08"], "u03": ["u04", "u09"], "u04": ["u05", "u17"],
        "u05": ["u06", "u24"], "u06": ["u07", "u08", "u13"], "u07": ["u10", "u11", "u14"],
        "u08": ["u09", "u28"], "u09": ["u10", "u15"], "u10": ["u14"],
        "u11": ["u12"], "u12": ["u13"], "u13": ["u19", "u28"], "u14": ["u15"],
        "u15": ["u16", "u22"], "u16": ["u25"],
        "u17": ["u18", "u19", "u21"], "u18": ["u19"], "u19": ["u20"], "u20": ["u23"],
        "u21": ["u22", "u23", "u26"], "u22": ["u23"], "u23": ["u26", "u27"],
        "u24": ["u25"], "u25": ["u26"], "u26": ["u27"], "u27": [],
        "u28": ["u29"], "u29": ["u30"], "u30": [],
    }
    rev = {uid: [] for uid in by_uid}
    for s, ds in adj.items():
        for d in ds:
            rev[d].append(s)

    rm_data = {}
    for uid, u in by_uid.items():
        rm_data[uid] = {
            "num": u.num,
            "short": u.short,
            "name": u.name,
            "part": u.part or "",
            "chars": u.chars,
            "thesis": book.resolve_xrefs(book.inline(u.thesis)),
            "secs": [[hid, key, no or "", text, m] for hid, key, no, text, m in u.sec_meta],
            "prev": rev[uid],
            "next": adj[uid],
        }
    data_json = json.dumps(rm_data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    edges_svg = (
        f'<svg class="rm-edges" viewBox="0 0 {RM_W} {RM_H}" width="{RM_W}" height="{RM_H}" aria-hidden="true">'
        f'<defs>'
        f'<marker id="rm-arr" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
        f'<path d="M1,1.5 L8.5,5 L1,8.5 z" class="rm-ah"/></marker>'
        f'<marker id="rm-arr-on" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto">'
        f'<path d="M1,1.5 L8.5,5 L1,8.5 z" class="rm-ah-on"/></marker>'
        f'</defs>'
        + "".join(paths_html)
        + "</svg>"
    )
    track_pills = render_tracks(units)
    return (
        f'<article class="unit roadmap-view" id="roadmap" data-unit="roadmap" data-label="路线图">'
        f'<h1 class="vh">学习路线图</h1>'
        f'<div class="rm-shell">'
        f'<div class="rm-stage" data-w="{RM_W}" data-h="{RM_H}">'
        f'<div class="rm-board" style="width:{RM_W}px;height:{RM_H}px">'
        f'{edges_svg}{"".join(groups_html)}{"".join(nodes_html)}</div>'
        f'<div class="rm-tracks" role="group" aria-label="阅读路线">{track_pills}</div>'
        f'<div class="rm-tools">'
        f'<button type="button" class="rm-next" title="定位到下一个未读单元">'
        f'<span class="rm-ring">'
        f'<svg viewBox="0 0 36 36" aria-hidden="true"><circle class="rm-rt" cx="18" cy="18" r="14"/>'
        f'<circle class="rm-rf" cx="18" cy="18" r="14"/></svg>'
        f'<span class="rm-rtxt">0/30</span></span>'
        f'<span class="rm-nlbl">从 01 开始</span></button>'
        f'<span class="rm-sep" aria-hidden="true"></span>'
        f'<button type="button" class="icon rm-zi" aria-label="放大" title="放大">'
        f'<svg class="i" aria-hidden="true"><use href="#i-plus"/></svg></button>'
        f'<button type="button" class="icon rm-zo" aria-label="缩小" title="缩小">'
        f'<svg class="i" aria-hidden="true"><use href="#i-minus"/></svg></button>'
        f'<button type="button" class="icon rm-fit" aria-label="适应画布" title="适应画布">'
        f'<svg class="i" aria-hidden="true"><use href="#i-fit"/></svg></button>'
        f'</div>'
        f'</div>'
        f'<aside class="rm-drawer" hidden aria-label="单元详情"></aside>'
        f'</div>'
        f'<script type="application/json" id="rm-data">{data_json}</script>'
        f'</article>'
    )


def fill(template, **parts):
    for key, value in parts.items():
        mark = "{{" + key + "}}"
        assert template.count(mark) == 1, f"page.html 里要有且只有一个 {mark}"
        template = template.replace(mark, value)
    return template


def main():
    answers = json.loads((CONTENT / "answers.json").read_text(encoding="utf-8"))
    units, intro = load()
    book = Book(units, answers)
    main_html = render_units(units, intro, book)
    assign_sec_meta(units)
    main_html = main_html + "\n" + render_roadmap(units, book)
    if book.missing:
        sys.exit("这些自测题没有答案（answers.json 的键要和题目原文一样）：\n- " + "\n- ".join(book.missing))
    stale = sorted(answers.keys() - book.questions)
    if stale:
        sys.exit("answers.json 里有正文未使用的答案：\n- " + "\n- ".join(stale))
    uncited = sorted({p.stem for p in (ROOT / "examples").glob("u[0-9][0-9]_*.py")} - book.cited)
    if uncited:
        sys.exit("这些例子在正文里一次都没提到：" + "、".join(uncited))
    page = fill((SITE / "page.html").read_text(encoding="utf-8"),
                css=(SITE / "style.css").read_text(encoding="utf-8") + diagrams.site_css(),
                js="\n".join((SITE / name).read_text(encoding="utf-8") for name in ("app.js", "figures.js", "roadmap.js")),
                nav=render_nav(units), main=main_html)
    page = book.resolve_xrefs(page)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(page, encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}：{len(units) - 1} 个单元，{len(answers)} 道自测题，"
          f"{len(book.cited)} 个例子，{len(page.encode()) // 1024} KB")


if __name__ == "__main__":
    main()
