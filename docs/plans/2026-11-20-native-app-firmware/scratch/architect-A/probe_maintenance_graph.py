"""Probe (architect A, Q3/A8): what today's release.yml does for a tag on a
release/* branch, judged by the shipped test's own job-graph simulator.
Run: cd robotis_ai_setup && /opt/miniconda3/envs/lerobot/bin/python <this file>"""
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("gate", os.path.join("tests", "test_deploy_approval_gate.py"))
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
rel = (g._WF / "release.yml").read_text(encoding="utf-8")
doc = g._load(rel)
ctx = {"github.event_name": "push", "github.ref": "refs/tags/v2.41.2",
       "needs.version-preflight.outputs.maintenance": "true", **g.inputs_context(rel, {})}
res = g.simulate(doc, ctx)
must_skip = ["supabase", "trainer-image", "trainer-image-var", "cloud-api", "teacher-web"]
must_run = ["version-preflight", "docker", "installer", "pi-agent-tarball", "next-step"]
print({j: res[j] for j in must_skip + must_run})
bad = [j for j in must_skip if res[j] != "skipped"] + [j for j in must_run if res[j] != "success"]
print("PROBLEMS:", bad)
print("baseline workflow_problems():", g.workflow_problems())
