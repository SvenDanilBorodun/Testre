# Checks every markdown table row of the SPEC-C files has its header's cell count (run from the plan folder).
import re,sys,glob
bad=0
for f in sorted(glob.glob('SPEC-C-*.md') + ['VERIFY-C-2026-12-02.md']):
    lines=open(f).read().split('\n')
    hdr=None
    for i,l in enumerate(lines):
        if l.startswith('|'):
            cells=len(re.split(r'(?<!\\)\|', l))-2
            if hdr is None: hdr=cells; continue
            if re.match(r'^\|[-| :]+\|$', l): continue
            if cells!=hdr:
                bad+=1; print(f'{f}:{i+1}: {cells} cells, header {hdr}: {l[:90]}')
        else: hdr=None
print('bad rows:',bad)
