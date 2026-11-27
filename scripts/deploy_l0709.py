# -*- coding: utf-8 -*-
"""Deploy the six L07-L09 English questions to the trial server as drafts.

Password is read from MATH_DEPLOY_PWD only; it is never written to disk.
"""
from __future__ import annotations
import json, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST = "10.120.17.126"
USER = "zhiyuan.zhou"
BASE = None

def main() -> int:
    pwd = os.environ.get("MATH_DEPLOY_PWD") or ""
    if not pwd:
        print("MATH_DEPLOY_PWD is not set")
        return 2
    try:
        import paramiko
    except ImportError:
        print("paramiko is missing")
        return 2
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, password=pwd, timeout=25,
              look_for_keys=False, allow_agent=False)
    c.get_transport().set_keepalive(15)
    def run(cmd: str, timeout: int = 300) -> str:
        _i, o, e = c.exec_command(cmd, timeout=timeout)
        return (o.read().decode("utf-8", "replace") + e.read().decode("utf-8", "replace")).strip()
    home = run("echo $HOME").strip()
    base = home.rstrip("/") + "/mathforai"
    print("remote base:", base)
    run("mkdir -p '" + base + "/data/gen_out/l0709_en' '" + base + "/data/gen_out/l0709_zh' '" + base + "/scripts'")
    sftp = c.open_sftp()
    en_files = sorted((ROOT / "data" / "gen_out").glob("l0709_en_*.json"))
    zh_files = sorted((ROOT / "data" / "gen_out").glob("l0709_L*.json"))
    if len(en_files) != 6 or len(zh_files) != 6:
        print("expected 6 English + 6 Chinese artifacts, got", len(en_files), len(zh_files))
        return 2
    for f in en_files:
        sftp.put(str(f), base + "/data/gen_out/l0709_en/" + f.name)
    for f in zh_files:
        sftp.put(str(f), base + "/data/gen_out/l0709_zh/" + f.name)
    sftp.put(str(ROOT / "scripts" / "import_generated.py"), base + "/scripts/import_generated_l0709.py")
    sftp.put(str(ROOT / "scripts" / "l0709_server_overlay.py"), base + "/scripts/l0709_add_work_zh.py")
    sftp.put(str(ROOT / "scripts" / "l0709_server_verify.py"), base + "/scripts/l0709_server_verify.py")
    sftp.close()
    print("uploaded", len(en_files), "English and", len(zh_files), "Chinese files")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    print("backup:", run("cd '" + base + "' && cp -a data/question_bank.db data/question_bank.db.before_l0709_" + stamp + " && echo ok")[:400])
    print("import:")
    imp = run("cd '" + base + "' && python3 scripts/import_generated_l0709.py data/gen_out/l0709_en/*.json --code-prefix G --status draft --manifest data/gen_out/l0709_en_imported.json", timeout=300)
    print(imp[:4000])
    print("overlay:")
    ov = run("cd '" + base + "' && python3 scripts/l0709_add_work_zh.py", timeout=300)
    print(ov[:4000])
    print("restart:")
    rr = run("cd '" + base + "' && sh scripts/run_server.sh 2>&1 | tail -8", timeout=120)
    print(rr[:2000])
    print("health:", run("curl -s -m 5 http://127.0.0.1:5055/api/health")[:800])
    print("verify:")
    vv = run("cd '" + base + "' && python3 scripts/l0709_server_verify.py", timeout=300)
    print(vv[:4000])
    # pull merged overlay back so future deploys keep it
    sftp = c.open_sftp()
    import tempfile
    tmp = str(Path(tempfile.gettempdir()) / "work_zh_l0709_merged.json")
    sftp.get(base + "/platform/work_zh.json", tmp)
    sftp.close()
    local = ROOT / "platform" / "work_zh.json"
    backup = ROOT / "data" / "gen_out" / "work_zh.local.before_l0709.json"
    if local.exists():
        backup.write_text(local.read_text(encoding="utf-8"), encoding="utf-8")
    merged = Path(tmp).read_text(encoding="utf-8")
    local.write_text(merged, encoding="utf-8")
    print("local work_zh updated; backup:", backup)
    c.close()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())