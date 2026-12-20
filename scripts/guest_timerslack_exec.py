#!/usr/bin/env python3
"""Run inside the guest: set this process's timer slack, then exec the given command.
Timer slack is inherited across fork/exec, so collect.py and the sampler it starts get it too.
Usage: python3 guest_timerslack_exec.py SLACK_NS COMMAND [ARGS...]   (Step 4a-1: SLACK_NS=1)"""
import ctypes, os, sys
PR_SET_TIMERSLACK = 29
ns = int(sys.argv[1])
if ctypes.CDLL(None, use_errno=True).prctl(PR_SET_TIMERSLACK, ns, 0, 0, 0) != 0:
    sys.exit(f'prctl failed: errno {ctypes.get_errno()}')
os.execvp(sys.argv[2], sys.argv[2:])
