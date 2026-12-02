"""Build the edit: per narration line, which real clips play and the on-screen title. Clips are cut to exact
slot lengths with ffmpeg (slowed at most to 0.6x, then the last frame is held) so Remotion only composes."""
import json, subprocess
from pathlib import Path
FF, FP = "D:/Tools/ffmpeg/bin/ffmpeg.exe", "D:/Tools/ffmpeg/bin/ffprobe.exe"
PUB = Path("D:/Video-editing/engines/remotion/public/proofline"); PUB.mkdir(parents=True, exist_ok=True)
GAP, HEAD, TAIL = 0.45, 0.6, 1.6

SCENES = [
 (1,  ["results-top"], "Same pull requests. Every reviewer. An answer key that runs."),
 (2,  ["protocol", "tag"], "Rules, answer key and holdout cases sealed before the first review"),
 (3,  ["probes"], "23 probes reproduce every expected bug from its commit"),
 (4,  ["runner"], "One private repo per reviewer · runs resume without duplicates"),
 (5,  ["deviations"], "What went wrong, logged before the affected data was read"),
 (6,  ["results-c04s"], "2 blind graders · agreed on 34 of 34 outcomes (κ = 1.00)"),
 (7,  ["results-p03", "gh-proofline-pr3"], "Case 03: Proofline caught it, both graders agreed, the probe confirms"),
 (8,  ["trace-pr", "aws-job-log"], "PR → CI → OIDC deploy → Lambda, verified · case 03 fails live"),
 (9,  ["results-lift", "results-p05s"], "Code-visible bugs: both caught all · deployment evidence made the difference"),
 (10, ["proofline-dashboard", "pr2-proofline", "feedback-doc"], "Proofline reviewed this benchmark: 30 findings, 28 fixed, all regraded"),
 (11, ["results-top"], "github.com/Sai-Prashanth123/ai-review-benchmarks · PR #2"),
]

def dur(p): return float(subprocess.check_output([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]))

def fit(src, out, slot):
    d = dur(src); rate = max(0.6, min(1.0, d / slot)); played = d / rate; hold = max(0.0, slot - played)
    vf = f"setpts=PTS/{rate},tpad=stop_mode=clone:stop_duration={hold:.3f},scale=1600:-2,fps=30"
    subprocess.run([FF, "-loglevel", "error", "-y", "-i", src, "-vf", vf, "-t", f"{slot:.3f}", "-an", "-c:v", "libx264",
                    "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", "-g", "15", str(out)], check=True)

timeline, t = [], HEAD
for line, clips, title in SCENES:
    vo = Path(f"vo/line-{line:02d}.mp3")
    if not vo.exists(): print("missing", vo); continue
    vd = dur(vo); slot = vd + GAP + (TAIL if line == SCENES[-1][0] else 0)
    each = slot / len(clips); parts = []
    for k, c in enumerate(clips):
        src = Path(f"raw/{c}.mp4")
        if not src.exists(): print("missing clip", src); continue
        name = f"s{line:02d}-{k}.mp4"; fit(src, PUB / name, each); parts.append({"src": f"proofline/{name}", "dur": each})
    subprocess.run([FF, "-loglevel", "error", "-y", "-i", str(vo), "-ar", "48000", str(PUB / f"vo-{line:02d}.wav")], check=True)
    timeline.append({"line": line, "start": t, "dur": slot, "vo": f"proofline/vo-{line:02d}.wav", "voDur": vd, "title": title, "clips": parts})
    t += slot
json.dump({"total": t, "scenes": timeline}, open(PUB / "timeline.json", "w"), indent=1)
print(f"total {t:.1f}s, {len(timeline)} scenes")


# ---- captions: word timings from ElevenLabs alignment, grouped into short readable phrases ----
def phrases(line: int, offset: float, max_words: int = 7):
    al = json.load(open(f"vo/line-{line:02d}.json"))
    words, cur, start = [], "", None
    for ch, s, e in zip(al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]):
        if ch.isspace():
            if cur:
                words.append((cur, start, last))
            cur, start = "", None
            continue
        if start is None:
            start = s
        cur += ch; last = e
    if cur:
        words.append((cur, start, last))
    out, chunk = [], []
    for w in words:
        chunk.append(w)
        if len(chunk) >= max_words or w[0][-1] in ".,:;?!":
            out.append(chunk); chunk = []
    if chunk:
        out.append(chunk)
    return [{"text": " ".join(x[0] for x in c).replace("O-I-D-C", "OIDC"), "start": offset + c[0][1], "end": offset + c[-1][2] + 0.25} for c in out]


tl = json.load(open(PUB / "timeline.json"))
caps = []
for sc in tl["scenes"]:
    caps += phrases(sc["line"], sc["start"])
for a, b in zip(caps, caps[1:]):  # never overlap: a phrase ends when the next begins
    a["end"] = min(a["end"], b["start"])
tl["captions"] = caps
json.dump(tl, open(PUB / "timeline.json", "w"), indent=1)
print(f"{len(caps)} caption phrases")
