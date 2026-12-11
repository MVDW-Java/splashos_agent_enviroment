# AGENTS.md — SplashOS Agent Environment

This repository is **not a normal source tree**. It is an isolated working
environment that gives coding agents access to the individual SplashOS
repositories through symlinks. Read this file before making changes.

## How the environment works

- The four top-level directories — `BuildScripts`, `SourceStream`,
  `SplashBuilder` and `configuration` — are **symlinks** to independent git
  checkouts in `~/Documents/GitHub/` (e.g.
  `BuildScripts -> ~/Documents/GitHub/BuildScripts`).
- Each symlinked directory is its **own git repository** with its own history
  and remotes. This repo (`splashos_agent_enviroment`) only tracks
  `README.md`, `AGENTS.md` and `.gitattributes`.
- Consequence for agents: **commits and branches are per-repo.** A change made
  through `BuildScripts/...` must be committed inside
  `~/Documents/GitHub/BuildScripts`, not in this repo. Never `git add` the
  symlinks here.
- The symlinks are the mechanism that keeps agents sandboxed to exactly the
  repos they need; do not replace them with copies or move them.
- After a fresh clone, bootstrap the environment with the setup scripts:
  - `./setup-git.sh` — for each repo: `git clone`s it into `../<repo>` when
    missing, otherwise `git pull --ff-only` (SourceStream is cloned with
    `--recursive` for its submodules). Repos default to the
    `MVDW-SplashOS` GitHub org; pass `name` or `name=url` to override.
  - `./setup-symlinks.sh` — links `./<name> -> ../<name>` when that directory
    exists next to this repo, and otherwise prompts for the location. It
    never overwrites an existing symlink.
  Typical order: `setup-git.sh` first, then `setup-symlinks.sh`.

## The workspace folder

`workspace/` is the agent's scratch area — a place to do its thing without
touching the tracked repositories:

- downloads, build logs, test artifacts, experiments, scratch scripts,
  drafts and working notes go here;
- nothing in `workspace/` is committed (it is gitignored) and it may be
  wiped at any time — never store anything there that must survive;
- subdirectories named after the task at hand keep parallel runs apart,
  e.g. `workspace/lfs-upgrade/`;
- permanent changes still belong in the proper repository (via the
  symlinks); `workspace/` is only for intermediates.

## The toolchain and how the pieces fit

```
SourceStream  ──uses──▶  configuration/  ◀──uses──  SplashBuilder
     │                        │                         │
     ▼                        ▼                         ▼
 downloads & repacks     upstream-sources.yml,     builds the core system
 core package sources    LFS-mapping.json,         in a chroot and assembles
 (using BuildScripts)    edition-packages/         the final image
```

1. **SourceStream** (`python3 run.py`) downloads and repacks upstream package
   sources. It reads `SourceStream/config.yml` to decide which **edition** and
   **version** of the configuration to use, and fetches the matching files
   from `configuration/`.
2. **configuration** supplies the shared, versioned configuration:
   - `upstream-sources.yml` — download URL template per package.
   - `LFS-mapping.json` — maps Linux From Scratch book package names
     (Title Case, e.g. `Util-linux`) to the lowercase keys used everywhere
     else (e.g. `util_linux`).
   - `edition-packages/<version>/<edition>.yml` — per-edition package lists
     (pinned versions) plus the full build task list.
3. **BuildScripts** contains one build script per core package (glibc, gcc,
   bash, coreutils, systemd, linux, grub, …). SourceStream/SplashBuilder
   invoke these; they are written against the package versions pinned in the
   edition files.
4. **SplashBuilder** (`./run.sh`) prepares the build environment, builds the
   core system inside a chroot and assembles the final distribution (ISO by
   default).

## Key conventions and gotchas

- **Versions are not pinned in `upstream-sources.yml`.** URLs are templates
  with placeholders substituted at runtime:
  - `{VERSION}`, `{VERSION_MAJOR}`, `{VERSION_MINOR}`, `{VERSION_REVISION}`,
    `{VERSION_BUILD}`
  - `{VERSION_SEPARATE_UNDERSCORE}` (e.g. `2.8.3` → `2_8_3`, used by expat)
  - `{PACKAGE}` (used by expect)
  - These are the **only** placeholders `SourceStream/SourceStream/file/download.py`
    substitutes. Anything else passes through literally into the download
    URL (a `{VERSION_YEAR}` placeholder was once shipped and silently
    produced a broken URL). sqlite.org moves its autoconf tarball into a
    per-year directory, so `upstream-sources.yml` hardcodes the year —
    every future sqlite version bump must also bump that literal year.
  - `subdir: true` means "extract into the standard `<name>-<VERSION>` dir";
    otherwise it is an explicit subdir template or `false`.
- **`LFS-mapping.json` keys must match the LFS book exactly** as printed in
  the book HTML (`span.term` entries: `Lz4`, `Sqlite`, `Pcre2`,
  `mpdecimal`, `Util-linux`, ...). SourceStream's upstream-upgrade check
  does exact string matching against scraped book names, so the book's
  capitalisation quirks are load-bearing.
- **The LFS baseline is split (and mid-upgrade)**: as of the 12 Nov 2026
  agent run, `molecule.yml` is bumped to the LFS 13.1-systemd package list
  (uncommitted), while `BuildScripts/` still only contains 12.1-era script
  directories (systemd 255, glibc 2.39, GCC 13.2, kernel 6.7.4). Every
  bumped package needs a `BuildScripts/<pkg>/<newver>/` directory; OpenSSL
  4.x / GCC 16 / systemd 261 are breaking major bumps; Python ≥3.13 needs
  `mpdecimal` (BuildScript still missing).
- Packages may exist in `upstream-sources.yml` without being in an edition
  file (e.g. `lz4`, `mpdecimal`, `pcre2`, `sqlite`, `sysklogd`, SplashOS
  extras like `yq` and `zed`). That is intentional; they have no build tasks.
- `SourceStream/config.yml`:
  - `update-sources: true` re-downloads `upstream-sources.yml` from the
    official source; a `.lock-sources` file in the SourceStream root disables
    this and freezes updates.
  - `update-edition: false` — edition files are not auto-updated.
  - `edition: custom` downloads nothing; the edition file must be created
    manually.
- `SplashBuilder/config.yml` controls the build: release metadata
  (`release_name/version/codename/cycle`), build location
  (`path_type: directory|partition`, `path_build`), output
  (`output_filetype: iso|vmdk|vdi|qcow2`), and `build_edition`
  (`molecule` = minimal base/IoT, `desktop` = GNOME for end users).
- Editions: `molecule` is the base for all other editions; `desktop` and
  `server` build on top of it.

## Fetching LFS book pages

Version bumps and BuildScript updates must follow the actual book. Facts
that cost a previous agent run ~20 tool calls to learn:

- Base URL: `https://www.linuxfromscratch.org/lfs/view/13.1-systemd/`.
  Chapter indexes are `chapter05.html`, `chapter06.html`, ... — NOT
  `chapter05/chapter05.html`.
- Known URL traps in the 13.1-systemd book:
  - libstdc++ (from GCC): `chapter05/gcc-libstdc++.html`
  - final kernel build: `chapter10/kernel.html` (not chapter08)
  - there is no `chapter05/binutils-pass2.html` — binutils has pass 1 only
- Cache fetched pages under `workspace/<task>/book/` and reuse them; never
  re-fetch a page already cached within the same task.
- Fetched pages are ~1500 lines of HTML and can time out in `read_file`.
  Strip tags to text once, then read via bash (`grep`, `sed`).
- The merMAID `book_fetch` tool does all of the above (fetch, cache,
  tag-strip) in one call — prefer it.

## Delegating to sub-agents

- Sub-agent shells do not reliably start in this directory. Always include
  the **absolute path of this environment root** in the `launch_agent`
  context, and require the sub-agent to confirm its cwd (`ls` should show
  the four repo symlinks) before writing anything.
- Beware stale test-fixture directories under `/tmp` (e.g.
  `env_should_not_run`) that contain the same repo names as symlinks. A
  sub-agent that finds one of those writes into a dead copy and its work
  is silently lost. Verify with `git -C <repo> log --oneline -1` matching
  the HEAD you expect.

## Validation

- YAML/JSON config changes: parse-check with
  `python3 -c "import yaml; yaml.safe_load(open('<file>'))"` (or `json.load`).
  **PyYAML is not installed system-wide on this machine** and `pip install`
  is blocked. Working recipe (verified in the 12 Nov 2026 run):
  `mkdir -p /tmp/pyyaml_tmp && cd /tmp/pyyaml_tmp && apt-get download python3-yaml && dpkg-deb -x python3-yaml_*.deb extracted`,
  then run python with
  `PYTHONPATH=/tmp/pyyaml_tmp/extracted/usr/lib/python3/dist-packages`.
  JSON files need no extra dependencies (`json.load`).
- URL changes: verify with
  `curl -s -o /dev/null -w "%{http_code}" -L "<url>"` (expect 200). Resolve
  URL templates exactly the way SourceStream does (see the placeholder list
  above) before checking.
- Full builds require root and a dedicated partition/directory
  (`path_build`, default `/mnt/splashos`) — do not run casually.
