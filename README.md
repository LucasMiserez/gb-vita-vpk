# GB → PS Vita VPK

A small toolkit that turns a **Game Boy / Game Boy Color ROM** into an installable
**PS Vita `.vpk`** by driving the [GB Recompiled](https://github.com/arcanite24/gb-recompiled)
static recompiler and [VitaSDK](https://github.com/vitasdk/vdpm).

You supply a ROM and (optionally) artwork; it produces a native Vita homebrew bubble
with a working launcher icon, background, startup image and battery saves.

> Only use ROMs you are legally allowed to use. The generated projects contain
> ROM-derived data – keep them local and never redistribute them.

---

## What it does

For a single ROM it:

1. Runs `gbrecomp` to translate the ROM into portable C + an SDL2 runtime.
2. Patches the generated project for the Vita:
   - adds VitaSDK CMake packaging (`vita_create_self` / `vita_create_vpk`),
   - guards the strip step and shims a missing `dup2`,
   - (the runtime itself is patched – see [`patches/`](patches) – for Vita defaults,
     writable save paths, background autosave, a stretch toggle and a palette cycle).
3. Resizes and quantizes your artwork to the exact LiveArea dimensions
   (8-bit indexed PNG – the Vita installer rejects 32-bit PNGs).
4. Cross-compiles with VitaSDK and writes `<name>.vpk`.

Two front-ends are provided:

| File | What |
|---|---|
| `vita_vpk.py` | command-line tool |
| `vita_vpk_gui.py` | PySide6 GUI (pick ROM/art, type the name, click Build) |

---

## Requirements

- **Host:** Linux or macOS (this was developed on Arch-based Linux).
- **VitaSDK** with SDL2:
  ```sh
  git clone https://github.com/vitasdk/vdpm
  cd vdpm
  ./bootstrap-vitasdk.sh          # installs to /usr/local/vitasdk by default
  export VITASDK=/usr/local/vitasdk
  export PATH="$VITASDK/bin:$PATH"
  yes | vdpm install sdl2
  ```
- **GB Recompiled** built from source (see below).
- `cmake` (≥ 3.20), `ninja`, a C/C++ compiler.
- **Python 3** with **Pillow** (`pip install pillow`) for artwork processing.
- For the GUI: **PySide6** (`pip install PySide6`).

---

## Setup: GB Recompiled + Vita runtime patch

```sh
git clone https://github.com/arcanite24/gb-recompiled
cd gb-recompiled
git apply /path/to/gb-vita-vpk/patches/vita-runtime.patch
cmake -G Ninja -B build .
ninja -C build
```

Point the tooling at that checkout:

```sh
export GBRECOMP_ROOT=/path/to/gb-recompiled
```

(`GBRECOMP_ROOT` is only needed when running these scripts from outside the
`gb-recompiled/tools` directory; inside it, the location is detected.)

---

## Usage

### CLI

```sh
python3 vita_vpk.py "game.gb" \
  --title "Super Mario Land 2: Six Golden Coins" \
  --vpk-name sml2 \
  --icon icon.png --bg bg.png --startup startup.png \
  --out-dir vita_out
```

Useful flags:

| Flag | Meaning |
|---|---|
| `--title` | bubble / application name |
| `--vpk-name` | output file name (default: sanitized title) |
| `--title-id` | 9-char Vita title id (default: derived from the title) |
| `--icon/--bg/--startup` | optional artwork sources |
| `--out-dir` | where the `.vpk` is written (default `vita_out`) |
| `--work-dir` | working directory (default: temp dir) |
| `--no-build` | generate + patch only, don't compile |
| `--keep` | keep the working directory |
| `--vitasdk`, `--cmake`, `--ninja`, `--gbrecomp`, `--runtime-dir` | override tool paths |

### GUI

```sh
python3 vita_vpk_gui.py
```

Fill in the ROM, title, optional images and output folder, then **Build VPK** –
the build log streams live in the window.

---

## Artwork sizes

LiveArea ("a1") assets – exact size, **8-bit indexed PNG**:

| File | Size | Role |
|---|---|---|
| `icon0.png` | 128×128 | bubble icon |
| `bg.png` | 840×500 | LiveArea background |
| `startup.png` | 280×158 | startup / loading image |

The tool center-crops-and-resizes any source image to these sizes, so you can
drop in a square icon, a wide screenshot, etc. If you add your own PNGs by hand,
run `pngquant` on them:
```sh
pngquant --force --output out.png in.png
```

---

## Controls & notes

- **Select + Triangle** – settings menu (Select alone is the Game Boy Select button).
- **Triangle** – cycle the colour palette (persisted).
- **Square** – cycle scaling mode (Aspect Fit → Stretch → Pixel Perfect).
- Saves are written to `ux0:data/` (`.sav`, `.rtc`, savestates) on exit and when
  the app is sent to the background, so pressing **Home** before closing protects
  your progress.

Some games don't fully statically recompile; the runtime falls back to an
interpreter for the missed code, which can be slower. The `[ERROR] Undefined
instruction …` lines during generation are normal and do not fail the build.

---

## Troubleshooting

- **Install error `0x8010113D`** – almost always a 32-bit PNG. Re-save the
  LiveArea images as 8-bit indexed PNGs (the tool already does this).
- **`SDL2 not found`** – `vdpm install sdl2` in your VitaSDK.
- **No save file** – make sure you're on the patched runtime; saves go to
  `ux0:data/`.

---

## License & credits

The tooling in this repository is MIT licensed (see [LICENSE](LICENSE)).

It builds on:
- **GB Recompiled** by arcanite24 (MIT) – the static recompiler and runtime.
- **VitaSDK** – the PS Vita toolchain.
- **SDL2**, **Dear ImGui**, **Pillow**, **PySide6**.

"Game Boy", "Game Boy Color" and "PS Vita" are trademarks of Nintendo and Sony
respectively. This project is not affiliated with or endorsed by either.
