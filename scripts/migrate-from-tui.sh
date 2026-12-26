#!/usr/bin/env python3
"""Migrate active sessions from legacy Herdr TUI (`herdr`) into herdr-core (`hc`).

Default mode is --dry-run (read-only preview). Pass --apply to actually spawn
matching terminals in `hc`.
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys


def run_json(cmd):
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        msg = res.stderr.strip() or res.stdout.strip() or f"exit {res.returncode}"
        raise RuntimeError(f"Command failed ({' '.join(cmd)}): {msg}")
    return json.loads(res.stdout)


def slugify(text, max_len=28):
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return (s[:max_len].rstrip("-")) or "pane"


def build_resume_argv(pane):
    agent = pane.get("agent")
    sess = (pane.get("agent_session") or {}).get("value")
    if agent == "claude":
        return ["claude", "--resume", sess] if sess else ["claude", "--continue"]
    if agent == "codex":
        return ["codex", "resume", sess] if sess else ["codex", "resume", "--last"]
    if agent == "agy":
        return ["agy", "--conversation", sess] if sess else ["agy"]
    if agent == "pi":
        return ["pi", "--session", sess] if sess else ["pi", "--continue"]
    if agent:
        return [agent]
    return []  # plain default shell


def unique_name(base, used, max_len=32):
    base = re.sub(r"[^a-z0-9._-]+", "-", (base or "").lower()).strip("-._")
    if not base or not re.match(r"^[a-z0-9]", base) or re.match(r"^t[0-9]+$", base):
        base = f"m-{base}" if base else "m-pane"
    candidate = base[:max_len].rstrip("-._")
    n = 2
    while candidate in used or re.match(r"^t[0-9]+$", candidate):
        suffix = f"-{n}"
        candidate = base[: max_len - len(suffix)].rstrip("-._") + suffix
        n += 1
    used.add(candidate)
    return candidate


def main():
    parser = argparse.ArgumentParser(
        description="Migrate active sessions from Herdr TUI (`herdr`) to herdr-core (`hc`)."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually create the terminals in herdr-core (default is dry-run).",
    )
    parser.add_argument(
        "--workspace",
        help="Filter by Herdr TUI workspace label or workspace_id (e.g. hikmaAI or w1W).",
    )
    parser.add_argument(
        "--agent",
        help="Filter by agent name (e.g. claude, codex, agy, pi).",
    )
    parser.add_argument(
        "--pane",
        help="Filter to a single pane_id (e.g. w1W:p1).",
    )
    parser.add_argument(
        "--include-shells",
        action="store_true",
        help="Also migrate plain shell panes (without a detected agent).",
    )
    parser.add_argument(
        "--include-working",
        action="store_true",
        help="Include panes whose status is currently 'working' (skipped by default to avoid double-running an active turn).",
    )
    parser.add_argument(
        "--close-source",
        action="store_true",
        help="With --apply, close each migrated pane in Herdr TUI after spawning it in hc.",
    )
    args = parser.parse_args()

    ws_data = run_json(["herdr", "workspace", "list"])
    ws_map = {
        w["workspace_id"]: w.get("label") or w["workspace_id"]
        for w in ws_data.get("result", {}).get("workspaces", [])
    }

    pane_data = run_json(["herdr", "pane", "list"])
    panes = pane_data.get("result", {}).get("panes", [])

    try:
        hc_data = run_json(["hc", "ls"])
        used_names = {
            t.get("name") for t in hc_data.get("terminals", []) if t.get("name")
        }
    except Exception:
        used_names = set()

    plan = []
    skipped_working = 0

    for p in panes:
        ws_id = p.get("workspace_id", "")
        ws_label = ws_map.get(ws_id, ws_id)
        agent = p.get("agent")
        status = p.get("agent_status", "unknown")
        pane_id = p.get("pane_id", "")

        if not agent and not args.include_shells:
            continue
        if args.workspace and args.workspace not in (ws_id, ws_label):
            continue
        if args.agent and agent != args.agent:
            continue
        if args.pane and pane_id != args.pane:
            continue
        if status == "working" and not args.include_working:
            skipped_working += 1
            continue

        cwd = p.get("foreground_cwd") or p.get("cwd") or os.path.expanduser("~")
        title = p.get("terminal_title_stripped") or p.get("terminal_title") or ""
        ws_slug = slugify("home" if ws_label == "~" else ws_label, 10)
        role_slug = slugify(agent or "shell", 6)
        title_slug = slugify(title, 14)
        name = unique_name(f"{ws_slug}-{role_slug}-{title_slug}", used_names)

        resume_argv = build_resume_argv(p)
        hc_cmd = ["hc", "run", "--bg", "--keep", "--name", name, "--cwd", cwd]
        if resume_argv:
            hc_cmd.append("--")
            hc_cmd.extend(resume_argv)

        plan.append(
            {
                "pane_id": pane_id,
                "workspace": ws_label,
                "agent": agent or "shell",
                "status": status,
                "name": name,
                "cwd": cwd,
                "hc_cmd": hc_cmd,
            }
        )

    mode = "APPLY" if args.apply else "DRY-RUN"
    print(f"=== migrate-from-tui ({mode}) ===")
    print(f"Matched: {len(plan)} pane(s) | Skipped working: {skipped_working}")
    if not plan:
        return

    for item in plan:
        cmd_str = " ".join(shlex.quote(c) for c in item["hc_cmd"])
        print(
            f"  [{item['workspace']} / {item['pane_id']}] ({item['agent']}, {item['status']}) -> {item['name']}"
        )
        print(f"    $ {cmd_str}")
        if args.apply:
            res = subprocess.run(item["hc_cmd"], capture_output=True, text=True)
            if res.returncode != 0:
                err = res.stderr.strip() or res.stdout.strip()
                print(f"    [ERR] {err}", file=sys.stderr)
                continue
            print("    [OK]  spawned in hc")
            if args.close_source:
                close_res = subprocess.run(
                    ["herdr", "pane", "close", item["pane_id"]],
                    capture_output=True,
                    text=True,
                )
                if close_res.returncode == 0:
                    print(f"    [OK]  closed TUI pane {item['pane_id']}")
                else:
                    print(
                        f"    [WARN] could not close TUI pane {item['pane_id']}: {close_res.stderr.strip()}",
                        file=sys.stderr,
                    )

    if not args.apply:
        print("\nDry-run only. Re-run with --apply (and optionally --workspace <name> or --close-source) to execute.")


if __name__ == "__main__":
    main()
