---
id: D-20261223-opus-only-agents
date: 2026-12-23
status: accepted
decided-by: owner
title: Every agent runs on Opus 5.6, builders and verifiers alike
amended-by: D-20261227-code-quality-first
---

# Every agent runs on Opus 5.6, builders and verifiers alike

## Context
Since 2026-12-22 the easier packages went to Sonnet 5.6. One pair of similar packages was compared: the Sonnet build cost about a quarter less and had two MAJOR findings in its first check, one of them a bench check that passed a servo that was not limp; the Opus build had none.

## Options
- Opus 5.6 for the harder, Sonnet 5.6 for the easier packages (before).
- Sonnet 5.6 for documentation and pictures only.
- Opus 5.6 for everything.

## Decision
Owner: „Actually make everything Opus. Make sure the implementation agents work with extreme precision and depth, and the verify agents attack the logic verifying everything to the finest detail, working with zero trust, proving we have the best possible reliable long-term solution.“

## Consequences
Every spawned agent gets the Opus model at effort xhigh. A verifier attacks the logic, not only the match with the spec, and proves by research and by running it that the solution is the best reliable long-term one, or names the better one.
