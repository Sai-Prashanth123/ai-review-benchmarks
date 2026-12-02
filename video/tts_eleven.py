"""ElevenLabs narration, one file per line, with character timestamps. Key is read from a private env file, never printed."""
import base64, json, os, sys, urllib.request
from pathlib import Path

ENV = Path(r"C:\Users\saip0\AppData\Local\Temp\claude\787c7f550d55a8ac\99cbc70a-bd0c-4861-a6dd-aa482083ad7a\scratchpad\elevenlabs.env")
KEY = next(l.split("=", 1)[1].strip() for l in ENV.read_text().splitlines() if l.startswith("ELEVENLABS_API_KEY="))
VOICE = "dloMvYEKtYloiwx06kR4"  # Bhavesh - Indian English (male)

def say(text, out, seed=7):
    body = {"text": text, "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "style": 0, "speed": 1.12}, "seed": seed}
    req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE}/with-timestamps?output_format=mp3_44100_128",
                                 data=json.dumps(body).encode(), headers={"xi-api-key": KEY, "Content-Type": "application/json", "User-Agent": "curl/8.0"})
    data = json.load(urllib.request.urlopen(req, timeout=120))
    Path(out).write_bytes(base64.b64decode(data["audio_base64"]))
    Path(out).with_suffix(".json").write_text(json.dumps(data.get("alignment"), indent=0))

if __name__ == "__main__":
    lines = [l.strip() for l in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if l.strip()]
    only = set(sys.argv[2:])
    for i, text in enumerate(lines, 1):
        name = f"vo/line-{i:02d}.mp3"
        if only and str(i) not in only: continue
        say(text, name); print("ok", name, len(text.split()), "words")
