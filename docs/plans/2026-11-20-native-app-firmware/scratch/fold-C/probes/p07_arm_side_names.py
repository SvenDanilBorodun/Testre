"""Fold-C probe P-F7 (F-17): which ROS names created by the arm-container files does React name?

Names = string literals starting with '/' passed anywhere in the three plain-COPY node files; React side = every
string literal in non-test src that equals one of them (text search). Read-only.
"""
import ast, pathlib, re
ROOT = pathlib.Path(__file__).resolve().parents[6]
ARM = [ROOT / 'robotis_ai_setup/docker/open_manipulator' / f for f in
       ('activation_agent.py', 'feetech_arm_node.py', 'camera_ingest_node.py', 'scene_split.py')]
names = set()
for f in ARM:
    for node in ast.walk(ast.parse(f.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.fullmatch(r'/[a-z0-9_]+(/[a-z0-9_]+)*', node.value):
            names.add(node.value)
src = ROOT / 'physical_ai_tools/physical_ai_manager/src'
text = ''
for p in src.rglob('*'):
    if p.suffix in ('.js', '.jsx') and '__tests__' not in p.parts and '.test.' not in p.name:
        text += p.read_text(encoding='utf-8', errors='replace') + '\n'
used = sorted(n for n in names if re.search(r"['\"`]" + re.escape(n) + r"['\"`]", text))
print('names created or named in the arm-container files:', len(names))
print('of those, named by React (non-test src):', len(used))
for n in used:
    print('  ', n)
