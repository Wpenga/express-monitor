#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地配置、刷新与自动更新调度服务：让监控网页能新增单号、配置 Webhook 与自动更新策略。"""

import json
import mimetypes
import os
import re
import secrets
import threading
import time
import urllib.parse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import monitor_core as core

HOST = os.environ.get("EXPRESS_HOST") or os.environ.get("HOST") or "127.0.0.1"
PORT = int(os.environ.get("PORT") or 8767)
DIST_DIR = os.path.join(core.BASE, "dist")
LOCK = threading.Lock()
FMT = "%Y-%m-%d %H:%M:%S"
AUTH_HEADER = "Authorization"
SESSIONS = {}
SESSIONS_LOCK = threading.Lock()


def _new_session(username, hours=12):
    token = secrets.token_urlsafe(32)
    now = time.time()
    expires = now + max(1, int(hours)) * 3600
    with SESSIONS_LOCK:
        for k, v in list(SESSIONS.items()):
            if v.get("expires", 0) <= now:
                SESSIONS.pop(k, None)
        SESSIONS[token] = {"username": username, "expires": expires}
    return token, expires


def _public_config(cfg, is_admin):
    """给前端的配置：永远不返回管理员哈希；只读访客看不到 Webhook Key 与地图 Key 明文。"""
    out = json.loads(json.dumps(cfg, ensure_ascii=False))
    out.pop("admin", None)
    if not is_admin:
        for wh in out.get("webhooks") or []:
            if isinstance(wh, dict) and wh.get("url"):
                wh["url"] = re.sub(r"(key=)[^&]+", r"\1***", str(wh["url"]))
        mk = str(out.get("map_key") or "")
        if mk:
            out["map_key"] = (mk[:3] + "***" + mk[-2:]) if len(mk) > 6 else "***"
    return out


def _norm_hhmm(v, default=""):
    """把 "9:5" 之类的时刻规范成 "09:05"，非法返回 default。"""
    m = re.match(r"^\s*(\d{1,2}):(\d{1,2})\s*$", str(v or ""))
    if not m:
        return default
    hh, mm = int(m.group(1)), int(m.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return default
    return f"{hh:02d}:{mm:02d}"


class Scheduler:
    """按 config.json 的 schedule 配置定时抓取：每天固定时刻（可多个） / 按周期间隔。"""

    def __init__(self):
        self.next_run = None
        self.last_run = None
        self.last_error = ""
        self.running = False
        self.last_summary = []
        self.recompute()

    @staticmethod
    def normalize(sched):
        s = dict(core.DEFAULT_CONFIG["schedule"])
        if isinstance(sched, dict):
            s.update({k: v for k, v in sched.items() if k in s})
        mode = str(s.get("mode", "interval")).lower()
        if mode not in ("interval", "daily", "off"):
            mode = "interval"
        s["mode"] = mode
        s["daily_time"] = _norm_hhmm(s.get("daily_time"), "09:00")
        raw_times = s.get("times")
        if isinstance(raw_times, str):
            raw_times = re.split(r"[,，;；\s]+", raw_times)
        if not isinstance(raw_times, (list, tuple)):
            raw_times = []
        times = []
        for item in raw_times:
            t = _norm_hhmm(item)
            if t and t not in times:
                times.append(t)
        s["times"] = sorted(times)
        try:
            s["interval_hours"] = max(1, min(24, int(s.get("interval_hours", 3))))
            s["interval_minutes"] = max(0, min(59, int(s.get("interval_minutes", 0))))
        except Exception:
            s["interval_hours"], s["interval_minutes"] = 3, 0
        s["enabled"] = bool(s.get("enabled", True)) and mode != "off"
        return s

    def compute_next(self, sched, now=None):
        now = now or core.now_bj()
        s = self.normalize(sched)
        if not s["enabled"]:
            return None
        if s["mode"] == "daily":
            # 每天固定时刻列表（times），为空时回退旧字段 daily_time
            slots = s["times"] or [s["daily_time"]]
            day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
            for hm in slots:
                hh, mm = map(int, hm.split(":"))
                t = day0 + timedelta(hours=hh, minutes=mm)
                if t > now:
                    return t
            hh, mm = map(int, slots[0].split(":"))
            return day0 + timedelta(days=1, hours=hh, minutes=mm)
        # 按自然整点对齐：每天从 00:M 起，每 N 小时的整点触发（如 6 小时 + 第 0 分 → 00:00/06:00/12:00/18:00）
        n = s["interval_hours"]
        minute = s["interval_minutes"]
        day_start = now.replace(hour=0, minute=minute, second=0, microsecond=0)
        for h in range(0, 24, n):
            t = day_start + timedelta(hours=h)
            if t > now:
                return t
        return day_start + timedelta(days=1)

    def recompute(self, sched=None):
        if sched is None:
            sched = core.load_config().get("schedule", {})
        self.next_run = self.compute_next(sched)

    def mark_manual_refresh(self, sched=None):
        self.last_run = core.now_bj()
        self.recompute(sched)

    def backoff_quota(self):
        """额度耗尽时退避到次日 00:10 再试，避免白跑与刷屏。"""
        self.next_run = (core.now_bj() + timedelta(days=1)).replace(
            hour=0, minute=10, second=0, microsecond=0
        )

    def status(self):
        return {
            "next_run": self.next_run.strftime(FMT) if self.next_run else "",
            "last_run": self.last_run.strftime(FMT) if self.last_run else "",
            "last_error": self.last_error,
            "running": self.running,
        }

    def run_once(self, cfg=None):
        if self.running:
            return
        with LOCK:
            self.running = True
            try:
                cfg = cfg or core.load_config()
                cfg, traces, summary = core.refresh(cfg, core.load_traces())
                core.write_html(cfg, traces)
                self.last_run = core.now_bj()
                self.last_summary = summary
                self.last_error = ""
                if any(item.get("quota_exhausted") for item in summary):
                    self.backoff_quota()
                else:
                    self.recompute(cfg.get("schedule", {}))
            except Exception as e:
                self.last_error = str(e)
            finally:
                self.running = False

    def loop(self):
        while True:
            try:
                cfg = core.load_config()
                sched = self.normalize(cfg.get("schedule", {}))
                if not sched["enabled"]:
                    self.next_run = None
                elif self.next_run is None:
                    self.recompute(sched)
                elif core.now_bj() >= self.next_run:
                    self.run_once(cfg)
            except Exception as e:
                self.last_error = str(e)
            time.sleep(15)


SCHEDULER = Scheduler()


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Auth-Token")

    def _token(self):
        auth = self.headers.get(AUTH_HEADER, "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return self.headers.get("X-Auth-Token", "").strip()

    def _session(self):
        tok = self._token()
        if not tok:
            return None
        with SESSIONS_LOCK:
            sess = SESSIONS.get(tok)
            if not sess:
                return None
            if sess.get("expires", 0) <= time.time():
                SESSIONS.pop(tok, None)
                return None
            return {"token": tok, "username": sess.get("username", ""), "expires": sess["expires"]}

    def _auth_payload(self):
        sess = self._session()
        if not sess:
            return {"ok": True, "logged_in": False, "username": "", "expires_at": ""}
        return {
            "ok": True,
            "logged_in": True,
            "username": sess["username"],
            "expires_at": datetime.fromtimestamp(sess["expires"], core.BJ_TZ).strftime(FMT),
        }

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except Exception:
            return {}

    def _file(self, filepath, ctype=None):
        """返回静态文件（Vite 构建产物或大屏概览 HTML）。"""
        if not os.path.isfile(filepath):
            self._json(404, {"ok": False, "error": "not found"})
            return
        if ctype is None:
            ctype = mimetypes.guess_type(filepath)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(filepath, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _html(self, html, code=200):
        body = html.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/state":
            sess = self._session()
            is_admin = sess is not None
            cfg = core.load_config()
            cfg["schedule"] = SCHEDULER.normalize(cfg.get("schedule", {}))
            self._json(200, {
                "ok": True, "config": _public_config(cfg, is_admin), "traces": core.load_traces(),
                "scheduler": SCHEDULER.status(), "usage": core.load_usage(),
                "quota": core.quota_info(cfg), "auth": self._auth_payload(),
                "rendered_at": core.now_bj().strftime(FMT),
            })
        elif path == "/api/auth/status":
            cfg = core.load_config()
            payload = self._auth_payload()
            payload["configured"] = bool((cfg.get("admin") or {}).get("password_hash"))
            payload["username_hint"] = (cfg.get("admin") or {}).get("username", "admin")
            self._json(200, payload)
        elif path == "/api/health":
            self._json(200, {"ok": True, "service": "express-monitor", "port": PORT, "scheduler": SCHEDULER.status()})
        elif path in ("/", "/index.html"):
            # Vite+React 管理端（构建产物 dist/）；未构建时给出提示
            index = os.path.join(DIST_DIR, "index.html")
            if os.path.isfile(index):
                self._file(index, "text/html")
            else:
                self._html(
                    "<!doctype html><meta charset='utf-8'><title>快递监控</title>"
                    "<div style='font:14px/1.8 system-ui;padding:32px'>"
                    "<h3>前端尚未构建</h3>"
                    "<p>在 express-monitor 目录运行 <code>npm run build</code> 生成 dist/，"
                    "开发模式可运行 <code>npm run dev</code> 访问 http://127.0.0.1:5173。</p>"
                    "<p>大屏概览页：<a href='/overview'>/overview</a></p></div>"
                )
        elif path == "/overview":
            # 大屏概览页：原单文件页面（由 monitor_core.render_html 生成）
            self._file(core.HTML_PATH, "text/html")
        elif path.startswith("/assets/"):
            rel = os.path.normpath(path.lstrip("/"))
            full = os.path.join(DIST_DIR, rel)
            root = os.path.abspath(DIST_DIR)
            if os.path.commonpath([os.path.abspath(full), root]) != root:
                self._json(403, {"ok": False, "error": "forbidden"})
            else:
                self._file(full)
        elif path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        body = self._body()
        with LOCK:
            try:
                if path == "/api/auth/login":
                    cfg = core.load_config()
                    admin = cfg.get("admin") or {}
                    username = str(body.get("username") or admin.get("username") or "admin").strip()
                    password = str(body.get("password") or "")
                    stored = str(admin.get("password_hash") or "")
                    if not stored:
                        raise ValueError("尚未设置管理员密码：在项目目录运行 python set_password.py 设置新密码")
                    if username != (admin.get("username") or "admin") or not core.verify_password(password, stored):
                        time.sleep(0.35)
                        raise ValueError("账号或密码不正确")
                    token, exp = _new_session(username, admin.get("session_hours", 12))
                    self._json(200, {
                        "ok": True, "token": token, "username": username,
                        "expires_at": datetime.fromtimestamp(exp).strftime(FMT),
                    })
                    return
                if path == "/api/auth/logout":
                    tok = self._token()
                    with SESSIONS_LOCK:
                        SESSIONS.pop(tok, None)
                    self._json(200, {"ok": True})
                    return
                if path == "/api/auth/password":
                    sess = self._session()
                    if not sess:
                        self._json(401, {"ok": False, "need_login": True, "error": "请先登录管理员"})
                        return
                    old_pwd = str(body.get("old_password") or "")
                    new_pwd = str(body.get("new_password") or "")
                    if len(new_pwd) < 6:
                        raise ValueError("新密码至少 6 位")
                    cfg = core.load_config()
                    admin = cfg.setdefault("admin", {})
                    if not core.verify_password(old_pwd, admin.get("password_hash", "")):
                        raise ValueError("原密码不正确")
                    admin["password_hash"] = core.hash_password(new_pwd)
                    core.save_config(cfg)
                    with SESSIONS_LOCK:
                        for k in list(SESSIONS.keys()):
                            if k != sess["token"]:
                                SESSIONS.pop(k, None)
                    self._json(200, {"ok": True})
                    return

                # 以下都是写操作：未登录管理员一律拒绝
                if not self._session():
                    self._json(401, {"ok": False, "need_login": True, "error": "请先登录管理员"})
                    return

                if path == "/api/config":
                    old_cfg = core.load_config()
                    cfg = body.get("config") or body
                    cfg = json.loads(json.dumps(cfg, ensure_ascii=False))
                    if not isinstance(cfg.get("webhooks"), list) or not isinstance(cfg.get("orders"), list):
                        raise ValueError("配置格式不正确：需要 webhooks 与 orders 列表")
                    # 管理员账号信息只能走 /api/auth/* 修改，配置保存时沿用磁盘值
                    cfg["admin"] = old_cfg.get("admin") or {}
                    for wh in cfg["webhooks"]:
                        u = str(wh.get("url", "")).strip()
                        if u and not u.startswith(("http://", "https://")):
                            raise ValueError("Webhook 地址必须以 http:// 或 https:// 开头")
                    cfg["schedule"] = SCHEDULER.normalize(cfg.get("schedule", {}))
                    core.save_config(cfg)
                    # 单号改名：迁移轨迹、签名与阶段去重记录，避免历史数据留在旧单号下
                    renames = body.get("renames") or []
                    if isinstance(renames, list) and renames:
                        cfg2 = core.load_config()
                        tr = core.load_traces()
                        moved = False
                        for r in renames:
                            frm = str((r or {}).get("from", "")).strip()
                            to = str((r or {}).get("to", "")).strip()
                            if not frm or not to or frm == to:
                                continue
                            if frm in tr:
                                data = tr.pop(frm)
                                data["number"] = to
                                tr[to] = data
                                moved = True
                            for key in ("last_signature", "notified_stages"):
                                m = cfg2.get(key)
                                if isinstance(m, dict) and frm in m:
                                    m[to] = m.pop(frm)
                        if moved:
                            core.save_traces(tr)
                        core.save_config(cfg2)
                    cfg = core.load_config()
                    traces = core.load_traces()
                    core.write_html(cfg, traces)
                    if any((v or {}).get("quota_exhausted") for v in traces.values()):
                        SCHEDULER.backoff_quota()
                    else:
                        SCHEDULER.recompute(cfg["schedule"])
                    self._json(200, {
                        "ok": True, "config": _public_config(cfg, True), "traces": traces,
                        "usage": core.load_usage(), "quota": core.quota_info(cfg),
                        "scheduler": SCHEDULER.status(), "auth": self._auth_payload(),
                        "rendered_at": core.now_bj().strftime(FMT)
                    })

                elif path == "/api/refresh":
                    numbers = body.get("numbers")
                    force_key = bool(body.get("force_key") or body.get("use_key"))
                    cfg, traces, summary = core.refresh(
                        core.load_config(), core.load_traces(), numbers=numbers,
                        force_key=force_key,
                    )
                    core.write_html(cfg, traces)
                    if any(item.get("quota_exhausted") for item in summary):
                        SCHEDULER.backoff_quota()
                    else:
                        SCHEDULER.mark_manual_refresh(cfg.get("schedule", {}))
                    self._json(200, {
                        "ok": True, "config": _public_config(cfg, True), "traces": traces,
                        "summary": summary, "scheduler": SCHEDULER.status(),
                        "usage": core.load_usage(), "quota": core.quota_info(cfg),
                        "auth": self._auth_payload(),
                        "rendered_at": core.now_bj().strftime(FMT)
                    })

                elif path == "/api/webhook/test":
                    url = str(body.get("url", "")).strip()
                    name = str(body.get("name", "")).strip() or "未命名通知群"
                    if not url.startswith(("http://", "https://")):
                        raise ValueError("请填写有效的 Webhook 地址")
                    content = (
                        f"### 快递监控 · 测试通知\n"
                        f"> 通知群：{name}\n"
                        f"**结果**：企业微信 Webhook 连通正常，后续快递轨迹变化会按订单配置推送到这里。"
                    )
                    core.send_webhook(url, content)
                    self._json(200, {"ok": True, "name": name})

                elif path == "/api/notify/preview":
                    tpl = body.get("template")
                    num = str(body.get("number", "")).strip()
                    cfg = core.load_config()
                    traces = core.load_traces()
                    order = next((o for o in cfg["orders"] if o.get("number") == num), None)
                    if not order:
                        order = (cfg["orders"] or [{}])[0]
                    data = traces.get(order.get("number", "")) or {}
                    if not data.get("nodes"):
                        # 无真实轨迹时用示例数据预览，避免模板空白
                        order = {"number": order.get("number") or "SF0000000000000",
                                 "note": order.get("note") or "示例：S318 设备寄回"}
                        data = {
                            "status": "运输中", "origin": "四川成都市", "destination": "广东东莞市",
                            "updated_at": core.now_bj().strftime(FMT), "query_channel": "免费额度",
                            "nodes": [
                                {"time": "2026-12-24 18:59:22", "status": "已揽收",
                                 "context": "[成都市]顺丰速运 已收取快件"},
                                {"time": "2026-12-25 04:31:12", "status": "运输中",
                                 "context": "[眉山市]快件到达 【成都青龙大件转运中心】"},
                            ],
                        }
                    self._json(200, {
                        "ok": True, "content": core.render_notice(tpl, order, data, ["轨迹变化"]),
                        "number": order.get("number", ""),
                    })

                elif path == "/api/notify/template":
                    tpl = body.get("template")
                    num = str(body.get("number", "")).strip()
                    cfg = core.load_config()
                    traces = core.load_traces()
                    order = next((o for o in cfg["orders"] if o.get("number") == num), None)
                    if not order:
                        raise ValueError("请选择有效的单号")
                    data = traces.get(num) or {}
                    if not data.get("nodes"):
                        raise ValueError("该单号暂无轨迹，先用「更新」抓取一次")
                    content = core.render_notice(tpl, order, data, ["手动测试模板"])
                    wh_map = {w["id"]: w for w in cfg.get("webhooks", [])}
                    results = []
                    for wid in (order.get("webhook_ids") or []):
                        wh = wh_map.get(wid)
                        if not wh or not wh.get("url"):
                            continue
                        try:
                            core.send_webhook(wh["url"], content)
                            results.append({"id": wid, "name": wh.get("name", ""), "ok": True})
                        except Exception as e:
                            results.append({"id": wid, "name": wh.get("name", ""), "ok": False, "error": str(e)})
                    self._json(200, {"ok": True, "results": results, "content": content})

                elif path == "/api/notify":
                    num = str(body.get("number", "")).strip()
                    cfg = core.load_config()
                    traces = core.load_traces()
                    order = next((o for o in cfg["orders"] if o.get("number") == num), None)
                    data = traces.get(num)
                    if not order or not data or not data.get("nodes"):
                        raise ValueError("该单号暂无可发送的轨迹数据")
                    results = core.notify_order(order, data, cfg, "手动触发通知")
                    self._json(200, {"ok": True, "results": results})

                else:
                    self._json(404, {"ok": False, "error": "not found"})
            except Exception as e:
                self._json(200, {"ok": False, "error": str(e)})


def main():
    # 数据目录可单独挂载（Docker 部署）；每次启动重渲染概览 HTML，保证模板更新后立即生效
    os.makedirs(core.DATA_DIR, exist_ok=True)
    try:
        core.write_html(core.load_config(), core.load_traces())
    except Exception as e:
        print(f"init overview html failed: {e}", flush=True)
    threading.Thread(target=SCHEDULER.loop, daemon=True, name="schedule-loop").start()
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"express-monitor API + scheduler listening on http://{HOST}:{PORT}", flush=True)
    print(f"data dir: {core.DATA_DIR}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
