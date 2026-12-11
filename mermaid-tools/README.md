# SplashOS tools for merMAID (MCP server)

SplashOS-specific tools for the [merMAID](https://github.com/MVDW-SplashOS/merMAID-agent)
agent daemon. merMAID itself is generic; everything domain-specific lives
here as an [MCP](https://modelcontextprotocol.io) server (Model Context
Protocol, spec revision 2025-06-18, stdio transport).

## Tools

- **`env_bootstrap`** — creates a dedicated SplashOS working environment:
  clones `BuildScripts`, `SourceStream`, `SplashBuilder` and `configuration`,
  symlinks them into the environment root, and writes an `AGENTS.md`.

## Usage

Attach the tools to a running merMAID server — merMAID spawns this script
as a subprocess and speaks MCP over its stdio:

```bash
mermaid start
mermaid mcp attach splashos \
    --script ~/Documents/GitHub/splashos_agent_enviroment/mermaid-tools/splashos_tools.py
```

Re-running the command replaces the previous instance. `./splash-agent.py`
does this automatically on every run (`--setup` or a task).

## Writing your own

Copy `splashos_tools.py` as a template: build an `McpServer` from
`lib.mcp_server` (in the merMAID repo), decorate handlers with
`@SERVER.tool(name, description, input_schema)`, and call `SERVER.serve()`.
The script bootstraps `sys.path` to the sibling merMAID repo itself, so it
runs anywhere without a virtualenv. Since it is a plain MCP server, it also
works under any other MCP host.
