"""Shared helper for the tests: repo root on sys.path, official firmware on demand.

Set K5_FW to the official k5_v116m.zip or fwdc209b.bin before running a test that needs it:
    K5_FW=~/firmware/k5_v116m.zip python tests/test_build.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def firmware_path():
    p = os.environ.get('K5_FW')
    if not p:
        sys.exit('set K5_FW to the official k5_v116m.zip or fwdc209b.bin')
    return p
