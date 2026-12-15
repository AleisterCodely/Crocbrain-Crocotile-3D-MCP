"""Exercise the installed SDK end-to-end with real JSON-RPC pipes."""

import base64
import json
import sys

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import ImageContent
from pydantic import AnyUrl

from crocotile_mcp.server import WRITES


@pytest.mark.parametrize("readonly", [False, True])
def test_real_client(tmp_path, readonly):
    async def talk():
        args = ["-m", "crocotile_mcp", "--workspace", str(tmp_path)]
        if readonly:
            args.append("--read-only")
        async with stdio_client(StdioServerParameters(command=sys.executable, args=args)) as pipes:
            async with ClientSession(*pipes) as session:
                hello = await session.initialize()
                assert hello.serverInfo.name == "crocotile-3d"
                assert "Crocbrain" in hello.instructions
                listed = (await session.list_tools()).tools
                names = {t.name for t in listed}
                assert {"operation_help", "studio_guide", "scene_preview"} <= names
                assert all(t.inputSchema["additionalProperties"] is False for t in listed)
                assert len((await session.list_resources()).resources) == 2
                assert (await session.get_prompt("art_direct", {"brief": "A village"})).messages
                guide = await session.read_resource(AnyUrl("crocotile://studio/guide"))
                assert "scene_edit" in guide.contents[0].text
                sample = await session.read_resource(AnyUrl("crocotile://studio/windmill"))
                assert "ops" in json.loads(sample.contents[0].text)
                help_result = await session.call_tool("operation_help", {"op": "box"})
                assert "center" in help_result.structuredContent["arguments"]["required"]
                failed = await session.call_tool("scene_inspect", {"source": "../no.crocotile"})
                assert failed.isError and str(tmp_path) not in failed.content[0].text
                params = dict(
                    output="pot.crocotile", ops=[dict(op="box", center=[0, 0, 0], size=[2, 2, 2])]
                )
                result = await session.call_tool("scene_create", params)
                if readonly:
                    assert (
                        WRITES.isdisjoint(names) and result.isError and not list(tmp_path.iterdir())
                    )
                    return
                assert not result.isError and WRITES <= names
                assert result.structuredContent == json.loads(result.content[0].text)
                source = result.structuredContent["file"]
                im = await session.call_tool("scene_preview", dict(source=source, size=96))
                assert isinstance(im.content[0], ImageContent)
                assert base64.b64decode(im.content[0].data).startswith(b"\x89PNG")
                assert (await session.call_tool("scene_create", params)).isError
                assert (
                    await session.call_tool("scene_inspect", dict(source=source, extra=True))
                ).isError
                result = await session.call_tool(
                    "asset_export", dict(source=source, output="pot.glb")
                )
                assert not result.isError and (tmp_path / "pot.glb").read_bytes()[:4] == b"glTF"

    anyio.run(talk)
