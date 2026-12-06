"""``aeg resident status`` and ``aeg resident stop``.

The resident judging process (Windows) answers hook calls so that each call does
not load the judging code again. These two commands let a person see it and stop
it. Stopping never weakens protection: a hook call that finds no resident process
judges the call itself, and the next call starts a new one.
"""

from __future__ import annotations

import os
import sys
import time
from typing import TextIO

_STOP_WAIT_SECONDS = 3.0


def cmd_resident(action: str, *, stdout: TextIO) -> int:
    if sys.platform != "win32":
        stdout.write("The resident judging process is used on Windows only; nothing runs here.\n")
        return 0
    from jangseung import _resident

    folder = _resident.key_folder()
    found = _found(folder, _resident)
    if not found:
        stdout.write("No resident judging process is running.\n")
        return 0
    stopped_all = True
    for identity, path, pid, state in found:
        started = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(path)))
        if action == "status":
            stdout.write(f"{identity[:8]}  pid {pid}  {state}  started {started}\n")
            continue
        outcome = _stop(identity, path, state, _resident)
        stopped_all = stopped_all and outcome.startswith("stopped")
        stdout.write(f"{identity[:8]}  pid {pid}  {outcome}\n")
    if action == "status":
        stdout.write("A process stops by itself after 15 minutes without a hook call, or when its code changes.\n")
        return 0
    return 0 if stopped_all else 1


def _found(folder, _resident) -> list[tuple[str, str, int, str]]:
    """``(identity, key file, pid, state)`` for every key file of this user."""

    try:
        names = sorted(name for name in os.listdir(folder) if name.endswith(".key")) if folder else []
    except OSError:
        return []
    found = []
    for name in names:
        path = os.path.join(folder, name)
        key = _resident._read_key(path)
        if key is None:
            continue
        pipe, secret, pid = key
        try:
            _resident._exchange(pipe, secret, None)  # it must prove it holds the key
            state = "answering"
        except (OSError, EOFError, ValueError):
            state = "not answering" if _resident._alive(pid) else "gone (stale key file)"
        found.append((name[: -len(".key")], path, pid, state))
    return found


def _stop(identity: str, path: str, state: str, _resident) -> str:
    if state != "answering":
        return f"not stopped: {state}"
    key = _resident._read_key(path)
    if key is None:
        return "stopped"
    pipe, secret, _ = key
    empty = b""
    # The same nine fields as a judging request, so a process from 0.3.1-0.3.4 reads it and declines.
    body = _resident._pack(b"stop", identity.encode("ascii"), empty, empty, empty, empty, empty, empty, empty)
    try:
        status, _ = _resident._exchange(pipe, secret, body)
    except (OSError, EOFError, ValueError) as error:
        return f"not stopped: {type(error).__name__}"
    if status != _resident._STOPPING:
        return ("not stopped: this process is from an older version and takes no stop request; "
                "it stops after 15 minutes without a hook call")
    deadline = time.monotonic() + _STOP_WAIT_SECONDS
    while os.path.exists(path) and time.monotonic() < deadline:
        time.sleep(0.05)
    return "stopped" if not os.path.exists(path) else "stopping"


__all__ = ["cmd_resident"]
