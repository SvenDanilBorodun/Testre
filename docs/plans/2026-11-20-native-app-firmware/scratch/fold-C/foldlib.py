"""Helpers for the revision-4 patch scripts (run from the plan folder)."""
import pathlib, re

class Doc:
    def __init__(self, name):
        self.path = pathlib.Path(name)
        self.t = self.path.read_text(encoding='utf-8')

    def rep(self, old, new, count=1):
        n = self.t.count(old)
        assert n == count, f'{self.path.name}: expected {count}, found {n}: {old[:90]!r}'
        self.t = self.t.replace(old, new)

    def section(self, pkg_id):
        """(start, end) of the '## <pkg_id> …' section: up to the next line starting '## ', '# ' or '---'."""
        m = re.search(r'^## ' + re.escape(pkg_id) + r' [^\n]*\n', self.t, flags=re.M)
        assert m, f'no section {pkg_id}'
        nxt = re.search(r'^(## |# |---)', self.t[m.end():], flags=re.M)
        end = m.end() + nxt.start() if nxt else len(self.t)
        return m.start(), end

    def replace_section(self, pkg_id, new_text):
        s, e = self.section(pkg_id)
        if not new_text.endswith('\n\n'):
            new_text = new_text.rstrip('\n') + '\n\n'
        self.t = self.t[:s] + new_text + self.t[e:]

    def insert_before_section(self, pkg_id, new_text):
        s, _ = self.section(pkg_id)
        if not new_text.endswith('\n\n'):
            new_text = new_text.rstrip('\n') + '\n\n'
        self.t = self.t[:s] + new_text + self.t[s:]

    def save(self):
        self.path.write_text(self.t, encoding='utf-8')
        print('saved', self.path.name, len(self.t.splitlines()), 'lines')
