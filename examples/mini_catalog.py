"""单元九：一个接了很多 MCP 服务器的出行助手会看到的工具目录（40 个工具，名字带服务器前缀）。

只用来测“选工具”：工具不真的执行，返回一句占位结果。有几组故意相近的工具（查航班、查酒店、发消息、开票），
贴近真实情况：接的服务器一多，就会有好几个工具都“像是能干这件事”。
"""

def T(name, desc, **params):
    props = {k: {"type": "integer" if k in ("limit", "hours", "count") else "string", "description": v}
             for k, v in params.items()}
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": props, "required": list(params)[:1]}}}


CATALOG = [
    T("airline__search_flights", "按日期查询某条航线的直飞航班：航班号、时刻、价格、余票", route="航线，如 上海-成都", date="日期"),
    T("airline__get_seat_map", "查看某个航班的座位图和可选座位", flight="航班号", date="日期"),
    T("airline__check_in", "为已出票的乘客办理网上值机", order="订单号"),
    T("airline__baggage_rules", "查询某家航司的行李额规定", airline="航司"),
    T("ota__search_packages", "搜索机票加酒店的打包套餐", city="目的地", date="日期"),
    T("ota__search_flights_transfer", "搜索含中转的联程航班组合", route="航线", date="日期"),
    T("ota__price_calendar", "查看某条航线未来 30 天每天的最低价", route="航线"),
    T("hotel__search_hotels", "按城市、区域和入住日期搜索还有房的酒店", city="城市", area="区域", date="入住日期"),
    T("hotel__get_hotel_detail", "查看一家酒店的设施、政策和房型", hotel="酒店编号"),
    T("hotel__reviews", "查看一家酒店的住客评论", hotel="酒店编号", count="条数"),
    T("hotel__book", "预订一家酒店的房间", hotel="酒店编号", date="入住日期"),
    T("homestay__search", "搜索民宿和公寓", city="城市", date="入住日期"),
    T("train__search_tickets", "查询两个城市之间某天的高铁和动车车次、余票", route="出发地-到达地", date="日期"),
    T("train__book", "预订高铁票", train="车次", date="日期"),
    T("car__search_rentals", "搜索某个城市可租的车", city="城市", date="取车日期"),
    T("taxi__estimate", "预估两个地点之间打车的价格", origin="起点", destination="终点"),
    T("map__route_time", "查询两个地点之间各种交通方式的路线和耗时", origin="起点", destination="终点"),
    T("map__poi_search", "按关键词搜索地点（景点、餐厅、地铁站）", city="城市", keyword="关键词"),
    T("weather__forecast", "查询某个城市未来几天的天气预报", city="城市", date="日期"),
    T("weather__air_quality", "查询某个城市的空气质量", city="城市"),
    T("ticket__search_attractions", "按城市搜索景点和门票价格", city="城市"),
    T("ticket__check_availability", "查询某个景点某天还能不能预约、余票多少", attraction="景点名", date="日期"),
    T("ticket__book", "预约景点门票", attraction="景点名", date="日期"),
    T("dining__search_restaurants", "按城市和口味搜索餐厅", city="城市", cuisine="口味"),
    T("dining__reserve", "预订餐厅座位", restaurant="餐厅", time="时间"),
    T("visa__requirements", "查询去某个国家或地区需要什么签证和材料", country="国家或地区"),
    T("insurance__quote", "查询一次行程的旅行保险报价", trip="行程说明"),
    T("calendar__list_events", "查看用户日历里某段时间的安排", start="开始日期", end="结束日期"),
    T("calendar__create_event", "在用户日历里添加一个日程", title="标题", start="开始时间"),
    T("mail__send_email", "给某个邮箱发一封邮件", to="收件人", subject="主题"),
    T("mail__search", "搜索用户邮箱里的邮件", query="关键词"),
    T("im__send_message", "在聊天软件里给某个人或群发一条消息", to="对象", text="内容"),
    T("pay__request_invoice", "为一笔已支付的订单申请开具发票", order="订单号", title="发票抬头"),
    T("pay__refund", "为一笔订单申请退款", order="订单号"),
    T("pay__list_orders", "列出用户最近的订单和支付状态", count="条数"),
    T("expense__submit", "提交一张差旅报销单", trip="行程说明"),
    T("expense__policy", "查询公司差旅政策：各城市住宿标准、舱位规定", city="城市"),
    T("fx__rate", "查询两种货币之间的汇率", pair="货币对"),
    T("fs__read_file", "读取本地文件", path="路径"),
    T("web__search", "在互联网上搜索", query="关键词"),
]

QUESTIONS = [
    ("这周六上海飞成都的直飞航班有哪些？", {"airline__search_flights"}),
    ("帮我找一下周六晚上春熙路附近还有房的酒店", {"hotel__search_hotels"}),
    ("周日从成都到重庆的高铁还有票吗？", {"train__search_tickets"}),
    ("厦门这周六会不会下雨？", {"weather__forecast"}),
    ("鼓浪屿周日还能预约上岛吗？", {"ticket__check_availability"}),
    ("把这次的行程安排发到我邮箱 me@example.com", {"mail__send_email"}),
    ("上周那趟出差的机票帮我开张发票，抬头写公司名", {"pay__request_invoice"}),
    ("天府机场到春熙路打车大概要多久？", {"map__route_time"}),
]
