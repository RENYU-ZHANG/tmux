#!/usr/bin/env python3
"""Traverse every cell between a parent label and its aligned child on private tmux."""
import argparse
from pathlib import Path
import re

from agent_sessions.screen_capture import PrivateServer

parser = argparse.ArgumentParser()
parser.add_argument("binary", type=lambda name: str(Path(name).resolve(strict=True)))
parser.add_argument("evidence", type=Path)
parser.add_argument("--term", default="xterm-256color")
args = parser.parse_args()
args.evidence.mkdir(parents=True, exist_ok=True)
for case, width, height, left, top, parent, child_count in (
    ("first", 80, 24, 3, 4, 0, 4), ("middle", 80, 24, 9, 7, 2, 4),
    ("bottom", 80, 24, 4, 22, 4, 4), ("flipped", 52, 14, 46, 8, 2, 7),
    ("overflow", 54, 12, 3, 12, 4, 18), ("disabled-tail", 66, 12, 3, 12, 4, 2),
    ("overlap", 60, 16, 26, 10, 2, 2),
):
    with PrivateServer(tmux=args.binary, environment={"TERM": args.term}) as server:
        server.new_session("alignment", "cat", width=width, height=height)
        server.run("set", "-g", "status", "off")
        server.run("set", "-g", "mouse", "on")
        items = []
        for i in range(5):
            if i != parent:
                items.extend((f"Other{i}", "", "display-message unused"))
                continue
            parent_label = "Topic documents" if case == "overlap" else "Branch"
            items.extend((parent_label, "", "--submenu"))
            for j in range(child_count):
                label = f"Leaf{j:02}" + (" synthetic document from December" if case == "overlap" else "")
                items.extend((label, "", f"set -g @chosen {j}"))
            if case == "disabled-tail":
                items.extend(("", "-No saved discussions", "", ""))
            items.append("--end")
        server.run("bind", "-n", "MouseDown3Pane", "display-menu", "-L", "-N", "-M",
                   "-x", str(left), "-y", str(top), *items)
        with server.client("alignment", width=width, height=height) as client:
            client.click("right", 3, 3)
            rows = client.snapshot().rows
            y = next(i for i,row in enumerate(rows) if parent_label in row)
            start = rows[y].index(parent_label) + 1
            if case == "overlap":
                start = rows[y].rindex(">") + 1
            client.mouse("move", "left", start, y+1)
            screen = client.snapshot()
            (args.evidence / (case+".html")).write_text(screen.html())
            match = re.search(r"Leaf(\d+)", screen.rows[y])
            assert match, (case, screen.text)
            end = match.start()+1
            step = 1 if end > start else -1
            for a, b, direction in ((start,end,step), (end,start,-step), (start,end,step)):
                for column in range(a+direction, b+direction, direction):
                    client.mouse("move", "left", column, y+1, settle=False)
                assert match[0] in client.snapshot().rows[y], case
            if case == "disabled-tail":
                current = client.snapshot()
                arrow_col = current.rows[y + 1].rfind("v") + 1
                assert arrow_col, current.text
                client.click("left", arrow_col, y + 2)
                current = client.snapshot()
                assert "No saved discussions" in current.text or "Leaf01" in current.text, current.text
                arrow_row = next(i for i, row in enumerate(current.rows) if "^" in row)
                client.click("left", current.rows[arrow_row].index("^") + 1, arrow_row + 1)
                assert match[0] in client.snapshot().rows[y], case
            assert not server.run("show", "-gqv", "@chosen").stdout.strip()
            client.click("left", end, y+1)
            assert server.run("show", "-gqv", "@chosen").stdout.strip() == str(int(match[1])), case
            print(case, args.term, match[0], flush=True)


with PrivateServer(tmux=args.binary, environment={"TERM": args.term}) as server:
    server.new_session("hotkey", "cat", width=66, height=12)
    server.run("set", "-g", "status", "off")
    items = []
    for index in range(18):
        if index == 14:
            items.extend(("Topic documents", "d", "--submenu", "Manage files", "", "set -g @chosen manage",
                          "Other file", "", "set -g @chosen other", "--end"))
        else:
            items.extend((f"Entry {index}", "", "display-message unused"))
    server.run("bind", "-n", "F10", "display-menu", "-L", "-N", "-M", "-x", "4", "-y", "8", *items)
    with server.client("hotkey", width=66, height=12) as client:
        client.key("f10")
        assert "Topic documents" not in client.snapshot().text
        client.type("d")
        screen = client.snapshot()
        assert "Topic documents" in screen.text and "Manage files" in screen.text, screen.text
        (args.evidence / "keyboard-offscreen-parent.html").write_text(screen.html())
        client.key("enter")
        assert server.run("show", "-gqv", "@chosen").stdout.strip() == "manage"
        print("keyboard offscreen accelerator", args.term, flush=True)
