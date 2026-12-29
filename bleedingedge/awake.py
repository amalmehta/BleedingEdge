"""Asks macOS not to sleep while an unattended run works.

A sleeping Mac wakes for about 45 seconds at a time, so a run of a few minutes can take hours: on 2026-12-29
the improver sat still from 9:30 to 10:24 and from 10:29 to 11:18. The Monday brief and the improver each call
this from the first command they run, so neither needs a new command that could stop to ask for approval. The
daily email's runner has its own copy (scripts/morning.py), which can't import the project.

The request ends by itself. macOS ignores it on battery, as the Mac was that morning: then only an open lid
helps.
"""
import subprocess

BRIEF = 120        # minutes; the brief takes about 35 to 85
IMPROVER = 60      # its harness runs at the start and again at the end, so this renews


def hold(minutes: int) -> None:
    try:
        subprocess.Popen(["/usr/bin/caffeinate", "-s", "-t", str(minutes * 60)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:            # not a Mac: never a reason to stop the run
        pass
