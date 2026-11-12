"""SplashOS custom tools for the merMAID agent server.

Registers the SplashOS-specific tools with a running merMAID server using
the `mermaidclient` library:

    mermaid tool register mermaid-tools/splashos_tools.py

or directly (the merMAID repo must be importable, e.g.
`PYTHONPATH=~/Documents/GitHub/merMAID-agent python3 splashos_tools.py`).

The script stays alive in the background: it hosts the local callback
server the merMAID server routes tool invocations through.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from client.custom_tools import register_tool, wait
from lib import MermaidClient

ORG = "https://github.com/MVDW-SplashOS"

REPOS: list[tuple[str, list[str]]] = [
    ("BuildScripts", []),
    ("SourceStream", ["--recursive"]),
    ("SplashBuilder", []),
    ("configuration", []),
]

AGENTS_MD = """# SplashOS Build Environment (created by the merMAID splashos tools)

This is a dedicated working environment for building SplashOS. The four
top-level directories are **symlinks** to independent git checkouts; commits
are per-repo and must be made inside the target repository, never here.

## Layout

- `BuildScripts/` — one build script per core package (glibc, gcc, bash,
  coreutils, systemd, linux, grub, ...).
- `SourceStream/` — `python3 run.py`: downloads and repacks upstream package
  sources using `config.yml` and the `configuration/` repo.
- `SplashBuilder/` — `./run.sh`: prepares the build environment, builds the
  core system in a chroot, assembles the final image (ISO by default).
- `configuration/` — `upstream-sources.yml` (URL templates with `{VERSION}`,
  `{VERSION_MAJOR}`, `{VERSION_MINOR}`, `{VERSION_SEPARATE_UNDERSCORE}`,
  `{PACKAGE}` placeholders), `LFS-mapping.json`, and
  `edition-packages/<version>/<edition>.yml` package lists.

## Key conventions

- Versions are pinned in edition files, not in `upstream-sources.yml`.
- Do not bump pinned versions without matching BuildScript updates.
- Editions: `molecule` is the base; `desktop` and `server` build on it.
- Full builds require root and a dedicated build location
  (SplashBuilder `config.yml`, `path_build`) — never run casually.
"""


def _is_git_repo(path: Path) -> bool:
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--git-dir"],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def _run(cmd: list[str], cwd: Path | None = None) -> bool:
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"error: {' '.join(cmd)} failed:\n{result.stderr.strip()}")
        return False
    return True


def _clone_repo(name: str, flags: list[str], target: Path) -> bool:
    if target.exists() and any(target.iterdir()):
        print(f"OK {name} already present at {target}")
        return True
    print(f"-> cloning {name} into {target} ...")
    return _run(["git", "clone", *flags, f"{ORG}/{name}.git", str(target)])


def env_bootstrap(args: dict) -> dict:
    """Create a dedicated SplashOS environment. `args` holds path/org."""
    global ORG
    path = args.get("path", "")
    if args.get("org"):
        ORG = args["org"].rstrip("/")
    org = ORG

    root = (
        Path(path).expanduser().resolve()
        if path
        else (Path.home() / "Documents" / "GitHub" / "splashos_build_env")
    )
    root.mkdir(parents=True, exist_ok=True)
    repos_parent = root.parent

    lines: list[str] = []
    failed: list[str] = []
    for name, flags in REPOS:
        target = repos_parent / name
        if not _clone_repo(name, flags, target):
            failed.append(name)
            continue
        link = root / name
        if link.is_symlink() or link.exists():
            lines.append(f"{name}: already linked at {link}")
            continue
        link.symlink_to(target)
        lines.append(f"{name}: linked {link} -> {target}")

    agents = root / "AGENTS.md"
    if not agents.exists():
        agents.write_text(AGENTS_MD)
        lines.append(f"wrote {agents}")

    report = "\n".join(lines)
    if failed:
        report += f"\nFAILED to clone: {', '.join(failed)}"
    return {"report": report, "environment_root": str(root)}


ENV_BOOTSTRAP_SCHEMA = {
    "type": "function",
    "function": {
        "name": "env_bootstrap",
        "description": (
            "Create a dedicated SplashOS working environment: clone the four "
            "tooling repositories (BuildScripts, SourceStream, SplashBuilder, "
            "configuration) and symlink them into the environment root."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": (
                        "Environment root to create. Empty defaults to "
                        "~/Documents/GitHub/splashos_build_env."
                    ),
                },
                "org": {
                    "type": "string",
                    "description": "GitHub org to clone from (default MVDW-SplashOS).",
                },
            },
        },
    },
}


def main() -> None:
    # ensure the server is up before registering
    client = MermaidClient()
    if not client.is_running():
        if not client.start_server():
            raise SystemExit(
                f"error: merMAID server did not start; check {client._log_path()}"
            )

    register_tool(ENV_BOOTSTRAP_SCHEMA, env_bootstrap, replace=True)
    print("registered: env_bootstrap")
    wait()  # keep the callback server alive


if __name__ == "__main__":
    main()
