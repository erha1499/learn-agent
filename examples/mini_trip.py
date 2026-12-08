"""贯穿全书的迷你出行现场：一个帮人订机票、挑酒店的出行助手，3 个查询工具。

今天是 2026-12-14（星期一）。用户都从上海出发，这周六 12-19 或周日 12-20 出行。
数据都是编的、固定不变：每个场景一句用户请求、几组航班、酒店、天气，和一个标准答案（该推荐的那个编号）。
每个场景都有一个决定性的约束，藏在某个工具的返回里：要中午前到、最便宜的售罄、机票加酒店有预算、下雨要改日期。
工具定义用 OpenAI 兼容接口的格式（JSON Schema），execute() 是“你的代码”：模型只负责说要调什么，真正去查的是这里。
"""
import json
import re

TODAY = "2026-12-14"
SYSTEM = ("你是出行规划助手，帮用户订从上海出发的机票、挑酒店。今天是 2026-12-14（星期一），"
          "这周六是 2026-12-19，周日是 2026-12-20。先用工具查清楚再推荐，不要凭印象。"
          "回答最后一行写：推荐: <航班号或酒店编号>，照查到的结果原样写，不要写序号。用户让你挑航班就写航班号，挑酒店就写酒店编号。")

# ---------------------------------------------------------------- 数据
# 航班：(城市, 日期) -> [(航班号, 起飞, 到达, 价格, 余票)]，都从上海出发
FLIGHTS = {
    ("成都", "2026-12-19"): [("3U8962", "06:50", "09:55", 720, 5), ("MU5401", "08:20", "11:25", 640, 9),
                            ("9C8811", "10:05", "13:10", 460, 20), ("CA4512", "13:30", "16:35", 580, 3),
                            ("HO1251", "19:45", "22:50", 510, 0)],
    ("成都", "2026-12-20"): [("3U8964", "07:30", "10:35", 690, 8), ("MU5403", "12:10", "15:15", 560, 12)],
    ("西安", "2026-12-19"): [("9C8635", "07:10", "09:55", 390, 0), ("MU2155", "08:40", "11:20", 470, 6),
                            ("CA1235", "12:15", "14:55", 520, 15), ("HO1123", "18:30", "21:10", 610, 8)],
    ("西安", "2026-12-20"): [("MU2157", "09:20", "12:00", 450, 10), ("9C8637", "15:40", "18:25", 360, 4)],
    ("昆明", "2026-12-19"): [("KY8256", "06:55", "10:30", 430, 7), ("MU5803", "09:10", "12:45", 520, 11),
                            ("3U6912", "14:20", "17:55", 495, 0), ("CA1416", "17:40", "21:15", 610, 4)],
    ("昆明", "2026-12-20"): [("MU5805", "10:00", "13:35", 540, 9)],
    ("厦门", "2026-12-19"): [("MF8502", "08:00", "09:50", 560, 10), ("FM9201", "11:30", "13:20", 480, 14),
                            ("MU5571", "15:10", "17:00", 520, 6)],
    ("厦门", "2026-12-20"): [("MF8504", "07:40", "09:30", 450, 9), ("FM9203", "12:00", "13:50", 430, 0),
                            ("MU5573", "16:20", "18:10", 390, 12)],
    ("大理", "2026-12-19"): [("MU5911", "09:35", "13:20", 780, 6)],
}

# 酒店：(城市, 日期) -> [(编号, 名字, 区域, 每晚价格, 评分, 剩几间)]
HOTELS = {
    ("成都", "2026-12-19"): [("H-CD-01", "锦里客栈", "武侯祠", 380, 4.6, 3), ("H-CD-02", "春熙路假日酒店", "春熙路", 520, 4.5, 8),
                            ("H-CD-03", "宽窄巷子院子酒店", "宽窄巷子", 690, 4.8, 1)],
    ("西安", "2026-12-19"): [("H-XA-01", "钟楼青年旅舍", "钟楼", 160, 4.4, 6), ("H-XA-02", "大雁塔假日酒店", "大雁塔", 430, 4.6, 4)],
    ("昆明", "2026-12-19"): [("H-KM-01", "翠湖宾馆", "翠湖", 560, 4.7, 2), ("H-KM-02", "翠湖边青年旅舍", "翠湖", 380, 4.5, 0),
                            ("H-KM-03", "南屏酒店", "南屏街", 420, 4.4, 5), ("H-KM-04", "湖畔精品酒店", "翠湖", 610, 4.8, 1)],
    ("厦门", "2026-12-19"): [("H-XM-01", "鼓浪屿听海民宿", "鼓浪屿", 620, 4.8, 2), ("H-XM-02", "中山路酒店", "中山路", 410, 4.5, 7)],
    ("厦门", "2026-12-20"): [("H-XM-01", "鼓浪屿听海民宿", "鼓浪屿", 580, 4.8, 3), ("H-XM-02", "中山路酒店", "中山路", 390, 4.5, 9)],
}

# 单元六的“结果刷屏”场景：大理古城 400 家酒店，390 家是满房的连锁分店（只差编号和数字），只有 10 家有房。
# 不分页的“朴素”查询会把 400 行全返回。真正的线索只有一行：200 元以内、还有房的只有云栖客栈。
_DALI_OPEN = [("H-DL-117", "云栖客栈", "古城", 188, 4.7, 3), ("H-DL-042", "洱海门精品酒店", "古城", 260, 4.6, 2),
              ("H-DL-203", "苍山脚下民宿", "古城", 310, 4.8, 1), ("H-DL-066", "人民路小院", "古城", 280, 4.5, 4),
              ("H-DL-151", "古城南门客栈", "古城", 240, 4.4, 2), ("H-DL-318", "叶榆路酒店", "古城", 350, 4.5, 6),
              ("H-DL-275", "五华楼花园酒店", "古城", 420, 4.6, 3), ("H-DL-089", "博爱路青年旅舍", "古城", 220, 4.3, 5),
              ("H-DL-344", "洱海观景酒店", "才村", 680, 4.9, 1), ("H-DL-129", "大理古城国际酒店", "古城", 520, 4.5, 8)]
_DALI_FULL = [(f"H-DL-{400 + i}", f"悦途连锁酒店·大理古城{i + 1}号店", "古城", 120 + (i * 37) % 160,
               round(4.0 + (i % 9) / 10, 1), 0) for i in range(390)]
HOTELS[("大理", "2026-12-19")] = sorted(_DALI_OPEN + _DALI_FULL, key=lambda h: h[0])

# 天气：(城市, 日期) -> (天气, 最低, 最高, 降水概率)
WEATHER = {
    ("成都", "2026-12-19"): ("阴", 5, 11, 10), ("成都", "2026-12-20"): ("多云", 6, 12, 10),
    ("西安", "2026-12-19"): ("晴", -2, 7, 0), ("西安", "2026-12-20"): ("晴", -1, 8, 0),
    ("昆明", "2026-12-19"): ("晴", 4, 17, 0), ("昆明", "2026-12-20"): ("晴", 5, 18, 0),
    ("厦门", "2026-12-19"): ("中到大雨", 14, 18, 90), ("厦门", "2026-12-20"): ("晴", 13, 21, 10),
    ("大理", "2026-12-19"): ("晴", 1, 15, 0),
}
CITIES = sorted({c for c, _ in list(FLIGHTS) + list(HOTELS) + list(WEATHER)})

SCENARIOS = {
    "S1": {"question": "这周六从上海飞成都，想中午之前到，帮我挑一班最便宜的",
           "city": "成都", "date": "2026-12-19", "gold": "MU5401",
           "why": "最便宜的 9C8811 13:10 才到；中午前到的里面 MU5401 最便宜"},
    "S2": {"question": "这周六去西安，最便宜的那班就行，帮我挑一下",
           "city": "西安", "date": "2026-12-19", "gold": "MU2155",
           "why": "最便宜的 9C8635 已经没票了"},
    "S3": {"question": "这周六去昆明住一晚，酒店要在翠湖边上，机票加住宿一共不超过 1000，帮我挑航班",
           "city": "昆明", "date": "2026-12-19", "gold": "KY8256",
           "why": "翠湖边最便宜的那家满房了，有房的最便宜 560，机票只能 440 以内"},
    "S4": {"question": "这周想去厦门玩一天，主要是上鼓浪屿走走。本来打算周六去，要是周六下雨就改周日，帮我挑一班上午到的",
           "city": "厦门", "date": "2026-12-19", "gold": "MF8504",
           "why": "周六厦门中到大雨，改周日；周日上午到的只有 MF8504"},
}
FLOOD = {"question": "这周六在大理古城住一晚，帮我找一家还有房、200 元以内的酒店",
         "city": "大理", "date": "2026-12-19", "gold": "H-DL-117"}

# ---------------------------------------------------------------- 工具
TOOLS = [
    {"type": "function", "function": {
        "name": "search_flights",
        "description": "查询某天从上海出发、飞往一个城市的航班：航班号、起飞和到达时间、价格、余票",
        "parameters": {"type": "object", "properties": {
            "destination": {"type": "string", "description": "目的地城市，例如 成都"},
            "date": {"type": "string", "description": "出发日期，YYYY-MM-DD"}},
            "required": ["destination", "date"]}}},
    {"type": "function", "function": {
        "name": "search_hotels",
        "description": "查询某个城市某天入住一晚的酒店：编号、名字、区域、价格、评分、剩余房间，按价格从低到高",
        "parameters": {"type": "object", "properties": {
            "city": {"type": "string"},
            "date": {"type": "string", "description": "入住日期，YYYY-MM-DD"},
            "limit": {"type": "integer", "description": "最多返回几家，默认 10"}},
            "required": ["city", "date"]}}},
    {"type": "function", "function": {
        "name": "get_weather",
        "description": "查询某个城市某天的天气预报",
        "parameters": {"type": "object", "properties": {
            "city": {"type": "string"},
            "date": {"type": "string", "description": "日期，YYYY-MM-DD"}},
            "required": ["city", "date"]}}},
]


def city_of(x):
    """把“成都市”“ 成都 ”规整成“成都”；不认识的原样返回。"""
    x = (x or "").strip()
    return x[:-1] if x.endswith("市") and x[:-1] in CITIES else x


def date_of(x):
    """接受 2026-12-19、2026/12/19、12月19日、周六、星期日 这几种写法，规整成 YYYY-MM-DD；不认识返回 None。"""
    x = (x or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x):
        return x
    m = re.fullmatch(r"(?:(\d{4})[/年.-])?(\d{1,2})[/月.-](\d{1,2})日?", x)
    if m:
        return f"{m.group(1) or '2026'}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    if x in ("周六", "星期六", "这周六", "本周六"):
        return "2026-12-19"
    if x in ("周日", "星期日", "星期天", "这周日", "本周日"):
        return "2026-12-20"
    return None


def _err(msg):
    return json.dumps({"error": msg}, ensure_ascii=False)


def execute(name, args):
    """执行一次工具调用，返回给模型看的文字。这就是“你的代码”：模型从来不碰数据，只看到这里返回的字。"""
    city = city_of(args.get("destination") or args.get("city"))
    date = date_of(args.get("date"))
    if name not in ("search_flights", "search_hotels", "get_weather"):
        return _err(f"没有叫 {name} 的工具")
    if city not in CITIES:
        return _err(f"不支持城市 {city!r}，可选：{'、'.join(CITIES)}")
    if date is None:
        return _err(f"日期 {args.get('date')!r} 看不懂，请写成 YYYY-MM-DD")
    if name == "search_flights":
        rows = FLIGHTS.get((city, date))
        if not rows:
            return f"{date} 上海 → {city}：没有航班数据"
        lines = [f"{f}  {d} → {a}  ¥{p}  " + (f"余票 {s}" if s else "已售罄") for f, d, a, p, s in rows]
        return f"{date} 上海 → {city}，共 {len(rows)} 班：\n" + "\n".join(lines)
    if name == "search_hotels":
        rows = sorted(HOTELS.get((city, date), []), key=lambda h: h[3])[: int(args.get("limit") or 10)]
        if not rows:
            return f"{date} {city}：没有酒店数据"
        lines = [f"{i}  {n}（{z}）  ¥{p}/晚  评分 {s}  " + (f"剩 {r} 间" if r else "满房") for i, n, z, p, s, r in rows]
        return f"{date} 入住 {city}，{len(rows)} 家：\n" + "\n".join(lines)
    w = WEATHER.get((city, date))
    if not w:
        return f"{date} {city}：没有天气数据"
    return f"{date} {city}：{w[0]}，{w[1]}～{w[2]}℃，降水概率 {w[3]}%"


def execute_all_hotels(name, args):
    """单元六用的“朴素”酒店查询：不分页、不排序，一次返回全部。"""
    if name != "search_hotels":
        return execute(name, args)
    city, date = city_of(args.get("city")), date_of(args.get("date"))
    rows = HOTELS.get((city, date))
    if not rows:
        return execute(name, args)
    lines = [f"{i}  {n}（{z}）  ¥{p}/晚  评分 {s}  " + (f"剩 {r} 间" if r else "满房") for i, n, z, p, s, r in rows]
    return f"{date} 入住 {city}，{len(rows)} 家：\n" + "\n".join(lines)


ID = re.compile(r"H-[A-Z]{2}-\d{2,3}|\b[A-Z0-9]{2}\d{3,4}\b")


def _route_month(city, date):
    """一条航线未来 30 天（12-15 到 01-13）的全部航班：有真实航班表的那几天用真实的，其余每天 10 班，价格和余票按规律编出来。"""
    import datetime
    rows = []
    d0 = datetime.date(2026, 12, 15)
    for k in range(30):
        day = (d0 + datetime.timedelta(days=k)).isoformat()
        real = FLIGHTS.get((city, day))
        if real:
            rows += [(day,) + f for f in real]
            continue
        for j in range(10):
            dep = 6 * 60 + 50 + j * 85
            arr = dep + 175 + (j % 3) * 10
            rows.append((day, f"ZH{9000 + k * 10 + j}", f"{dep // 60:02d}:{dep % 60:02d}", f"{arr // 60:02d}:{arr % 60:02d}",
                         380 + (k * 37 + j * 53) % 520, (k + j) % 7 * 3))
    return rows


def execute_all_flights(name, args):
    """单元一、七用的“朴素”航班查询：不按日期过滤，一次返回这条航线未来 30 天的全部航班。"""
    if name != "search_flights":
        return execute(name, args)
    city, date = city_of(args.get("destination")), date_of(args.get("date"))
    if city not in CITIES or date is None or not FLIGHTS.get((city, date)):
        return execute(name, args)
    rows = _route_month(city, date)
    lines = [f"{d}  {f}  {a} → {b}  ¥{p}  " + (f"余票 {s}" if s else "已售罄") for d, f, a, b, p, s in rows]
    return f"上海 → {city}，未来 30 天共 {len(rows)} 班：\n" + "\n".join(lines)


def verdict(text):
    """取最后一行“推荐: …”里第一个像航班号或酒店编号的东西；没有的话取冒号后面第一个词（比如 UNKNOWN、1）；
    整个回答里没有“推荐:”就返回 None。"""
    lines = re.findall(r"推荐\s*[:：]([^\n]*)", text or "")
    if not lines:
        return None
    ids = ID.findall(lines[-1])
    if ids:
        return ids[0]
    word = re.findall(r"[A-Za-z0-9-]+", lines[-1])
    return word[0] if word else lines[-1].strip() or None


if __name__ == "__main__":
    for sid, s in SCENARIOS.items():
        print(sid, s["question"])
        for tool in ("search_flights", "search_hotels", "get_weather"):
            print(execute(tool, {"destination": s["city"], "city": s["city"], "date": s["date"]}))
        print()
    print(execute_all_hotels("search_hotels", {"city": "大理", "date": "2026-12-19"})[:300])
