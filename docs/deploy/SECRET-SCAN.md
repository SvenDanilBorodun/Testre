# Secret scan

How this repository keeps credentials out of its history, and what to do when the scan
flags something.

## What runs where

| Where | What | When |
|---|---|---|
| CI (`.github/workflows/ci.yml`, job `secret-scan`) | the pinned gitleaks over the full history of every fetched ref | every push and pull request |
| This machine, opt-in (`.githooks/pre-push`) | the same pinned gitleaks over exactly the commits a push sends | before every push |
| GitHub push protection | GitHub's own provider-token patterns, server side | every push to GitHub; on for this repository (its security settings, read 2026-12-20) |

The gitleaks scans read the same rules: the gitleaks defaults plus `.gitleaks.toml` and
`.gitleaksignore` at the repository root. GitHub push protection reads neither: it matches
GitHub's own list of provider patterns, and a push it blocks is unblocked on GitHub, not here.
The gitleaks version and the sha256 of every release asset live in one file,
`.github/gitleaks.pin`; `robotis_ai_setup/tests/test_secret_scan_config.py` holds ci.yml to it.

## Enable the pre-push hook (once per clone)

```sh
git config core.hooksPath .githooks
```

The hook uses a `gitleaks` on PATH only when it reports exactly the pinned version;
otherwise it downloads the pinned release asset for this machine (Linux and macOS on
x86-64 and arm64, Windows x86-64 under Git Bash) into the repository's git directory,
checks its sha256 against the pin and only then runs it. It refuses the push when gitleaks
finds something, when the pin is missing, or when the download or its checksum fails:
after a push the only remedy is rotating the secret, so the hook fails closed.

## GitHub push protection (owner setting)

Push protection is a repository setting (GitHub's docs, "Enabling push protection for your
repository": Settings → Advanced Security → Secret Protection → Push protection),
offered for public repositories and with GitHub's secret-protection plans for private
ones. The workflows cannot turn it on or off; the owner does. It is on for this repository
today; should the repository become private (`docs/deploy/PRIVATE-REPOSITORY.md`), check that
it still is.

## When the scan flags something

1. **A real secret**: never allow it. Rotate it at its provider first, then take it out of
   the commits (rewrite them before they leave the machine; once pushed, the rotation is
   what counts).
2. **A benign value that recurs** (a published protocol sample, a fixed test word): add an
   anchored regex for exactly that value to the allowlist on the matched rule in
   `.gitleaks.toml`, never a path. `test_secret_scan_config.py` requires every regex to be
   anchored, to match exactly one value it knows, and to match none of a set of random
   fakes of the same shape; add the value to its `BENIGN` too.
3. **A one-off false positive in a line you write now**: put `gitleaks:allow` in a comment
   on that line.
4. **A false positive already in the history** (a commit that cannot change): add its
   fingerprint (`<commit>:<file>:<rule>:<line>`, from the scan's report) to
   `.gitleaksignore` under a new comment block numbered next in order, describing the value
   without quoting it (a quoted secret makes the ignore file itself a finding).
