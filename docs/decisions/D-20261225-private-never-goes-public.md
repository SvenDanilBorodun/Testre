---
id: D-20261225-private-never-goes-public
date: 2026-12-25
status: accepted
decided-by: conductor
title: What was chosen as „Privat“ never goes public, and no repository is moved
supersedes:
superseded-by:
amends:
amended-by: D-20261225-private-takes-are-named
---

# What was chosen as „Privat“ never goes public, and no repository is moved

## Context
The Aufnahme form offers „Privat“ and „Öffentlich“ for any name and does not know what stands under it. Three faults followed: „Privat“ onto a dataset recorded as public left its record public; „Öffentlich“ onto lessons recorded as private and not yet online published all of them; „Privat“ onto a dataset that is public online published the lesson, and the finish card said „Privat gespeichert als“. Public stays the default (`D-20261005-aufnahme-public-default`, `D-20261215-keep-public-default`), for a private dataset cannot be trained in the cloud.

## Options
- A form that knows before the Start: it asks the robot and Hugging Face for every typed name, with its own waiting, offline and error states, on both branches. A page feature (`docs/KNOWN-ISSUES.md`).
- The recorder refuses „Privat“ onto a public dataset at the Start, as it refuses one of another camera window, and the upload holds back what got past it.
- Move the repository to private: other people's trainings and links read it, and nobody asked for it.

## Decision
The conductor's, on the builder's proposal. It is not the owner's own answer. As long as nothing of a dataset is online, the strictest known choice holds for all of it. A dataset that is public on Hugging Face stays public: a Start with „Privat“ onto it is refused, when the upload is on, with one question of at most five seconds; without an answer it records, and the upload sends nothing into a public repository. What is made of datasets (merge, split, copy, a rescued backup) is private as soon as one source is known to be; unknown stays unknown. The finish card says what happened. No repository is ever moved from one to the other by the product.

## Consequences
„Öffentlich“ onto a dataset with earlier private lessons gives a private one, which the cloud cannot train; the card says why. The way out is the repository's settings on huggingface.co. Held in `robotis_ai_setup/tests/test_data_manager_d14.py` (`PrivateNeverGoesPublic`) and `robotis_ai_setup/tests/test_hub_sync_upload.py`. Reopened by: the upload dialog or the form gets a switch that knows the dataset, or the cloud can train private datasets.
