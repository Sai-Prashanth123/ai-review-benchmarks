"""Record real pages from the user's logged-in Chrome as clips: app window (no tabs/bookmarks), pinned on top,
screen-region capture of just that window, optional scripted wheel-scrolling during the take."""
import ctypes, subprocess, sys, threading, time, json
from ctypes import wintypes
sys.path.insert(0, ".")
from capture import find, FF, u
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

def wheel(clicks):
    for _ in range(abs(clicks)):
        u.mouse_event(0x0800, 0, 0, -120 if clicks > 0 else 120, 0); time.sleep(0.09)

def shoot(url, title_sub, out, seconds, actions=(), load=7):
    subprocess.Popen([CHROME, f"--app={url}", "--new-window"])
    deadline = time.time() + 25
    while time.time() < deadline and not find(title_sub): time.sleep(0.5)
    hits = find(title_sub)
    if not hits: print("NOT FOUND", title_sub); return
    h = hits[0][0]
    u.ShowWindow(h, 9); u.SetWindowPos(h, -1, -7, 0, 1934, 1047, 0x0040); u.SetForegroundWindow(h)
    time.sleep(load)
    r = wintypes.RECT(); u.GetWindowRect(h, ctypes.byref(r))
    x, y = max(r.left + 7, 0), max(r.top, 0) + 32
    w = (min(r.right - 7, 1920) - x) // 2 * 2; hh = (min(r.bottom - 7, 1040) - y) // 2 * 2
    u.SetCursorPos(x + w // 2, y + hh // 2)
    for at, kind, val in [a for a in actions if a[0] < 0]:
        if kind == "zoom":
            u.keybd_event(0x11, 0, 0, 0); u.keybd_event(0x30, 0, 0, 0); u.keybd_event(0x30, 0, 2, 0); u.keybd_event(0x11, 0, 2, 0); time.sleep(0.3)
            for _ in range(abs(val)):
                u.keybd_event(0x11, 0, 0, 0); u.keybd_event(0xBD, 0, 0, 0); u.keybd_event(0xBD, 0, 2, 0); u.keybd_event(0x11, 0, 2, 0); time.sleep(0.2)
        elif kind == "wheel": wheel(val)
    if any(a[0] < 0 for a in actions): time.sleep(1.5)
    actions = [a for a in actions if a[0] >= 0]
    if u.GetForegroundWindow() != h:
        print("ABORT: target window is not in front; nothing recorded", out); u.PostMessageW(h, 0x0010, 0, 0); return
    ff = subprocess.Popen([FF, "-y", "-loglevel", "error", "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "0",
        "-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w}x{hh}", "-t", str(seconds), "-i", "desktop",
        "-c:v", "libx264", "-crf", "14", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-g", "30", out])
    t0 = time.time()
    for at, kind, val in actions:
        while time.time() - t0 < at: time.sleep(0.02)
        if kind == "wheel": wheel(val)
        elif kind == "key": u.keybd_event(val, 0, 0, 0); u.keybd_event(val, 0, 2, 0)
        elif kind == "zoom":  # Ctrl + (-) n times, Ctrl+0 resets
            for _ in range(abs(val)):
                u.keybd_event(0x11, 0, 0, 0); u.keybd_event(0xBD if val < 0 else 0xBB, 0, 0, 0)
                u.keybd_event(0xBD if val < 0 else 0xBB, 0, 2, 0); u.keybd_event(0x11, 0, 2, 0); time.sleep(0.15)
    ff.wait()
    u.PostMessageW(h, 0x0010, 0, 0); time.sleep(1)
    print("ok", out)

if __name__ == "__main__":
    for shot in json.load(open(sys.argv[1], encoding="utf-8")):
        shoot(shot["url"], shot["title"], "raw/" + shot["name"] + ".mp4", shot["seconds"],
              [tuple(a) for a in shot.get("actions", [])], shot.get("load", 7))
