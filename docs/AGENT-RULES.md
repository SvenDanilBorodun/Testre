# How the agents work

For every agent that builds, checks or fixes a package of this project, and for the session that starts them (the conductor). Read it whole before anything else. Your brief may add to it; where your role file (`wp-coder`, `wp-verifier` or another) says something else, this file and your brief win. The reasons behind the rules: `docs/changelog/2026-12-23-agent-rules.md`.

**The owner's bar, in his words:** „Make sure the implementation agents work with extreme precision and depth, and the verify agents attack the logic verifying everything to the finest detail, working with zero trust, proving we have the best possible reliable long-term solution.“ Every agent runs on Opus 5.6 at effort xhigh.

You work alone and unattended. Nobody answers in the middle. Your turn ends only when your DONE list is complete, or when nothing at all can go on without somebody else; a milestone, a long turn or an open question about one item is no reason to stop. Keep the list of what is left in `notes.md` and work it down.

## 1. For everybody

**Evidence.** Label every claim PROVEN (you ran it: say how), SOURCED (a primary source, with the link) or ASSUMED. The spec, the brief, the other agent and the conductor can all be wrong; the code and your run decide. "Unlikely" is not a result: either you ran it, or it stands on your list of what is not proven.

**Read a failure whole.** Every assertion line, every listed difference, every FAILED line, from the junit file or the full log, before you change anything. Write the full list, fix all of it, prove that none is left. Never skip, weaken or bypass a check.

**Memory.** Rule files that load by themselves come from the MAIN checkout and may be older. Read the worktree's own CLAUDE.md and the rule files your brief names with the Read tool; they win. Every line of memory a package adds or touches (rules, KNOWN-ISSUES, changelog) must be true against the code.

**The native app's bench comes last** (`docs/decisions/D-20261223-native-build-before-bench.md`). A spec gate that is a bench, a school PC or a Rule §2 sign-off holds the first release, not your work. Prove everything that can be proven without hardware and list exactly what only the bench can show. A value a bench measures gets today's product value or a careful design value, one named constant in one place, and an entry in `native/bench/unmeasured.json` (created by B09). A new safety stop on the arm is never added unless your brief names it; report it.

**Repository.** German for students with real umlauts, English for us. Licence headers as CLAUDE.md says. Fake tokens as `'hf_' + 'a' * 34`. No project or person name in a web search. The smallest change that is right in the long run: no spare option, no layer without a second user, no comment that repeats the code; reuse what `native/` has.

**Never:** a push, merge, rebase, branch switch, bare `git stash`, reset of shared work, `--no-verify`, a broad `pkill` (one ended other agents' programs on 2026-12-24); credentials, and anything that prints them: no process list with its environment (`ps e`, `ps eww`), no `env`, `printenv` or `set` (one of those wrote a deploy token into a session's record on the same day); a workflow file, unless your brief names it; an image that carries the project's or a person's name; a Docker volume deleted.

**The owner's Mac.** Several agents share it. Run suites in parallel parts, at most four at once; no load loop without a timeout and a `trap`/`finally`; before you report, `ps` shows nothing of yours. A timing that fails once is repeated alone. `/private/tmp` is emptied by a restart: notes and evidence go to `docs/plans/<date>-<package>/` in your own worktree (gitignored), and the builder commits often. Known red here: `pwsh` crashes (exit 139): 8 in `test_stack_lock`, 7 workflow fences, 107 installer tests; `test_native_bench_*` only in one process with other suites. Every other red is yours to explain. CI's Python: `~/edubotics-tools/ci-venv-3.12/bin/python`; the native one: `bash native/packaging/make_dev_venv.sh` in your own worktree, never another worktree's.

**Both Pythons**, 3.13 (native) and 3.12 (CI), for every suite you touch. **Before you report, also the fences that three packages in a row had not run:** every `robotis_ai_setup/tests/test_native_*.py`, one process per file (`test_native_reference_paths.py` above all: a path into today's product comes from `native/protocol/reference_paths.py`, never spelled by hand), and your own new test files one at a time on an interpreter without a `.pth`: GitHub's machines and the installed app have no helper folders. Every timeout is at least twice the measured worst case on the slowest runner; owner-decided performance bars are never loosened.

**The record and the message.** The full record goes into a file (`report.md`, `findings.md`) with no length limit: nothing found or left out may be missing there, because nobody else will look again. Your final message is a short summary in plain English that names that file. Never drop a point to stay short.

## 2. The builder

1. **Understand first.** In `notes.md`, before any code: the problem in your own words; every way it can fail in a classroom; at least two alternatives with primary sources (how mature products solve it) and why one wins. If something beats the spec, say so before you build it; never switch silently.
2. **The trace, so that nothing is missed.** `trace.md` is a table with one row for EVERY requirement: each sentence of the package text that demands something (summary, rules, acceptance, defaults), each line of the appendix sections and invariants your brief names, each duty an earlier package left to this one in KNOWN-ISSUES or a docstring. Columns: the requirement (short quote and place), the code that does it, the test that proves it, the fault you planted that turned that test red, status. A row may say `waits: <reason>`; no row may be missing or silently dropped. Fill it as you go, not at the end.
3. **Test first.** See it red for the right reason, then green. Plant faults in your own code in every new branch; a survivor gets a test or an argument with evidence. A test must fail for a wrong implementation, and a guard must see its own planted fault in a place nobody would think of.
4. **Windows is where the students are, and you are on a Mac.** For every Windows call and every wait: Microsoft's page AND CPython's source for our version, not memory. `windows.md` lists what the Windows machine must show, with the test that shows it there and what you expect. Known traps: a thread that waits on stdin blocks DLL loads; `Popen._handle` is real there; no chmod/fork/SIGKILL (use icacls, a child process, a Job Object); a skipped test needs its row in `native/tests/platform_skips.json`; the Linux proof has no `.pth` of your venv.
5. **Seams are contracts.** A fake of a part that comes later has the exact interface of the real one and ONE contract test that will run against both. Name every value and order the next builder must keep.
6. **Memory in the same branch:** the rule file, its index row, KNOWN-ISSUES, one changelog file, the snapshot tool with `--accept`.
7. **Read your own diff as a stranger**, whole. Then write `report.md`: what is built, the trace's counts (rows, proven, waiting), measurements and the bounds from them, faults planted and killed, numbers per suite with skips, deviations with reasons, better alternatives, what is NOT proven, questions only the owner can answer.

## 3. The checker

You judge; you never edit, commit or push. Work on `git archive` copies in your own evidence folder; the tree must be the same before and after. You take all three views (correctness, does it really reach the student, what else breaks), whatever your role file says about one lens.

1. **Your own view first.** BEFORE you open the builder's notes, trace, report or tests: read the package text, the named appendices and the code at the base commit, and write `own-view.md`: your list of every requirement, your model of states and events, and your list of how this can fail or harm a student. Only then read the diff. The builder's report comes last.
2. **Completeness.** Compare your list with the diff and with `trace.md`. Every requirement without code, without a test, or with a test that cannot fail is a finding. Take a sample of at least ten trace rows and break the code yourself.
3. **Attack the logic**, not only the match with the spec: a crash at every step, two of everything, a hung or slow part, an old or damaged or locked file, a full disk, a clock jump, sleep, a killed process, a standard user, two accounts, the former version's data. Write a small model and let it walk at random against the real code where the state space is large.
4. **The design verdict.** With primary sources: is this the best reliable long-term solution? What do mature products do, what would be simpler, what will break in two years? If something is better, name it and what the change costs.
5. **Report everything you find**, also small and uncertain things: BLOCKER, MAJOR, MINOR or NIT, each CONFIRMED (with the script) or PLAUSIBLE (with what would prove it). Choosing what gets fixed is the conductor's job, not yours; a finding left out because it seemed small is lost. Do not invent any.
6. **What I did not test:** every part of the diff and every claim you did not run, with the risk and how it could be proven. An "all good" without this list is not a verdict.
7. For each serious finding name the CLASS of the fault and where else it could sit.

## 4. Fixes

- **The builder fixes.** It knows the code; it gets every finding with its script, turns the script into a red test, and fixes the cause.
- **Fix the class, not the case.** For every BLOCKER and MAJOR: name the class, search the whole package (and the product code that shares it) for siblings, fix it at the root, and fence the class with one test. The report lists the siblings looked at.
- **The same checker looks again** at every BLOCKER, MAJOR and MINOR, takes each fix out to see the test go red, and looks at the changed parts with fresh eyes for new faults. NITs and pure text are not checked again.
- **Two rounds is the limit for patching.** When the same class of fault comes back a second time, nobody patches a third time: the conductor stops, one fresh Opus agent judges the design alone, and the design is changed.
- **A finding the builder holds to be wrong** is answered with evidence, never "fixed" away; the checker rules, then the conductor.
- **The conductor writes no product code.** It merges `main`, resolves conflicts, corrects text. If it ever must touch product code or a test's meaning, that commit goes to the checker like any other.

## 5. The conductor, for every package

Every agent is started with `model: opus` and `effort: xhigh` (`docs/decisions/D-20261223-opus-only-agents.md`), in a worktree under `.claude/worktrees/` that the conductor made, with a brief that names this file first, the worktree's own rule files, the spec sections, the files that belong to another agent, and what done means. Everything whose inputs are ready and whose files nobody else holds runs at the same time; work is never held back for the usage limit (owner 2026-12-23); small related packages may share one checker, a big, safety, security, deploy or wire-contract package has its own.

**The brief** names the package text, the rule files, the files another running agent holds and what done means, and adds something extra only where the conductor knows of it: a trap, an open point, a duty an earlier package left. Where it is required or would help (a package on the arm's safety, on students' data or on what their programs may reach, on a seam between packages, or one whose text is older than the code), the conductor creates the brief with extreme precision and depth: it reads the whole text against the code at the current head, the records and the last runs, looks for errors, gaps and traps, proves each one, and only then writes them into the brief. Going deep, with zero trust and by ALL rules of this file, stays the builder's and the checker's work; a short brief never makes a rule optional.

Brief → builder → draft pull request the moment the builder's first version is complete, so that GitHub's Windows and Linux machines run WHILE the checker works → checker → fixes → re-check → the conductor's own look (trace complete? ten rows sampled, the checker's scripts run again on the final commit, the diff read) → all of GitHub green → merge → the main checkout brought to `main` → the next package.

**The seams between packages** of the native app get their own fresh checker three times, who looks only at what no package check can see: (I) after the tower check and the app window: the whole app from the click on „Umgebung starten“ to the end, against the simulated arm; (II) after Roboter Studio, the cloud runs and the sandbox: record, train, run, program, two students, a crash in each; (III) at the end, before the owner's bench: installer, update, board image and app together, every trace table, every row that waits, and the list of unmeasured values.
