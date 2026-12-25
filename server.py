#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地配置、刷新与自动更新调度服务：让监控网页能新增单号、配置 Webhook 与自动更新策略。"""

import json
import threading
import time
import urllib.parse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import monitor_core as core

PORT = 8767
LOCK = threading.Lock()
FMT = "%Y-%m-%d %H:%M:%S"


class Scheduler:
    """按 config.json 的 schedule 配置定时抓取：每天几点 / 按周期间隔。"""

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
        try:
            hh, mm = str(s.get("daily_time", "09:00")).split(":")
            s["daily_time"] = f"{max(0, min(23, int(hh))):02d}:{max(0, min(59, int(mm))):02d}"
        except Exception:
            s["daily_time"] = "09:00"
        try:
            s["interval_hours"] = max(0, min(168, int(s.get("interval_hours", 3))))
            s["interval_minutes"] = max(0, min(59, int(s.get("interval_minutes", 0))))
        except Exception:
            s["interval_hours"], s["interval_minutes"] = 3, 0
        if s["interval_hours"] == 0 and s["interval_minutes"] == 0:
            s["interval_hours"] = 3
        s["enabled"] = bool(s.get("enabled", True)) and mode != "off"
        return s

    def compute_next(self, sched, now=None):
        now = now or datetime.now()
        s = self.normalize(sched)
        if not s["enabled"]:
            return None
        if s["mode"] == "daily":
            hh, mm = map(int, s["daily_time"].split(":"))
            t = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if t <= now:
                t += timedelta(days=1)
            return t
        secs = s["interval_hours"] * 3600 + s["interval_minutes"] * 60
        base = self.last_run or now
        return base + timedelta(seconds=secs)

    def recompute(self, sched=None):
        if sched is None:
            sched = core.load_config().get("schedule", {})
        self.next_run = self.compute_next(sched)

    def mark_manual_refresh(self, sched=None):
        self.last_run = datetime.now()
        self.recompute(sched)

    def backoff_quota(self):
        """额度耗尽时退避到次日 00:10 再试，避免白跑与刷屏。"""
        self.next_run = (datetime.now() + timedelta(days=1)).replace(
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
                self.last_run = datetime.now()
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
                elif datetime.now() >= self.next_run:
                    self.run_once(cfg)
            except Exception as e:
                self.last_error = str(e)
            time.sleep(15)


SCHEDULER = Scheduler()


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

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

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/state":
            cfg = core.load_config()
            cfg["schedule"] = SCHEDULER.normalize(cfg.get("schedule", {}))
            self._json(200, {
                "ok": True, "config": cfg, "traces": core.load_traces(),
                "scheduler": SCHEDULER.status(), "usage": core.load_usage(),
                "quota": core.quota_info(cfg),
                "rendered_at": datetime.now().strftime(FMT),
            })
        elif path == "/api/health":
            self._json(200, {"ok": True, "service": "express-monitor", "port": PORT, "scheduler": SCHEDULER.status()})
        else:
            self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        body = self._body()
        with LOCK:
            try:
                if path == "/api/config":
                    cfg = body.get("config") or body
                    if not isinstance(cfg.get("webhooks"), list) or not isinstance(cfg.get("orders"), list):
                        raise ValueError("配置格式不正确：需要 webhooks 与 orders 列表")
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
                        "ok": True, "config": cfg, "traces": traces, "usage": core.load_usage(),
                        "quota": core.quota_info(cfg),
                        "scheduler": SCHEDULER.status(), "rendered_at": datetime.now().strftime(FMT)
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
                        "ok": True, "config": cfg, "traces": traces,
                        "summary": summary, "scheduler": SCHEDULER.status(),
                        "usage": core.load_usage(), "quota": core.quota_info(cfg),
                        "rendered_at": datetime.now().strftime(FMT)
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
                            "updated_at": datetime.now().strftime(FMT), "query_channel": "免费额度",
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
    threading.Thread(target=SCHEDULER.loop, daemon=True, name="schedule-loop").start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"express-monitor API + scheduler listening on http://127.0.0.1:{PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
