from _p import Doc
m = Doc('SPEC-C-native-app.md')
m.rep(
    r'''| `SPEC-C-appendix-wp-phase4-5.md` (Appendix 5) | Work packages C4-00 … C5-10 in full |''',
    r'''| `SPEC-C-appendix-wp-phase4-5.md` (Appendix 5) | Work packages C4-0R, C4-00 … C5-10 in full |''')
m.save()
t = Doc('SPEC-C-appendix-tower-kit.md')
t.insert_before('## What the wrist camera', r'''**Revision 2 (2026-11-25).** No row changes. Two facts around the table did: the arm check is NOT
carried over from the WSL product (owner Q-C3: no import) — every kit runs it once more in the native
app (T12 and the store T18 are unchanged code, the stored file simply starts absent); and at C7-06
the driver files of T13 / T14 move WHOLE into `native/engine/edubotics_robot/arm_bridge/v1_driver/`
(no extraction), so the symbols named in those rows keep their module names.
''')
t.save()
