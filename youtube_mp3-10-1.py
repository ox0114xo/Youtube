import sys, os, shutil, subprocess, json, threading, re, time, urllib.request, urllib.parse, zipfile, ssl, datetime, locale, base64
from contextlib import suppress

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
except ImportError:
    _msg = "找不到 tkinter 模組。\n\nWindows: 重新安裝 Python 勾選 'tcl/tk and IDLE'"
    with suppress(Exception): import ctypes; ctypes.windll.user32.MessageBoxW(0, _msg, "缺少 tkinter", 0x10)
    sys.exit(1)

_FROZEN, _CF = getattr(sys, 'frozen', False), (subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
_APP_DIR = os.path.dirname(os.path.abspath(sys.executable if _FROZEN else __file__))
CONFIG_FILE = os.path.join(_APP_DIR, "downloader_config.json")
BG, SURFACE, BORDER, ACCENT, ACCENT2 = "#f5f5f7", "#ffffff", "#d8d8e0", "#e63946", "#c1121f"
TEXT_PRI, TEXT_SEC, SUCCESS, ERROR, PROGRESS, PROGRESS_BG = "#1a1a2e", "#6e6e88", "#1a9c5b", "#c0392b", "#e63946", "#e0e0e8"
FONT_NORMAL, FONT_SMALL = ("Segoe UI", 9), ("Segoe UI", 8)

def load_config():
    with suppress(Exception):
        with open(CONFIG_FILE, "r", encoding="utf-8") as f: return json.load(f)
    return {}

def save_config(cfg):
    with suppress(Exception):
        with open(CONFIG_FILE, "w", encoding="utf-8") as f: json.dump(cfg, f, ensure_ascii=False, indent=2)

def _is_pe_exe(path):
    with suppress(Exception):
        with open(path, "rb") as f: return f.read(2) == b"MZ"
    return False

class DownloadCard(tk.Frame):
    BAR_H = 10
    def __init__(self, parent, url, index, fmt="mp3", open_file_cb=None):
        super().__init__(parent, bg=SURFACE, padx=14, pady=10)
        self.url, self.fmt, self.index, self._pct, self.filepath, self._open_file_cb = url, fmt, index, 0.0, None, open_file_cb
        tk.Label(self, text=f"{index+1:02d}", bg=ACCENT, fg="white", font=("Segoe UI", 8, "bold"), width=3, padx=4, pady=1).grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, 10), pady=(2,0))
        self.title_var = tk.StringVar(value="解析中…")
        self.title_lbl = tk.Label(self, textvariable=self.title_var, bg=SURFACE, fg=TEXT_PRI, font=FONT_NORMAL, anchor="w")
        self.title_lbl.grid(row=0, column=1, sticky="ew")
        self.title_lbl.bind("<Button-1>", self._on_title_click)
        
        rf = tk.Frame(self, bg=SURFACE); rf.grid(row=0, column=2, sticky="e", padx=(8, 0))
        self.status_var = tk.StringVar(value="等待")
        self.status_lbl = tk.Label(rf, textvariable=self.status_var, bg=SURFACE, fg=TEXT_SEC, font=("Segoe UI", 9, "bold"), anchor="e")
        self.status_lbl.pack(side=tk.LEFT)
        
        br = tk.Frame(self, bg=SURFACE); br.grid(row=1, column=1, columnspan=2, sticky="ew", pady=(6, 0)); br.columnconfigure(0, weight=1)
        self.bar_canvas = tk.Canvas(br, height=self.BAR_H, bg=SURFACE, highlightthickness=0, bd=0); self.bar_canvas.grid(row=0, column=0, sticky="ew")
        self.pct_var = tk.StringVar()
        tk.Label(br, textvariable=self.pct_var, bg=SURFACE, fg=ACCENT, font=("Segoe UI", 8, "bold"), width=5, anchor="e").grid(row=0, column=1, padx=(6, 0))
        self.columnconfigure(1, weight=1); self.columnconfigure(2, minsize=120); self.bar_canvas.bind("<Configure>", self._redraw_bar)
        tk.Frame(self, height=1, bg=BORDER).grid(row=2, column=0, columnspan=3, sticky="ew", pady=(10, 0))

    def _redraw_bar(self, event=None):
        w = self.bar_canvas.winfo_width(); self.bar_canvas.delete("all")
        self.bar_canvas.create_rectangle(0, 0, w, self.BAR_H, fill=PROGRESS_BG, outline="")
        if (fw := int(w * self._pct / 100)) > 0: self.bar_canvas.create_rectangle(0, 0, fw, self.BAR_H, fill=PROGRESS, outline="")

    def set_title(self, title): self.title_var.set(title[:52] + "…" if len(title) > 55 else title)
    def set_progress(self, pct):
        self._pct = pct
        self._redraw_bar()
        self.pct_var.set("100%" if pct >= 100 else f"{pct:.0f}%")
        
    def set_file(self, filepath):
        self.filepath = os.path.normpath(os.path.abspath(filepath))
        self.title_lbl.config(cursor="hand2", fg=ACCENT)

    def _on_title_click(self, event=None):
        if not self.filepath: return
        if not os.path.exists(self.filepath):
            messagebox.showwarning("找不到檔案", f"該檔案似乎不存在或已被移動：\n{self.filepath}")
            return
        if callable(self._open_file_cb): self._open_file_cb(self.filepath)

    def set_status(self, text, state="normal"):
        self.status_var.set(text); self.status_lbl.config(fg={"normal": TEXT_SEC, "success": SUCCESS, "error": ERROR, "active": ACCENT}.get(state, TEXT_SEC))
        if state in ("success", "error"): self.pct_var.set("")

class FlatButton(tk.Label):
    def __init__(self, parent, text, command, bg=ACCENT, fg="white", hover_bg=ACCENT2, font=FONT_NORMAL, padx=16, pady=7, **kw):
        super().__init__(parent, text=text, bg=bg, fg=fg, font=font, padx=padx, pady=pady, cursor="hand2", **kw)
        self._bg, self._hover_bg, self._cmd = bg, hover_bg, command; self.set_enabled(True)
    def set_enabled(self, en):
        if en: self.config(cursor="hand2", bg=self._bg); self.bind("<Enter>", lambda e: self.config(bg=self._hover_bg)); self.bind("<Leave>", lambda e: self.config(bg=self._bg)); self.bind("<Button-1>", lambda e: self._cmd())
        else: self.config(cursor="", bg="#c8c8d4"); [self.unbind(b) for b in ("<Enter>", "<Leave>", "<Button-1>")]

class YouTubeDownloaderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("YT Downloader"); self.geometry("580x660"); self.minsize(500, 520); self.configure(bg=BG)
        self.ytdlp_exe = os.path.join(_APP_DIR, "yt-dlp.exe")
        self._cfg, self._download_rows, self._row_lock = load_config(), [], threading.Lock()
        self._clipboard_watch_id, self._last_clip, self._eng_bar_pct = None, "", 0
        self._global_logs, self._log_win_text = [], None
        
        self._apply_ttk_style(); self.create_widgets(); self._check_ytdlp_binary_on_start()
        if self._cfg.get("clipboard_watch", False): self._poll_clipboard()
        if self._cfg.get("always_on_top", False): self.wm_attributes("-topmost", True)

    def add_global_log(self, prefix, line):
        entry = f"[{datetime.datetime.now().strftime('%H:%M:%S')}][{prefix}] {line}"
        self._global_logs.append(entry)
        if self._log_win_text and self._log_win_text.winfo_exists():
            self._log_win_text.config(state=tk.NORMAL); self._log_win_text.insert(tk.END, entry + "\n"); self._log_win_text.see(tk.END); self._log_win_text.config(state=tk.DISABLED)

    def _show_global_log_window(self):
        win = tk.Toplevel(self); win.title("下載總日誌紀錄"); win.geometry("720x460"); win.configure(bg=BG); win.grab_set()
        hd = tk.Frame(win, bg=SURFACE, pady=10, padx=16); hd.pack(fill=tk.X)
        tk.Label(hd, text="📋  全域下載總日誌", bg=SURFACE, fg=TEXT_PRI, font=("Segoe UI", 11, "bold")).pack(side=tk.LEFT)
        btn = tk.Label(hd, text="複製全部", bg="#e8e8f0", fg=TEXT_SEC, font=("Segoe UI", 8), padx=10, pady=4, cursor="hand2"); btn.pack(side=tk.RIGHT)
        btn.bind("<Button-1>", lambda e: (win.clipboard_clear(), win.clipboard_append("\n".join(self._global_logs)), btn.config(text="✓ 已複製", bg=SUCCESS, fg="white"), win.after(1500, lambda: btn.config(text="複製全部", bg="#e8e8f0", fg=TEXT_SEC))))
        tf = tk.Frame(win, bg=BG); tf.pack(fill=tk.BOTH, expand=True)
        sy = ttk.Scrollbar(tf, orient="vertical"); sy.pack(side=tk.RIGHT, fill=tk.Y)
        self._log_win_text = tk.Text(tf, bg="#f8f8fc", fg="#2a2a3e", font=("Consolas", 9), relief=tk.FLAT, bd=0, wrap=tk.NONE, state=tk.DISABLED, yscrollcommand=sy.set, padx=14, pady=10, selectbackground=ACCENT, selectforeground="white")
        self._log_win_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); sy.config(command=self._log_win_text.yview)
        sx = ttk.Scrollbar(win, orient="horizontal", command=self._log_win_text.xview); sx.pack(fill=tk.X, side=tk.BOTTOM); self._log_win_text.config(xscrollcommand=sx.set)
        self._log_win_text.config(state=tk.NORMAL); self._log_win_text.insert(tk.END, "\n".join(self._global_logs) + "\n" if self._global_logs else "（尚無下載紀錄）\n"); self._log_win_text.see(tk.END); self._log_win_text.config(state=tk.DISABLED)
        sb = tk.Frame(win, bg=SURFACE, pady=5, padx=16); sb.pack(fill=tk.X, side=tk.BOTTOM); tk.Label(sb, text=f"共 {len(self._global_logs)} 行", bg=SURFACE, fg=TEXT_SEC, font=FONT_SMALL).pack(side=tk.LEFT)

    def _apply_ttk_style(self):
        style = ttk.Style(self); style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=SURFACE, background=SURFACE, foreground=TEXT_PRI, selectbackground=ACCENT, bordercolor=BORDER, arrowcolor=TEXT_SEC); style.map("TCombobox", fieldbackground=[("readonly", SURFACE)])
        style.configure("TScrollbar", background=BORDER, troughcolor=BG, bordercolor=BG, arrowcolor=TEXT_SEC)

    def _ffmpeg_search_roots(self):
        roots = [_APP_DIR, os.path.join(_APP_DIR, 'ffmpeg_bundle')] + ([os.path.dirname(os.path.abspath(sys.argv[0]))] if sys.argv else [])
        for base in list(roots):
            if os.path.isdir(os.path.join(base, 'bin')): roots.append(os.path.join(base, 'bin'))
        if getattr(sys, '_MEIPASS', None): roots.append(getattr(sys, '_MEIPASS'))
        return roots

    @staticmethod
    def _exe_name(n): return f"{n}.exe" if sys.platform == 'win32' else n

    def _probe_exec(self, path):
        try:
            return subprocess.run([path, '-version'], capture_output=True, timeout=5, creationflags=_CF).returncode == 0
        except Exception:
            return False

    def get_ffmpeg_location(self):
        for root in self._ffmpeg_search_roots():
            if os.path.isdir(root) and all(os.path.isfile(os.path.join(root, self._exe_name(x))) for x in ('ffmpeg', 'ffprobe')):
                if all(self._probe_exec(os.path.join(root, self._exe_name(t))) for t in ('ffmpeg', 'ffprobe')): return os.path.abspath(root)
        if (wf := shutil.which('ffmpeg')):
            d = os.path.dirname(os.path.abspath(wf))
            if all(self._probe_exec(os.path.join(d, self._exe_name(t))) for t in ('ffmpeg', 'ffprobe')): return d
        return None

    def install_ffmpeg_bundle(self, download_progress_cb=None):
        bd = os.path.join(_APP_DIR, 'ffmpeg_bundle'); os.makedirs(bd, exist_ok=True); zp = os.path.join(bd, 'ffmpeg-release-essentials.zip')
        self._download_file_with_retries(["https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip", "https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-7.1.1-essentials_build.zip"], zp, zipfile.is_zipfile, timeout=120, urllib_progress=download_progress_cb)
        try:
            with zipfile.ZipFile(zp, 'r') as zf:
                m_ff = next((m for m in zf.namelist() if m.lower().endswith('/bin/ffmpeg.exe')), None)
                m_pb = next((m for m in zf.namelist() if m.lower().endswith('/bin/ffprobe.exe')), None)
                if not m_ff or not m_pb: raise RuntimeError()
                for member, name in [(m_ff, 'ffmpeg.exe'), (m_pb, 'ffprobe.exe')]:
                    with zf.open(member) as src, open(os.path.join(bd, name), 'wb') as dst: shutil.copyfileobj(src, dst)
        finally:
            with suppress(OSError): os.remove(zp)
        if not (loc := self.get_ffmpeg_location()): raise RuntimeError()
        return loc

    def _common_ytdlp_cmd_args(self):
        args = ['--no-playlist', '--extractor-args', 'youtube:player_client=mweb,android', '--retries', '5', '--fragment-retries', '5', '--extractor-retries', '5', '--sleep-requests', '0.5', '--user-agent', 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36', '--add-header', 'Accept:text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8', '--add-header', 'Accept-Language:en-US,en;q=0.9', '--add-header', 'Referer:https://www.youtube.com/', '--add-header', 'Origin:https://www.youtube.com']
        if os.path.exists(cp := os.path.join(_APP_DIR, 'cookies.txt')): args.extend(['--cookies', cp])
        return args

    def _check_ytdlp_binary_on_start(self):
        missing = [x for x, y in [("yt-dlp.exe", os.path.exists(self.ytdlp_exe)), ("FFmpeg", self.get_ffmpeg_location())] if not y]
        if missing and messagebox.askyesno("首次設定", f"尚未偵測到：{', '.join(missing)}\n是否立即下載安裝？"):
            self.install_btn.set_enabled(False); self.install_btn.config(text="安裝中…"); self._set_engine_status("連線中…", 0)
            threading.Thread(target=self._update_all_worker, kwargs=dict(do_ytdlp="yt-dlp.exe" in missing, do_ffmpeg="FFmpeg" in missing), daemon=True).start()

    def check_update_ytdlp(self):
        self.install_btn.set_enabled(False); self.install_btn.config(text="檢查中…"); self._set_engine_status("查詢最新版本…", 0)
        threading.Thread(target=self._check_version_then_update, daemon=True).start()

    def _check_version_then_update(self):
        rem, loc = None, None
        with suppress(Exception):
            with urllib.request.urlopen(urllib.request.Request("https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest", headers={'User-Agent': 'Mozilla/5.0'}), timeout=15, context=ssl.create_default_context()) as r:
                rem = json.loads(r.read().decode()).get('tag_name', '').strip()
            loc = subprocess.run([self.ytdlp_exe, '--version'], capture_output=True, text=True, timeout=10, creationflags=_CF).stdout.strip()
        f_miss = not self.get_ffmpeg_location(); up_to_date = rem and loc and rem == loc; needs_dl = not os.path.exists(self.ytdlp_exe) or not up_to_date
        if up_to_date: self._set_engine_status(f"yt-dlp 已是最新版 ({loc})", 20)
        if not needs_dl and not f_miss:
            self.after(0, lambda: (self._set_engine_status(f"yt-dlp {loc} 已是最新", 100), self.install_btn.set_enabled(True), self.install_btn.config(text="更新引擎"), messagebox.showinfo("已是最新版", f"yt-dlp 目前版本：{loc}\nFFmpeg 已安裝")))
            return
        self._update_all_worker(do_ytdlp=needs_dl, do_ffmpeg=f_miss, local_ver=loc, remote_ver=rem)

    def _download_file_with_retries(self, urls, dst_path, validator, retries=3, timeout=60, urllib_progress=None):
        for url in urls:
            for attempt in range(retries):
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=timeout, context=ssl.create_default_context()) as resp, open(dst_path, 'wb') as out:
                        cl = resp.headers.get('Content-Length'); total = int(cl) if cl and str(cl).isdigit() else None; read_b = 0
                        while chunk := resp.read(65536):
                            out.write(chunk); read_b += len(chunk)
                            if urllib_progress: urllib_progress(min(1.0, read_b/total) if total else None, read_b, total)
                    if validator(dst_path) and os.path.getsize(dst_path) >= 1024: return
                except:
                    try:
                        if urllib_progress: urllib_progress(None, -1, None)
                        if sys.platform == 'win32': subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', f"$ProgressPreference='SilentlyContinue';Invoke-WebRequest -Uri '{url}' -OutFile '{dst_path}' -UseBasicParsing"], check=True, capture_output=True, timeout=max(90, timeout), creationflags=_CF)
                        if validator(dst_path) and os.path.getsize(dst_path) >= 1024: return
                    except: time.sleep(min(8, 1 + attempt * 2))
        raise RuntimeError()

    def _set_engine_status(self, text, pct): self.after(0, lambda: (setattr(self, '_eng_bar_pct', pct), self._redraw_engine_bar(), self.engine_status_var.set(text)))
    def _segment_progress_cb(self, label, lo, hi):
        return lambda frac, read, tot: self._set_engine_status(f"{label}（備援）" if read < 0 else (f"{label} {read/(1024*1024):.1f}M/{tot/(1024*1024):.1f}M" if frac and tot else f"{label} 下載中…"), (lo+hi)/2 if read < 0 else (lo + frac*(hi-lo) if frac else lo+(hi-lo)*0.35))

    def _update_all_worker(self, do_ytdlp=True, do_ffmpeg=True, local_ver=None, remote_ver=None):
        msgs = []
        if do_ytdlp:
            self._set_engine_status("下載 yt-dlp.exe…", 5); temp = self.ytdlp_exe + ".tmp"
            try:
                self._download_file_with_retries(["https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"], temp, _is_pe_exe, timeout=90, urllib_progress=self._segment_progress_cb("yt-dlp", 5, 46))
                if os.path.exists(self.ytdlp_exe):
                    with suppress(OSError): os.remove(self.ytdlp_exe + ".old")
                    os.replace(self.ytdlp_exe, self.ytdlp_exe + ".old")
                os.replace(temp, self.ytdlp_exe); msgs.append("yt-dlp.exe 更新成功")
            except Exception as e: msgs.append(f"yt-dlp.exe 失敗：{e}")
        if do_ffmpeg:
            self._set_engine_status("下載 FFmpeg…", lo := (48 if do_ytdlp else 5))
            try: self.install_ffmpeg_bundle(download_progress_cb=self._segment_progress_cb("FFmpeg", lo, 94)); msgs.append("FFmpeg 安裝成功")
            except Exception as e: msgs.append(f"FFmpeg 失敗：{e}")
        all_ok = all("失敗" not in m for m in msgs)
        self.after(0, lambda: (self._set_engine_status("完成" if all_ok else "更新未完成", 100 if all_ok else 50), self.install_btn.config(text="更新引擎"), self.install_btn.set_enabled(True), (messagebox.showinfo if all_ok else messagebox.showerror)("更新完成", "\n".join(msgs))))

    def _optimize_mp4_codecs(self, filepath, ffmpeg_loc):
        ffp, ffm = os.path.join(ffmpeg_loc, 'ffprobe.exe' if sys.platform=='win32' else 'ffprobe'), os.path.join(ffmpeg_loc, 'ffmpeg.exe' if sys.platform=='win32' else 'ffmpeg')
        try:
            streams = json.loads(subprocess.run([ffp, '-hide_banner', '-loglevel', 'error', '-print_format', 'json', '-show_streams', filepath], capture_output=True, text=True, timeout=30, creationflags=_CF).stdout).get('streams', [])
            need_aac = any(s.get('codec_type')=='audio' and s.get('codec_name','').lower() not in ('aac','mp3','mp2') for s in streams)
            need_h264 = any(s.get('codec_type') == 'video' and 'av1' in s.get('codec_name','').lower() for s in streams)
            if not need_aac and not need_h264: return
            args = (['-c:v', 'libx264', '-preset', 'medium', '-crf', '23'] if need_h264 else ['-c:v', 'copy']) + (['-c:a', 'aac', '-b:a', '192k'] if need_aac else ['-c:a', 'copy'])
            subprocess.run([ffm, '-hide_banner', '-loglevel', 'error', '-y', '-i', filepath] + args + ['-movflags', '+faststart', filepath + '.opt.mp4'], capture_output=True, timeout=600, creationflags=_CF, check=True)
            os.replace(filepath + '.opt.mp4', filepath)
        except:
            with suppress(OSError): os.remove(filepath + '.opt.mp4')

    def create_widgets(self):
        hd = tk.Frame(self, bg=SURFACE, pady=14); hd.pack(fill=tk.X)
        tk.Label(hd, text="▶  YT Downloader", bg=SURFACE, fg=TEXT_PRI, font=("Segoe UI", 15, "bold")).pack(side=tk.LEFT, padx=20)
        
        self.install_btn = FlatButton(hd, text="更新引擎", command=self.check_update_ytdlp, bg="#e8e8f0", fg=TEXT_SEC, hover_bg="#d0d0e0", font=("Segoe UI", 8), padx=10, pady=4)
        self.install_btn.pack(side=tk.RIGHT, padx=16)
        self.log_btn = FlatButton(hd, text="下載日誌", command=self._show_global_log_window, bg="#e8e8f0", fg=TEXT_SEC, hover_bg="#d0d0e0", font=("Segoe UI", 8), padx=10, pady=4)
        self.log_btn.pack(side=tk.RIGHT)
        
        self.engine_bar_canvas = tk.Canvas(hd, height=2, bg=SURFACE, highlightthickness=0, bd=0); self.engine_bar_canvas.pack(side=tk.BOTTOM, fill=tk.X)
        self.engine_bar_canvas.bind("<Configure>", lambda e: self._redraw_engine_bar())
        self.engine_status_var = tk.StringVar(); tk.Label(self, textvariable=self.engine_status_var, bg=BG, fg=TEXT_SEC, font=FONT_SMALL).pack(fill=tk.X, padx=20)
        
        ip = tk.Frame(self, bg=BG, pady=10); ip.pack(fill=tk.X, padx=16)
        uw = tk.Frame(ip, bg=SURFACE, padx=12, pady=8, highlightthickness=1, highlightbackground=BORDER); uw.pack(fill=tk.X)
        tk.Label(uw, text="YouTube 連結", bg=SURFACE, fg=TEXT_SEC, font=("Segoe UI", 7, "bold")).pack(anchor="w")
        er = tk.Frame(uw, bg=SURFACE); er.pack(fill=tk.X, pady=(4, 0))
        self.url_entry = tk.Entry(er, bg=SURFACE, fg=TEXT_PRI, insertbackground=TEXT_PRI, relief=tk.FLAT, font=("Segoe UI", 10), bd=0)
        self.url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.url_entry.bind("<Button-1>", self.paste_from_clipboard)
        self.url_entry.bind("<KeyRelease>", lambda e: self.after(60, self._check_and_auto_trigger))
        self.url_hint_var = tk.StringVar(value="點擊自動貼上"); tk.Label(er, textvariable=self.url_hint_var, bg=SURFACE, fg=TEXT_SEC, font=FONT_SMALL).pack(side=tk.RIGHT)
        
        or_ = tk.Frame(self, bg=BG); or_.pack(fill=tk.X, padx=16, pady=(8, 0))
        ff = tk.Frame(or_, bg=BG); ff.pack(side=tk.LEFT)
        self.format_var = tk.StringVar(value=self._cfg.get("format", "mp3"))
        for f, l in (("mp3", "MP3"), ("mp4", "MP4"), ("both", "兩者")):
            tk.Radiobutton(ff, text=l, variable=self.format_var, value=f, bg=BG, fg=TEXT_SEC, selectcolor=BG, font=("Segoe UI", 9, "bold"), indicatoron=False, relief=tk.FLAT, bd=0, padx=14, pady=6, cursor="hand2").pack(side=tk.LEFT, padx=(0, 4))
        self._style_radio_buttons(ff); self.format_var.trace_add("write", lambda *_: self._style_radio_buttons(ff))
        
        self._qual_frame = tk.Frame(or_, bg=BG); self._qual_frame.pack(side=tk.LEFT, padx=(16, 0))
        tk.Label(self._qual_frame, text="音質", bg=BG, fg=TEXT_SEC, font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=(0, 6))
        self.quality_var = tk.StringVar(value=self._cfg.get("quality", "320"))
        ttk.Combobox(self._qual_frame, textvariable=self.quality_var, values=["128", "192", "256", "320"], state="readonly", width=5, font=("Segoe UI", 9)).pack(side=tk.LEFT)
        tk.Label(self._qual_frame, text="kbps", bg=BG, fg=TEXT_SEC, font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=(4, 0))
        
        self.dl_btn = FlatButton(or_, text="  ↓  下載", command=self.start_download, bg=ACCENT, fg="white", hover_bg=ACCENT2, font=("Segoe UI", 10, "bold"), padx=22, pady=7)
        self.dl_btn.pack(side=tk.RIGHT)
        
        fdf = tk.Frame(self, bg=BG, pady=6); fdf.pack(fill=tk.X, padx=16)
        tk.Label(fdf, text="📁", bg=BG, fg=TEXT_SEC, font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.folder_var = tk.StringVar(value=self._cfg.get("download_path", "") or "尚未選擇儲存資料夾")
        fl = tk.Label(fdf, textvariable=self.folder_var, bg=BG, fg=TEXT_SEC, font=FONT_SMALL, cursor="hand2", anchor="w")
        fl.pack(side=tk.LEFT, padx=(6, 0), fill=tk.X, expand=True)
        fl.bind("<Button-1>", lambda e: self._browse_folder())
        fl.bind("<Enter>", lambda e: fl.config(fg=TEXT_PRI))
        fl.bind("<Leave>", lambda e: fl.config(fg=TEXT_SEC))
        tk.Label(fdf, text="變更", bg=BG, fg=ACCENT, font=("Segoe UI", 8), cursor="hand2").pack(side=tk.RIGHT)
        
        wf = tk.Frame(self, bg=BG, pady=4); wf.pack(fill=tk.X, padx=16)
        self.watch_var = tk.BooleanVar(value=self._cfg.get("clipboard_watch", False))
        self._watch_btn = tk.Label(wf, bg=BG, cursor="hand2"); self._watch_btn.pack(side=tk.LEFT)
        self._watch_btn.bind("<Button-1>", lambda e: (self.watch_var.set(not self.watch_var.get()), setattr(self, '_last_clip', ''), self._update_btn_labels(), self._poll_clipboard() if self.watch_var.get() else None))
        
        self.topmost_var = tk.BooleanVar(value=self._cfg.get("always_on_top", False))
        self._topmost_btn = tk.Label(wf, bg=BG, cursor="hand2"); self._topmost_btn.pack(side=tk.LEFT, padx=(16, 0))
        self._topmost_btn.bind("<Button-1>", lambda e: (self.topmost_var.set(not self.topmost_var.get()), self.wm_attributes("-topmost", self.topmost_var.get()), self._update_btn_labels()))
        self._update_btn_labels()
        
        tk.Frame(self, height=1, bg=BORDER).pack(fill=tk.X, padx=0, pady=(8, 0))
        qh = tk.Frame(self, bg=BG, pady=8); qh.pack(fill=tk.X, padx=16)
        tk.Label(qh, text="下載佇列", bg=BG, fg=TEXT_SEC, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
        self.queue_count_var = tk.StringVar(); tk.Label(qh, textvariable=self.queue_count_var, bg=BG, fg=ACCENT, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=6)
        
        lo_ = tk.Frame(self, bg=BG); lo_.pack(fill=tk.BOTH, expand=True)
        self.canvas = tk.Canvas(lo_, bg=BG, bd=0, highlightthickness=0)
        scr = ttk.Scrollbar(lo_, orient="vertical", command=self.canvas.yview); scr.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.configure(yscrollcommand=scr.set); self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        self.rows_container = tk.Frame(self.canvas, bg=BG)
        self._canvas_win = self.canvas.create_window((0, 0), window=self.rows_container, anchor="nw")
        self.rows_container.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self._canvas_win, width=e.width))
        self.empty_label = tk.Label(self.rows_container, text="貼上 YouTube 連結，按「↓ 下載」開始", bg=BG, fg=BORDER, font=("Segoe UI", 10))
        self.empty_label.pack(pady=40)
        
        for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"): self.bind_all(event, self._on_mousewheel, add="+")

    def _style_radio_buttons(self, frame):
        fmt = self.format_var.get()
        for c in frame.winfo_children():
            if isinstance(c, tk.Radiobutton):
                sel = c['value'] == fmt
                c.config(bg=ACCENT if sel else "#e8e8f0", fg="white" if sel else TEXT_PRI, selectcolor=ACCENT if sel else "#e8e8f0")
        if hasattr(self, '_qual_frame'): self._qual_frame.pack(side=tk.LEFT, padx=(16, 0)) if fmt in ('mp3', 'both') else self._qual_frame.pack_forget()

    def _redraw_engine_bar(self):
        w = self.engine_bar_canvas.winfo_width(); self.engine_bar_canvas.delete("all")
        if self._eng_bar_pct > 0: self.engine_bar_canvas.create_rectangle(0, 0, int(w * self._eng_bar_pct / 100), 2, fill=ACCENT, outline="")

    def _browse_folder(self):
        cur = self.folder_var.get(); path = filedialog.askdirectory(title="選擇儲存資料夾", initialdir=cur if os.path.isdir(cur) else os.path.expanduser("~"))
        if path: self.folder_var.set(path); self._cfg["download_path"] = path; save_config(self._cfg)

    def paste_from_clipboard(self, event=None):
        with suppress(tk.TclError):
            clip = self.clipboard_get().strip()
            # 📌 網址過濾：若不符合 YouTube 特徵，直接靜默 return
            if "youtube.com" in clip or "youtu.be" in clip:
                if self.url_entry.get().strip() != clip: self.url_entry.delete(0, tk.END); self.url_entry.insert(0, clip)
                self._check_and_auto_trigger()

    def _check_and_auto_trigger(self):
        url = self.url_entry.get().strip()
        # 📌 網址過濾：若不符合 YouTube 特徵，直接靜默 return
        if "youtube.com" in url or "youtu.be" in url:
            if self._url_already_queued(url, self.format_var.get()):
                self.url_hint_var.set("已在佇列中"); self.after(1200, lambda: self.url_hint_var.set("點擊自動貼上"))
                return
            self.url_hint_var.set("⚡ 偵測到，下載中…"); self.after(1200, lambda: self.url_hint_var.set("點擊自動貼上")); self.start_download(_url=url)

    def _url_already_queued(self, url, fmt=None):
        nm = lambda u: (f"youtu.be/{p.path.lstrip('/').split('/')[0]}" if (p := urllib.parse.urlparse(u.strip())).netloc == "youtu.be" else (f"youtube.com/v/{v[0]}" if (v := urllib.parse.parse_qs(p.query).get("v", [None])[0]) else u.strip()))
        with self._row_lock: return any(nm(r.url) == nm(url) and (fmt is None or r.fmt == fmt) for r in self._download_rows)

    def _update_btn_labels(self):
        self._watch_btn.config(text="  ◉  自動監聽剪貼簿（開啟中）" if self.watch_var.get() else "  ○  自動監聽剪貼簿", fg=ACCENT if self.watch_var.get() else TEXT_SEC)
        self._topmost_btn.config(text="  ◉  永遠在最上層（開啟中）" if self.topmost_var.get() else "  ○  永遠在最上層", fg=ACCENT if self.topmost_var.get() else TEXT_SEC)
        self._cfg["clipboard_watch"], self._cfg["always_on_top"] = self.watch_var.get(), self.topmost_var.get(); save_config(self._cfg)

    def _poll_clipboard(self):
        if not self.watch_var.get(): return
        with suppress(tk.TclError):
            clip = self.clipboard_get().strip()
            # 📌 網址過濾：若不符合 YouTube 特徵，直接靜默 return
            if clip and clip != self._last_clip and ("youtube.com" in clip or "youtu.be" in clip):
                self._last_clip = clip
                if not self._url_already_queued(clip, self.format_var.get()): self.start_download(_url=clip)
        self._clipboard_watch_id = self.after(1000, self._poll_clipboard)

    # 📌 【精簡與防空殼重構核心】：抽離 yt-dlp 事前網址有效性檢查 (非同步)
    def start_download(self, _url=None):
        url = (_url or self.url_entry.get()).strip()
        if not ("youtube.com" in url or "youtu.be" in url): return
        
        if v := urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get('v', [None])[0]: url = f"https://www.youtube.com/watch?v={v}"
        fmt = self.format_var.get()
        if self._url_already_queued(url, fmt): return
        if not os.path.exists(self.ytdlp_exe) or not self.get_ffmpeg_location(): messagebox.showwarning("缺少引擎", "請先點擊右上角「更新引擎」安裝核心。"); return
        dp = self.folder_var.get().strip()
        if not dp or not os.path.isdir(dp):
            if not (dp := filedialog.askdirectory(title="選擇儲存資料夾", initialdir=os.path.expanduser("~"))): return
            self.folder_var.set(dp)
        self._cfg["download_path"], self._cfg["quality"], self._cfg["format"] = dp, self.quality_var.get(), fmt; save_config(self._cfg)
        
        # 📌 關鍵修正：在背景預先執行 yt-dlp --simulate 解析網址，解析成功才建卡片，徹底不開無效錯誤卡片！
        def _pre_check_and_run():
            floc = self.get_ffmpeg_location()
            check_cmd = [self.ytdlp_exe] + self._common_ytdlp_cmd_args() + ['--no-colors', '--simulate', '--print', 'title', url]
            try:
                res = subprocess.run(check_cmd, capture_output=True, text=True, creationflags=_CF, timeout=60)
            except Exception as e:
                self.after(0, lambda: self.add_global_log("網址過濾", f"❌ 網址解析逾時/失敗（不予下載建卡）：{url} | 原因：{e}"))
                return

            if res.returncode != 0:
                # 解析失敗：靜默不處理、不建卡片，只把細節丟給頂部下載日誌供排查
                self.after(0, lambda: self.add_global_log("網址過濾", f"❌ 網址解析失敗（不予下載建卡）：{url} | 原因：{res.stderr.strip()}"))
                return
            
            # 解析成功：回到主視窗執行緒建立 DownloadCard 並排入下載佇列
            title_resolved = res.stdout.strip() or "未命名影片"
            self.after(0, lambda: self._execute_confirmed_download(url, dp, fmt, title_resolved, floc))

        threading.Thread(target=_pre_check_and_run, daemon=True).start()
        self.url_entry.delete(0, tk.END)

    def _execute_confirmed_download(self, url, dp, fmt, title, floc):
        with self._row_lock:
            if self.empty_label.winfo_exists(): self.empty_label.destroy()
            card = DownloadCard(self.rows_container, url, len(self._download_rows), fmt, open_file_cb=self._reveal_file_in_explorer)
            card.set_title(title)
            self._download_rows.append(card)
            for c in reversed(self._download_rows): c.pack(fill=tk.X)
            self.queue_count_var.set(f"{len(self._download_rows)} 首")
            
        threading.Thread(target=self.download_both if fmt == 'both' else self.download_media, args=(url, dp, card, self.quality_var.get(), floc) if fmt == 'both' else (url, dp, card, self.quality_var.get(), fmt, floc), daemon=True).start()

    def _repack_download_cards(self):
        for c in self._download_rows:
            with suppress(Exception): c.pack_forget()
        for c in reversed(self._download_rows): c.pack(fill=tk.X)

    def _on_mousewheel(self, event):
        with suppress(Exception):
            w = self.winfo_containing(self.winfo_pointerx(), self.winfo_pointery())
            while w and w != self.canvas: w = getattr(w, "master", None)
            if w: self.canvas.yview_scroll(int(-1 * (event.delta / 120)) if event.delta else (-1 if event.num == 4 else 1), "units")

    def _reveal_file_in_explorer(self, filepath):
        if sys.platform != "win32":
            with suppress(Exception):
                if sys.platform == "darwin": subprocess.Popen(["open", "-R", filepath])
                else: subprocess.Popen(["xdg-open", os.path.dirname(filepath)])
            return

        p = os.path.normpath(os.path.abspath(filepath))
        ps = rf"""
$p = "{p}"; if (-not (Test-Path -LiteralPath $p)) {{ exit 0 }}
$f = Split-Path -LiteralPath $p; $l = Split-Path -Leaf $p; $fN = ([IO.Path]::GetFullPath($f)).TrimEnd('\').ToLowerInvariant()
$t = @((New-Object -ComObject Shell.Application).Windows()) | Where-Object {{ $_.Document.Folder.Self.Path -and ([IO.Path]::GetFullPath($_.Document.Folder.Self.Path)).TrimEnd('\').ToLowerInvariant() -eq $fN }} | Select-Object -First 1
if ($t) {{
  $h = [IntPtr]$t.HWND; $sig = '[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h); [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int m);'
  $u = Add-Type -Namespace Win32 -Name U -MemberDefinition $sig -PassThru
  $u::ShowWindow($h, 9); $u::SetForegroundWindow($h) | Out-Null
  $item = $t.Document.Folder.ParseName($l); if ($item) {{ $t.Document.SelectItem($item, 57); $t.Focus() }}
}} else {{ Start-Process explorer.exe -ArgumentList '/select,', $p }}
"""
        threading.Thread(target=lambda: subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", base64.b64encode(ps.encode('utf-16-le')).decode('utf-8')], creationflags=_CF), daemon=True).start()

    def _handle_download_error(self, card, e): 
        self.after(0, lambda: (
            self.add_global_log(f"卡片 #{card.index+1:02d}", f"❌ 下載失敗：{e}"), 
            card.set_status("失敗", "error")
        ))

    def download_both(self, url, dp, card, quality, floc):
        try:
            for l, f, lo, hi in [("MP3", 'mp3', 0, 50), ("MP4", 'mp4', 50, 100)]:
                self.after(0, lambda l=l: (card.set_status(f"下載 {l}…", "active"), self.add_global_log(f"卡片 #{card.index+1:02d}", f"▶ 開始下載 {l}")))
                self._download_core(url, dp, card, quality, f, floc, pct_lo=lo, pct_hi=hi, success_log=f"✅ {l} 完成：{{f}}")
            self.after(0, lambda: (card.set_progress(100), card.set_status("完成", "success"), self.add_global_log(f"卡片 #{card.index+1:02d}", "✅ MP3 + MP4 全部下載完成")))
        except Exception as e: self._handle_download_error(card, e)

    def _download_core(self, url, dp, card, qual, fmt, floc, pct_lo=0, pct_hi=100, success_log=None):
        t0 = time.time()
        cmd = [self.ytdlp_exe] + self._common_ytdlp_cmd_args() + ['--no-colors', '--newline', '--progress', '--ffmpeg-location', floc, '--print', 'after_move:YTDL_FILE:%(filepath)s']
        cmd += ['-x', '--audio-format', 'mp3', '--audio-quality', qual] if fmt == 'mp3' else ['-f', 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best', '--merge-output-format', 'mp4']
        ext = "mp3" if fmt == "mp3" else "mp4"
        cmd += ['-o', os.path.join(dp, f"%(title)s.{ext}"), url]
        
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=_CF, bufsize=0)
        errs, a_file, enc, last_pct, buf = [], None, (locale.getpreferredencoding(False) or 'utf-8'), -1, b""
        card_tag = f"卡片 #{card.index+1:02d}"
        
        def parse_line(line_str):
            nonlocal a_file, last_pct
            line_str = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', line_str.strip())
            if not line_str: return
            if '%' in line_str and (m := re.search(r'(\d+(?:\.\d+)?)%', line_str)):
                cur_pct = float(m.group(1))
                self.after(0, lambda p=pct_lo + cur_pct * (pct_hi - pct_lo) / 100, r=cur_pct: (card.set_progress(p), card.set_status(f"{r:.0f}%", "active")))
                if int(cur_pct) != last_pct and int(cur_pct) % 5 == 0:
                    last_pct = int(cur_pct)
                    self.after(0, lambda: self.add_global_log(card_tag, f"[下載與轉換進度] {cur_pct:.1f}%"))
            elif line_str.startswith('YTDL_FILE:'):
                fpath = line_str[10:].strip().strip('"')
                if fpath and fpath.lower() not in ("na", "none", "null"):
                    a_file = fpath
                    self.after(0, lambda: card.set_file(fpath))
            elif any(k in line_str for k in ('ERROR', 'Unable', 'HTTP Error')): errs.append(line_str)
            elif not any(x in line_str for x in ('downloading', '[download]')): self.after(0, lambda: self.add_global_log(card_tag, line_str))

        while True:
            chunk = p.stdout.read(4096)
            if not chunk: break
            buf += chunk
            while b"\n" in buf or b"\r" in buf:
                idx = min([buf.find(b"\n"), buf.find(b"\r")])
                if idx == -1: idx = max([buf.find(b"\n"), buf.find(b"\r")])
                line_b, buf = buf[:idx], buf[idx + 1:]
                with suppress(Exception): parse_line(line_b.decode(enc, errors='replace'))
        
        if buf:
            with suppress(Exception): parse_line(buf.decode(enc, errors='replace'))
        
        p.wait(); fin = a_file or os.path.join(dp, f"video.{ext}")
        if p.returncode != 0: raise Exception(errs[-1] if errs else "下載失敗，請更新引擎後再試")
        if ext == "mp4": self.after(0, lambda: card.set_status("後處理…", "active")); self._optimize_mp4_codecs(fin, floc)
        
        guess = fin
        with suppress(Exception):
            cand = [(st.st_mtime, os.path.join(dp, n)) for n in os.listdir(dp) if n.lower().endswith(f".{ext}") and (st := os.stat(os.path.join(dp, n))).st_mtime >= (t0 - 3)]
            if cand: guess = sorted(cand, reverse=True)[0][1]
        self.after(0, lambda: card.set_file(guess))
        if success_log: self.after(0, lambda: self.add_global_log(card_tag, success_log.format(f=guess)))
        return guess

    def download_media(self, url, dp, card, qual, fmt, floc):
        try:
            self._download_core(url, dp, card, qual, fmt, floc, success_log="✅ 下載完成：{f}")
            self.after(0, lambda: (card.set_progress(100), card.set_status("完成", "success")))
        except Exception as e: self._handle_download_error(card, e)

if __name__ == "__main__":
    YouTubeDownloaderApp().mainloop()