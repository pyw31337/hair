#!/usr/bin/env python3
"""Empty-list guard: refuse to commit an empty salon collection."""
import json
import pathlib
import sys

path = pathlib.Path('data/salons_live.json')
data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
count = data.get('total_unique_salons') or len(data.get('salons') or [])
print(f'salons: {count}')
if not count:
    print('::error::empty salon list; refusing to commit')
    sys.exit(1)
