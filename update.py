#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日自动化入口：刷新所有启用单号的轨迹、按需推送通知并重建监控网页。"""

import sys
import monitor_core as core


def main():
    cfg, traces, summary = core.refresh()
    path = core.write_html(cfg, traces)
    print("已更新:", path)
    print("监控单号:", len(cfg["orders"]), "| 通知群:", len(cfg["webhooks"]))
    for item in summary:
        if item["ok"]:
            sends = ",".join(
                f"{n['name']}({'OK' if n['ok'] else 'FAIL'})" for n in item["notifications"]
            ) or "无"
            print(f"  {item['number']}: {item['status']} | 渠道={item.get('channel') or '-'} | 变化={'是' if item['changed'] else '否'} | 触发={'、'.join(item.get('triggers') or []) or '无'} | 通知={sends}")
        else:
            tag = "（免 Key 额度耗尽，保留上次轨迹）" if item.get("quota_exhausted") else ""
            print(f"  {item['number']}: 抓取失败{tag} - {item['error']}")
    q = core.quota_info(cfg)
    print(f"查询渠道：免 Key 优先，失败才回退 Key | 今日免Key={q['today_free']} Key消耗={q['today_paid']} | 剩余Key配额≈{q['remaining']}/{q['total']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
