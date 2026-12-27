---
id: D-20261227-code-quality-first
date: 2026-12-27
status: accepted
decided-by: owner
title: The best, most reliable, clean, verified, correctly working code is the first priority of every agent
amends: D-20261223-opus-only-agents
---

# The best, most reliable, clean, verified, correctly working code is the first priority of every agent

## Context
The owner asked whether the main priority of builders and checkers is „to write the best, most reliable, clean, verified working code“, or rather the safety of the behaviour. By the text of `docs/AGENT-RULES.md` it was the first; in practice checkers spent most of their effort on crashes, pulled cables and unexpected motion, and no step of a check looked only at whether the code is simple and clean. On 2026-12-25 he had already asked what is over-engineered: the Orange Pi's new update order had grown to over 1,600 lines against one slow download and then had a serious fault of its own.

## Options
- Leave the rules as they are.
- Put the priority at the top of the rules, give the checker a step of its own for clean code, and limit when a rare case gets code.

## Decision
Owner, asked for the second: „Yes, focus is on the best, most reliable, clean, verified, correctly working code. This is the #1 priority, not the rare failures and rare behaviors.“

The same day, when the first wording of the rules asked every agent to look for what can be taken out: „They don't have to remove stuff just so the code looks simpler or is easier to read. Goal is to write the best possible, most reliable, clean code.“

## Consequences
- `docs/AGENT-RULES.md` opens with the priority in its order: it works; it is the best and most reliable way to do it, written cleanly; the arm's safety and the students' data are part of „correct“; a rare case gets code only if it is likely in a school, can move the arm unexpectedly or can lose student data, and then the most reliable cure.
- Nothing is removed or shortened only to look simpler or to read more easily; out goes what is dead, double or wrong. The number of lines is no measure.
- A checker runs the ordinary way first, reads the diff once for the quality of the code itself, and such findings count like any other. A rare case outside those three is written down and holds nothing back.
- Rule §2 and the owner's sign-offs on the arm stay as they are.
- It holds for every new package, and for a running one from its next step on; what is merged is not taken up again for it.
