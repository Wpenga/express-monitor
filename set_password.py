#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""设置或重置管理员登录密码（写入 config.json 的 PBKDF2 哈希）。

用法：python set_password.py [新密码] [用户名]
不传新密码时交互输入（隐藏回显）；用户名默认沿用/为 admin。
"""

import getpass
import sys

import monitor_core as core


def main():
    args = sys.argv[1:]
    pwd = args[0] if args else ""
    if not pwd:
        pwd = getpass.getpass("新密码（至少 6 位）：")
        confirm = getpass.getpass("再输入一次：")
        if pwd != confirm:
            print("两次输入不一致，未修改。")
            return 1
    if len(pwd) < 6:
        print("密码至少 6 位，未修改。")
        return 1
    cfg = core.load_config()
    admin = cfg.setdefault("admin", {"username": "admin", "password_hash": "", "session_hours": 12})
    if len(args) > 1:
        admin["username"] = args[1].strip() or "admin"
    admin["password_hash"] = core.hash_password(pwd)
    core.save_config(cfg)
    print(f"已更新管理员密码：用户名 {admin.get('username', 'admin')}（服务无需重启即可用新密码登录；建议重启 server.py 让旧会话立即失效）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
