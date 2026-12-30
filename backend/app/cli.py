"""命令行工具。

    python -m app.cli reset-password    重置管理员密码（会让所有会话失效）
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys

from .config import Config
from .db import Database
from .security import hash_password


async def _reset(config: Config, password: str) -> None:
    db = Database(config.db_path)
    await db.open()
    try:
        await db.kv_set("password_hash", hash_password(password))
        await db.execute("DELETE FROM sessions")
    finally:
        await db.close()


def _drop_root(config: Config) -> None:
    """docker exec 默认是 root；切换到数据库文件的属主，避免产生 root 属主的 WAL 文件。"""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        st = config.db_path.stat()
        if st.st_uid != 0:
            os.setgroups([])
            os.setgid(st.st_gid)
            os.setuid(st.st_uid)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("reset-password", help="重置管理员密码")
    rp.add_argument("--password-stdin", action="store_true", help="从标准输入读取新密码（脚本用）")
    args = parser.parse_args(argv)

    config = Config.from_env()
    if args.cmd == "reset-password":
        if not config.db_path.exists():
            print(f"找不到数据库 {config.db_path}，请确认 DATA_DIR", file=sys.stderr)
            return 1
        _drop_root(config)
        if args.password_stdin:
            pw = sys.stdin.readline().rstrip("\r\n")
            confirm = pw
        else:
            pw = getpass.getpass("新密码（8–128 位）：")
            confirm = getpass.getpass("再次输入：")
        if pw != confirm:
            print("两次输入不一致", file=sys.stderr)
            return 1
        if not 8 <= len(pw) <= 128:
            print("密码长度应为 8–128 位", file=sys.stderr)
            return 1
        asyncio.run(_reset(config, pw))
        print("密码已重置，所有已登录的会话已失效。")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
