#!/usr/bin/env python3
"""Merge farm frame downloads into one sequence, list missing frames, mux the final film.

Only needs Python 3 (no Blender); ffmpeg for the video step.

    python tools/farm_merge.py worker1.zip worker2.zip            # collect + report gaps
    python tools/farm_merge.py some/folder other.zip --video      # ... and build ausschuss.mp4

Inputs may be zip files or folders (searched recursively, nested zips too). The frame number is the
last group of digits in each file name, so the farm's naming does not matter. Every frame is checked
(PNG signature + IEND chunk, i.e. not truncated); broken files count as missing. Frames are written as
render/film/f_00001.png ... (option --out). Running it again with more downloads simply adds them.

Missing frames are printed as ranges ("From/To" for a second farm job) and written to
render/film/missing.txt. --video refuses while frames are missing; --fill-gaps repeats the previous
frame instead (for a quick look only).
"""
import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIRST, LAST, FPS = 1, 6857, 24
EXTS = (".png", ".jpg", ".jpeg", ".exr", ".tif", ".tiff")
PNG_SIG = b"\x89PNG\r\n\x1a\n"


def frame_no(name):
    base = os.path.splitext(os.path.basename(name))[0]
    m = re.findall(r"\d+", base)
    return int(m[-1]) if m else None


def png_ok(data):
    return data[:8] == PNG_SIG and b"IEND" in data[-16:]


def valid(name, data):
    if not data:
        return False
    if name.lower().endswith(".png"):
        return png_ok(data)
    return len(data) > 1024


def sources(path):
    """Yield (name, bytes-getter) for every image inside a folder or zip (recursively)."""
    if os.path.isdir(path):
        for d, _, files in os.walk(path):
            for f in sorted(files):
                p = os.path.join(d, f)
                if f.lower().endswith(".zip"):
                    yield from sources(p)
                elif f.lower().endswith(EXTS):
                    yield p, (lambda p=p: open(p, "rb").read())
    elif zipfile.is_zipfile(path):
        yield from zip_sources(zipfile.ZipFile(path), path)
    elif path.lower().endswith(EXTS):
        yield path, (lambda: open(path, "rb").read())
    else:
        print(f"  skipped (not a folder/zip/image): {path}")


def zip_sources(z, label):
    for info in z.infolist():
        n = info.filename
        if info.is_dir():
            continue
        if n.lower().endswith(".zip"):
            yield from zip_sources(zipfile.ZipFile(io.BytesIO(z.read(n))), f"{label}/{n}")
        elif n.lower().endswith(EXTS):
            yield f"{label}:{n}", (lambda n=n: z.read(n))


def ranges(nums):
    out, start, prev = [], None, None
    for n in nums:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append((start, prev))
            start = prev = n
    if start is not None:
        out.append((start, prev))
    return out


def existing(out):
    have, ext = {}, ".png"
    if os.path.isdir(out):
        for f in os.listdir(out):
            m = re.fullmatch(r"f_(\d+)(\.\w+)", f)
            if m:
                have[int(m.group(1))] = os.path.join(out, f)
                ext = m.group(2)
    return have, ext


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="*", help="zip files or folders with rendered frames")
    ap.add_argument("--out", default=os.path.join(ROOT, "render", "film"))
    ap.add_argument("--first", type=int, default=FIRST)
    ap.add_argument("--last", type=int, default=LAST)
    ap.add_argument("--video", action="store_true", help="build the final mp4 with sound")
    ap.add_argument("--fill-gaps", action="store_true", help="with --video: repeat previous frame for gaps")
    ap.add_argument("--sound", default=None, help="soundtrack (default sound/soundtrack.wav or .ogg)")
    ap.add_argument("--mp4", default=os.path.join(ROOT, "ausschuss.mp4"))
    ap.add_argument("--crf", type=int, default=16)
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    have, ext = existing(a.out)
    added = bad = dup = outside = 0
    for inp in a.inputs:
        print(f"reading {inp} ...")
        for name, get in sources(inp):
            n = frame_no(name)
            if n is None or not (a.first <= n <= a.last):
                outside += 1
                continue
            if n in have:
                dup += 1
                continue
            data = get()
            if not valid(name, data):
                bad += 1
                print(f"  broken/truncated, ignored: {name}")
                continue
            ext = os.path.splitext(name)[1].lower()
            dst = os.path.join(a.out, f"f_{n:05d}{ext}")
            with open(dst, "wb") as fh:
                fh.write(data)
            have[n] = dst
            added += 1
    print(f"added {added}, already there {dup}, broken {bad}, outside {a.first}-{a.last}: {outside}")

    missing = [n for n in range(a.first, a.last + 1) if n not in have]
    total = a.last - a.first + 1
    print(f"frames present: {total - len(missing)} / {total}")
    miss_file = os.path.join(a.out, "missing.txt")
    if missing:
        rs = ranges(missing)
        lines = [f"{s}-{e}" if s != e else f"{s}" for s, e in rs]
        with open(miss_file, "w") as fh:
            fh.write("\n".join(lines) + "\n")
        print(f"MISSING {len(missing)} frames in {len(rs)} range(s) (also in {miss_file}):")
        for s, e in rs[:40]:
            print(f"  From {s}  To {e}   ({e - s + 1} frames)")
        if len(rs) > 40:
            print(f"  ... {len(rs) - 40} more ranges")
        if len(rs) > 1:
            print(f"  one job covering all gaps: From {missing[0]} To {missing[-1]}")
    elif os.path.exists(miss_file):
        os.remove(miss_file)

    if not a.video:
        return 0 if not missing else 1
    if missing and not a.fill_gaps:
        print("not building the video while frames are missing (use --fill-gaps for a rough cut)")
        return 1

    seq_dir = a.out
    if missing:
        seq_dir = os.path.join(a.out, "_filled")
        shutil.rmtree(seq_dir, ignore_errors=True)
        os.makedirs(seq_dir)
        prev = None
        for n in range(a.first, a.last + 1):
            src = have.get(n, prev)
            if src is None:
                src = have[min(have)]
            prev = src
            dst = os.path.join(seq_dir, f"f_{n:05d}{os.path.splitext(src)[1]}")
            try:
                os.link(src, dst)
            except OSError:
                shutil.copyfile(src, dst)

    sound = a.sound
    if not sound:
        for cand in ("soundtrack.wav", "soundtrack.ogg"):
            p = os.path.join(ROOT, "sound", cand)
            if os.path.exists(p):
                sound = p
                break
    ffmpeg = shutil.which("ffmpeg")
    cmd = [ffmpeg or "ffmpeg", "-y", "-framerate", str(FPS), "-start_number", str(a.first),
           "-i", os.path.join(seq_dir, f"f_%05d{ext}")]
    if sound:
        cmd += ["-i", sound]
    cmd += ["-c:v", "libx264", "-preset", "slow", "-crf", str(a.crf), "-pix_fmt", "yuv420p",
            "-movflags", "+faststart"]
    if sound:
        cmd += ["-c:a", "aac", "-b:a", "256k", "-shortest"]
    cmd.append(a.mp4)
    if not sound:
        print("WARNING: no soundtrack found, video will be silent")
    print(" ".join(f'"{c}"' if " " in c else c for c in cmd))
    if not ffmpeg:
        print("ffmpeg not found on PATH - install it and run the command above")
        return 1
    r = subprocess.call(cmd)
    if r == 0:
        print(f"wrote {a.mp4}")
    return r


if __name__ == "__main__":
    sys.exit(main())
