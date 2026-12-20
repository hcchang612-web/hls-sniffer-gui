import json
import queue
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

import sys
BASE_DIR = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
os.environ["PATH"] = BASE_DIR + os.pathsep + os.environ.get("PATH", "")
HOST = "127.0.0.1"
PORT = 17890
DEFAULT_OUT_DIR = Path(r"D:\yt-dlp")
DEFAULT_COOKIES = DEFAULT_OUT_DIR / "cookies.txt"
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def sanitize_filename(name: str, max_len: int = 120) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned[:max_len]


def unique_output_path(out_dir: Path, base_name: str) -> Path:
    candidate = out_dir / f"{base_name}.mp4"
    if not candidate.exists():
        return candidate
    idx = 2
    while True:
        alt = out_dir / f"{base_name}_{idx}.mp4"
        if not alt.exists():
            return alt
        idx += 1


class CaptureQueue:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.seen: set[str] = set()
        self.events: queue.Queue[dict] = queue.Queue()

    def push(self, payload: dict) -> bool:
        url = (payload.get("url") or "").strip()
        if not url:
            return False
        with self.lock:
            if url in self.seen:
                return False
            self.seen.add(url)
        payload["ts"] = time.strftime("%H:%M:%S")
        self.events.put(payload)
        return True


def make_handler(capture_q: CaptureQueue):
    class Handler(BaseHTTPRequestHandler):
        def _cors(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_POST(self) -> None:
            if self.path != "/capture":
                self.send_response(404)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                self.send_response(400)
                self._cors()
                self.end_headers()
                return

            added = capture_q.push(data)
            body = json.dumps({"ok": True, "dedup_skipped": not added}).encode("utf-8")
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args) -> None:
            return

    return Handler


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("HLS / yt-dlp 下載器（外掛選片＋本機自選下載）")
        self.root.geometry("940x700")

        self.capture_q = CaptureQueue()
        self.candidates: list[dict] = []
        self.worker_busy = False

        self._build_ui()
        self._start_listener()
        self._poll_capture()

    def _build_ui(self) -> None:
        pad = {"padx": 8, "pady": 3}
        grid = ttk.Frame(self.root, padding=8)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)

        def add_row(r: int, label: str, var: tk.StringVar, browse_cmd=None):
            ttk.Label(grid, text=label).grid(row=r, column=0, sticky="w", **pad)
            entry = ttk.Entry(grid, textvariable=var)
            entry.grid(row=r, column=1, sticky="ew", **pad)
            if browse_cmd:
                ttk.Button(grid, text="瀏覽", command=browse_cmd).grid(row=r, column=2, **pad)
            return entry

        self.url_var = tk.StringVar()
        self.out_dir_var = tk.StringVar(value=str(DEFAULT_OUT_DIR))
        self.name_var = tk.StringVar(value="output")
        self.cookies_var = tk.StringVar(value=str(DEFAULT_COOKIES))
        self.origin_var = tk.StringVar(value="https://avple.tv")
        self.referer_var = tk.StringVar(value="https://avple.tv/")
        self.ua_var = tk.StringVar(value=DEFAULT_UA)

        add_row(0, "網址 (.m3u8 / .ts / 頁)", self.url_var)
        add_row(1, "輸出資料夾", self.out_dir_var, self._pick_dir)
        add_row(2, "輸出檔名 (免副檔名)", self.name_var)
        add_row(3, "cookies.txt 路徑", self.cookies_var, self._pick_cookies)
        add_row(4, "Origin", self.origin_var)
        add_row(5, "Referer", self.referer_var)
        add_row(6, "User-Agent", self.ua_var)

        opts = ttk.Frame(self.root, padding=(8, 0, 8, 4))
        opts.pack(fill="x")
        ttk.Label(opts, text="平行分段 (-N)").pack(side="left")
        self.threads_var = tk.IntVar(value=4)
        ttk.Spinbox(opts, from_=1, to=32, textvariable=self.threads_var, width=5).pack(side="left", padx=(6, 16))
        self.impersonate_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="impersonate", variable=self.impersonate_var).pack(side="left", padx=(0, 4))
        self.impersonate_target_var = tk.StringVar(value="chrome")
        ttk.Entry(opts, textvariable=self.impersonate_target_var, width=14).pack(side="left", padx=(0, 16))

        btns = ttk.Frame(self.root, padding=(8, 2, 8, 6))
        btns.pack(fill="x")
        ttk.Button(btns, text="下載所選項目", command=self.download_selected).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="下載單一欄位", command=self.download_single_form).pack(side="left", padx=4)
        ttk.Button(btns, text="JSON 轉 cookies.txt", command=self.json_to_cookies).pack(side="left", padx=8)
        ttk.Button(btns, text="移除所選", command=self.remove_selected).pack(side="left", padx=4)
        ttk.Button(btns, text="清除紀錄", command=self.clear_log).pack(side="right")

        list_frame = ttk.Frame(self.root, padding=(8, 0, 8, 6))
        list_frame.pack(fill="both", expand=True)
        cols = ("status", "title", "url")
        self.tree = ttk.Treeview(list_frame, columns=cols, show="headings", selectmode="extended", height=8)
        self.tree.heading("status", text="狀態")
        self.tree.heading("title", text="影片名稱")
        self.tree.heading("url", text="串流網址")
        self.tree.column("status", width=95, stretch=False)
        self.tree.column("title", width=260, stretch=False)
        self.tree.column("url", width=540)
        self.tree.bind("<<TreeviewSelect>>", self._on_select_row)
        self.tree.pack(side="left", fill="both", expand=True)

        sb = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")

        self.log = tk.Text(self.root, height=11)
        self.log.pack(fill="both", expand=False, padx=8, pady=(0, 8))

    def _pick_dir(self) -> None:
        p = filedialog.askdirectory(initialdir=self.out_dir_var.get() or str(DEFAULT_OUT_DIR))
        if p:
            self.out_dir_var.set(p)

    def _pick_cookies(self) -> None:
        p = filedialog.askopenfilename(initialdir=str(DEFAULT_OUT_DIR), filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if p:
            self.cookies_var.set(p)

    def append_log(self, msg: str) -> None:
        self.log.insert("end", msg + "\n")
        self.log.see("end")

    def clear_log(self) -> None:
        self.log.delete("1.0", "end")

    def _start_listener(self) -> None:
        srv = ThreadingHTTPServer((HOST, PORT), make_handler(self.capture_q))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.append_log(f"[SNIFFER] 接收端已啟動：http://{HOST}:{PORT}/capture")

    def _poll_capture(self) -> None:
        while not self.capture_q.events.empty():
            ev = self.capture_q.events.get_nowait()
            title = sanitize_filename(ev.get("title") or "") or "未命名影片"
            item = {
                "status": "待選",
                "title": title,
                "url": ev["url"],
                "referer": ev.get("referer") or self.referer_var.get().strip(),
                "origin": ev.get("origin") or self.origin_var.get().strip(),
                "userAgent": ev.get("userAgent") or self.ua_var.get().strip(),
            }
            idx = len(self.candidates)
            self.candidates.append(item)
            self.tree.insert("", "end", iid=str(idx), values=(item["status"], item["title"], item["url"]))
            self.append_log(f"[{ev['ts']}] 收到候選：{title}")
        self.root.after(200, self._poll_capture)

    def _on_select_row(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        item = self.candidates[int(sel[0])]
        self.url_var.set(item["url"])
        self.name_var.set(item["title"])
        if item.get("referer"):
            self.referer_var.set(item["referer"])
        if item.get("origin"):
            self.origin_var.set(item["origin"])
        if item.get("userAgent"):
            self.ua_var.set(item["userAgent"])

    def remove_selected(self) -> None:
        for iid in reversed(self.tree.selection()):
            self.tree.item(iid, values=("已移除", *self.tree.item(iid, "values")[1:]))
            self.candidates[int(iid)]["status"] = "已移除"

    def json_to_cookies(self) -> None:
        src = filedialog.askopenfilename(initialdir=str(DEFAULT_OUT_DIR), filetypes=[("JSON", "*.json"), ("All", "*.*")])
        if not src:
            return
        try:
            items = json.loads(Path(src).read_text(encoding="utf-8"))
            lines = ["# Netscape HTTP Cookie File"]
            for c in items:
                domain = c.get("domain", "")
                flag = "TRUE" if domain.startswith(".") else "FALSE"
                path = c.get("path", "/")
                secure = "TRUE" if c.get("secure") else "FALSE"
                exp = int(c.get("expirationDate", 0) or 0)
                name = c.get("name", "")
                val = c.get("value", "")
                lines.append(f"{domain}\t{flag}\t{path}\t{secure}\t{exp}\t{name}\t{val}")
            dst = Path(self.cookies_var.get().strip() or str(DEFAULT_COOKIES))
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.append_log(f"[COOKIE] 已轉存：{dst}")
        except Exception as e:
            self.append_log(f"[COOKIE ERR] {e}")

    def download_single_form(self) -> None:
        url = self.url_var.get().strip()
        if not url:
            self.append_log("[ERR] 網址欄為空。")
            return
        task = {
            "iid": None,
            "title": sanitize_filename(self.name_var.get()) or "output",
            "url": url,
            "referer": self.referer_var.get().strip(),
            "origin": self.origin_var.get().strip(),
            "userAgent": self.ua_var.get().strip(),
        }
        self._run_queue([task])

    def download_selected(self) -> None:
        sel = self.tree.selection()
        if not sel:
            self.append_log("[ERR] 請先在清單中選取要下載的影片。")
            return
        tasks = []
        for iid in sel:
            item = self.candidates[int(iid)]
            if item["status"] == "已移除":
                continue
            tasks.append({
                "iid": iid,
                "title": sanitize_filename(item["title"]) or "output",
                "url": item["url"],
                "referer": item.get("referer") or self.referer_var.get().strip(),
                "origin": item.get("origin") or self.origin_var.get().strip(),
                "userAgent": item.get("userAgent") or self.ua_var.get().strip(),
            })
        if tasks:
            self._run_queue(tasks)

    def _run_queue(self, tasks: list[dict]) -> None:
        if self.worker_busy:
            self.append_log("[WARN] 目前已有下載任務進行中，請稍候。")
            return
        self.worker_busy = True

        out_dir = Path(self.out_dir_var.get().strip() or str(DEFAULT_OUT_DIR))
        out_dir.mkdir(parents=True, exist_ok=True)
        cookies = Path(self.cookies_var.get().strip())
        threads = max(1, int(self.threads_var.get() or 4))
        use_imp = self.impersonate_var.get()
        imp_target = self.impersonate_target_var.get().strip()

        def set_status(iid: str | None, text: str) -> None:
            if iid is None:
                return
            self.candidates[int(iid)]["status"] = text
            vals = self.tree.item(iid, "values")
            self.tree.item(iid, values=(text, vals[1], vals[2]))

        def worker() -> None:
            try:
                for t in tasks:
                    iid = t["iid"]
                    out_file = unique_output_path(out_dir, t["title"])
                    self.root.after(0, lambda i=iid: set_status(i, "下載中"))

                    cmd = ["yt-dlp", "--no-part", "-N", str(threads)]
                    if cookies.exists():
                        cmd += ["--cookies", str(cookies)]
                    if use_imp and imp_target:
                        cmd += ["--impersonate", imp_target]
                    if t["referer"]:
                        cmd += ["--add-header", f"Referer:{t['referer']}"]
                    if t["origin"]:
                        cmd += ["--add-header", f"Origin:{t['origin']}"]
                    if t["userAgent"]:
                        cmd += ["--user-agent", t["userAgent"]]
                    cmd += ["-o", str(out_file), t["url"]]

                    self.root.after(0, lambda c=cmd: self.append_log("[RUN] " + " ".join(c)))
                    proc = subprocess.Popen(
                        cmd, cwd=str(out_dir), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        msg = line.rstrip()
                        self.root.after(0, lambda m=msg: self.append_log(m))
                    rc = proc.wait()

                    if rc == 0:
                        self.root.after(0, lambda i=iid: set_status(i, "完成"))
                        continue

                    if ".m3u8" in t["url"].lower():
                        hdr = f"Referer: {t['referer']}\r\nOrigin: {t['origin']}\r\nUser-Agent: {t['userAgent']}\r\n"
                        ff_cmd = ["ffmpeg", "-y", "-headers", hdr, "-i", t["url"], "-c", "copy", "-bsf:a", "aac_adtstoasc", str(out_file)]
                        self.root.after(0, lambda: self.append_log("[FALLBACK] 改用 ffmpeg 合併..."))
                        ff = subprocess.run(ff_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        if ff.returncode == 0:
                            self.root.after(0, lambda i=iid: set_status(i, "備援完成"))
                            continue
                        tail = (ff.stderr or ff.stdout or "").strip().splitlines()[-3:]
                        if tail:
                            self.root.after(0, lambda s=" | ".join(tail): self.append_log(f"[FFMPEG ERR] {s}"))

                    self.root.after(0, lambda i=iid: set_status(i, "失敗"))
            finally:
                self.root.after(0, lambda: setattr(self, "worker_busy", False))

        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()

