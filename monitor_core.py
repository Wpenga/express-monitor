#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多单号快递轨迹监控核心：配置、抓取、历史快照、企业微信通知、页面渲染。"""

import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = r"C:\Users\wzp\.workbuddy\skills\kuaidi100-skill"
SKILL_JS = SKILL_DIR + r"\script\kuaidi100.js"
SKILL_CONFIG = SKILL_DIR + r"\config.json"
NODE = "node"
CONFIG_PATH = os.path.join(BASE, "config.json")
TRACES_PATH = os.path.join(BASE, "traces.json")
HISTORY_PATH = os.path.join(BASE, "history.json")
USAGE_PATH = os.path.join(BASE, "usage.json")
HTML_PATH = os.path.join(BASE, "express-monitor.html")
TEMPLATE_PATH = os.path.join(BASE, "template.html")

DEFAULT_WEBHOOK_URL = (
    "https://qyapi.weixin.qq.com/cgi-bin/webhook/send"
    "?key=YOUR_WEBHOOK_KEY"
)
DEFAULT_WEBHOOK_ID = "wh_test"
DEFAULT_PHONE = ""
DEMO_NUMBER = "SF0000000000000"

DEFAULT_NOTICE_TEMPLATE = "\n".join([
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

DEFAULT_CONFIG = {
    "webhooks": [
        {"id": DEFAULT_WEBHOOK_ID, "name": "测试通知群", "url": DEFAULT_WEBHOOK_URL}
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
        "daily_time": "09:00",    # mode=daily 时每天几点
        "interval_hours": 3,      # mode=interval 时默认间隔 3 小时
        "interval_minutes": 0,
    },
    # 快递100 个人版首次注册赠送 100 次实时查询；接口不返回余量，
    # 这里用「账户总配额 - 本地累计调用次数」估算剩余次数
    "quota": {
        "total": 100,
        "warn_below": 10,
        "stop_when_empty": True,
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
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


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
    if not isinstance(cfg.get("notify_template"), str) or not cfg.get("notify_template", "").strip():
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
    if not cfg["webhooks"]:
        cfg["webhooks"] = json.loads(json.dumps(DEFAULT_CONFIG["webhooks"]))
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
    return traces


def save_traces(traces):
    _write_json(TRACES_PATH, traces)


def api_key():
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
    today = datetime.now().strftime("%Y-%m-%d")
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
    today = datetime.now().strftime("%Y-%m-%d")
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
    usage["last_call_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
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
        "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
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
    return {
        "number": number,
        "company": company or "顺丰速运",
        "status": status or nodes[-1]["status"],
        "origin": origin,
        "destination": destination,
        "nodes": nodes,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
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


def detect_stage(data):
    """按最新节点判断当前所处阶段：已签收 / 派送中 / 其他。"""
    nodes = data.get("nodes") or []
    last = nodes[-1] if nodes else {}
    text = " ".join([
        str(data.get("status", "")),
        str(last.get("status", "")),
        str(last.get("context", "")),
    ])
    signed = bool(re.search(r"已签收|签收人|本人签收|代签收|已妥投|签收成功", text))
    delivering = (not signed) and bool(re.search(r"派送|派件|投递中|正在派|出派", text))
    return {
        "signed": signed,
        "delivering": delivering,
        "label": "已签收" if signed else ("派送中" if delivering else ""),
    }


def evaluate_triggers(order, data, cfg, changed):
    """按多选条件判断本次是否需要通知，返回 (命中原因列表, 阶段信息)。"""
    cond = cfg.get("notify_conditions") or {}
    stages = cfg.setdefault("notified_stages", {})
    rec = stages.setdefault(order["number"], {})
    stage = detect_stage(data)
    reasons = []
    if cond.get("on_change") and changed:
        reasons.append("轨迹变化")
    if cond.get("on_delivering") and stage["delivering"] and not rec.get("delivering"):
        reasons.append("进入派送阶段")
        rec["delivering"] = True
    if cond.get("on_signed") and stage["signed"] and not rec.get("signed"):
        reasons.append("已签收")
        rec["signed"] = True
    return reasons, stage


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
    now = datetime.now()
    elapsed = fmt_duration(first.get("time", ""), now.strftime("%Y-%m-%d %H:%M:%S")) if ship_dt else "--"
    elapsed_days = max((now - ship_dt).days, 0) if ship_dt else 0
    total_days = ((end_dt.date() - ship_dt.date()).days + 1) if (ship_dt and end_dt and end_dt >= ship_dt) else 0
    duration = fmt_duration(first.get("time", ""), end.get("time", ""))
    delivered_line = ""
    if signed and end_dt:
        delivered_line = (f"\n**送达**：{end_dt.strftime('%Y-%m-%d')}（{weekday_cn(end_dt)}）"
                          f"{end_dt.strftime('%H:%M')} · 全程共 {total_days} 天")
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


def notify_order(order, data, cfg, reasons):
    wh_map = {w["id"]: w for w in cfg.get("webhooks", [])}
    results = []
    for wid in order.get("webhook_ids") or []:
        wh = wh_map.get(wid)
        if not wh or not wh.get("url"):
            continue
        try:
            send_webhook(wh["url"], build_notice(order, data, reasons, cfg))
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
            data["history"] = append_history(old, data)
            new_sig = signature(data)
            changed = new_sig != old_sig
            traces[num] = data
            reasons, stage = evaluate_triggers(order, data, cfg, changed)
            note_item = {
                "number": num, "ok": True, "changed": changed,
                "status": data["status"], "stage": stage["label"],
                "channel": data.get("query_channel", ""),
                "triggers": reasons, "notifications": [],
            }
            if reasons and send_notify:
                note_item["notifications"] = notify_order(order, data, cfg, reasons)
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
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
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


ASTRYX_THEME_CSS = os.path.join(
    BASE, "node_modules", "@astryxdesign", "theme-neutral", "dist", "theme.css"
)


def render_html(cfg, traces):
    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        tpl = f.read()
    usage = load_usage()
    state = {
        "config": cfg, "traces": traces, "usage": usage,
        "quota": quota_info(cfg, usage),
        "rendered_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    payload = json.dumps(state, ensure_ascii=False).replace("</", "<\\/")
    html = tpl.replace("__STATE_JSON__", payload)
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
