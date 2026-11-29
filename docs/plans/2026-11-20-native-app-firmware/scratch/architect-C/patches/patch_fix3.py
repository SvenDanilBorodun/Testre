from _p import Doc
t = Doc('SPEC-C-appendix-tower-kit.md')
t.rep(
    r'''app (T12 and the store T18 are unchanged code, the stored file simply starts absent); and at C7-06''',
    r'''app (T12 is unchanged code; the stored `arm_check.json` simply starts absent); and at C7-06''')
t.save()
