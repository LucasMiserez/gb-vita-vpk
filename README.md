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
| `--opt-level` | optimization level for the recompiled ROM code (`3` default; `2` nearly as fast; `1` faster build) |
| `--ipo` | enable LTO/IPO (slower build) |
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

## Performance, audio and saves on Vita

The generated project is built with `-DCMAKE_BUILD_TYPE=Release`,
`-DGBRECOMP_GENERATED_OPT_LEVEL=3` and `-mcpu=cortex-a9`; the stock `gb-recompiled`
CMake otherwise compiles the recompiled game code at `-O1` even in a Release
build. On Pokémon Yellow this change alone made the headless core **~1.75× faster**
(1800 frames: 2.51 s → 1.42 s on the development host), which is what makes
full-speed play possible on a stock 1000 without overclocking.

Vita-specific runtime changes (in `patches/vita-runtime.patch`):

- **Audio**: 4096-sample SDL output buffer and 140 ms default audio latency, and
  the desktop "skip frame pacing when audio is starved" hack is disabled on Vita.
  This removes the constant crackling caused by audio buffer underruns. If you
  still hear crackle in a heavy scene, raise *Audio Latency (ms)* in the settings
  menu (up to ~200 ms).
- **CPU clock**: on Vita the app raises the ARM clock to the stock maximum of
  **444 MHz** if the system is set lower (333 MHz); no overclock plugin is
  required.
- **Saves**: `ux0:data` is created automatically at startup, saves use plain
  POSIX I/O on `ux0:` paths (including replacing existing files, which Vita's
  `sceIoRename` refuses to do), and battery RAM is **debounced-autosaved
  ~0.5 s after an ERAM change** so you never lose progress by closing via the
  Home menu. Saves also happen on exit and on `SDL_APP_WILLENTERBACKGROUND`.
  Diagnostics are appended to `ux0:data/gbrecomp_vita.log`.
- **Input**: **Select + Triangle** opens the settings menu (Vita has no clickable
  sticks or L/R shoulders to spare); Triangle alone cycles the palette and
  Square cycles the scaling mode.

---

## Troubleshooting

- **Install error `0x8010113D`** – almost always a 32-bit PNG. Re-save the
  LiveArea images as 8-bit indexed PNGs (the tool already does this).
- **`SDL2 not found`** – `vdpm install sdl2` in your VitaSDK.
- **No `.sav` in `ux0:data/`** – make sure you installed a build made with this
  patched runtime; older builds never created `ux0:data`. Existing bad saves from
  old builds should be deleted so the game starts fresh.
- **Still choppy** – try `--opt-level 2`, or `--ipo` for a small extra gain; some
  games fall back to the interpreter for uncovered code (check the menu's Debug
  tab for interpreter fallback hotspots).

---

## License & credits

The tooling in this repository is MIT licensed (see [LICENSE](LICENSE)).

It builds on:
- **GB Recompiled** by arcanite24 (MIT) – the static recompiler and runtime.
- **VitaSDK** – the PS Vita toolchain.
- **SDL2**, **Dear ImGui**, **Pillow**, **PySide6**.

"Game Boy", "Game Boy Color" and "PS Vita" are trademarks of Nintendo and Sony
respectively. This project is not affiliated with or endorsed by either.
