# -*- coding: utf-8 -*-
"""把服务器上的试用数据拉回本地（只读快照，不碰本地开发库）。

用法：
    set MATH_DEPLOY_PWD=密码
    python scripts/pull_remote_data.py --host 10.120.17.126 --user zhiyuan.zhou

落到 data/trial/<日期-时间>/：
    question_bank.db   一致快照（服务器上先做 sqlite backup，避开 WAL 半写）
    events.jsonl       事件流（没有就跳过）
    gen_drafts/        出题过程草稿（每个 id 一个 json）
    summary.json       各表行数，先看这个
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--user", required=True)
    ap.add_argument("--dest", default="")
    args = ap.parse_args()

    pwd = os.environ.get("MATH_DEPLOY_PWD") or ""
    if not pwd:
        print("先设 MATH_DEPLOY_PWD")
        return 2
    try:
        import paramiko
    except ImportError:
        print("需要 paramiko：python -m pip install paramiko")
        return 2

    stamp = time.strftime("%Y%m%d-%H%M")
    dest = Path(args.dest) if args.dest else ROOT / "data" / "trial" / stamp
    dest.mkdir(parents=True, exist_ok=True)

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(args.host, username=args.user, password=pwd, timeout=20)
    c.get_transport().set_keepalive(15)

    def run(cmd: str, timeout: int = 300) -> str:
        _i, o, e = c.exec_command(cmd, timeout=timeout)
        return (o.read().decode("utf-8", "replace") + e.read().decode("utf-8", "replace")).strip()

    home = run("echo $HOME")
    base = home.rstrip("/") + "/mathforai"
    print("服务器目录:", base)

    snap = "/tmp/trial_snapshot.db"
    code = (
        "import sqlite3,sys;"
        f"src=sqlite3.connect({(base + '/data/question_bank.db')!r});"
        f"dst=sqlite3.connect({snap!r});"
        "src.backup(dst);dst.close();src.close();print('snapshot ok')"
    )
    print(run("python3 -c " + shlex.quote(code)))

    count_code = (
        "import sqlite3,json;c=sqlite3.connect(%r);"
        "tabs=[t[0] for t in c.execute(\"select name from sqlite_master where type='table'\")];"
        "print(json.dumps({t: c.execute('select count(*) from '+t).fetchone()[0] for t in tabs}, ensure_ascii=False))" % snap
    )
    counts_raw = run("python3 -c " + shlex.quote(count_code))
    counts = {}
    for line in reversed(counts_raw.splitlines()):
        try:
            counts = json.loads(line)
            break
        except Exception:
            continue
    print("表行数:", json.dumps(counts, ensure_ascii=False))

    sftp = c.open_sftp()
    try:
        sftp.get(snap, str(dest / "question_bank.db"))
        print(f"  question_bank.db {(dest / 'question_bank.db').stat().st_size/1024:.0f} KB")
    except Exception as exc:
        print("  question_bank.db 取不到：", exc)
        return 1

    # 学生自接模型的密钥只留在服务器上：拉回来的快照里一律清掉
    try:
        import sqlite3 as _sq
        _db = _sq.connect(str(dest / "question_bank.db"))
        _n = 0
        try:
            _n = _db.execute("SELECT COUNT(*) FROM student_ai").fetchone()[0]
            _db.execute("DELETE FROM student_ai")
            try:
                _m = _db.execute("SELECT COUNT(*) FROM teacher_ai").fetchone()[0]
                _db.execute("DELETE FROM teacher_ai")
                _n += _m
            except _sq.OperationalError:
                pass
            _db.commit()
        except _sq.OperationalError:
            pass
        _db.close()
        if _n:
            print(f"  已清掉 {_n} 条学生自接模型配置（密钥不进本地快照）")
    except Exception as exc:
        print("  清理 student_ai 失败：", exc)

    for name in ("events.jsonl",):
        try:
            sftp.get(f"{base}/data/{name}", str(dest / name))
            print(f"  {name} {(dest / name).stat().st_size/1024:.0f} KB")
        except Exception:
            print(f"  {name} 没有（跳过）")

    drafts_dir = dest / "gen_drafts"
    drafts_dir.mkdir(exist_ok=True)
    try:
        names = [n for n in sftp.listdir(f"{base}/data/gen_drafts") if n.endswith(".json")]
        for n in names:
            sftp.get(f"{base}/data/gen_drafts/{n}", str(drafts_dir / n))
        print(f"  gen_drafts: {len(names)} 个")
    except Exception as exc:
        print("  gen_drafts 没取到：", exc)
    sftp.close()

    (dest / "summary.json").write_text(json.dumps(
        {"pulled_at": time.strftime("%Y-%m-%d %H:%M:%S"), "host": args.host, "tables": counts},
        ensure_ascii=False, indent=2), encoding="utf-8")
    c.close()
    print("\n已拉到:", dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
