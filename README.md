# 3d-to-cli

Spins a 3d model in your terminal with real colors, and exports the animation so you can use it in your own cli tool

![demo](docs/demo.gif)

## Install

Needs python 3.11 or newer

Linux and macOS
```
cd 3d-to-cli
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Windows
```
cd 3d-to-cli
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

After that just run the script with your usual python, it switches to the venv by itself

## Usage

* drop one 3d model in `model/`, only one, with several it wont start
* run `python3 3d-to-cli.py` (`py 3d-to-cli.py` on windows)
* ctrl c to stop, the last frame stays on screen

Supported formats are glb, gltf, obj, ply, stl and off

For an obj, put its `.mtl` and textures next to it, same for a gltf with its `.bin` and textures, they dont count as extra models

fbx, blend and others arent supported, convert them to glb first, blender does it for free

zip files arent read, unzip them in `model/`

If the model lies on its side, try `-z`

## Options

| option | what it does | default |
|---|---|---|
| `-H N` | height in terminal lines | 18 |
| `-s X` | rotation speed, negative spins the other way, 0 stays still | 1 |
| `-p X` | camera tilt in radians | 0.12 |
| `-f N` | frames per second | 25 |
| `-c` | center the model on its own screen like htop, ctrl c gives the terminal back as it was, not for exports | |
| `-z` | for models lying on their side, common with stl | |
| `-d PATH` | read the model from another folder | `model/` |
| `-e NAME` | export to `export/NAME.json` instead of showing it | |
| `-vE FILE` | check an export then play it | |
| `-h` | help | |

```
python3 3d-to-cli.py -H 12 -s 0.5
```

## Export

When you like what you see, run the same command with `-e`
```
python3 3d-to-cli.py -H 12 -s 0.5 -e claipousse
```

It saves one full turn in `export/claipousse.json`, the `.json` is added for you

Height, speed, fps, tilt and `-z` are baked in the file, to change them just export again

The terminal width doesnt matter when exporting, but the tool playing it needs enough room

## Use an export in your own project

Copy `export-player.py` and the json in your project, it only needs python, no numpy and no 3d model
```
python3 export-player.py claipousse.json
```

Or copy its `play` function in your code, its about 20 lines

You can also write your own player, the format is simple

* `frames` is the list of images in order
* each image is `height` lines of text separated by `\n`, `width` chars wide
* each char is 2 pixels, `▀` with the top pixel as text color and the bottom one as background, `▄` or a space when a pixel is empty
* colors are ansi truecolor codes, `ESC[38;2;R;G;Bm` for text and `ESC[48;2;R;G;Bm` for background
* to animate, print an image, wait 1/fps seconds, move the cursor back up with `ESC[{height}F` and print the next one, then loop

## Verify an export

```
python3 3d-to-cli.py -vE claipousse
```

It checks every frame has the right size and only holds colors and blocks, then plays it with `export-player.py`

Use it on json files you got from someone else before playing them, any other escape code hidden in a file could mess with your terminal

## Performance

Measured with my model `claipousse.glb` (10.7 MB, about 400k triangles) at default settings, so 157 frames of 23x18 chars

| | startup | cpu | ram | sent to the terminal |
|---|---|---|---|---|
| `3d-to-cli.py` | 0.5 s | ~0.2% of one core | ~140 MB | ~215 KB/s |
| `export-player.py` with the json | instant | ~0.1% | ~15 MB | ~215 KB/s |

The script converts the model and computes the whole turn at startup, then it just replays the frames, most of its ram is the 3d libs and the model

The exported json is 1.8 MB and playing it costs almost nothing, no 3d and no numpy, it just prints text, so in your own tool thats the way to go

What makes it heavier is the size (`-H`, the width follows so doubling it is about 4x more), the fps, and slow speeds that need more frames per turn (max 720)

Your terminal also has to draw those ~200 KB/s of colors, gpu terminals like kitty, alacritty or wezterm handle it better

## Notes

* needs a terminal with truecolor (24 bit colors), like windows terminal, iterm2, kitty, wezterm or most linux terminals, the macOS Terminal app may show wrong colors
* works on linux, macos and windows
