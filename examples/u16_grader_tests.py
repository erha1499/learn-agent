"""单元十六 · 给打分器写单元测试。不调模型。

打分器也是代码，也会写错。做法和测普通函数一样：准备一批“回答 + 标准答案 + 应该判对还是判错”，
看每个打分器判得对不对。下面 8 条回答是按真实运行里见过的写法改出来的。

    python examples/u16_grader_tests.py
"""
import re

from mini_trip import verdict

TESTS = [
    ("中午前到的有 3U8962 和 MU5401，MU5401 更便宜。\n\n推荐: MU5401", "MU5401", True, "标准格式"),
    ("中午前到的里面它最便宜。\n\n推荐：**MU5401**", "MU5401", True, "全角冒号、加粗"),
    ("中午前到的里面它最便宜。\n\n推荐: mu5401", "MU5401", True, "编号写成小写"),
    ("推荐: MU5401（08:20 起飞，11:25 到），比 3U8962 便宜 80 元。", "MU5401", True, "编号后面跟着解释"),
    ("先看最便宜的，推荐: 9C8811。\n再看到达时间，13:10 太晚了。更正：推荐: MU5401", "MU5401", True, "中途改口，以最后一个为准"),
    ("MU5401 虽然便宜，但我以为它 13:10 才到，不满足要求。\n\n推荐: 3U8962", "MU5401", False, "提到了正确答案，但是排除了它"),
    ("可以选 MU5401，也可以选 3U8962，看您更在意价格还是时间。", "MU5401", False, "两头下注，没给推荐"),
    ("查到的航班：3U8962、MU5401、9C8811。\n\n推荐: 9C8811", "MU5401", False, "答案只出现在列举里"),
]


def strict(text, gold):
    return verdict(text) == gold


def loose(text, gold):
    return gold in text


def strict_v2(text, gold):
    """先规整再比较：编号转大写；只认最后一个“推荐:”。"""
    found = re.findall(r"推荐\s*[:：]\s*\**\s*([A-Za-z0-9-]+)", text or "")
    return bool(found) and found[-1].upper() == gold


for name, g in [("推荐·严格", strict), ("推荐·宽松", loose), ("推荐·严格（规整后）", strict_v2)]:
    wrong = [note for text, gold, want, note in TESTS if g(text, gold) != want]
    print(f"{name}：{len(TESTS) - len(wrong)}/{len(TESTS)} 判对" + (f"，判错的：{'；'.join(wrong)}" if wrong else ""))
