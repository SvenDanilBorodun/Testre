#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Makes the V1's pictures of the student app, into physical_ai_manager/public/robots/ (or --out):

  rec-warmup-v1_studio.webp   Aufnahme, Aufwärmen: both arms in the Grundstellung
  rec-reset-v1_studio.webp    Aufnahme, Zurücksetzen: both arms go back there, 24 frames side by side
  collision-v1_studio.webp    the collision window: the claw at an obstacle, and where that belongs
  glyphs.png                  its fifth cell, the V1's leader; the other four stay as they are

  python3 v1_pictures.py --leader <build folder of the leader arm> --chrome <chrome-headless-shell>

It prints what src/components/icons/robotAssets.js has to say of them. Needs Pillow, numpy, `npm ci` in physical_ai_manager
and a Chromium, which draws on the processor. The same Chromium makes the same bytes.

The follower is public/v1-urdf. The leader's CAD is not in this repository: its build folder holds the triangles of every
body and the places of its axes (work/, made by its make.sh)."""
import argparse
import http.server
import importlib.util
import io
import json
import math
import subprocess
import sys
import tempfile
import threading
from base64 import b64decode
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1] / "physical_ai_tools"
APP = TOOLS / "physical_ai_manager"
SERVER = TOOLS / "physical_ai_server" / "physical_ai_server"



def module(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    found = sys.modules[path.stem] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


V1 = module(SERVER / "robot_profiles.py").ROBOT_PROFILES["v1_studio"]
HOME, OPEN, JOINTS = V1.home_joints_rad, V1.gripper_open_rad, V1.joint_names
TABLE = {"color": 0x504C47, "roughness": 0.9}
VIEW = {"size": [1000, 640], "camera": [1.15, 0.42], "air": 0.03}
FOLLOWER = {"url": "/v1/v1.urdf", "yaw": math.pi, "paint": "follower", "accent": ["right_finger", "left_finger"]}
LEADER = {"url": "/leader/leader.urdf", "yaw": 0, "paint": "leader", "accent": ["handle", "lever"]}
IN_ITS_HOLDER = {**LEADER, "url": "/leader/in_its_holder.urdf"}
BESIDE = [-0.28, 0.34]                  # the leader stands to the right of the robot: the tower is on its left


def leader_urdf(build, urdf_file, shown):
    """The leader as a URDF like the V1's own: the same joints under the same names, so one pose is the pose of both.
    `shown`: the first letters of the bodies in it (1 to 7 its parts, 8 its holder, S servos, H and I their horns)."""
    info = json.loads((build / "work" / "info.json").read_text())
    axes = module(build / "scripts" / "kin.py").AXES
    links = ["base", "shoulder", "upper_arm", "forearm", "wrist", "handle", "lever"]
    origins = [np.zeros(3)] * 2 + [np.array(info["axes"][a]) for a in ("J2", "J3", "J4", "J4", "J6")]
    urdf = ['<robot name="leader">']
    for body, link in enumerate(links):
        triangles = [z[f"v{k[1:]}"][z[k]] for part, on in {**info["body"], "8_holder": 0}.items() if on == body and part[0] in shown
                     for z in [np.load(build / "work" / f"{part}.npz")] for k in z.files if k[0] == "t"]
        stl = np.zeros(sum(map(len, triangles)), dtype=[("normal", "<f4", 3), ("at", "<f4", (3, 3)), ("more", "<u2")])
        stl["at"] = (np.concatenate(triangles) - origins[body]) / 1000
        mesh = urdf_file.with_name(f"{urdf_file.stem}_{link}.stl")
        mesh.write_bytes(bytes(80) + np.uint32(len(stl)).tobytes() + stl.tobytes())
        urdf.append(f'<link name="{link}"><visual><geometry><mesh filename="{mesh.name}"/></geometry></visual></link>')
    for body, joint in enumerate(JOINTS, start=1):
        at, axis = (origins[body] - origins[body - 1]) / 1000, axes[body - 1]
        urdf.append(f'<joint name="{joint}" type="revolute"><parent link="{links[body - 1]}"/><child link="{links[body]}"/>'
                    f'<origin xyz="{at[0]} {at[1]} {at[2]}"/><axis xyz="{axis[0]} {axis[1]} {axis[2]}"/>'
                    '<limit lower="-3.2" upper="3.2" effort="1" velocity="1"/></joint>')
    urdf_file.write_text("\n".join(urdf + ["</robot>"]))


def claw_down(x, y, z, roll=0.0):
    """The robot's own way to a point on its table (x forward, y left)."""
    joints = module(SERVER / "workflow" / "v1_ik.py").V1IKSolver().solve((x, y, z), roll=roll)
    if joints is None:
        raise SystemExit(f"the V1 does not reach ({x}, {y}, {z})")
    return joints


def pose(joints, claw):
    return dict(zip(JOINTS, [*map(float, joints), claw]))


def scenes():
    both = {**VIEW, "arms": {"follower": FOLLOWER, "leader": {**LEADER, "at": BESIDE}},
            "blocks": [{"size": [0.76, 0.008, 0.56], "at": [-0.04, -0.004, 0.155], **TABLE}]}
    feet = {"leader": {"at": [BESIDE[0], 0, BESIDE[1]]}, "follower": {"at": [0, 0, 0]}}
    # Aufwärmen: nothing moves. Let go, the leader falls: it waits in its holder, which is the Grundstellung. The hand that
    # takes it is drawn by the page, between the two rings.
    yield "warmup", {**both, "arms": {"follower": FOLLOWER, "leader": {**IN_ITS_HOLDER, "at": BESIDE}}, "frames": [pose(HOME, OPEN)],
                     "anchors": {**feet, "handle": {"arm": "leader", "link": "lever", "at": [0.03, 0, 0]}}}
    # Zurücksetzen: from where a take has ended. The follower does what the leader does, so both have one pose.
    start, frames = claw_down(0.27, 0.06, 0.07, roll=0.5), []
    for i in range(24):
        t = i / 23
        way = t * t * (3 - 2 * t)
        frames.append(pose([a + (b - a) * way for a, b in zip(start, HOME)], 0.55 + (OPEN - 0.55) * way))
    yield "reset", {**both, "frames": frames, "anchors": {"home": feet["leader"]}}    # the arm the page tells them to take back
    size, colour = [0.032, 0.05, 0.036], {"color": 0xF5A524, "roughness": 0.55}
    obstacle, belongs = [size[0] / 2, size[1] / 2, 0], [size[0] / 2 + 0.115, size[1] / 2, 0.095]
    yield "collision", {**VIEW, "arms": {"follower": FOLLOWER}, "frames": [pose(claw_down(0.20, 0, 0.012), 0.45)],
                        "blocks": [{"size": [0.56, 0.008, 0.42], "at": [0.14, -0.004, 0.06], **TABLE},
                                   {"size": size, "at": obstacle, "against": FOLLOWER["accent"], "anchor": "obstacle", **colour},
                                   {"size": size, "at": belongs, "against": FOLLOWER["accent"], "anchor": "ghost", "opacity": 0.4, **colour}]}
    yield "glyph", {"size": [512, 512], "camera": [1.1, 0.2], "air": 0.05, "glyph": True, "arms": {"leader": LEADER},
                    "frames": [pose(claw_down(0.17, 0, 0.14, roll=1.5), OPEN)]}  # turned so that both rings are seen


PAGE = b"""<!doctype html><script type="importmap">{"imports": {"three": "/npm/three/build/three.module.js",
"three/examples/": "/npm/three/examples/", "urdf-loader": "/npm/urdf-loader/src/URDFLoader.js"}}</script>
<script type="module">import('/scene.js').catch((e) => fetch('/done', {method: 'POST', body: JSON.stringify({failed: String(e.stack)})}))</script>"""


def draw(scene, leader, chrome):
    """The scene's frames as PNGs, out of a Chromium that asks this process alone."""
    folders = {"npm": APP / "node_modules", "v1": APP / "public" / "v1-urdf", "leader": leader}
    drawn, done = {}, threading.Event()

    class Answers(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            top, _, rest = self.path[1:].partition("/")
            file = folders[top] / rest if top in folders else HERE / "scene.js"
            if top in ("", "scene.json"):
                kind, body = ("application/json", json.dumps(scene).encode()) if top else ("text/html", PAGE)
            elif file.is_file():
                kind, body = "text/javascript" if file.suffix == ".js" else "application/octet-stream", file.read_bytes()
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            drawn.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(204)
            self.end_headers()
            done.set()

        def log_message(self, *_):
            pass

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 128            # a mesh for every link at once: at the usual 5 a busy Mac turns some away

    with Server(("127.0.0.1", 0), Answers) as server, tempfile.TemporaryDirectory() as profile:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = subprocess.Popen([chrome, "--headless", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                                    f"--user-data-dir={profile}", f"http://127.0.0.1:{server.server_port}/"], stderr=subprocess.DEVNULL)
        try:
            answered = done.wait(300)
        finally:
            browser.kill()
            browser.wait()
            server.shutdown()
    if not answered or "failed" in drawn:
        raise SystemExit(drawn.get("failed", "the browser gave no answer"))
    if drawn["lowest"] < -0.001:
        raise SystemExit(f"an arm is {-drawn['lowest'] * 1000:.1f} mm under the table")
    return [Image.open(io.BytesIO(b64decode(f))).convert("RGBA") for f in drawn["frames"]], drawn["anchors"]


def solid_box(image):
    return image.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()


def strip(frames, anchors, width, out, quality):
    """All frames side by side, cut to what any of them shows. Answers the row of robotAssets.js."""
    boxes = np.array([solid_box(f) for f in frames])
    x0, y0 = (int(v) for v in np.maximum(boxes[:, :2].min(0) - 3, 0))
    x1, y1 = (int(v) for v in np.minimum(boxes[:, 2:].max(0) + 3, frames[0].size))
    height = round((y1 - y0) * width / (x1 - x0))
    sheet = Image.new("RGBA", (width * len(frames), height))
    for i, frame in enumerate(frames):
        sheet.paste(frame.crop((x0, y0, x1, y1)).resize((width, height), Image.LANCZOS), (i * width, 0))
    sheet.save(out, "WEBP", quality=quality, method=6, alpha_quality=80)
    places = {name: [round((x - x0) / (x1 - x0), 4), round((y - y0) / (y1 - y0), 4)] for name, (x, y) in anchors.items()}
    return f"{out.name}: {len(frames)} frames of {width} x {height}, {out.stat().st_size} bytes, anchors {places}"


def glyph_cell(frame, sheet, index):
    """One 64 px cell: opacity is the tone (0.42 for what is turned from the light), a pixel of weight on every side."""
    cut = frame.crop(solid_box(frame))
    tone, alpha = np.array(cut.getchannel("R"), float), np.array(cut.getchannel("A"), float)
    full = np.percentile(tone[alpha > 200], 98)
    opacity = Image.fromarray((alpha * (0.42 + 0.58 * np.minimum(tone / full, 1))).astype(np.uint8))
    square = Image.new("L", (max(cut.size),) * 2)
    square.paste(opacity, ((square.width - cut.width) // 2, (square.height - cut.height) // 2))
    small = square.resize((60, 60), Image.LANCZOS).filter(ImageFilter.MaxFilter(3))
    with Image.open(sheet) as old:
        cells = Image.new("LA", (max(old.width, 64 * (index + 1)), 64), (255, 0))
        cells.paste(old, (0, 0))
    cells.paste(Image.new("LA", (64, 64), (255, 0)), (64 * index, 0))
    cells.paste(Image.merge("LA", (Image.new("L", small.size, 255), small)), (64 * index + 2, 2))
    return cells


def main():
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("--leader", type=Path, required=True)
    ask.add_argument("--chrome", required=True)
    ask.add_argument("--out", type=Path, default=APP / "public" / "robots")
    given = ask.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        leader_urdf(given.leader, Path(folder, "leader.urdf"), "1234567SHI")
        leader_urdf(given.leader, Path(folder, "in_its_holder.urdf"), "12345678SHI")
        for name, scene in scenes():
            frames, anchors = draw(scene, Path(folder), given.chrome)
            if name == "glyph":
                glyph_cell(frames[0], APP / "public" / "robots" / "glyphs.png", 4).save(given.out / "glyphs.png", optimize=True)
                continue
            file = "collision" if name == "collision" else f"rec-{name}"
            print(strip(frames, anchors, 440 if name == "collision" else 400, given.out / f"{file}-v1_studio.webp", 82 if name == "collision" else 72))


if __name__ == "__main__":
    sys.exit(main())
