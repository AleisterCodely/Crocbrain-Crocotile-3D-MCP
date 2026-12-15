"""Exercise the installed server using the config a new MCP host would receive."""

import json
import subprocess
import sys
import tempfile
import tomllib
from importlib.metadata import distribution
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def smoke(work):
    def config(style, *flags):
        args = [
            sys.executable,
            "-I",
            "-m",
            "crocotile_mcp",
            "--workspace",
            str(work),
            "--print-config",
            style,
            *flags,
        ]
        raw = subprocess.check_output(args, cwd=work).decode("utf-8")
        return tomllib.loads(raw) if style == "toml" else json.loads(raw)

    package = distribution("crocotile-mcp")
    commands = {ep.name: ep.value for ep in package.entry_points if ep.group == "console_scripts"}
    assert commands["crocbrain"] == commands["crocotile-mcp"] == "crocotile_mcp.__main__:main"
    entry = config("json", "--max-write-mib", "32")["mcpServers"]["crocotile"]
    assert entry == config("toml", "--max-write-mib", "32")["mcp_servers"]["crocotile"]
    assert (
        dict(entry, type="stdio")
        == config("vscode", "--max-write-mib", "32")["servers"]["crocotile"]
    )
    assert "--read-only" in config("json", "--read-only")["mcpServers"]["crocotile"]["args"]
    async with stdio_client(StdioServerParameters(**entry, cwd=work)) as pipes:
        async with ClientSession(*pipes) as client:
            hello = await client.initialize()
            assert hello.serverInfo.version == package.version

            async def call(name, **args):
                result = await client.call_tool(name, args)
                assert not result.isError, result.content[0].text
                return result.structuredContent

            assert (await call("workspace_list"))["remaining_write_bytes"] == 32 * 1024**2
            assert "scene_create" in (await call("studio_guide"))["guide"]
            source = "Windmill.crocotile"
            await call("scene_example", output=source)
            report = await call("scene_check", source=source)
            assert not report["warnings"] and report["placed_tiles"] == 1055
            await call("asset_export", source=source, output="Windmill.glb", act="Breeze")
            assert (work / "Windmill.glb").read_bytes().startswith(b"glTF")
            print(
                f"Installed {hello.serverInfo.version}, {len((await client.list_tools()).tools)} tools, animated GLB OK"
            )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="Crocotile Studio ") as root:
        anyio.run(smoke, Path(root))
