"""Tiny patch helpers for the revision-2 edits of SPEC C (architect C scratch)."""
import io
import os
import re

SPEC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))


class Doc:
    def __init__(self, name):
        self.path = os.path.join(SPEC_DIR, name)
        with io.open(self.path, encoding='utf-8') as f:
            self.text = f.read()
        self.n = 0

    def rep(self, old, new, count=1):
        found = self.text.count(old)
        assert found == count, (self.path, 'expected %d occurrence(s), found %d' % (count, found), old[:90])
        self.text = self.text.replace(old, new)
        self.n += 1

    def section(self, start_marker, new, end_pattern=r'\n(?=## |# |---\n)'):
        """Replace from the line that starts with start_marker up to (not including) the next heading."""
        i = self.text.find('\n' + start_marker)
        assert i >= 0, (self.path, 'section not found', start_marker)
        assert self.text.count('\n' + start_marker) == 1, (self.path, 'section marker not unique', start_marker)
        i += 1
        m = re.compile(end_pattern).search(self.text, i + len(start_marker))
        j = m.start() + 1 if m else len(self.text)
        self.text = self.text[:i] + new.rstrip('\n') + '\n\n' + self.text[j:]
        self.n += 1

    def insert_before(self, marker, new):
        i = self.text.find('\n' + marker)
        assert i >= 0 and self.text.count('\n' + marker) == 1, (self.path, 'marker', marker)
        i += 1
        self.text = self.text[:i] + new.rstrip('\n') + '\n\n' + self.text[i:]
        self.n += 1

    def save(self):
        with io.open(self.path, 'w', encoding='utf-8') as f:
            f.write(self.text)
        print(os.path.basename(self.path), 'patches applied:', self.n, 'lines now:', self.text.count('\n'))
