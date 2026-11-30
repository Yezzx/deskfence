#!/usr/bin/env python3
"""
DeskFence — rapikan desktop ala "fences" + perintah AI.

Fitur:
  • Tampilan fence: file desktop dikelompokkan per kategori (Hari Ini, Dokumen, Gambar, Kode, dst).
  • Rapikan per kategori: file dipindah ke folder  <Desktop>/DeskFence/<Kategori>  (ada pratinjau dulu).
  • Rapikan nama: buang "Copy of", " - Copy", "(1)", underscore ganda, ekstensi kapital.
  • Perintah AI (opsional, Gemini): "kumpulin semua file skripsi jadi satu folder", dll.
  • Undo: semua pemindahan/rename tercatat dan bisa dibatalkan.
  • Cari file, klik dua kali untuk membuka, klik kanan untuk menu.

Shortcut (.lnk/.url) dan folder tidak pernah dipindah.
Butuh Python 3.8+ saja (tkinter bawaan). Tidak ada library tambahan.

Pemakaian:
    python deskfence.py              # buka Desktop
    python deskfence.py D:\\Unduhan   # buka folder lain
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, date
from pathlib import Path

APP_NAME = "DeskFence"
__version__ = "1.1.0"
ORG_DIR = "DeskFence"                      # folder hasil rapikan di dalam target
DATA_DIR = Path.home() / ".deskfence"
HISTORY_FILE = DATA_DIR / "history.json"
CONFIG_FILE = DATA_DIR / "config.json"
SCAN_LIMIT = 5000

CATEGORIES = {
    "Dokumen": {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".epub", ".tex", ".bib"},
    "Presentasi": {".ppt", ".pptx", ".odp", ".key"},
    "Spreadsheet": {".xls", ".xlsx", ".xlsm", ".csv", ".ods"},
    "Gambar": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".heic", ".tif", ".tiff", ".ico"},
    "Video": {".mp4", ".mkv", ".mov", ".avi", ".wmv", ".webm", ".flv", ".m4v"},
    "Audio": {".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg", ".opus", ".wma"},
    "Arsip": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso"},
    "Kode": {".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".c", ".cpp", ".h", ".hpp", ".java",
             ".json", ".ipynb", ".sh", ".bat", ".ps1", ".php", ".go", ".rs", ".sql", ".yaml", ".yml",
             ".xml", ".kt", ".dart", ".m", ".r", ".ino", ".cs", ".pcap", ".pcapng", ".conf", ".rules"},
    "Installer": {".exe", ".msi", ".apk", ".dmg", ".pkg", ".deb", ".rpm", ".appimage"},
    "Desain": {".psd", ".ai", ".fig", ".xd", ".sketch", ".blend", ".fbx", ".obj", ".stl",
               ".unitypackage", ".pkt", ".drawio", ".vsdx"},
}
EXT2CAT = {ext: cat for cat, exts in CATEGORIES.items() for ext in exts}
ICONS = {
    "Hari Ini": "🕘", "Dokumen": "📄", "Presentasi": "📊", "Spreadsheet": "📈", "Gambar": "🖼️",
    "Video": "🎬", "Audio": "🎵", "Arsip": "🗜️", "Kode": "💻", "Installer": "📦", "Desain": "🎨",
    "Folder": "📁", "Shortcut": "🔗", "Lainnya": "🗂️",
}
SKIP_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}
SHORTCUT_EXT = {".lnk", ".url"}
NO_RENAME = {"Kode", "Shortcut", "Installer"}


# ───────────────────────────── core ─────────────────────────────

@dataclass
class Item:
    path: Path
    is_dir: bool
    in_org: bool          # sudah ada di folder DeskFence
    fence: str
    mtime: float
    size: int

    @property
    def name(self):
        return self.path.name


def default_target() -> Path:
    if os.name == "nt":
        try:
            import winreg
            key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                val, _ = winreg.QueryValueEx(k, "Desktop")
            p = Path(os.path.expandvars(val))
            if p.is_dir():
                return p
        except Exception:
            pass
    for cand in (Path.home() / "Desktop", Path.home() / "OneDrive" / "Desktop"):
        if cand.is_dir():
            return cand
    return Path.home()


def category_for(name: str) -> str:
    ext = Path(name).suffix.lower()
    if ext in SHORTCUT_EXT:
        return "Shortcut"
    return EXT2CAT.get(ext, "Lainnya")


def _skip(p: Path) -> bool:
    n = p.name.lower()
    return n in SKIP_NAMES or n.startswith("~$") or n.startswith(".")


def _item(p: Path, is_dir: bool, in_org: bool, fence: str):
    try:
        st = p.stat()
        return Item(p, is_dir, in_org, fence, st.st_mtime, 0 if is_dir else st.st_size)
    except OSError:
        return None


def scan(target: Path):
    """Daftar item di target + isi folder DeskFence (dikelompokkan per subfolder)."""
    items = []
    org = target / ORG_DIR
    try:
        entries = sorted(target.iterdir(), key=lambda x: x.name.lower())
    except OSError:
        return items
    for p in entries:
        if _skip(p) or p == org:
            continue
        is_dir = p.is_dir()
        it = _item(p, is_dir, False, "Folder" if is_dir else category_for(p.name))
        if it:
            items.append(it)
    if org.is_dir():
        for sub in sorted(org.iterdir(), key=lambda x: x.name.lower()):
            if _skip(sub):
                continue
            if sub.is_file():
                it = _item(sub, False, True, category_for(sub.name))
                if it:
                    items.append(it)
                continue
            for root, dirs, files in os.walk(sub):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for f in sorted(files, key=str.lower):
                    fp = Path(root) / f
                    if _skip(fp):
                        continue
                    it = _item(fp, False, True, sub.name)
                    if it:
                        items.append(it)
                    if len(items) >= SCAN_LIMIT:
                        return items
    return items


def unique_path(dst: Path, taken: set, src: Path = None) -> Path:
    """Cari nama tujuan yang belum dipakai: 'file.pdf' -> 'file (1).pdf' -> ..."""
    def busy(p):
        if str(p).lower() in taken:
            return True
        if p.exists():
            try:
                return not (src and src.exists() and os.path.samefile(p, src))
            except OSError:
                return True
        return False

    if not busy(dst):
        return dst
    stem, ext, n = dst.stem, dst.suffix, 1
    while True:
        cand = dst.with_name(f"{stem} ({n}){ext}")
        if not busy(cand):
            return cand
        n += 1


def movable(it: Item) -> bool:
    return not it.is_dir and it.fence != "Shortcut"


def plan_by_category(items, target: Path):
    org = target / ORG_DIR
    plan, taken = [], set()
    for it in items:
        if it.in_org or not movable(it):
            continue
        dst = unique_path(org / it.fence / it.name, taken)
        taken.add(str(dst).lower())
        plan.append((it.path, dst))
    return plan


def clean_name(name: str) -> str:
    p = Path(name)
    stem, ext = p.stem, p.suffix
    s = re.sub(r"^(copy of|salinan dari|salinan)\s+", "", stem, flags=re.I)
    s = re.sub(r"\s*-\s*(copy|salinan)(\s*\(\d+\))?$", "", s, flags=re.I)
    s = re.sub(r"\s*\(\d+\)$", "", s)
    s = re.sub(r"_{2,}", "_", s)
    s = re.sub(r"\s+", " ", s).strip(" .-_")
    return (s or stem) + ext.lower()


def plan_rename(items):
    plan, taken = [], set()
    for it in items:
        if not movable(it) or category_for(it.name) in NO_RENAME:
            continue
        new = clean_name(it.name)
        if new == it.name:
            continue
        dst = unique_path(it.path.with_name(new), taken, src=it.path)
        if dst.name == it.name:
            continue
        taken.add(str(dst).lower())
        plan.append((it.path, dst))
    return plan


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def apply_plan(plan, label: str):
    """Jalankan rencana pindah/rename dan catat ke riwayat (buat Undo)."""
    done, errors = [], []
    for src, dst in plan:
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.parent == dst.parent and src.name.lower() == dst.name.lower():
                tmp = src.with_name(src.name + ".dfrename")      # rename beda kapital di Windows
                os.rename(src, tmp)
                os.rename(tmp, dst)
            else:
                shutil.move(str(src), str(dst))
            done.append([str(src), str(dst)])
        except Exception as e:
            errors.append(f"{src.name}: {e}")
    if done:
        hist = _load_json(HISTORY_FILE, [])
        hist.append({"time": datetime.now().isoformat(timespec="seconds"), "label": label, "moves": done})
        _save_json(HISTORY_FILE, hist[-50:])
    return done, errors


def _prune_empty(start: Path, stop: Path):
    d = start
    while d != stop and stop in d.parents:
        try:
            d.rmdir()
        except OSError:
            break
        d = d.parent


def undo_last(target: Path):
    hist = _load_json(HISTORY_FILE, [])
    if not hist:
        return None, [], []
    batch = hist.pop()
    restored, errors, taken = [], [], set()
    for src, dst in reversed(batch["moves"]):
        s, d = Path(src), Path(dst)
        if not d.exists():
            errors.append(f"{d.name}: sudah tidak ada")
            continue
        back = unique_path(s, taken, src=d)
        taken.add(str(back).lower())
        try:
            back.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(d), str(back))
            restored.append(back)
            _prune_empty(d.parent, target)
        except Exception as e:
            errors.append(f"{d.name}: {e}")
    _save_json(HISTORY_FILE, hist)
    return batch, restored, errors


# ───────────────────────────── AI ─────────────────────────────

def load_config():
    cfg = _load_json(CONFIG_FILE, {})
    cfg.setdefault("api_key", "")
    cfg.setdefault("model", "gemini-2.5-flash")
    if os.environ.get("GEMINI_API_KEY"):
        cfg["api_key"] = os.environ["GEMINI_API_KEY"]
    return cfg


def save_config(cfg):
    _save_json(CONFIG_FILE, cfg)


def _safe_folder(folder: str):
    """Bersihkan path folder dari AI: tanpa '..', karakter ilegal, maksimal 3 tingkat."""
    parts = []
    for part in re.split(r"[\\/]+", str(folder)):
        part = re.sub(r'[<>:"|?*\x00-\x1f]', "", part).strip(" .")
        if not part or part == "..":
            continue
        parts.append(part[:60])
    return parts[:3]


def build_ai_prompt(files, org: Path, instruction: str) -> str:
    lines = []
    for i, it in enumerate(files):
        rel = it.path.relative_to(org).as_posix() if it.in_org else it.name
        lines.append(f"{i}|{rel}|{it.size // 1024}KB|{datetime.fromtimestamp(it.mtime):%Y-%m-%d}")
    return (
        "Kamu asisten yang merapikan file di desktop. Berikut daftar file "
        "(format: id|lokasi sekarang|ukuran|tanggal diubah):\n"
        + "\n".join(lines)
        + f"\n\nInstruksi pengguna: {instruction}\n\n"
        "Kembalikan HANYA JSON dengan bentuk:\n"
        '{"summary": "ringkasan singkat rencana dalam bahasa Indonesia",'
        ' "moves": [{"id": 0, "folder": "Nama Folder/Sub Folder", "new_name": "opsional nama baru dengan ekstensi"}]}\n'
        "Aturan: hanya sertakan file yang perlu dipindah atau diganti namanya. 'folder' adalah path relatif "
        "(maks 3 tingkat) di dalam folder hasil rapikan; isi \"\" jika file tetap di folder saat ini. "
        "Jangan ubah ekstensi file. Jangan menebak isi file di luar nama dan metadatanya."
    )


def plan_from_ai_response(data: dict, files, target: Path):
    """Ubah jawaban JSON dari AI jadi rencana pindah yang aman (tidak keluar dari folder target)."""
    org = target / ORG_DIR
    plan, taken = [], set()
    for mv in data.get("moves", []):
        try:
            it = files[int(mv["id"])]
        except (KeyError, ValueError, IndexError, TypeError):
            continue
        folder = mv.get("folder", "")
        parts = _safe_folder(folder) if folder else None
        new_name = it.name
        if mv.get("new_name"):
            cand = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(mv["new_name"])).strip(" .")
            if cand:
                if Path(cand).suffix.lower() != it.path.suffix.lower():
                    cand = Path(cand).stem + it.path.suffix
                new_name = cand
        parent = org.joinpath(*parts) if parts else it.path.parent
        dst = unique_path(parent / new_name, taken, src=it.path)
        if dst == it.path:
            continue
        taken.add(str(dst).lower())
        plan.append((it.path, dst))
    return plan, data.get("summary", "")


def ai_plan(items, target: Path, instruction: str, cfg):
    files = [it for it in items if movable(it)][:800]
    if not files:
        raise RuntimeError("Tidak ada file yang bisa diatur.")
    prompt = build_ai_prompt(files, target / ORG_DIR, instruction)
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/{cfg['model']}:generateContent"
           f"?key={cfg['api_key']}")
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            resp = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="ignore")[:400]
        raise RuntimeError(f"API error {e.code}: {detail}")
    text = resp["candidates"][0]["content"]["parts"][0]["text"]
    text = re.sub(r"^```(json)?|```$", "", text.strip()).strip()
    return plan_from_ai_response(json.loads(text), files, target)


# ───────────────────────────── helpers ─────────────────────────────

def open_path(p: Path):
    try:
        if os.name == "nt":
            os.startfile(str(p))
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except Exception as e:
        raise RuntimeError(str(e))


def reveal_path(p: Path):
    if os.name == "nt":
        subprocess.Popen(["explorer", "/select,", str(p)])
    elif platform.system() == "Darwin":
        subprocess.Popen(["open", "-R", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p.parent)])


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


# ───────────────────────────── GUI ─────────────────────────────

def run_gui(start_dir: Path = None):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, simpledialog

    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    BG, CARD, ACCENT, TEXT, MUTED, LINE = "#eef1f6", "#ffffff", "#4f6bed", "#1f2430", "#7a8194", "#dfe3ea"
    DONE = "#2f7d4f"                       # warna file yang sudah dirapikan
    FONT = "Segoe UI" if os.name == "nt" else "Helvetica"

    class App(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title(f"{APP_NAME} — rapikan desktop")
            self.geometry("1180x760")
            self.minsize(720, 480)
            self.configure(bg=BG)
            self.target = start_dir or default_target()
            self.items = []
            self.cols = 0
            self.list_map = {}
            self._resize_job = None
            self.cfg = load_config()

            st = ttk.Style(self)
            try:
                st.theme_use("clam")
            except tk.TclError:
                pass
            st.configure("TButton", font=(FONT, 10), padding=(10, 6), background=CARD, borderwidth=1)
            st.configure("Accent.TButton", foreground="white", background=ACCENT)
            st.map("Accent.TButton", background=[("active", "#3e57d6")])
            st.configure("Treeview", font=(FONT, 10), rowheight=24)
            st.configure("Treeview.Heading", font=(FONT, 10, "bold"))

            self._build_top()
            self._build_body()
            self.status = tk.Label(self, text="", anchor="w", bg=BG, fg=MUTED, font=(FONT, 9), padx=14)
            self.status.pack(fill="x", side="bottom", pady=(0, 6))
            self.refresh()

        # ── layout ──
        def _build_top(self):
            top = tk.Frame(self, bg=BG, padx=14, pady=10)
            top.pack(fill="x")
            title = tk.Frame(top, bg=BG)
            title.pack(fill="x")
            tk.Label(title, text="▦ " + APP_NAME, font=(FONT, 18, "bold"), bg=BG, fg=TEXT).pack(side="left")
            tk.Label(title, text="  Make room for what matters.", font=(FONT, 10), bg=BG, fg=MUTED).pack(side="left", pady=(6, 0))
            self.folder_lbl = tk.Label(title, text="", font=(FONT, 9), bg=BG, fg=MUTED, cursor="hand2")
            self.folder_lbl.pack(side="right")
            self.folder_lbl.bind("<Button-1>", lambda e: self.choose_folder())

            bar = tk.Frame(top, bg=BG, pady=8)
            bar.pack(fill="x")
            self.search_var = tk.StringVar()
            self.search_var.trace_add("write", lambda *a: self.render())
            se = tk.Entry(bar, textvariable=self.search_var, font=(FONT, 11), relief="flat",
                          highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT, bg=CARD)
            se.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 10))
            self.bind("<Control-f>", lambda e: se.focus_set())
            tk.Label(bar, text="🔍", bg=CARD).place(in_=se, relx=1.0, x=-28, rely=0.5, anchor="w")

            for txt, cmd, style in (
                ("✨ Rapikan per kategori", self.do_sort, "Accent.TButton"),
                ("✏️ Rapikan nama", self.do_rename, "TButton"),
                ("🤖 Perintah AI", self.do_ai, "TButton"),
                ("↩️ Undo", self.do_undo, "TButton"),
                ("🔄", self.refresh, "TButton"),
                ("📂", self.choose_folder, "TButton"),
            ):
                ttk.Button(bar, text=txt, command=cmd, style=style).pack(side="left", padx=3)

        def _build_body(self):
            wrap = tk.Frame(self, bg=BG)
            wrap.pack(fill="both", expand=True, padx=8)
            self.canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0)
            sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
            self.canvas.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            self.canvas.pack(side="left", fill="both", expand=True)
            self.grid_frame = tk.Frame(self.canvas, bg=BG)
            self.win_id = self.canvas.create_window((0, 0), window=self.grid_frame, anchor="nw")
            self.grid_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
            self.canvas.bind("<Configure>", self._on_resize)
            self.canvas.bind_all("<MouseWheel>", self._on_wheel)
            self.canvas.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-2, "units"))
            self.canvas.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(2, "units"))

        def _on_wheel(self, e):
            w = self.winfo_containing(e.x_root, e.y_root)
            if isinstance(w, tk.Listbox):
                return
            self.canvas.yview_scroll(int(-e.delta / 120) * 2, "units")

        def _on_resize(self, e):
            self.canvas.itemconfigure(self.win_id, width=e.width)
            cols = max(1, e.width // 300)
            if cols != self.cols:
                self.cols = cols
                if self._resize_job:
                    self.after_cancel(self._resize_job)
                self._resize_job = self.after(120, self.render)

        # ── data ──
        def refresh(self):
            self.items = scan(self.target)
            self.folder_lbl.config(text=f"📍 {self.target}  (ganti)")
            loose = sum(1 for i in self.items if not i.in_org and movable(i))
            self.set_status(f"{len(self.items)} item • {loose} file berserakan di luar folder {ORG_DIR}")
            self.render()

        def set_status(self, text):
            self.status.config(text=text)

        def fences(self):
            q = self.search_var.get().strip().lower()
            groups = {}
            today = date.today()
            for it in self.items:
                if q and q not in it.name.lower():
                    continue
                groups.setdefault(it.fence, []).append(it)
                if not it.is_dir and it.fence != "Shortcut" and date.fromtimestamp(it.mtime) == today:
                    groups.setdefault("Hari Ini", []).append(it)
            order = ["Hari Ini"] + list(CATEGORIES) + ["Lainnya"]
            custom = sorted(k for k in groups if k not in order and k not in ("Folder", "Shortcut"))
            order = order[:1] + custom + order[1:] + ["Folder", "Shortcut"]
            return [(k, groups[k]) for k in order if k in groups]

        def render(self):
            for w in self.grid_frame.winfo_children():
                w.destroy()
            self.list_map.clear()
            cols = self.cols or 3
            for c in range(cols):
                self.grid_frame.grid_columnconfigure(c, weight=1, uniform="f")
            data = self.fences()
            if not data:
                tk.Label(self.grid_frame, text="Tidak ada file yang cocok.", bg=BG, fg=MUTED,
                         font=(FONT, 11)).grid(row=0, column=0, pady=40)
                return
            for idx, (name, its) in enumerate(data):
                self._fence(name, its).grid(row=idx // cols, column=idx % cols, sticky="nsew", padx=6, pady=6)

        def _fence(self, name, its):
            its = sorted(its, key=lambda i: -i.mtime) if name == "Hari Ini" else its
            card = tk.Frame(self.grid_frame, bg=CARD, highlightthickness=1, highlightbackground=LINE)
            head = tk.Frame(card, bg=CARD, padx=10, pady=8)
            head.pack(fill="x")
            tk.Label(head, text=f"{ICONS.get(name, '📁')}  {name}", font=(FONT, 11, "bold"),
                     bg=CARD, fg=TEXT).pack(side="left")
            tk.Label(head, text=str(len(its)), font=(FONT, 9), bg="#eef1ff", fg=ACCENT,
                     padx=7).pack(side="right")
            body = tk.Frame(card, bg=CARD, padx=6)
            body.pack(fill="both", expand=True, pady=(0, 8))
            lb = tk.Listbox(body, height=min(max(len(its), 3), 9), font=(FONT, 10), relief="flat",
                            bg=CARD, fg=TEXT, selectbackground="#dfe5ff", selectforeground=TEXT,
                            activestyle="none", highlightthickness=0, borderwidth=0)
            for i, it in enumerate(its):
                mark = "✓ " if it.in_org else "• "
                lb.insert("end", f"{mark}{it.name}")
                if it.in_org:
                    lb.itemconfig(i, fg=DONE)
            if len(its) > 9:
                s = ttk.Scrollbar(body, orient="vertical", command=lb.yview)
                lb.configure(yscrollcommand=s.set)
                s.pack(side="right", fill="y")
            lb.pack(fill="both", expand=True)
            self.list_map[lb] = its
            lb.bind("<Double-Button-1>", lambda e, l=lb: self.open_selected(l))
            lb.bind("<Return>", lambda e, l=lb: self.open_selected(l))
            lb.bind("<Button-3>", lambda e, l=lb: self.context_menu(e, l))
            lb.bind("<<ListboxSelect>>", lambda e, l=lb: self.show_info(l))
            return card

        def selected(self, lb):
            sel = lb.curselection()
            return self.list_map[lb][sel[0]] if sel else None

        def show_info(self, lb):
            it = self.selected(lb)
            if it:
                where = f"{ORG_DIR}/{it.fence}" if it.in_org else "desktop (belum dirapikan)"
                self.set_status(f"{it.name} • {human_size(it.size)} • "
                                f"{datetime.fromtimestamp(it.mtime):%d %b %Y %H:%M} • {where}")

        def open_selected(self, lb):
            it = self.selected(lb)
            if it:
                try:
                    open_path(it.path)
                except RuntimeError as e:
                    messagebox.showerror(APP_NAME, f"Gagal membuka:\n{e}")

        def context_menu(self, e, lb):
            idx = lb.nearest(e.y)
            lb.selection_clear(0, "end")
            lb.selection_set(idx)
            it = self.selected(lb)
            if not it:
                return
            m = tk.Menu(self, tearoff=0)
            m.add_command(label="Buka", command=lambda: self.open_selected(lb))
            m.add_command(label="Tampilkan di folder", command=lambda: reveal_path(it.path))
            if not it.is_dir:
                m.add_command(label="Ganti nama…", command=lambda: self.rename_one(it))
            m.tk_popup(e.x_root, e.y_root)

        def rename_one(self, it):
            new = simpledialog.askstring(APP_NAME, "Nama baru:", initialvalue=it.name, parent=self)
            if not new or new == it.name:
                return
            new = re.sub(r'[<>:"/\\|?*]', "", new).strip()
            if not new:
                return
            dst = unique_path(it.path.with_name(new), set(), src=it.path)
            done, err = apply_plan([(it.path, dst)], f"Ganti nama {it.name}")
            if err:
                messagebox.showerror(APP_NAME, "\n".join(err))
            self.refresh()

        def choose_folder(self):
            d = filedialog.askdirectory(initialdir=str(self.target), title="Pilih folder yang mau dirapikan")
            if d:
                self.target = Path(d)
                self.refresh()

        # ── actions ──
        def confirm_plan(self, title, plan, note=""):
            win = tk.Toplevel(self)
            win.title(title)
            win.configure(bg=BG)
            win.geometry("860x520")
            win.transient(self)
            win.grab_set()
            tk.Label(win, text=title, font=(FONT, 13, "bold"), bg=BG, fg=TEXT).pack(anchor="w", padx=14, pady=(12, 0))
            info = f"{len(plan)} perubahan. Semua bisa dibatalkan dengan Undo."
            if note:
                info = note + "\n" + info
            tk.Label(win, text=info, font=(FONT, 10), bg=BG, fg=MUTED, justify="left",
                     wraplength=820).pack(anchor="w", padx=14, pady=(2, 8))
            frame = tk.Frame(win, bg=BG)
            frame.pack(fill="both", expand=True, padx=14)
            tv = ttk.Treeview(frame, columns=("from", "to"), show="headings")
            tv.heading("from", text="Sekarang")
            tv.heading("to", text="Jadi")
            tv.column("from", width=360)
            tv.column("to", width=440)
            sb = ttk.Scrollbar(frame, orient="vertical", command=tv.yview)
            tv.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            tv.pack(fill="both", expand=True)
            for src, dst in plan:
                try:
                    to = dst.relative_to(self.target).as_posix()
                except ValueError:
                    to = str(dst)
                try:
                    fr = src.relative_to(self.target).as_posix()
                except ValueError:
                    fr = str(src)
                tv.insert("", "end", values=(fr, to))
            result = {"ok": False}
            btns = tk.Frame(win, bg=BG, pady=10)
            btns.pack(fill="x", padx=14)

            def ok():
                result["ok"] = True
                win.destroy()
            ttk.Button(btns, text="Jalankan", style="Accent.TButton", command=ok).pack(side="right")
            ttk.Button(btns, text="Batal", command=win.destroy).pack(side="right", padx=6)
            self.wait_window(win)
            return result["ok"]

        def run_plan(self, title, plan, label, note=""):
            if not plan:
                messagebox.showinfo(APP_NAME, "Sudah rapi, tidak ada yang perlu diubah 🎉")
                return
            if not self.confirm_plan(title, plan, note):
                return
            done, errors = apply_plan(plan, label)
            self.refresh()
            msg = f"{len(done)} file berhasil diproses."
            if errors:
                msg += f"\n\n{len(errors)} gagal (mungkin sedang dibuka):\n" + "\n".join(errors[:10])
                messagebox.showwarning(APP_NAME, msg)
            else:
                self.set_status(msg + " Klik Undo kalau mau balikin.")

        def do_sort(self):
            self.run_plan("Rapikan per kategori", plan_by_category(self.items, self.target),
                          "Rapikan per kategori",
                          note=f"File akan dipindah ke folder \"{ORG_DIR}\" di {self.target}. "
                               "Shortcut dan folder tidak disentuh.")

        def do_rename(self):
            self.run_plan("Rapikan nama file", plan_rename(self.items), "Rapikan nama",
                          note="Menghapus 'Copy of', ' - Copy', '(1)', spasi/underscore berlebih, "
                               "dan menyeragamkan ekstensi jadi huruf kecil. File kode tidak diubah.")

        def do_undo(self):
            hist = _load_json(HISTORY_FILE, [])
            if not hist:
                messagebox.showinfo(APP_NAME, "Belum ada yang bisa di-undo.")
                return
            last = hist[-1]
            if not messagebox.askyesno(APP_NAME, f"Batalkan \"{last['label']}\" ({len(last['moves'])} file, "
                                                 f"{last['time'].replace('T', ' ')})?"):
                return
            batch, restored, errors = undo_last(self.target)
            self.refresh()
            msg = f"{len(restored)} file dikembalikan."
            if errors:
                msg += "\n\nTidak bisa dikembalikan:\n" + "\n".join(errors[:10])
            messagebox.showinfo(APP_NAME, msg)

        def do_ai(self):
            win = tk.Toplevel(self)
            win.title("Perintah AI")
            win.configure(bg=BG)
            win.geometry("620x460")
            win.transient(self)
            pad = {"padx": 14, "anchor": "w"}
            tk.Label(win, text="🤖 Mau dirapikan gimana?", font=(FONT, 13, "bold"), bg=BG, fg=TEXT).pack(pady=(12, 2), **pad)
            tk.Label(win, text="Contoh: \"kumpulin semua file skripsi, sempro, dan jurnal ke folder Skripsi\"\n"
                               "\"pisahin tugas per mata kuliah\" • \"kasih nama yang jelas buat screenshot\"",
                     font=(FONT, 9), bg=BG, fg=MUTED, justify="left").pack(**pad)
            txt = tk.Text(win, height=6, font=(FONT, 11), relief="flat", wrap="word",
                          highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT)
            txt.pack(fill="x", padx=14, pady=8)
            txt.focus_set()

            tk.Label(win, text="Gemini API key (gratis di aistudio.google.com/apikey)", font=(FONT, 9),
                     bg=BG, fg=MUTED).pack(**pad)
            key_var = tk.StringVar(value=self.cfg.get("api_key", ""))
            tk.Entry(win, textvariable=key_var, show="•", font=(FONT, 10)).pack(fill="x", padx=14, pady=(2, 6))
            tk.Label(win, text="Model", font=(FONT, 9), bg=BG, fg=MUTED).pack(**pad)
            model_var = tk.StringVar(value=self.cfg.get("model", "gemini-2.5-flash"))
            tk.Entry(win, textvariable=model_var, font=(FONT, 10)).pack(fill="x", padx=14, pady=(2, 6))
            tk.Label(win, text="Yang dikirim ke AI hanya nama file, ukuran, dan tanggal — bukan isi file.",
                     font=(FONT, 9), bg=BG, fg=MUTED).pack(**pad)
            status = tk.Label(win, text="", font=(FONT, 9), bg=BG, fg=ACCENT)
            status.pack(**pad)
            btns = tk.Frame(win, bg=BG, pady=10)
            btns.pack(fill="x", padx=14, side="bottom")

            def go():
                instr = txt.get("1.0", "end").strip()
                key = key_var.get().strip()
                if not instr or not key:
                    status.config(text="Isi instruksi dan API key dulu.")
                    return
                self.cfg.update(api_key=key, model=model_var.get().strip() or "gemini-2.5-flash")
                save_config(self.cfg)
                status.config(text="AI lagi mikir…")
                run_btn.state(["disabled"])
                items, target, cfg = list(self.items), self.target, dict(self.cfg)

                def work():
                    try:
                        plan, summary = ai_plan(items, target, instr, cfg)
                        self.after(0, lambda: finish(plan, summary, None))
                    except Exception as e:
                        self.after(0, lambda e=e: finish(None, None, e))
                threading.Thread(target=work, daemon=True).start()

            def finish(plan, summary, err):
                if err:
                    run_btn.state(["!disabled"])
                    status.config(text="")
                    messagebox.showerror(APP_NAME, f"Gagal minta rencana ke AI:\n{err}", parent=win)
                    return
                win.destroy()
                self.run_plan("Rencana dari AI", plan, f"AI: {summary[:60]}", note=summary)

            run_btn = ttk.Button(btns, text="Buat rencana", style="Accent.TButton", command=go)
            run_btn.pack(side="right")
            ttk.Button(btns, text="Batal", command=win.destroy).pack(side="right", padx=6)

    return App


def main():
    start = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else None
    if start and not start.is_dir():
        sys.exit(f"Folder tidak ditemukan: {start}")
    run_gui(start)().mainloop()


if __name__ == "__main__":
    main()
