#!/usr/bin/env python3
"""Offline Freehand CLI fixture: qualified version and native MCP configuration."""
import json
from pathlib import Path
import sys

if sys.argv[1:] == ['--version']:
    print('freehand 0.1.6')
elif sys.argv[1:2] == ['mcp']:
    sys.argv[0] = 'freehand'
    fixture = Path(__file__).resolve().with_name('search-mcp-cli.py')
    exec(compile(fixture.read_bytes(), str(fixture), 'exec'),
         {'__name__': '__main__', '__file__': str(fixture)})
else:
    print(json.dumps(sys.argv[1:]))
