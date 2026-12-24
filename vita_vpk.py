#!/usr/bin/env python3
"""Build a PS Vita .vpk from a Game Boy / Game Boy Color ROM.

Wraps the gbrecomp static recompiler and VitaSDK:
  ROM -> generated C project -> Vita cross-build -> .vpk

Images (icon/background/startup) are optional; when supplied they are resized
to the exact LiveArea dimensions and quantized to 8-bit indexed PNG (the Vita
installer rejects 32-bit PNGs).

Only use ROMs you are legally allowed to use. Generated output contains
ROM-derived data - keep it local, do not redistribute it.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(os.environ.get("GBRECOMP_ROOT") or Path(__file__).resolve().parent.parent)

# name -> (target size, path inside the vpk)
ASSET_SPECS = {
    "icon": ((128, 128), "sce_sys/icon0.png"),
    "bg": ((840, 500), "sce_sys/livearea/contents/bg.png"),
    "startup": ((280, 158), "sce_sys/livearea/contents/startup.png"),
}

TEMPLATE_XML = """<?xml version="1.0" encoding="utf-8"?>
<livearea style="a1" format-ver="01.00" content-rev="1">
    <livearea-background>
        <image>bg.png</image>
    </livearea-background>
    <gate>
        <startup-image>startup.png</startup-image>
    </gate>
</livearea>
"""

DUP2_OLD = """#else
#include <unistd.h>
#define GB_DUP2 dup2
#define GB_FILENO fileno
#endif"""

DUP2_NEW = """#else
#include <unistd.h>
#define GB_FILENO fileno
#if defined(__vita__)
static int gb_vita_dup2(int oldfd, int newfd) { (void)oldfd; (void)newfd; return 0; }
#define GB_DUP2 gb_vita_dup2
#else
#define GB_DUP2 dup2
#endif
#endif"""


def log(message: str) -> None:
    print(f"[vita-vpk] {message}", flush=True)


def die(message: str) -> "NoReturn":
    print(f"[vita-vpk] error: {message}", file=sys.stderr, flush=True)
    raise SystemExit(1)


def sanitize_vpk_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_.")
    return cleaned or "port"


def cmake_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def derive_title_id(title: str) -> str:
    digest = hashlib.sha1(title.encode("utf-8")).hexdigest().upper()
    body = re.sub(r"[^A-Z0-9]", "", digest)[:5].ljust(5, "0")
    return "GBVK" + body


def cover_resize(im, size):
    from PIL import Image

    tw, th = size
    w, h = im.size
    scale = max(tw / w, th / h)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    im = im.resize((nw, nh), Image.LANCZOS)
    left = (nw - tw) // 2
    top = (nh - th) // 2
    return im.crop((left, top, left + tw, top + th))


def process_image(src: Path, size, dst: Path) -> None:
    from PIL import Image

    dst.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(src).convert("RGB")
    im = cover_resize(im, size)
    quant = im.quantize(256, method=Image.MEDIANCUT, dither=Image.FLOYDSTEINBERG)
    quant.save(dst, optimize=True)


def prepare_assets(args, project_dir: Path):
    """Returns (file_entries, has_template). file_entries: list[(abs_src, vpk_dest)]."""
    entries = []
    present = {}
    for key, ((tw, th), dest) in ASSET_SPECS.items():
        src = getattr(args, key)
        if not src:
            continue
        src = Path(src).expanduser().resolve()
        if not src.is_file():
            die(f"{key} image not found: {src}")
        dst = project_dir / "vita" / dest
        process_image(src, (tw, th), dst)
        log(f"{key}: {src.name} -> {dest} ({tw}x{th})")
        entries.append((dst, dest))
        present[key] = True

    has_template = present.get("bg") and present.get("startup")
    if has_template:
        template = project_dir / "vita" / "sce_sys/livearea/contents/template.xml"
        template.write_text(TEMPLATE_XML)
        entries.append((template, "sce_sys/livearea/contents/template.xml"))
    elif present.get("bg") or present.get("startup"):
        log("note: template.xml needs both bg and startup images; one is missing, so "
            "the LiveArea template is skipped (only icon0 will be used).")
    return entries


def patch_cmake(cmake_path: Path, project_name: str, title: str, title_id: str, entries) -> None:
    text = cmake_path.read_text()

    vita_include = (
        "\n# PS Vita cross-compilation support (VitaSDK toolchain sets VITA=TRUE)\n"
        "if(VITA)\n"
        '    include("$ENV{VITASDK}/share/vita.cmake" REQUIRED)\n'
        "endif()\n"
    )
    if "include(CheckIPOSupported)" in text:
        text = text.replace("include(CheckIPOSupported)",
                            "include(CheckIPOSupported)\n" + vita_include, 1)
    else:
        text = re.sub(r"(project\([^\)]*\)\n)", r"\1" + vita_include, text, count=1)

    strip_pat = re.compile(
        r'if\(GBRECOMP_ENABLE_STRIP AND NOT MSVC AND NOT CMAKE_BUILD_TYPE')
    if strip_pat.search(text):
        text = strip_pat.sub(
            'if(GBRECOMP_ENABLE_STRIP AND NOT MSVC AND NOT VITA AND NOT CMAKE_BUILD_TYPE', text, count=1)
    else:
        log("warning: could not find the strip condition; stripping may break the Vita build")

    file_lines = "\n".join(
        f'        FILE "{src}" {dest}' for src, dest in entries)
    block = f"""
# ---------------------------------------------------------------------------
# PS Vita packaging (SELF + VPK)
# ---------------------------------------------------------------------------
if(VITA)
    set(VITA_GAME_TARGET {project_name})
    vita_create_self(port.self ${{VITA_GAME_TARGET}})
    vita_create_vpk(port.vpk {title_id} port.self
        VERSION 01.00
        NAME "{cmake_escape(title)}"
{file_lines})
endif()
"""
    text += block
    cmake_path.write_text(text)


def patch_main(main_c: Path) -> None:
    text = main_c.read_text()
    if DUP2_OLD not in text:
        if "gb_vita_dup2" in text:
            return
        log(f"warning: dup2 shim could not be applied to {main_c.name}")
        return
    main_c.write_text(text.replace(DUP2_OLD, DUP2_NEW, 1))


def run(cmd, cwd=None, env=None) -> None:
    log("$ " + " ".join(str(c) for c in cmd))
    result = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env)
    if result.returncode != 0:
        die(f"command failed ({result.returncode}): {' '.join(str(c) for c in cmd)}")


def which_tool(name: str, explicit, extra_paths):
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file():
            die(f"{name} not found at {p}")
        return str(p)
    found = shutil.which(name)
    if found:
        return found
    for base in extra_paths:
        cand = Path(base) / name
        if cand.is_file():
            return str(cand)
    die(f"{name} not found on PATH (pass --{name} or install it)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Build a PS Vita .vpk from a Game Boy / Game Boy Color ROM.")
    ap.add_argument("rom", help="path to a .gb / .gbc ROM you are allowed to use")
    ap.add_argument("--title", help="application title (bubble name)")
    ap.add_argument("--vpk-name", help="output vpk file name (without .vpk)")
    ap.add_argument("--title-id", help="9-char Vita title id (default: derived)")
    ap.add_argument("--icon", help="128x128 bubble icon source image")
    ap.add_argument("--bg", help="840x500 LiveArea background source image")
    ap.add_argument("--startup", help="280x158 LiveArea startup image")
    ap.add_argument("--out-dir", default="vita_out", help="where the .vpk is written")
    ap.add_argument("--work-dir", help="working directory (default: a temp dir)")
    ap.add_argument("--gbrecomp", help="path to the gbrecomp binary")
    ap.add_argument("--runtime-dir", help="runtime snapshot to embed")
    ap.add_argument("--vitasdk", help="path to VitaSDK (default: $VITASDK)")
    ap.add_argument("--cmake")
    ap.add_argument("--ninja")
    ap.add_argument("--build-type", default="Release")
    ap.add_argument("--opt-level", default="3", choices=["0", "1", "2", "3"],
                    help="optimization level for generated ROM sources (default: 3)")
    ap.add_argument("--ipo", action="store_true",
                    help="enable LTO/IPO (slower build, slightly smaller/faster binary)")
    ap.add_argument("--no-build", action="store_true", help="generate and patch only")
    ap.add_argument("--keep", action="store_true", help="keep the working directory")
    args = ap.parse_args(argv)

    rom = Path(args.rom).expanduser().resolve()
    if not rom.is_file():
        die(f"ROM not found: {rom}")

    gbrecomp = which_tool("gbrecomp", args.gbrecomp,
                          [REPO_ROOT / "build/bin"])
    runtime_dir = Path(args.runtime_dir).expanduser().resolve() if args.runtime_dir else REPO_ROOT / "runtime"
    if not (runtime_dir / "src").is_dir():
        die(f"runtime snapshot not found: {runtime_dir}")

    title = args.title or rom.stem
    vpk_name = sanitize_vpk_name(args.vpk_name or title)
    title_id = (args.title_id or derive_title_id(title)).upper()
    if not re.fullmatch(r"[A-Z0-9]{9}", title_id):
        die(f"title id must be 9 uppercase alphanumeric characters: {title_id}")

    vitasdk = Path(args.vitasdk or os.environ.get("VITASDK") or
                   Path.home() / "vitasdk").expanduser()
    if not (vitasdk / "share/vita.toolchain.cmake").is_file():
        die(f"VitaSDK not found at {vitasdk} (set VITASDK or --vitasdk)")

    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    work = Path(args.work_dir).expanduser().resolve() if args.work_dir else None
    if work is None:
        import tempfile
        work = Path(tempfile.mkdtemp(prefix="vita-vpk-"))
    work.mkdir(parents=True, exist_ok=True)

    log(f"ROM:     {rom}")
    log(f"Title:   {title}  ({title_id})")
    log(f"VPK:     {vpk_name}.vpk")
    log(f"Work:    {work}")

    project_dir = work / vpk_name
    if project_dir.exists():
        shutil.rmtree(project_dir)

    run([gbrecomp, rom, "--output", project_dir, "--runtime-dir", runtime_dir])

    cmake_path = project_dir / "CMakeLists.txt"
    if not cmake_path.is_file():
        die(f"gbrecomp did not produce {cmake_path}")
    m = re.search(r"project\(\s*([^\s\)]+)", cmake_path.read_text())
    if not m:
        die("could not determine project name from generated CMakeLists.txt")
    project_name = m.group(1)

    main_cs = sorted(project_dir.glob("*_main.c"))
    if not main_cs:
        die("could not find the generated main.c")
    patch_main(main_cs[0])

    entries = prepare_assets(args, project_dir)
    patch_cmake(cmake_path, project_name, title, title_id, entries)

    if args.no_build:
        log(f"generated project (not built): {project_dir}")
        return 0

    cmake = which_tool("cmake", args.cmake, [Path.home() / ".tools-venv/bin"])
    ninja = which_tool("ninja", args.ninja, [Path.home() / ".tools-venv/bin"])

    env = dict(os.environ)
    env["VITASDK"] = str(vitasdk)
    env["PATH"] = f"{vitasdk / 'bin'}{os.pathsep}" + env.get("PATH", "")

    build_dir = project_dir / "build-vita"
    run([cmake, "-G", "Ninja", "-S", project_dir, "-B", build_dir,
         f"-DCMAKE_TOOLCHAIN_FILE={vitasdk / 'share/vita.toolchain.cmake'}",
         f"-DCMAKE_MAKE_PROGRAM={ninja}",
         f"-DCMAKE_BUILD_TYPE={args.build_type}",
         f"-DGBRECOMP_GENERATED_OPT_LEVEL={args.opt_level}",
         f"-DGBRECOMP_ENABLE_IPO={'ON' if args.ipo else 'OFF'}",
         "-DCMAKE_C_FLAGS=-mcpu=cortex-a9",
         "-DCMAKE_CXX_FLAGS=-mcpu=cortex-a9"], env=env)
    run([ninja, "-C", build_dir], env=env)

    built_vpk = build_dir / "port.vpk"
    if not built_vpk.is_file():
        die(f"build finished but {built_vpk} is missing")
    final_vpk = out_dir / f"{vpk_name}.vpk"
    shutil.copyfile(built_vpk, final_vpk)

    if not args.keep and not args.work_dir:
        shutil.rmtree(work, ignore_errors=True)

    log(f"done: {final_vpk}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
