# -*- coding: utf-8 -*-
"""把平台同步到内网服务器并重启（小范围试用用）。

用法：
    set MATH_DEPLOY_PWD=密码
    python scripts/deploy_remote.py --host 10.120.17.126 --user zhiyuan.zhou

做的事：本地打包（不含 _archive/docs/截图/草稿）→ SFTP 上传 → 解包到 ~/mathforai
（**不覆盖服务器上的 data/question_bank.db**）→ 重启进程 → 打一次 /api/health。
密码只从环境变量读，不写进文件。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REMOTE_DIR = "~/mathforai"
# 服务器上的数据是「试用数据」，本地的是「调试数据」：数据库、事件流、作答原文、
# 拉回来的快照都不上传，免得把调试数据混进试用数据里。
SKIP = {"_archive", ".git", "__pycache__", "docs", "exports", "数据采集思路",
        "data/walkthrough", "data/gen_out", "data/gen_drafts", "data/trial",
        "data/events.jsonl", "data/answers"}


def pack(dest: Path, with_questions: bool = False) -> None:
    with tarfile.open(dest, "w:gz") as tar:
        # 注意：不打包 .env —— 服务器上的 key / 口令 / 时区是本机配置，
        # 每次部署都覆盖会把服务器上改过的设置（MATH_PASS、MATH_SECRET）冲掉。
        for item in ("platform", "data", "scripts", "requirements.txt",
                     "README.md", "MAP.md"):
            p = ROOT / item
            if not p.exists():
                continue
            if p.is_dir():
                for f in p.rglob("*"):
                    rel = f.relative_to(ROOT).as_posix()
                    if not f.is_file() or f.suffix == ".pyc":
                        continue
                    if any(rel == s or rel.startswith(s + "/") for s in SKIP):
                        continue
                    tar.add(f, arcname=rel)
            else:
                tar.add(p, arcname=item)
        if with_questions:
            # data/gen_out 平时不上传；这次只带六道 L04–L06 的产线 JSON。
            gd = ROOT / "data" / "gen_out"
            for f in sorted(gd.glob("l4l6_L*.json")):
                tar.add(f, arcname=f.relative_to(ROOT).as_posix())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--user", required=True)
    ap.add_argument("--port", type=int, default=5055)
    ap.add_argument("--with-questions", action="store_true",
                    help="同时上传 data/gen_out/l4l6_L*.json 并导入服务器库（先备份数据库）")
    args = ap.parse_args()

    pwd = os.environ.get("MATH_DEPLOY_PWD") or ""
    if not pwd:
        print("先设 MATH_DEPLOY_PWD 环境变量")
        return 2
    try:
        import paramiko
    except ImportError:
        print("需要 paramiko：python -m pip install paramiko")
        return 2

    tmp = Path(tempfile.gettempdir()) / "mathforai_deploy.tar.gz"
    pack(tmp, with_questions=args.with_questions)
    print(f"打包 {tmp.stat().st_size/1e6:.1f} MB")

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(args.host, username=args.user, password=pwd, timeout=20)
    c.get_transport().set_keepalive(15)

    def run(cmd: str, timeout: int = 300) -> str:
        _i, o, e = c.exec_command(cmd, timeout=timeout)
        return (o.read().decode("utf-8", "replace") + e.read().decode("utf-8", "replace")).strip()

    sftp = c.open_sftp()
    sftp.put(str(tmp), "/tmp/mathforai_deploy.tar.gz")
    sftp.close()
    print("上传完成")

    # 注意：tar 里的路径没有 "./" 前缀，--exclude 也必须不带 ./，否则排除不生效
    print(run(f"mkdir -p {REMOTE_DIR} && tar --exclude='data/question_bank.db' "
              f"--exclude='data/question_bank.db-wal' --exclude='data/question_bank.db-shm' "
              f"--exclude='data/events.jsonl' "
              f"-xzf /tmp/mathforai_deploy.tar.gz -C {REMOTE_DIR} && echo unpacked"))
    # 用 pidfile 重启：pkill -f 会把这台机器的 sudo 和别的 python 一起误伤
    print("重启：", run(f"cd {REMOTE_DIR} && sh scripts/run_server.sh 2>&1 | tail -3")[:300])
    # 没有 sudo，用 crontab 代替 systemd：开机自启 + 每 5 分钟保活
    cron = (
        "cd ~ && ( crontab -l 2>/dev/null | grep -v 'mathforai/scripts' ; "
        f"echo '@reboot sleep 30; sh $HOME/mathforai/scripts/run_server.sh >/dev/null 2>&1' ; "
        f"echo '*/5 * * * * sh $HOME/mathforai/scripts/watchdog.sh' ) | crontab - && "
        "crontab -l | tail -3"
    )
    print("定时任务：", run(cron)[:300])
    if args.with_questions:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        print("备份服务器库：", run(
            f"cd {REMOTE_DIR} && cp -a data/question_bank.db data/question_bank.db.before_l4l6_{stamp} "
            f"&& ls -lh data/question_bank.db.before_l4l6_{stamp}")[:300])
        print("导入题目：", run(
            f"cd {REMOTE_DIR} && python3 scripts/import_generated.py "
            f"data/gen_out/l4l6_L*.json --manifest data/gen_out/l4l6_imported.json",
            timeout=300)[:2000])
    print(run(f"curl -s -m 5 http://127.0.0.1:{args.port}/api/health")[:300])
    c.close()
    print()
    print(f"访问地址： http://{args.host}:{args.port}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
