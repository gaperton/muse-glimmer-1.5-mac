#!/usr/bin/env python3
"""Launch a command detached in its own process group and record its PID."""
import os
import subprocess
import sys

if len(sys.argv) < 4:
    raise SystemExit("usage: launch_detached.py LOGFILE PIDFILE COMMAND [ARGS...]")

logfile, pidfile, *cmd = sys.argv[1:]
os.makedirs(os.path.dirname(os.path.abspath(logfile)), exist_ok=True)
os.makedirs(os.path.dirname(os.path.abspath(pidfile)), exist_ok=True)
with open(logfile, "ab", buffering=0) as log:
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        close_fds=True,
    )
with open(pidfile, "w") as f:
    f.write(str(proc.pid) + "\n")
print(proc.pid)
