# -*- coding: utf-8 -*-
"""
腾讯文档 · 学员截图工具（图形界面版）
=====================================
1. 在文档库里保存「名字 -> 文档链接」
2. 选中名字、输入工作表名，一键截图
3. 打包后是一个独立 exe，双击即用
"""
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, font as tkfont

# 让界面能用上同目录的截图模块（打包后也在同一包里）
try:
    import tencent_sheet_screenshot as engine
except ImportError:
    engine = None


def app_dir():
    """应用所在目录：打包后是 exe 所在目录，开发时是脚本所在目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


APP_DIR = app_dir()
# 文档库存放到每台电脑自己的应用数据目录（exe 里已内置默认库，自动释放）
APP_DATA = engine.get_app_data_dir() if engine else APP_DIR
LIB_PATH = os.path.join(APP_DATA, "文档库.json")
DESKTOP = engine.get_desktop_path() if engine else os.path.join(os.path.expanduser("~"), "Desktop")

# ----------------------------- 主题配色 -----------------------------
BG = "#F5F7FA"
CARD = "#FFFFFF"
PRIMARY = "#2563EB"
PRIMARY_DARK = "#1D4ED8"
TEXT = "#1F2937"
MUTED = "#6B7280"
BORDER = "#E5E7EB"
OK = "#059669"
WARN = "#D97706"
ERR = "#DC2626"

FONT_NAME = "Microsoft YaHei UI"


# ----------------------------- 文档库读写 -----------------------------
def load_docs():
    """读取文档库；首次运行从 exe 内置默认库释放一份，并兼容旧的桌面文档库。"""
    if not os.path.exists(LIB_PATH):
        docs = list(engine.DEFAULT_DOCS) if engine else []
        # 兼容旧版本：把桌面上的 文档库.json 迁移过来
        old = os.path.join(DESKTOP, "文档库.json")
        if os.path.exists(old):
            try:
                with open(old, "r", encoding="utf-8") as f:
                    old_docs = json.load(f)
                if isinstance(old_docs, list) and old_docs:
                    docs = old_docs
            except Exception:
                pass
        save_docs(docs)
        return docs
    try:
        with open(LIB_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception as e:
        print("读取文档库失败:", e)
        return []


def save_docs(docs):
    with open(LIB_PATH, "w", encoding="utf-8") as f:
        json.dump(docs, f, ensure_ascii=False, indent=2)


def short_url(url, n=46):
    url = (url or "").strip()
    return url if len(url) <= n else url[:n] + "…"


# ----------------------------- 弹窗：添加/编辑文档 -----------------------------
class DocDialog(tk.Toplevel):
    def __init__(self, parent, title, name="", url=""):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.configure(bg=CARD)
        self.result = None
        self.transient(parent)
        self.grab_set()

        f = ttk.Frame(self, padding=20)
        f.grid(row=0, column=0, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        ttk.Label(f, text="文档名字", font=(FONT_NAME, 10, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 4))
        self.e_name = ttk.Entry(f, width=48, font=(FONT_NAME, 10))
        self.e_name.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        self.e_name.insert(0, name)
        ttk.Label(f, text="可以同时写好几个别名，用顿号隔开，例如：保利班、周六班",
                  foreground=MUTED, font=(FONT_NAME, 9)).grid(
            row=2, column=0, sticky="w", pady=(0, 14))

        ttk.Label(f, text="文档链接", font=(FONT_NAME, 10, "bold")).grid(
            row=3, column=0, sticky="w", pady=(0, 4))
        self.e_url = ttk.Entry(f, width=48, font=(FONT_NAME, 10))
        self.e_url.grid(row=4, column=0, sticky="ew", pady=(0, 6))
        self.e_url.insert(0, url)
        ttk.Label(f, text="完整粘贴 https://docs.qq.com/sheet/... 开头的链接",
                  foreground=MUTED, font=(FONT_NAME, 9)).grid(
            row=5, column=0, sticky="w", pady=(0, 18))

        btnf = ttk.Frame(f)
        btnf.grid(row=6, column=0, sticky="e")
        ttk.Button(btnf, text="取消", width=10, command=self.on_cancel).grid(
            row=0, column=0, padx=(0, 8))
        ttk.Button(btnf, text="保存", width=10, style="Primary.TButton",
                   command=self.on_ok).grid(row=0, column=1)

        self.e_name.focus_set()
        self.bind("<Return>", lambda e: self.on_ok())
        self.bind("<Escape>", lambda e: self.on_cancel())
        self.update_idletasks()
        self.geometry("+%d+%d" % (
            parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2,
            parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2))

    def on_ok(self):
        name = self.e_name.get().strip()
        url = self.e_url.get().strip()
        if not name:
            messagebox.showwarning("提示", "请输入文档名字", parent=self)
            return
        if not url.startswith("http"):
            messagebox.showwarning("提示", "请输入以 http 开头的文档链接", parent=self)
            return
        self.result = (name, url)
        self.destroy()

    def on_cancel(self):
        self.result = None
        self.destroy()


# ----------------------------- 弹窗：表头预览与校准 -----------------------------
class HeaderPreviewDialog(tk.Toplevel):
    """截取顶部视图，让使用者拖动红线校准「表头底边」。

    红线以上会作为表头，拼到每张学员截图上；红线以下第一行是第 1 名学员。
    """
    def __init__(self, parent, url, sheet, cfg=None):
        super().__init__(parent)
        self.title("表头预览与校准")
        self.configure(bg=CARD)
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)

        self.url = url
        self.sheet = sheet
        self.cfg = cfg or {}
        self.result = None
        self.top_path = None
        self.auto_bottom = None
        self.bottom = None
        self.top = None
        self.scale = 1.0
        self.offset_y = 0
        self._queue = queue.Queue()
        self._photo = None

        f = ttk.Frame(self, padding=16)
        f.grid(row=0, column=0, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        ttk.Label(f, text="表头预览与校准",
                  font=(FONT_NAME, 13, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(f, text="红色横线以上是表头，会拼到每张学员图顶部。\n"
                  "请把红线拖到第 1 名学员的正上方（表格里姓名那一行）。",
                  foreground=MUTED, font=(FONT_NAME, 9),
                  justify="left").grid(row=1, column=0, sticky="w", pady=(4, 10))

        self.canvas = tk.Canvas(f, width=880, height=460, bg="#FAFBFC",
                                relief="solid", borderwidth=1, cursor="crosshair")
        self.canvas.grid(row=2, column=0, sticky="ew")
        self.canvas.bind("<Button-1>", self.on_click)
        self.canvas.bind("<B1-Motion>", self.on_click)

        self.var_pos = tk.StringVar(value="正在准备预览…")
        ttk.Label(f, textvariable=self.var_pos,
                  font=(FONT_NAME, 10, "bold"), foreground=PRIMARY).grid(
            row=3, column=0, sticky="w", pady=(8, 0))

        btnf = ttk.Frame(f)
        btnf.grid(row=4, column=0, sticky="e", pady=(12, 0))
        ttk.Button(btnf, text="取消", width=10,
                   command=self.on_cancel).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(btnf, text="恢复自动识别", width=14,
                   command=self.on_auto).grid(row=0, column=1, padx=(0, 8))
        self.btn_save = ttk.Button(btnf, text="保存校准", width=12,
                                   style="Primary.TButton",
                                   command=self.on_save, state="disabled")
        self.btn_save.grid(row=0, column=2)

        self.update_idletasks()
        self.geometry("+%d+%d" % (
            parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2,
            parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2))
        threading.Thread(target=self._fetch, daemon=True).start()
        self.after(120, self._poll)

    # ---------- 后台截取顶部视图 ----------
    def _fetch(self):
        if not engine:
            self._queue.put(("error", "缺少截图模块"))
            return
        r = engine.capture_top_preview(self.url, self.sheet, log=lambda m: None)
        self._queue.put(("result", r))

    def _poll(self):
        try:
            while True:
                kind, data = self._queue.get_nowait()
                if kind == "result":
                    self._on_result(data)
        except queue.Empty:
            pass
        self.after(120, self._poll)

    def _on_result(self, r):
        if not r.get("ok"):
            self.var_pos.set("预览失败：" + r.get("message", ""))
            return
        self.top_path = r["top_path"]
        self.auto_bottom = r["auto"][1] if r.get("auto") else None
        saved = self.cfg.get("bottom")
        self.bottom = int(saved) if saved else (self.auto_bottom or 373)
        self._draw()

    def _draw(self):
        from PIL import Image, ImageTk
        img = Image.open(self.top_path).convert("RGB")
        iw, ih = img.size
        cw, ch = 880, 460
        self.scale = min(cw / iw, ch / ih)
        self.offset_y = (ch - ih * self.scale) // 2
        sw, sh = int(iw * self.scale), int(ih * self.scale)
        img = img.resize((sw, sh))
        self._photo = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image((cw - sw) // 2, self.offset_y,
                                 anchor="nw", image=self._photo)
        self.canvas.create_rectangle(0, self.offset_y,
                                     cw, self.offset_y + self.bottom * self.scale,
                                     outline="", fill="#2563EB",
                                     stipple="gray25", tags="shade")
        self.canvas.create_line(0, self.offset_y + self.bottom * self.scale,
                                cw, self.offset_y + self.bottom * self.scale,
                                fill="#DC2626", width=2, tags="line")
        self.var_pos.set("表头底边 y=%d（红线以上为表头，以下第一行为第 1 名学员）"
                         % self.bottom)
        self.btn_save.configure(state="normal")

    def on_click(self, event):
        if self.top_path is None:
            return
        y = (event.y - self.offset_y) / self.scale
        y = max(60, min(y, 860))
        self.bottom = int(y)
        self.canvas.coords("line", 0, self.offset_y + self.bottom * self.scale,
                           880, self.offset_y + self.bottom * self.scale)
        self.canvas.coords("shade", 0, self.offset_y,
                           880, self.offset_y + self.bottom * self.scale)
        self.var_pos.set("表头底边 y=%d（红线以上为表头，以下第一行为第 1 名学员）"
                         % self.bottom)

    def on_auto(self):
        self.result = {"mode": "auto"}
        self.destroy()

    def on_save(self):
        if self.bottom is not None:
            self.result = {"mode": "manual",
                           "bottom": self.bottom, "top": self.top}
            self.destroy()

    def on_cancel(self):
        self.result = None
        self.destroy()


# ----------------------------- 主应用 -----------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("腾讯文档 · 学员截图工具")
        self.geometry("1000x660")
        self.minsize(880, 560)
        self.configure(bg=BG)
        self.center()

        self.docs = load_docs()
        self.queue = queue.Queue()
        self.running = False

        self._setup_style()
        self._build_ui()
        self._refresh_list()
        self.after(120, self._poll_queue)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------- 界面搭建 ----------
    def _setup_style(self):
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure(".", font=(FONT_NAME, 10), background=BG, foreground=TEXT)
        st.configure("TFrame", background=BG)
        st.configure("Card.TFrame", background=CARD, relief="flat")
        st.configure("TLabel", background=CARD, foreground=TEXT, font=(FONT_NAME, 10))
        st.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=(FONT_NAME, 9))
        st.configure("Title.TLabel", background=BG, foreground=TEXT,
                     font=(FONT_NAME, 17, "bold"))
        st.configure("Sub.TLabel", background=BG, foreground=MUTED,
                     font=(FONT_NAME, 10))
        st.configure("Section.TLabel", background=CARD, foreground=TEXT,
                     font=(FONT_NAME, 11, "bold"))
        st.configure("TEntry", padding=6)
        st.configure("TButton", padding=6, font=(FONT_NAME, 10))
        st.configure("Primary.TButton", background=PRIMARY, foreground="white",
                     padding=8, font=(FONT_NAME, 11, "bold"))
        st.map("Primary.TButton",
               background=[("active", PRIMARY_DARK), ("disabled", "#B9C7E0")])
        st.configure("Treeview", background=CARD, fieldbackground=CARD,
                     foreground=TEXT, rowheight=34, font=(FONT_NAME, 10))
        st.configure("Treeview.Heading", font=(FONT_NAME, 10, "bold"),
                     background="#EEF2F7", foreground=TEXT)
        st.configure("Horizontal.TProgressbar", background=PRIMARY,
                     troughcolor="#E8EDF5", thickness=10)

    def _build_ui(self):
        # 顶部标题
        header = ttk.Frame(self, padding=(22, 16, 22, 10))
        header.pack(fill="x")
        ttk.Label(header, text="腾讯文档 · 学员截图工具",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(header,
                  text="把文档存进文档库，之后输入名字即可一键截图（截图保存到桌面）",
                  style="Sub.TLabel").pack(anchor="w", pady=(3, 0))

        body = ttk.Frame(self, padding=(20, 8, 20, 16))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=0, minsize=350)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # ---------- 左：文档库 ----------
        left = ttk.Frame(body, style="Card.TFrame", padding=14)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)

        top = ttk.Frame(left, style="Card.TFrame")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(top, text="我的文档库", style="Section.TLabel").pack(side="left")
        ttk.Label(top, text="", style="Muted.TLabel").pack(side="left", padx=6)

        # 列表
        tree_frame = ttk.Frame(left, style="Card.TFrame")
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(tree_frame, columns=("name", "url"),
                                 show="headings", selectmode="browse")
        self.tree.heading("name", text="文档名字")
        self.tree.heading("url", text="链接")
        self.tree.column("name", width=170, anchor="w")
        self.tree.column("url", width=150, anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", lambda e: self.on_screenshot())

        # 文档库按钮
        btnf = ttk.Frame(left, style="Card.TFrame")
        btnf.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        for i, (txt, cmd) in enumerate([
                ("添加", self.on_add), ("改名", self.on_rename),
                ("删除", self.on_delete)]):
            ttk.Button(btnf, text=txt, command=cmd).grid(row=0, column=i, sticky="ew", padx=(0, 6))
            btnf.columnconfigure(i, weight=1)

        btnf2 = ttk.Frame(left, style="Card.TFrame")
        btnf2.grid(row=3, column=0, sticky="ew", pady=(6, 0))
        for i, (txt, cmd) in enumerate([
                ("导出备份", self.on_export), ("导入恢复", self.on_import)]):
            ttk.Button(btnf2, text=txt, command=cmd).grid(row=0, column=i, sticky="ew", padx=(0, 6))
            btnf2.columnconfigure(i, weight=1)

        ttk.Label(left, text="双击文档名字直接截图 · 文档库存放在本机，不随软件发送",
                  style="Muted.TLabel").grid(row=4, column=0, sticky="w", pady=(8, 0))

        # ---------- 右：操作区 ----------
        right = ttk.Frame(body, style="Card.TFrame", padding=16)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(12, weight=1)
        right.columnconfigure(0, weight=1)

        ttk.Label(right, text="截图设置", style="Section.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 12))

        ttk.Label(right, text="已选文档", style="Muted.TLabel").grid(
            row=1, column=0, sticky="w")
        self.var_doc = tk.StringVar(value="（请从左侧文档库选择一个）")
        self.lbl_doc = ttk.Label(right, textvariable=self.var_doc,
                                 font=(FONT_NAME, 11, "bold"),
                                 foreground=PRIMARY, wraplength=520, justify="left")
        self.lbl_doc.grid(row=2, column=0, sticky="w", pady=(2, 2))
        self.var_url = tk.StringVar(value="")
        ttk.Label(right, textvariable=self.var_url, style="Muted.TLabel",
                  wraplength=520, justify="left").grid(row=3, column=0, sticky="w")

        ttk.Label(right, text="工作表名（表格底部的标签，如 class4）",
                  style="Muted.TLabel").grid(row=4, column=0, sticky="w", pady=(14, 4))
        self.e_sheet = ttk.Entry(right, font=(FONT_NAME, 11))
        self.e_sheet.grid(row=5, column=0, sticky="ew", pady=(0, 12))
        self.e_sheet.bind("<KeyRelease>", lambda e: self._refresh_header_status())

        # ---------- 表头工作流 ----------
        hf = ttk.Frame(right, style="Card.TFrame")
        hf.grid(row=6, column=0, sticky="ew", pady=(0, 12))
        hf.columnconfigure(1, weight=1)
        ttk.Label(hf, text="表头工作流", style="Section.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        ttk.Label(hf, text="表头来源", style="Muted.TLabel").grid(
            row=1, column=0, sticky="w")
        self.var_header_mode = tk.StringVar(value="auto")
        self.combo_header = ttk.Combobox(
            hf, textvariable=self.var_header_mode, state="readonly", width=22,
            values=["auto  自动识别（推荐）", "manual 使用已校准表头"])
        self.combo_header.grid(row=1, column=1, sticky="w", padx=(8, 0))
        self.combo_header.current(0)
        self.combo_header.bind("<<ComboboxSelected>>", self.on_header_mode_change)
        ttk.Button(hf, text="预览/校准表头", width=16,
                   command=self.on_calibrate_header).grid(
            row=1, column=2, sticky="e")
        self.var_header_status = tk.StringVar(value="自动识别：程序自动找出表头范围")
        ttk.Label(hf, textvariable=self.var_header_status,
                  style="Muted.TLabel", wraplength=520,
                  justify="left").grid(row=2, column=0, columnspan=3,
                                       sticky="w", pady=(6, 0))

        act = ttk.Frame(right, style="Card.TFrame")
        act.grid(row=9, column=0, sticky="new", pady=(0, 12))
        act.columnconfigure(0, weight=0)
        act.columnconfigure(1, weight=1)
        self.btn_shot = ttk.Button(act, text="开始截图", style="Primary.TButton",
                                   command=self.on_screenshot, width=16)
        self.btn_shot.grid(row=0, column=0, sticky="w")
        ttk.Button(act, text="打开截图文件夹", command=self.on_open_folder).grid(
            row=0, column=1, sticky="e")

        self.pb = ttk.Progressbar(right, orient="horizontal", mode="determinate")
        self.pb.grid(row=10, column=0, sticky="ew", pady=(0, 10))

        ttk.Label(right, text="运行日志", style="Muted.TLabel").grid(
            row=11, column=0, sticky="w", pady=(0, 4))
        log_frame = ttk.Frame(right, style="Card.TFrame")
        log_frame.grid(row=12, column=0, sticky="nsew")
        log_frame.rowconfigure(0, weight=1)
        log_frame.columnconfigure(0, weight=1)
        self.log = tk.Text(log_frame, height=10, font=(FONT_NAME, 9),
                           bg="#FAFBFC", fg=TEXT, relief="solid",
                           borderwidth=1, wrap="word", state="disabled")
        self.log.grid(row=0, column=0, sticky="nsew")
        lsb = ttk.Scrollbar(log_frame, orient="vertical", command=self.log.yview)
        lsb.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=lsb.set)
        self.log.tag_configure("ok", foreground=OK)
        self.log.tag_configure("warn", foreground=WARN)
        self.log.tag_configure("err", foreground=ERR)

        # 底部状态
        self.var_status = tk.StringVar(value="就绪")
        status = ttk.Frame(self, padding=(22, 0, 22, 12))
        status.pack(fill="x", side="bottom")
        ttk.Label(status, textvariable=self.var_status,
                  style="Sub.TLabel").pack(anchor="w")

    def center(self):
        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry("+%d+%d" % (x, y))

    # ---------- 文档库操作 ----------
    def _selected_index(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return int(self.tree.item(sel[0], "values")[2])

    def _refresh_list(self, keep_index=None):
        self.tree.delete(*self.tree.get_children())
        for i, d in enumerate(self.docs):
            self.tree.insert("", "end",
                             values=(d["name"], short_url(d.get("url", "")), i))
        if self.docs:
            idx = keep_index if keep_index is not None and keep_index < len(self.docs) else 0
            item = self.tree.get_children()[idx]
            self.tree.selection_set(item)
            self.tree.see(item)
        else:
            self.on_select()

    def on_select(self, event=None):
        i = self._selected_index()
        if i is None:
            self.var_doc.set("（请从左侧文档库选择一个）")
            self.var_url.set("")
            return
        d = self.docs[i]
        self.var_doc.set(d["name"])
        self.var_url.set(short_url(d.get("url", ""), 70))
        self._refresh_header_status()

    def on_add(self):
        dlg = DocDialog(self, "添加文档")
        self.wait_window(dlg)
        if not dlg.result:
            return
        name, url = dlg.result
        existing = [p.strip() for d in self.docs
                    for p in d["name"].replace("，", ",").replace("、", ",").split(",")]
        if name in existing:
            if not messagebox.askyesno("可能重复",
                                       "已经有同名文档「%s」，仍然添加吗？" % name,
                                       parent=self):
                return
        self.docs.append({"name": name, "url": url})
        save_docs(self.docs)
        self._refresh_list(len(self.docs) - 1)
        self._log("✓ 已添加文档：%s" % name, "ok")

    def on_rename(self):
        i = self._selected_index()
        if i is None:
            messagebox.showinfo("提示", "请先从左侧选一个文档", parent=self)
            return
        d = self.docs[i]
        dlg = DocDialog(self, "修改文档", name=d["name"], url=d.get("url", ""))
        self.wait_window(dlg)
        if not dlg.result:
            return
        self.docs[i] = {"name": dlg.result[0], "url": dlg.result[1]}
        save_docs(self.docs)
        self._refresh_list(i)
        self._log("✓ 已更新：%s" % dlg.result[0], "ok")

    def on_delete(self):
        i = self._selected_index()
        if i is None:
            messagebox.showinfo("提示", "请先从左侧选一个文档", parent=self)
            return
        d = self.docs[i]
        if not messagebox.askyesno("确认删除",
                                   "确定要从文档库删除「%s」吗？\n（只是删除库里的记录，不影响文档本身）"
                                   % d["name"], parent=self):
            return
        self.docs.pop(i)
        save_docs(self.docs)
        self._refresh_list(max(0, i - 1))
        self._log("已删除：%s" % d["name"], "warn")

    def on_export(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="导出文档库备份",
            defaultextension=".json", initialfile="文档库_备份.json",
            filetypes=[("JSON 文件", "*.json"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.docs, f, ensure_ascii=False, indent=2)
            self._log("✓ 已导出 %d 个文档到：%s" % (len(self.docs), path), "ok")
        except Exception as e:
            messagebox.showerror("导出失败", str(e), parent=self)

    def on_import(self):
        path = filedialog.askopenfilename(
            parent=self, title="导入文档库备份",
            filetypes=[("JSON 文件", "*.json"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                raise ValueError("文件格式不对：应该是文档列表")
            valid = [d for d in data
                     if isinstance(d, dict) and d.get("name") and d.get("url")]
            if not valid:
                raise ValueError("文件里没有有效的文档记录")
            mode = messagebox.askyesnocancel(
                "导入方式",
                "找到 %d 个文档。\n\n【是】追加到现有文档库\n【否】覆盖现有文档库\n【取消】放弃"
                % len(valid), parent=self)
            if mode is None:
                return
            if mode:
                urls = {d.get("url") for d in self.docs}
                added = 0
                for d in valid:
                    if d.get("url") not in urls:
                        self.docs.append(d)
                        added += 1
                save_docs(self.docs)
                self._refresh_list(len(self.docs) - 1)
                self._log("✓ 已追加 %d 个文档（跳过 %d 个重复）"
                          % (added, len(valid) - added), "ok")
            else:
                self.docs = valid
                save_docs(self.docs)
                self._refresh_list(0)
                self._log("✓ 已覆盖文档库，共 %d 个文档" % len(valid), "ok")
        except Exception as e:
            messagebox.showerror("导入失败", str(e), parent=self)

    # ---------- 表头工作流 ----------
    def _current_doc_url(self):
        i = self._selected_index()
        return self.docs[i].get("url", "") if i is not None else ""

    def _header_config(self):
        """当前文档+工作表对应的表头配置；未校准时为 auto。"""
        if not engine:
            return {"mode": "auto"}
        saved = engine.get_header_config(self._current_doc_url(),
                                         self.e_sheet.get().strip())
        if saved and saved.get("mode") == "manual" and saved.get("bottom"):
            return saved
        return {"mode": "auto"}

    def _refresh_header_status(self):
        cfg = self._header_config()
        if cfg.get("mode") == "manual":
            self.var_header_mode.set("manual 使用已校准表头")
            self.var_header_status.set(
                "已校准：表头底边 y=%d（仅对「%s / %s」生效）"
                % (cfg["bottom"], self._current_doc_name(),
                   self.e_sheet.get().strip()))
        else:
            self.var_header_mode.set("auto  自动识别（推荐）")
            self.var_header_status.set("自动识别：程序自动找出表头范围")

    def _current_doc_name(self):
        i = self._selected_index()
        return self.docs[i]["name"] if i is not None else ""

    def on_header_mode_change(self, event=None):
        if self.var_header_mode.get().startswith("manual"):
            cfg = self._header_config()
            if cfg.get("mode") != "manual":
                self.on_calibrate_header()
        else:
            if engine:
                engine.delete_header_config(self._current_doc_url(),
                                            self.e_sheet.get().strip())
            self.var_header_status.set("自动识别：程序自动找出表头范围")

    def on_calibrate_header(self):
        url = self._current_doc_url()
        sheet = self.e_sheet.get().strip()
        if not url.startswith("http"):
            messagebox.showinfo("提示", "请先从左侧选一个文档", parent=self)
            return
        if not sheet:
            messagebox.showinfo("提示", "请先输入工作表名", parent=self)
            self.e_sheet.focus_set()
            return
        cfg = engine.get_header_config(url, sheet) if engine else {}
        dlg = HeaderPreviewDialog(self, url, sheet, cfg)
        self.wait_window(dlg)
        if dlg.result is None:
            self._refresh_header_status()
            return
        if engine:
            engine.set_header_config(url, sheet, dlg.result)
        self._refresh_header_status()
        if dlg.result.get("mode") == "manual":
            self._log("✓ 表头已校准：底边 y=%d（保存到本工作表）"
                      % dlg.result["bottom"], "ok")
        else:
            self._log("✓ 已恢复自动识别表头", "ok")

    # ---------- 截图 ----------
    def on_screenshot(self):
        if self.running:
            messagebox.showinfo("提示", "正在截图中，请稍候…", parent=self)
            return
        if engine is None:
            messagebox.showerror("错误", "缺少截图模块 tencent_sheet_screenshot.py",
                                 parent=self)
            return
        i = self._selected_index()
        if i is None:
            messagebox.showinfo("提示", "请先从左侧选一个文档", parent=self)
            return
        doc = self.docs[i]
        sheet = self.e_sheet.get().strip()
        if not sheet:
            messagebox.showinfo("提示", "请输入工作表名", parent=self)
            self.e_sheet.focus_set()
            return

        self.running = True
        self.btn_shot.configure(state="disabled", text="截图中…")
        self.pb["value"] = 0
        self.var_status.set("正在截图：%s / %s" % (doc["name"], sheet))
        self._log("────── 开始截图：%s / %s ──────" % (doc["name"], sheet))
        header_cfg = self._header_config()
        self._log("表头模式：%s" % ("手动校准" if header_cfg.get("mode") == "manual"
                                 else "自动识别"))
        t = threading.Thread(target=self._worker,
                             args=(doc.get("url", ""), sheet, header_cfg),
                             daemon=True)
        t.start()

    def _worker(self, url, sheet, header_config=None):
        def log_cb(msg):
            self.queue.put(("log", str(msg)))

        def progress_cb(cur, total):
            self.queue.put(("progress", (cur, total)))

        result = engine.run_capture(url, sheet, log=log_cb,
                                    interactive=False, progress=progress_cb,
                                    header_config=header_config)
        self.queue.put(("done", result))

    def on_open_folder(self):
        i = self._selected_index()
        sheet = self.e_sheet.get().strip()
        sub = engine.sanitize_filename(sheet) if (engine and sheet) else ""
        path = os.path.join(DESKTOP, sub) if sub else DESKTOP
        if not os.path.exists(path):
            path = DESKTOP
        try:
            os.startfile(path)
        except Exception:
            messagebox.showinfo("路径", path, parent=self)

    # ---------- 队列轮询（线程安全更新界面） ----------
    def _poll_queue(self):
        try:
            while True:
                kind, data = self.queue.get_nowait()
                if kind == "log":
                    self._log(data)
                elif kind == "progress":
                    cur, total = data
                    if total > 0:
                        self.pb["maximum"] = total
                        self.pb["value"] = cur
                        self.var_status.set("正在生成：%d / %d" % (cur, total))
                elif kind == "done":
                    self._on_done(data)
        except queue.Empty:
            pass
        self.after(120, self._poll_queue)

    def _on_done(self, result):
        self.running = False
        self.btn_shot.configure(state="normal", text="开始截图")
        if result.get("ok"):
            self.pb["value"] = self.pb["maximum"]
            self.var_status.set("完成：%s" % result.get("dir", ""))
            self._log("✓ %s" % result.get("message", ""), "ok")
            if messagebox.askyesno("截图完成",
                                   "%s\n\n共 %d 张，已保存到桌面。\n现在打开文件夹看看吗？"
                                   % (result.get("message", ""), result.get("count", 0)),
                                   parent=self):
                try:
                    os.startfile(result.get("dir", DESKTOP))
                except Exception:
                    pass
        else:
            self.var_status.set("失败：" + result.get("message", ""))
            self._log("✗ %s" % result.get("message", ""), "err")
            messagebox.showerror("截图失败", result.get("message", "未知错误"),
                                 parent=self)

    def _log(self, msg, tag=None):
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n", tag if tag else ())
        self.log.see("end")
        self.log.configure(state="disabled")

    def on_close(self):
        if self.running:
            if not messagebox.askyesno("正在截图",
                                       "截图还在进行中，确定要退出吗？", parent=self):
                return
        self.destroy()


def selftest():
    """打包后自检：验证 playwright / 浏览器能否启动，结果写到桌面文件。"""
    path = os.path.join(DESKTOP, "截图工具_自检结果.txt")
    lines = []
    try:
        import tencent_sheet_screenshot as e
        lines.append("截图模块: OK")
        lines.append("文档库位置: %s" % LIB_PATH)
        lines.append("登录态位置: %s" % e.USER_DATA_DIR)
        from playwright.sync_api import sync_playwright
        lines.append("playwright 导入: OK")
        with sync_playwright() as p:
            ctx, name = e.launch_browser(p, headless=True)
            lines.append("浏览器启动: OK（%s）" % name)
            ctx.close()
        lines.append("总体: 通过")
    except Exception as ex:
        import traceback
        lines.append("总体: 失败 - %s" % ex)
        lines.append(traceback.format_exc())
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\n".join(lines))


def main():
    if "--selftest" in sys.argv:
        selftest()
        return
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
