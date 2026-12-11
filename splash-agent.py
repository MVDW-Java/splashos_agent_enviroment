#!/usr/bin/env python3
"""SplashOS agent — single entry point for the merMAID-driven agent.

Usage:

    ./splash-agent.py "Add a BuildScript for lz4"
    ./splash-agent.py "Fix the expat URL" --dod "curl returns 200 and the parse-check passes"
    ./splash-agent.py --setup            # only (re)register agents + tools
    ./splash-agent.py --status 3         # show task 3
    ./splash-agent.py --list             # list queued/finished tasks
    ./splash-agent.py --stop             # stop the current run
    ./splash-agent.py --continue 3       # re-queue task 3 and wait

What it does on a task run:

1. locates the merMAID repo (sibling of this repo) and imports `lib`;
2. starts the merMAID server in the background if it is not running;
3. (re)registers the SplashOS agent types from `mermaid-agents/` and
   attaches the SplashOS tools as an MCP server (stdio) from
   `mermaid-tools/` — hot-reload friendly, re-attach replaces;
4. queues the task and polls until it completes or fails, streaming live
   model output from the server's /live endpoint;
5. prints the result and exits 0 (completed) or 1 (failed/timeout).
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
MERMAID_REPO = REPO_ROOT.parent / "merMAID-agent"
AGENTS_DIR = REPO_ROOT / "mermaid-agents"
TOOLS_DIR = REPO_ROOT / "mermaid-tools"

if not MERMAID_REPO.is_dir():
    raise SystemExit(
        f"error: merMAID repo not found at {MERMAID_REPO}\n"
        "clone it next to this repo: git clone "
        "https://github.com/MVDW-SplashOS/merMAID-agent.git "
        f"{MERMAID_REPO}"
    )
if str(MERMAID_REPO) not in sys.path:
    sys.path.insert(0, str(MERMAID_REPO))

from lib import MermaidClient, MermaidServerError  # noqa: E402

MCP_SERVER_NAME = "splashos"


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ensure_server(client: MermaidClient) -> None:
    if client.is_running():
        return
    print("-> starting merMAID server ...")
    # lib.start_server() runs the daemon from its own repo root, so no
    # chdir is needed here.
    if not client.start_server():
        raise SystemExit(
            f"error: merMAID server did not start; check {client._log_path()}"
        )


def register_agents(client: MermaidClient) -> int:
    """(Re)register the SplashOS agent types. Returns the count."""
    agents_mod = _load_module(AGENTS_DIR / "splashos_agents.py", "splashos_agents")
    for name, (system_file, task_file, tools) in agents_mod.AGENTS.items():
        client.upsert_agent_type(
            name,
            (AGENTS_DIR / system_file).read_text(),
            task_template=(AGENTS_DIR / task_file).read_text() if task_file else None,
            tools=tools,
            include_root=str(AGENTS_DIR),
        )
        print(f"registered agent type: {name}")
    return len(agents_mod.AGENTS)


def attach_tools(client: MermaidClient) -> None:
    """Attach the SplashOS tools as a stdio MCP server.

    The merMAID daemon spawns mermaid-tools/splashos_tools.py and speaks
    MCP over its stdio; re-attaching replaces a previous instance.
    """
    script = TOOLS_DIR / "splashos_tools.py"
    server = client.attach_mcp_server(
        MCP_SERVER_NAME, script=str(script), script_args=[]
    )
    tools = [t["registry_name"] for t in server["tools"]]
    print(f"attached MCP server {MCP_SERVER_NAME} ({len(tools)} tools)")
    for name in tools:
        print(f"  - {name}")


def watch_task(client: MermaidClient, args: argparse.Namespace, task_id: int) -> int:
    """Poll a task until it finishes, streaming live model output."""
    timeout_seconds = args.timeout * 60 if args.timeout else None
    deadline = time.monotonic() + timeout_seconds if timeout_seconds else None
    last_status = None
    # start printing from the end of the current buffer so output from
    # earlier tasks isn't re-printed
    try:
        live_cursor = client.live_output().get("total", 0)
    except MermaidServerError:
        live_cursor = 0
    while True:
        # stream live model output (tokens) as it arrives
        try:
            live = client.live_output()
            text = live.get("text", "")
            total = live.get("total", 0)
            if total > live_cursor and text:
                # trust the server's total: print only the new tail
                sys.stdout.write(text[-(total - live_cursor) :])
                sys.stdout.flush()
            live_cursor = total
        except MermaidServerError:
            pass  # live output is best-effort
        try:
            task = client.get_task(task_id)
        except MermaidServerError as exc:
            print(f"warning: poll failed ({exc}); retrying ...")
            time.sleep(3)
            continue
        status = task["status"]
        if status != last_status:
            print(f"[{time.strftime('%H:%M:%S')}] task #{task_id}: {status}")
            last_status = status
        if status in ("completed", "failed"):
            print("\n" + "=" * 60)
            print(f"title:       {task['title']}")
            print(f"status:      {status}")
            print(f"finished_at: {task.get('finished_at')}")
            print(f"\nresult:\n{task.get('result') or '(no result recorded)'}")
            return 0 if status == "completed" else 1
        if deadline and time.monotonic() > deadline:
            print(
                f"\n\ntimeout after {args.timeout} minutes; asking the server to "
                f"stop task #{task_id} (status: {status}) ..."
            )
            try:
                client.stop_current_run()
            except MermaidServerError as exc:
                print(f"warning: stop request failed: {exc}")
            # give the server a moment to mark the task failed
            for _ in range(20):
                time.sleep(1)
                try:
                    task = client.get_task(task_id)
                except MermaidServerError:
                    continue
                if task["status"] in ("completed", "failed"):
                    break
            print(f"task #{task_id} final status: {task['status']}")
            print(f"details: ./splash-agent.py --status {task_id}")
            print(f"resume:   ./splash-agent.py --continue {task_id}")
            return 1
        time.sleep(3)


def run_task(client: MermaidClient, args: argparse.Namespace) -> int:
    description = " ".join(args.task).strip()
    if not description:
        print("error: empty task description")
        return 2

    result = client.add_task(
        description,
        title=args.title,
        definition_of_done=args.dod,
        priority=args.priority,
    )
    task_id = result["id"]
    print(f"queued task #{task_id}")
    return watch_task(client, args, task_id)


def show_status(client: MermaidClient, task_id: int) -> int:
    task = client.get_task(task_id)
    for key in (
        "id",
        "title",
        "status",
        "priority",
        "created_at",
        "started_at",
        "finished_at",
    ):
        print(f"{key}: {task.get(key)}")
    print(f"description:\n{task.get('description')}")
    print(f"\ndefinition of done:\n{task.get('definition_of_done')}")
    print(f"\nresult:\n{task.get('result') or '(no result yet)'}")
    return 0 if task["status"] != "failed" else 1


def list_tasks(client: MermaidClient) -> None:
    for task in client.list_tasks():
        print(
            f"#{task['id']:<4} [{task['status']:<9}] p{task['priority']:<4} {task['title']}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="splash-agent.py",
        description="Run a SplashOS task through the merMAID agent server.",
    )
    parser.add_argument("task", nargs="*", help="task description")
    parser.add_argument("--title", help="short task title (default: first line)")
    parser.add_argument(
        "--dod",
        dest="dod",
        help="definition of done (default: generic validation statement)",
    )
    parser.add_argument(
        "--priority",
        type=int,
        default=100,
        help="lower number = picked up first (default 100)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        metavar="MINUTES",
        default=None,
        help="give up waiting after this many minutes (default: wait forever)",
    )
    parser.add_argument(
        "--setup",
        action="store_true",
        help="only start the server and register agents/tools",
    )
    parser.add_argument(
        "--status", type=int, metavar="ID", help="show task ID and exit"
    )
    parser.add_argument(
        "--continue",
        dest="continue_id",
        type=int,
        metavar="ID",
        help="re-queue failed/completed task ID and wait for it; the agent "
        "resumes its previous conversation where it left off",
    )
    parser.add_argument("--list", action="store_true", help="list tasks and exit")
    parser.add_argument(
        "--stop", action="store_true", help="ask the server to stop the current run"
    )
    parser.add_argument(
        "--no-tools",
        action="store_true",
        help="skip MCP tool attachment for this run",
    )
    args = parser.parse_args()

    client = MermaidClient()
    ensure_server(client)

    if args.stop:
        client.stop_current_run()
        print("stop requested")
        return 0
    if args.list:
        list_tasks(client)
        return 0
    if args.continue_id is not None:
        try:
            client.retry_task(args.continue_id)
        except MermaidServerError as exc:
            print(f"error: cannot continue task #{args.continue_id}: {exc}")
            return 1
        print(f"re-queued task #{args.continue_id}; waiting ...")
        return watch_task(client, args, task_id=args.continue_id)
    if args.status is not None:
        return show_status(client, args.status)

    register_agents(client)
    if not args.no_tools:
        attach_tools(client)

    if args.setup:
        print("setup complete")
        return 0

    if not args.task:
        parser.print_usage()
        return 2
    return run_task(client, args)


if __name__ == "__main__":
    sys.exit(main())
