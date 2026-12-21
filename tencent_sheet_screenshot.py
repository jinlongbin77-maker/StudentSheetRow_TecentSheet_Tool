# -*- coding: utf-8 -*-
"""
腾讯文档 · 在线表格 —— 学员名单逐行截屏脚本（自适应布局版）
======================================================================

每张截图 = 「完整表头（大标题行 + 分类行 + 列名行） + 当前学员那一行」。

既可作为命令行脚本运行，也可被 GUI（截图工具.py）import 调用 run_capture()。
"""
import argparse
import ctypes
import json
import os
import re
import sys
import time
import tempfile


def _setup_browsers_path():
    """打包成 exe 后 playwright 会去临时目录找浏览器，这里指回真实安装位置。"""
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        return
    candidates = [
        os.path.join(os.path.expanduser("~"), "AppData", "Local", "ms-playwright"),
        os.path.join(os.path.expanduser("~"), ".cache", "ms-playwright"),
    ]
    for p in candidates:
        if os.path.isdir(p):
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = p
            return


_setup_browsers_path()

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("缺少依赖 playwright，请先执行：pip install playwright")
    raise

try:
    from PIL import Image
except ImportError:
    print("缺少依赖 pillow，请先执行：pip install pillow")
    raise


# =====================================================================
# 【配置区】
# =====================================================================

DOC_URL = "https://docs.qq.com/sheet/在这里粘贴你的文档ID?tab=工作表标签"

# 内置默认文档库。公开发布版默认为空：请在你自己的副本里填入文档，
# 或在软件界面里用「添加」保存（保存后在本机文档库.json，不随软件分发）。
DEFAULT_DOCS = []


def get_app_data_dir():
    """每台电脑/每个用户自己的可写数据目录（存放文档库与登录态）。"""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(
        os.path.expanduser("~"), "AppData", "Local")
    d = os.path.join(base, "腾讯文档截图工具")
    os.makedirs(d, exist_ok=True)
    return d


def get_profile_dir():
    """登录态目录：沿用本机已有的登录态（免重新扫码）；干净机器用应用数据目录。"""
    legacy = os.path.join(os.path.expanduser("~"), "tencent_docs_profile")
    if os.path.isdir(legacy):
        return legacy
    return os.path.join(get_app_data_dir(), "profile")


USER_DATA_DIR = get_profile_dir()

SHEET_NAME = "class4"

FIRST_STUDENT_ROW = 4
NAME_COLUMN = "A"
STUDENT_COUNT = 0
MAX_ROWS_PER_SHEET = 300

SAVE_TO_DESKTOP = True
DESKTOP_ROOT_FOLDER = ""
OUTPUT_DIR = os.path.join(os.path.expanduser("~"), "Desktop", "screenshots")

VIEWPORT = {"width": 1600, "height": 900}

LAYOUT_HEADER_TOP = 206
LAYOUT_HEADER_BOTTOM = 286
LAYOUT_ROW_HEIGHT = 33
AUTO_DETECT_LAYOUT = True
NAME_COL_X0 = 45
NAME_COL_X1 = 155
SELECTION_MARK = True
SELECTION_COLOR = (30, 111, 255)

# ---------------- 表头工作流配置 ----------------
# mode: "auto" 自动识别 | "manual" 使用者在预览图上校准表头底边
# bottom: 手动校准得到的表头底边像素 y（顶部视图坐标系）
HEADER_MODE_AUTO = "auto"
HEADER_MODE_MANUAL = "manual"

# =====================================================================


# ---------------- 表头设置持久化（每个文档+工作表一份） ----------------

def get_header_config_path():
    return os.path.join(get_app_data_dir(), "表头设置.json")


def load_header_configs():
    p = get_header_config_path()
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_header_configs(cfgs):
    with open(get_header_config_path(), "w", encoding="utf-8") as f:
        json.dump(cfgs, f, ensure_ascii=False, indent=2)


def header_config_key(url, sheet):
    return "%s|%s" % ((url or "").strip(), (sheet or "").strip())


def get_header_config(url, sheet):
    return load_header_configs().get(header_config_key(url, sheet), {})


def set_header_config(url, sheet, cfg):
    cfgs = load_header_configs()
    cfgs[header_config_key(url, sheet)] = cfg
    save_header_configs(cfgs)


def delete_header_config(url, sheet):
    cfgs = load_header_configs()
    cfgs.pop(header_config_key(url, sheet), None)
    save_header_configs(cfgs)


def sanitize_filename(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|\r\n\t ]+', "_", s).strip("_") or "student"


def get_desktop_path() -> str:
    try:
        from ctypes import wintypes
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)
        if buf.value:
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def col_to_index(col: str) -> int:
    n = 0
    for ch in col.upper():
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n - 1


# ------------------------ 浏览器操作 ------------------------

def launch_browser(p, headless=False, log=None):
    """启动浏览器。优先用系统自带的 Edge（分享给别人无需下载浏览器），
    失败则回退到本机已安装的 Chromium。返回 (context, 浏览器名称)。"""
    def emit(m):
        if log:
            try:
                log(m)
            except Exception:
                pass

    common = dict(headless=headless, viewport=VIEWPORT, ignore_https_errors=True)
    attempts = [
        ("系统 Edge", dict(channel="msedge")),
        ("系统 Chrome", dict(channel="chrome")),
        ("自带 Chromium", {}),
    ]
    last = None
    for name, kw in attempts:
        try:
            ctx = p.chromium.launch_persistent_context(
                USER_DATA_DIR, **common, **kw)
            emit("浏览器：%s" % name)
            return ctx, name
        except Exception as e:
            last = e
            emit("（%s 不可用，尝试下一个）" % name)
    raise last


def find_name_box(page):
    try:
        loc = page.locator("input.bar-label").first
        if loc.count() > 0:
            return loc
    except Exception:
        pass
    return None


def jump_to_cell(page, col: str, row: int):
    ref = "%s%d" % (col, row)
    box = find_name_box(page)
    if box is None:
        page.keyboard.press("Control+Home")
        time.sleep(0.3)
        for _ in range(row - 1):
            page.keyboard.press("ArrowDown")
            time.sleep(0.05)
        time.sleep(0.3)
        return
    box.click()
    time.sleep(0.2)
    box.fill(ref)
    time.sleep(0.2)
    box.press("Enter")
    time.sleep(0.7)


def reset_view_to_top(page):
    page.keyboard.press("Control+Home")
    time.sleep(0.6)
    page.keyboard.press("Escape")
    time.sleep(0.3)


def read_browser_clipboard(page) -> str:
    try:
        return page.evaluate("() => navigator.clipboard.readText()")
    except Exception:
        return ""


def read_full_table_tsv(page) -> str:
    page.bring_to_front()
    page.keyboard.press("Control+a")
    time.sleep(0.4)
    page.keyboard.press("Control+c")
    time.sleep(0.5)
    text = (read_browser_clipboard(page) or "").strip()
    if text:
        return text
    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            if user32.OpenClipboard(None):
                try:
                    if user32.IsClipboardFormatAvailable(13):
                        h = user32.GetClipboardData(13)
                        if h:
                            p = kernel32.GlobalLock(h)
                            if p:
                                try:
                                    return ctypes.wstring_at(p)
                                finally:
                                    kernel32.GlobalUnlock(h)
                finally:
                    user32.CloseClipboard()
        except Exception:
            pass
    return ""


NAME_KEYWORDS = ("姓名", "课次", "考勤", "单词", "句子", "单项", "总分", "是否",
                 "重测", "平均分", "口语", "生词", "笔头", "费曼", "常规", "作业",
                 "练习", "部分", "老师", "学习", "情况", "分", "词汇", "阶段", "天")


def _is_header_row(line, col):
    """该行是否是列名行（含"姓名"表头）。"""
    cells = line.split("\t")
    return col < len(cells) and cells[col].strip() == "姓名"


def parse_student_rows(tsv: str, name_col: str):
    """数据驱动：返回 [(真实表格行号, 姓名), ...]。

    TSV 第 i 行（0-based）直接对应表格第 i+1 行，因此行号是可信的，
    不再依赖写死的 FIRST_STUDENT_ROW。副标题行/空行/表头关键词行自动跳过。
    """
    result = []
    if not tsv:
        return result
    col = col_to_index(name_col)
    lines = tsv.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    header_idx = None
    for idx, line in enumerate(lines):
        if _is_header_row(line, col):
            header_idx = idx
            break
    if header_idx is None:
        return result
    for idx in range(header_idx + 1, len(lines)):
        cells = lines[idx].split("\t")
        if col >= len(cells):
            continue
        name = cells[col].strip()
        if not name:
            continue
        if any(k in name for k in NAME_KEYWORDS):
            continue
        result.append((idx + 1, name))   # idx+1 = TSV 中的序号（用于文件名与相对定位）
    return result


def parse_student_names(tsv: str, name_col: str):
    """兼容旧接口：只返回姓名列表。"""
    return [name for _row, name in parse_student_rows(tsv, name_col)]


def switch_sheet(page, sheet_name) -> bool:
    time.sleep(0.4)
    strategies = [
        ("tab", page.get_by_role("tab", name=sheet_name, exact=True).first),
        ("页面文本", page.get_by_text(sheet_name, exact=True).last),
    ]
    for desc, loc in strategies:
        try:
            if loc.count() > 0:
                loc.click()
                time.sleep(1.2)
                return True
        except Exception:
            continue
    return False


# ------------------------ 图像分析 ------------------------

def _is_blue(r, g, b) -> bool:
    return b > 150 and b - r > 50 and b - g > 40


def _gridlines(img, y_from, y_to, thr=250):
    """返回整宽灰色横线的坐标组 [(y_start, y_end), ...]。"""
    w, h = img.size
    px = img.load()
    x0, x1 = 200, min(1500, w - 10)
    rows = []
    for y in range(max(0, y_from), min(h, y_to)):
        c = 0
        for x in range(x0, x1, 4):
            r, g, b = px[x, y]
            if abs(r - g) < 12 and abs(g - b) < 12 and 150 < r < 246:
                c += 1
        if c > thr:
            rows.append(y)
    groups = []
    for y in rows:
        if groups and y - groups[-1][-1] <= 2:
            groups[-1][-1] = y
        else:
            groups.append([y, y])
    return [(g[0], g[1]) for g in groups]


def _dark_text_count(img, x0, x1, y0, y1, thr=340):
    w, h = img.size
    x1 = min(x1, w)
    y1 = min(y1, h)
    px = img.load()
    c = 0
    for y in range(max(0, y0), y1):
        for x in range(max(0, x0), x1):
            r, g, b = px[x, y]
            if r + g + b < thr:
                c += 1
    return c


def detect_full_header(path):
    """顶部视图里检测完整表头（大标题 + 分类行 + 列名行）的上下边界。"""
    img = Image.open(path).convert("RGB")
    h = img.size[1]
    groups = _gridlines(img, 140, h - 3)
    centers = [(g[0] + g[1]) // 2 for g in groups]
    cands = sorted([(centers[i + 1] - centers[i], i)
                    for i in range(len(centers) - 1)
                    if centers[i + 1] - centers[i] >= 35], reverse=True)
    chosen = None
    for gap, i in cands:
        top, bottom = groups[i][1], groups[i + 1][0]
        if 20 <= bottom - top <= 260 and \
           _dark_text_count(img, NAME_COL_X0, NAME_COL_X1, top, bottom) >= 20:
            chosen = (top, bottom, i)
            break
    if not chosen:
        return None
    _, row_top, idx = chosen
    top = None
    for i in range(idx - 1, -1, -1):
        if groups[i][1] - groups[i][0] >= 20:
            top = groups[i][1]
            break
    if top is None or top >= row_top - 20:
        return None
    bottom = row_top
    for g in groups:
        if g[0] - 4 <= row_top <= g[1] + 4:
            bottom = g[1]
            break
    return top, bottom


# ---------------- 表头工作流：识别 / 校准 / 拼接 ----------------

def detect_header_bands(path, y_min=140):
    """把顶部视图按横向格线切成若干「行带」，供预览图标注。

    返回 [(top, bottom, dark_in_name_col), ...]，dark 是姓名列里的深色像素数。
    合并单元格（蓝色标题、彩色分类）不会切出内部格线，因此一个行带可能高于一行。
    """
    img = Image.open(path).convert("RGB")
    h = img.size[1]
    groups = _gridlines(img, y_min, h - 3)
    bands = []
    for i in range(len(groups) - 1):
        top, bottom = groups[i][1], groups[i + 1][0]
        if bottom - top < 8:
            continue
        dark = _dark_text_count(img, NAME_COL_X0, NAME_COL_X1, top, bottom)
        bands.append((top, bottom, dark))
    return bands


def detect_first_student_top(path, row_h=None, y_min=200):
    """按内容找「第一名学员行」的顶边，也就是表头底边。

    判据：表头里的合并单元格（大标题、彩色分类、多行列名）高度都明显大于
    普通行；真正放学员姓名的行高度接近标准行高，且姓名列有深色文字。
    从上往下取第一个同时满足这两条的行带，即为第 1 名学员行。
    返回顶边 y；找不到返回 None。
    """
    img = Image.open(path).convert("RGB")
    bands = detect_header_bands(path, y_min=y_min)
    rh = row_h or LAYOUT_ROW_HEIGHT
    for top, bottom, dark in bands:
        height = bottom - top
        if top < y_min:
            continue
        if abs(height - rh) <= 8 and dark >= 8:
            return top
    return None


def snap_to_gridline(y, groups, tol=6):
    """把像素 y 吸附到最近的格线边界，返回该格线的下边界。"""
    if not groups:
        return int(y)
    best = min(groups, key=lambda g: abs((g[0] + g[1]) // 2 - y))
    if abs((best[0] + best[1]) // 2 - y) <= tol:
        return best[1]
    return int(y)


def resolve_header(path, cfg=None, log=None, row_h=None):
    """表头工作流核心：决定这次截图用哪一段做表头。

    cfg = {"mode": "auto"|"manual", "bottom": <像素 y>, "top": <像素 y>}
      - auto   : 自动识别表头内容（大标题+分类行+列名行），并做内容校验
      - manual : 使用者在预览图上校准过的表头边界，直接采用
    返回 (top, bottom, source_desc)；识别失败返回 (None, None, "")。
    """
    def emit(m):
        if log:
            try:
                log(m)
            except Exception:
                pass

    cfg = cfg or {}
    mode = cfg.get("mode", HEADER_MODE_AUTO)
    img = Image.open(path).convert("RGB")
    groups = _gridlines(img, 140, img.size[1] - 3)

    # ---- 手动模式：使用者校准过的边界 ----
    if mode == HEADER_MODE_MANUAL:
        top = cfg.get("top")
        bottom = cfg.get("bottom")
        if bottom:
            bottom = snap_to_gridline(int(bottom), groups)
            top = snap_to_gridline(int(top), groups) if top else None
            if not top or top >= bottom:
                # 没记录顶边时：从底边往上找第一条较粗的格线（合并单元格下沿）
                top = None
                for g in reversed(groups):
                    if g[1] <= bottom - 20 and g[1] - g[0] >= 20:
                        top = g[1]
                        break
                if top is None:
                    top = (groups[0][1] if groups else 140)
            emit("表头：使用已校准边界 y%d~%d" % (top, bottom))
            return top, bottom, "手动校准"

    # ---- 自动模式：识别表头内容 + 首行学员内容校验 ----
    head = detect_full_header(path)
    if not head:
        return None, None, ""
    top, bottom = head

    # 内容校验：独立按「第一个标准行高且姓名列有文字的行」找学员首行。
    # 合并单元格行（大标题/分类/多行列名）都比标准行高，不会被误认成学员。
    first_student = detect_first_student_top(path, row_h=row_h)
    if first_student is not None and abs(first_student - bottom) > 10:
        emit("✓ 自动校正：表头底边 %d → %d（对齐到第一个学员行）"
             % (bottom, first_student))
        bottom = first_student
    emit("表头：自动识别 y%d~%d（含大标题+分类行+列名行）" % (top, bottom))
    return top, bottom, "自动识别"


def capture_top_preview(doc_url, sheet_name, log=print):
    """只打开浏览器截一张顶部视图，用于「预览/校准表头」。

    返回 {"ok": bool, "top_path": str, "bands": [...], "auto": (top,bottom),
          "message": str}
    """
    doc_url = (doc_url or "").strip()
    sheet_name = (sheet_name or "").strip()
    if not doc_url.startswith("http"):
        return {"ok": False, "message": "文档链接无效"}

    def emit(m):
        if log:
            try:
                log(str(m))
            except Exception:
                pass

    tmpdir = os.path.join(tempfile.gettempdir(), "tencent_shot_tmp")
    os.makedirs(tmpdir, exist_ok=True)
    top_path = os.path.join(tmpdir, "preview_top.png")

    try:
        with sync_playwright() as p:
            emit("正在打开浏览器…")
            ctx, _bn = launch_browser(p, headless=False, log=emit)
            try:
                ctx.grant_permissions(["clipboard-read", "clipboard-write"])
            except Exception:
                pass
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            emit("正在打开文档…")
            page.goto(doc_url, wait_until="domcontentloaded")
            time.sleep(4)
            for _ in range(60):
                if not any(m in page.url for m in (
                        "login", "passport", "accounts.qq",
                        "open.weixin", "xui.ptlogin2")):
                    break
                time.sleep(2)
            time.sleep(3)
            if sheet_name:
                emit("切换到工作表：%s" % sheet_name)
                switch_sheet(page, sheet_name)
                time.sleep(0.5)
            reset_view_to_top(page)
            page.screenshot(path=top_path)
            ctx.close()
        bands = detect_header_bands(top_path)
        auto = detect_full_header(top_path)
        emit("已截取顶部视图，共 %d 个行带" % len(bands))
        return {"ok": True, "top_path": top_path, "bands": bands,
                "auto": auto, "message": "预览已就绪"}
    except Exception as e:
        import traceback
        emit("出错：%s" % e)
        emit(traceback.format_exc())
        return {"ok": False, "message": "出错：%s" % e}


def detect_selection_top(path, y_min=210, row_height=33):
    """检测姓名列里蓝色选中框的上边框 y。"""
    img = Image.open(path).convert("RGB")
    w, h = img.size
    px = img.load()
    x0, x1 = NAME_COL_X0, min(NAME_COL_X1, w)
    need = (x1 - x0) * 0.5
    cands = []
    for y in range(y_min, h - 3):
        c = 0
        for x in range(x0, x1):
            if _is_blue(*px[x, y]):
                c += 1
        if c >= need:
            cands.append(y)
    if not cands:
        return None
    groups = []
    for y in cands:
        if groups and y - groups[-1][-1] <= 2:
            groups[-1][-1] = y
        else:
            groups.append([y, y])
    tops = [g[0] for g in groups]
    for t in tops:
        if any(abs(t2 - t - row_height) <= 3 for t2 in tops if t2 > t):
            return t
    return tops[0]


def detect_row_tops_from_selection(path, count):
    """从末行蓝框 + 画面实测网格线，定位所有"可见学员行"的顶边。

    核心：不靠行号算术（隐藏行不占高度、副标题行占高度，行号差都不靠谱），
    而是直接读图 B 里真实存在的网格线，以蓝框锁定的末行为锚，
    从下往上把可见学员依次贴到相邻网格线上。
    返回 (行高, [每个可见学员的顶边...])；顶边列表长度 = 可见学员数。
    """
    img = Image.open(path).convert("RGB")
    w, h = img.size
    select_top = detect_selection_top(path, 210, LAYOUT_ROW_HEIGHT)
    if select_top is None:
        return None, []

    # 画面上真实网格线（细横线）的中心 y
    groups = _gridlines(img, 210, h - 3, thr=250)
    lines = sorted((g[0] + g[1]) // 2 for g in groups if g[1] - g[0] <= 3)
    if len(lines) < 2:
        return None, []

    # 行高 = 相邻网格线间距的中位数（排除异常大/小）
    gaps = sorted(lines[i + 1] - lines[i] for i in range(len(lines) - 1)
                  if 15 <= lines[i + 1] - lines[i] <= 60)
    if not gaps:
        return None, []
    row_h = gaps[len(gaps) // 2]

    # 末行顶边：蓝框顶边对应的那条网格线（容差 4px）
    anchor = min(lines, key=lambda y: abs(y - select_top))
    if abs(anchor - select_top) > 6:
        anchor = select_top

    # 从锚线往上，取 count 条等距网格线（每行一条，隐藏行不产生网格线）
    tops_bottom_up = [anchor]
    y = anchor
    while len(tops_bottom_up) < count:
        nxt = y - row_h
        matched = [ln for ln in lines if abs(ln - nxt) <= 4]
        if matched:
            y = max(matched)
        else:
            y = nxt  # 画面上没测到就按行高外推
        tops_bottom_up.append(y)

    tops = list(reversed(tops_bottom_up))  # 从上到下
    return row_h, tops


def detect_last_student_top_by_content(path, row_height):
    """在图 B 里找"姓名列最后一个有文字的行"的顶边。

    不依赖行号/蓝框（跳转到空行时蓝框会落在空行上），直接看姓名列
    (NAME_COL_X0~X1) 哪一行有深色文字，从下往上找最后一个有字的行。
    返回顶边 y；找不到返回 None。
    """
    img = Image.open(path).convert("RGB")
    w, h = img.size
    px = img.load()
    x0, x1 = NAME_COL_X0, min(NAME_COL_X1, w)
    # 只考虑表格网格线覆盖的区域，排除底部工作表标签/滚动条等 UI
    groups = _gridlines(img, 206, h - 3, thr=250)
    grid_lines = sorted((g[0] + g[1]) // 2 for g in groups if g[1] - g[0] <= 3)
    y_max = (max(grid_lines) - row_height) if grid_lines else (h - row_height - 4)
    candidates = []
    y = y_max
    while y >= 206:
        dark = 0
        for yy in range(y + 3, y + row_height - 3):
            for xx in range(x0 + 2, x1 - 2):
                r, g, b = px[xx, yy]
                if r + g + b < 360:   # 深色文字
                    dark += 1
        if dark >= 12:
            # 对齐到最近的网格线顶边（真实行边界）
            anchor = min(grid_lines, key=lambda ln: abs(ln - y)) if grid_lines else y
            candidates.append(anchor)
        y -= row_height
    if not candidates:
        return None
    return max(candidates)


def count_visible_rows(path, first_row_top, row_height):
    img = Image.open(path).convert("RGB")
    groups = _gridlines(img, max(0, first_row_top - 4), img.size[1] - 3)
    centers = [(g[0] + g[1]) // 2 for g in groups]
    n = 0
    y = first_row_top
    for c in centers:
        if abs(c - (y + row_height)) <= 6:
            n += 1
            y += row_height
    return n


def draw_selection_marker(card, y0, y1, x0, x1,
                          color=SELECTION_COLOR, width=2):
    px = card.load()
    w, h = card.size
    x0 = max(0, min(x0, w - 1)); x1 = max(0, min(x1, w - 1))
    y0 = max(0, min(y0, h - 1)); y1 = max(0, min(y1, h - 1))
    for d in range(width):
        for x in range(x0, x1 + 1):
            if y0 + d <= y1:
                px[x, y0 + d] = color
            if y1 - d >= y0:
                px[x, y1 - d] = color
        for y in range(y0, y1 + 1):
            if x0 + d <= x1:
                px[x0 + d, y] = color
            if x1 - d >= x0:
                px[x1 - d, y] = color


def build_card(header_img_path, rows_img_path, out_path,
               head_top, head_bottom, row_top, row_height):
    hi = Image.open(header_img_path).convert("RGB")
    ri = Image.open(rows_img_path).convert("RGB")
    w = ri.size[0]
    hh = head_bottom - head_top
    header = hi.crop((0, head_top, w, head_bottom))
    row = ri.crop((0, row_top, w, row_top + row_height))
    card = Image.new("RGB", (w, hh + row_height), (255, 255, 255))
    card.paste(header, (0, 0))
    card.paste(row, (0, hh))
    if SELECTION_MARK:
        draw_selection_marker(card, hh, hh + row_height - 1,
                              NAME_COL_X0 + 3, NAME_COL_X1 - 4)
    card.save(out_path)


# ------------------------ 核心：可被 GUI 调用的截图流程 ------------------------

def run_capture(doc_url, sheet_name, log=print, interactive=True,
                progress=None, header_config=None):
    """执行一次截图，返回结果 dict。

    doc_url       文档链接
    sheet_name    工作表名
    log           日志回调（接收 str）
    interactive   命令行模式下可在切换工作表失败时等待用户手动切换；GUI 传 False
    progress      可选，接收 (当前, 总数) 用于进度条
    header_config 可选，表头工作流配置 {"mode": "auto"|"manual", "bottom": y, "top": y}
    返回 {"ok": bool, "dir": str, "count": int, "message": str}
    """
    doc_url = (doc_url or "").strip()
    sheet_name = (sheet_name or "").strip()
    if not doc_url.startswith("http") or "在这里" in doc_url:
        return {"ok": False, "dir": "", "count": 0,
                "message": "文档链接无效，请先在文档库里保存正确的链接"}
    if not sheet_name:
        return {"ok": False, "dir": "", "count": 0,
                "message": "工作表名不能为空"}

    out_root = get_desktop_path() if SAVE_TO_DESKTOP else OUTPUT_DIR
    if DESKTOP_ROOT_FOLDER:
        out_root = os.path.join(out_root, DESKTOP_ROOT_FOLDER)
    os.makedirs(out_root, exist_ok=True)

    tmpdir = os.path.join(tempfile.gettempdir(), "tencent_shot_tmp")
    os.makedirs(tmpdir, exist_ok=True)
    tmp_top = os.path.join(tmpdir, "_tmp_top.png")
    tmp_full = os.path.join(tmpdir, "_tmp_full.png")

    def emit(msg=""):
        if log:
            try:
                log(str(msg))
            except Exception:
                pass

    try:
        with sync_playwright() as p:
            emit("正在打开浏览器…")
            ctx, _browser_name = launch_browser(p, headless=False, log=emit)
            try:
                ctx.grant_permissions(["clipboard-read", "clipboard-write"])
            except Exception:
                pass
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            emit("正在打开文档（若未登录，请在弹出的浏览器里扫码）…")
            page.goto(doc_url, wait_until="domcontentloaded")
            time.sleep(3)
            for _ in range(60):
                if not any(m in page.url for m in (
                        "login", "passport", "accounts.qq",
                        "open.weixin", "xui.ptlogin2")):
                    break
                time.sleep(2)
            time.sleep(4)

            emit("===== 工作表：%s =====" % sheet_name)
            if not switch_sheet(page, sheet_name):
                if interactive:
                    emit("⚠ 自动切换失败，请在浏览器手动切到「%s」后按回车…" % sheet_name)
                    try:
                        input()
                    except Exception:
                        pass
                    time.sleep(1)
                else:
                    ctx.close()
                    return {"ok": False, "dir": "", "count": 0,
                            "message": "找不到工作表「%s」，请检查名字是否一致" % sheet_name}

            sheet_dir = os.path.join(out_root, sanitize_filename(sheet_name))
            os.makedirs(sheet_dir, exist_ok=True)

            student_rows = []
            tsv = read_full_table_tsv(page)
            if tsv:
                student_rows = parse_student_rows(tsv, NAME_COLUMN)
                emit("解析出 %d 名学员" % len(student_rows))
            if not student_rows:
                ctx.close()
                return {"ok": False, "dir": "", "count": 0,
                        "message": "未能解析姓名列表，请确认表格里「姓名」列名是否存在"}
            names = [name for _row, name in student_rows]
            first_row = student_rows[0][0]
            last_row = student_rows[-1][0]
            emit("学员共 %d 名（表头下第 1 ~ %d 个）"
                 % (len(student_rows), len(student_rows)))
            if first_row != FIRST_STUDENT_ROW:
                emit("✓ 已自动跳过表头下方的 %d 行非学员行（副标题/空行）"
                     % (first_row - FIRST_STUDENT_ROW))

            # 图 A：顶部视图（完整表头）
            reset_view_to_top(page)
            page.screenshot(path=tmp_top)
            emit("已截取表头视图")

            # 图 B：跳到真实最后一名学员行（用 TSV 行号，不再写死）
            jump_to_cell(page, NAME_COLUMN, last_row)
            time.sleep(0.5)
            page.screenshot(path=tmp_full)
            emit("已截取学员行视图")

            # 表头工作流：自动识别或采用使用者校准的边界
            if AUTO_DETECT_LAYOUT:
                head = resolve_header(tmp_top, header_config, log=emit)
            else:
                head = None
            if head and head[0] is not None:
                h_top, h_bottom_head, head_source = head
            else:
                h_top, h_bottom_head = LAYOUT_HEADER_TOP, LAYOUT_HEADER_BOTTOM
                head_source = "固定参数回退"
                emit("⚠ 表头识别失败，退回固定参数：y%d~%d"
                     % (h_top, h_bottom_head))
            emit("表头[%s]：y%d~%d（高 %d）"
                 % (head_source, h_top, h_bottom_head, h_bottom_head - h_top))

            # 图 B：末行蓝框实测行高；末行顶边用"姓名列内容检测"（不依赖行号/蓝框）
            row_h, b_tops = detect_row_tops_from_selection(tmp_full, len(names))
            if not row_h:
                row_h = LAYOUT_ROW_HEIGHT
            b_last_top = detect_last_student_top_by_content(tmp_full, row_h)
            if b_last_top is None and b_tops:
                b_last_top = b_tops[-1]
            emit("图B 行高 %dpx，末行顶边 %s（姓名列内容检测）"
                 % (row_h, b_last_top))

            img_full_h = Image.open(tmp_full).size[1]
            # 每个学员 j 的行顶边：优先图 A（表头底边往下），超出图 A 可见区则用图 B
            # 图 A 可见下限：留 4px 边距
            a_limit = img_full_h - 4
            def top_for(j):
                a_top = h_bottom_head + j * row_h
                if a_top + row_h <= a_limit:
                    return a_top, tmp_top   # 图 A 可见
                if b_last_top is not None:
                    b_top = b_last_top - (len(names) - 1 - j) * row_h
                    if b_top >= 206:        # 图 B 可见（表头下方）
                        return b_top, tmp_full
                return a_top, tmp_top       # 兜底用图 A（可能超出，但极少见）

            made = 0
            for j, (row_no, name) in enumerate(student_rows):
                if STUDENT_COUNT > 0 and made >= STUDENT_COUNT:
                    break
                top_y, src_img = top_for(j)
                out = os.path.join(
                    sheet_dir, "%03d_%s.png" % (row_no, sanitize_filename(name)))
                build_card(tmp_top, src_img, out,
                           h_top, h_bottom_head, top_y, row_h)
                made += 1
                emit("[%s] 行 %d 姓名=%s 顶边y%d(%s)"
                     % (sheet_name, row_no, name, top_y,
                        "图A" if src_img == tmp_top else "图B"))
                if progress:
                    try:
                        progress(made, len(student_rows))
                    except Exception:
                        pass
            # 隐藏行提示：TSV 里有但画面截不到（依据图 B 末尾对齐推断）
            if b_tops and len(b_tops) < len(names):
                n_hidden = len(names) - len(b_tops)
                emit("⚠ 可能有 %d 行被隐藏（画面上看不到），已跳过；如需截图请取消隐藏"
                     % n_hidden)
            ctx.close()
        emit("")
        emit("完成：%s" % sheet_dir)
        return {"ok": True, "dir": sheet_dir, "count": made,
                "message": "完成，共 %d 张" % made}
    except Exception as e:
        import traceback
        emit("出错：%s" % e)
        emit(traceback.format_exc())
        return {"ok": False, "dir": "", "count": 0,
                "message": "出错：%s" % e}


# ------------------------ 命令行入口 ------------------------

def parse_args():
    ap = argparse.ArgumentParser(description="腾讯文档在线表格学员名单逐行截屏")
    ap.add_argument("sheet", nargs="?", default=None,
                    help="要截图的工作表名")
    ap.add_argument("--url", default=None,
                    help="文档链接（覆盖配置里的 DOC_URL）")
    ap.add_argument("--calibrate", action="store_true",
                    help="只截一张整屏图用于校准，然后退出")
    return ap.parse_args()


def main():
    args = parse_args()
    doc_url = (args.url or DOC_URL).strip()
    if args.calibrate:
        # 校准模式：沿用原逻辑，截一张整屏图
        sheet_name = args.sheet or SHEET_NAME
        out_root = get_desktop_path() if SAVE_TO_DESKTOP else OUTPUT_DIR
        os.makedirs(out_root, exist_ok=True)
        with sync_playwright() as p:
            ctx, _bn = launch_browser(p, headless=False, log=print)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(doc_url, wait_until="domcontentloaded")
            time.sleep(7)
            if sheet_name:
                switch_sheet(page, sheet_name)
            jump_to_cell(page, NAME_COLUMN, FIRST_STUDENT_ROW)
            out = os.path.join(out_root, "calibrate_%s.png" % sanitize_filename(sheet_name))
            page.screenshot(path=out)
            ctx.close()
        print("校准整屏图：%s" % out)
        return
    sheet_name = args.sheet or SHEET_NAME
    if not sheet_name:
        sheet_name = input("请输入这次课的工作表名：").strip()
    result = run_capture(doc_url, sheet_name, log=print, interactive=True)
    if not result["ok"]:
        print(result["message"])
        sys.exit(1)


if __name__ == "__main__":
    main()
