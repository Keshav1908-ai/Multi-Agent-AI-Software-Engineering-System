"""Bootstrap executed *inside* the sandbox child process.

It is launched as ``python -I -B guard_runner.py <config.json>`` so that no
environment variables, user site-packages or the script directory influence the
interpreter. It waits for the parent to apply OS resource limits (signalled by
a line on stdin), imports pytest (trusted harness code), installs a
:pep:`578` audit hook that enforces the sandbox policy, and only then lets
pytest import the generated project.

Policy enforced by the audit hook (defence in depth, not a security boundary):

* no process creation (subprocess, os.system, exec*, spawn*, fork, startfile)
* no native library loading through ctypes / cffi
* network: only loopback addresses (needed by asyncio self-pipes and test
  clients); everything else, including DNS lookups, is refused
* writes, deletes, renames and directory changes only inside the workspace
* reads only from the workspace and the Python installation
* no symlink / hard-link creation, no registry writes

This file must import only the standard library before the hook is active.
"""

from __future__ import annotations

import json
import os
import sys


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _within(path: str, roots: tuple[str, ...]) -> bool:
    for root in roots:
        if path == root or path.startswith(root.rstrip("\\/") + os.sep):
            return True
    return False


class SandboxViolation(PermissionError):
    pass


def install_guard(workdir: str, read_roots: list[str]) -> None:
    write_roots = (_norm(workdir),)
    readable = tuple({_norm(p) for p in [workdir, *read_roots] if p})
    devnull = {_norm(os.devnull), os.path.normcase(os.devnull), os.path.normcase("\\\\.\\nul")}
    loopback = {"127.0.0.1", "::1", "localhost", "0.0.0.0", "::"}

    blocked_events = {
        "subprocess.Popen",
        "os.system",
        "os.exec",
        "os.spawn",
        "os.posix_spawn",
        "os.fork",
        "os.forkpty",
        "os.startfile",
        "os.kill",
        "os.killpg",
        "os.symlink",
        "os.link",
        "ctypes.dlopen",
        "ctypes.dlsym",
        "ctypes.call_function",
        "ctypes.cdata",
        "_winapi.CreateProcess",
        "_posixsubprocess.fork_exec",
        "winreg.CreateKey",
        "winreg.DeleteKey",
        "winreg.DeleteValue",
        "winreg.SetValue",
        "winreg.SaveKey",
        "winreg.LoadKey",
        "pty.spawn",
        "webbrowser.open",
    }
    path_write_events = {
        "os.remove": 1,
        "os.rmdir": 1,
        "os.mkdir": 1,
        "os.chmod": 1,
        "os.chown": 1,
        "os.truncate": 1,
        "os.utime": 1,
        "os.chdir": 1,
        "shutil.rmtree": 1,
        "shutil.copyfile": 2,
        "shutil.copytree": 2,
        "shutil.move": 2,
        "os.rename": 2,
    }
    listing_events = {"os.listdir", "os.scandir"}
    write_flags = (
        os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
    )

    def deny(event: str, detail: str) -> None:
        raise SandboxViolation(f"sandbox policy blocked {event}: {detail}")

    def path_of(arg) -> str | None:
        if isinstance(arg, int):
            return None  # already-open file descriptor
        if isinstance(arg, bytes):
            arg = os.fsdecode(arg)
        if isinstance(arg, os.PathLike):
            arg = os.fspath(arg)
        if isinstance(arg, str):
            return _norm(arg)
        return None

    def check_host(host) -> None:
        if isinstance(host, bytes):
            host = host.decode(errors="replace")
        if host is None or str(host) in loopback:
            return
        deny("network", f"connection to {host!r} is not allowed")

    def hook(event: str, args: tuple) -> None:
        if event in blocked_events or event.startswith("os.exec") or event.startswith("os.spawn"):
            deny(event, "operation not permitted in sandbox")

        if event == "open":
            path = path_of(args[0]) if args else None
            if path is None:
                return
            mode = args[1] if len(args) > 1 else None
            flags = args[2] if len(args) > 2 else 0
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or bool(
                isinstance(flags, int) and flags & write_flags
            )
            if path in devnull or os.path.normcase(str(args[0])) in devnull:
                return
            if writing and not _within(path, write_roots):
                deny("open", f"write outside workspace: {path}")
            if not writing and not _within(path, readable):
                deny("open", f"read outside workspace: {path}")
            return

        if event in path_write_events:
            for arg in args[: path_write_events[event]]:
                path = path_of(arg)
                if path is not None and not _within(path, write_roots):
                    deny(event, f"path outside workspace: {path}")
            return

        if event in listing_events:
            path = path_of(args[0]) if args else None
            if path is not None and not _within(path, readable):
                deny(event, f"listing outside workspace: {path}")
            return

        if event in ("socket.connect", "socket.connect_ex", "socket.sendto", "socket.bind"):
            address = args[1] if len(args) > 1 else None
            if isinstance(address, tuple) and address:
                check_host(address[0])
            elif address is not None:
                deny(event, f"address {address!r} is not allowed")
            return

        if event == "sqlite3.connect":
            # sqlite opens files natively (no "open" event): confine to the workspace.
            target = args[0] if args else None
            if isinstance(target, (str, bytes, os.PathLike)):
                raw = os.fsdecode(os.fspath(target)) if not isinstance(target, str) else target
                if raw in ("", ":memory:") or raw.startswith("file::memory:"):
                    return
                if raw.startswith("file:"):
                    from urllib.parse import unquote, urlsplit

                    parts = urlsplit(raw)
                    if "memory" in parts.query and not parts.path:
                        return
                    raw = unquote(parts.path)
                    if os.name == "nt" and raw.startswith("/") and raw[2:3] == ":":
                        raw = raw[1:]
                if not _within(_norm(raw), write_roots):
                    deny(event, f"database outside workspace: {raw}")
            return

        if event == "sqlite3.enable_load_extension":
            if args and args[-1]:
                deny(event, "sqlite extensions are not allowed")
            return

        if event == "socket.getaddrinfo":
            check_host(args[0] if args else None)
            return

        if event in ("socket.gethostbyname", "socket.gethostbyname_ex", "socket.gethostbyaddr"):
            check_host(args[0] if args else None)
            return

    sys.addaudithook(hook)


def main() -> int:
    config_path = sys.argv[1]
    with open(config_path, encoding="utf-8") as fh:
        config = json.load(fh)
    workdir = config["workdir"]

    # Wait for the parent to place this process under OS resource limits.
    sys.stdin.readline()

    import site

    for site_dir in config.get("site_dirs", []):
        site.addsitedir(site_dir)

    os.chdir(workdir)
    sys.path.insert(0, workdir)
    sys.dont_write_bytecode = True

    # Trusted harness imports happen before the guard is installed.
    import pytest  # noqa: F401
    import _pytest.junitxml  # noqa: F401
    import _pytest.python  # noqa: F401
    import _pytest.terminal  # noqa: F401

    import importlib

    # Pre-import explicitly requested plugins; drop any that are unavailable.
    raw_args = list(config["pytest_args"])
    pytest_args: list[str] = []
    missing: set[str] = set()
    i = 0
    while i < len(raw_args):
        arg = raw_args[i]
        if arg == "-p" and i + 1 < len(raw_args):
            plugin = raw_args[i + 1]
            if not plugin.startswith("no:"):
                try:
                    importlib.import_module(plugin)
                except ImportError:
                    missing.add(plugin)
                    i += 2
                    continue
            pytest_args += [arg, plugin]
            i += 2
            continue
        pytest_args.append(arg)
        i += 1
    if "pytest_cov.plugin" in missing:
        pytest_args = [a for a in pytest_args if not a.startswith("--cov")]
    else:
        try:
            import coverage.control  # noqa: F401
            import coverage.report  # noqa: F401
            import coverage.jsonreport  # noqa: F401
        except ImportError:
            pass

    install_guard(workdir, config["read_roots"])
    return int(pytest.main(pytest_args))


if __name__ == "__main__":
    sys.exit(main())
