#!/usr/bin/env python3
"""Compare an open popup with a second, uncovered client while panes scroll.

PYTHONPATH=/path/to/agent-sessions python3 regress/popup-scroll-redraw.py ./tmux
"""
import argparse
from pathlib import Path
import shlex
import sys
import time

from agent_sessions.screen_capture import PrivateServer


PANE = r"""
import os
import sys
import tty

tty.setraw(0)
tag = sys.argv[1]


def write(text):
    os.write(1, text.encode())


def position(row, column=1):
    return f"\x1b[{row};{column}H"


def fill():
    width, height = os.get_terminal_size(1)
    write("\x1b[r\x1b[2J")
    write(position(1) + f"{tag} unchanged-top-margin")
    for row in range(2, height + 1):
        content = (f"{tag}{row:02}| " * width)[:width - 1]
        write(position(row) + content)
    write(position(height))


fill()
event = 0
while True:
    key = os.read(0, 1)
    if key == b"r":
        fill()
        continue

    event += 1
    height = os.get_terminal_size(1).lines
    if key in (b"e", b"z"):
        # Clear through the popup and both visible spans beside it.
        style = "\x1b[44m" if key == b"e" else "\x1b[0m"
        write(position(height // 2) + style + "\x1b[2K\x1b[0m")
        marker_row = height
    else:
        # Uppercase operations affect almost the whole pane.
        # Lowercase operations only touch rows four through nine.
        top, bottom = (3, height - 2) if key.isupper() else (4, 9)
        write(f"\x1b[{top};{bottom}r")
        if key.upper() == b"D":
            write(position(top) + "\x1bM")
            marker_row = top
        elif key == b"M":
            # One CSI SU scroll moves twelve rows across the popup edge.
            write("\x1b[12S")
            marker_row = bottom
        else:
            write(position(bottom) + "\n")
            marker_row = bottom
        write("\x1b[r")

    write(position(marker_row) + f"event-{tag}-{event:02d}" + position(height))
"""

POPUP = r"""
import os
import tty

tty.setraw(0)
width, height = os.get_terminal_size(1)
for row in range(height):
    content = (f"BOX{row:02d}" * width)[:width - 1]
    os.write(1, (f"\x1b[{row + 1};1H" + content).encode())
os.write(1, b"\x1b[1;1HPOP-INITIAL")
while os.read(0, 1) != b"q":
    os.write(1, b"\x1b[1;1HPOP-CHANGED")
"""


def actor(program, *args):
    return shlex.join([sys.executable, "-c", program, *args])


def check_frame(shown, reference, popup, x, y, width, height):
    """Use the covered cells from popup and the exposed cells from reference."""
    actual = shown.snapshot()
    underlying = reference.snapshot()
    for row_number, reference_row in enumerate(underlying.grid):
        expected = reference_row[:]
        if y <= row_number < y + height:
            expected[x:x + width] = popup.grid[row_number][x:x + width]
        assert actual.grid[row_number] == expected, f"incorrect cells on row {row_number}"
    assert (actual.x, actual.y) == (popup.x, popup.y)
    assert actual.cursor_visible, "pane output hid the popup caret"


def run(binary, split, performance):
    width, height = 112, 32
    popup_width, popup_height = 52, 14
    size = dict(width=width, height=height)
    with PrivateServer(tmux=str(binary)) as server:
        server.new_session("scroll", actor(PANE, "A"), **size)
        server.run("set", "-g", "status", "off")
        panes = [("%0", "A")]
        if split:
            second = server.run(
                "split-window", "-d", "-h", "-P", "-F", "#{pane_id}", actor(PANE, "B")
            )
            panes.append((second.stdout.strip(), "B"))
        server.run(
            "bind", "-n", "F6", "display-popup", "-E", "-B", "-x", "30", "-y", "23",
            "-w", str(popup_width), "-h", str(popup_height), actor(POPUP),
        )
        with server.client("scroll", **size) as shown, server.client("scroll", **size) as reference:
            for pane, tag in panes:
                server.run("send-keys", "-t", pane, "-l", "r")
                assert reference.wait_for(f"{tag} unchanged-top-margin")

            shown.key("f6")
            assert shown.wait_for("POP-INITIAL")
            shown.type("e")
            assert shown.wait_for("POP-CHANGED")
            popup = shown.snapshot()
            y = next(i for i, row in enumerate(popup.rows) if "POP-CHANGED" in row)
            x = popup.rows[y].index("POP-CHANGED")
            assert x > 0 and x + popup_width < width
            # The scroll region covers 0-based rows 2 through height - 3.
            # The batched operation must pull new cells across a popup edge.
            assert 0 < y - 2 < 12
            assert y + popup_height < height - 2
            check_frame(shown, reference, popup, x, y, popup_width, popup_height)

            for pane, tag in panes:
                for event, key in enumerate("UDudMez", 1):
                    start = len(shown.timeline.frames)
                    before = reference.snapshot()
                    server.run("send-keys", "-t", pane, "-l", key)
                    assert reference.wait_for(f"event-{tag}-{event:02d}")
                    assert shown.wait_stable()
                    check_frame(shown, reference, popup, x, y, popup_width, popup_height)
                    if key == "M" and not split:
                        # New row 3 comes from original row 15 inside the popup.
                        assert before.grid[2] != before.grid[14]
                        assert reference.snapshot().grid[2] == before.grid[14]
                    if performance and key == "U" and not split:
                        wire = b"".join(frame.data for frame in shown.timeline.frames[start:])
                        assert b"unchanged-top-margin" not in wire, "scroll repainted unchanged margin"

            shown.type("q")
            deadline = time.monotonic() + 3
            while shown.rows() != reference.rows() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert shown.snapshot().grid == reference.snapshot().grid, "popup close left stale cells"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=lambda name: Path(name).resolve(strict=True))
    parser.add_argument(
        "--functional-only", action="store_true", help="also accept baseline repaint volume"
    )
    args = parser.parse_args()
    for split in (False, True):
        run(args.binary, split, not args.functional_only)
    print("private popup scroll damage passed")
