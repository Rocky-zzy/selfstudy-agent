"""Run the official DSH headless CLI for this project (stdlib only)."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid


ROOT = Path(__file__).resolve().parents[1]
DSH = Path(os.environ.get("LOCALAPPDATA", "")) / (
    "Programs/DeepSeek Harness/resources/runtime/cli/bin/dsh.cmd"
)


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def child_environment():
    """Load only the existing project API key, never evaluate or persist .env."""
    env = os.environ.copy()
    if not env.get("DEEPSEEK_API_KEY"):
        dotenv = ROOT / ".env"
        if dotenv.is_file():
            match = re.search(
                r"^\s*(?:export\s+)?DEEPSEEK_API_KEY\s*=\s*([^\r\n]+)",
                dotenv.read_text(encoding="utf-8-sig"),
                re.MULTILINE,
            )
            if match:
                value = match.group(1).strip()
                if value.startswith(("'", '"')):
                    quote = value[0]
                    end = value.find(quote, 1)
                    value = value[1:end] if end != -1 else ""
                else:
                    value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
                if value:
                    env["DEEPSEEK_API_KEY"] = value
    return env


def stop_tree(process):
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            process.kill()
        process.wait(timeout=15)


def run(args, storage):
    workspace = Path(args.workspace).resolve()
    if not workspace.is_dir() or not workspace.is_relative_to(ROOT):
        raise ValueError("Workspace must be an existing directory inside this project")
    task = (
        Path(args.task_file).read_text(encoding="utf-8-sig")
        if args.task_file
        else sys.stdin.read()
    )
    if not task.strip():
        raise ValueError("Supply a UTF-8 --task-file or pipe a task to stdin")
    executable = Path(os.environ.get("DSH_CLI", str(DSH))).resolve()
    if not executable.is_file():
        raise ValueError("DSH CLI not found; set DSH_CLI to the absolute dsh.cmd path")
    state_path = storage / "sessions.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    previous = None if args.new_session else state.get(args.session)
    if previous and previous["cwd"] != str(workspace):
        raise ValueError("Session workspace differs; use another alias or --new-session")
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
    output = storage / "runs" / run_id
    output.mkdir(parents=True)
    (output / "task.md").write_text(task, encoding="utf-8")
    instruction = (
        "You are the DSH executor called by Codex, which owns planning and acceptance. "
        "Execute the task below directly; do not call dsh_run.py, DSH or Codex recursively. "
        "Do not delegate to subagents unless the task explicitly authorizes them. "
        "Preserve existing unrelated changes. Do not commit, publish, deploy, delete data, "
        "or read secrets unless the task explicitly requires and authorizes it. "
        "Do not modify AGENTS.md or this integration unless explicitly tasked to do so. "
        "If blocked by permissions, report the failure without waiting for approval. "
        "Report completion or failure, changed files, checks actually run and remaining "
        "issues in at most 300 Chinese characters. Never claim unrun checks passed.\n\n"
        "TASK FROM CODEX:\n" + task
    )
    command = [
        str(executable), "--profile", "headless", "--json",
        "--permission-mode", "workspace-write", "--approval-policy", "never",
    ]
    if previous:
        command.extend(["--session-id", previous["sessionId"]])
    command.append("-")
    print(f"DSH run: {output}", file=sys.stderr, flush=True)
    started = time.monotonic()
    failure = None
    with (output / "events.jsonl").open("wb") as events, (output / "stderr.log").open("wb") as diagnostics:
        process = subprocess.Popen(
            command, cwd=workspace, env=child_environment(), stdin=subprocess.PIPE,
            stdout=events, stderr=diagnostics,
        )
        try:
            process.communicate(instruction.encode("utf-8"), timeout=args.timeout)
        except subprocess.TimeoutExpired:
            failure = f"Timed out after {args.timeout} seconds; terminated the CLI process tree"
            stop_tree(process)
        except KeyboardInterrupt:
            failure = "Interrupted; terminated the CLI process tree"
            stop_tree(process)
    elapsed = round(time.monotonic() - started, 2)
    session_id = None
    final = None
    errors = []
    for line in (output / "events.jsonl").read_text(encoding="utf-8-sig").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            errors.append("Non-JSON stdout; see events.jsonl")
            continue
        if event.get("type") == "session":
            session_id = event.get("sessionId")
        elif event.get("type") == "final":
            final = event
            session_id = event.get("sessionId", session_id)
        elif event.get("type") == "error":
            errors.append(str(event.get("message", "DSH error")))
    if session_id:
        state[args.session] = {"sessionId": session_id, "cwd": str(workspace), "lastRun": str(output)}
        write_json(state_path, state)
    reason = (final or {}).get("reason") or {}
    success = not failure and not errors and process.returncode == 0 and reason.get("kind") == "completed"
    if not success and not failure:
        detail = reason.get("error") or {}
        failure = detail.get("message") or "; ".join(errors) or "DSH did not return a successful final event"
    text = (final or {}).get("text", "")
    metadata = {
        "success": success, "exitCode": process.returncode, "elapsedSeconds": elapsed,
        "sessionAlias": args.session, "sessionId": session_id, "cwd": str(workspace),
        "failure": failure,
    }
    write_json(output / "result.json", metadata)
    report = (
        f"# DSH execution report\n\nStatus: {'completed' if success else 'failed'}\n\n"
        f"Session: `{session_id}` (alias `{args.session}`)\n\n"
        f"Workspace: `{workspace}`\n\nElapsed: {elapsed}s; exit code: {process.returncode}\n\n"
        + (f"Failure: {failure}\n\n" if failure else "")
        + f"## Final response\n\n{text or '(no final response)'}\n"
    )
    (output / "report.md").write_text(report, encoding="utf-8")
    print(text, flush=True)
    print(f"DSH {'completed' if success else 'FAILED'} in {elapsed}s; report: {output / 'report.md'}", file=sys.stderr)
    if failure:
        print(failure, file=sys.stderr)
    return 0 if success else 1


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-file", help="UTF-8 task file; otherwise read stdin")
    parser.add_argument("--session", default="codex-main", help="Local alias for the real DSH session ID")
    parser.add_argument("--new-session", action="store_true", help="Start a fresh session for this alias")
    parser.add_argument("--workspace", default=str(ROOT), help="Project directory; must stay inside this repository")
    parser.add_argument("--timeout", type=int, default=900, help="Wall-clock limit in seconds (default: 900)")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    storage = ROOT / "outputs" / "dsh"
    storage.mkdir(parents=True, exist_ok=True)
    # A process-owned file lock prevents concurrent headless writes in this project.
    # It releases even on crashes; the file's existence does not indicate a lock.
    with (storage / ".run.lock").open("a+b") as lock:
        lock.seek(0, 2)
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        import msvcrt
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            print("Another DSH call is running in this project. Wait for it to finish.", file=sys.stderr)
            return 2
        try:
            return run(args, storage)
        except (OSError, ValueError) as exc:
            print(f"DSH launcher: {exc}", file=sys.stderr)
            return 1
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    sys.exit(main())
