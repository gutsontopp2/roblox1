#!/usr/bin/env python3
"""Cut one vertical Eclipse Short (<= 19 s) from a raw gameplay clip.

Layout: 1080x1920, blurred copy of the clip as background, gameplay
centered, big white outlined hook text near the top, optional small
CTA text in the last seconds. Audio: the clip's own recorded audio,
or a separate audio file if --audio is given.

Usage:
  python3 make_short.py --src raw/clip.mp4 --start 12 --dur 15 \
      --text "this new roblox game\nis actually insane" \
      [--cta "Eclipse on Roblox"] [--audio audio/track.mp3 --audio-start 0] \
      --out out.mp4
"""
import argparse, json, os, subprocess, sys, tempfile, textwrap

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
W, H, MAX_DUR = 1080, 1920, 19.0


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
        capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def wrap(text, width=18):
    lines = []
    for part in text.replace("\\n", "\n").split("\n"):
        lines += textwrap.wrap(part, width) or [""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--dur", type=float, default=15)
    ap.add_argument("--text", required=True)
    ap.add_argument("--cta", default="")
    ap.add_argument("--audio", default="")
    ap.add_argument("--audio-start", type=float, default=0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    font = next(f for f in FONT_CANDIDATES if os.path.exists(f))
    info = probe(a.src)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    src_len = float(info["format"]["duration"])
    dur = min(a.dur, MAX_DUR, src_len - a.start)
    if dur < 3:
        sys.exit(f"segment too short: {dur:.1f}s")

    vw, vh = int(v["width"]), int(v["height"])
    rot = str(v.get("tags", {}).get("rotate", "0"))
    if rot in ("90", "270"):
        vw, vh = vh, vw
    vertical = vh / vw >= 1.5

    tmp = tempfile.mkdtemp()
    parts = []
    lines = wrap(a.text).split("\n")
    y0 = 560 - len(lines) * 95  # block ends just above the centered gameplay
    for i, line in enumerate(lines):
        lf = os.path.join(tmp, f"hook{i}.txt")
        with open(lf, "w") as f:
            f.write(line)
        parts.append(f"drawtext=fontfile={font}:textfile={lf}:fontsize=80:fontcolor=white:"
                     f"borderw=7:bordercolor=black:x=(w-text_w)/2:y={max(y0, 120) + i * 95}")
    txt = ",".join(parts)
    cta = ""
    if a.cta:
        cta_file = os.path.join(tmp, "cta.txt")
        with open(cta_file, "w") as f:
            f.write(wrap(a.cta, 26))
        cta = (f",drawtext=fontfile={font}:textfile={cta_file}:fontsize=56:fontcolor=white:"
               f"borderw=5:bordercolor=black:x=(w-text_w)/2:y=h-420:"
               f"enable='gte(t,{max(dur - 4, 0):.2f})'")

    if vertical:
        vf = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
              f"fps=30,{txt}{cta},format=yuv420p[v]")
    else:
        vf = (f"[0:v]fps=30,split[a][b];"
              f"[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
              f"gblur=sigma=12,scale={W}:{H},eq=brightness=-0.12[bg];"
              f"[b]scale={W}:-2[fg];"
              f"[bg][fg]overlay=(W-w)/2:(H-h)/2,{txt}{cta},format=yuv420p[v]")

    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", str(a.start), "-t", f"{dur:.2f}", "-i", a.src]
    fade = f"afade=t=in:d=0.2,afade=t=out:st={max(dur - 0.6, 0):.2f}:d=0.6,loudnorm=I=-14:TP=-1.5"
    if a.audio:
        cmd += ["-ss", str(a.audio_start), "-t", f"{dur:.2f}", "-i", a.audio]
        af = f"[1:a]{fade}[aud]"
    elif has_audio:
        af = f"[0:a]{fade}[aud]"
    else:
        cmd += ["-f", "lavfi", "-t", f"{dur:.2f}", "-i", "anullsrc=r=48000:cl=stereo"]
        af = "[1:a]anull[aud]"

    cmd += ["-filter_complex", f"{vf};{af}", "-map", "[v]", "-map", "[aud]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            "-t", f"{dur:.2f}", "-movflags", "+faststart", a.out]
    subprocess.run(cmd, check=True)
    print(json.dumps({"out": a.out, "duration": round(dur, 2), "used_audio":
                      "file" if a.audio else ("clip" if has_audio else "silent")}))


if __name__ == "__main__":
    main()
