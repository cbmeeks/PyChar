#!/bin/sh
# PyChar: C64 character set and tile editor.  Usage: ./pychar.sh [file.pychar]
DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHONPATH="$DIR${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m pychar "$@"
