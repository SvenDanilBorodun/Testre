# WP-0 — the no-rig sensitivity test (SPEC-2.41.6, D4)

Date: 2026-12-02. Image: `ghcr.io/svendanilborodun/physical-ai-server-opi:2.41.2` (digest `sha256:f5f1ceb972382109953dcdb36a37146b9df719b9e005c30792502a38cba7cca5`), LeRobot 0.5.1, CPU (torch 2.7.0+cpu). Script: `wp0/sensitivity.py`; raw per-frame values: `wp0/sensitivity.json`. Total runtime 57 s.

### Rung 3 — the public default model (simulated ALOHA, two arms)

- Rung: **3** (the default start)
- Model: `lerobot/act_aloha_sim_transfer_cube_human@27aff44aa5fdde6442ecfbb38cfa41d6a8edbd4f`
- Dataset: `lerobot/aloha_sim_transfer_cube_human@6a43d500f101255823a9d2b9dc244eeb01a2cd31` (tag `v3.0` resolved at run time)
- Robot type: `aloha`; cameras: `top`; state 14 / action 14 dims; chunk_size 100, n_action_steps 100
- Dataset fps **50**, so ONE FRAME = **20 ms** (33.3 ms on an EduBotics rig at 30 fps)
- Episodes (the first 10 episodes by index with >= 102 frames (train config names no subset)): [0, 1, 2, 3, 4, 5, 6, 7, 8, 9] of 50; in-distribution frames (the model was trained on them) understate an effect.
- `k` per episode: ep 0: [1, 17, 32, 48, 64, 79, 95, 111, 126, 142, 158, 174, 189, 205, 221, 236, 252, 268, 283, 299]; ep 1: [1, 17, 32, 48, 64, 79, 95, 111, 126, 142, 158, 174, 189, 205, 221, 236, 252, 268, 283, 299]; ep 2: [1, 17, 32, 48, 64, 79, 95, 111, 126, 142, 158, 174, 189, 205, 221, 236, 252, 268, 283, 299]; ep 3: [1, 17, 32, 48, 64, 79, 95, 111, 126, 142, 158, 174, 189, 205, 221, 236, 252, 268, 283, 299]; ep 4: [1, 17, 32, 48, 64, 79, 95, 111, 126, 142, 158, 174, 189, 205, 221, 236, 252, 268, 283, 299]; ep 5: [1, 17, 32, 48, 64, 79, 95, 111, 126, 142, 158, 174, 189, 205, 221, 236, 252, 268, 283, 299]; ep 6: [1, 17, 32, 48, 64, 79, 95, 111, 126, 142, 158, 174, 189, 205, 221, 236, 252, 268, 283, 299]; ep 7: [1, 17, 32, 48, 64, 79, 95, 111, 126, 142, 158, 174, 189, 205, 221, 236, 252, 268, 283, 299]; ep 8: [1, 17, 32, 48, 64, 79, 95, 111, 126, 142, 158, 174, 189, 205, 221, 236, 252, 268, 283, 299]; ep 9: [1, 17, 32, 48, 64, 79, 95, 111, 126, 142, 158, 174, 189, 205, 221, 236, 252, 268, 283, 299]
- Runtime: 51.6 s

| Row set | err_A median / p95 | err_B median / p95 | Δ_age median / p95 | Δ_next median / p95 | mean gain [95 % CI] |
|---|---|---|---|---|---|
| R15 | 0.00840 / 0.01541 | 0.00898 / 0.01581 | 0.00177 / 0.00813 | 0.00192 / 0.00477 | +0.000375 [+0.000123, +0.000628] |
| R50 | 0.00860 / 0.01646 | 0.00916 / 0.01763 | 0.00248 / 0.00826 | 0.00226 / 0.00500 | +0.000590 [+0.000291, +0.000878] |
| R100 | 0.00903 / 0.01609 | 0.00947 / 0.01681 | 0.00292 / 0.00773 | 0.00256 / 0.00488 | +0.000598 [+0.000326, +0.000862] |

- Simulated scene: **yes**. Action units are the dataset's (joint radians; a gripper in its own normalised unit). The model's own n_action_steps is shown above; R15 is EduBotics' n_action_steps (training_handler passes 15), R50 Cloud-Inferenz's 50-action cap.


**Reading (pre-registered, on R15): R1**; R3 ("small against the chunk's own motion", median Δ_age < median Δ_next): **yes**.
(mean gain +0.000375, CI [+0.000123, +0.000628], 0.1 × median err_A = 0.000840; median Δ_age 0.001773 vs median Δ_next 0.001920.)

What it says: feeding the picture one frame (20 ms) older raises the R15 error by a statistically clear but small amount, 4.5 % of the median error — below the pre-registered 10 % threshold, so the reading is R1 ("no measurable effect" in the pre-registered sense). The A/B experiment (non-goal N3) is not indicated by this model.

### Candidates tried and not used

- rung 1-2: `6550ee9e93a6@aaeb57ea1dbc5cce9a5cd8ca265d150a97fa0805` — no dataset.revision (40 hex)
- rung 1-2: `3bec5a987ad8@18a1309d56d175fa53fc9eff7c1ec1aaa40c96f9` — no dataset.revision (40 hex)
- rung 1-2: `c2a031b49966@6477f6ca9a53ea62317f95d65b05ab7fd32db59a` — no dataset.revision (40 hex)
- rung 1-2: `6ec48e0f89a0@5bbce034a18681d77c8eb53ecc61417b802816f8` — no dataset.revision (40 hex)
- rung 1-2: `cc4eaa16c32e@fd8d2c3e3caf79db7b00bf19d91d8b7ed63a7b70` — no dataset.revision (40 hex)
- rung 1-2: `ac25845f8b50@55e68f5ad2b846091821c3179dbc5964dc4944ec` — no dataset.revision (40 hex)
- rung 1-2: `05653aa0a08a@40c82917fe7c9a88db4758947448223de759b738` — no dataset.revision (40 hex)
- rung 1-2: `b2acbf28cca0@7a58f95952339811a88db107e4df7cb929a0d229` — no dataset.revision (40 hex)
- rung 1-2: `e9284c805891@81e4219712c918b2335ed4ca18ce137c817e3f8d` — no dataset.revision (40 hex)
- rung 1-2: `f741cb157e03@3a991927748fbc3116610fabe2a1dab0c81448e0` — no dataset.revision (40 hex)
- rung 1-2: `20d740be188b@0dc1b12b1fe688743fdd35c78222761d9ba40fb2` — no dataset.revision (40 hex)
- rung 1-2: `1d6f6ad60840@21c7d43a2a4c67e9d7285413aa97abf9c4f9fba7` — no dataset.revision (40 hex)
- rung 1-2: `ec26f4610003@d84e742e0dc315d13d0085591b883bf875fcc4b4` — no dataset.revision (40 hex)
- rung 1-2: `9e84a8128fc2@fec10e83b58158e47bf7773e66fc932f731678f2` — no dataset.revision (40 hex)

### Rungs skipped

- rung 3b: only run when rung 3 does not load
- rung 0: the owner named no model when WP-0 ran (D13 (a): skipped)
- rungs 1-2: no readable model met the selection rule (see the list above: none names a 40-hex dataset.revision, which the managed pipeline writes only since it pins the dataset revision). The namespace was listed anonymously (no token on the build machine): only public models are visible.

### What this decides

Nothing: WP-0 informs (D4, SPEC-2.41.6 WP-0). Under every reading WP-3c merges with `grid`, because `grid` makes training match inference whatever the sensitivity; no reading argues for `phase`. The default model is a simulated two-arm ALOHA policy at 50 fps, so it informs about ACT's sensitivity in general and does not measure an EduBotics rig (one frame there is 33.3 ms at 30 fps). A repeat run with the same revisions reproduces every number of `wp0/sensitivity.json` within 1e-5.

