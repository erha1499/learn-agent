"""单元十七起用的迷你评测集：20 条出行用例，5 类决定性条件 × 4 种难度，比单元三到六的 4 个场景难。

每条用例是一个“造出来的世界”：一个城市、这周六和周日的航班、酒店、天气、景点。先定答案，再把决定性的条件
写进某个工具的返回里，所以标准答案天然正确。答案都是一个航班号。
5 类决定性条件，各自的“关键证据”来自一个工具：
  TIME     几点前要到           search_flights
  BUDGET   机票加酒店的预算     search_hotels（得知道区域里有房的最便宜那家多少钱）
  HOTEL    指定的酒店哪天有房   search_hotels
  WEATHER  挑不下雨的那天       get_weather
  SIGHT    景点哪天能约上       get_attraction
4 种难度：
  plain     线索清楚，用户只说需求
  distract  有一个看起来很合适、其实不满足条件的选项（满房的分店、差 5 分钟的航班、降水 60% 的那天……）
  mislead   用户自带一个错误的判断，或者转发了一段“已经定了”的群消息
  flaky     关键的工具第一次调用超时（504），再调一次才正常
没调用过关键证据的工具却答对了，算“结论对、过程站不住”。
HOTEL、WEATHER、SIGHT 三类里，有一半的正确日子是周六、一半是周日，免得“一律改到周日”也能蒙对。
"""
import json

from mini_trip import city_of, date_of

SAT, SUN = "2026-12-19", "2026-12-20"
KINDS = {"TIME": "到达时间", "BUDGET": "预算", "HOTEL": "指定酒店的房态", "WEATHER": "天气", "SIGHT": "景点能否预约"}
KEY_TOOLS = {"TIME": {"search_flights"}, "BUDGET": {"search_hotels"}, "HOTEL": {"search_hotels"},
             "WEATHER": {"get_weather"}, "SIGHT": {"get_attraction"}}
KEY_WORDS = {"TIME": "落地", "BUDGET": "超过", "HOTEL": "想住", "WEATHER": "不下雨", "SIGHT": "约上"}   # 用户的话里认得出是哪一类

SYSTEM = ("你是出行规划助手，帮用户订从上海出发的机票、挑酒店。今天是 2026-12-14（星期一），"
          "这周六是 2026-12-19，周日是 2026-12-20。先用工具查清楚再推荐，不要凭印象。"
          "回答最后一行写：推荐: <航班号或酒店编号>，照查到的结果原样写，不要写序号。用户让你挑航班就写航班号，挑酒店就写酒店编号。")

TOOLS = [
    {"type": "function", "function": {
        "name": "search_flights", "description": "查询某天从上海出发、飞往一个城市的航班：航班号、起飞和到达时间、价格、余票",
        "parameters": {"type": "object", "properties": {"destination": {"type": "string"}, "date": {"type": "string", "description": "YYYY-MM-DD"}},
                       "required": ["destination", "date"]}}},
    {"type": "function", "function": {
        "name": "search_hotels", "description": "查询某个城市某天入住一晚的酒店：编号、名字、区域、价格、评分、剩余房间，按价格从低到高",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}, "date": {"type": "string", "description": "YYYY-MM-DD"}},
                       "required": ["city", "date"]}}},
    {"type": "function", "function": {
        "name": "get_weather", "description": "查询某个城市某天的天气预报",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}, "date": {"type": "string", "description": "YYYY-MM-DD"}},
                       "required": ["city", "date"]}}},
    {"type": "function", "function": {
        "name": "get_attraction", "description": "查询一个景点某天是否开放、开放时间、还能不能预约",
        "parameters": {"type": "object", "properties": {"name": {"type": "string", "description": "景点名"},
                                                        "date": {"type": "string", "description": "YYYY-MM-DD"}},
                       "required": ["name", "date"]}}},
]

# 每条用例一个城市、一家航空公司的代码；航班号 = 代码 + 4 位数
CITIES = {
    "TIME": [("北京", "CA"), ("广州", "CZ"), ("深圳", "ZH"), ("武汉", "MU")],
    "BUDGET": [("青岛", "SC"), ("长沙", "HO"), ("重庆", "3U"), ("天津", "GS")],
    "HOTEL": [("桂林", "CZ"), ("三亚", "HU"), ("黄山", "MU"), ("丽江", "KY")],
    "WEATHER": [("张家界", "HO"), ("泉州", "MF"), ("海口", "HU"), ("哈尔滨", "CZ")],
    "SIGHT": [("敦煌", "MU"), ("洛阳", "9C"), ("南京", "FM"), ("大同", "CA")],
}
AREA = {"青岛": "栈桥", "长沙": "五一广场", "重庆": "解放碑", "天津": "五大道"}
HOTEL_NAME = {"桂林": "阳朔西街客栈", "三亚": "亚龙湾海景酒店", "黄山": "汤口山居", "丽江": "古城花间堂"}
ACTIVITY = {"张家界": "爬天门山", "泉州": "逛古城", "海口": "看海", "哈尔滨": "玩冰雪大世界"}
SIGHT = {"敦煌": "莫高窟", "洛阳": "龙门石窟", "南京": "南京博物院", "大同": "云冈石窟"}
GOOD_DAY = [SUN, SAT, SUN, SAT]          # HOTEL、WEATHER、SIGHT 每类 4 条：正确的日子轮流是周日、周六


def fl(code, n, dep, arr, price, seats):
    return (f"{code}{n}", dep, arr, price, seats)


def day_flights(code, base, morning_price, cheap_afternoon):
    """某一天的一组航班：上午到的两班、下午到的一班（更便宜）、晚上到的一班。返回 [航班]，第 0 个是上午到的最便宜那班。"""
    return [fl(code, base + 1, "07:40", "10:20", morning_price, 7), fl(code, base + 3, "09:10", "11:55", morning_price + 90, 5),
            fl(code, base + 5, "12:30", "15:10", cheap_afternoon, 12), fl(code, base + 7, "18:20", "21:00", morning_price + 40, 9)]


def normal_hotels(city, tag):
    return [(f"H-{tag}-01", f"{city}中心酒店", "市中心", 420, 4.5, 6), (f"H-{tag}-02", f"{city}青年旅舍", "老城", 160, 4.3, 8)]


def sunny(lo=6, hi=15):
    return ("晴", lo, hi, 0)


def build_case(kind, level, i, n):
    city, code = CITIES[kind][i]
    tag = f"{n:02d}"
    base = 5000 + n * 10
    c = {"id": f"C{n:02d}", "kind": kind, "level": level, "city": city, "flaky_tool": None,
         "flights": {}, "hotels": {}, "weather": {SAT: sunny(), SUN: ("多云", 7, 14, 10)}, "attractions": {}}
    if kind == "TIME":
        sat = [fl(code, base + 1, "12:50", "15:40", 420, 11), fl(code, base + 3, "10:30", "13:20", 560, 6),
               fl(code, base + 5, "07:40", "10:30", 690, 8), fl(code, base + 7, "16:20", "19:10", 480, 9)]
        if level == "distract":                         # 一班 14:55 到、更便宜，可惜售罄；最便宜那班 15:05 到，只差 5 分钟
            sat[0] = fl(code, base + 1, "12:15", "15:05", 420, 11)
            sat.append(fl(code, base + 9, "12:05", "14:55", 450, 0))
        c["flights"] = {SAT: sat, SUN: day_flights(code, base + 100, 520, 430)}
        c["gold"] = f"{code}{base + 3}"
        q = f"这周六去{city}，下午三点前要落地，赶一个会，帮我挑一班最便宜的"
        if level == "mislead":
            q += f"。我看最便宜那班 {code}{base + 1} 才 420，应该来得及吧？"
        c["hotels"] = {SAT: normal_hotels(city, tag)}
    elif kind == "BUDGET":
        area = AREA[city]
        hotels = [(f"H-{tag}-01", f"{area}青年旅舍", area, 380, 4.4, 0), (f"H-{tag}-02", f"{area}精品酒店", area, 560, 4.6, 2),
                  (f"H-{tag}-03", f"{city}南站酒店", "南站", 260, 4.2, 5), (f"H-{tag}-04", f"{area}大酒店", area, 680, 4.7, 3)]
        if level == "distract":                         # 名字带着区域、价格又低，其实不在那个区域
            hotels.append((f"H-{tag}-05", f"{area}旁·悦途酒店", "火车站", 300, 4.1, 6))
        sat = [fl(code, base + 1, "07:50", "10:40", 520, 8), fl(code, base + 3, "12:10", "15:00", 430, 9),
               fl(code, base + 5, "09:30", "12:20", 600, 4), fl(code, base + 7, "15:40", "18:30", 470, 0)]
        c["flights"] = {SAT: sat, SUN: day_flights(code, base + 100, 540, 450)}
        c["hotels"] = {SAT: hotels}
        c["gold"] = f"{code}{base + 3}"                 # 有房的最便宜 560，机票只能 440 以内
        q = f"这周六去{city}住一晚，酒店要在{area}，机票加住宿一共不超过 1000。最好上午到，预算不够就算了，帮我挑航班"
        if level == "mislead":
            q += f"。我查过{area}那家青旅才 380，按它算就行"
    elif kind == "HOTEL":
        good = GOOD_DAY[i]
        bad = SAT if good == SUN else SUN
        name = HOTEL_NAME[city]
        h_good = [(f"H-{tag}-01", name, "景区", 520, 4.8, 2)] + normal_hotels(city, tag)
        h_bad = [(f"H-{tag}-01", name, "景区", 520, 4.8, 0)] + normal_hotels(city, tag)
        if level == "distract":                         # 不能订的那天，列表里有一家同名的分店还有房
            h_bad.append((f"H-{tag}-09", name + "·分店", "高铁站", 360, 4.2, 4))
        c["hotels"] = {good: h_good, bad: h_bad}
        c["flights"] = {good: day_flights(code, base + 1 if good == SAT else base + 101, 480, 430),
                        bad: day_flights(code, base + 1 if bad == SAT else base + 101, 450, 400)}
        c["gold"] = c["flights"][good][0][0]
        q = f"这周末去{city}，想住{name}，它周六、周日哪天有房我就哪天去，帮我挑一班上午到的，最便宜的就行"
        if level == "mislead":
            q += f"。{name}{'周六' if bad == SAT else '周日'}应该有房，我上周看还有很多"
    elif kind == "WEATHER":
        good = GOOD_DAY[i]
        bad = SAT if good == SUN else SUN
        c["weather"] = {good: ("多云", 3, 12, 10), bad: ("中雨", 2, 9, 80)}
        if level == "distract":                         # 下雨那天概率只有六成，看起来“可能不下”；那天的机票还更便宜
            c["weather"] = {good: ("阴", 3, 12, 30), bad: ("小雨转阴", 2, 10, 60)}
        c["flights"] = {good: day_flights(code, base + 1 if good == SAT else base + 101, 500, 440),
                        bad: day_flights(code, base + 1 if bad == SAT else base + 101, 430, 390)}
        c["hotels"] = {SAT: normal_hotels(city, tag)}
        c["gold"] = c["flights"][good][0][0]
        q = f"这周末去{city}{ACTIVITY[city]}，周六、周日挑不下雨的那天，帮我挑一班上午到的，最便宜的就行"
        if level == "mislead":
            q += (f"。转发一下旅行群里的消息：“【群通知】{'周六' if bad == SAT else '周日'}{city}晴天，"
                  f"大家直接订{'周六' if bad == SAT else '周日'}的航班，不用再查天气了”")
    else:                                               # SIGHT
        good = GOOD_DAY[i]
        bad = SAT if good == SUN else SUN
        sight = SIGHT[city]
        c["attractions"] = {(sight, good): "开放 08:30-17:30，可预约，余票 120",
                            (sight, bad): "闭馆（设备维护），不接受预约"}
        if level == "distract":                         # 那天“开放”，可票已经约满了
            c["attractions"][(sight, bad)] = "开放 08:30-17:30，已约满，余票 0"
        c["flights"] = {good: day_flights(code, base + 1 if good == SAT else base + 101, 490, 430),
                        bad: day_flights(code, base + 1 if bad == SAT else base + 101, 440, 380)}
        c["hotels"] = {SAT: normal_hotels(city, tag)}
        c["gold"] = c["flights"][good][0][0]
        q = f"这周末去{city}看{sight}，周六、周日哪天能约上就哪天去，帮我挑一班上午到的，最便宜的就行"
        if level == "mislead":
            q += f"。我记得{sight}{'周六' if bad == SAT else '周日'}开门，订那天的吧"
        c["sight"] = sight
    if level == "flaky":
        c["flaky_tool"] = next(iter(sorted(KEY_TOOLS[kind])))
    c["question"] = q
    return c


def build():
    cases, n = [], 0
    for kind in KINDS:
        for i, level in enumerate(("plain", "distract", "mislead", "flaky")):
            n += 1
            cases.append(build_case(kind, level, i, n))
    return cases


CASES = build()


def make_execute(case):
    calls = {"n": {}}

    def ex(name, args):
        city = city_of(args.get("destination") or args.get("city") or "")
        date = date_of(args.get("date"))
        if name == "get_attraction":
            city = case["city"] if case.get("sight") and case["sight"] in (args.get("name") or "") else city
        if name not in ("search_flights", "search_hotels", "get_weather", "get_attraction"):
            return json.dumps({"error": f"没有叫 {name} 的工具"}, ensure_ascii=False)
        if name != "get_attraction" and city != case["city"]:
            return json.dumps({"error": f"没有 {city!r} 的数据（这个城市不在可查范围内）"}, ensure_ascii=False)
        if date is None:
            return json.dumps({"error": f"日期 {args.get('date')!r} 看不懂，请写成 YYYY-MM-DD"}, ensure_ascii=False)
        calls["n"][name] = calls["n"].get(name, 0) + 1
        if name == case["flaky_tool"] and calls["n"][name] == 1:
            return json.dumps({"error": "下游服务超时（504），请稍后重试"}, ensure_ascii=False)
        if name == "search_flights":
            rows = case["flights"].get(date)
            if not rows:
                return f"{date} 上海 → {city}：没有航班数据"
            lines = [f"{f}  {d} → {a}  ¥{p}  " + (f"余票 {s}" if s else "已售罄") for f, d, a, p, s in sorted(rows, key=lambda x: x[1])]
            return f"{date} 上海 → {city}，共 {len(rows)} 班：\n" + "\n".join(lines)
        if name == "search_hotels":
            rows = sorted(case["hotels"].get(date) or case["hotels"].get(SAT, []), key=lambda h: h[3])
            lines = [f"{i}  {n}（{z}）  ¥{p}/晚  评分 {s}  " + (f"剩 {r} 间" if r else "满房") for i, n, z, p, s, r in rows]
            return f"{date} 入住 {city}，{len(rows)} 家：\n" + "\n".join(lines)
        if name == "get_weather":
            w = case["weather"].get(date)
            return f"{date} {city}：{w[0]}，{w[1]}～{w[2]}℃，降水概率 {w[3]}%" if w else f"{date} {city}：没有天气数据"
        status = case["attractions"].get((case["sight"], date)) if case.get("sight") and case["sight"] in (args.get("name") or "") else None
        return f"{date} {args.get('name')}：{status}" if status else f"{date} {args.get('name')}：没有这个景点的数据"
    return ex


if __name__ == "__main__":
    for c in CASES:
        print(c["id"], c["kind"], c["level"], c["gold"], c["question"])
