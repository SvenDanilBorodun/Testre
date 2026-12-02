"""Reproducibility: two JSON reports of the same command must agree on every common numeric field.
Usage: python -I repro_check.py <a.json> <b.json>"""
import json
import sys


def flat(x, pre=''):
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ('secs', 'runtime_s'):
                continue
            yield from flat(v, f'{pre}.{k}')
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from flat(v, f'{pre}[{i}]')
    elif isinstance(x, (int, float)) and not isinstance(x, bool):
        yield pre, float(x)


def main():
    a = dict(flat(json.load(open(sys.argv[1]))))
    b = dict(flat(json.load(open(sys.argv[2]))))
    common = set(a) & set(b)
    diff = [k for k in common if a[k] != b[k] and not (a[k] != a[k] and b[k] != b[k])]
    print(json.dumps({'fields_a': len(a), 'fields_b': len(b), 'common': len(common), 'different': len(diff),
                      'examples': sorted(diff)[:5]}))
    sys.exit(1 if diff else 0)


if __name__ == '__main__':
    main()
