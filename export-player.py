#!/usr/bin/env python3
# plays an animation exported with 3d-to-cli, only needs python
# copy it in your project or write your own player
# frames is the list of images in order, each image is height lines of colored text separated by \n
# only play files you trust or checked with 3d-to-cli --verify-export
import os
import sys
import json
import time

if os.name == "nt":
    os.system("")  # turns on ansi colors in the windows console


def play(path):
    with open(path, encoding="utf-8") as f:
        anim = json.load(f)
    height, frames, delay = anim["height"], anim["frames"], 1 / anim["fps"]

    sys.stdout.write("\n" * height + "\x1b[?25l")  # make room and hide the cursor
    try:
        while True:
            for frame in frames:
                sys.stdout.write("\x1b[%dF" % height + frame + "\n")  # back up to the top then draw
                sys.stdout.flush()
                time.sleep(delay)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\x1b[0m\x1b[?25h")  # cursor back
        sys.stdout.flush()


if __name__ == "__main__":
    play(sys.argv[1])
