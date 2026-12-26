#!/usr/bin/env python3
"""Migrate active sessions from legacy Herdr TUI (`herdr`) into herdr-core / herdr-app.

Default mode is --dry-run (read-only preview). Pass --apply to actually spawn
matching spaces/tabs in `herdr-app` (when open) or headless terminals in `hc`.

Use --adopt-hc (--apply) to give tabs in `herdr-app` to live `hc` terminals
that do not currently have a pane (e.g. spawned via `hc run --bg`).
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


def app_is_open():
    res = subprocess.run(["herdr-app", "status"], capture_output=True, text=True)
    return res.returncode == 0


def parse_app_spaces():
    """Return (spaces_by_name, shown_terminals) from `herdr-app ls`."""
    res = subprocess.run(["herdr-app", "ls"], capture_output=True, text=True)
    if res.returncode != 0:
        return {}, set()
    text = res.stdout.strip()
    spaces_by_name = {}
    shown_terminals = set()
    try:
        data = json.loads(text)
        for sp in data.get("spaces", []) if isinstance(data, dict) else data:
            sid = sp.get("id") or sp.get("space_id")
            sname = sp.get("name") or sp.get("title") or ""
            if sid and sname:
                spaces_by_name[sname] = sid
            for tab in sp.get("tabs", []):
                for term in tab.get("terminals", []):
                    t = term.get("terminal")
                    if t:
                        shown_terminals.add(t)
                for pane in tab.get("panes", []):
                    t = pane.get("terminal") or pane.get("terminal_id")
                    if t:
                        shown_terminals.add(t)
                t = tab.get("terminal")
                if t:
                    shown_terminals.add(t)
        return spaces_by_name, shown_terminals
    except json.JSONDecodeError:
        # Fallback parser for human-readable `herdr-app ls` output
        for line in text.splitlines():
            m = re.search(r"\b(s\d+)\b\s+([^\(\n]+)", line)
            if m:
                spaces_by_name[m.group(2).strip()] = m.group(1)
            for tm in re.findall(r"\b(t\d+)\b", line):
                shown_terminals.add(tm)
        return spaces_by_name, shown_terminals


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
    return []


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


def adopt_hc_terminals(apply, machine=None):
    if not app_is_open():
        print("herdr-app is not running on this machine. Run --adopt-hc on the machine where Herdr.app is open.", file=sys.stderr)
        sys.exit(1)
    _, shown = parse_app_spaces()
    hc_data = run_json(["hc", "ls"])
    unshown = []
    for t in hc_data.get("terminals", []):
        if t.get("state") != "live":
            continue
        addr = t.get("address", "")
        if addr in shown:
            continue
        if machine:
            if not addr.startswith(f"{machine}/"):
                continue
        unshown.append(t)
    mode = "APPLY" if apply else "DRY-RUN"
    print(f"=== adopt-hc into herdr-app ({mode}) ===")
    print(f"Live hc terminals without a pane: {len(unshown)}")
    for t in unshown:
        addr = t["address"]
        label = t.get("name") or t.get("agent") or addr
        cmd = ["herdr-app", "do", "terminal.keep", "--terminal", addr, "--place", "tab"]
        print(f"  [{addr}] ({label}) -> new tab")
        print(f"    $ {' '.join(shlex.quote(c) for c in cmd)}")
        if apply:
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0:
                print("    [OK]  adopted as tab in herdr-app")
            else:
                print(f"    [ERR] {res.stderr.strip() or res.stdout.strip()}", file=sys.stderr)
    if not apply and unshown:
        print("\nDry-run only. Re-run with --adopt-hc --apply to open them as tabs in herdr-app.")


def main():
    parser = argparse.ArgumentParser(
        description="Migrate active sessions from Herdr TUI (`herdr`) to herdr-app / herdr-core (`hc`)."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually create the spaces/tabs/terminals (default is dry-run).",
    )
    parser.add_argument(
        "--target",
        choices=["auto", "app", "hc"],
        default="auto",
        help="Where to create sessions: 'app' (herdr-app spaces & tabs), 'hc' (headless herdr-core), or 'auto' (app if open, else hc).",
    )
    parser.add_argument(
        "--adopt-hc",
        action="store_true",
        help="Adopt existing live `hc` terminals that have no pane into tabs in the open `herdr-app` window.",
    )
    parser.add_argument(
        "--machine",
        help="With --adopt-hc, only adopt terminals on this remote `hc` machine (e.g. betelgeuse).",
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
        help="Include panes whose status is currently 'working' (skipped by default).",
    )
    parser.add_argument(
        "--close-source",
        action="store_true",
        help="With --apply, close each migrated pane in Herdr TUI after spawning it.",
    )
    args = parser.parse_args()

    if args.adopt_hc:
        adopt_hc_terminals(args.apply, machine=args.machine)
        return

    target = args.target
    if target == "auto":
        target = "app" if app_is_open() else "hc"
    elif target == "app" and not app_is_open():
        print("herdr-app is not running. Open Herdr.app or pass --target hc.", file=sys.stderr)
        sys.exit(1)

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

    spaces_by_name, _ = parse_app_spaces() if target == "app" else ({}, set())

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
        tab_name = f"{agent or 'shell'}: {title[:24]}" if title else (agent or "shell")

        resume_argv = build_resume_argv(p)
        plan.append(
            {
                "pane_id": pane_id,
                "workspace": ws_label,
                "agent": agent or "shell",
                "status": status,
                "name": name,
                "tab_name": tab_name,
                "cwd": cwd,
                "resume_argv": resume_argv,
            }
        )

    mode = "APPLY" if args.apply else "DRY-RUN"
    print(f"=== migrate-from-tui ({mode}, target={target}) ===")
    print(f"Matched: {len(plan)} pane(s) | Skipped working: {skipped_working}")
    if not plan:
        return

    created_spaces = dict(spaces_by_name)

    for item in plan:
        if target == "app":
            ws_name = "home" if item["workspace"] == "~" else item["workspace"]
            argv_json = json.dumps(item["resume_argv"]) if item["resume_argv"] else None
            if ws_name not in created_spaces:
                cmd = [
                    "herdr-app",
                    "do",
                    "space.new",
                    "--name",
                    ws_name,
                    "--folder",
                    item["cwd"],
                    "--tab",
                    item["tab_name"],
                    "--focus",
                    "false",
                ]
                if argv_json:
                    cmd.extend(["--argv", argv_json])
                is_new_space = True
            else:
                cmd = [
                    "herdr-app",
                    "do",
                    "tab.new",
                    "--space",
                    created_spaces[ws_name],
                    "--name",
                    item["tab_name"],
                    "--folder",
                    item["cwd"],
                    "--focus",
                    "false",
                ]
                if argv_json:
                    cmd.extend(["--argv", argv_json])
                is_new_space = False
        else:
            cmd = [
                "hc",
                "run",
                "--bg",
                "--keep",
                "--name",
                item["name"],
                "--cwd",
                item["cwd"],
            ]
            if item["resume_argv"]:
                cmd.append("--")
                cmd.extend(item["resume_argv"])
            is_new_space = False

        cmd_str = " ".join(shlex.quote(c) for c in cmd)
        print(
            f"  [{item['workspace']} / {item['pane_id']}] ({item['agent']}, {item['status']}) -> {item['tab_name'] if target == 'app' else item['name']}"
        )
        print(f"    $ {cmd_str}")

        if target == "app" and is_new_space and not args.apply:
            created_spaces[ws_name] = f"<new-space:{ws_name}>"

        if args.apply:
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode != 0:
                err = res.stderr.strip() or res.stdout.strip()
                print(f"    [ERR] {err}", file=sys.stderr)
                continue
            print(f"    [OK]  spawned in {target}")
            if target == "app" and is_new_space:
                # Refresh space IDs from herdr-app ls so subsequent tabs join the same space
                refreshed, _ = parse_app_spaces()
                if ws_name in refreshed:
                    created_spaces[ws_name] = refreshed[ws_name]
                else:
                    try:
                        out = json.loads(res.stdout)
                        sid = out.get("space") or out.get("id")
                        if sid:
                            created_spaces[ws_name] = sid
                    except Exception:
                        pass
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
        print(
            "\nDry-run only. Re-run with --apply (and optionally --workspace <name>, --target app|hc, or --close-source) to execute."
        )


if __name__ == "__main__":
    main()
