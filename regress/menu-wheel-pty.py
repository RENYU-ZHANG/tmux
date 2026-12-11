#!/usr/bin/env python3
"""Check discrete wheel ticks on a private tmux menu with real terminal input."""
import argparse
import re

from agent_sessions.screen_capture import PrivateServer

parser = argparse.ArgumentParser()
parser.add_argument("binary")
parser.add_argument("--term", default="xterm-256color")
args = parser.parse_args()
with PrivateServer(tmux=args.binary, environment={"TERM": args.term}) as server:
    server.new_session("menu", "exec cat", width=50, height=14)
    server.run("set", "-g", "mouse", "on")
    items = []
    for i in range(32):
        items.extend([("-" if i == 2 else "") + f"Item{i:02}", "", f"set -g @chosen {i}"])
    server.run("bind", "-n", "F9", "display-menu", "-N", "-M", "-x", "5", "-y", "0", *items)
    with server.client("menu", width=50, height=14) as client:
        client.key("f9")
        def visible():
            return [int(m[1]) for row in client.snapshot().rows if (m := re.search(r"Item(\d+)", row))]
        def tick(button):
            client.mouse("press", button, 9, 6)
        for direction, expected in (("up", 0), ("down", 1), ("down", 2), ("down", 3), ("up", 2)):
            tick("wheel-" + direction)
            assert visible()[0] == expected, (direction, expected, visible())
        client.key("end")
        bottom = visible()
        assert bottom[-1] == 31
        tick("wheel-down")
        assert visible() == bottom
        tick("wheel-up")
        assert visible()[0] == bottom[0] - 1
        assert not server.run("show", "-gqv", "@chosen").stdout.strip()
print("one-row wheel, disabled row, both bounds and inert selection passed", args.term)
