#!/usr/bin/env python3
"""Check status refreshes and explicit popup redraws on a private terminal.

PYTHONPATH=/path/to/agent-sessions python3 regress/popup-status-redraw.py ./tmux
"""
import argparse
from pathlib import Path
import shlex
import sys
import time

from agent_sessions.screen_capture import PrivateServer


POPUP = r"""
import os
import tty

tty.setraw(0)
width, height = os.get_terminal_size(1)
for row in range(height):
    content = (f"paint-{row:02d}-" * width)[:width - 1]
    os.write(1, (f"\x1b[{row + 1};1H" + content).encode())
os.write(1, b"\x1b[1;1HPOPUP-CONTENT")
while os.read(0, 1) != b"q":
    os.write(1, b"\x1b[1;1HPOPUP-UPDATED")
"""


def wire_since(client, start):
    return b"".join(frame.data for frame in client.timeline.frames[start:])


def run(binary, overlaps, position, performance):
    width, height = 112, 32
    popup_width, popup_height = 80, 14
    status_lines = 2 if overlaps else 1
    status_y = 0 if position == "top" else height - status_lines
    popup_y = 24
    if overlaps:
        popup_y = 0 if position == "top" else height

    with PrivateServer(tmux=str(binary)) as server:
        server.new_session("status", "exec cat", width=width, height=height)
        server.run("set", "-g", "status-interval", "0")
        server.run("set", "-g", "status-position", position)
        server.run("set", "-g", "status", "2" if overlaps else "on")
        server.run("setenv", "-g", "REDRAW_LABEL", "FIRST")
        server.run(
            "set", "-g", "status-format[0]",
            "#[align=left]L-#{REDRAW_LABEL}#[align=right]R-#{REDRAW_LABEL}",
        )
        if overlaps:
            server.run("set", "-g", "status-format[1]", "SECOND-ROW")
        server.run(
            "bind", "-n", "F6", "display-popup", "-E", "-B", "-x", "0", "-y", str(popup_y),
            "-w", str(popup_width), "-h", str(popup_height), shlex.join([sys.executable, "-c", POPUP]),
        )
        with server.client("status", width=width, height=height) as client:
            assert client.wait_for("R-FIRST")
            assert "L-FIRST" in client.rows()[status_y]
            client.key("f6")
            assert client.wait_for("POPUP-CONTENT")
            client.type("u")
            assert client.wait_for("POPUP-UPDATED")

            initial = client.rows()
            top = next(i for i, row in enumerate(initial) if "POPUP-UPDATED" in row)
            bottom = top + popup_height
            assert (top <= status_y < bottom) == overlaps
            protected = [row[:popup_width] for row in initial[top:bottom]]

            for value in ("FIRST", "SECOND"):
                # The same status refresh can be triggered by the status timer.
                server.run("setenv", "-g", "REDRAW_LABEL", value)
                start = len(client.timeline.frames)
                server.run("refresh-client", "-S")
                assert client.wait_for("R-" + value)
                assert client.wait_stable()
                rows = client.rows()
                assert [row[:popup_width] for row in rows[top:bottom]] == protected
                if not overlaps:
                    assert "L-" + value in rows[status_y]
                    if performance:
                        assert b"POPUP-UPDATED" not in wire_since(client, start), (
                            f"status refresh for {value} repainted an unobstructed popup"
                        )

            # An explicit full redraw must still transmit the popup.
            start = len(client.timeline.frames)
            server.run("refresh-client")
            assert client.wait_stable()
            assert b"POPUP-UPDATED" in wire_since(client, start)
            client.type("q")
            deadline = time.monotonic() + 3
            while "POPUP-UPDATED" in "".join(client.rows()) and time.monotonic() < deadline:
                time.sleep(0.01)
            rows = client.rows()
            assert rows[status_y].startswith("L-SECOND") and "R-SECOND" in rows[status_y]
            assert "POPUP-UPDATED" not in "".join(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=lambda name: Path(name).resolve(strict=True))
    parser.add_argument(
        "--functional-only", action="store_true", help="also accept baseline repaint volume"
    )
    args = parser.parse_args()
    for overlaps, position in ((False, "bottom"), (True, "top"), (True, "bottom")):
        run(args.binary, overlaps, position, not args.functional_only)
    print("private popup status damage passed")
