#!/usr/bin/env python
"""Legacy wrapper for backward compatibility.

This file is kept at project root for:
- Direct execution: python main.py ...
- Documentation examples
- Any external scripts referencing it
"""

from dqt.cli import main

if __name__ == "__main__":
    raise SystemExit(main())