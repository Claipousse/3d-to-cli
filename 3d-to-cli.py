#!/usr/bin/env python3
# spins the 3d model from model/ in the terminal, or exports the animation to a json file
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
VENV = os.path.join(HERE, ".venv")
WINDOWS = os.name == "nt"

# restart with the venv python if launched with another one
python = os.path.join(VENV, "Scripts", "python.exe") if WINDOWS else os.path.join(VENV, "bin", "python")
if os.path.exists(python) and os.path.normcase(os.path.realpath(sys.prefix)) != os.path.normcase(os.path.realpath(VENV)):
    command = [python, os.path.realpath(__file__)] + sys.argv[1:]
    if WINDOWS:  # no real exec on windows, run it and pass the exit code along
        import signal
        import subprocess
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # ctrl c is for the child
        sys.exit(subprocess.call(command))
    os.execv(python, command)

import re
import json
import time
import math
import runpy
import shutil
import logging
import argparse
import numpy as np

if WINDOWS:
    os.system("")  # turns on ansi colors in the windows console

MODEL_DIR = os.path.join(HERE, "model")
EXPORT_DIR = os.path.join(HERE, "export")
PLACEHOLDER = "drop your 3d model here =)"  # windows doesnt allow colons in file names
FORMATS = ["glb", "gltf", "obj", "ply", "stl", "off"]
NB_POINTS = 200000
POINTS_PER_PIXEL = 40  # more doesnt look better, less gets noisy
LIGHT = np.array([-0.45, 0.6, 0.65]) / np.linalg.norm([-0.45, 0.6, 0.65])
COLOR_CODE = re.compile(r"\x1b\[[0-9;]*m")
README = "to play this file in a terminal, use export-player.py from the 3d-to-cli folder (or your own code if you prefer)"


class CliError(Exception):
    pass


def find_model(folder):
    if folder == MODEL_DIR and not os.path.isdir(folder):
        os.makedirs(folder)  # model/ got deleted, put it back like in the repo
        open(os.path.join(folder, PLACEHOLDER), "w").close()
    models = [f for f in sorted(os.listdir(folder)) if f.rsplit(".", 1)[-1].lower() in FORMATS]
    if len(models) > 1:
        raise CliError("multiple 3d models found (%s), keep only one in %s" % (", ".join(models), folder))
    if not models:
        raise CliError("no 3d model found in %s, supported formats are %s" % (folder, " ".join(FORMATS)))
    return os.path.join(folder, models[0])


def point_colors(mesh, faces, bary):
    # color of each point, from the texture, the vertex colors or the material
    vis, corners = mesh.visual, mesh.faces[faces]
    if vis.kind == "vertex":
        return (vis.vertex_colors[corners, :3] * bary[..., None]).sum(1)
    if vis.kind == "face":
        return vis.face_colors[faces, :3].astype(float)
    if vis.kind != "texture":
        return np.full((len(faces), 3), 200.0)

    mat = vis.material
    image = getattr(mat, "baseColorTexture", None) or getattr(mat, "image", None)
    if vis.uv is not None and image is not None:
        from trimesh.visual.color import uv_to_color
        uv = (vis.uv[corners] * bary[..., None]).sum(1) % 1
        colors = uv_to_color(uv, image)[:, :3].astype(float)
    elif "color" in vis.vertex_attributes:
        colors = (vis.vertex_attributes["color"][corners, :3] * bary[..., None]).sum(1)
    elif hasattr(mat, "baseColorFactor"):
        colors = np.full((len(faces), 3), 255.0)  # gltf, white by default
    else:
        return np.tile(mat.main_color[:3], (len(faces), 1)).astype(float)  # obj, Kd color

    if getattr(mat, "baseColorFactor", None) is not None:
        colors *= (mat.baseColorFactor[:3] / 255) ** (1 / 2.2)  # gltf colors are linear, the terminal wants srgb
    return colors


def convert(path):
    # the model becomes random points spread on its surface, each with a normal and a color
    import trimesh  # only needed here
    logging.getLogger("trimesh").setLevel(logging.CRITICAL)
    try:
        scene = trimesh.load_scene(path, process=False)
    except Exception as e:
        raise CliError("could not read %s (%s)" % (os.path.basename(path), e))

    parts = []
    for node in scene.graph.nodes_geometry:
        transform, geom = scene.graph[node]
        mesh = scene.geometry[geom]
        if isinstance(mesh, trimesh.Trimesh) and len(mesh.faces):
            tris = (mesh.vertices @ transform[:3, :3].T + transform[:3, 3])[mesh.faces]
            cross = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
            parts.append((mesh, tris, cross, np.linalg.norm(cross, axis=1)))
    total = sum(area.sum() for *_, area in parts)
    if total == 0:
        raise CliError("%s has no surface to draw" % os.path.basename(path))

    rng = np.random.default_rng(0)
    points, normals, colors = [], [], []
    for mesh, tris, cross, area in parts:
        n = round(NB_POINTS * area.sum() / total)
        if n == 0:
            continue
        faces = rng.choice(len(tris), n, p=area / area.sum())  # big faces get more points
        r = rng.random((n, 2))
        flip = r.sum(1) > 1
        r[flip] = 1 - r[flip]
        bary = np.c_[1 - r.sum(1), r]
        points.append((tris[faces] * bary[..., None]).sum(1))
        normals.append(cross[faces] / area[faces, None])
        colors.append(point_colors(mesh, faces, bary))

    # shuffled so taking the first k points gives an even subset
    order = rng.permutation(sum(len(p) for p in points))
    P, N, C = np.concatenate(points)[order], np.concatenate(normals)[order], np.concatenate(colors)[order]
    return P, N, C.clip(0, 255)


class Renderer:
    def __init__(self, P, N, C, z_up, pitch):
        if z_up:
            P, N = P[:, [0, 2, 1]] * [1, 1, -1], N[:, [0, 2, 1]] * [1, 1, -1]

        # center on the vertical axis and fit in a sphere of radius 1
        P[:, [0, 2]] -= P[:, [0, 2]].mean(0)
        P[:, 1] -= (P[:, 1].min() + P[:, 1].max()) / 2
        P /= np.linalg.norm(P, axis=1).max()

        # dark details like eyes count more, otherwise they vanish when small
        self.weights = 1 + 6 * (1 - C.mean(1) / 255) ** 2
        self.colors = C * self.weights[:, None]
        self.P, self.N = P, N

        cp, sp = math.cos(pitch), math.sin(pitch)
        self.tilt = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
        r = np.hypot(P[:, 0], P[:, 2])
        self.half_w = r.max() * 1.03
        self.half_h = (cp * abs(P[:, 1]) + abs(sp) * r).max() * 1.03

    def resize(self, lines, cols):
        self.h = lines * 2  # 2 pixels per char
        self.scale = 2 * self.half_h / self.h
        self.w = math.ceil(2 * self.half_w / self.scale)
        if self.w > cols:
            self.w = cols
            self.scale = 2 * self.half_w / cols
            self.h = math.ceil(self.half_h / self.scale) * 2
        self.nb = min(len(self.P), self.w * self.h * POINTS_PER_PIXEL)
        return self.h // 2

    def render(self, angle):
        c, s = math.cos(angle), math.sin(angle)
        rot = self.tilt @ np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        P = self.P[:self.nb] @ rot.T

        x = np.floor(P[:, 0] / self.scale + self.w / 2).astype(int)
        y = np.floor(self.h / 2 - P[:, 1] / self.scale).astype(int)
        inside = (x >= 0) & (x < self.w) & (y >= 0) & (y < self.h)
        pix = (y * self.w + x)[inside]
        depth = -P[inside, 2]
        ids = np.arange(self.nb)[inside]

        # z buffer, keep the points close to the nearest one of each pixel
        zbuf = np.full(self.w * self.h, np.inf)
        np.minimum.at(zbuf, pix, depth)
        front = depth < zbuf[pix] + self.scale
        pix, ids = pix[front], ids[front]

        # normals facing away get flipped so both sides are lit
        N = self.N[ids] @ rot.T
        N[N[:, 2] < 0] *= -1
        shade = 0.45 + 0.6 * np.maximum(N @ LIGHT, 0)

        size = self.w * self.h
        weight = np.bincount(pix, self.weights[ids], size)
        rgb = np.stack([np.bincount(pix, self.colors[ids, k] * shade, size) for k in range(3)], 1)
        rgb = rgb / np.maximum(weight, 1e-9)[:, None]
        rgb = (255 * (rgb / 255) ** 0.85).clip(0, 255).astype(int)  # bit brighter
        return (weight > 0).reshape(self.h, self.w), rgb.reshape(self.h, self.w, 3)

    def frame(self, angle):
        # each char is 2 pixels, ▀ with the top one as text color and the bottom one as background
        hit, rgb = self.render(angle)
        lines = []
        for row in range(0, self.h, 2):
            line, last = "", None
            for col in range(self.w):
                up, down = hit[row, col], hit[row + 1, col]
                if up and down:
                    code, char = "\x1b[38;2;%d;%d;%dm\x1b[48;2;%d;%d;%dm" % (*rgb[row, col], *rgb[row + 1, col]), "▀"
                elif up:
                    code, char = "\x1b[49m\x1b[38;2;%d;%d;%dm" % tuple(rgb[row, col]), "▀"
                elif down:
                    code, char = "\x1b[49m\x1b[38;2;%d;%d;%dm" % tuple(rgb[row + 1, col]), "▄"
                else:
                    code, char = "\x1b[49m", " "
                if code != last:  # no need to resend the same colors
                    line += code
                    last = code
                line += char
            lines.append(line + "\x1b[0m")
        return "\n".join(lines)


def make_frames(renderer, args):
    # one full turn, more frames when it spins slowly, capped so it stays reasonable
    n = 1 if args.speed == 0 else min(720, max(1, round(2 * math.pi / abs(args.speed) * args.fps)))
    step = math.copysign(2 * math.pi / n, args.speed)
    return [renderer.frame(i * step) for i in range(n)]


def animate(renderer, args):
    out = sys.stdout.buffer
    out.write(b"\x1b[?25l" + (b"\x1b[?1049h" if args.center else b""))  # hide the cursor, -c gets its own screen like htop
    size, lines, i = None, 0, 0
    try:
        while True:
            if shutil.get_terminal_size() != size:
                # new terminal size, checked every frame cause its cheap and works on every os
                if lines or args.center:
                    out.write(b"\x1b[2J\x1b[H")  # old frame is garbage after a resize, -c starts on a clean screen
                size = shutil.get_terminal_size()
                cols, rows = size
                lines = renderer.resize(min(args.height, max(rows - 1, 2)), cols)
                pad = " " * ((cols - renderer.w) // 2) if args.center else ""
                frames, i = [pad + f.replace("\n", "\n" + pad) for f in make_frames(renderer, args)], 0
                if args.center:
                    prefix = "\x1b[H" + "\n" * ((rows - lines) // 2)  # top left then down to the middle
                else:
                    prefix = "\x1b[%dF" % lines  # back up to the top of the previous frame
                    out.write(b"\n" * lines)  # make room for the frame

            out.write((prefix + frames[i % len(frames)] + "\n").encode())
            out.flush()
            i += 1
            time.sleep(1 / args.fps)
    except KeyboardInterrupt:
        pass
    finally:
        out.write(b"\x1b[0m\x1b[?25h" + (b"\x1b[?1049l" if args.center else b""))  # -c gives the old screen back
        out.flush()


def export(renderer, args):
    name = os.path.basename(args.export)
    if name.endswith(".json"):
        name = name[:-5]  # .json gets added anyway, avoids name.json.json
    if not name:
        raise CliError("export name is empty")
    path = os.path.join(EXPORT_DIR, name + ".json")
    lines = renderer.resize(args.height, 10 ** 6)  # no terminal involved so no width limit
    frames = make_frames(renderer, args)

    anim = {"readme": README, "width": renderer.w, "height": lines, "fps": args.fps, "frames": frames}
    os.makedirs(EXPORT_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("{" + json.dumps(anim, ensure_ascii=False, indent=0)[2:])  # readme on the 1st line
    print("saved %s, %d frames of %dx%d" % (path, len(frames), renderer.w, lines))


def verify_export(name):
    path = name if os.path.exists(name) else os.path.join(EXPORT_DIR, name if name.endswith(".json") else name + ".json")
    with open(path, encoding="utf-8") as f:
        anim = json.load(f)

    # only colors and blocks allowed, any other escape code could mess with the terminal
    line = re.compile("[▀▄ ]{%d}" % anim["width"])
    if not anim["frames"]:
        raise CliError("%s has no frames" % path)
    for n, frame in enumerate(anim["frames"], 1):
        rows = COLOR_CODE.sub("", frame).split("\n")
        if len(rows) != anim["height"] or not all(line.fullmatch(r) for r in rows):
            raise CliError("frame %d is broken, wrong size or unexpected characters" % n)
    print("%s looks good, %d frames of %dx%d" % (path, len(anim["frames"]), anim["width"], anim["height"]))

    # then play it with the player people get, so it gets tested too
    runpy.run_path(os.path.join(HERE, "export-player.py"))["play"](path)


def main():
    parser = argparse.ArgumentParser(add_help=False, description="spins the 3d model from the model folder in the terminal, the folder must hold only one 3d model, with several it wont start, textures and mtl files next to an obj are fine")
    parser.add_argument("-H", "--height", type=int, default=18, metavar="N", help="height in terminal lines, default 18")
    parser.add_argument("-s", "--speed", type=float, default=1.0, metavar="X", help="rotation speed, negative spins the other way, 0 stays still, default 1")
    parser.add_argument("-p", "--pitch", type=float, default=0.12, metavar="X", help="camera tilt in radians, default 0.12")
    parser.add_argument("-f", "--fps", type=float, default=25, metavar="N", help="frames per second, default 25")
    parser.add_argument("-c", "--center", action="store_true", help="center the model on its own screen like htop, ctrl c gives the terminal back as it was, only for the live display, exports stay as they are")
    parser.add_argument("-z", "--z-up", action="store_true", help="use it if the model lies on its side, common with stl files")
    parser.add_argument("-d", "--dir", default=MODEL_DIR, metavar="PATH", help="folder to read the model from, default is the model folder next to the script")
    parser.add_argument("-e", "--export", metavar="NAME", help="save one full turn as NAME.json in the export folder instead of showing it, .json is added for you, height speed fps pitch and z up are baked in, play it in your own tool with export-player.py")
    parser.add_argument("-vE", "--verify-export", metavar="FILE", help="check that an exported file is valid then play it with export-player.py, a name from the export folder is enough")
    parser.add_argument("-h", "--help", action="help", help="show this help and quit")
    args = parser.parse_args()

    if args.verify_export is not None:
        return verify_export(args.verify_export)  # no model needed for that one
    renderer = Renderer(*convert(find_model(args.dir)), args.z_up, args.pitch)
    if args.export is not None:
        export(renderer, args)
    else:
        animate(renderer, args)


if __name__ == "__main__":
    try:
        main()
    except CliError as e:
        sys.exit("error: %s" % e)
