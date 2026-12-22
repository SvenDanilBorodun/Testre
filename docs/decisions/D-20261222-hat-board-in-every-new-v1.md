---
id: D-20261222-hat-board-in-every-new-v1
date: 2026-12-22
status: accepted
decided-by: owner
title: Every new V1 is built with the HAT board
---

# Every new V1 is built with the HAT board

## Context
The native product needs the HAT board (its own computer stops the arm when the PC fails). In its USB switch position the schematic makes it today's plain adapter, with the same USB chip, so today's software should run on it. It lists at $19 instead of $5.

## Options
- Build new arms with today's adapter and swap the board later.
- Build every new arm with the HAT board now, its switch in the USB position.

## Decision
Owner, on the recommendation „yes, once your bench check passes“: „4: yes“

## Consequences
The bench check comes first: today's software over the HAT in its USB position, read from the schematic only so far. The factory firmware opens a Wi-Fi network of its own, so each board is erased once before delivery. The adapter stays a spare part for the arms already built. No arm needs a board swap for the native product.
