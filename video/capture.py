"""Record one real browser window (by title substring) with ffmpeg gdigrab. Window capture only: never the desktop."""
import ctypes, subprocess, sys, time
from ctypes import wintypes
u = ctypes.windll.user32
ctypes.windll.shcore.SetProcessDpiAwareness(2)
FF = "D:/Tools/ffmpeg/bin/ffmpeg.exe"

def find(sub):
    hits = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, l):
        if u.IsWindowVisible(h):
            n = u.GetWindowTextLengthW(h)
            if n:
                b = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, b, n + 1)
                if sub in b.value and not b.value.endswith("- Google Chrome") and "Visual Studio Code" not in b.value: hits.append((h, b.value))
        return True
    u.EnumWindows(cb, 0)
    return hits

def record(sub, seconds, out):
    hits = find(sub)
    if not hits: sys.exit(f"no window with {sub!r}")
    h, title = hits[0]
    u.ShowWindow(h, 9)                                     # restore if minimized/maximized
    u.SetWindowPos(h, -1, -7, 0, 1934, 1047, 0x0040)       # topmost, fills the screen above the taskbar
    u.SetForegroundWindow(h); time.sleep(1.5)
    r = wintypes.RECT(); u.GetWindowRect(h, ctypes.byref(r))
    # Chrome paints with the GPU, so a window-handle grab is black: grab the screen region under the
    # foreground window instead, trimming the invisible resize border Windows adds (about 7 px each side).
    x, y = max(r.left + 7, 0), max(r.top, 0) + 32           # skip the app title bar
    w = (min(r.right - 7, 1920) - x) // 2 * 2
    hgt = (min(r.bottom - 7, 1040) - y) // 2 * 2
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "0",
                    "-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w}x{hgt}",
                    "-t", str(seconds), "-i", "desktop", "-c:v", "libx264", "-crf", "14", "-preset", "veryfast",
                    "-vf", "crop=trunc(iw/2)*2:trunc(ih/2)*2", "-pix_fmt", "yuv420p", "-g", "30", out], check=True)
    u.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0003)              # drop topmost again
    print("recorded", title, "->", out)

def close(sub):
    for h, _ in find(sub): u.PostMessageW(h, 0x0010, 0, 0)

if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "record": record(sys.argv[2], float(sys.argv[3]), sys.argv[4])
    elif cmd == "close": close(sys.argv[2])
