#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多单号快递轨迹监控核心：配置、抓取、历史快照、企业微信通知、页面渲染。"""

import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
# 运行数据目录（config.json / traces.json / usage.json / history.json / 渲染后的大屏 HTML）：
# 本地与 Docker 统一都放项目下的 data/；Docker 部署时由 EXPRESS_DATA_DIR 指向挂载的可写数据卷。
DATA_DIR = os.environ.get("EXPRESS_DATA_DIR") or os.path.join(BASE, "data")
SKILL_DIR = os.environ.get("KUAIDI100_SKILL_DIR") or r"C:\Users\wzp\.workbuddy\skills\kuaidi100-skill"
SKILL_JS = os.path.join(SKILL_DIR, "script", "kuaidi100.js")
SKILL_CONFIG = os.path.join(SKILL_DIR, "config.json")
NODE = "node"
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
TRACES_PATH = os.path.join(DATA_DIR, "traces.json")
HISTORY_PATH = os.path.join(DATA_DIR, "history.json")
USAGE_PATH = os.path.join(DATA_DIR, "usage.json")
HTML_PATH = os.path.join(DATA_DIR, "express-monitor.html")
TEMPLATE_PATH = os.path.join(BASE, "template.html")

PBKDF2_ROUNDS = 120_000

# 统一使用北京时间（不依赖容器里是否装了 tzdata，Alpine 镜像默认没有）
BJ_TZ = timezone(timedelta(hours=8))


def now_bj():
    """当前北京时间（naive datetime，与历史字符串格式保持一致）。"""
    return datetime.now(BJ_TZ).replace(tzinfo=None)


def hash_password(password, salt=None, rounds=PBKDF2_ROUNDS):
    """生成管理员密码哈希：pbkdf2_sha256$轮数$盐$摘要，配置中不保存明文。"""
    pwd = str(password or "")
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pwd.encode("utf-8"), salt.encode("ascii"), int(rounds))
    return f"pbkdf2_sha256${int(rounds)}${salt}${dk.hex()}"


def verify_password(password, stored):
    """校验密码与 hash_password 生成的哈希是否匹配（常量时间比较）。"""
    try:
        algo, rounds, salt, digest = str(stored or "").split("$", 3)
        if algo != "pbkdf2_sha256" or not salt or not digest:
            return False
        calc = hashlib.pbkdf2_hmac(
            "sha256", str(password or "").encode("utf-8"), salt.encode("ascii"), int(rounds)
        ).hex()
        return hmac.compare_digest(calc, digest)
    except Exception:
        return False


DEFAULT_WEBHOOK_URL = (
    "https://qyapi.weixin.qq.com/cgi-bin/webhook/send"
    "?key=YOUR_WEBHOOK_KEY"
)
DEFAULT_WEBHOOK_ID = "wh_test"
DEFAULT_PHONE = ""
DEMO_NUMBER = "SF0000000000000"

# 旧版默认模板（load_config 用它判断是否需要自动升级为新的带时间高亮默认模板）
_OLD_DEFAULT_NOTICE_TEMPLATE = "\n".join([
    "### 快递轨迹更新 · {{number}}",
    "> 备注：{{note}}",
    "**寄出**：{{ship_date}}（{{ship_weekday}}）{{ship_time}} · 从 {{ship_city}}",
    "**路线**：{{origin}} → {{destination}}",
    "**状态**：<font color=\"info\">{{status}}</font>",
    "**最新节点**：{{latest_time}} {{latest_context}}",
    "**已寄出**：{{elapsed}}（第 {{elapsed_day_no}} 天）",
    "**{{duration_label}}**：{{duration}}{{delivered_line}}",
    "**触发条件**：{{triggers}}",
])

DEFAULT_NOTICE_TEMPLATE = "\n".join([
    "### 快递轨迹更新 · {{number}}",
    "> 备注：{{note}}",
    "**寄出**：<font color=\"warning\">{{ship_date}}（{{ship_weekday}}）{{ship_time}}</font> · 从 {{ship_city}}",
    "**路线**：{{origin}} → {{destination}}",
    "**状态**：<font color=\"info\">{{status}}</font>",
    "**最新节点**：<font color=\"warning\">{{latest_time}}</font> {{latest_context}}",
    "**已寄出**：{{elapsed}}（第 {{elapsed_day_no}} 天）",
    "**{{duration_label}}**：{{duration}}{{delivered_line}}",
    "**触发条件**：{{triggers}}",
])

DEFAULT_CONFIG = {
    "webhooks": [
        {
            "id": DEFAULT_WEBHOOK_ID, "name": "测试通知群", "url": DEFAULT_WEBHOOK_URL,
            "conditions": {"on_change": True, "on_delivering": False, "on_signed": False},
        }
    ],
    "orders": [
        {
            "number": DEMO_NUMBER,
            "company": "shunfeng",
            "phone": DEFAULT_PHONE,
            "note": "示例：把这里改成你的快递单号",
            "webhook_ids": [DEFAULT_WEBHOOK_ID],
            "enabled": True,
        }
    ],
    "notify_on_change": True,
    "notify_conditions": {
        "on_change": True,       # 轨迹发生变化
        "on_delivering": False,  # 进入派送阶段
        "on_signed": False,      # 已签收
    },
    "notify_template": DEFAULT_NOTICE_TEMPLATE,
    "notified_stages": {},
    "last_signature": {},
    "schedule": {
        "enabled": True,
        "mode": "interval",       # interval | daily | off
        "daily_time": "09:00",    # mode=daily 时每天几点（旧字段；times 为空时使用）
        "times": [],              # mode=daily：每天固定触发时刻列表，如 ["03:00", "09:00", "18:00"]
        "interval_hours": 3,      # mode=interval：每 N 小时（1-24）的第 M 分触发，按自然整点对齐（00:M 起）
        "interval_minutes": 0,   # mode=interval：在每小时的第几分触发（0-59）
    },
    # 快递100 个人版首次注册赠送 100 次实时查询；接口不返回余量，
    # 这里用「账户总配额 - 本地累计调用次数」估算剩余次数
    "quota": {
        "total": 100,
        "warn_below": 10,
        "stop_when_empty": True,
    },
    # 管理员账号：password_hash 只存 PBKDF2 哈希，登录后才能编辑/新增/修改
    "admin": {
        "username": "admin",
        "password_hash": "",
        "session_hours": 12,
    },
}


def _read_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, obj):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


COND_KEYS = ("on_change", "on_delivering", "on_signed")


def webhook_conditions(webhook, cfg=None):
    """取某个 Webhook 自己的触发条件；未单独设置时回退到全局 notify_conditions。"""
    base = (cfg or {}).get("notify_conditions") or {}
    own = (webhook or {}).get("conditions")
    own = own if isinstance(own, dict) else {}
    out = {}
    for k in COND_KEYS:
        out[k] = bool(own.get(k, base.get(k, DEFAULT_CONFIG["notify_conditions"][k])))
    return out


def load_config():
    cfg = _read_json(CONFIG_PATH, None)
    if not isinstance(cfg, dict):
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    cfg.setdefault("webhooks", list(DEFAULT_CONFIG["webhooks"]))
    cfg.setdefault("orders", list(DEFAULT_CONFIG["orders"]))
    cfg.setdefault("notify_on_change", True)
    cond = cfg.get("notify_conditions")
    if not isinstance(cond, dict):
        cond = {}
    for k, v in DEFAULT_CONFIG["notify_conditions"].items():
        cond.setdefault(k, bool(cfg.get("notify_on_change", True)) if k == "on_change" else v)
    cfg["notify_conditions"] = cond
    # 每个 Webhook 各自维护触发条件（旧配置缺 conditions 时继承全局条件，保持升级前行为）
    whs = []
    for i, wh in enumerate(cfg.get("webhooks") or []):
        if not isinstance(wh, dict):
            continue
        wh["id"] = str(wh.get("id") or f"wh_{i}")
        wh["name"] = str(wh.get("name") or "未命名通知群")
        wh["url"] = str(wh.get("url") or "")
        wh["conditions"] = webhook_conditions(wh, cfg)
        whs.append(wh)
    if not whs:
        whs = json.loads(json.dumps(DEFAULT_CONFIG["webhooks"]))
        for wh in whs:
            wh["conditions"] = webhook_conditions(wh, cfg)
    cfg["webhooks"] = whs
    if not isinstance(cfg.get("notify_template"), str) or not cfg.get("notify_template", "").strip():
        cfg["notify_template"] = DEFAULT_NOTICE_TEMPLATE
    elif cfg["notify_template"].replace("\r\n", "\n").strip() == _OLD_DEFAULT_NOTICE_TEMPLATE.strip():
        # 老版本保存的默认模板自动升级为带时间高亮的默认模板（自定义过的模板不动）
        cfg["notify_template"] = DEFAULT_NOTICE_TEMPLATE
    if not isinstance(cfg.get("notified_stages"), dict):
        cfg["notified_stages"] = {}
    cfg.setdefault("last_signature", {})
    sched = cfg.get("schedule")
    if not isinstance(sched, dict):
        sched = {}
    for k, v in DEFAULT_CONFIG["schedule"].items():
        sched.setdefault(k, v)
    cfg["schedule"] = sched
    quota = cfg.get("quota")
    if not isinstance(quota, dict):
        quota = {}
    for k, v in DEFAULT_CONFIG["quota"].items():
        quota.setdefault(k, v)
    try:
        quota["total"] = int(quota.get("total") or 0)
    except Exception:
        quota["total"] = DEFAULT_CONFIG["quota"]["total"]
    try:
        quota["warn_below"] = int(quota.get("warn_below") or 0)
    except Exception:
        quota["warn_below"] = DEFAULT_CONFIG["quota"]["warn_below"]
    quota["stop_when_empty"] = bool(quota.get("stop_when_empty", True))
    cfg["quota"] = quota
    admin = cfg.get("admin")
    if not isinstance(admin, dict):
        admin = {}
    admin["username"] = str(admin.get("username") or "admin").strip() or "admin"
    admin["password_hash"] = str(admin.get("password_hash") or "")
    try:
        hours = int(admin.get("session_hours") or 12)
    except Exception:
        hours = 12
    admin["session_hours"] = max(1, min(168, hours))
    cfg["admin"] = admin
    return cfg


def save_config(cfg):
    _write_json(CONFIG_PATH, cfg)


def load_traces():
    traces = _read_json(TRACES_PATH, None)
    if not isinstance(traces, dict):
        traces = {}
        # 迁移旧版单号 history.json
        old = _read_json(HISTORY_PATH, [])
        if isinstance(old, list) and old:
            traces[DEMO_NUMBER] = {
                "number": DEMO_NUMBER,
                "company": "顺丰速运",
                "status": old[-1].get("status", ""),
                "origin": "",
                "destination": "",
                "nodes": [],
                "updated_at": old[-1].get("updated_at", ""),
                "source": "快递100 API（kuaidi100-skill）",
                "history": old,
                "error": "",
            }
    for t in traces.values():
        if isinstance(t, dict) and t.get("nodes") and "places" not in t:
            t["places"] = build_places(t)
    return traces


# 城市粗略坐标（GCJ-02，按地名查表；仅用于轨迹示意图定位，非精确地址）
CITY_COORDS = {
    "北京": (39.9042, 116.4074), "上海": (31.2304, 121.4737), "天津": (39.3434, 117.3616),
    "重庆": (29.5630, 106.5516), "成都": (30.5728, 104.0668), "深圳": (22.5431, 114.0579),
    "东莞": (23.0207, 113.7518), "广州": (23.1291, 113.2644), "杭州": (30.2741, 120.1551),
    "南京": (32.0603, 118.7969), "武汉": (30.5928, 114.3055), "西安": (34.3416, 108.9398),
    "长沙": (28.2282, 112.9388), "郑州": (34.7466, 113.6254), "苏州": (31.2989, 120.5853),
    "绵阳": (31.4675, 104.6792), "德阳": (31.1279, 104.3987), "眉山": (30.0781, 103.8481),
    "资阳": (30.1226, 104.6432), "南充": (30.8371, 106.0875), "宜宾": (28.7513, 104.6434),
    "泸州": (28.8720, 105.4417), "乐山": (29.5522, 103.7656), "达州": (31.2093, 107.5023),
    "合肥": (31.8206, 117.2272), "宁波": (29.8683, 121.5440), "佛山": (23.0218, 113.1219),
    "中山": (22.5177, 113.3928), "惠州": (23.1115, 114.4162), "珠海": (22.2710, 113.5767),
    "厦门": (24.4798, 118.0894), "福州": (26.0745, 119.2965), "济南": (36.6512, 117.1201),
    "青岛": (36.0671, 120.3826), "昆明": (25.0389, 102.7183), "贵阳": (26.6470, 106.6302),
    "沈阳": (41.8057, 123.4315), "大连": (38.9140, 121.6147), "长春": (43.8171, 125.3235),
    "哈尔滨": (45.8038, 126.5349), "石家庄": (38.0428, 114.5149), "太原": (37.8706, 112.5489),
    "呼和浩特": (40.8424, 111.7490), "兰州": (36.0611, 103.8343), "西宁": (36.6171, 101.7782),
    "银川": (38.4872, 106.2309), "乌鲁木齐": (43.8256, 87.6168), "拉萨": (29.6520, 91.1320),
    "南宁": (22.8170, 108.3665), "海口": (20.0440, 110.3417), "南昌": (28.6820, 115.8579),
    "无锡": (31.4912, 120.3119), "常州": (31.8107, 119.9741), "徐州": (34.2044, 117.2858),
    "南通": (31.9802, 120.8943), "温州": (27.9938, 120.6994), "嘉兴": (30.7469, 120.7555),
    "金华": (29.0784, 119.6474), "绍兴": (30.0303, 120.5802), "台州": (28.6564, 121.4208),
    "泉州": (24.8741, 118.6757), "烟台": (37.4638, 121.4479), "潍坊": (36.7068, 119.1618),
    "临沂": (35.1045, 118.3564), "洛阳": (34.6197, 112.4540), "襄阳": (32.0090, 112.1224),
    "宜昌": (30.6919, 111.2865), "株洲": (27.8274, 113.1340), "湘潭": (27.8297, 112.9440),
    "衡阳": (26.8938, 112.5719), "岳阳": (29.3571, 113.1290), "赣州": (25.8311, 114.9350),
    "九江": (29.7051, 116.0019), "芜湖": (31.3529, 118.3766), "阜阳": (32.8896, 115.8145),
    "安庆": (30.5429, 117.0635), "保定": (38.8740, 115.4647), "唐山": (39.6304, 118.1803),
    "廊坊": (39.5380, 116.6837), "沧州": (38.3045, 116.8388), "邯郸": (36.6256, 114.4938),
    "秦皇岛": (39.9354, 119.5996), "包头": (40.6574, 109.8403), "吉林": (43.8378, 126.5495),
    "齐齐哈尔": (47.3543, 123.9180), "大庆": (46.5893, 125.1038), "桂林": (25.2736, 110.2900),
    "柳州": (24.3146, 109.4283), "湛江": (21.2707, 110.3594), "汕头": (23.3535, 116.6820),
    "揭阳": (23.5497, 116.3727), "江门": (22.5787, 113.0815), "肇庆": (23.0470, 112.4651),
    "清远": (23.6817, 113.0560), "韶关": (24.8104, 113.5975), "梅州": (24.2886, 116.1222),
    "潮州": (23.6567, 116.6226), "茂名": (21.6630, 110.9254), "阳江": (21.8579, 111.9822),
    "河源": (23.7435, 114.7003), "汕尾": (22.7862, 115.3751), "云浮": (22.9153, 112.0444),
    "三亚": (18.2528, 109.5119), "咸阳": (34.3299, 108.7088), "宝鸡": (34.3619, 107.2373),
    "银川": (38.4872, 106.2309), "大同": (40.0768, 113.3001), "长治": (36.1954, 113.1163),
    "潍坊": (36.7068, 119.1618), "淄博": (36.8135, 118.0550), "济宁": (35.4149, 116.5871),
    "泰安": (36.2003, 117.0876), "威海": (37.5131, 122.1204), "日照": (35.4164, 119.5269),
    "南宁": (22.8170, 108.3665), "遵义": (27.7256, 106.9273), "曲靖": (25.4900, 103.7962),
    "大理": (25.6065, 100.2676), "丽江": (26.8550, 100.2271),
}
_CITY_KEYS = sorted(CITY_COORDS.keys(), key=len, reverse=True)


def match_city(text):
    """从节点文本中粗提取城市名：优先取【】[] 内出现的第一个城市，再退回全文匹配。"""
    s = str(text or "")
    for seg in re.findall(r"[\[【]([^】\]]{1,24})[\]】]", s):
        for k in _CITY_KEYS:
            if k in seg:
                return k
    for k in _CITY_KEYS:
        if k in s:
            return k
    return None


def build_places(data):
    """按轨迹节点顺序归并出「地点链」：同一城市连续节点合并，只留首次到达时间与最新描述。"""
    nodes = data.get("nodes") or []
    origin_city = match_city(data.get("origin"))
    dest_city = match_city(data.get("destination"))
    places = []
    for n in nodes:
        c = match_city(n.get("context")) or match_city(n.get("status"))
        if not c and not places and origin_city:
            c = origin_city
        if not c:
            continue
        xy = CITY_COORDS.get(c)
        if not xy:
            continue
        if places and places[-1]["name"] == c:
            places[-1]["last_time"] = n.get("time", "")
            places[-1]["text"] = n.get("context", "")
            places[-1]["count"] = places[-1].get("count", 1) + 1
        else:
            places.append({
                "name": c, "lat": xy[0], "lng": xy[1],
                "time": n.get("time", ""), "last_time": n.get("time", ""),
                "text": n.get("context", ""), "count": 1,
            })
    if dest_city and dest_city != (places[-1]["name"] if places else ""):
        xy = CITY_COORDS.get(dest_city)
        if xy:
            last_t = nodes[-1].get("time", "") if nodes else ""
            places.append({
                "name": dest_city, "lat": xy[0], "lng": xy[1],
                "time": last_t, "last_time": last_t,
                "text": "目的地：" + str(data.get("destination") or dest_city), "count": 0,
            })
    return places


def save_traces(traces):
    _write_json(TRACES_PATH, traces)


def api_key():
    # 部署（Docker/服务器）时用环境变量提供 Key，避免把 Key 写进镜像或仓库
    env_key = str(os.environ.get("KUAIDI100_API_KEY") or "").strip()
    if env_key:
        return env_key
    try:
        with open(SKILL_CONFIG, "r", encoding="utf-8") as f:
            return str(json.load(f).get("apiKey", "")).strip()
    except Exception:
        return ""


def api_key_configured():
    return bool(api_key())


def _empty_usage():
    return {"days": {}, "total_calls": 0, "free_calls": 0, "last_call_at": ""}


def load_usage():
    usage = _read_json(USAGE_PATH, None)
    if not isinstance(usage, dict) or not isinstance(usage.get("days"), dict):
        usage = _empty_usage()
    usage.setdefault("total_calls", 0)
    usage.setdefault("free_calls", 0)
    usage.setdefault("last_call_at", "")
    # 兼容旧记录：早期版本没有 free/paid 字段，历史调用都视为 Key 消耗
    for _d, _r in usage["days"].items():
        if isinstance(_r, dict) and "paid" not in _r:
            _r["paid"] = int(_r.get("calls", 0) or 0)
            _r.setdefault("free", 0)
    today = now_bj().strftime("%Y-%m-%d")
    rec = usage["days"].get(today) or {}
    usage["today"] = today
    usage["today_calls"] = int(rec.get("calls", 0))
    usage["today_free"] = int(rec.get("free", 0))
    usage["today_paid"] = int(rec.get("paid", 0))
    usage["api_key_configured"] = api_key_configured()
    return usage


def record_usage(ok, channel="key"):
    """channel: free = 走免 Key 免费额度；key = 消耗账户配额。
    只有「走 Key 且查询成功」才计入配额已用（total_calls）。"""
    usage = _read_json(USAGE_PATH, None)
    if not isinstance(usage, dict) or not isinstance(usage.get("days"), dict):
        usage = _empty_usage()
    days = usage["days"]
    today = now_bj().strftime("%Y-%m-%d")
    rec = days.get(today) or {"calls": 0, "success": 0, "fail": 0, "free": 0, "paid": 0}
    rec.setdefault("free", 0)
    rec.setdefault("paid", 0)
    rec["calls"] = int(rec.get("calls", 0)) + 1
    k = "success" if ok else "fail"
    rec[k] = int(rec.get(k, 0)) + 1
    if channel == "free":
        rec["free"] += 1
        if ok:
            usage["free_calls"] = int(usage.get("free_calls", 0)) + 1
    elif channel == "key":
        rec["paid"] += 1
        if ok:
            usage["total_calls"] = int(usage.get("total_calls", 0)) + 1
    days[today] = rec
    for k2 in sorted(days.keys())[:-60]:
        days.pop(k2, None)
    usage["last_call_at"] = now_bj().strftime("%Y-%m-%d %H:%M:%S")
    usage["api_key_configured"] = api_key_configured()
    _write_json(USAGE_PATH, usage)
    return usage


def quota_info(cfg=None, usage=None):
    """估算剩余 Key 配额：账户总配额 - 本地累计 Key 消耗（接口不返回余量）。"""
    cfg = cfg or load_config()
    usage = usage or load_usage()
    q = cfg.get("quota") or {}
    total = int(q.get("total") or 0)
    warn_below = int(q.get("warn_below") or 0)
    used = int(usage.get("total_calls", 0) or 0)
    remaining = max(total - used, 0) if total > 0 else None
    # 按当前调度估算每天最多调用次数（参考值）
    sched = cfg.get("schedule") or {}
    active_orders = len([o for o in cfg.get("orders", []) if o.get("enabled", True)])
    per_day = 0
    if sched.get("enabled", True) and active_orders:
        if sched.get("mode") == "interval":
            hours = float(sched.get("interval_hours") or 0)
            minutes = float(sched.get("interval_minutes") or 0)
            step = hours + minutes / 60.0
            if step > 0:
                per_day = int(round(24.0 / step * active_orders))
        elif sched.get("mode") == "daily":
            per_day = active_orders
    # 近 3 天实际 Key 消耗速率（免费额度优先，只有免费失败才动 Key）
    recent_paid = 0
    for d in sorted(usage.get("days", {}).keys())[-3:]:
        recent_paid += int((usage["days"].get(d) or {}).get("paid", 0))
    days_left = None
    if remaining is not None and recent_paid > 0:
        days_left = round(remaining / (recent_paid / 3.0), 1)
    return {
        "total": total,
        "used": used,
        "remaining": remaining,
        "warn_below": warn_below,
        "low": (remaining is not None and remaining <= warn_below),
        "exhausted": (remaining is not None and remaining <= 0),
        "stop_when_empty": bool(q.get("stop_when_empty", True)),
        "per_day": per_day,
        "days_left": days_left,
        "today_free": int(usage.get("today_free", 0) or 0),
        "today_paid": int(usage.get("today_paid", 0) or 0),
        "free_calls": int(usage.get("free_calls", 0) or 0),
        "estimated": True,
        "checked_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
    }


KUAIDI100_API = "https://api.kuaidi100.com/stdio/queryTrace"
API_FAIL_RE = re.compile(r"^\s*(BusinessException|ParamInvalidException|Exception|SystemException)\|")


def _call_trace_api(number, phone, key):
    params = {"key": key, "kuaidiNum": number}
    if phone:
        params["phone"] = str(phone)
    url = KUAIDI100_API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace").strip()


def _api_failed(text):
    return (not text) or bool(API_FAIL_RE.match(text))


def fetch_trace(number, phone="", company="shunfeng", prefer_free=True, validator=None,
                allow_key=True, force_key=False):
    """免 Key 免费额度优先，失败（如当日免费额度耗尽）再回退真实 API Key。
    force_key=True 时跳过免 Key，直接用 API Key 查询（手动「Key 查询」按钮用）。
    返回 (text, channel, errors)，channel 为 "free" / "key" / "none"。"""
    errors = []
    attempts = []
    key = api_key()
    if force_key:
        if not key:
            return "", "none", ["未配置 API Key，无法使用 Key 查询"]
        attempts.append(("key", key))
    else:
        if prefer_free:
            attempts.append(("free", "null"))
        if key and allow_key:
            attempts.append(("key", key))
    if not attempts:
        return "", "none", ["未配置 API Key，且免 Key 查询不可用"]
    for channel, k in attempts:
        label = "免Key" if channel == "free" else "Key"
        try:
            text = _call_trace_api(number, phone, k)
        except Exception as e:
            errors.append("%s请求异常：%s" % (label, str(e)[:160]))
            continue
        if _api_failed(text):
            errors.append("%s：%s" % (label, text[:240]))
            continue
        if validator is not None and not validator(text):
            errors.append("%s：返回内容不含有效轨迹（%s）" % (label, text.strip()[:160]))
            continue
        return text, channel, errors
    return "", "none", errors


def parse_trace(text, number):
    def field(label):
        m = re.search(r"\*\*" + re.escape(label) + r"\*\*[：:]\s*(.+)", text)
        return m.group(1).strip() if m else ""

    company = field("快递公司")
    status = field("物流状态")
    route = field("起点->目的地")
    origin, destination = "", ""
    if "->" in route:
        parts = [x.strip() for x in route.split("->", 1)]
        origin, destination = parts[0], parts[1]

    nodes = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 3:
            continue
        if not re.match(r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}$", cells[0]):
            continue
        nodes.append({"time": cells[0], "status": cells[1], "context": cells[2]})

    if not nodes:
        raise RuntimeError("未能解析出轨迹节点，原始输出：\n" + text[:600])

    nodes.sort(key=lambda n: n["time"])
    # 顶层「物流状态」有时滞后（如最新节点已是「在途」仍返回「干线」），优先取最新节点状态
    latest_node_status = (nodes[-1].get("status") or "").strip()
    return {
        "number": number,
        "company": company or "顺丰速运",
        "status": latest_node_status or status or "",
        "origin": origin,
        "destination": destination,
        "nodes": nodes,
        "updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
        "source": "快递100 API（kuaidi100-skill，每日自动更新）",
        "error": "",
    }


def signature(data):
    nodes = data.get("nodes") or []
    last = nodes[-1] if nodes else {}
    return "|".join([
        str(data.get("status", "")),
        str(last.get("time", "")),
        str(last.get("context", "")),
        str(len(nodes)),
    ])


_SIGNED_NEG_RE = re.compile(r"待签收|未签收|拒签|拒收|签收异常|签收失败|无法签收")
_SIGNED_RE = re.compile(r"已签收|签收成功|本人签收|代签收|签收人|已妥投|已投递|派送成功")
_SIGNED_STATUS = {"签收", "已签收", "本人签收", "代签收", "已妥投", "已投递"}


def is_signed_text(status, context=""):
    """判断是否已签收：覆盖纯「签收」状态、本人签收、代签收、已妥投/已投递/派送成功等表述；
    排除待签收、未签收、拒签、拒收等反向状态。"""
    st = str(status or "").strip()
    text = (st + " " + str(context or "")).strip()
    if _SIGNED_NEG_RE.search(text):
        return False
    if st in _SIGNED_STATUS:
        return True
    return bool(_SIGNED_RE.search(text))


def detect_stage(data):
    """按最新节点判断当前所处阶段：已签收 / 派送中 / 其他。"""
    nodes = data.get("nodes") or []
    last = nodes[-1] if nodes else {}
    text = " ".join([
        str(data.get("status", "")),
        str(last.get("status", "")),
        str(last.get("context", "")),
    ])
    if nodes:
        signed = is_signed_text(last.get("status"), last.get("context"))
    else:
        signed = is_signed_text(data.get("status"), "")
    delivering = (not signed) and bool(re.search(r"派送|派件|投递中|正在派|出派", text))
    return {
        "signed": signed,
        "delivering": delivering,
        "label": "已签收" if signed else ("派送中" if delivering else ""),
    }


def evaluate_triggers(order, data, cfg, changed):
    """按每个 Webhook 各自的触发条件独立判断，返回 (命中原因并集, 阶段信息, 各群命中明细)。
    阶段类条件（派送 / 签收）按「单号 + Webhook」各只触发一次；
    兼容旧结构：notified_stages[单号] 顶层的 delivering/signed 布尔视为该单所有群都已通知过。"""
    stages = cfg.setdefault("notified_stages", {})
    rec_all = stages.setdefault(order.get("number", ""), {})
    if not isinstance(rec_all, dict):
        rec_all = {}
        stages[order.get("number", "")] = rec_all
    legacy = {
        "delivering": rec_all.get("delivering") is True,
        "signed": rec_all.get("signed") is True,
    }
    stage = detect_stage(data)
    wh_map = {w.get("id"): w for w in cfg.get("webhooks", []) if isinstance(w, dict) and w.get("id")}
    reasons = []
    targets = []
    for wid in order.get("webhook_ids") or []:
        wh = wh_map.get(wid)
        if not wh:
            continue
        cond = webhook_conditions(wh, cfg)
        rec = rec_all.get(wid)
        if not isinstance(rec, dict):
            rec = {}
            rec_all[wid] = rec
        own = []
        if cond.get("on_change") and changed:
            own.append("轨迹变化")
        if cond.get("on_delivering") and stage["delivering"] and not (rec.get("delivering") or legacy["delivering"]):
            own.append("进入派送阶段")
            rec["delivering"] = True
        if cond.get("on_signed") and stage["signed"] and not (rec.get("signed") or legacy["signed"]):
            own.append("已签收")
            rec["signed"] = True
        if own:
            targets.append({"id": wid, "name": wh.get("name", ""), "reasons": own})
            for r in own:
                if r not in reasons:
                    reasons.append(r)
    return reasons, stage, targets


def append_history(old_trace, new_data):
    history = list((old_trace or {}).get("history") or [])
    entry = {
        "updated_at": new_data["updated_at"],
        "status": new_data["status"],
        "latest_time": new_data["nodes"][-1]["time"],
        "latest_context": new_data["nodes"][-1]["context"],
        "node_count": len(new_data["nodes"]),
    }
    if not history or history[-1].get("updated_at") != entry["updated_at"]:
        history.append(entry)
    return history[-90:]


def fmt_duration(start, end):
    try:
        t1 = datetime.strptime(start, "%Y-%m-%d %H:%M:%S")
        t2 = datetime.strptime(end, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return "--"
    s = int((t2 - t1).total_seconds())
    if s < 0:
        return "--"
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    parts = []
    if d:
        parts.append(f"{d}天")
    if h:
        parts.append(f"{h}小时")
    if m or not parts:
        parts.append(f"{m}分")
    return " ".join(parts)


def send_webhook(url, content):
    payload = json.dumps({"msgtype": "markdown", "markdown": {"content": content}}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    try:
        result = json.loads(body)
    except Exception:
        result = {"raw": body}
    if result.get("errcode", 0) != 0:
        raise RuntimeError(f"企业微信返回错误：{result}")
    return result


WEEK_CN = "一二三四五六日"


def _dt(s):
    try:
        return datetime.strptime(str(s or ""), "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def weekday_cn(dt):
    return ("周" + WEEK_CN[dt.weekday()]) if dt else ""


def city_of(text):
    m = re.search(r"[\[【]([^】\]]{1,20})[\]】]", str(text or ""))
    return m.group(1).strip() if m else ""


def notice_vars(order, data, reasons):
    """生成通知模板可用变量，供网页预览与实际推送共用。"""
    nodes = data.get("nodes") or []
    first = nodes[0] if nodes else {}
    last = nodes[-1] if nodes else {}
    signed = bool(re.search(r"已签收|签收人|本人签收|代签收|已妥投",
                            str(data.get("status", "")) + str(last.get("context", "")) + str(last.get("status", ""))))
    signed_node = None
    if signed:
        signed_node = next((n for n in reversed(nodes) if "签收" in (str(n.get("context", "")) + str(n.get("status", "")))), None)
    end = signed_node or last
    ship_dt = _dt(first.get("time"))
    end_dt = _dt(end.get("time"))
    now = now_bj()
    elapsed = fmt_duration(first.get("time", ""), now.strftime("%Y-%m-%d %H:%M:%S")) if ship_dt else "--"
    elapsed_days = max((now - ship_dt).days, 0) if ship_dt else 0
    total_days = ((end_dt.date() - ship_dt.date()).days + 1) if (ship_dt and end_dt and end_dt >= ship_dt) else 0
    duration = fmt_duration(first.get("time", ""), end.get("time", ""))
    delivered_line = ""
    if signed and end_dt:
        delivered_line = (f"\n**送达**：<font color=\"warning\">{end_dt.strftime('%Y-%m-%d')}（{weekday_cn(end_dt)}）"
                          f"{end_dt.strftime('%H:%M')} · 全程共 {total_days} 天</font>")
    triggers = "、".join(reasons) if isinstance(reasons, (list, tuple)) else str(reasons or "")
    return {
        "number": order.get("number", ""),
        "note": order.get("note") or "无",
        "status": data.get("status") or "--",
        "origin": data.get("origin") or "起点未知",
        "destination": data.get("destination") or "目的地待更新",
        "route": (data.get("origin") or "起点未知") + " → " + (data.get("destination") or "目的地待更新"),
        "ship_date": ship_dt.strftime("%Y-%m-%d") if ship_dt else "--",
        "ship_time": ship_dt.strftime("%H:%M") if ship_dt else "--",
        "ship_datetime": first.get("time", "--"),
        "ship_weekday": weekday_cn(ship_dt),
        "ship_city": city_of(first.get("context")) or (data.get("origin") or "寄出地待更新"),
        "ship_text": first.get("context", ""),
        "signed": "是" if signed else "否",
        "signed_date": end_dt.strftime("%Y-%m-%d") if (signed and end_dt) else "--",
        "signed_datetime": end.get("time", "--") if signed else "--",
        "signed_weekday": weekday_cn(end_dt) if signed else "",
        "delivered_line": delivered_line,
        "duration": duration,
        "duration_label": "全程总耗时" if signed else "在途已耗时",
        "duration_days": max((end_dt - ship_dt).days, 0) if (ship_dt and end_dt) else 0,
        "total_days": total_days,
        "elapsed": elapsed,
        "elapsed_days": elapsed_days,
        "elapsed_day_no": elapsed_days + 1,
        "latest_time": last.get("time", "--"),
        "latest_context": last.get("context", ""),
        "latest_status": last.get("status", ""),
        "triggers": triggers,
        "updated_at": data.get("updated_at", now.strftime("%Y-%m-%d %H:%M:%S")),
        "channel": data.get("query_channel", ""),
    }


NOTICE_VAR_PATTERN = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


def render_notice(template, order, data, reasons):
    tpl = template if isinstance(template, str) and template.strip() else DEFAULT_NOTICE_TEMPLATE
    v = notice_vars(order, data, reasons)
    text = NOTICE_VAR_PATTERN.sub(lambda m: str(v.get(m.group(1), "")), tpl)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def build_notice(order, data, change_text, cfg=None):
    cfg = cfg or load_config()
    return render_notice(cfg.get("notify_template"), order, data, change_text)


def notify_order(order, data, cfg, reasons, targets=None):
    """targets 为空表示手动发送：发给该单绑定的所有 Webhook，统一使用 reasons；
    传入 targets（[{id, reasons}]）时按每个群的命中原因分别渲染并发送。"""
    wh_map = {w["id"]: w for w in cfg.get("webhooks", [])}
    if targets is None:
        targets = [{"id": wid, "reasons": reasons} for wid in (order.get("webhook_ids") or [])]
    results = []
    for tgt in targets:
        wid = tgt.get("id")
        wh = wh_map.get(wid)
        if not wh or not wh.get("url"):
            continue
        try:
            send_webhook(wh["url"], build_notice(order, data, tgt.get("reasons") or reasons, cfg))
            results.append({"id": wid, "name": wh.get("name", ""), "ok": True})
        except Exception as e:
            results.append({"id": wid, "name": wh.get("name", ""), "ok": False, "error": str(e)})
    return results


def refresh(cfg=None, traces=None, numbers=None, send_notify=True, force_key=False):
    """抓取指定（或全部启用）单号的最新轨迹，返回 (cfg, traces, summary)。
    force_key=True：手动指定用 API Key 查询（跳过免 Key，忽略「用完暂停」）。"""
    cfg = cfg or load_config()
    traces = traces if traces is not None else load_traces()
    orders = cfg.get("orders", [])
    if numbers:
        want = set(numbers)
        orders = [o for o in orders if o.get("number") in want]
    else:
        orders = [o for o in orders if o.get("enabled", True)]

    summary = []
    qinfo = quota_info(cfg)
    remaining = qinfo["remaining"]
    stop_when_empty = qinfo["stop_when_empty"]
    for order in orders:
        num = order.get("number", "").strip()
        if not num:
            continue
        old = traces.get(num, {})
        old_sig = signature(old)
        # Key 配额用完且勾了「用完暂停」时，仍然先试免 Key，只有免 Key 也不可用才算失败
        key_blocked = bool(stop_when_empty and remaining is not None and remaining <= 0)
        recorded = False
        try:
            raw, channel, errs = fetch_trace(
                num, order.get("phone", ""), order.get("company", "shunfeng"),
                prefer_free=not force_key,
                validator=lambda t: bool(parse_trace(t, num).get("status")),
                allow_key=True if force_key else (not key_blocked),
                force_key=force_key,
            )
            if not raw:
                record_usage(False, channel="none")
                recorded = True
                raise RuntimeError("；".join(errs) or "查询失败")
            record_usage(True, channel=channel)
            recorded = True
            if channel == "key" and remaining is not None:
                remaining -= 1
            data = parse_trace(raw, num)
            data["query_channel"] = "免费额度" if channel == "free" else "API Key"
            data["places"] = build_places(data)
            data["history"] = append_history(old, data)
            new_sig = signature(data)
            changed = new_sig != old_sig
            traces[num] = data
            reasons, stage, targets = evaluate_triggers(order, data, cfg, changed)
            note_item = {
                "number": num, "ok": True, "changed": changed,
                "status": data["status"], "stage": stage["label"],
                "channel": data.get("query_channel", ""),
                "triggers": reasons, "notifications": [],
            }
            if targets and send_notify:
                note_item["notifications"] = notify_order(order, data, cfg, reasons, targets=targets)
            cfg.setdefault("last_signature", {})[num] = new_sig
        except Exception as e:
            if not recorded:
                record_usage(False, channel="none")
            err = str(e)[:500]
            if "查询无结果" in err:
                if force_key:
                    err = "已用 API Key 查询，顺丰仍返回「查询无结果」：手机尾号或单号可能与顺丰侧记录不一致（例如该单登记的是寄/收件人另一个号码），或快件尚未揽收。原始返回：" + err[:260]
                else:
                    err = "顺丰返回「查询无结果」：通常是手机尾号与该单收/寄件人不匹配，或快件还没揽收。可点「Key查询」再试一次，或核对手机尾号后点「编辑」重保存并更新。原始返回：" + err[:260]
            quota = ("额度已耗尽" in err) or ("免费调用额度" in err)
            preserved = dict(old)
            preserved.update({
                "number": num,
                "updated_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
                "error": err,
                "quota_exhausted": quota,
            })
            traces[num] = preserved
            note_item = {
                "number": num, "ok": False, "error": err,
                "quota_exhausted": quota, "changed": False,
                "triggers": [], "notifications": [],
            }
        summary.append(note_item)

    save_config(cfg)
    save_traces(traces)
    return cfg, traces, summary


# 主题 CSS 优先用仓库内置副本 assets/theme.css（部署不需要 node_modules），本地开发回退 node_modules
_LOCAL_THEME_CSS = os.path.join(BASE, "assets", "theme.css")
ASTRYX_THEME_CSS = (
    _LOCAL_THEME_CSS if os.path.isfile(_LOCAL_THEME_CSS)
    else os.path.join(BASE, "node_modules", "@astryxdesign", "theme-neutral", "dist", "theme.css")
)


def render_html(cfg, traces):
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        tpl = f.read()
    usage = load_usage()
    state = {
        "config": cfg, "traces": traces, "usage": usage,
        "quota": quota_info(cfg, usage),
        "rendered_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
    }
    payload = json.dumps(state, ensure_ascii=False).replace("</", "<\\/")
    html = tpl.replace("__STATE_JSON__", payload)
    # 地图底图总开关（map_enabled，缺省开启）：
    #   开启 + 填了 Key（map_key）→ 前端直连官方 SDK 画真实底图；
    #   开启 + 没填 Key → 走预览运行时 Key 代理 / 自绘示意图兜底；
    #   关闭 → 即使填了 Key 也不加载底图（不下发 Key），直接用自绘轨迹示意图
    map_enabled = cfg.get("map_enabled", True) is not False
    map_key = str(cfg.get("map_key") or "").strip() if map_enabled else ""
    html = html.replace('"__MAP_KEY__"', json.dumps(map_key, ensure_ascii=False))
    html = html.replace('"__MAP_ENABLED__"', "true" if map_enabled else "false")
    # 内联 Astryx 官方主题 CSS（@astryxdesign/theme-neutral），保证单文件可独立打开
    theme_css = ""
    try:
        with open(ASTRYX_THEME_CSS, "r", encoding="utf-8") as f:
            theme_css = f.read()
    except Exception:
        theme_css = "/* Astryx theme css not found */"
    return html.replace("/*__ASTRYX_THEME_CSS__*/", theme_css)


def write_html(cfg=None, traces=None):
    cfg = cfg or load_config()
    traces = traces if traces is not None else load_traces()
    html = render_html(cfg, traces)
    with open(HTML_PATH, "w", encoding="utf-8") as f:
        f.write(html)
    return HTML_PATH
