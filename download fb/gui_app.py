"""
Facebook Video Downloader - GUI Application
Giao diện giống tool video tải lên FB: nền xanh đen, accent cyan
"""

import json
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

# Màu sắc - Nền xanh đen công nghệ (giống upvideo fb)
COLORS = {
    'bg_dark': '#0a1929',
    'bg_darker': '#051422',
    'bg_panel': '#112240',
    'accent_cyan': '#00d4ff',
    'accent_blue': '#00a8cc',
    'text_light': '#e6f1ff',
    'text_muted': '#8892b0',
    'success': '#00ff88',
    'error': '#ff4444',
    'warning': '#ffaa00',
}

CONFIG_FILE = 'gui_config.json'


class ModernButton(tk.Button):
    """Nút hiện đại giống tool upvideo fb"""
    def __init__(self, parent, text, command, **kwargs):
        super().__init__(
            parent,
            text=text,
            command=command,
            bg=COLORS['accent_cyan'],
            fg=COLORS['bg_dark'],
            font=('Segoe UI', 10, 'bold'),
            relief='flat',
            padx=20,
            pady=10,
            cursor='hand2',
            activebackground=COLORS['accent_blue'],
            activeforeground='white',
            **kwargs
        )
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)

    def _on_enter(self, e):
        self['bg'] = COLORS['accent_blue']
        self['fg'] = 'white'

    def _on_leave(self, e):
        self['bg'] = COLORS['accent_cyan']
        self['fg'] = COLORS['bg_dark']


class FacebookDownloaderGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Facebook Video Downloader - Professional Edition")
        self.root.geometry("1100x720")
        self.root.configure(bg=COLORS['bg_dark'])
        self.root.minsize(900, 580)

        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.config_path = os.path.join(self.base_dir, CONFIG_FILE)
        self.config = self._load_config()

        self.running = False
        self.process = None
        self.setup_ui()

    def _load_config(self):
        default = {
            'fb_tabs': [
                {'fb_url': 'https://www.facebook.com/manh.thuan.5661/reels/', 'out_dir': r'D:\videofb\videos', 'scan_mode': 'days_all', 'scan_days': '7', 'top_n': '50', 'check_interval': '2.0'},
            ],
            'check_duplicate_before_download': False,
        }
        if os.path.isfile(self.config_path):
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if data.get('fb_tabs'):
                        default['fb_tabs'] = data['fb_tabs']
                    if 'check_duplicate_before_download' in data:
                        default['check_duplicate_before_download'] = data['check_duplicate_before_download']
                    elif data.get('fb_url') or data.get('out_dir'):
                        default['fb_tabs'] = [{
                            'fb_url': data.get('fb_url', default['fb_tabs'][0]['fb_url']),
                            'out_dir': data.get('out_dir', default['fb_tabs'][0]['out_dir']),
                            'scan_mode': data.get('scan_mode', 'days_all'),
                            'scan_days': data.get('scan_days', '7'),
                            'top_n': data.get('top_n', '50'),
                            'check_interval': data.get('check_interval', '2.0'),
                        }]
            except Exception:
                pass
        return default

    def _save_config(self):
        try:
            tabs_data = []
            for t in getattr(self, 'fb_tabs', []):
                e = t.get('entries', {})
                scan_mode = (e.get('scan_mode') and e['scan_mode'].get()) or 'days_all'
                scan_days = (e.get('scan_days') and e['scan_days'].get().strip()) or '7'
                top_n = (e.get('top_n') and e['top_n'].get().strip()) or '50'
                tabs_data.append({
                    'fb_url': e.get('url') and e['url'].get().strip() or '',
                    'out_dir': e.get('out_dir') and e['out_dir'].get().strip() or '',
                    'scan_mode': scan_mode,
                    'scan_days': scan_days,
                    'top_n': top_n,
                    'check_interval': (e.get('check_interval') and e['check_interval'].get().strip()) or '2.0',
                })
            self.config['fb_tabs'] = tabs_data
            self.config['check_duplicate_before_download'] = getattr(self, 'var_check_duplicate', None) and self.var_check_duplicate.get()
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            messagebox.showerror("Lỗi", f"Không lưu được cấu hình: {e}", parent=self.root)
            return False

    def _current_entries(self):
        """Lấy entries (url, out_dir, scan_mode, check_interval) của tab đang chọn."""
        try:
            sel = self.notebook.select()
            w = self.notebook.nametowidget(sel)
            for t in getattr(self, 'fb_tabs', []):
                if t.get('frame') == w:
                    return t.get('entries', {})
        except Exception:
            pass
        return {}

    def _add_fb_tab(self, cfg=None, label=None):
        """Thêm một tab FB (URL Reels, thư mục, chế độ)."""
        cfg = cfg or {}
        k = len(self.fb_tabs) + 1
        lab = label or f"FB{k}"
        frame = tk.Frame(self.notebook, bg=COLORS['bg_panel'])
        self.notebook.insert(self.notebook.index("end") - 1, frame, text=f" {lab} ")  # trước tab "➕ Thêm FB"
        pad_ = {"padx": 5, "pady": 8}
        cfg_f = tk.Frame(frame, bg=COLORS['bg_panel'])
        cfg_f.pack(fill='x', padx=15, pady=10)

        tk.Label(cfg_f, text="URL Reels:", font=('Segoe UI', 9), bg=COLORS['bg_panel'], fg=COLORS['text_light']).grid(row=0, column=0, sticky='w', **pad_)
        url_entry = tk.Entry(cfg_f, font=('Segoe UI', 9), bg=COLORS['bg_dark'], fg=COLORS['text_light'], insertbackground=COLORS['accent_cyan'], width=38)
        url_entry.grid(row=0, column=1, sticky='ew', **pad_)
        url_entry.insert(0, cfg.get('fb_url', ''))

        tk.Label(cfg_f, text="Thư mục lưu:", font=('Segoe UI', 9), bg=COLORS['bg_panel'], fg=COLORS['text_light']).grid(row=1, column=0, sticky='w', **pad_)
        out_row = tk.Frame(cfg_f, bg=COLORS['bg_panel'])
        out_row.grid(row=1, column=1, sticky='ew', **pad_)
        out_dir_entry = tk.Entry(out_row, font=('Segoe UI', 9), bg=COLORS['bg_dark'], fg=COLORS['text_light'], insertbackground=COLORS['accent_cyan'], width=32)
        out_dir_entry.pack(side='left', fill='x', expand=True)
        out_dir_entry.insert(0, cfg.get('out_dir', ''))
        def browse(tab_out=out_dir_entry):
            d = filedialog.askdirectory(title="Chọn thư mục lưu video")
            if d:
                tab_out.delete(0, tk.END)
                tab_out.insert(0, d)
        tk.Button(out_row, text="📁", font=('Segoe UI', 9), bg=COLORS['accent_cyan'], fg=COLORS['bg_dark'], command=browse, relief='flat', padx=8, pady=2, cursor='hand2').pack(side='left', padx=(6, 0))

        tk.Label(cfg_f, text="Chế độ quét:", font=('Segoe UI', 9), bg=COLORS['bg_panel'], fg=COLORS['text_light']).grid(row=2, column=0, sticky='nw', **pad_)
        mode_row = tk.Frame(cfg_f, bg=COLORS['bg_panel'])
        mode_row.grid(row=2, column=1, sticky='w', **pad_)
        scan_mode = tk.StringVar(value=cfg.get('scan_mode', 'days_all'))
        rb_opt = {'bg': COLORS['bg_panel'], 'fg': COLORS['text_light'], 'selectcolor': COLORS['bg_dark'], 'activebackground': COLORS['bg_panel'], 'activeforeground': COLORS['text_light'], 'font': ('Segoe UI', 9)}
        tk.Radiobutton(mode_row, text="Quét số ngày và tải tất cả", variable=scan_mode, value='days_all', **rb_opt).pack(anchor='w', pady=(0, 2))
        tk.Radiobutton(mode_row, text="Quét số ngày và top video", variable=scan_mode, value='days_top_n', **rb_opt).pack(anchor='w')

        tk.Label(cfg_f, text="Số ngày:", font=('Segoe UI', 9), bg=COLORS['bg_panel'], fg=COLORS['text_light']).grid(row=3, column=0, sticky='w', **pad_)
        scan_days_entry = tk.Entry(cfg_f, font=('Segoe UI', 10), bg=COLORS['bg_dark'], fg=COLORS['text_light'], insertbackground=COLORS['accent_cyan'], width=10)
        scan_days_entry.grid(row=3, column=1, sticky='w', **pad_)
        scan_days_entry.insert(0, str(cfg.get('scan_days', 7)))

        tk.Label(cfg_f, text="Số video (top):", font=('Segoe UI', 9), bg=COLORS['bg_panel'], fg=COLORS['text_light']).grid(row=4, column=0, sticky='w', **pad_)
        top_n_entry = tk.Entry(cfg_f, font=('Segoe UI', 10), bg=COLORS['bg_dark'], fg=COLORS['text_light'], insertbackground=COLORS['accent_cyan'], width=10)
        top_n_entry.grid(row=4, column=1, sticky='w', **pad_)
        top_n_entry.insert(0, str(cfg.get('top_n', 50)))

        tk.Label(cfg_f, text="Quét định kỳ (h):", font=('Segoe UI', 9), bg=COLORS['bg_panel'], fg=COLORS['text_light']).grid(row=5, column=0, sticky='w', **pad_)
        interval_row = tk.Frame(cfg_f, bg=COLORS['bg_panel'])
        interval_row.grid(row=5, column=1, sticky='w', **pad_)
        check_interval_entry = tk.Entry(interval_row, font=('Segoe UI', 9), bg=COLORS['bg_dark'], fg=COLORS['text_light'], insertbackground=COLORS['accent_cyan'], width=6)
        check_interval_entry.pack(side='left')
        check_interval_entry.insert(0, cfg.get('check_interval', '2.0'))
        tk.Label(interval_row, text=" h", font=('Segoe UI', 9), bg=COLORS['bg_panel'], fg=COLORS['text_muted']).pack(side='left')

        # Nút đóng tab FB này (phải gán command thì mới hoạt động)
        def close_this_tab(fr=frame):
            self._close_fb_tab(fr)
        btn_close_tab = tk.Button(
            cfg_f,
            text="✕ Đóng tab này",
            font=('Segoe UI', 8, 'bold'),
            bg=COLORS['bg_dark'],
            fg=COLORS['text_light'],
            relief='flat',
            cursor='hand2',
            command=close_this_tab,
        )
        btn_close_tab.grid(row=6, column=1, sticky='e', padx=5, pady=(0, 4))

        cfg_f.columnconfigure(1, weight=1)

        entries = {
            "url": url_entry, "out_dir": out_dir_entry, "scan_mode": scan_mode,
            "scan_days": scan_days_entry, "top_n": top_n_entry, "check_interval": check_interval_entry
        }
        self.fb_tabs.append({"frame": frame, "entries": entries, "tab_label": lab})
        self.notebook.select(frame)
        return frame

    def setup_ui(self):
        # Header
        header_frame = tk.Frame(self.root, bg=COLORS['bg_darker'], height=70)
        header_frame.pack(fill='x', padx=0, pady=0)
        header_frame.pack_propagate(False)
        tk.Label(header_frame, text="📥 FACEBOOK VIDEO DOWNLOADER", font=('Segoe UI', 18, 'bold'), bg=COLORS['bg_darker'], fg=COLORS['accent_cyan']).pack(pady=18)

        content = tk.Frame(self.root, bg=COLORS['bg_dark'], padx=12, pady=12)
        content.pack(fill='both', expand=True)

        # Cột trái: có thể cuộn để luôn thấy ô Số ngày, Số video và đủ nút thao tác
        left_outer = tk.Frame(content, bg=COLORS['bg_panel'], relief='flat', width=420)
        left_outer.pack(side='left', fill='y', expand=False, padx=(0, 12))
        left_outer.pack_propagate(False)
        left_canvas = tk.Canvas(left_outer, bg=COLORS['bg_panel'], highlightthickness=0)
        left_scroll = tk.Frame(left_canvas, bg=COLORS['bg_panel'])
        def _on_scroll_configure(e):
            left_canvas.configure(scrollregion=left_canvas.bbox("all"))
        def _on_canvas_configure(e):
            left_canvas.itemconfig(left_canvas.find_all()[0], width=e.width)
        left_scroll.bind("<Configure>", lambda e: _on_scroll_configure(e))
        left_canvas.create_window((0, 0), window=left_scroll, anchor="nw")
        left_canvas.bind("<Configure>", _on_canvas_configure)
        scrollbar = tk.Scrollbar(left_outer, orient="vertical", command=left_canvas.yview, bg=COLORS['bg_darker'])
        scrollbar.pack(side="right", fill="y")
        left_canvas.configure(yscrollcommand=scrollbar.set)
        left_canvas.pack(side="left", fill="both", expand=True)
        def _on_mousewheel(event):
            left_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        left_canvas.bind("<MouseWheel>", _on_mousewheel)
        left = left_scroll  # nội dung cột trái nằm trong left_scroll

        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TNotebook', background=COLORS['bg_dark'])
        style.configure('TNotebook.Tab', background=COLORS['bg_panel'], foreground=COLORS['text_light'], padding=[12, 6], font=('Segoe UI', 9, 'bold'))
        style.map('TNotebook.Tab', background=[('selected', COLORS['accent_cyan'])], foreground=[('selected', COLORS['bg_dark'])])

        self.fb_tabs = []
        # --- Phần 1: Cấu hình nguồn ---
        tk.Label(left, text="1. Cấu hình nguồn (FB1, FB2...)", font=('Segoe UI', 9, 'bold'), bg=COLORS['bg_panel'], fg=COLORS['accent_cyan']).pack(anchor='w', padx=10, pady=(6, 4))
        self.notebook = ttk.Notebook(left)
        self.notebook.pack(fill='x', pady=(0, 8))

        add_tab_frame = tk.Frame(self.notebook, bg=COLORS['bg_panel'])
        self.notebook.add(add_tab_frame, text=" ➕ Thêm FB ")
        tk.Button(add_tab_frame, text="➕ Thêm Facebook (tab mới)", font=('Segoe UI', 11, 'bold'), bg=COLORS['accent_cyan'], fg=COLORS['bg_dark'], command=self._on_add_fb_click, relief='flat', padx=24, pady=16, cursor='hand2').pack(pady=30, padx=20)

        tabs_config = self.config.get('fb_tabs') or [{}]
        for i, c in enumerate(tabs_config):
            lab = f"FB{i + 1}"
            self._add_fb_tab(c, lab)
        if not self.fb_tabs:
            self._add_fb_tab({}, "FB1")

        # --- Phần 2: Tùy chọn ---
        sep2 = tk.Frame(left, bg=COLORS['bg_darker'], height=1)
        sep2.pack(fill='x', padx=10, pady=(4, 8))
        tk.Label(left, text="2. Tùy chọn", font=('Segoe UI', 9, 'bold'), bg=COLORS['bg_panel'], fg=COLORS['accent_cyan']).pack(anchor='w', padx=10, pady=(0, 4))
        opt_cb = {'bg': COLORS['bg_panel'], 'fg': COLORS['text_light'], 'selectcolor': COLORS['bg_dark'], 'activebackground': COLORS['bg_panel'], 'activeforeground': COLORS['text_light'], 'font': ('Segoe UI', 9), 'anchor': 'w'}
        self.var_check_duplicate = tk.BooleanVar(value=self.config.get('check_duplicate_before_download', False))
        tk.Checkbutton(left, text="Quét trùng lặp trước khi tải", variable=self.var_check_duplicate, **opt_cb).pack(anchor='w', padx=10, pady=(0, 4))
        tk.Button(
            left,
            text="📋 Chức năng của tool",
            font=('Segoe UI', 8, 'bold'),
            bg=COLORS['bg_dark'],
            fg=COLORS['text_light'],
            relief='flat',
            cursor='hand2',
            command=self.show_features_list,
        ).pack(anchor='w', padx=10, pady=(0, 8))

        # --- Phần 3: Nút thao tác (2 hàng cho gọn) ---
        sep3 = tk.Frame(left, bg=COLORS['bg_darker'], height=1)
        sep3.pack(fill='x', padx=10, pady=(0, 8))
        tk.Label(left, text="3. Thao tác", font=('Segoe UI', 9, 'bold'), bg=COLORS['bg_panel'], fg=COLORS['accent_cyan']).pack(anchor='w', padx=10, pady=(0, 4))
        btn_frame = tk.Frame(left, bg=COLORS['bg_panel'])
        btn_frame.pack(fill='x', padx=10, pady=(0, 8))
        row1 = tk.Frame(btn_frame, bg=COLORS['bg_panel'])
        row1.pack(fill='x', pady=2)
        ModernButton(row1, "Lưu cấu hình", self.save_config_click).pack(side='left', padx=(0, 4))
        self.btn_download = ModernButton(row1, "Quét & Tải (tab này)", self.start_download)
        self.btn_download.pack(side='left', padx=2)
        row2 = tk.Frame(btn_frame, bg=COLORS['bg_panel'])
        row2.pack(fill='x', pady=2)
        self.btn_scheduled = ModernButton(row2, "Quét định kỳ (tab này)", self.start_scheduled_scan)
        self.btn_scheduled.pack(side='left', padx=(0, 4))
        self.btn_caption = ModernButton(row2, "Cập nhật caption", self.start_caption_copier)
        self.btn_caption.pack(side='left', padx=2)

        # --- Cột phải: nút Quét tất cả trên cùng + ô Tiến trình (có thể thu gọn) ---
        right = tk.Frame(content, bg=COLORS['bg_panel'], relief='flat')
        right.pack(side='left', fill='both', expand=True)
        top_action = tk.Frame(right, bg=COLORS['bg_darker'], height=44)
        top_action.pack(fill='x')
        top_action.pack_propagate(False)
        self.btn_download_all = ModernButton(top_action, "Quét & Tải tất cả", self.start_download_all)
        self.btn_download_all.pack(side='left', padx=10, pady=6)
        log_header = tk.Frame(right, bg=COLORS['bg_darker'], height=32)
        log_header.pack(fill='x')
        log_header.pack_propagate(False)
        tk.Label(log_header, text="Tiến trình / Log", font=('Segoe UI', 10, 'bold'), bg=COLORS['bg_darker'], fg=COLORS['accent_cyan']).pack(side='left', padx=12, pady=6)
        self.btn_toggle_log = tk.Button(log_header, text="Thu gọn ▲", font=('Segoe UI', 8), bg=COLORS['bg_panel'], fg=COLORS['text_light'], relief='flat', cursor='hand2', command=self._toggle_log_panel)
        self.btn_toggle_log.pack(side='right', padx=8, pady=4)
        self.log_container = tk.Frame(right, bg=COLORS['bg_dark'])
        self.log_container.pack(fill='both', expand=True)
        self.log_text = scrolledtext.ScrolledText(self.log_container, font=('Consolas', 9), bg=COLORS['bg_dark'], fg=COLORS['text_light'], insertbackground=COLORS['accent_cyan'], wrap='word', relief='flat', padx=8, pady=8)
        self.log_text.pack(fill='both', expand=True)
        self._log_expanded = True

        status_frame = tk.Frame(self.root, bg=COLORS['bg_darker'], height=36)
        status_frame.pack(fill='x', side='bottom', padx=0, pady=0)
        status_frame.pack_propagate(False)
        self.status_label = tk.Label(status_frame, text="Sẵn sàng", font=('Segoe UI', 9), bg=COLORS['bg_darker'], fg=COLORS['text_muted'], anchor='w')
        self.status_label.pack(side='left', padx=15, pady=8)

    def _toggle_header(self):
        """Thu gọn / mở rộng phần header."""
        self._header_expanded = not getattr(self, '_header_expanded', True)
        self.header_frame.pack_propagate(False)
        if self._header_expanded:
            self.header_frame.config(height=70)
            self.header_label.config(font=('Segoe UI', 18, 'bold'))
            self.header_label.pack(pady=18)
            self.header_btn.config(text="Thu gọn ▲")
        else:
            self.header_frame.config(height=36)
            self.header_label.config(font=('Segoe UI', 11, 'bold'))
            self.header_label.pack(pady=6)
            self.header_btn.config(text="Mở rộng ▼")

    def _toggle_log_panel(self):
        """Thu gọn / mở rộng ô Tiến trình."""
        self._log_expanded = not getattr(self, '_log_expanded', True)
        if self._log_expanded:
            self.log_container.pack_propagate(True)
            self.log_container.pack(fill='both', expand=True)
            self.btn_toggle_log.config(text="Thu gọn ▲")
        else:
            self.log_container.pack_propagate(False)
            self.log_container.config(height=80)
            self.log_container.pack(fill='x', expand=False)
            self.btn_toggle_log.config(text="Mở rộng ▼")
        self.root.update_idletasks()

    def _on_add_fb_click(self):
        """Thêm tab FB mới (FB2, FB3, ...)."""
        self._add_fb_tab({}, f"FB{len(self.fb_tabs) + 1}")

    def show_features_list(self):
        """Hiển thị popup mô tả chi tiết các chức năng của tool."""
        text = """
CHỨC NĂNG CHÍNH – FACEBOOK VIDEO DOWNLOADER

1. Nhiều nguồn FB (FB1, FB2, ...):
   - Mỗi tab FB = 1 link Reels khác nhau (profile, page, group...).
   - Có thể cấu hình nhiều tab rồi dùng:
     • "Quét & Tải (tab này)" để chạy từng tab riêng.
     • "Quét & Tải tất cả" để chạy song song toàn bộ tab.

2. Chế độ quét (thống nhất, không trùng lặp):
   - Chỉ có 2 chế độ, cấu hình trong từng tab FB:
     • Quét số ngày và tải tất cả: nhập "Số ngày" → quét video trong X ngày gần nhất, tải TẤT CẢ (chưa có trong thư mục).
     • Quét số ngày và top video: nhập "Số ngày" + "Số video (top)" → quét X ngày, sắp xếp theo tương tác, chỉ tải N video cao nhất.
   - "Quét & Tải (tab này)" và "Quét định kỳ (tab này)" dùng đúng chế độ bạn chọn (số ngày + tải tất cả hoặc top N).

3. Quét trùng lặp trước khi tải:
   - So sánh URL / video_id với các file .mp4 đã có trong thư mục.
   - Nếu video đã có file tương ứng → BỎ QUA. Kết hợp download_history.json để tránh tải trùng.

4. Cửa sổ đăng nhập FB:
   - Mở browser Chromium, session lưu trong thư mục video. Đăng nhập 1 lần, lần sau dùng lại phiên đó.

5. Quét & Tải (tab này):
   - Chạy 1 lần với cấu hình tab đang chọn (chế độ quét + số ngày + số video nếu chọn top N).

5. Quét & Tải tất cả (nút trên cùng ô Tiến trình):
   - Chạy cùng lúc (song song) tải xuống trên nhiều tab, mỗi tab = một FB/nguồn khác nhau (URL + thư mục riêng).
   - Mỗi tab chạy một tiến trình riêng, mỗi tiến trình mở một trình duyệt (profile trong thư mục lưu của tab đó).
   - Mỗi tab dùng đúng cấu hình của tab đó (chế độ + số ngày + số video). Log gộp với prefix [FB1], [FB2]...
   - Lưu ý: nhiều tab cùng lúc = nhiều trình duyệt mở → tốn RAM/CPU hơn.

6. Quét định kỳ (tab này):
   - Lặp lại mỗi X giờ (theo ô "Quét định kỳ (h)"); mỗi lần quét dùng đúng chế độ của tab. Nhấn Ctrl+C để dừng.

7. Cập nhật caption:
   - Quét lại Reels, cập nhật caption/title/hashtags cho các video đã tải (.mp4), ghi đè .json và .txt.
"""
        win = tk.Toplevel(self.root)
        win.title("Chức năng của tool Download FB")
        win.configure(bg=COLORS['bg_dark'])
        win.geometry("620x520")

        txt = scrolledtext.ScrolledText(
            win,
            bg=COLORS['bg_panel'],
            fg=COLORS['text_light'],
            insertbackground=COLORS['text_light'],
            font=("Segoe UI", 9),
            wrap=tk.WORD,
            relief=tk.FLAT,
        )
        txt.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        txt.insert("1.0", text.strip())
        txt.config(state="disabled")

        btn_bar = tk.Frame(win, bg=COLORS['bg_dark'])
        btn_bar.pack(fill=tk.X, padx=10, pady=(0, 10))
        tk.Button(
            btn_bar,
            text="Đóng",
            command=win.destroy,
            bg=COLORS['accent_cyan'],
            fg=COLORS['bg_dark'],
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=16,
            pady=4,
            cursor="hand2",
        ).pack(side=tk.RIGHT)

    def _close_fb_tab(self, frame):
        """Đóng tab FB hiện tại (nếu còn hơn 1 tab)."""
        if len(self.fb_tabs) <= 1:
            messagebox.showwarning("Cảnh báo", "Cần ít nhất một tab FB. Không thể đóng tab cuối cùng.", parent=self.root)
            return
        # Tìm tab tương ứng
        for i, t in enumerate(self.fb_tabs):
            if t.get("frame") is frame:
                self.notebook.forget(frame)
                self.fb_tabs.pop(i)
                break
        # Chọn lại tab đầu tiên nếu còn
        if self.fb_tabs:
            self.notebook.select(self.fb_tabs[0]["frame"])

    def browse_dir(self):
        e = self._current_entries()
        out = e.get('out_dir')
        if not out:
            return
        d = filedialog.askdirectory(title="Chọn thư mục lưu video")
        if d:
            out.delete(0, tk.END)
            out.insert(0, d)

    def save_config_click(self):
        if self._save_config():
            messagebox.showinfo("Thành công", "Đã lưu cấu hình.", parent=self.root)
            self.status_label.config(text="Đã lưu cấu hình")

    def _set_running(self, running: bool):
        self.running = running
        state = 'disabled' if running else 'normal'
        for btn in (self.btn_download, self.btn_download_all, self.btn_scheduled, self.btn_caption):
            btn.config(state=state)

    def _run_script(self, args: list, title: str, url: str = None, out_dir: str = None, check_interval: str = None):
        """Chạy script Python trong thread, đẩy output ra log. Nếu url/out_dir không truyền thì lấy từ tab đang chọn."""
        e = self._current_entries()
        if url is None:
            url = (e.get('url') and e['url'].get().strip()) or ''
        if out_dir is None:
            out_dir = (e.get('out_dir') and e['out_dir'].get().strip()) or ''
        if check_interval is None:
            check_interval = (e.get('check_interval') and e['check_interval'].get().strip()) or '2.0'
        if not url:
            messagebox.showwarning("Cảnh báo", "Nhập URL Reels.", parent=self.root)
            return
        if not out_dir:
            messagebox.showwarning("Cảnh báo", "Chọn thư mục lưu video.", parent=self.root)
            return
        self._save_config()

        script = os.path.join(self.base_dir, 'facebook_video_downloader.py')
        if not os.path.isfile(script):
            messagebox.showerror("Lỗi", "Không tìm thấy facebook_video_downloader.py", parent=self.root)
            return

        cmd = [sys.executable, script, '--url', url, '--out-dir', out_dir]
        # Chế độ quét (số ngày + tải tất cả hoặc top N) – lấy từ tab đang chọn
        scan_mode = (e.get('scan_mode') and e['scan_mode'].get()) or 'days_all'
        try:
            scan_days = int((e.get('scan_days') and e['scan_days'].get().strip()) or 7)
        except (TypeError, ValueError):
            scan_days = 7
        try:
            top_n = int((e.get('top_n') and e['top_n'].get().strip()) or 50)
        except (TypeError, ValueError):
            top_n = 50
        cmd.extend(['--scan-mode', scan_mode, '--scan-days', str(scan_days), '--top-n', str(max(1, top_n))])
        cmd += args
        if getattr(self, 'var_check_duplicate', None) and self.var_check_duplicate.get():
            cmd.append('--check-duplicate-before-download')
        self._set_running(True)
        self.status_label.config(text=f"Đang chạy: {title}...")
        self.log_text.insert(tk.END, f"\n{'='*50}\n{title}\n{'='*50}\n")
        self.log_text.see(tk.END)
        self.root.update()

        def run():
            try:
                env = os.environ.copy()
                env['PYTHONIOENCODING'] = 'utf-8'
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    encoding='utf-8',
                    errors='replace',
                    cwd=self.base_dir,
                    env=env
                )
                self.process = proc
                for line in proc.stdout:
                    self.root.after(0, lambda l=line: self._append_log(l))
                proc.wait()
                self.root.after(0, lambda: self._on_script_done(proc.returncode, title))
            except Exception as e:
                self.root.after(0, lambda: self._append_log(f"Lỗi: {e}\n"))
                self.root.after(0, lambda: self._on_script_done(-1, title))
            finally:
                self.process = None
                self.root.after(0, lambda: self._set_running(False))

        threading.Thread(target=run, daemon=True).start()

    def _append_log(self, line: str):
        """Ghi log theo thứ tự, luôn cuộn xuống cuối."""
        self.log_text.insert(tk.END, line)
        self.log_text.see(tk.END)
        self.root.update_idletasks()

    def _on_script_done(self, code: int, title: str):
        if code == 0:
            self.status_label.config(text=f"Hoàn thành: {title}")
            self._append_log(f"\n✅ Hoàn thành.\n")
        else:
            self.status_label.config(text=f"Kết thúc (mã {code})")
            self._append_log(f"\n⚠️ Kết thúc với mã {code}\n")

    def start_download(self):
        """Chế độ một lần: Top 50 hoặc quét thường."""
        self._run_script([], "Quét & Tải video")

    def start_scheduled_scan(self):
        """Quét định kỳ: chạy quét & tải theo chu kỳ (giờ, h) của tab – giống Chạy 24/7, dùng ô 'Quét định kỳ (h)'."""
        e = self._current_entries()
        interval = (e.get('check_interval') and e['check_interval'].get().strip()) or '2.0'
        self._run_script(['--continuous', '--check-interval', interval], "Quét định kỳ")

    def start_download_all(self):
        """Quét & Tải tất cả tab cùng lúc (song song)."""
        import queue
        tabs = getattr(self, 'fb_tabs', [])
        if not tabs:
            messagebox.showwarning("Cảnh báo", "Chưa có tab FB nào.", parent=self.root)
            return
        self._save_config()
        script = os.path.join(self.base_dir, 'facebook_video_downloader.py')
        if not os.path.isfile(script):
            messagebox.showerror("Lỗi", "Không tìm thấy facebook_video_downloader.py", parent=self.root)
            return
        self._set_running(True)
        self.status_label.config(text="Đang chạy tất cả tab...")
        self.log_text.insert(tk.END, f"\n{'='*50}\nQuét & Tải tất cả ({len(tabs)} tab)\n{'='*50}\n")
        self.log_text.see(tk.END)
        self.root.update()
        log_queue = queue.Queue()

        def run_one(ent: dict, prefix: str):
            url = (ent.get('url') and ent['url'].get().strip()) or ''
            out_dir = (ent.get('out_dir') and ent['out_dir'].get().strip()) or ''
            if not url or not out_dir:
                log_queue.put(f"[{prefix}] Bỏ qua: thiếu URL hoặc thư mục.\n")
                return
            cmd = [sys.executable, script, '--url', url, '--out-dir', out_dir]
            scan_mode = (ent.get('scan_mode') and ent['scan_mode'].get()) or 'days_all'
            try:
                scan_days = int((ent.get('scan_days') and ent['scan_days'].get().strip()) or 7)
            except (TypeError, ValueError):
                scan_days = 7
            try:
                top_n = int((ent.get('top_n') and ent['top_n'].get().strip()) or 50)
            except (TypeError, ValueError):
                top_n = 50
            cmd.extend(['--scan-mode', scan_mode, '--scan-days', str(scan_days), '--top-n', str(max(1, top_n))])
            if getattr(self, 'var_check_duplicate', None) and self.var_check_duplicate.get():
                cmd.append('--check-duplicate-before-download')
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace', cwd=self.base_dir)
                for line in proc.stdout:
                    log_queue.put(f"[{prefix}] {line}")
                proc.wait()
            except Exception as ex:
                log_queue.put(f"[{prefix}] Lỗi: {ex}\n")

        threads = []
        for i, t in enumerate(tabs):
            lab = t.get('tab_label', f'FB{i+1}')
            ent = t.get('entries', {})
            th = threading.Thread(target=run_one, args=(ent, lab), daemon=True)
            th.start()
            threads.append(th)

        def poll():
            try:
                while True:
                    line = log_queue.get_nowait()
                    self._append_log(line)
            except queue.Empty:
                pass
            if any(th.is_alive() for th in threads):
                self.root.after(150, poll)
            else:
                self._set_running(False)
                self.status_label.config(text="Sẵn sàng")
                self._append_log("\n✅ Tất cả tab đã kết thúc.\n")
        self.root.after(150, poll)

    def start_caption_copier(self):
        """Chạy script cập nhật caption (tab đang chọn)."""
        e = self._current_entries()
        out_dir = (e.get('out_dir') and e['out_dir'].get().strip()) or ''
        url = (e.get('url') and e['url'].get().strip()) or ''
        if not out_dir:
            messagebox.showwarning("Cảnh báo", "Chọn thư mục video.", parent=self.root)
            return
        if not url:
            messagebox.showwarning("Cảnh báo", "Nhập URL Reels.", parent=self.root)
            return
        self._save_config()

        script = os.path.join(self.base_dir, 'facebook_caption_copier.py')
        if not os.path.isfile(script):
            messagebox.showerror("Lỗi", "Không tìm thấy facebook_caption_copier.py", parent=self.root)
            return

        cmd = [sys.executable, script, '--out-dir', out_dir, '--url', url]
        self._set_running(True)
        self.status_label.config(text="Đang cập nhật caption...")
        self.log_text.insert(tk.END, f"\n{'='*50}\nCập nhật caption\n{'='*50}\n")
        self.log_text.see(tk.END)
        self.root.update()

        def run():
            try:
                env = os.environ.copy()
                env['PYTHONIOENCODING'] = 'utf-8'
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    encoding='utf-8',
                    errors='replace',
                    cwd=self.base_dir,
                    env=env
                )
                self.process = proc
                for line in proc.stdout:
                    self.root.after(0, lambda l=line: self._append_log(l))
                proc.wait()
                self.root.after(0, lambda: self._on_script_done(proc.returncode, "Cập nhật caption"))
            except Exception as e:
                self.root.after(0, lambda: self._append_log(f"Lỗi: {e}\n"))
                self.root.after(0, lambda: self._on_script_done(-1, "Cập nhật caption"))
            finally:
                self.process = None
                self.root.after(0, lambda: self._set_running(False))

        threading.Thread(target=run, daemon=True).start()


def main():
    root = tk.Tk()
    app = FacebookDownloaderGUI(root)
    root.mainloop()


if __name__ == '__main__':
    main()
