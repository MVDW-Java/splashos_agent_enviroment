"""SplashOS agent types for the merMAID agent server.

Registers the SplashOS-specific agent types (system prompts, task templates,
tool allow-lists) with a running merMAID server:

    mermaid agent register mermaid-agents/splashos_agents.py

or directly (the merMAID repo is located automatically next to this
repo, i.e. `../merMAID-agent`).

Unlike tools (which are MCP servers), agent types don't need a running
process — registration is fire-and-forget, so the script exits after
registering.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Locate the merMAID repo (sibling of this repo) so `lib` is importable.
_MERMAID_REPO = Path(__file__).resolve().parents[2] / "merMAID-agent"
if str(_MERMAID_REPO) not in sys.path:
    sys.path.insert(0, str(_MERMAID_REPO))

from lib import MermaidClient  # noqa: E402

ROOT = Path(__file__).resolve().parent

# agent type -> (system prompt file, task template file or None, tools)
# tools: None = all tools; a list restricts the type to those tool names.
AGENTS: dict[str, tuple[str, str | None, list[str] | None]] = {
    "planner": (
        "system/planner.md",
        "tasks/planner.md",
        ["list_directory", "read_file", "launch_agent", "done"],
    ),
    "developer": (
        "system/developer.md",
        "tasks/planner.md",
        [
            "list_directory",
            "create_directory",
            "read_file",
            "write_file",
            "bash",
            "env_where",
            "book_fetch",
            "yaml_check",
            "launch_agent",
            "done",
        ],
    ),
    "tester": (
        "system/tester.md",
        "tasks/planner.md",
        ["list_directory", "read_file", "write_file", "bash", "env_where", "yaml_check", "done"],
    ),
    "reviewer": (
        "system/reviewer.md",
        "tasks/planner.md",
        ["list_directory", "read_file", "done"],
    ),
    "safety": (
        "system/safety.md",
        "tasks/safety.md",
        ["bash_approve_deny"],
    ),
}


def main() -> None:
    client = MermaidClient()
    if not client.is_running():
        if not client.start_server():
            raise SystemExit(
                f"error: merMAID server did not start; check {client._log_path()}"
            )

    for name, (system_file, task_file, tools) in AGENTS.items():
        client.upsert_agent_type(
            name,
            (ROOT / system_file).read_text(),
            task_template=(ROOT / task_file).read_text() if task_file else None,
            tools=tools,
            include_root=str(ROOT),
        )
        print(f"registered agent type: {name}")

    print(f"done — {len(AGENTS)} agent types registered from {ROOT}")


if __name__ == "__main__":
    main()
