"""Fold-C probe P-F1 (F-23 / R9): REST_POSE inside the contract BLOCK, outside CONTRACT_NAMES.

Loads scene_fixture.py's source from the checkout (read only), builds a variant IN MEMORY that
assigns REST_POSE as the block's last statement, and compares block sha256 and contract_hash().
Also evaluates today's two block/name tests' predicates against the variant.
"""
import ast, hashlib, pathlib, sys, types

ROOT = pathlib.Path(__file__).resolve().parents[6]
SRC = ROOT / 'physical_ai_tools/physical_ai_server/physical_ai_server/workflow/scene_fixture.py'
BEGIN = '# ---- BEGIN CONTRACT BLOCK'
END = '# ---- END CONTRACT BLOCK ----'

def load(text, name):
    mod = types.ModuleType(name)
    mod.__file__ = str(SRC)
    sys.modules[name] = mod
    exec(compile(text, str(SRC), 'exec'), mod.__dict__)
    return mod

def block_of(text):
    lines = text.splitlines(keepends=True)
    b = next(i for i, l in enumerate(lines) if l.startswith(BEGIN))
    e = next(i for i, l in enumerate(lines) if l.startswith(END))
    return ''.join(lines[b + 1:e])

src = SRC.read_text(encoding='utf-8')
base = load(src, 'sf_base')
variant_src = src.replace(END, "REST_POSE = {'v1': (0.0, 2.9, 0.3, -1.2, 0.0, 0.0)}\n" + END, 1)
assert variant_src != src
var = load(variant_src, 'sf_variant')

def sha(t): return hashlib.sha256(t.encode('utf-8')).hexdigest()
print('block sha256 base   ', sha(block_of(src)))
print('block sha256 variant', sha(block_of(variant_src)))
print('contract_hash base   ', base.contract_hash())
print('contract_hash variant', var.contract_hash())
print('contract_hash equal  ', base.contract_hash() == var.contract_hash())
print('first 8 hex (printed on every kit sheet)', base.contract_hash()[:8], var.contract_hash()[:8])

assigned = [t.id for n in ast.parse(block_of(variant_src)).body if isinstance(n, ast.Assign)
            for t in n.targets if isinstance(t, ast.Name)]
print("today's test predicate  tuple(assigned) == CONTRACT_NAMES :", tuple(assigned) == var.CONTRACT_NAMES)
print("fold's predicate        tuple(assigned) == CONTRACT_NAMES + ('REST_POSE',) :",
      tuple(assigned) == var.CONTRACT_NAMES + ('REST_POSE',))
print('REST_POSE in contract_values():', 'REST_POSE' in var.contract_values())
