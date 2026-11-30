"""Run with the tmux binary to test. Only a newly created private socket is used."""
import os
import pty
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack


def test(binary, directory):
    socket = str(directory / "socket")
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env.update(HOME=str(directory), TERM="xterm-256color")
    command = [binary, "-S", socket, "-f", "/dev/null"]

    def run(*args, check=True):
        return subprocess.run(command + list(args), env=env, check=check,
                              capture_output=True, text=True, timeout=4)

    def value(*args):
        return run(*args).stdout.strip()

    def until(read):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            result = read()
            if result:
                return result
            time.sleep(.02)
        raise AssertionError("private client did not reach the expected state")

    def attach(stack, session):
        proc = subprocess.Popen(command + ["-C", "attach", "-t", session], env=env,
                                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
        stack.callback(proc.wait, timeout=4)
        stack.callback(proc.stdin.close)
        def name():
            rows = value("list-clients", "-F", "#{client_pid} #{client_name}").splitlines()
            return next((row.split(" ", 1)[1] for row in rows if row.startswith(str(proc.pid)+" ")), "")
        return proc, until(name)

    def in_client(proc, cmd):
        run("set-option", "-gu", "@focus_result")
        proc.stdin.write(cmd+"\n")
        proc.stdin.flush()
        return until(lambda: value("show-option", "-gqv", "@focus_result"))

    show = "set-option -gF @focus_result '#{session_id}/#{window_id}/#{pane_id}'"
    dest = value("new-session", "-dP", "-F", "#{session_id}", "-s", "focus-dest")
    with ExitStack() as stack:
        stack.callback(lambda: run("kill-server", check=False))
        src = value("new-session", "-dP", "-F", "#{session_id}", "-s", "focus-src")
        win, shared = value("display", "-pt", dest, "#{window_id} #{pane_id}").split()
        sibling = value("split-window", "-dP", "-t", shared, "-F", "#{pane_id}")
        invoker, name = attach(stack, src)
        peer, peer_name = attach(stack, dest)
        run("refresh-client", "-t", name, "-f", "active-pane")
        flags = value("list-clients", "-F", "#{client_name}:#{client_flags}")
        run("focus-client", "-P", "-c", name, "-t", sibling)
        assert in_client(invoker, show) == f"{dest}/{win}/{sibling}"
        assert in_client(peer, show) == f"{dest}/{win}/{shared}"
        assert value("list-clients", "-f", "#{==:#{client_name},"+name+"}", "-F", "#{client_active_pane}") == sibling
        assert value("list-clients", "-F", "#{client_name}:#{client_flags}") == flags
        run("switch-client", "-E", "-c", name, "-t", src)
        run("refresh-client", "-t", name, "-f", "!active-pane")
        run("refresh-client", "-t", peer_name, "-f", "active-pane")
        assert run("focus-client", "-P", "-c", name, "-t", sibling, check=False).returncode
        assert in_client(invoker, show).startswith(src+"/")
        assert in_client(peer, show) == f"{dest}/{win}/{shared}"
        # Give the peer an explicit pin to the same pane it had followed.
        for pane in (sibling, shared):
            in_client(peer, "select-pane -t "+pane+" ; set-option -g @focus_result done")
        run("focus-client", "-P", "-c", name, "-t", sibling)
        assert in_client(invoker, show) == f"{dest}/{win}/{sibling}"
        assert in_client(peer, show) == f"{dest}/{win}/{shared}"
        # Zoom is shared: changing the visible zoom pane conflicts even with a pin.
        run("resize-pane", "-Z", "-t", sibling)
        assert run("focus-client", "-P", "-c", name, "-t", shared, check=False).returncode
        run("switch-client", "-E", "-c", peer_name, "-t", src)
        run("refresh-client", "-t", name, "-f", "active-pane")
        run("focus-client", "-P", "-c", name, "-t", shared)
        assert value("display", "-pt", shared, "#{window_zoomed_flag} #{pane_active}") == "1 1"
        assert in_client(invoker, show) == f"{dest}/{win}/{shared}"

        # Two attached tmux processes can use the same terminal. A name
        # alone cannot select either of those attachments unambiguously.
        primary, terminal = pty.openpty()
        stack.callback(os.close, primary)
        stack.callback(os.close, terminal)
        tty = os.ttyname(terminal)
        for session in (src, dest):
            proc = subprocess.Popen(command + ["attach", "-t", session], env=env,
                                    stdin=terminal, stdout=terminal, stderr=subprocess.DEVNULL)
            stack.callback(proc.wait, timeout=4)
            stack.callback(proc.terminate)
            until(lambda: f"{tty} {proc.pid}" in value("list-clients", "-F", "#{client_name} #{client_pid}").splitlines())
        fields = "#{client_name} #{client_pid} #{session_id} #{window_id} #{client_active_pane}"
        before = value("list-clients", "-F", fields)
        refused = run("focus-client", "-c", tty, "-t", shared, check=False)
        assert refused.returncode and "ambiguous client" in refused.stderr
        assert value("list-clients", "-F", fields) == before


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="focus-client-") as tmp:
        test(str(Path(sys.argv[1]).resolve()), Path(tmp))
        print("focus-client private selection, peer conflicts, zoom and effective view passed")
