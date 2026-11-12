# SplashOS custom tools for merMAID

SplashOS-specific tools for the [merMAID](https://github.com/MVDW-SplashOS/merMAID-agent)
agent server. merMAID itself is generic; everything domain-specific lives
here as a plain Python tool script.

## Tools

- **`env_bootstrap`** — creates a dedicated SplashOS working environment:
  clones `BuildScripts`, `SourceStream`, `SplashBuilder` and `configuration`,
  symlinks them into the environment root, and writes an `AGENTS.md`.

## Usage

Start the merMAID server, then register the tools:

```bash
mermaid start
mermaid tool register ~/Documents/GitHub/splashos_agent_enviroment/mermaid-tools/splashos_tools.py
```

The script runs in the background and hosts the local callback server the
merMAID server routes tool calls through. Re-running the command replaces
the previous instance.

## Writing your own

Copy `splashos_tools.py` as a template: define an OpenAI-style function
schema, a handler function receiving the tool arguments dict, and call
`register_tool(schema, handler, agents=[...])`. The script uses the
`mermaidclient` library (from the merMAID repo) to ensure the server is
running, and `mermaid.custom_tools` to host the callback server. See the
merMAID README ("Custom tools" and "Python library") for details.

Note: the merMAID repo must be importable — run via
`mermaid tool register` (which runs it from the merMAID environment) or set
`PYTHONPATH=~/Documents/GitHub/merMAID-agent` when running the script
directly.
