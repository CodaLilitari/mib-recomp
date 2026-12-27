#!/usr/bin/env python3
"""Exercise the real stdio service with an installed edition and the optional MCP SDK."""

import argparse
import asyncio
import base64
from datetime import timedelta
import json
from pathlib import Path
import sys

from campaign import BASELINE, EDITIONS, FINISH, observation_digest, read_route


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


async def test(options, scripted):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    parts, sha = read_route()
    args = ["-B", str(Path(__file__).resolve().with_name("campaign.py")), "--mcp",
            "--host", options.host, "--game-dir", options.game_dir, "--cd-dir", options.cd_dir,
            "--edition", options.edition]
    if not scripted:
        args.append("--frames")
    server = StdioServerParameters(command=sys.executable, args=args)
    async with stdio_client(server) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(minutes=4)) as client:
            await client.initialize()
            tools = {t.name for t in (await client.list_tools()).tools}
            expected = {"mib_start", "mib_observe", "mib_advance", "mib_click",
                        "mib_route_info", "mib_replay_next", "mib_report"}
            if not scripted:
                expected.add("mib_frame")
            require(tools == expected, "unexpected MCP surface")

            async def call(name, fail=False, **arguments):
                result = await client.call_tool("mib_" + name, arguments)
                require(bool(result.isError) == fail, f"unexpected result from mib_{name}")
                if not fail:
                    return json.loads(result.content[0].text)

            info = await call("route_info")
            require(info["route_sha256"] == sha and len(info["parts"]) == len(parts),
                    "server read another route")
            await call("report", fail=True)
            await call("observe", fail=True)
            if scripted:
                last = None
                limit = len(parts) if options.full else min(2, len(parts))
                for part in parts[:limit]:
                    result = await call("replay_next")
                    require(result["part"] == part["id"] and result["loaded"] == last,
                            "replay order or save lineage changed")
                    require((result["saved"] is None) == (part["id"] == FINISH),
                            "unexpected final save state")
                    last = result["saved"]
                    print(f'PASS {part["id"]}', file=sys.stderr, flush=True)
                await call("start", fail=True)
                await call("click", fail=True, x=0, y=0)
                summary = await call("report")
                require("parts" not in summary and summary["completed"] == limit
                        and summary["last"] == parts[limit-1]["id"]
                        and summary["checks"] == sum(len(p["checks"]) for p in parts[:limit]),
                        "wrong compact progress report")
                report = await call("report", full=True)
                require(len(report["parts"]) == limit and report["build"] == options.edition
                        and report["route_sha256"] == sha
                        and report["all_parts"] == report["campaign_finished"] == (limit == len(parts))
                        and sum(p["ticks"] for p in report["parts"]) == report["updates"],
                        "incomplete MCP report")
                if options.full:
                    expected = json.loads(BASELINE.read_bytes())["editions"][options.edition]
                    plain = dict(report, parts=[{k: v for k, v in row.items() if k != "counters"}
                                                for row in report["parts"]])
                    require(observation_digest(plain) == expected["report_sha256"],
                            "complete MCP observations differ from the pinned route")
                return report

            title = await call("start")
            require(title["build"] == options.edition and title["mode"] == 2
                    and title["tick"] == 0, "expected a fresh title screen")
            await call("advance", fail=True, ticks=601, keys=[])
            for ticks in (True, 1.5, "2"):
                await call("advance", fail=True, ticks=ticks, keys=[])
            await call("advance", fail=True, ticks=1, keys=[], x=1, y=1, down=1)
            await call("click", fail=True, x=True, y=1)
            await call("advance", fail=True, ticks=1, keys=["d"])
            await call("advance", fail=True, ticks=1, keys=["up", "up"])
            await call("click", fail=True, x=640, y=5)
            require(await call("observe") == title, "invalid input advanced the simulation")
            await call("advance", ticks=12, keys=[])
            await call("click", x=200, y=82)
            state = await call("advance", ticks=21, keys=[])
            require(state["shot"] == 1091 and state["tick"] == 40, "failed to enter New Game")
            frame = await client.call_tool("mib_frame", {})
            require(not frame.isError and frame.content[0].mimeType == "image/png"
                    and base64.b64decode(frame.content[0].data).startswith(b"\x89PNG\r\n\x1a\n"),
                    "missing private frame")
            require(await call("observe") == state, "frame read advanced the simulation")
            await call("replay_next", fail=True)
            require((await call("start"))["tick"] == 0, "manual restart failed")
            print("PASS manual controls, input rejection and opt-in image", file=sys.stderr)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--game-dir", required=True)
    parser.add_argument("--cd-dir", required=True)
    parser.add_argument("--edition", required=True, choices=EDITIONS)
    parser.add_argument("--full", action="store_true", help="play all parts after the manual test")
    options = parser.parse_args()
    await test(options, scripted=False)
    report = await test(options, scripted=True)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
