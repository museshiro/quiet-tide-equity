#!/usr/bin/env python3
"""Sandbox entrypoint for predicted-stocks-week-01.

Copies the bind-by-receipt file from /bot/PREDICTED.json to
/output/PREDICTED.json, byte for byte. Nothing else is scored here;
the live bot (bot.py) runs outside the sandbox.
"""
import os
import shutil


def main() -> None:
    src = "/bot/PREDICTED.json"
    dst_dir = "/output"
    os.makedirs(dst_dir, exist_ok=True)
    shutil.copyfile(src, os.path.join(dst_dir, "PREDICTED.json"))


if __name__ == "__main__":
    main()
