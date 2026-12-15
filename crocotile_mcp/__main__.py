import argparse
import json
import sys
from pathlib import Path

import anyio
from PIL import Image

from .native import png
from .server import MAX_LINE, dispatch, serve
from .workspace import DEFAULT_WRITE_MIB, Problem, Workspace, decode, encode, require


def main():
    parser = argparse.ArgumentParser(
        description="Crocbrain serves Crocotile 3D tools over MCP stdio"
    )
    parser.add_argument(
        "--workspace", required=True, type=Path, help="Existing dedicated asset directory"
    )
    parser.add_argument(
        "--read-only", action="store_true", help="Only inspection, guide and preview tools"
    )
    parser.add_argument(
        "--max-write-mib",
        type=int,
        default=DEFAULT_WRITE_MIB,
        help="Total publication budget per process in MiB (default %(default)s)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--call", metavar="TOOL", help="Run one tool with JSON from stdin instead of serving MCP"
    )
    mode.add_argument(
        "--print-config",
        choices=["json", "toml", "vscode"],
        help="Print a local MCP client snippet for this installation without modifying config",
    )
    args = parser.parse_args()
    try:
        w = Workspace(args.workspace, args.read_only, args.max_write_mib)
        if args.print_config:
            args_list = ["-I", "-m", "crocotile_mcp", "--workspace", str(w.root)]
            if w.read_only:
                args_list.append("--read-only")
            elif args.max_write_mib != DEFAULT_WRITE_MIB:
                args_list.extend(["--max-write-mib", str(args.max_write_mib)])
            if args.print_config == "toml":
                text = (
                    "[mcp_servers.crocotile]\ncommand = "
                    + json.dumps(sys.executable, ensure_ascii=False)
                    + "\nargs = "
                    + json.dumps(args_list, ensure_ascii=False)
                    + "\n"
                )
                sys.stdout.buffer.write(text.encode("utf-8"))
            else:
                config = dict(command=sys.executable, args=args_list)
                vscode = args.print_config == "vscode"
                if vscode:
                    config["type"] = "stdio"
                print(
                    json.dumps(
                        {"servers" if vscode else "mcpServers": {"crocotile": config}}, indent=2
                    )
                )
        elif args.call:
            raw = sys.stdin.buffer.read(MAX_LINE + 1)
            require(len(raw) <= MAX_LINE, "Request exceeds 1 MiB")
            value = dispatch(w, args.call, decode(raw.strip() or b"{}"))
            sys.stdout.buffer.write(
                png(value) if isinstance(value, Image.Image) else encode(value) + b"\n"
            )
        else:
            anyio.run(serve, w)
    except (OSError, Problem) as exc:
        parser.error(str(exc) if isinstance(exc, Problem) else "Cannot access workspace")


if __name__ == "__main__":
    main()
