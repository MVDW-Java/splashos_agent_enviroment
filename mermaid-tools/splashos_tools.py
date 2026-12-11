#!/usr/bin/env python3
"""SplashOS tools as an MCP server for the merMAID agent daemon.

This is a standard MCP server (Model Context Protocol, spec revision
2025-06-18, stdio transport). merMAID spawns it as a subprocess and
speaks MCP over stdin/stdout; no callback server or long-running
registration process is needed.

Attach it to a running merMAID server:

    mermaid mcp attach splashos \
        --script ~/Documents/GitHub/splashos_agent_enviroment/mermaid-tools/splashos_tools.py

or run it under any other MCP host — it is a plain MCP server.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# Locate the merMAID repo (sibling of this repo) so `lib` is importable.
_MERMAID_REPO = Path(__file__).resolve().parents[2] / "merMAID-agent"
if str(_MERMAID_REPO) not in sys.path:
    sys.path.insert(0, str(_MERMAID_REPO))

from lib.mcp_server import McpServer  # noqa: E402

ORG = "https://github.com/MVDW-SplashOS"

REPOS: list[tuple[str, list[str]]] = [
    ("BuildScripts", []),
    ("SourceStream", ["--recursive"]),
    ("SplashBuilder", []),
    ("configuration", []),
]

SERVER = McpServer(
    "splashos-tools",
    "0.4.0",
    instructions=(
        "SplashOS build-environment tools. env_bootstrap creates a "
        "dedicated SplashOS working environment (clones + symlinks); "
        "point agents at the environment root it returns. "
        "env_where reports the current environment root and per-repo git "
        "state — call it first whenever the working directory is unclear. "
        "book_fetch downloads an LFS book page (or any URL), caches the "
        "HTML and returns it as plain text. yaml_check parse-validates "
        "YAML/JSON config files."
    ),
)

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

## The workspace folder

`workspace/` is the agent's scratch area — downloads, build logs, test
artifacts, experiments, scratch scripts. Nothing here is committed and it
may be wiped at any time. Permanent changes belong in the proper
repository (via the symlinks); `workspace/` is only for intermediates.

## Key conventions

- Versions are pinned in edition files, not in `upstream-sources.yml`.
- Do not bump pinned versions without matching BuildScript updates.
- Editions: `molecule` is the base; `desktop` and `server` build on it.
- Full builds require root and a dedicated build location
  (SplashBuilder `config.yml`, `path_build`) — never run casually.

## Working notes for agents

- Your shell may not start in this directory. Verify with `ls` (you should
  see the four repo symlinks + AGENTS.md) or call the `env_where` tool —
  do not hunt with `find /`. Never write into stale test fixtures under
  `/tmp` (e.g. `env_should_not_run`); edits there are lost.
- `upstream-sources.yml` URL templates support ONLY `{VERSION}`,
  `{VERSION_MAJOR}`, `{VERSION_MINOR}`, `{VERSION_REVISION}`,
  `{VERSION_BUILD}`, `{VERSION_SEPARATE_UNDERSCORE}` and `{PACKAGE}`.
  Anything else passes through literally (sqlite.org hardcodes its year).
- `LFS-mapping.json` keys must match the LFS book package names exactly as
  printed in the book (`Lz4`, `Sqlite`, `Pcre2`, `mpdecimal`, ...).
- PyYAML is not installed system-wide; use the `yaml_check` tool (it knows
  the fallback recipe). JSON parses with stdlib `json`.
- Fetch LFS book pages with the `book_fetch` tool: it caches pages under
  `workspace/lfs-upgrade/book/` and returns tag-stripped plain text. Big
  HTML files can time out in `read_file` — read the cached text instead.
- When delegating subtasks with `launch_agent`, always include the absolute
  path of this environment root in the context.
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
        print(f"error: {' '.join(cmd)} failed:\n{result.stderr.strip()}", file=sys.stderr)
        return False
    return True


def _clone_repo(name: str, flags: list[str], target: Path) -> bool:
    if target.exists() and any(target.iterdir()):
        print(f"OK {name} already present at {target}", file=sys.stderr)
        return True
    print(f"-> cloning {name} into {target} ...", file=sys.stderr)
    return _run(["git", "clone", *flags, f"{ORG}/{name}.git", str(target)])


_ENV_ROOT = Path(__file__).resolve().parents[1]
REPO_NAMES = ["BuildScripts", "SourceStream", "SplashBuilder", "configuration"]


@SERVER.tool(
    "env_where",
    (
        "Report the SplashOS agent environment root, the real location of "
        "each repo symlink, and per-repo git state. Agent shells do not "
        "always start inside the environment root — call this FIRST when "
        "the cwd looks wrong, instead of hunting with `find /`."
    ),
    {
        "type": "object",
        "properties": {},
    },
)
def env_where(args: dict) -> dict:
    """Locate the environment root and each repo's git state."""
    repos: dict[str, dict] = {}
    for name in REPO_NAMES:
        link = _ENV_ROOT / name
        entry: dict = {"present": link.exists()}
        if link.exists():
            target = link.resolve()
            entry["repo_path"] = str(target)
            git = subprocess.run(
                ["git", "-C", str(target), "log", "--oneline", "-1"],
                capture_output=True, text=True,
            )
            if git.returncode == 0:
                entry["head"] = git.stdout.strip()
                status = subprocess.run(
                    ["git", "-C", str(target), "status", "--porcelain"],
                    capture_output=True, text=True,
                )
                dirty = [line for line in status.stdout.splitlines() if line.strip()]
                entry["dirty_files"] = len(dirty)
        repos[name] = entry
    return {
        "environment_root": str(_ENV_ROOT),
        "repos": repos,
        "note": (
            "Work only inside environment_root. Stale test-fixture "
            "directories under /tmp (e.g. env_should_not_run) are NOT "
            "part of this environment — edits there are silently lost."
        ),
    }


# LFS 13.1-systemd book pages, keyed by the short names agents use.
# Includes the traps discovered during the Nov 2026 upgrade run.
BOOK_BASE = "https://www.linuxfromscratch.org/lfs/view/13.1-systemd/"
BOOK_PAGES = {
    "index": "index.html",
    "packages": "chapter03/packages.html",
    "ch05-binutils-pass1": "chapter05/binutils-pass1.html",
    "ch05-gcc-pass1": "chapter05/gcc-pass1.html",
    # libstdc++ from GCC lives in chapter05 with a '+'-containing name,
    # NOT chapter06/libstdc++.html
    "ch05-gcc-libstdcpp": "chapter05/gcc-libstdc++.html",
    "ch05-glibc": "chapter05/glibc.html",
    "ch05-linux-headers": "chapter05/linux-headers.html",
    "ch08-binutils": "chapter08/binutils.html",
    "ch08-gcc": "chapter08/gcc.html",
    "ch08-glibc": "chapter08/glibc.html",
    "ch08-systemd": "chapter08/systemd.html",
    "ch08-openssl": "chapter08/openssl.html",
    "ch08-python": "chapter08/python.html",
    "ch08-gettext": "chapter08/gettext.html",
    # final kernel build is chapter10, not chapter08
    "ch10-kernel": "chapter10/kernel.html",
}


def _strip_html(raw: str) -> str:
    import html as _html
    import re as _re

    raw = _re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", raw)
    raw = _re.sub(r"(?s)<[^>]+>", " ", raw)
    raw = _html.unescape(raw)
    raw = _re.sub(r"[ \t]+", " ", raw)
    raw = _re.sub(r"\n\s*\n+", "\n\n", raw)
    return raw.strip()


@SERVER.tool(
    "book_fetch",
    (
        "Fetch an LFS book page (or any URL) and return it as plain text. "
        "HTML is cached under workspace/lfs-upgrade/book/ so the same page "
        "is never downloaded twice. Pass either a full URL, a path "
        "relative to the book base, or a short key from the known-pages "
        "list (ch05-glibc, ch08-gcc, ch10-kernel, packages, ...). Chapter "
        "indexes are chapter0N.html, NOT chapter0N/chapter0N.html; there "
        "is no binutils-pass2 page in the 13.1-systemd book. Use this "
        "instead of hand-rolling curl + regex HTML stripping."
    ),
    {
        "type": "object",
        "properties": {
            "page": {
                "type": "string",
                "description": (
                    "Known-page key (e.g. 'ch08-glibc'), a path relative "
                    "to the book base, or a full https:// URL."
                ),
            },
            "name": {
                "type": "string",
                "description": (
                    "Cache filename without extension. Defaults to a "
                    "slugged form of the page key/path."
                ),
            },
            "refresh": {
                "type": "boolean",
                "description": "Re-download even if already cached.",
            },
            "max_chars": {
                "type": "integer",
                "description": "Truncate the returned text to this many characters (default 20000).",
            },
        },
    },
)
def book_fetch(args: dict) -> dict:
    """Fetch and cache a book page, returning plain text."""
    import urllib.request

    page = str(args.get("page", "")).strip()
    if not page:
        raise ValueError("page is required")

    if page.startswith(("http://", "https://")):
        url = page
        slug = page.rsplit("/", 1)[-1] or "page"
    elif page in BOOK_PAGES:
        url = BOOK_BASE + BOOK_PAGES[page]
        slug = page
    else:
        url = BOOK_BASE + page.lstrip("/")
        slug = page.rstrip("/").rsplit("/", 1)[-1]

    name = str(args.get("name", "")).strip() or slug
    name = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in name)

    cache_dir = _ENV_ROOT / "workspace" / "lfs-upgrade" / "book"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{name}.html"

    if cache_file.exists() and not args.get("refresh"):
        raw = cache_file.read_text(encoding="utf-8", errors="replace")
        source = "cache"
    else:
        request = urllib.request.Request(url, headers={"User-Agent": "splashos-agent/0.4"})
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read().decode("utf-8", errors="replace")
        cache_file.write_text(raw, encoding="utf-8")
        source = "downloaded"

    text = _strip_html(raw)
    max_chars = int(args.get("max_chars", 20000))
    truncated = len(text) > max_chars
    return {
        "url": url,
        "cached_path": str(cache_file),
        "source": source,
        "truncated": truncated,
        "text": text[:max_chars],
    }


YAML_RECIPE = (
    "PyYAML is not installed system-wide on this machine and pip is "
    "blocked. Working recipe:\n"
    "  mkdir -p /tmp/pyyaml_tmp && cd /tmp/pyyaml_tmp \\\n"
    "    && apt-get download python3-yaml \\\n"
    "    && dpkg-deb -x python3-yaml_*.deb extracted\n"
    "then run python with:\n"
    "  PYTHONPATH=/tmp/pyyaml_tmp/extracted/usr/lib/python3/dist-packages\n"
    "JSON files parse with the stdlib json module — no extra deps."
)


@SERVER.tool(
    "yaml_check",
    (
        "Parse-validate YAML and JSON config files (molecule.yml, "
        "upstream-sources.yml, LFS-mapping.json, ...). Falls back to "
        "instructions for installing PyYAML if the module is missing, "
        "instead of leaving the agent to rediscover the recipe."
    ),
    {
        "type": "object",
        "properties": {
            "paths": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Files to validate, relative to the environment root "
                    "or absolute."
                ),
            },
        },
        "required": ["paths"],
    },
)
def yaml_check(args: dict) -> dict:
    """Parse-check the given YAML/JSON files."""
    paths = args.get("paths") or []
    try:
        import yaml  # noqa: F401
        have_yaml = True
    except ImportError:
        have_yaml = False

    results: dict[str, str] = {}
    for raw_path in paths:
        path = Path(raw_path)
        if not path.is_absolute():
            path = _ENV_ROOT / path
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            results[str(path)] = f"READ ERROR: {exc}"
            continue
        if path.suffix == ".json":
            import json
            json.loads(text)
            results[str(path)] = "OK (json)"
        elif have_yaml:
            import yaml
            yaml.safe_load(text)
            results[str(path)] = "OK (yaml)"
        else:
            results[str(path)] = "SKIPPED: no PyYAML"

    out: dict = {"results": results}
    if not have_yaml:
        out["yaml_missing_hint"] = YAML_RECIPE
    return out


@SERVER.tool(
    "env_bootstrap",
    (
        "Create a dedicated SplashOS working environment: clone the four "
        "tooling repositories (BuildScripts, SourceStream, SplashBuilder, "
        "configuration) and symlink them into the environment root."
    ),
    {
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
)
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

    workspace = root / "workspace"
    if not workspace.exists():
        workspace.mkdir(parents=True)
        lines.append(f"created {workspace}")

    report = "\n".join(lines)
    if failed:
        report += f"\nFAILED to clone: {', '.join(failed)}"
    return {"report": report, "environment_root": str(root)}


if __name__ == "__main__":
    SERVER.serve()
