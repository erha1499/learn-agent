"""核对正文里的数字都来自录下的运行。只用标准库，不需要 key。

    python scripts/check.py

1. 跑一遍 examples/ 里所有 uNN_*.py（调模型的加 --replay），任何一个报错就失败；
2. 从正文（content/NN-*.md）里取有辨识度的数字：带小数的，或不小于 100 的整数。
   跳过代码块、标题、「自测」「延伸阅读」，跳过年份、节号（11.3）、模型版本号（Opus 4.6）；
3. 每个数字要能在例子打印出来的结果里找到：先找本单元的例子，再找所有例子（引用别的单元的结果）。
   在本单元的输出里，正文四舍五入过的也算：“5.7”对得上 5.68，“约 640”“2,500”对得上 638、2,514，“31%”对得上 0.31；
   到别的单元的输出里找，必须完全相等，不然几万个数字里总能撞上一个差不多的；
4. 不是本书实验量出来的数字（引用的文章和榜单、定下的门槛、举例的算术），登记在 scripts/check_allow.txt，写明来由。
   清单里的数字已经不在那个单元的正文里，也算失败，免得清单越积越旧。来由是“待查”的只提醒，不算失败。

只核对数字在输出里出现过，不核对它出现在哪一行：把 666 错写成本单元输出里另一个现成的 667，这里查不出来。
"""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTENT, EXAMPLES, ALLOW = ROOT / "content", ROOT / "examples", ROOT / "scripts" / "check_allow.txt"
SKIP_SECTIONS = ("自测", "延伸阅读")
OWN_ONLY = ("u28_survey.py",)                       # 面经统计不是实验结果，几百个比例只给本单元对，不进全书的池子
APPROX = ("约", "近", "大约", "接近", "超过", "不到")       # 数字前面有这些字，按有效数字比
MODEL = re.compile(r"(Opus|Sonnet|Haiku|Claude|GPT|Gemini|Linux|Python|Terminal-Bench|CursorBench|OSWorld|Verified)[- ]?$")

# 正文里的数字：1,266、2,220.5 这样带千分位的，或者普通的整数和小数；紧挨着字母的（S4、p90、qwen3.7）不算
NUM = re.compile(r"(?<![A-Za-z\d.,_/-])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![A-Za-z\d_]|\.\d)")
OUT_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
YEAR = re.compile(r"20[0-3]\d")
SECTION = re.compile(r"^## (\d{1,2}\.\d{1,2}) ", re.M)


def run(path):
    """跑一个例子，返回打印出来的内容。"""
    args = [sys.executable, str(path)]
    if "--replay" in path.read_text(encoding="utf-8"):
        args.append("--replay")
    env = {**os.environ, "OPENAI_API_KEY": ""}       # 清掉 key：哪个例子没走录下的结果，就会报错
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, env=env, timeout=600)
    return path, p.returncode, p.stdout, p.stderr


def numbers(text):
    """打印输出里的数字，去掉千分位，转成 Decimal。"""
    out = set()
    for m in OUT_NUM.finditer(text):
        s = m.group().replace(",", "")
        if s.count(".") <= 1 and not s.endswith("."):
            out.add(Decimal(s))
    return out


def matches(token, before, after, pool, rounded=True):
    """正文里的一个数字在不在 pool 里：完全相等，或（rounded 时）按正文写的精度四舍五入后相等。"""
    t = Decimal(token.replace(",", ""))
    if t in pool:
        return True
    if not rounded:
        return False
    exp = t.as_tuple().exponent                       # 小数位数：5.7 是 -1，640 是 0
    step = Decimal(1).scaleb(exp)
    approx = before.rstrip().endswith(APPROX) or after.lstrip().startswith(("左右", "多"))
    if exp == 0 and t >= 100 and (approx or t % 10 == 0):   # “约 640”“2,500”：末尾的 0 当作取整，不算有效数字
        digits = str(int(t)).rstrip("0")
        step = Decimal(10) ** (len(str(int(t))) - max(len(digits), 2))
    candidates = list(pool)
    if after.startswith("%"):
        candidates += [c * 100 for c in pool if c <= 1]
    half = step / 2
    return any(abs(c - t) <= half for c in candidates)


def claims(path, sections):
    """一个单元正文里要核对的数字：(行号, 数字, 前文, 后文)。"""
    out, in_code, sec = [], False, ""
    for i, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        if line.startswith("```"):
            in_code = not in_code
            continue
        if line.startswith("## "):
            sec = line[3:].strip()
        if in_code or line.startswith("#") or sec in SKIP_SECTIONS:
            continue
        for m in NUM.finditer(line):
            tok = m.group(1)
            val = tok.replace(",", "")
            before, after = line[:m.start()], line[m.end():]
            if "." not in val and int(val) < 100:
                continue
            if YEAR.fullmatch(val) and not after.startswith(("%", " token", " 次", " 秒")):
                continue
            if val in sections and not after.startswith("%"):
                continue
            if MODEL.search(before):
                continue
            out.append((i, tok, before, after))
    return out


def load_allow():
    """check_allow.txt：每行“单元 | 来由 | 数字 数字 ……”。"""
    allow = {}
    for n, line in enumerate(ALLOW.read_text(encoding="utf-8").split("\n"), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        unit, reason, nums = [s.strip() for s in line.split("|")]
        for tok in nums.split():
            allow.setdefault((unit, tok.replace(",", "")), []).append((reason, n))
    return allow


def main():
    scripts = sorted(EXAMPLES.glob("u[0-9][0-9]_*.py"))
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        results = list(pool.map(run, scripts))
    failed = [(p, err) for p, code, _, err in results if code != 0]
    for p, err in failed:
        tail = err.strip().split("\n")[-1] if err.strip() else "（没有报错信息）"
        print(f"例子跑失败：{p.relative_to(ROOT)}：{tail}")
    outputs = {p.name[:3]: [] for p, *_ in results}
    for p, _, out, _ in results:
        outputs[p.name[:3]].append(out)
    own_pool = {k: numbers("\n".join(v)) for k, v in outputs.items()}
    all_pool = numbers("\n".join(out for p, _, out, _ in results if p.name not in OWN_ONLY))

    units = sorted(CONTENT.glob("[0-9][0-9]-*.md"))
    sections = set(SECTION.findall("\n".join(u.read_text(encoding="utf-8") for u in units)))
    allow = load_allow()
    used, missing, pending, checked = set(), [], [], 0
    for path in units:
        unit = path.name[:2]
        own = own_pool.get(f"u{unit}", set())
        for line, tok, before, after in claims(path, sections):
            checked += 1
            if matches(tok, before, after, own) or matches(tok, before, after, all_pool, rounded=False):
                continue
            key = (unit, tok.replace(",", ""))
            if key in allow:
                used.add(key)
                if any(r.startswith("待查") for r, _ in allow[key]):
                    pending.append((path.name, line, tok, allow[key][0][0]))
                continue
            missing.append((path.name, line, tok, (before[-30:] + "【" + tok + "】" + after[:20]).strip()))

    stale = sorted(set(allow) - used)
    for name, line, tok, ctx in missing:
        print(f"content/{name}:{line}  {tok} 在例子的输出里找不到：{ctx}")
    for unit, tok in stale:
        rows = "、".join(str(n) for _, n in allow[(unit, tok)])
        print(f"scripts/check_allow.txt:{rows}  单元 {unit} 的 {tok} 已经不在正文里，或者已经能在输出里找到，从清单删掉")
    for name, line, tok, reason in pending:
        print(f"提醒 content/{name}:{line}  {tok}：{reason}")

    ok = not (failed or missing or stale)
    print(f"{len(scripts)} 个例子{'全部跑通' if not failed else f'有 {len(failed)} 个失败'}；"
          f"正文 {checked} 个数字，{checked - len(missing) - len(used)} 个对得上输出，"
          f"{len(used)} 个登记在 check_allow.txt" + (f"（其中 {len(pending)} 个待查）" if pending else "") +
          (f"，{len(missing)} 个找不到" if missing else "") + (f"，清单里 {len(stale)} 条过期" if stale else ""))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
