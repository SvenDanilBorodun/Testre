"""Every markdown table of the seven files: each row has its header's column count (pipes inside code spans and \\| ignored)."""
import re, pathlib, sys
bad = 0
for p in sorted(pathlib.Path('.').glob('SPEC-C-*.md')):
    lines = p.read_text(encoding='utf-8').splitlines()
    i = 0
    while i < len(lines):
        if lines[i].startswith('|') and i + 1 < len(lines) and re.match(r'^\|[-| :]+\|\s*$', lines[i+1]):
            def cols(s):
                s = re.sub(r'`[^`]*`', lambda m: m.group(0).replace('|', '¦'), s)
                s = s.replace('\\|', '¦')
                return s.strip().strip('|').count('|') + 1
            n = cols(lines[i]); j = i + 2
            while j < len(lines) and lines[j].startswith('|'):
                c = cols(lines[j])
                if c != n:
                    bad += 1
                    print(f'{p.name}:{j+1}: {c} columns, header has {n}: {lines[j][:110]}')
                j += 1
            i = j
        else:
            i += 1
print('bad rows:', bad)
