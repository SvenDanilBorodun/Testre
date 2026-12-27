---
id: D-20261227-agents-without-a-guard
date: 2026-12-27
status: accepted
decided-by: owner
title: Builders and checkers have full access and no command guard
---

# Builders and checkers have full access and no command guard

## Context
Two agent types on the owner's Mac carry a guard that refuses a push, a branch switch, a hard reset and commands on production. The check of the agents' rules against Anthropic's and OpenAI's guides showed that most builders and checkers had been started without it, and that it lets four kinds of commands through which the rules forbid (a bare `git stash`, a rebase, ending programs by name, printing the environment).

## Options
- Start every agent with the guard, and let it refuse the four kinds as well.
- Start every agent with the guard as it is.
- No guard: full access.

## Decision
Owner: „No guards they have full access on mashine and outside if needed.“

## Consequences
- Agents are started without the guard. The list under „Never“ in `docs/AGENT-RULES.md` stays as the way we work, so that agents who share one Mac do not harm each other's work; every agent keeps it itself.
- What only the owner decides stays with the owner: offering an update to the schools, keys and secrets, money, deleting data, publishing something new, licences.
