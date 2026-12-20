import json, os, struct, subprocess, sys

def read_msg():
    raw_len = sys.stdin.buffer.read(4)
    if len(raw_len) < 4:
        return None
    length = struct.unpack("<I", raw_len)[0]
    return json.loads(sys.stdin.buffer.read(length).decode("utf-8"))

def send_msg(obj):
    data = json.dumps(obj).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(data)))
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()

msg = read_msg()
if msg and msg.get("action") == "launch":
    base_dir = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    gui_exe = os.path.join(base_dir, "video_downloader_gui.exe")
    if os.path.exists(gui_exe):
        subprocess.Popen([gui_exe], cwd=base_dir, creationflags=subprocess.CREATE_NO_WINDOW)
        send_msg({"ok": True})
    else:
        send_msg({"ok": False, "error": f"Not found: {gui_exe}"})
