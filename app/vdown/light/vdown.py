# -*- coding: utf-8 -*-
r"""
Vdown —— 基于 yt-dlp 的图形化下载器（队列 / 多任务版）

目录结构：
    Vdown\
      启动.bat            <- 唯一启动入口，双击即可
      app\vdown.py        <- 本文件
      bin\yt-dlp.exe      <- 下载核心
      bin\ffmpeg.exe      <- 音视频合并 / 转码（B 站等双流视频必需）
      cache\              <- 配置 / 记录 / 队列 / 图标 / 临时文件
      cache\temp          <- 更新包、测试文件等临时内容
      下载\               <- 默认保存位置（自动创建）
"""

import hashlib
import json
import os
import queue
import re
import ssl
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.parse
import urllib.request
import zipfile
from tkinter import filedialog, messagebox, ttk

APP_VERSION = "2.8"
UI_VERSION = "1.0.0"       # 界面/关于里显示的版本号

# ---------------------------------------------------------------- 路径与常量

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)
BIN_DIR = os.path.join(ROOT_DIR, "bin")
CACHE_DIR = os.path.join(ROOT_DIR, "cache")
LEGACY_CACHE_DIR = os.path.join(ROOT_DIR, "缓存")
TEMP_DIR = os.path.join(CACHE_DIR, "temp")
THUMB_DIR = os.path.join(CACHE_DIR, "thumbs")
STAGE_DIR = os.path.join(CACHE_DIR, "update")
PENDING_YTDLP = os.path.join(STAGE_DIR, "yt-dlp.exe")
YTDLP_EXE = os.path.join(BIN_DIR, "yt-dlp.exe")
FFMPEG_EXE = os.path.join(BIN_DIR, "ffmpeg.exe")
FFMPEG_DIR = BIN_DIR
DEFAULT_OUT_DIR = os.path.join(ROOT_DIR, "下载")
SETTINGS_FILE = os.path.join(CACHE_DIR, "settings.json")
ARCHIVE_FILE = os.path.join(CACHE_DIR, "downloaded.txt")
RECORDS_FILE = os.path.join(CACHE_DIR, "records.json")
QUEUE_FILE = os.path.join(CACHE_DIR, "queue.json")
VERSIONS_FILE = os.path.join(CACHE_DIR, "versions.json")
ICON_FILE = os.path.join(ROOT_DIR, "logo.ico")
if not os.path.exists(ICON_FILE):
    ICON_FILE = os.path.join(CACHE_DIR, "vdown.ico")
LOGO_PNG = os.path.join(ROOT_DIR, "logo.png")

# 老版本的配置文件散在 app 目录，第一次运行时搬进 cache
_OLD_FILES = {"settings.json": SETTINGS_FILE,
              "records.json": RECORDS_FILE,
              "downloaded.txt": ARCHIVE_FILE}


def prepare_cache():
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        os.makedirs(TEMP_DIR, exist_ok=True)
        os.makedirs(THUMB_DIR, exist_ok=True)
        os.makedirs(STAGE_DIR, exist_ok=True)
    except Exception:
        pass
    # 上一版中文目录名 -> cache
    if os.path.isdir(LEGACY_CACHE_DIR):
        for name in os.listdir(LEGACY_CACHE_DIR):
            src = os.path.join(LEGACY_CACHE_DIR, name)
            dst = os.path.join(CACHE_DIR, name)
            if os.path.isfile(src) and not os.path.exists(dst):
                try:
                    os.replace(src, dst)
                except Exception:
                    pass
        try:
            os.rmdir(LEGACY_CACHE_DIR)
        except Exception:
            pass
    for old_name, new_path in _OLD_FILES.items():
        old_path = os.path.join(APP_DIR, old_name)
        if os.path.exists(old_path):
            try:
                if not os.path.exists(new_path):
                    os.replace(old_path, new_path)
                else:
                    os.remove(old_path)
            except Exception:
                pass

IS_WIN = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0
CREATE_NEW_GROUP = 0x00000200 if IS_WIN else 0

MARK = "__VDLP__|"
PROGRESS_TMPL = (
    "download:" + MARK +
    "%(progress.status)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|"
    "%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s|"
    "%(info.format_id)s|%(info.title)s"
)

ST_WAIT = "排队中"
ST_RUN = "下载中"
ST_MERGE = "合并中"
ST_DONE = "已完成"
ST_DUP = "重复跳过"
ST_FAIL = "失败"
ST_STOP = "已暂停"

DONE_STATES = (ST_DONE, ST_DUP, ST_FAIL, ST_STOP)
END_STATES = (ST_DONE, ST_DUP)          # “清空已完成”只清这两种
PAUSED_STATES = (ST_RUN, ST_MERGE)      # 关窗口/退出时改成“已暂停”

QUALITIES = [
    ("最佳画质（自动合并为 MP4）", ["-f", "bv*+ba/b", "--merge-output-format", "mp4"]),
    ("1080P 及以下", ["-f", "bv*[height<=1080]+ba/b[height<=1080]", "--merge-output-format", "mp4"]),
    ("720P 及以下", ["-f", "bv*[height<=720]+ba/b[height<=720]", "--merge-output-format", "mp4"]),
    ("仅音频 · MP3", ["-x", "--audio-format", "mp3", "--audio-quality", "0"]),
    ("仅音频 · M4A", ["-x", "--audio-format", "m4a"]),
    ("仅视频 · 无声音", ["-f", "bv*/b"]),
]

# 常驻主界面的常用设置
DEFAULT_SETTINGS = {
    "dir_mode": "default",          # default / last
    "last_dir": DEFAULT_OUT_DIR,
    "quality": QUALITIES[0][0],
    "subs": False,
    "thumb": False,
    "playlist": False,
    "open_after": False,
    "skip_duplicate": True,
    # 收进设置窗口的高频但少改项
    "concurrency": 1,
    "fragments": 4,
    # 自定义文件名（链接 -> 不带扩展名的名字），随时改名都记在这里
    "custom_names": {},
    # 界面主题：system / dark / light
    "theme": "system",
    "log_open": True,
}


# ---------------------------------------------------------------- 主题配色

PALETTES = {
    "dark": {
        "bg": "#101114", "panel": "#191b1f", "card": "#22252a", "card_sel": "#2c2a26",
        "border": "#353b44", "text": "#e9eaec", "sub": "#9aa0a8",
        "accent": "#e08a3c", "bar_bg": "#3a3d43", "entry": "#131519",
        "ok": "#4cc38a", "err": "#f2716d", "warn": "#e0a63c", "info": "#6aa9ff",
        "log_bg": "#111317", "btn": "#2a2d33", "btn_hover": "#383c43",
    },
    "light": {
        "bg": "#f2f3f5", "panel": "#ffffff", "card": "#ffffff", "card_sel": "#eaf1ff",
        "border": "#e2e5ea", "text": "#1f2328", "sub": "#6b7280",
        "accent": "#2f6fed", "bar_bg": "#e6e8ec", "entry": "#ffffff",
        "ok": "#15803d", "err": "#c0281f", "warn": "#b26a00", "info": "#1a5fb4",
        "log_bg": "#fafbfc", "btn": "#eef0f3", "btn_hover": "#e2e6ec",
    },
}

THEME_LABELS = [("跟随系统", "system"), ("深色（黑天模式）", "dark"), ("浅色（白天模式）", "light")]


def system_is_dark():
    """读 Windows 的“应用使用浅色主题”开关；读不到就按深色处理"""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        winreg.CloseKey(key)
        return int(val) == 0
    except Exception:
        return True


def _colorref(hex_color):
    hex_color = (hex_color or "#000000").lstrip("#")
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return (b << 16) | (g << 8) | r


def polish_window(win, bg="#101114", dark=True):
    """Win11：窗口圆角 + 边框颜色跟随背景（去掉白色外边框）+ 标题栏深浅"""
    try:
        import ctypes
        win.update_idletasks()
        hwnd = int(win.wm_frame(), 16)
        if not hwnd:
            return
        dwm = ctypes.windll.dwmapi
        corner = ctypes.c_int(2)                    # DWMWCP_ROUND
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner))
        border = ctypes.c_int(_colorref(bg))        # DWMWA_BORDER_COLOR
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border), ctypes.sizeof(border))
        mode = ctypes.c_int(1 if dark else 0)       # DWMWA_USE_IMMERSIVE_DARK_MODE
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(mode), ctypes.sizeof(mode))
    except Exception:
        pass

UPDATE_SOURCES = [
    "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest",
    "https://cdn.jsdelivr.net/gh/yt-dlp/yt-dlp@master/yt_dlp/version.py",
    "https://raw.githubusercontent.com/yt-dlp/yt-dlp/master/yt_dlp/version.py",
    "https://gh-proxy.com/https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest",
]

# 软件自身的版本清单（拿不到就静默跳过，不提示网络问题）
SELF_VERSION_URLS = [
    "https://www.de88.cn/app/vdown/version.json",
    "https://raw.githubusercontent.com/tyxs98/tyxs98.github.io/main/app/vdown/version.json",
    "https://gh-proxy.com/https://raw.githubusercontent.com/tyxs98/tyxs98.github.io/main/app/vdown/version.json",
]
DOWNLOAD_PAGE = "https://www.de88.cn/app/vdown/index.html"   # 全量更新（下载页）
SELF_LIGHT_URL = "https://www.de88.cn/app/vdown/light/vdown.py"  # 轻量更新（只换主程序）
SELF_STAGE = os.path.join(STAGE_DIR, "self")
UPDATE_MIRRORS = [
    "https://github.com/yt-dlp/yt-dlp/releases/download/{tag}/yt-dlp.exe",
    "https://gh-proxy.com/https://github.com/yt-dlp/yt-dlp/releases/download/{tag}/yt-dlp.exe",
    "https://ghfast.top/https://github.com/yt-dlp/yt-dlp/releases/download/{tag}/yt-dlp.exe",
    "https://ghproxy.net/https://github.com/yt-dlp/yt-dlp/releases/download/{tag}/yt-dlp.exe",
]
# 不知道版本号时直接拿 latest（启动自检补文件用）
LATEST_YTDLP_MIRRORS = [
    "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe",
    "https://gh-proxy.com/https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe",
    "https://ghfast.top/https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe",
    "https://ghproxy.net/https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe",
]

# ffmpeg 更新：gyan.dev 的 release 版本号是一个纯文本文件，包是 zip
FFMPEG_VERSION_URLS = [
    "https://www.gyan.dev/ffmpeg/builds/release-version",
    "https://gh-proxy.com/https://api.github.com/repos/GyanD/codexffmpeg/releases/latest",
    "https://ghfast.top/https://api.github.com/repos/GyanD/codexffmpeg/releases/latest",
]
FFMPEG_ZIP_URLS = [
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
    "https://gh-proxy.com/https://github.com/GyanD/codexffmpeg/releases/download/{ver}/ffmpeg-{ver}-essentials_build.zip",
    "https://ghfast.top/https://github.com/GyanD/codexffmpeg/releases/download/{ver}/ffmpeg-{ver}-essentials_build.zip",
]

# ---------------------------------------------------------------- 小工具


def fetch_text(urls, timeout=8, limit=400000):
    """依次尝试多个地址，全部失败返回 None（不抛异常）"""
    contexts = []
    try:
        contexts.append(ssl.create_default_context())
    except Exception:
        pass
    try:
        contexts.append(ssl._create_unverified_context())
    except Exception:
        pass
    for url in urls:
        for ctx in contexts:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Vdown/%s" % UI_VERSION})
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                    return resp.read(limit).decode("utf-8", "replace")
            except Exception:
                continue
    return None


def fmt_size(num):
    if num is None or num < 0:
        return "未知"
    num = float(num)
    if num < 1024:
        return "%.0f B" % num
    for unit in ("KB", "MB", "GB", "TB"):
        num /= 1024.0
        if num < 1024 or unit == "TB":
            return "%.1f %s" % (num, unit)
    return "%.1f TB" % num


def fmt_speed(num):
    if num is None or num <= 0:
        return "-- /s"
    return fmt_size(num) + "/s"


def fmt_eta(sec):
    if sec is None or sec < 0:
        return "--:--"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "%d:%02d:%02d" % (h, m, s)
    return "%02d:%02d" % (m, s)


def short_text(text, limit=70):
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def to_num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def ver_key(text):
    nums = re.findall(r"\d+", text or "")
    while len(nums) < 3:
        nums.append("0")
    return tuple(int(x) for x in nums[:4])


BAD_CHARS = '<>:"/\\|?*'


def clean_name(name, default="未命名"):
    """百分号解码 + 去掉非法字符；default 决定清理后为空时返回什么"""
    name = urllib.parse.unquote(name or "")
    name = "".join(ch for ch in name if ch not in BAD_CHARS and ord(ch) >= 32)
    name = name.replace("\t", " ").strip().strip(".")
    return name[:150] or default


MARK_BYTES = MARK.encode("ascii")


def url_key(url):
    """把链接归一成“视频 ID”，这样同一个视频换了参数/分享尾巴也能认出是同一个"""
    url = (url or "").strip()
    m = re.search(r"(?:v=|/video/|youtu\.be/|/shorts/|/embed/|/watch/)([A-Za-z0-9_-]{6,})", url)
    if m:
        return m.group(1)
    return url


def decode_line(raw):
    """yt-dlp 普通日志是 UTF-8，但进度模板那行走的是系统本地编码（简体中文为 GBK），
    所以按行判断：带标记的行先用 GBK，其余先用 UTF-8，失败再互相兜底。"""
    order = ("gbk", "utf-8") if raw.startswith(MARK_BYTES) else ("utf-8", "gbk")
    for enc in order:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def mkdirs(path):
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass


def _outer_metrics(win):
    """返回 (外框宽, 外框高, 左边框, 顶边框)；窗口还没映射时用请求尺寸估算"""
    try:
        win.update_idletasks()
    except Exception:
        pass
    w, h = win.winfo_width(), win.winfo_height()
    if w <= 1 or h <= 1:
        return win.winfo_reqwidth(), win.winfo_reqheight(), 0, 0
    bl = max(0, win.winfo_rootx() - win.winfo_x())
    bt = max(0, win.winfo_rooty() - win.winfo_y())
    return w + 2 * bl, h + bt + bl, bl, bt


def center_over(win, parent):
    """把子窗口（含标题栏与边框）居中到父窗口"""
    cw, ch, _cbl, _cbt = _outer_metrics(win)
    pw, ph, _pbl, _pbt = _outer_metrics(parent)
    px, py = parent.winfo_x(), parent.winfo_y()
    x = max(0, px + (pw - cw) // 2)
    y = max(0, py + (ph - ch) // 2)
    win.geometry("+%d+%d" % (x, y))


def center_later(win, parent):
    """窗口真正映射后再校正一次，避免尺寸还没算准时的偏移"""
    win.after(50, lambda: center_over(win, parent))


def ask_text(parent, title, prompt, initial=""):
    """居中显示的单行输入框"""
    dlg = tk.Toplevel(parent)
    dlg.title(title)
    dlg.transient(parent)
    dlg.resizable(False, False)
    var = tk.StringVar(value=initial)
    body = ttk.Frame(dlg, padding=14)
    body.pack(fill="both", expand=True)
    body.columnconfigure(0, weight=1)
    ttk.Label(body, text=prompt).grid(row=0, column=0, sticky="w")
    ent = ttk.Entry(body, textvariable=var, width=58)
    ent.grid(row=1, column=0, sticky="ew", pady=(8, 12))
    result = {"value": None}

    def _ok(event=None):
        result["value"] = var.get()
        dlg.destroy()

    btns = ttk.Frame(body)
    btns.grid(row=2, column=0, sticky="e")
    ttk.Button(btns, text="取消", command=dlg.destroy).pack(side="right")
    ttk.Button(btns, text="确定", command=_ok).pack(side="right", padx=8)
    ent.bind("<Return>", _ok)
    dlg.bind("<Escape>", lambda e: dlg.destroy())

    center_over(dlg, parent)
    center_later(dlg, parent)
    ent.focus_set()
    ent.selection_range(0, "end")
    dlg.grab_set()
    dlg.wait_window()
    return result["value"]


def ensure_icon(path):
    """生成一个 32x32 的小图标（蓝底白色下载箭头），只用标准库"""
    if os.path.exists(path):
        return path
    n = 32
    px = bytearray()
    for y in range(n - 1, -1, -1):                 # BMP 自下而上
        for x in range(n):
            dx, dy = x - 15.5, y - 15.5
            if dx * dx + dy * dy > 14.6 * 14.6:
                px += b"\x00\x00\x00\x00"
                continue
            b, g, r, a = 214, 108, 45, 255          # BGRA 蓝色圆
            arrow = (abs(dx) <= 3.0 and 7 <= y <= 17) or \
                    (16 <= y <= 24 and abs(dx) <= (24 - y) * 0.95)
            if arrow:
                b = g = r = 255
            px += bytes((b, g, r, a))
    mask = b"\x00" * (4 * n) * n
    dib = struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, len(px), 0, 0, 0, 0)
    image = dib + bytes(px) + mask
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", n, n, 0, 0, 1, 32, len(image), 22)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fp:
            fp.write(header + entry + image)
    except Exception:
        return None
    return path


if IS_WIN:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT,
                                      wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                    wintypes.WPARAM, wintypes.LPARAM]
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT,
                                   ctypes.c_size_t, wintypes.LPCWSTR]

    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND,
                                 wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD), ("Data4", ctypes.c_byte * 8)]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
                    ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                    ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
                    ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD),
                    ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
                    ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64),
                    ("dwInfoFlags", wintypes.DWORD), ("guidItem", GUID),
                    ("hBalloonIcon", wintypes.HICON)]


class TrayIcon(object):
    """任务栏小图标：左键单击/双击打开主界面，右键菜单可退出"""

    WM_TRAY = 0x8000 + 20

    def __init__(self, out_queue, icon_path):
        if not IS_WIN:
            raise RuntimeError("托盘只在 Windows 上可用")
        self.q = out_queue
        self.icon_path = icon_path
        self.hwnd = None
        self._nid = None
        self._ready = threading.Event()
        self._error = None
        self._thread = None
        self._wndproc_ref = WNDPROC(self._wndproc)

    # ---- 外部
    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(4.0)
        if self._error:
            raise RuntimeError(self._error)

    def stop(self):
        try:
            if self.hwnd:
                user32.PostMessageW(self.hwnd, 0x0010, 0, 0)   # WM_CLOSE
                self._thread.join(2.0)
        except Exception:
            pass

    # ---- 内部
    def _run(self):
        try:
            self._create()
        except Exception as exc:               # noqa: BLE001
            self._error = str(exc)
            self._ready.set()
            return
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _create(self):
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = "VdownTrayWnd"
        user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, "VdownTrayWnd", "Vdown", 0,
                                           0, 0, 0, 0, None, None, hinst, None)
        if not self.hwnd:
            raise RuntimeError("创建托盘窗口失败")

        icon = None
        path = ensure_icon(self.icon_path)
        if path:
            icon = user32.LoadImageW(None, path, 1, 0, 0, 0x10 | 0x40)  # IMAGE_ICON|LOADFROMFILE|DEFAULTSIZE
        if not icon:
            icon = user32.LoadIconW(None, ctypes.c_wchar_p(32512))       # IDI_APPLICATION

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = 0x1 | 0x2 | 0x4          # NIF_MESSAGE|NIF_ICON|NIF_TIP
        nid.uCallbackMessage = self.WM_TRAY
        nid.hIcon = icon
        nid.szTip = "Vdown · 视频下载器（右键可退出）"
        if not shell32.Shell_NotifyIconW(0, ctypes.byref(nid)):           # NIM_ADD
            raise RuntimeError("添加托盘图标失败")
        self._nid = nid

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == self.WM_TRAY:
            event = lparam & 0xFFFF
            if event in (0x0202, 0x0203):          # WM_LBUTTONUP / DBLCLK
                self.q.put("show")
            elif event == 0x0205:                  # WM_RBUTTONUP
                self._popup(hwnd)
            return 0
        if msg == 0x0010:                          # WM_CLOSE
            try:
                shell32.Shell_NotifyIconW(2, ctypes.byref(self._nid))      # NIM_DELETE
            except Exception:
                pass
            user32.DestroyWindow(hwnd)
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _popup(self, hwnd):
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, 0x0000, 1, "显示主界面")
        user32.AppendMenuW(menu, 0x0800, 0, None)      # MF_SEPARATOR
        user32.AppendMenuW(menu, 0x0000, 2, "退出 Vdown")
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd)
        cmd = user32.TrackPopupMenu(menu, 0x0100 | 0x0002, pt.x, pt.y, 0, hwnd, None)
        user32.DestroyMenu(menu)
        user32.PostMessageW(hwnd, 0, 0, 0)
        if cmd == 1:
            self.q.put("show")
        elif cmd == 2:
            self.q.put("quit")


def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fp:
            return json.load(fp)
    except Exception:
        return default


def save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as fp:
            json.dump(data, fp, ensure_ascii=False, indent=2)
    except Exception:
        pass

def load_settings():
    data = dict(DEFAULT_SETTINGS)
    data.update(load_json(SETTINGS_FILE, {}))
    if data.get("quality") not in [q[0] for q in QUALITIES]:
        data["quality"] = QUALITIES[0][0]
    return data


def save_settings(data):
    save_json(SETTINGS_FILE, data)


def guess_id(path, url):
    name = os.path.basename(path or "")
    m = re.search(r"\[([A-Za-z0-9_-]{5,})\]", name)
    if m:
        return m.group(1)
    tail = (url or "").rstrip("/").split("/")[-1]
    return tail[:40] or (name[:40] or "unknown")


# ---------------------------------------------------------------- 单任务下载


class TaskRunner(threading.Thread):
    """一个线程下载一个任务，进度通过队列回传界面。"""

    def __init__(self, task, settings, outdir, msgq):
        super().__init__(daemon=True)
        self.task = task
        self.tid = task["id"]
        self.s = settings
        self.outdir = outdir
        self.msgq = msgq
        self._proc = None
        self._cancel = False

        self.seg_total = 1
        self.seg_done = 0
        self.seg_frac = 0.0
        self.seg_active = False
        self.pct_max = 0.0
        self.path = ""
        self.title = task.get("title") or ""
        self.duplicate = False

    # ---------- 控制
    def cancel(self):
        self._cancel = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                if IS_WIN:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                                   creationflags=CREATE_NO_WINDOW,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    proc.terminate()
            except Exception:
                pass

    # ---------- 命令行
    def _cmd(self):
        cmd = [
            YTDLP_EXE,
            "--newline",
            "--no-colors",
            "--encoding", "utf-8",
            "--ffmpeg-location", FFMPEG_DIR,
            "--no-mtime",
            "--retries", "10",
            "--fragment-retries", "10",
            "--concurrent-fragments", str(max(1, int(self.s.get("fragments", 4) or 4))),
            "--trim-filenames", "110",
            "--windows-filenames",
            "--continue",
            "-P", self.outdir,
            "--progress-template", PROGRESS_TMPL,
        ]

        outname = (self.task.get("outname") or "").strip()
        if outname:
            cmd += ["-o", outname + ".%(ext)s"]
        else:
            cmd += ["-o", "%(title)s [%(id)s].%(ext)s"]

        # 用户手动“继续下载 / 重新下载”的任务不查下载档案，否则会被判成已下载而跳过
        if self.s.get("skip_duplicate", True) and not self.task.get("no_archive"):
            cmd += ["--download-archive", ARCHIVE_FILE, "--no-overwrites"]

        quality = self.s.get("quality") or QUALITIES[0][0]
        cmd += list(dict(QUALITIES).get(quality, QUALITIES[0][1]))

        if self.s.get("subs"):
            cmd += ["--write-subs", "--write-auto-subs",
                    "--sub-langs", "zh-Hans,zh-CN,zh,en", "--embed-subs"]
        if self.s.get("thumb"):
            cmd += ["--write-thumbnail"]
        if not self.s.get("playlist", False):
            cmd += ["--no-playlist"]

        cmd.append(self.task["url"])
        return cmd

    # ---------- 进度
    def _progress(self, status, dl, tb, tbe, sp, eta, fmt, title):
        if title and title != self.title:
            self.title = title
            self.msgq.put(("title", self.tid, title))

        # 一个链接可能拆成“视频流+音频流”多段，段数从 format_id 里的加号数推断
        if fmt:
            self.seg_total = max(self.seg_total, fmt.count("+") + 1)

        total = tb or tbe
        frac = (dl / total) if (dl and total) else 0.0
        self.seg_frac = min(1.0, frac)

        if status == "finished":
            if self.seg_active:          # 只有真正下过的段才算完成，重复的 finished 不重复计
                self.seg_done += 1
            self.seg_active = False
            self.seg_frac = 0.0
        else:
            self.seg_active = True

        denom = max(self.seg_total, self.seg_done + (1 if status != "finished" else 0), 1)
        pct = min(1.0, (self.seg_done + self.seg_frac) / denom) * 100.0
        # 只许往前走，避免段数判断偏差时进度条来回跳
        pct = max(pct, self.pct_max)
        self.pct_max = pct

        self.msgq.put(("progress", self.tid, {
            "pct": pct,
            "downloaded": dl,
            "total": total,
            "speed": sp,
            "eta": eta,
            "seg": min(self.seg_done + 1, self.seg_total),
            "segs": self.seg_total,
        }))

    # ---------- 解析输出
    def _handle_line(self, line):
        if line.startswith(MARK):
            parts = line[len(MARK):].split("|", 7)
            if len(parts) < 8:
                return
            status, dl, tb, tbe, sp, eta, fmt, title = parts
            self._progress(status.strip(), to_num(dl), to_num(tb), to_num(tbe),
                           to_num(sp), to_num(eta), (fmt or "").strip(), title.strip())
            return

        self.msgq.put(("log", self.tid, line))

        if "format(s)" in line and "Downloading" in line:
            m = re.search(r"Downloading\s+(\d+)\s+format\(s\)\s*:?\s*([0-9A-Za-z_,+-]*)", line)
            if m:
                # 有的站写“1 format(s)”但实际给的是 100026+30280 两段，加号更可信
                count = max(int(m.group(1)), (m.group(2) or "").count("+") + 1)
                self.seg_total = max(1, count)
        elif line.startswith("[download] Destination:"):
            self.path = line.split("Destination:", 1)[1].strip()
        elif line.startswith("[Merger]") and "into" in line:
            self.msgq.put(("state", self.tid, ST_MERGE))
            self.path = line.split("into", 1)[1].strip().strip('"')
        elif "has already been recorded in the archive" in line or \
                "has already been downloaded" in line:
            self.duplicate = True

    # ---------- 主流程
    def run(self):
        self.msgq.put(("state", self.tid, ST_RUN))
        cmd = self._cmd()
        self.msgq.put(("log", self.tid, "命令：" + " ".join(cmd)))
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, cwd=ROOT_DIR,
                creationflags=CREATE_NO_WINDOW | CREATE_NEW_GROUP)
        except Exception as exc:                       # noqa: BLE001
            self.msgq.put(("task_end", self.tid, False, "无法启动 yt-dlp：%s" % exc, ""))
            return

        self._proc = proc
        for raw in iter(proc.stdout.readline, b""):
            line = decode_line(raw).rstrip("\r\n")
            if line:
                self._handle_line(line)
        try:
            proc.stdout.close()
        except Exception:
            pass
        code = proc.wait()
        self._proc = None

        if self._cancel:
            self.msgq.put(("task_end", self.tid, False, "已手动暂停", self.path))
            return
        if code != 0:
            self.msgq.put(("task_end", self.tid, False, "yt-dlp 退出码 %s" % code, self.path))
            return
        if self.duplicate:
            self.msgq.put(("task_end", self.tid, True, "已有下载记录，跳过", self.path))
            return
        self.msgq.put(("task_end", self.tid, True, "", self._finalize_name()))

    # ---------- 收尾：按用户设定的名字落地，并清理非法字符
    def _finalize_name(self):
        path = self.path
        if not path or not os.path.exists(path):
            return path
        folder, name = os.path.split(path)
        stem, ext = os.path.splitext(name)
        raw = (self.task.get("outname") or "").strip()
        # 用户没改名时必须保留原标题，不能退化成“未命名”
        want = clean_name(raw, "") if raw else clean_name(stem, "")
        if not want:
            want = stem or "未命名"
        if want != stem:
            target = os.path.join(folder, want + ext)
            if os.path.abspath(target) == os.path.abspath(path):
                return path
            try:
                if os.path.exists(target):
                    target = os.path.join(folder, "%s_%d%s" % (want, int(time.time()) % 100000, ext))
                os.replace(path, target)
                path = target
            except Exception:
                pass
        return path


# ---------------------------------------------------------------- 圆角控件


def round_rect(cv, x1, y1, x2, y2, radius, **kwargs):
    """在 Canvas 上画圆角矩形（smooth 多边形近似，radius 会自动收敛）"""
    radius = max(0.0, min(float(radius), (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    pts = [x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
           x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
           x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1]
    return cv.create_polygon(pts, smooth=True, splinesteps=24, **kwargs)


class RoundButton(tk.Canvas):
    """药丸形圆角按钮，跟随主题换色；kind: accent（主色）/ soft（次级）/ text（文字按钮）"""

    def __init__(self, master, text, command=None, pal=None, kind="soft",
                 height=30, padx=18, font=None, width=None):
        self.pal = pal or PALETTES["dark"]
        self.kind = kind
        self.text = text
        self.command = command
        self._hover = False
        self._enabled = True
        self._font = font or ("Microsoft YaHei UI", 10)
        try:
            self._bg = master.cget("bg")
        except Exception:
            self._bg = self.pal["bg"]
        if width is None:
            probe = tkfont.Font(family=self._font[0], size=self._font[1])
            width = probe.measure(text) + padx * 2
        super().__init__(master, width=width, height=height, highlightthickness=0,
                         bd=0, bg=self._bg, cursor="hand2", takefocus=0)
        self._iw, self._ih = width, height
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self._draw()

    # ---- 外观
    def _colors(self):
        pal = self.pal
        if not self._enabled:
            base = pal["btn"]
            fg = pal["sub"]
        elif self.kind == "accent":
            base = pal["accent"]
            fg = "#ffffff"
        elif self.kind == "text":
            base = self._bg
            fg = pal["accent"] if self._hover else pal["sub"]
        else:
            base = pal["btn"]
            fg = pal["text"]
        if self._hover and self._enabled:
            if self.kind == "accent":
                base = pal.get("accent_hover", pal["accent"])
            elif self.kind == "text":
                base = self._bg
            else:
                base = pal["btn_hover"]
        return base, fg

    def _draw(self):
        self.delete("all")
        self.configure(bg=self._bg)
        fill, fg = self._colors()
        if self.kind != "text":
            round_rect(self, 1, 1, self._iw - 1, self._ih - 1, self._ih / 2.0,
                       fill=fill, outline=fill)
        self.create_text(self._iw / 2.0, self._ih / 2.0 + 1, text=self.text,
                         fill=fg, font=self._font)
        if self.kind == "text" and self._hover:
            self.create_line(6, self._ih - 5, self._iw - 6, self._ih - 5,
                             fill=fg, width=1)

    def set_text(self, text):
        if text != self.text:
            self.text = text
            probe = tkfont.Font(family=self._font[0], size=self._font[1])
            want = probe.measure(text) + 36
            if want != self._iw:
                self._iw = want
                self.configure(width=want)
            self._draw()

    def set_enabled(self, enabled):
        self._enabled = bool(enabled)
        try:
            self.configure(cursor="hand2" if enabled else "arrow")
        except Exception:
            pass
        self._draw()

    def apply_theme(self, pal):
        self.pal = pal
        try:
            self._bg = self.master.cget("bg")
        except Exception:
            self._bg = pal["bg"]
        self._draw()

    # ---- 交互
    def _on_click(self, _event=None):
        if self._enabled and self.command:
            self.command()

    def _on_enter(self, _event=None):
        self._hover = True
        self._draw()

    def _on_leave(self, _event=None):
        self._hover = False
        self._draw()


# ---------------------------------------------------------------- 任务卡片列表


class TaskCards(tk.Frame):
    """图片样式的任务列表：每张卡片是一块 Canvas，圆角底 + 封面 + 标题 + 细进度条"""

    H, TW, TH = 100, 116, 66

    def __init__(self, master, app):
        super().__init__(master, bg=app.pal["panel"])
        self.app = app
        self.pal = app.pal
        self.cards = {}
        self.photos = {}
        self.sel = None
        self._empty_shown = True

        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=self.pal["panel"])
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.vsb.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        self.body = tk.Frame(self.canvas, bg=self.pal["panel"])
        self.win = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._on_body)
        self.canvas.bind("<Configure>", self._on_canvas)
        for widget in (self, self.canvas, self.body):
            widget.bind("<MouseWheel>", self._on_wheel)

        self.empty = tk.Label(self.body,
                              text="还没有任务。把视频链接粘到左边，点「开始下载」。",
                              bg=self.pal["panel"], fg=self.pal["sub"],
                              font=("Microsoft YaHei UI", 10))
        self.empty.pack(pady=54)

    # ---- 滚动
    def _on_body(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, event):
        self.canvas.itemconfigure(self.win, width=event.width)

    def _on_wheel(self, event):
        try:
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        except Exception:
            pass

    def _show_empty(self, show):
        if show == self._empty_shown:
            return
        self._empty_shown = show
        if show:
            self.empty.pack(pady=54)
        else:
            self.empty.pack_forget()

    # ---- 增 / 改 / 删
    def add(self, task):
        tid = task["id"]
        if tid in self.cards:
            self.refresh(task)
            return
        cv = tk.Canvas(self.body, height=self.H, bg=self.pal["panel"],
                       highlightthickness=0, bd=0, takefocus=0)
        cv.pack(fill="x", padx=2, pady=(0, 8))
        self.cards[tid] = {"cv": cv, "photo": None, "pct": 0.0, "bar_color": None}
        cv.bind("<Button-1>", lambda e, t=tid: self._on_click(e, t))
        cv.bind("<Button-3>", lambda e, t=tid: self.app._task_menu(t, e))
        cv.bind("<Configure>", lambda e, t=tid: self._draw(t))
        cv.bind("<MouseWheel>", self._on_wheel)
        self._show_empty(False)
        self.refresh(task)
        if len(self.cards) == 1:
            self.select(tid)

    def _on_click(self, event, tid):
        cv = self.cards[tid]["cv"]
        if event.x >= cv.winfo_width() - 54:
            self.app._toggle_task(tid)
        else:
            self.select(tid)

    def refresh(self, task):
        tid = task.get("id")
        data = self.cards.get(tid)
        if not data:
            return
        self._sync_thumb(task)
        data["pct"] = max(0.0, min(100.0, float(task.get("pct") or 0.0)))
        pal = self.pal
        status = task.get("status") or ""
        data["bar_color"] = {ST_DONE: pal["ok"], ST_FAIL: pal["err"],
                             ST_STOP: pal["warn"], ST_DUP: pal["sub"]}.get(status, pal["accent"])
        self._draw(tid)

    def _draw(self, tid):
        data = self.cards.get(tid)
        task = self.app.tasks.get(tid)
        if not data or not task:
            return
        cv = data["cv"]
        pal = self.pal
        try:
            width = cv.winfo_width()
        except Exception:
            width = 0
        if width <= 1:
            width = 620
        h = self.H
        try:
            box = cv.cget("height")
            h = int(box)
        except Exception:
            pass
        cv.delete("all")
        chosen = (self.sel == tid)
        fill = pal["card_sel"] if chosen else pal["card"]
        edging = pal["accent"] if chosen else pal["border"]
        round_rect(cv, 1, 1, width - 1, h - 1, 14, fill=fill, outline=edging)

        tx, ty = 14, 16
        if data.get("photo"):
            cv.create_image(tx, ty, image=data["photo"], anchor="nw")
            r = 8
            for corner in ((tx, ty, tx + 2 * r, ty + 2 * r, 90),
                           (tx + self.TW - 2 * r, ty, tx + self.TW, ty + 2 * r, 0),
                           (tx, ty + self.TH - 2 * r, tx + 2 * r, ty + self.TH, 180),
                           (tx + self.TW - 2 * r, ty + self.TH - 2 * r,
                            tx + self.TW, ty + self.TH, 270)):
                cv.create_arc(*corner[:4], start=corner[4], extent=90,
                              fill=fill, outline="", style="pieslice")
        else:
            round_rect(cv, tx, ty, tx + self.TW, ty + self.TH, 8,
                       fill=pal["bar_bg"], outline="")
            cx, cy = tx + self.TW / 2.0, ty + self.TH / 2.0
            cv.create_polygon(cx - 6, cy - 11, cx + 6, cy - 11, cx + 6, cy + 1,
                              cx + 12, cy + 1, cx, cy + 13, cx - 12, cy + 1,
                              cx - 6, cy + 1, fill=pal["sub"], outline="")

        status = task.get("status") or ""
        left = tx + self.TW + 14
        right = width - 58
        title = short_text(task.get("title") or task.get("url") or "", 100)
        cv.create_text(left, 15, text=title, anchor="nw",
                       width=max(160, right - left - 6), fill=pal["text"],
                       font=("Microsoft YaHei UI", 10, "bold"))

        by = 60
        round_rect(cv, left, by, right, by + 6, 3, fill=pal["bar_bg"], outline="")
        span = max(0.0, right - left)
        filled = span * (data.get("pct") or 0.0) / 100.0
        if filled > 2:
            round_rect(cv, left, by, left + filled, by + 6, 3,
                       fill=data.get("bar_color") or pal["accent"], outline="")

        color = {ST_RUN: pal["accent"], ST_MERGE: pal["accent"],
                 ST_DONE: pal["ok"], ST_FAIL: pal["err"],
                 ST_STOP: pal["warn"]}.get(status, pal["sub"])
        cv.create_text(left, by + 15, text=self._left_text(task), anchor="nw",
                       fill=color, font=("Microsoft YaHei UI", 9))
        cv.create_text(right, by + 15, text=self._right_text(task), anchor="ne",
                       fill=pal["sub"], font=("Microsoft YaHei UI", 9))

        if status in (ST_RUN, ST_MERGE):
            glyph, gcolor = "‖", pal["accent"]
        elif status == ST_STOP:
            glyph, gcolor = "▶", pal["accent"]
        elif status == ST_FAIL:
            glyph, gcolor = "⟳", pal["warn"]
        else:
            glyph, gcolor = "", pal["sub"]
        if glyph:
            cv.create_text(width - 30, h / 2.0, text=glyph, fill=gcolor,
                           font=("Microsoft YaHei UI", 13))

    @staticmethod
    def _left_text(task):
        status = task.get("status") or ""
        dl, total = task.get("downloaded"), task.get("total")
        size = "%s / %s" % (fmt_size(dl or 0), fmt_size(total)) if total else \
               ("已下 %s" % fmt_size(dl) if dl else "")
        if status in (ST_RUN, ST_MERGE):
            return status + ((" · " + size) if size else "")
        if status == ST_DONE:
            name = task.get("filename") or ""
            return "已完成" + ((" · " + short_text(name, 34)) if name else "")
        if status == ST_DUP:
            return "重复跳过 · 文件已存在"
        if status == ST_STOP:
            return "已暂停" + ((" · " + size) if size else " · 可继续下载")
        if status == ST_FAIL:
            return "失败 · 点右侧 ⟳ 重新下载"
        return "排队中 · 等待下载"

    @staticmethod
    def _right_text(task):
        status = task.get("status") or ""
        if status in (ST_RUN, ST_MERGE):
            parts = [fmt_speed(task.get("speed"))]
            if task.get("eta"):
                parts.append("剩余 " + fmt_eta(task.get("eta")))
            seg, segs = task.get("seg") or 1, task.get("segs") or 1
            if segs and segs > 1:
                parts.append("第 %d/%d 段" % (min(seg, segs), segs))
            return " · ".join(parts)
        if status == ST_DONE:
            return "100%"
        return ""

    # ---- 缩略图
    def set_thumb(self, tid, path):
        data = self.cards.get(tid)
        if not data:
            return False
        try:
            img = tk.PhotoImage(file=path)
        except Exception:
            return False
        factor = max(1, int(round(max(img.width() / float(self.TW),
                                       img.height() / float(self.TH)))))
        if factor > 1:
            try:
                img = img.subsample(factor, factor)
            except Exception:
                pass
        data["photo"] = img
        self._draw(tid)
        return True

    def _sync_thumb(self, task):
        tid = task.get("id")
        data = self.cards.get(tid)
        if not data or data.get("photo"):
            return
        path = task.get("thumb") or ""
        if not path:
            vid = task.get("vid") or ""
            if vid:
                cand = os.path.join(THUMB_DIR, clean_name(vid, "") + ".png")
                if os.path.exists(cand):
                    path = cand
                    task["thumb"] = path
        if path:
            self.set_thumb(tid, path)

    def remove(self, tid):
        data = self.cards.pop(tid, None)
        self.photos.pop(tid, None)
        if data:
            try:
                data["cv"].destroy()
            except Exception:
                pass
        if self.sel == tid:
            self.sel = None
            rest = [t for t in self.app.order if t in self.cards]
            if rest:
                self.select(rest[0])
        self._show_empty(not self.cards)
        self._on_body()

    def clear(self):
        for tid in list(self.cards):
            self.remove(tid)
        self.sel = None

    def reorder(self, order):
        for tid in order:
            data = self.cards.get(tid)
            if data:
                data["cv"].pack_configure(fill="x", padx=2, pady=(0, 8))

    def select(self, tid):
        previous = self.sel
        self.sel = tid
        for t in (previous, tid):
            if t in self.cards:
                self._draw(t)

    def selected_tid(self):
        return self.sel

    def apply_theme(self, pal):
        self.pal = pal
        self.configure(bg=pal["panel"])
        self.canvas.configure(bg=pal["panel"])
        self.body.configure(bg=pal["panel"])
        self.empty.configure(bg=pal["panel"], fg=pal["sub"])
        for tid, data in self.cards.items():
            data["cv"].configure(bg=pal["panel"])
            self._draw(tid)


# ---------------------------------------------------------------- 设置窗口


class SettingsDialog(tk.Toplevel):

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("设置")
        self.transient(app)
        self.resizable(False, False)

        s = app.settings
        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)

        theme_box = ttk.LabelFrame(body, text=" 外观 ", padding=10)
        theme_box.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(theme_box, text="界面主题：").grid(row=0, column=0, sticky="w", pady=4)
        self.var_theme = tk.StringVar(value=self._theme_label(s.get("theme", "system")))
        ttk.Combobox(theme_box, textvariable=self.var_theme, state="readonly", width=18,
                     values=[lbl for lbl, _ in THEME_LABELS]).grid(row=0, column=1, sticky="w", padx=8)

        box = ttk.LabelFrame(body, text=" 下载性能 ", padding=10)
        box.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(box, text="同时下载任务数：").grid(row=0, column=0, sticky="w", pady=4)
        self.var_conc = tk.StringVar(value=str(s.get("concurrency", 1)))
        ttk.Combobox(box, textvariable=self.var_conc, state="readonly", width=8,
                     values=["1", "2", "3", "4", "5"]).grid(row=0, column=1, sticky="w", padx=8)

        ttk.Label(box, text="单任务分片线程：").grid(row=1, column=0, sticky="w", pady=4)
        self.var_frag = tk.StringVar(value=str(s.get("fragments", 4)))
        ttk.Combobox(box, textvariable=self.var_frag, state="readonly", width=8,
                     values=["1", "2", "4", "8", "16"]).grid(row=1, column=1, sticky="w", padx=8)

        box3 = ttk.LabelFrame(body, text=" 组件 ", padding=10)
        box3.grid(row=2, column=0, sticky="ew")
        box3.columnconfigure(0, weight=1)
        self.lbl_ver = ttk.Label(box3, text="yt-dlp：检测中…")
        self.lbl_ver.grid(row=0, column=0, sticky="w")
        ttk.Button(box3, text="立即检查", width=10,
                   command=lambda: self.app._start_update_check(force=True)).grid(row=0, column=1, sticky="e")
        self.lbl_ffver = ttk.Label(box3, text="ffmpeg：检测中…")
        self.lbl_ffver.grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Button(box3, text="立即检查", width=10,
                   command=lambda: self.app._start_ffmpeg_check()).grid(row=1, column=1, sticky="e", pady=(6, 0))
        self.lbl_self = ttk.Label(box3, text="软件版本：%s" % UI_VERSION)
        self.lbl_self.grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Button(box3, text="检查更新", width=10,
                   command=lambda: self.app._check_self_update(quiet=False)).grid(
            row=2, column=1, sticky="e", pady=(6, 0))

        btns = ttk.Frame(body)
        btns.grid(row=3, column=0, sticky="ew", pady=(14, 0))
        ttk.Button(btns, text="关于 Vdown", command=self.app._about).pack(side="left")
        ttk.Button(btns, text="取消", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="确定", command=self._ok).pack(side="right", padx=8)

        center_over(self, app)
        center_later(self, app)
        polish_window(self, app.pal["bg"], app._resolve_theme() == "dark")
        self.grab_set()

    def _probe_local_version(self):
        def work():
            ver = self.app.cached_ytdlp_version() or "未知"
            self.app.msgq.put(("dlg_ver", ver))
            fver = self.app.cached_ffmpeg_version() or "未知"
            self.app.msgq.put(("dlg_ffver", fver))
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _theme_label(mode):
        for label, key in THEME_LABELS:
            if key == mode:
                return label
        return THEME_LABELS[0][0]

    def _chosen_theme(self):
        text = self.var_theme.get()
        for label, key in THEME_LABELS:
            if label == text:
                return key
        return "system"

    def _ok(self):
        s = self.app.settings
        s["concurrency"] = int(self.var_conc.get())
        s["fragments"] = int(self.var_frag.get())
        s["theme"] = self._chosen_theme()
        save_settings(s)
        self.app._apply_theme()
        self.app._log("设置已保存：并发 %d，分片线程 %d，主题 %s" % (
            s["concurrency"], s["fragments"], self.var_theme.get()), "info")
        self.app._pump()
        self.destroy()


# ---------------------------------------------------------------- 主界面


class SelfUpdateDialog(tk.Toplevel):
    """软件自身更新窗口：强制更新带进度条、下载完成后自动替换并重启"""

    BAR_W = 404

    def __init__(self, app, latest, notes="", page_url="", light_url="",
                 light_sha="", force=False):
        super().__init__(app)
        self.app = app
        self.pal = app.pal
        self.latest = latest
        self.notes = notes or ""
        self.page_url = page_url or DOWNLOAD_PAGE
        self.light_url = light_url or ""
        self.light_sha = (light_sha or "").strip().lower()
        self.force = bool(force)
        self.pct = 0.0
        self.running = False
        self.finished = False

        self.title("Vdown 更新")
        self.transient(app)
        self.resizable(False, False)
        self.configure(bg=self.pal["bg"])
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        body = tk.Frame(self, bg=self.pal["bg"], padx=26, pady=22)
        body.pack(fill="both", expand=True)

        head = tk.Frame(body, bg=self.pal["bg"])
        head.pack(fill="x")
        logo = app._load_logo(54)
        if logo:
            pic = tk.Label(head, image=logo, bg=self.pal["bg"], bd=0)
            pic.image = logo
            pic.pack(side="left", padx=(0, 14))
        texts = tk.Frame(head, bg=self.pal["bg"])
        texts.pack(side="left", fill="x", expand=True)
        title = ("需要更新到 %s" % self.latest) if self.force else ("发现新版本 %s" % self.latest)
        tk.Label(texts, text=title, bg=self.pal["bg"], fg=self.pal["text"],
                 font=("Microsoft YaHei UI", 13, "bold"), anchor="w").pack(fill="x")
        sub = "当前版本 %s · %s" % (
            UI_VERSION, "强制更新，完成后自动重启" if self.force else "轻量更新，只替换主程序")
        tk.Label(texts, text=sub, bg=self.pal["bg"], fg=self.pal["sub"],
                 font=("Microsoft YaHei UI", 9), anchor="w").pack(fill="x", pady=(3, 0))

        if self.notes:
            tk.Label(body, text=short_text(self.notes, 300), bg=self.pal["bg"],
                     fg=self.pal["sub"], font=("Microsoft YaHei UI", 9), justify="left",
                     anchor="w", wraplength=430).pack(fill="x", pady=(14, 0))

        self.cv_bar = tk.Canvas(body, width=self.BAR_W, height=8, bg=self.pal["bg"],
                                highlightthickness=0, bd=0)
        self.cv_bar.pack(pady=(18, 8))
        self._draw_bar(0.0)

        self.lbl_state = tk.Label(body, text="准备就绪", bg=self.pal["bg"], fg=self.pal["sub"],
                                  font=("Microsoft YaHei UI", 9), anchor="w")
        self.lbl_state.pack(fill="x")

        row = tk.Frame(body, bg=self.pal["bg"])
        row.pack(fill="x", pady=(16, 0))
        self.btn_later = None
        if not self.force:
            self.btn_later = RoundButton(row, "稍后", self._on_close, pal=self.pal, height=32)
            self.btn_later.pack(side="right")
        label = "立即更新" if self.light_url else "打开下载页"
        self.btn_go = RoundButton(row, label, self._go, pal=self.pal, kind="accent", height=32)
        self.btn_go.pack(side="right", padx=(0, 10))

        center_over(self, app)
        center_later(self, app)
        polish_window(self, self.pal["bg"], app._resolve_theme() == "dark")
        self.grab_set()
        self.focus_force()

    # ---- 进度条
    def _draw_bar(self, pct):
        cv = self.cv_bar
        cv.delete("all")
        w, h = self.BAR_W, 8
        round_rect(cv, 0, 0, w, h, h / 2.0, fill=self.pal["bar_bg"], outline=self.pal["bar_bg"])
        pct = max(0.0, min(100.0, float(pct)))
        if pct > 0:
            fill_w = max(h, w * pct / 100.0)
            round_rect(cv, 0, 0, fill_w, h, h / 2.0,
                       fill=self.pal["accent"], outline=self.pal["accent"])
        self.pct = pct

    # ---- 交互
    def _go(self):
        if not self.light_url:
            self.app._open_url(self.page_url)
            if not self.force:
                self._on_close()
            return
        if self.running:
            return
        self.running = True
        self.btn_go.set_enabled(False)
        self.btn_go.set_text("下载中…")
        if self.btn_later is not None:
            self.btn_later.set_enabled(False)
        self.lbl_state.configure(text="正在连接更新服务器…", fg=self.pal["sub"])
        threading.Thread(target=self._download, daemon=True).start()

    def _download(self):
        tmp = os.path.join(SELF_STAGE, "vdown.py.new")
        try:
            mkdirs(SELF_STAGE)
            ctx = ssl._create_unverified_context()
            req = urllib.request.Request(self.light_url,
                                         headers={"User-Agent": "Vdown/%s" % UI_VERSION})
            with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                got = 0
                last = 0.0
                with open(tmp, "wb") as fp:
                    while True:
                        chunk = resp.read(32768)
                        if not chunk:
                            break
                        fp.write(chunk)
                        got += len(chunk)
                        now = time.time()
                        if now - last >= 0.15:
                            last = now
                            pct = (got * 100.0 / total) if total else min(99.0, got / 3000.0)
                            self.app.msgq.put(("self_update_dl", "progress", pct, got, total))
            if self.light_sha:
                digest = hashlib.sha256()
                with open(tmp, "rb") as fp:
                    for blk in iter(lambda: fp.read(65536), b""):
                        digest.update(blk)
                if digest.hexdigest().lower() != self.light_sha:
                    raise IOError("文件校验不一致，可能下载被篡改")
            self.app.msgq.put(("self_update_dl", "ok", tmp))
        except Exception as exc:                       # noqa: BLE001
            self.app.msgq.put(("self_update_dl", "fail", str(exc)))

    # ---- 主线程回调（由 app._handle_misc 转发）
    def on_progress(self, pct, got, total):
        if not self.winfo_exists():
            return
        self._draw_bar(pct)
        text = "下载中 %.0f%%" % pct
        if total:
            text += " · %s / %s" % (fmt_size(got), fmt_size(total))
        self.lbl_state.configure(text=text, fg=self.pal["sub"])

    def on_done(self, path):
        if not self.winfo_exists():
            return
        self._draw_bar(100.0)
        ok, err = self.app._install_self_update(path)
        if not ok:
            self.running = False
            self.btn_go.set_enabled(True)
            self.btn_go.set_text("重试")
            self.lbl_state.configure(text="替换失败：%s" % short_text(err, 60), fg=self.pal["err"])
            self.app._log("软件更新失败：%s" % err, "err")
            return
        self.finished = True
        self.lbl_state.configure(text="更新完成，正在重启 Vdown…", fg=self.pal["ok"])
        self.btn_go.set_text("已完成")
        self.btn_go.set_enabled(False)
        self.app._log("软件已更新到 %s，正在重启" % self.latest, "ok")
        self.after(900, self.app._restart_app)

    def on_fail(self, err):
        if not self.winfo_exists():
            return
        self.running = False
        self.btn_go.set_enabled(True)
        self.btn_go.set_text("重试")
        self.lbl_state.configure(text="下载失败：%s" % short_text(err, 60), fg=self.pal["err"])
        self.app._log("软件更新下载失败：%s" % err, "err")

    def _on_close(self):
        if self.running or self.finished:
            return
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()


class VdownApp(tk.Tk):

    def __init__(self):
        super().__init__()
        prepare_cache()
        self.title("Vdown · 视频下载器")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        win_w, win_h = min(1180, max(960, sw - 80)), min(770, max(640, sh - 90))
        self.geometry("%dx%d+%d+%d" % (win_w, win_h,
                                       max(0, (sw - win_w) // 2),
                                       max(0, (sh - win_h) // 2 - 20)))
        self.minsize(960, 620)

        self.msgq = queue.Queue()
        self.settings = load_settings()
        self.records = load_json(RECORDS_FILE, {})
        self.names = dict(self.settings.get("custom_names") or {})
        self._migrate_records()
        self.tasks = {}
        self.order = []
        self.runners = {}
        self.next_id = 1
        self.updating = False
        self.settings_dlg = None
        self.update_dlg = None
        self.dirty = False
        self.tray = None
        self.tray_queue = queue.Queue()
        self._closed = False
        self.log_visible = bool(self.settings.get("log_open", True))
        self.pal = PALETTES["dark"]
        self.round_buttons = []
        self._themed = []
        self._logo_ref = None
        self._ver_ytdlp = None
        self._ver_ffmpeg = None
        self._ver_lock = threading.Lock()
        self._probe_lock = threading.Semaphore(3)
        self.ver_cache = load_json(VERSIONS_FILE, {})
        if not isinstance(self.ver_cache, dict):
            self.ver_cache = {}

        self._setup_style()
        self._apply_pending_update()      # 先把上次下好的新版 yt-dlp 换进去
        self._build_ui()
        self._set_window_icon()
        polish_window(self, self.pal["bg"], self._resolve_theme() == "dark")
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(120, self._poll)
        self.after(3000, self._autosave_loop)

        self._log("欢迎使用 Vdown。粘贴链接后点“开始下载”，下载过程中可以继续加链接。", "info")
        self._restore_queue()
        self.after(300, self._start_verify_components)
        self.after(5000, self._check_self_update)

    # ---------- 样式 / 主题
    def _setup_style(self):
        try:
            for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
                tkfont.nametofont(name).configure(family="Microsoft YaHei UI", size=10)
        except Exception:
            pass
        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")       # 只有 clam 能自由改配色
        except Exception:
            pass
        self._apply_theme()

    def _resolve_theme(self):
        mode = self.settings.get("theme", "system")
        if mode in PALETTES:
            return mode
        return "dark" if system_is_dark() else "light"

    def _apply_theme(self):
        """按设置切换深色 / 浅色，整窗（含 ttk 与普通 tk 控件）一起换"""
        pal = PALETTES[self._resolve_theme()]
        self.pal = pal
        st = self.style
        try:
            self.configure(bg=pal["bg"])
        except Exception:
            pass
        st.configure(".", background=pal["bg"], foreground=pal["text"],
                     fieldbackground=pal["entry"], bordercolor=pal["border"],
                     lightcolor=pal["border"], darkcolor=pal["border"],
                     troughcolor=pal["bar_bg"], focuscolor=pal["accent"],
                     selectbackground=pal["accent"], selectforeground="#ffffff")
        st.configure("TFrame", background=pal["bg"])
        st.configure("Panel.TFrame", background=pal["panel"])
        st.configure("TLabel", background=pal["bg"], foreground=pal["text"])
        st.configure("Panel.TLabel", background=pal["panel"], foreground=pal["text"])
        st.configure("Hint.TLabel", background=pal["bg"], foreground=pal["sub"])
        st.configure("Detail.TLabel", background=pal["bg"], foreground=pal["sub"])
        st.configure("Title.TLabel", background=pal["bg"], foreground=pal["text"],
                     font=("Microsoft YaHei UI", 10, "bold"))
        st.configure("TLabelframe", background=pal["bg"], bordercolor=pal["border"],
                     lightcolor=pal["border"], darkcolor=pal["border"])
        st.configure("TLabelframe.Label", background=pal["bg"], foreground=pal["sub"])
        st.configure("TButton", background=pal["btn"], foreground=pal["text"],
                     bordercolor=pal["border"], lightcolor=pal["btn"],
                     darkcolor=pal["btn"], padding=(10, 4), relief="flat")
        st.map("TButton",
               background=[("pressed", pal["bar_bg"]), ("active", pal["btn_hover"]),
                           ("disabled", pal["btn"])],
               foreground=[("disabled", pal["sub"]), ("active", pal["text"])])
        st.configure("Start.TButton", font=("Microsoft YaHei UI", 10, "bold"),
                     background=pal["accent"], foreground="#ffffff",
                     lightcolor=pal["accent"], darkcolor=pal["accent"],
                     bordercolor=pal["accent"])
        st.map("Start.TButton",
               background=[("pressed", pal["accent"]), ("active", pal["accent"])],
               foreground=[("pressed", "#ffffff"), ("active", "#ffffff")])
        st.configure("TCheckbutton", background=pal["bg"], foreground=pal["text"],
                     indicatorbackground=pal["entry"], indicatorforeground=pal["accent"])
        st.map("TCheckbutton", background=[("active", pal["bg"])],
               indicatorbackground=[("selected", pal["accent"]), ("active", pal["entry"])])
        st.configure("TCombobox", background=pal["panel"], foreground=pal["text"],
                     fieldbackground=pal["panel"], arrowcolor=pal["sub"],
                     bordercolor=pal["border"], lightcolor=pal["panel"],
                     darkcolor=pal["panel"], padding=(8, 4))
        st.map("TCombobox",
               fieldbackground=[("readonly", pal["panel"]), ("disabled", pal["panel"])],
               foreground=[("readonly", pal["text"]), ("disabled", pal["sub"])],
               background=[("readonly", pal["panel"]), ("active", pal["btn_hover"])],
               arrowcolor=[("active", pal["accent"])])
        st.configure("TEntry", fieldbackground=pal["panel"], foreground=pal["text"],
                     insertcolor=pal["text"], bordercolor=pal["border"],
                     lightcolor=pal["border"], darkcolor=pal["border"], padding=(6, 4))
        st.map("TEntry",
               fieldbackground=[("readonly", pal["panel"]), ("disabled", pal["panel"])],
               foreground=[("readonly", pal["text"]), ("disabled", pal["sub"])])
        st.configure("TScrollbar", background=pal["panel"], troughcolor=pal["bg"],
                     bordercolor=pal["bg"], arrowcolor=pal["sub"], relief="flat")
        st.map("TScrollbar", background=[("active", pal["btn_hover"])])
        try:
            self.option_add("*TCombobox*Listbox.background", pal["entry"])
            self.option_add("*TCombobox*Listbox.foreground", pal["text"])
            self.option_add("*TCombobox*Listbox.selectBackground", pal["accent"])
            self.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        except Exception:
            pass
        for name in ("txt_url", "txt_log"):
            widget = getattr(self, name, None)
            if widget is None:
                continue
            try:
                widget.configure(bg=pal["entry"] if name == "txt_url" else pal["log_bg"],
                                 fg=pal["text"], insertbackground=pal["text"],
                                 highlightbackground=pal["border"],
                                 selectbackground=pal["accent"],
                                 selectforeground="#ffffff")
            except Exception:
                pass
        if hasattr(self, "txt_log"):
            for tag, key in (("info", "info"), ("ok", "ok"), ("err", "err"),
                             ("warn", "warn"), ("out", "sub")):
                try:
                    self.txt_log.tag_configure(tag, foreground=pal[key])
                except Exception:
                    pass
        if hasattr(self, "tasklist"):
            self.tasklist.apply_theme(pal)
        # 普通 tk 控件（面板、标签）逐个重刷底色 / 字色
        for widget, bg_role, fg_role in list(getattr(self, "_themed", [])):
            try:
                if not widget.winfo_exists():
                    continue
                opts = {}
                if bg_role:
                    opts["bg"] = pal[bg_role]
                if fg_role:
                    opts["fg"] = pal[fg_role]
                if widget.winfo_class() == "Frame" and widget.cget("highlightthickness") not in (0, "0"):
                    opts["highlightbackground"] = pal["border"]
                if opts:
                    widget.configure(**opts)
            except Exception:
                pass
        for button in list(getattr(self, "round_buttons", [])):
            try:
                if button.winfo_exists():
                    button.apply_theme(pal)
            except Exception:
                pass
        polish_window(self, pal["bg"], self._resolve_theme() == "dark")

    # ---------- 布局（左右两栏：左边操作，右边任务卡片）
    def _build_ui(self):
        pal = self.pal
        self._themed = []
        outer = self._tk(tk.Frame, self, "bg")
        outer.pack(fill="both", expand=True, padx=14, pady=12)
        outer.columnconfigure(0, weight=0, minsize=430)
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(0, weight=1)

        left = self._tk(tk.Frame, outer, "bg")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(5, weight=1)

        # ---- 1) 顶栏：logo + 名称 + 版本 + 设置
        head = self._tk(tk.Frame, left, "panel", highlightthickness=1,
                        highlightbackground=pal["border"], bd=0)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        hrow = self._tk(tk.Frame, head, "panel")
        hrow.pack(fill="x", padx=12, pady=9)
        self.logo_small = self._load_logo(30)
        if self.logo_small:
            logo_lbl = tk.Label(hrow, image=self.logo_small, bd=0, bg=pal["panel"])
            logo_lbl.pack(side="left")
            self._themed.append((logo_lbl, "panel", None))
        self._tk(tk.Label, hrow, "panel", "text", text="Vdown",
                 font=("Microsoft YaHei UI", 13, "bold")).pack(side="left", padx=(9, 6))
        self._tk(tk.Label, hrow, "panel", "sub", text="v" + UI_VERSION,
                 font=("Microsoft YaHei UI", 9)).pack(side="left", pady=(5, 0))
        self.btn_settings = RoundButton(hrow, "⚙  设置", self._open_settings,
                                        pal=pal, kind="soft", height=28)
        self.btn_settings.pack(side="right")
        self._reg_btn(self.btn_settings)

        # ---- 2) 下载链接（无标题，开始下载在最右）
        link = self._tk(tk.Frame, left, "panel", highlightthickness=1,
                        highlightbackground=pal["border"], bd=0)
        link.grid(row=1, column=0, sticky="nsew")
        link.columnconfigure(0, weight=1)
        link.rowconfigure(0, weight=1)

        self.txt_url = tk.Text(link, height=4, width=26, wrap="none", undo=True,
                               font=("Consolas", 10), relief="flat", bd=0,
                               padx=10, pady=8, bg=pal["entry"], fg=pal["text"],
                               insertbackground=pal["text"], highlightthickness=0,
                               selectbackground=pal["accent"], selectforeground="#ffffff")
        self.txt_url.grid(row=0, column=0, sticky="nsew", padx=(10, 0), pady=(10, 6))
        usb = ttk.Scrollbar(link, orient="vertical", command=self.txt_url.yview)
        usb.grid(row=0, column=1, sticky="ns", padx=(0, 8), pady=(10, 6))
        self.txt_url.configure(yscrollcommand=usb.set)

        lrow = self._tk(tk.Frame, link, "panel")
        lrow.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 10))
        self._btn(lrow, "从剪贴板粘贴", self._paste_clipboard).pack(side="left")
        self._btn(lrow, "清空", lambda: self.txt_url.delete("1.0", "end")).pack(side="left", padx=8)
        self.lbl_count = self._tk(tk.Label, lrow, "panel", "sub", text="0 个链接",
                                  font=("Microsoft YaHei UI", 9))
        self.lbl_count.pack(side="left", padx=(4, 0))
        self.btn_start = RoundButton(lrow, "▶  开始下载", self._start, pal=pal,
                                     kind="accent", height=32)
        self.btn_start.pack(side="right")
        self._reg_btn(self.btn_start)
        self.txt_url.bind("<KeyRelease>", lambda e: self._refresh_count())

        # ---- 3) 保存位置
        save = self._tk(tk.Frame, left, "panel", highlightthickness=1,
                        highlightbackground=pal["border"], bd=0)
        save.grid(row=2, column=0, sticky="nsew", pady=(10, 0))
        save.columnconfigure(1, weight=1)
        self._section(save, "保存位置")
        self._tk(tk.Label, save, "panel", "sub", text="保存方式",
                 font=("Microsoft YaHei UI", 9)).grid(row=1, column=0, sticky="w",
                                                      padx=(12, 0), pady=(6, 4))
        self.var_dir_mode = tk.StringVar()
        self.cmb_dir = ttk.Combobox(save, textvariable=self.var_dir_mode, state="readonly",
                                    width=20, values=["使用默认文件夹", "记住上次选择的文件夹"])
        self.cmb_dir.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(8, 12), pady=(6, 4))
        self.cmb_dir.bind("<<ComboboxSelected>>", lambda e: self._on_dir_mode())

        self._tk(tk.Label, save, "panel", "sub", text="保存到",
                 font=("Microsoft YaHei UI", 9)).grid(row=2, column=0, sticky="w",
                                                      padx=(12, 0), pady=4)
        self.var_path = tk.StringVar(value=DEFAULT_OUT_DIR)
        ttk.Entry(save, textvariable=self.var_path, state="readonly").grid(
            row=2, column=1, columnspan=2, sticky="ew", padx=(8, 12), pady=4)

        sbtn = self._tk(tk.Frame, save, "panel")
        sbtn.grid(row=3, column=0, columnspan=3, sticky="w", padx=12, pady=(6, 12))
        self._btn(sbtn, "选择文件夹", self._choose_dir).pack(side="left")
        self._btn(sbtn, "打开文件夹", self._open_outdir).pack(side="left", padx=8)

        # ---- 4) 下载设置（常用）
        opt = self._tk(tk.Frame, left, "panel", highlightthickness=1,
                       highlightbackground=pal["border"], bd=0)
        opt.grid(row=3, column=0, sticky="nsew", pady=(10, 0))
        opt.columnconfigure(1, weight=1)
        self._section(opt, "下载设置")
        self._tk(tk.Label, opt, "panel", "sub", text="画质 / 格式",
                 font=("Microsoft YaHei UI", 9)).grid(row=1, column=0, sticky="w",
                                                      padx=(12, 0), pady=(6, 6))
        self.var_quality = tk.StringVar(value=self.settings.get("quality"))
        self.cmb_quality = ttk.Combobox(opt, textvariable=self.var_quality, state="readonly",
                                        width=22, values=[q[0] for q in QUALITIES])
        self.cmb_quality.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(8, 12), pady=(6, 6))
        self.cmb_quality.bind("<<ComboboxSelected>>", lambda e: self._save_common())

        chk = self._tk(tk.Frame, opt, "panel")
        chk.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=(0, 10))
        self.var_subs = tk.BooleanVar(value=self.settings.get("subs", False))
        self.var_thumb = tk.BooleanVar(value=self.settings.get("thumb", False))
        self.var_playlist = tk.BooleanVar(value=self.settings.get("playlist", False))
        self.var_open = tk.BooleanVar(value=self.settings.get("open_after", False))
        for idx, (text, var) in enumerate((("内嵌字幕", self.var_subs), ("保存封面", self.var_thumb),
                                           ("整个播放列表", self.var_playlist),
                                           ("完成后打开文件夹", self.var_open))):
            ttk.Checkbutton(chk, text=text, variable=var,
                            command=self._save_common).grid(row=idx // 2, column=idx % 2,
                                                            sticky="w", padx=(0, 16), pady=2)

        # ---- 5) 运行日志：标题 + 右侧三角，点标题切换折叠；右端 清空 / 导出
        lhead = self._tk(tk.Frame, left, "bg")
        lhead.grid(row=4, column=0, sticky="ew", pady=(10, 4))
        self.lbl_log = self._tk(tk.Label, lhead, "bg", "text", text="运行日志 ▾",
                                font=("Microsoft YaHei UI", 10, "bold"), cursor="hand2")
        self.lbl_log.pack(side="left")
        self.lbl_log.bind("<Button-1>", lambda e: self._toggle_log())
        self.lnk_export = RoundButton(lhead, "导出", self._export_log, pal=pal,
                                      kind="text", height=22, padx=8,
                                      font=("Microsoft YaHei UI", 9))
        self.lnk_export.pack(side="right")
        self._reg_btn(self.lnk_export)
        self.lnk_clear_log = RoundButton(lhead, "清空", self._clear_log, pal=pal,
                                         kind="text", height=22, padx=8,
                                         font=("Microsoft YaHei UI", 9))
        self.lnk_clear_log.pack(side="right", padx=(0, 4))
        self._reg_btn(self.lnk_clear_log)

        self.log_box = self._tk(tk.Frame, left, "panel", highlightthickness=1,
                                highlightbackground=pal["border"], bd=0)
        self.log_box.grid(row=5, column=0, sticky="nsew")
        self.log_box.columnconfigure(0, weight=1)
        self.log_box.rowconfigure(0, weight=1)
        self.txt_log = tk.Text(self.log_box, height=6, width=30, wrap="word",
                               state="disabled", font=("Consolas", 9), relief="flat",
                               bd=0, padx=8, pady=6, bg=pal["log_bg"], fg=pal["text"],
                               highlightthickness=0, insertbackground=pal["text"])
        self.txt_log.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=6)
        lsb = ttk.Scrollbar(self.log_box, orient="vertical", command=self.txt_log.yview)
        lsb.grid(row=0, column=1, sticky="ns", padx=(0, 6), pady=6)
        self.txt_log.configure(yscrollcommand=lsb.set)
        for tag, color in (("info", "#1a5fb4"), ("ok", "#1a7f37"), ("err", "#c01c28"),
                           ("warn", "#b26a00"), ("out", "#666666")):
            self.txt_log.tag_configure(tag, foreground=color)
        if not self.log_visible:
            self.log_box.grid_remove()
            self.lbl_log.configure(text="运行日志 ▸")

        # ---- 6) 任务列表
        right = self._tk(tk.Frame, outer, "bg")
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        thead = self._tk(tk.Frame, right, "bg")
        thead.grid(row=0, column=0, sticky="ew")
        self.lbl_queue_hint = self._tk(tk.Label, thead, "bg", "sub", text="",
                                       font=("Microsoft YaHei UI", 9))
        self.lbl_queue_hint.pack(side="left")
        self.btn_all = RoundButton(thead, "‖  全部暂停", self._toggle_all, pal=pal,
                                   kind="soft", height=30)
        self.btn_all.pack(side="right")
        self._reg_btn(self.btn_all)
        self.btn_stop = self.btn_all

        card = self._tk(tk.Frame, right, "panel", highlightthickness=1,
                        highlightbackground=pal["border"], bd=0)
        card.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        card.columnconfigure(0, weight=1)
        card.rowconfigure(0, weight=1)

        self.tasklist = TaskCards(card, self)
        self.tasklist.grid(row=0, column=0, sticky="nsew", padx=1, pady=1)

        tbar = self._tk(tk.Frame, right, "bg")
        tbar.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self._btn(tbar, "暂停选中", self._stop_task).pack(side="left")
        self._btn(tbar, "移除选中", self._remove_task).pack(side="left", padx=8)
        self._btn(tbar, "清空已完成", self._clear_done).pack(side="right")
        self._btn(tbar, "全部清除", self._clear_all).pack(side="right", padx=8)

        self._sync_dir_widgets()

    # ---------- 界面小工具（统一登记，换主题时一起重画）
    def _tk(self, cls, parent, bg="bg", fg=None, **kw):
        kwargs = {"bg": self.pal[bg]}
        if fg:
            kwargs["fg"] = self.pal[fg]
        kwargs.update(kw)
        widget = cls(parent, **kwargs)
        self._themed.append((widget, bg, fg))
        return widget

    def _section(self, parent, text):
        lbl = self._tk(tk.Label, parent, "panel", "sub", text=text,
                       font=("Microsoft YaHei UI", 9, "bold"), anchor="w")
        lbl.grid(row=0, column=0, columnspan=3, sticky="ew", padx=12, pady=(10, 0))
        return lbl

    def _reg_btn(self, button):
        if not hasattr(self, "round_buttons"):
            self.round_buttons = []
        self.round_buttons.append(button)
        return button

    def _btn(self, parent, text, command, kind="soft", height=30):
        button = RoundButton(parent, text, command, pal=self.pal, kind=kind, height=height)
        self._reg_btn(button)
        return button

    def _load_logo(self, size):
        path = LOGO_PNG
        if not os.path.exists(path):
            return None
        try:
            img = tk.PhotoImage(file=path)
        except Exception:
            return None
        factor = max(1, int(round(max(img.width(), img.height()) / float(size))))
        if factor > 1:
            try:
                img = img.subsample(factor, factor)
            except Exception:
                pass
        self._logo_ref = img
        return img

    def _set_window_icon(self):
        """窗口 / 任务栏图标：优先用根目录 logo.png 与 logo.ico"""
        try:
            if os.path.exists(LOGO_PNG):
                self._icon_img = tk.PhotoImage(file=LOGO_PNG)
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass
        try:
            if os.path.exists(ICON_FILE):
                self.iconbitmap(default=ICON_FILE)
        except Exception:
            pass
    # ---------- 日志折叠 / 清空 / 导出
    def _toggle_log(self):
        self.log_visible = not self.log_visible
        if self.log_visible:
            self.log_box.grid()
            self.lbl_log.configure(text="运行日志 ▾")
        else:
            self.log_box.grid_remove()
            self.lbl_log.configure(text="运行日志 ▸")
        self.settings["log_open"] = self.log_visible
        save_settings(self.settings)

    def _clear_log(self):
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _export_log(self):
        text = self.txt_log.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("导出日志", "现在还没有日志内容。", parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self, title="导出运行日志", defaultextension=".txt",
            initialfile="vdown-log-%s.txt" % time.strftime("%Y%m%d-%H%M%S"),
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fp:
                fp.write(text + "\n")
            self._log("日志已导出：%s" % path, "ok")
        except Exception as exc:                       # noqa: BLE001
            messagebox.showerror("导出失败", str(exc), parent=self)

    # ---------- 全部暂停 / 全部开始（同一个按钮，按状态换文案）
    def _needs_resume(self):
        return any(t.get("status") in (ST_STOP, ST_FAIL) for t in self.tasks.values())

    def _toggle_all(self):
        if self._needs_resume():
            self._resume_all()
        else:
            self._stop_all()

    def _resume_all(self):
        targets = [tid for tid, t in self.tasks.items()
                   if t.get("status") in (ST_STOP, ST_FAIL)]
        if not targets:
            return
        for tid in targets:
            self._resume_task(tid)
        self._log("继续下载 %d 个任务（断点续传）" % len(targets), "info")
        self._update_overall()

    # ---------- 软件自身更新（清单拿不到就静默，不提示网络问题）
    def _check_self_update(self, quiet=True):
        threading.Thread(target=self._self_update_worker, args=(quiet,), daemon=True).start()

    def _self_update_worker(self, quiet=True):
        text = fetch_text(SELF_VERSION_URLS)
        info = None
        if text and text.lstrip().startswith("{"):
            try:
                info = json.loads(text)
            except Exception:
                info = None
        if not isinstance(info, dict) or not str(info.get("latest") or "").strip():
            if not quiet:
                self.msgq.put(("self_update_fail",))
            return
        latest = str(info.get("latest")).strip()
        try:
            newer = ver_key(latest) > ver_key(UI_VERSION)
        except Exception:
            newer = False
        # min_supported：低于这个版本就不能用，直接强制更新
        too_old = False
        min_ver = str(info.get("min_supported") or "").strip()
        if min_ver:
            try:
                too_old = ver_key(UI_VERSION) < ver_key(min_ver)
            except Exception:
                too_old = False
        force = bool(info.get("force_update") or info.get("must_update")) or too_old
        payload = (latest,
                   info.get("notes") or "",
                   info.get("download_url") or DOWNLOAD_PAGE,
                   info.get("light_url") or SELF_LIGHT_URL,
                   info.get("light_sha256") or "")
        if force and not newer:
            newer = True                       # 强制更新时即使号一样也走更新流程
        if newer:
            if not force and self.settings.get("self_update_asked") == latest:
                return                          # 非强制：同一个版本只打扰一次
            self.msgq.put((("self_update_force" if force else "self_update_new"),) + payload)
        elif not quiet:
            self.msgq.put(("self_update_latest", latest))

    def _show_update_dialog(self, latest, notes, page_url, light_url, light_sha, force):
        if self.update_dlg and self.update_dlg.winfo_exists():
            if force:
                self.update_dlg.lift()
            return
        self.update_dlg = SelfUpdateDialog(self, latest, notes, page_url,
                                           light_url, light_sha, force)

    def _install_self_update(self, new_path):
        """把下载好的新主程序覆盖到 app\\vdown.py（Python 不锁源码文件，可直接替换）"""
        target = os.path.abspath(__file__)
        try:
            with open(new_path, "rb") as fp:
                data = fp.read()
            if len(data) < 4096:
                return False, "更新包内容异常（%d 字节）" % len(data)
            import shutil
            shutil.copyfile(new_path, target)
            return True, ""
        except Exception as exc:                   # noqa: BLE001
            return False, str(exc)

    def _restart_app(self):
        try:
            script = os.path.abspath(__file__)
            flags = CREATE_NEW_GROUP if IS_WIN else 0
            subprocess.Popen([sys.executable, script], cwd=ROOT_DIR,
                             creationflags=flags, close_fds=True)
        except Exception as exc:                   # noqa: BLE001
            self._log("自动重启失败：%s，请手动重新打开" % exc, "warn")
            return
        self._quit_app()

    def _open_url(self, url):
        try:
            os.startfile(url)                      # noqa: S606
        except Exception as exc:                   # noqa: BLE001
            messagebox.showerror("无法打开链接", "%s\n\n%s" % (url, exc), parent=self)

    # ---------- 关于
    def _about(self):
        dlg = tk.Toplevel(self)
        dlg.title("关于 Vdown")
        dlg.transient(self)
        dlg.resizable(False, False)
        dlg.configure(bg=self.pal["bg"])
        body = tk.Frame(dlg, bg=self.pal["bg"], padx=30, pady=24)
        body.pack()
        logo = self._load_logo(76)
        if logo:
            pic = tk.Label(body, image=logo, bg=self.pal["bg"], bd=0)
            pic.image = logo
            pic.pack()
        tk.Label(body, text="Vdown", bg=self.pal["bg"], fg=self.pal["text"],
                 font=("Microsoft YaHei UI", 16, "bold")).pack(pady=(10, 2))
        tk.Label(body, text="版本 %s" % UI_VERSION, bg=self.pal["bg"], fg=self.pal["sub"],
                 font=("Microsoft YaHei UI", 10)).pack()
        tk.Label(body, text="基于 yt-dlp 的视频下载器", bg=self.pal["bg"],
                 fg=self.pal["sub"], font=("Microsoft YaHei UI", 9)).pack(pady=(6, 0))
        close = RoundButton(body, "关闭", dlg.destroy, pal=self.pal, kind="soft", height=30)
        close.pack(pady=(18, 0))
        center_over(dlg, self)
        center_later(dlg, self)
        polish_window(dlg, self.pal["bg"], self._resolve_theme() == "dark")
        dlg.grab_set()

    # ---------- 日志
    def _log(self, text, tag="out"):
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", text + "\n", tag)
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    # ---------- 链接框
    def _paste_clipboard(self):
        try:
            data = self.clipboard_get()
        except Exception:
            return
        data = "\n".join(l.strip() for l in data.splitlines() if l.strip())
        if not data:
            return
        if self.txt_url.get("1.0", "end").strip():
            self.txt_url.insert("end", "\n")
        self.txt_url.insert("end", data)
        self._refresh_count()

    def _read_urls(self):
        raw = self.txt_url.get("1.0", "end")
        return [l.strip() for l in raw.splitlines() if l.strip()]

    def _refresh_count(self):
        self.lbl_count.configure(text="%d 个链接" % len(self._read_urls()))

    # ---------- 保存位置
    def _sync_dir_widgets(self):
        mode = self.settings.get("dir_mode", "default")
        self.var_dir_mode.set("记住上次选择的文件夹" if mode == "last" else "使用默认文件夹")
        self.var_path.set(self.current_outdir())

    def _on_dir_mode(self):
        self.settings["dir_mode"] = "last" if self.var_dir_mode.get().startswith("记住") else "default"
        save_settings(self.settings)
        self._sync_dir_widgets()
        self._log("保存方式：%s → %s" % (self.var_dir_mode.get(), self.current_outdir()), "info")

    def _choose_dir(self):
        init = self.settings.get("last_dir") or DEFAULT_OUT_DIR
        if not os.path.isdir(init):
            init = ROOT_DIR
        path = filedialog.askdirectory(title="选择下载文件夹", initialdir=init, parent=self)
        if not path:
            return
        self.settings["last_dir"] = os.path.normpath(path)
        self.settings["dir_mode"] = "last"
        save_settings(self.settings)
        self._sync_dir_widgets()
        self._log("以后保存到：%s" % self.current_outdir(), "info")

    def current_outdir(self):
        if self.settings.get("dir_mode") == "last":
            path = self.settings.get("last_dir") or DEFAULT_OUT_DIR
        else:
            path = DEFAULT_OUT_DIR
        mkdirs(path)
        return path

    def _open_outdir(self):
        try:
            os.startfile(self.current_outdir())   # noqa: S606
        except Exception as exc:                  # noqa: BLE001
            messagebox.showerror("无法打开", str(exc), parent=self)

    def _save_common(self):
        s = self.settings
        s["quality"] = self.var_quality.get()
        s["subs"] = self.var_subs.get()
        s["thumb"] = self.var_thumb.get()
        s["playlist"] = self.var_playlist.get()
        s["open_after"] = self.var_open.get()
        s["skip_duplicate"] = True      # 重复不再下载是固定规则，不再给开关
        save_settings(s)

    def _open_settings(self):
        if self.settings_dlg and self.settings_dlg.winfo_exists():
            self.settings_dlg.lift()
            self.settings_dlg.focus_force()
            return
        self.settings_dlg = SettingsDialog(self)
        self.settings_dlg._probe_local_version()

    # ---------- 下载记录
    def _migrate_records(self):
        """旧记录按整条链接存（带一堆参数），这里统一改成按视频 ID 存，并修掉乱码标题"""
        changed = False
        fresh = {}
        for key, rec in self.records.items():
            new_key = url_key(key)
            if new_key != key:
                changed = True
            path = rec.get("path") or ""
            if path and os.path.exists(path):
                stem = os.path.splitext(os.path.basename(path))[0]
                stem = re.sub(r"\s*\[[^\]]+\]$", "", stem) or stem
                if stem and stem != (rec.get("title") or ""):
                    rec["title"] = stem
                    changed = True
            fresh[new_key] = rec
        self.records = fresh
        if changed:
            save_json(RECORDS_FILE, self.records)

    def _already_downloaded(self, url):
        """返回 (是否重复, 说明)。只有「记录里有 + 文件还在磁盘上」才算重复。"""
        key = url_key(url)
        rec = self.records.get(key)
        if not rec:
            return False, ""
        path = rec.get("path") or ""
        if path and os.path.exists(path):
            return True, "下载记录中已有，文件仍在：%s" % path
        # 文件被删了 / 记录里的路径失效 → 当作没下过，把残留记录和档案一起清掉
        self.records.pop(key, None)
        save_json(RECORDS_FILE, self.records)
        self._purge_archive(rec.get("id") or key)
        return False, "上次的记录文件已不存在，按新任务重新下载"

    def _record_success(self, task, path):
        self.records[url_key(task["url"])] = {
            "id": guess_id(path, task["url"]),
            "path": path,
            "title": task.get("title", ""),
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        save_json(RECORDS_FILE, self.records)

    def clear_records(self):
        count = len(self.records)
        for path in (RECORDS_FILE, ARCHIVE_FILE):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception as exc:               # noqa: BLE001
                self._log("删除 %s 失败：%s" % (path, exc), "err")
        self.records = {}
        self._log("✔ 下载记录已清空（%d 条），已下载的文件保留" % count, "ok")

    # ---------- 任务管理
    def _add_tasks(self, urls):
        added = 0
        for url in urls:
            if any(t["url"] == url and t["status"] not in (ST_DONE, ST_DUP)
                   for t in self.tasks.values()):
                self._log("该链接已经在队列里（下载中/排队/暂停），不重复添加", "warn")
                continue

            dup, why = self._already_downloaded(url)

            rec = self.records.get(url_key(url), {})
            tid = self.next_id
            self.next_id += 1
            task = {"id": tid, "url": url, "title": url[:60],
                    "status": ST_DUP if dup else ST_WAIT,
                    "pct": 100.0 if dup else 0.0,
                    "filename": os.path.basename(rec.get("path", "")) if dup else "",
                    "outname": self.names.get(url) or self.names.get(url_key(url), ""),
                    "path": rec.get("path", "") if dup else ""}
            task["vid"] = guess_id(task["path"], url)
            if task["outname"] and not task["filename"]:
                task["filename"] = task["outname"] + "（下载完自动改名）"
            self.tasks[tid] = task
            self.order.append(tid)
            self.tasklist.add(task)
            if not dup:
                self._start_probe(tid, url)
            if dup:
                self._log("#%d 重复跳过：%s" % (tid, why), "warn")
            else:
                if why:
                    self._log("#%d %s" % (tid, why), "info")
                added += 1
        return added

    def _update_row(self, tid):
        task = self.tasks.get(tid)
        if not task:
            return
        self.dirty = True
        self.tasklist.refresh(task)

    def _selected_tid(self):
        return self.tasklist.selected_tid()

    def _start(self):
        if self.updating:
            messagebox.showinfo("正在更新", "yt-dlp 正在更新，请稍后再开始下载。", parent=self)
            return
        urls = self._read_urls()
        if not urls:
            messagebox.showwarning("还没有链接", "请先粘贴至少一个视频链接。", parent=self)
            return
        if not os.path.exists(YTDLP_EXE):
            messagebox.showerror("缺少 yt-dlp", "未找到：\n%s" % YTDLP_EXE, parent=self)
            return
        self._save_common()
        mkdirs(self.current_outdir())
        added = self._add_tasks(urls)
        self.txt_url.delete("1.0", "end")
        self._refresh_count()
        self._log("加入队列 %d 个任务（并发 %d，分片 %d）" % (
            added, self.settings.get("concurrency", 1), self.settings.get("fragments", 4)), "info")
        self.btn_stop.set_enabled(True)
        self._update_overall()
        self._pump()

    def _pump(self):
        limit = max(1, int(self.settings.get("concurrency", 1) or 1))
        while len(self.runners) < limit:
            task = next((self.tasks[t] for t in self.order if self.tasks[t]["status"] == ST_WAIT), None)
            if task is None:
                break
            runner = TaskRunner(task, dict(self.settings), self.current_outdir(), self.msgq)
            self.runners[task["id"]] = runner
            task["status"] = ST_RUN
            self._update_row(task["id"])
            runner.start()
        self._reorder_rows()
        if not self.runners:
            self.btn_stop.set_enabled(False)

    def _stop_all(self):
        if not self.runners:
            return
        for runner in list(self.runners.values()):
            runner.cancel()
        for tid, task in self.tasks.items():
            if task["status"] == ST_WAIT:
                task["status"] = ST_STOP
                self._update_row(tid)
        self._log("正在暂停所有任务…", "warn")

    def _stop_task(self):
        tid = self._selected_tid()
        if tid is None:
            return
        task = self.tasks.get(tid)
        if not task:
            return
        if tid in self.runners:
            self.runners[tid].cancel()
            self._log("暂停任务 #%d" % tid, "warn")
        elif task["status"] == ST_WAIT:
            task["status"] = ST_STOP
            self._update_row(tid)

    def _toggle_task(self, tid):
        """卡片右侧的 ‖ / ▶ 按钮：暂停 ⇄ 继续"""
        task = self.tasks.get(tid)
        if not task:
            return
        status = task["status"]
        if status in PAUSED_STATES:
            if tid in self.runners:
                self.runners[tid].cancel()
                self._log("暂停任务：%s" % short_text(task.get("title", ""), 40), "warn")
        elif status == ST_STOP:
            self._resume_task(tid)
        elif status == ST_FAIL:
            self._restart_task(tid)

    def _remove_task(self):
        tid = self._selected_tid()
        if tid is None:
            return
        if tid in self.runners:
            self.runners[tid].cancel()
        self.runners.pop(tid, None)
        self.tasks.pop(tid, None)
        if tid in self.order:
            self.order.remove(tid)
        self.tasklist.remove(tid)
        self._pump()

    def _clear_done(self):
        """只清掉「已完成 / 重复跳过」的行，排队中、下载中、暂停、失败的一律不动"""
        removed = 0
        for tid in list(self.order):
            task = self.tasks.get(tid)
            if task and task["status"] in END_STATES:
                self.tasks.pop(tid, None)
                self.order.remove(tid)
                self.tasklist.remove(tid)
                removed += 1
        self._update_overall()
        self._save_queue()
        self._log("清空已完成：移除 %d 行（队列里还有 %d 个任务）" % (removed, len(self.order)), "info")

    def _clear_all(self):
        if not self.order and not self.records:
            return
        running = sum(1 for t in self.runners)
        tip = "确定清空整个下载任务列表吗？\n\n列表里共 %d 个任务" % len(self.order)
        if running:
            tip += "，其中 %d 个正在下载（会先暂停）" % running
        tip += ("。\n\n同时会清掉下载记录（%d 条），之后再添加相同链接会重新检查文件是否已存在。\n"
                "已下载到磁盘的文件不会被删除。" % len(self.records))
        if not messagebox.askyesno("全部清除", tip, parent=self):
            return
        for runner in list(self.runners.values()):
            runner.cancel()
        self.runners.clear()
        self.tasks.clear()
        self.order = []
        self.tasklist.clear()
        self.btn_stop.set_enabled(False)
        self._update_overall()
        self._save_queue()
        self.clear_records()
        self._log("已清空全部任务行和下载记录（磁盘上的文件保留）", "warn")

    # ---------- 重命名（任何状态都能改，名字写进配置）
    def _set_custom_name(self, task, name):
        """name 为空表示恢复用原标题。能立刻改文件就改，正在下载的等下载完自动落地。"""
        name = clean_name(name, "") if (name or "").strip() else ""
        task["outname"] = name
        key = url_key(task["url"])
        if name:
            self.names[key] = name
        else:
            self.names.pop(key, None)
        self.settings["custom_names"] = self.names
        save_settings(self.settings)

        path = task.get("path") or ""
        if path and os.path.exists(path):
            folder, fname = os.path.split(path)
            stem, ext = os.path.splitext(fname)
            want = name or clean_name(stem, "") or stem
            if want != stem:
                target = os.path.join(folder, want + ext)
                try:
                    if os.path.exists(target) and \
                            os.path.abspath(target) != os.path.abspath(path):
                        target = os.path.join(folder, "%s_%d%s" % (
                            want, int(time.time()) % 100000, ext))
                    os.replace(path, target)
                    task["path"] = path = target
                except Exception as exc:           # noqa: BLE001
                    messagebox.showerror("重命名失败",
                                         "文件被占用或没有权限：\n%s" % exc, parent=self)
                    return False
        if path and os.path.exists(path):
            task["filename"] = os.path.basename(path)
        else:
            task["filename"] = (name + "（下载完自动改名）") if name else ""
        self._update_row(task["id"])
        if path and os.path.exists(path) and task.get("status") == ST_DONE:
            self._record_success(task, path)
        return True

    def _rename_task(self):
        tid = self._selected_tid()
        if tid is None:
            messagebox.showinfo("提示", "请先在任务表里选中一行。", parent=self)
            return
        task = self.tasks.get(tid)
        if not task:
            return
        if task["status"] in PAUSED_STATES:
            messagebox.showinfo("正在下载，不能改名",
                                "文件正在下载中，不能改它的名字（会打乱正在写入的文件）。\n\n"
                                "等它下载完，或者先暂停，再右键改名。", parent=self)
            return

        cur = task.get("outname") or ""
        if not cur and task.get("path") and os.path.exists(task["path"]):
            cur = os.path.splitext(os.path.basename(task["path"]))[0]
        if not cur and not task.get("title", "").startswith("http"):
            cur = task.get("title") or ""

        new = ask_text(self, "重命名", "新的文件名（不含扩展名，留空＝用视频原标题）：", cur)
        if new is None:
            return

        if not self._set_custom_name(task, new):
            return
        self._log("#%d 文件名 → %s" % (tid, task["filename"] or "（视频原标题）"), "ok")

    # ---------- 右键菜单：继续下载 / 重新下载
    def _vid_of(self, task):
        vid = task.get("vid") or ""
        if not vid:
            vid = guess_id(task.get("path") or "",
                           task.get("url") or "")
            task["vid"] = vid
        return vid

    def _task_menu(self, tid, event):
        task = self.tasks.get(tid)
        if not task:
            return
        self.tasklist.select(tid)
        busy = task["status"] in PAUSED_STATES
        has_file = bool(task.get("path")) and os.path.exists(task["path"])

        m = tk.Menu(self, tearoff=0)
        m.add_command(label="重命名", command=self._rename_task)
        m.add_separator()
        m.add_command(label="继续下载", command=lambda: self._resume_task(tid),
                      state="disabled" if busy else "normal")
        m.add_command(label="优先下载", command=lambda: self._priority_task(tid),
                      state="normal" if task["status"] == ST_WAIT else "disabled")
        m.add_command(label="重新下载", command=lambda: self._restart_task(tid),
                      state="disabled" if busy else "normal")
        m.add_separator()
        m.add_command(label="打开文件所在位置",
                      command=lambda: self._open_task_file(tid),
                      state="normal" if has_file else "disabled")
        m.add_command(label="复制链接", command=lambda: self._copy_link(tid))
        m.add_separator()
        m.add_command(label="暂停", command=self._stop_task,
                      state="normal" if busy else "disabled")
        m.add_command(label="移除选中", command=self._remove_task)
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def _priority_task(self, tid):
        """把排队中的任务提到队首，下一个就开始下"""
        task = self.tasks.get(tid)
        if not task or task["status"] != ST_WAIT:
            return
        if tid in self.order:
            self.order.remove(tid)
        self.order.insert(0, tid)
        self._reorder_rows(force=True)
        self._update_row(tid)
        self._log("#%d 已设为优先下载，排在队首" % tid, "info")
        self.btn_stop.set_enabled(True)
        self._pump()

    def _reorder_rows(self, force=False):
        """下载中/合并中的任务始终置顶，其余保持原来的相对顺序"""
        if not self.order:
            return
        busy = [t for t in self.order
                if self.tasks.get(t) and self.tasks[t]["status"] in PAUSED_STATES]
        if not force and self.order[:len(busy)] == busy:
            return
        new_order = busy + [t for t in self.order if t not in busy]
        self.order = new_order
        self.tasklist.reorder(self.order)

    def _resume_task(self, tid):
        task = self.tasks.get(tid)
        if not task or tid in self.runners:
            return
        task["no_archive"] = True
        task["status"] = ST_WAIT
        task["pct"] = 0.0
        self._update_row(tid)
        self._log("#%d 继续下载：已下载的部分会接着传（断点续传）" % tid, "info")
        self.btn_stop.set_enabled(True)
        self._pump()

    def _restart_task(self, tid):
        task = self.tasks.get(tid)
        if not task or tid in self.runners:
            return
        if not messagebox.askyesno(
                "重新下载",
                "将从零重新下载 #%d：\n%s\n\n会删掉这个视频已下载的文件和未完成的 .part 文件。确定吗？"
                % (tid, short_text(task.get("title") or task["url"], 50)), parent=self):
            return
        vid = self._vid_of(task)
        removed = self._delete_task_files(task, vid)
        self._purge_archive(vid)
        self.records.pop(url_key(task["url"]), None)
        save_json(RECORDS_FILE, self.records)
        task["no_archive"] = True
        task["path"] = ""
        task["filename"] = ""
        task["status"] = ST_WAIT
        task["pct"] = 0.0
        self._update_row(tid)
        self._log("#%d 重新下载（清理旧文件 %d 个）" % (tid, removed), "warn")
        self.btn_stop.set_enabled(True)
        self._update_overall()
        self._pump()

    def _delete_task_files(self, task, vid):
        outdir = self.current_outdir()
        targets = set()
        path = task.get("path") or ""
        if path and os.path.exists(path):
            targets.add(path)
        outname = clean_name(task["outname"], "") if (task.get("outname") or "").strip() else ""
        try:
            for name in os.listdir(outdir):
                low = name.lower()
                hit = False
                if vid and ("[%s]" % vid.lower()) in low:
                    hit = True
                elif outname and (low == outname.lower() or
                                  low.startswith(outname.lower() + ".") or
                                  low.startswith(outname.lower() + "_")):
                    hit = True
                if hit:
                    targets.add(os.path.join(outdir, name))
        except Exception:
            pass
        removed = 0
        for item in targets:
            try:
                if os.path.isfile(item):
                    os.remove(item)
                    removed += 1
            except Exception:
                pass
        return removed

    def _purge_archive(self, vid):
        if not vid or not os.path.exists(ARCHIVE_FILE):
            return
        try:
            with open(ARCHIVE_FILE, "r", encoding="utf-8", errors="replace") as fp:
                lines = fp.readlines()
            keep = [line for line in lines if vid not in line]
            if len(keep) != len(lines):
                with open(ARCHIVE_FILE, "w", encoding="utf-8") as fp:
                    fp.writelines(keep)
        except Exception as exc:               # noqa: BLE001
            self._log("清理下载档案失败：%s" % exc, "warn")

    def _open_task_file(self, tid):
        task = self.tasks.get(tid)
        path = (task or {}).get("path") or ""
        if not path or not os.path.exists(path):
            return
        try:
            subprocess.Popen('explorer /select,"%s"' % os.path.normpath(path))
        except Exception as exc:               # noqa: BLE001
            self._log("打开位置失败：%s" % exc, "err")

    def _copy_link(self, tid):
        task = self.tasks.get(tid)
        if not task:
            return
        self.clipboard_clear()
        self.clipboard_append(task["url"])
        self._log("已复制链接：%s" % task["url"], "info")

    # ---------- 结束判定
    def _check_all_finished(self):
        if self.runners:
            return
        if any(self.tasks[t]["status"] in (ST_WAIT, ST_RUN, ST_MERGE) for t in self.order):
            return
        self.btn_stop.set_enabled(False)
        if not self.order:
            return
        done = sum(1 for t in self.order if self.tasks[t]["status"] == ST_DONE)
        dup = sum(1 for t in self.order if self.tasks[t]["status"] == ST_DUP)
        fail = sum(1 for t in self.order if self.tasks[t]["status"] in (ST_FAIL, ST_STOP))
        self._log("========== 队列结束：成功 %d，重复跳过 %d，失败/暂停 %d ==========" % (
            done, dup, fail), "ok" if fail == 0 else "warn")
        if self.settings.get("open_after"):
            self._open_outdir()

    # ---------- 轮询
    def _poll(self):
        if self._closed:
            return
        try:
            while True:
                self._handle(self.msgq.get_nowait())
        except queue.Empty:
            pass
        try:
            while True:
                cmd = self.tray_queue.get_nowait()
                if cmd == "show":
                    self._show_window()
                elif cmd == "quit":
                    self._quit_app()
                    return
        except queue.Empty:
            pass
        self.after(120, self._poll)

    def _handle(self, msg):
        kind = msg[0]

        if kind.startswith(("update_", "ff_", "verify_", "self_update_")) \
                or kind in ("dlg_ver", "dlg_ffver"):
            self._handle_misc(kind, msg)
            return

        tid = msg[1] if len(msg) > 1 else None
        task = self.tasks.get(tid) if isinstance(tid, int) else None

        if kind == "log":
            self._log(msg[2])
            return
        if kind == "state" and task:
            task["status"] = msg[2]
            self._update_row(tid)
            return
        if kind == "title" and task:
            task["title"] = msg[2] or task["title"]
            self._update_row(tid)
            return
        if kind == "probe" and task:
            info = msg[2] or {}
            if info.get("title"):
                task["title"] = info["title"]
            if info.get("vid"):
                task["vid"] = info["vid"]
            self._update_row(tid)
            if info.get("thumb_url"):
                self._start_thumb_fetch(tid, info["thumb_url"], info.get("vid") or task.get("vid"))
            return
        if kind == "thumb" and task:
            path = msg[2]
            if path and os.path.exists(path):
                task["thumb"] = path
                self.tasklist.set_thumb(tid, path)
            return
        if kind == "progress" and task:
            info = msg[2]
            task["pct"] = info["pct"]
            task["downloaded"] = info.get("downloaded")
            task["total"] = info.get("total")
            task["speed"] = info.get("speed")
            task["eta"] = info.get("eta")
            task["seg"] = info.get("seg")
            task["segs"] = info.get("segs")
            self._update_row(tid)
            self._update_overall()
            return
        if kind == "task_end" and task:
            ok, reason, path = msg[2], msg[3], msg[4]
            self.runners.pop(tid, None)
            if ok and path:
                task["path"] = path
                task["filename"] = os.path.basename(path)
            if ok:
                task["status"] = ST_DUP if "跳过" in reason else ST_DONE
                task["pct"] = 100.0
                if task["status"] == ST_DONE:
                    if path:
                        self._record_success(task, path)
                    self._log("#%d 完成：%s" % (tid, task["filename"] or "已保存"), "ok")
                else:
                    self._log("#%d 重复跳过：%s" % (tid, reason), "warn")
            else:
                task["status"] = ST_STOP if "暂停" in reason else ST_FAIL
                self._log("#%d %s：%s" % (tid, task["status"], reason), "err")
            self._update_row(tid)
            self._update_overall()
            self._pump()
            self._check_all_finished()
            return

    def _handle_misc(self, kind, msg):
        if kind == "self_update_dl":
            dlg = self.update_dlg
            if not (dlg and dlg.winfo_exists()):
                return
            act = msg[1]
            if act == "progress":
                dlg.on_progress(msg[2], msg[3], msg[4])
            elif act == "ok":
                dlg.on_done(msg[2])
            else:
                dlg.on_fail(msg[2])
            return
        if kind in ("self_update_new", "self_update_force"):
            latest, notes, page_url, light_url, light_sha = \
                msg[1], msg[2], msg[3], msg[4], msg[5]
            force = (kind == "self_update_force")
            self._log("发现软件新版本 %s（当前 %s）%s"
                      % (latest, UI_VERSION, "· 强制更新" if force else ""), "info")
            self.settings["self_update_asked"] = latest
            save_settings(self.settings)
            self._show_update_dialog(latest, notes, page_url, light_url, light_sha, force)
            return
        if kind == "self_update_latest":
            self._log("软件已是最新版本（%s）" % UI_VERSION, "ok")
            return
        if kind == "self_update_fail":
            self._log("软件更新检查：暂时连不上更新服务器，跳过", "warn")
            return
        if kind == "dlg_ver":
            if self.settings_dlg and self.settings_dlg.winfo_exists():
                self.settings_dlg.lbl_ver.configure(text="yt-dlp：%s" % msg[1])
            return
        if kind == "dlg_ffver":
            if self.settings_dlg and self.settings_dlg.winfo_exists():
                self.settings_dlg.lbl_ffver.configure(text="ffmpeg：%s" % msg[1])
            return
        if kind == "update_none":
            self._log("yt-dlp 已是最新版本（本地 %s / 远端 %s）" % (msg[1], msg[2]), "out")
            if getattr(self, "_update_force", False):
                self._update_force = False
                self._log("手动检查完成：已是最新", "ok")
        elif kind == "update_skip":
            self._log("更新检查：%s" % msg[1], "warn")
        elif kind == "update_log":
            self._log(msg[1], "out")
        elif kind == "update_staged":
            self.updating = False
            ver = msg[1]
            self._log("✔ 新版 yt-dlp %s 已下好，下次启动 Vdown 时自动替换生效" % ver, "ok")
            if self.settings_dlg and self.settings_dlg.winfo_exists():
                self.settings_dlg.lbl_ver.configure(
                    text="yt-dlp：%s（下次启动升级到 %s）" % (self.cached_ytdlp_version(), ver))
            if getattr(self, "_update_force", False):
                self._update_force = False
                messagebox.showinfo(
                    "yt-dlp",
                    "新版 %s 已下载完成。\n关掉 Vdown 再打开，就会用上新版。" % ver, parent=self)
        elif kind == "update_done":
            code, info = msg[1], msg[2]
            self.updating = False
            self._log("✘ yt-dlp 后台更新失败：%s" % info, "err")
            if getattr(self, "_update_force", False):
                self._update_force = False
                messagebox.showerror("更新失败",
                                     "没有更新成功：\n%s\n\n可稍后在设置里再点“立即检查”。"
                                     % info, parent=self)
        elif kind == "ff_none":
            self._log("ffmpeg 已是最新版本（本地 %s / 远端 %s）" % (msg[1], msg[2]), "ok")
        elif kind == "ff_skip":
            self._log("ffmpeg 更新检查：%s" % msg[1], "warn")
        elif kind == "ff_ask":
            local, latest = msg[1], msg[2]
            ask = bool(msg[3]) if len(msg) > 3 else False
            self._log("发现 ffmpeg 新版本：本地 %s → 最新 %s" % (local, latest), "warn")
            if not ask:
                self._log("可在“设置”里点 ffmpeg 的检查更新来升级。", "warn")
                return
            if messagebox.askyesno(
                    "发现 ffmpeg 新版本",
                    "当前版本：%s\n最新版本：%s\n\n是否立即更新 bin\\ffmpeg.exe？\n"
                    "压缩包约 120MB，更新时要等一会儿，期间不要关闭程序。"
                    % (local, latest), parent=self):
                self._start_ffmpeg_update(latest)
        elif kind == "ff_log":
            self._log(msg[1])
        elif kind == "ff_done":
            code, info = msg[1], msg[2]
            self.updating = False
            if code == 0:
                self._log("✔ ffmpeg 已更新到 %s" % info, "ok")
                messagebox.showinfo("更新完成", "ffmpeg 已更新到 %s。" % info, parent=self)
            else:
                self._log("✘ ffmpeg 更新失败：%s" % info, "err")
                messagebox.showerror("ffmpeg 更新失败",
                                     "没有更新成功：\n%s\n\n也可以手动下载 ffmpeg.exe 覆盖 bin 目录。"
                                     % info, parent=self)
        elif kind == "verify_log":
            text = msg[1]
            tag = "err" if text.startswith("✘") else ("ok" if text.startswith("✔") else "warn")
            self._log(text, tag)
        elif kind == "verify_done":
            code, info = msg[1], msg[2]
            if code == 0:
                self._log("✔ ffmpeg 已补齐：%s" % info, "ok")
            else:
                self._log("✘ ffmpeg 自动补齐失败：%s" % info, "err")
                messagebox.showerror(
                    "缺少 ffmpeg",
                    "bin\\ffmpeg.exe 缺失或损坏，自动下载没有成功：\n%s\n\n"
                    "B 站等双站流视频无法合并音视频，可以到“设置 → 组件”里重试。"
                    % info, parent=self)
        elif kind == "verify_end":
            if os.path.exists(YTDLP_EXE):
                self._start_update_check()      # 每次都静默检查一次，下好后下次启动替换
            # ffmpeg 不自动检查，只在设置里手动点“立即检查”

    # ---------- 封面 + 真实标题（加入队列时后台查一次）
    def _start_probe(self, tid, url):
        threading.Thread(target=self._probe_worker, args=(tid, url), daemon=True).start()

    def _probe_worker(self, tid, url):
        if not os.path.exists(YTDLP_EXE):
            return
        with self._probe_lock:              # 一次最多 3 个探测，别把带宽占满
            cmd = [YTDLP_EXE, "--dump-single-json", "--no-warnings", "--no-playlist",
                   "--socket-timeout", "15", "--retries", "1"]
            if os.path.exists(FFMPEG_EXE):
                cmd += ["--ffmpeg-location", FFMPEG_DIR]
            cmd.append(url)
            data = None
            try:
                out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     stdin=subprocess.DEVNULL, timeout=60,
                                     creationflags=CREATE_NO_WINDOW, cwd=ROOT_DIR)
                text = (out.stdout or b"").decode("utf-8", "replace").strip()
                if text.startswith("{"):
                    data = json.loads(text)
            except Exception:
                data = None
        if not data:
            return
        vid = data.get("id") or ""
        info = {"title": (data.get("title") or "").strip(), "vid": vid}
        thumb = data.get("thumbnail") or ""
        if not thumb:
            thumbs = data.get("thumbnails") or []
            if thumbs and isinstance(thumbs, list):
                thumb = thumbs[-1].get("url") or ""
        info["thumb_url"] = thumb
        self.msgq.put(("probe", tid, info))

    def _start_thumb_fetch(self, tid, thumb_url, vid):
        threading.Thread(target=self._thumb_worker,
                         args=(tid, thumb_url, vid or ""), daemon=True).start()

    def _thumb_worker(self, tid, url, vid):
        if not os.path.exists(FFMPEG_EXE):
            return
        if not url or url.rstrip("/").endswith("transparent.png"):
            return                      # 站点只给了占位透明图，直接留图标
        vid = clean_name(vid, "") or ("t%d" % tid)
        dest = os.path.join(THUMB_DIR, vid + ".png")
        if not os.path.exists(dest):
            mkdirs(THUMB_DIR)
            cmd = [FFMPEG_EXE, "-y", "-loglevel", "error"]
            try:
                parts = urllib.parse.urlsplit(url)
                if parts.scheme and parts.netloc:
                    cmd += ["-headers", "Referer: %s://%s/" % (parts.scheme, parts.netloc)]
            except Exception:
                pass
            cmd += ["-user_agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                    "-i", url,
                    "-vf", "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d"
                           % (TaskCards.TW, TaskCards.TH, TaskCards.TW, TaskCards.TH),
                    "-frames:v", "1", dest]
            try:
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               stdin=subprocess.DEVNULL, timeout=45,
                               creationflags=CREATE_NO_WINDOW)
            except Exception:
                pass
        if os.path.exists(dest) and os.path.getsize(dest) > 0:
            self.msgq.put(("thumb", tid, dest))
        else:
            try:
                if os.path.exists(dest):
                    os.remove(dest)
            except Exception:
                pass

    def _update_overall(self):
        total = len(self.order)
        running = sum(1 for t in self.order if self.tasks[t]["status"] in PAUSED_STATES)
        paused = sum(1 for t in self.order if self.tasks[t]["status"] == ST_STOP)
        wait = sum(1 for t in self.order if self.tasks[t]["status"] == ST_WAIT)
        if hasattr(self, "lbl_queue_hint"):
            if total:
                self.lbl_queue_hint.configure(
                    text="共 %d 个任务 · 进行中 %d · 排队 %d · 暂停 %d" % (total, running, wait, paused))
            else:
                self.lbl_queue_hint.configure(text="把链接贴到左边，点右下角“开始下载”")
        if hasattr(self, "btn_all"):
            try:
                if self._needs_resume():
                    self.btn_all.set_text("▶  全部开始")
                    self.btn_all.set_enabled(True)
                else:
                    self.btn_all.set_text("‖  全部暂停")
                    self.btn_all.set_enabled(bool(self.runners or wait))
            except Exception:
                pass
    # ---------- 更新 yt-dlp / ffmpeg
    def cached_ytdlp_version(self):
        return self._cached_version("ytdlp", VdownApp._local_version)

    def cached_ffmpeg_version(self):
        return self._cached_version("ffmpeg", VdownApp._local_ffmpeg_version)

    def _cached_version(self, key, probe):
        """本地版本号缓存：内存 -> 磁盘 -> 真正跑一次 exe（yt-dlp 启动要几秒）"""
        mem = "_ver_" + key
        if getattr(self, mem, None):
            return getattr(self, mem)
        saved = self.ver_cache.get(key)
        if saved:
            setattr(self, mem, saved)
            return saved
        with self._ver_lock:
            if getattr(self, mem, None):
                return getattr(self, mem)
            value = probe()
            if value:
                setattr(self, mem, value)
                self.ver_cache[key] = value
                try:
                    save_json(VERSIONS_FILE, self.ver_cache)
                except Exception:
                    pass
            return value

    def _apply_pending_update(self):
        """上次运行在后台下好的新版 yt-dlp，在本次启动时替换进去（重启后生效）"""
        if not os.path.exists(PENDING_YTDLP):
            return False
        try:
            if os.path.getsize(PENDING_YTDLP) < 5 * 1024 * 1024:
                raise RuntimeError("文件不完整")
            os.replace(PENDING_YTDLP, YTDLP_EXE)
        except Exception as exc:                       # noqa: BLE001
            self.msgq.put(("verify_log", "✘ 替换 yt-dlp 失败：%s" % exc))
            return False
        # 版本号作废，让后面的自检重新跑一次 --version
        self._ver_ytdlp = None
        self.ver_cache.pop("ytdlp", None)
        save_json(VERSIONS_FILE, self.ver_cache)
        self.msgq.put(("verify_log", "✔ 已换成上次后台下好的新版 yt-dlp"))
        return True

    def _start_update_check(self, force=False):
        """force=True 是设置里手动点检查；启动时的检查完全静默"""
        if self.updating:
            return
        if not os.path.exists(YTDLP_EXE):
            return
        self._update_force = bool(force)
        self._log("后台检查 yt-dlp 更新…", "info")
        threading.Thread(target=self._update_check_thread, args=(force,), daemon=True).start()

    def _update_check_thread(self, force=False):
        local = self.cached_ytdlp_version()
        if not local:
            self.msgq.put(("update_skip", "无法读取本地 yt-dlp 版本"))
            return
        latest = self._fetch_latest_version()
        if not latest:
            self.msgq.put(("update_skip", "连不上更新服务器（网络受限），已跳过检查"))
            return
        if ver_key(latest) > ver_key(local):
            self.msgq.put(("update_log", "发现新版本 %s（本地 %s），开始后台下载" % (latest, local)))
            self._start_ytdlp_update(latest)
        else:
            self.msgq.put(("update_none", local, latest))

    @staticmethod
    def _local_version():
        try:
            out = subprocess.run([YTDLP_EXE, "--version"],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 timeout=25, creationflags=CREATE_NO_WINDOW)
            text = (out.stdout or b"").decode("utf-8", "replace").strip()
            return text.splitlines()[0].strip() if text else None
        except Exception:
            return None

    @staticmethod
    def _fetch_latest_version():
        contexts = []
        try:
            contexts.append(ssl.create_default_context())
        except Exception:
            pass
        try:
            contexts.append(ssl._create_unverified_context())
        except Exception:
            pass
        for url in UPDATE_SOURCES:
            for ctx in contexts:
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "Vdown/%s" % APP_VERSION})
                    with urllib.request.urlopen(req, timeout=7, context=ctx) as resp:
                        data = resp.read(400000).decode("utf-8", "replace")
                except Exception:
                    continue
                version = None
                if data.lstrip().startswith("{"):
                    try:
                        version = json.loads(data).get("tag_name")
                    except Exception:
                        version = None
                if not version:
                    m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", data)
                    if m:
                        version = m.group(1)
                if version:
                    return version.strip()
        return None

    def _start_ytdlp_update(self, tag):
        if self.updating:
            return
        self.updating = True
        self._log("后台下载新版 yt-dlp（%s，约 23MB），下好后下次启动自动替换" % tag, "info")
        threading.Thread(target=self._update_worker, args=(tag,), daemon=True).start()

    def _update_worker(self, tag):
        mkdirs(STAGE_DIR)
        tmp = os.path.join(TEMP_DIR, "yt-dlp.new.exe")
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except Exception:
                pass
        got = False
        for tpl in UPDATE_MIRRORS:
            url = tpl.format(tag=tag)
            self.msgq.put(("update_log", "下载源：%s" % url))
            if self._download_package(url, tmp):
                got = True
                break
        if not got:
            self.msgq.put(("update_done", -1, "所有下载源都失败了，请检查网络后重试"))
            return
        version = self._probe_version(tmp)
        if not version:
            try:
                os.remove(tmp)
            except Exception:
                pass
            self.msgq.put(("update_done", -2, "下载到的文件不是有效的 yt-dlp.exe"))
            return
        try:
            if os.path.exists(PENDING_YTDLP):
                os.remove(PENDING_YTDLP)
            os.replace(tmp, PENDING_YTDLP)
        except Exception as exc:                       # noqa: BLE001
            self.msgq.put(("update_done", -3, "写入暂存目录失败：%s" % exc))
            return
        self.msgq.put(("update_staged", version))

    def _download_package(self, url, dest, min_size=5 * 1024 * 1024, kind="update_log",
                          what="yt-dlp.exe", timeout=600):
        deadline = time.time() + timeout
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Vdown/%s" % APP_VERSION})
            with urllib.request.urlopen(req, timeout=30) as resp:
                total = to_num(resp.headers.get("Content-Length")) or 0
                done = 0
                last = 0.0
                with open(dest, "wb") as fp:
                    while True:
                        if time.time() > deadline:
                            raise RuntimeError("下载超时")
                        chunk = resp.read(262144)
                        if not chunk:
                            break
                        fp.write(chunk)
                        done += len(chunk)
                        now = time.time()
                        if now - last > 1.0:
                            last = now
                            if total:
                                self.msgq.put((kind, "  %.1f%%  %s / %s" % (
                                    done * 100.0 / total, fmt_size(done), fmt_size(total))))
                            else:
                                self.msgq.put((kind, "  已下载 %s" % fmt_size(done)))
        except Exception as exc:                       # noqa: BLE001
            self.msgq.put((kind, "  失败：%s" % exc))
            try:
                os.remove(dest)
            except Exception:
                pass
            return False
        size = os.path.getsize(dest) if os.path.exists(dest) else 0
        if size < min_size:
            self.msgq.put((kind, "  文件只有 %s，不是完整的 %s" % (fmt_size(size), what)))
            try:
                os.remove(dest)
            except Exception:
                pass
            return False
        self.msgq.put((kind, "  下载完成 %s，正在校验…" % fmt_size(size)))
        return True

    @staticmethod
    def _probe_version(path):
        try:
            out = subprocess.run([path, "--version"],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 timeout=60, creationflags=CREATE_NO_WINDOW)
            text = (out.stdout or b"").decode("utf-8", "replace").strip()
            return text.splitlines()[0].strip() if text else None
        except Exception:
            return None

    # ---------- 更新 ffmpeg（合并音视频必需）
    @staticmethod
    def _local_ffmpeg_version():
        return VdownApp._probe_ffmpeg(FFMPEG_EXE)

    @staticmethod
    def _probe_ffmpeg(path):
        if not os.path.exists(path):
            return None
        try:
            out = subprocess.run([path, "-version"], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, timeout=25,
                                 creationflags=CREATE_NO_WINDOW)
            text = (out.stdout or b"").decode("utf-8", "replace").strip()
            if not text:
                return None
            m = re.search(r"version\s+([0-9][0-9A-Za-z._]*)", text)
            return m.group(1) if m else text.splitlines()[0][:40]
        except Exception:
            return None

    @staticmethod
    def _ssl_contexts():
        contexts = []
        try:
            contexts.append(ssl.create_default_context())
        except Exception:
            pass
        try:
            contexts.append(ssl._create_unverified_context())
        except Exception:
            pass
        return contexts

    @staticmethod
    def _fetch_latest_ffmpeg_version():
        for url in FFMPEG_VERSION_URLS:
            for ctx in VdownApp._ssl_contexts():
                try:
                    req = urllib.request.Request(
                        url, headers={"User-Agent": "Vdown/%s" % APP_VERSION})
                    with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
                        data = resp.read(200000).decode("utf-8", "replace").strip()
                except Exception:
                    continue
                if not data:
                    continue
                if data.lstrip().startswith("{"):
                    try:
                        tag = json.loads(data).get("tag_name")
                    except Exception:
                        tag = None
                    if tag:
                        return tag.strip()
                    continue
                m = re.search(r"\d+(?:\.\d+)+", data)
                if m:
                    return m.group(0)
        return None

    def _start_ffmpeg_check(self):
        if self.updating:
            messagebox.showinfo("正在更新", "另一个组件正在更新，请稍候。", parent=self)
            return
        self._log("正在后台检查 ffmpeg 是否有新版本…", "info")
        threading.Thread(target=self._ffmpeg_check_thread, args=(True,), daemon=True).start()

    def _ffmpeg_check_thread(self, ask=False):
        local = self.cached_ffmpeg_version()
        if not local:
            if ask:
                self.msgq.put(("ff_skip", "无法读取本地 ffmpeg 版本"))
            return
        latest = self._fetch_latest_ffmpeg_version()
        if not latest:
            if ask:
                self.msgq.put(("ff_skip", "连不上 ffmpeg 更新服务器（网络受限）"))
            return
        # 启动时的自动检查完全静默，只在“设置 → 组件”里主动点检查更新才提示
        if ver_key(latest) > ver_key(local):
            if ask:
                self.msgq.put(("ff_ask", local, latest, True))
        elif ask:
            self.msgq.put(("ff_none", local, latest))

    def _start_ffmpeg_update(self, ver):
        if self.updating:
            return
        self.updating = True
        self._log("开始更新 bin\\ffmpeg.exe 到 %s（约 120MB 压缩包，请勿关闭窗口）" % ver, "info")
        threading.Thread(target=self._ffmpeg_worker, args=(ver,), daemon=True).start()

    def _ffmpeg_worker(self, ver, prefix="ff"):
        log_kind, done_kind = prefix + "_log", prefix + "_done"
        try:
            os.makedirs(TEMP_DIR, exist_ok=True)
        except Exception:
            pass
        zip_path = os.path.join(TEMP_DIR, "ffmpeg_update.zip")
        for stale in (zip_path, os.path.join(TEMP_DIR, "ffmpeg.new.exe")):
            if os.path.exists(stale):
                try:
                    os.remove(stale)
                except Exception:
                    pass
        got = False
        for tpl in FFMPEG_ZIP_URLS:
            url = tpl.format(ver=ver)
            self.msgq.put((log_kind, "下载源：%s" % url))
            if self._download_package(url, zip_path, min_size=40 * 1024 * 1024,
                                      kind=log_kind, what="ffmpeg 压缩包", timeout=1800):
                got = True
                break
        if not got:
            self.msgq.put((done_kind, -1, "所有下载源都失败了，请检查网络后重试"))
            return
        new_exe = os.path.join(TEMP_DIR, "ffmpeg.new.exe")
        try:
            with zipfile.ZipFile(zip_path) as zf:
                member = None
                for name in zf.namelist():
                    low = name.lower()
                    if low.endswith("/bin/ffmpeg.exe") or low == "ffmpeg.exe":
                        member = name
                        break
                if not member:
                    self.msgq.put((done_kind, -2, "压缩包里没有找到 ffmpeg.exe"))
                    return
                self.msgq.put((log_kind, "正在解压 %s…" % member))
                with zf.open(member) as src, open(new_exe, "wb") as dst:
                    while True:
                        chunk = src.read(1048576)
                        if not chunk:
                            break
                        dst.write(chunk)
        except Exception as exc:                       # noqa: BLE001
            self.msgq.put((done_kind, -3, "解压失败：%s" % exc))
            return
        finally:
            try:
                os.remove(zip_path)
            except Exception:
                pass
        got_ver = self._probe_ffmpeg(new_exe)
        if not got_ver:
            try:
                os.remove(new_exe)
            except Exception:
                pass
            self.msgq.put((done_kind, -4, "解压出来的文件不是有效的 ffmpeg.exe"))
            return
        try:
            os.replace(new_exe, FFMPEG_EXE)
        except Exception as exc:                       # noqa: BLE001
            self.msgq.put((done_kind, -5, "替换失败：%s（可能正在合并视频，等本次下载结束后再试）" % exc))
            return
        self._ver_ffmpeg = got_ver
        self.ver_cache["ffmpeg"] = got_ver
        try:
            save_json(VERSIONS_FILE, self.ver_cache)
        except Exception:
            pass
        self.msgq.put((done_kind, 0, got_ver))

    # ---------- 启动自检：核心文件缺失 / 损坏就自动补齐
    def _start_verify_components(self):
        if self.updating:
            return
        threading.Thread(target=self._verify_worker, daemon=True).start()

    def _verify_worker(self):
        # 先把上次后台下好的新版 yt-dlp 换进去（重启后生效）
        self._apply_pending_update()
        # 再检查文件在不在、能不能用
        yt_ok = (os.path.exists(YTDLP_EXE) and os.path.getsize(YTDLP_EXE) > 5 * 1024 * 1024
                 and self.cached_ytdlp_version())
        if not yt_ok:
            self.msgq.put(("verify_log", "缺少可用的 bin\\yt-dlp.exe，正在自动下载…"))
            tmp = os.path.join(TEMP_DIR, "yt-dlp.new.exe")
            try:
                os.makedirs(TEMP_DIR, exist_ok=True)
            except Exception:
                pass
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except Exception:
                    pass
            got = False
            for url in LATEST_YTDLP_MIRRORS:
                self.msgq.put(("verify_log", "下载源：%s" % url))
                if self._download_package(url, tmp, min_size=5 * 1024 * 1024,
                                          kind="verify_log", what="yt-dlp.exe"):
                    got = True
                    break
            version = self._probe_version(tmp) if got else None
            if version:
                try:
                    os.replace(tmp, YTDLP_EXE)
                    self._ver_ytdlp = version
                    self.ver_cache["ytdlp"] = version
                    save_json(VERSIONS_FILE, self.ver_cache)
                    self.msgq.put(("verify_log", "✔ yt-dlp 已就绪：%s" % version))
                except Exception as exc:               # noqa: BLE001
                    self.msgq.put(("verify_log", "✘ 写入 bin\\yt-dlp.exe 失败：%s" % exc))
            else:
                self.msgq.put(("verify_log", "✘ yt-dlp 自动下载失败，下载功能不可用，请检查网络"))
        else:
            self.msgq.put(("verify_log", "yt-dlp 正常：%s" % self.cached_ytdlp_version()))

        ff_ok = (os.path.exists(FFMPEG_EXE) and os.path.getsize(FFMPEG_EXE) > 20 * 1024 * 1024
                 and self.cached_ffmpeg_version())
        if not ff_ok:
            self.msgq.put(("verify_log", "缺少可用的 bin\\ffmpeg.exe，正在自动下载（约 120MB）…"))
            latest = self._fetch_latest_ffmpeg_version() or ""
            self._ffmpeg_worker(latest, prefix="verify")
        else:
            self.msgq.put(("verify_log", "ffmpeg 正常：%s" % self.cached_ffmpeg_version()))
        self.msgq.put(("verify_end",))

    # ---------- 关闭 / 托盘 / 队列存档
    def _mark_dirty(self):
        self.dirty = True

    def _autosave_loop(self):
        if self._closed:
            return
        if self.dirty:
            self._save_queue()
        self.after(3000, self._autosave_loop)

    def _save_queue(self):
        data = []
        for tid in self.order:
            task = self.tasks.get(tid)
            if not task:
                continue
            status = task["status"]
            if status in PAUSED_STATES:
                status = ST_STOP
            data.append({
                "url": task["url"],
                "title": task.get("title", ""),
                "status": status,
                "pct": task.get("pct", 0.0),
                "filename": task.get("filename", ""),
                "outname": task.get("outname", ""),
                "path": task.get("path", ""),
                "vid": task.get("vid", ""),
                "thumb": task.get("thumb", ""),
            })
        try:
            save_json(QUEUE_FILE, data)
            self.dirty = False
        except Exception:
            pass

    def _restore_queue(self):
        data = load_json(QUEUE_FILE, [])
        if not isinstance(data, list):
            return
        restored = 0
        for item in data:
            url = (item or {}).get("url") or ""
            if not url:
                continue
            tid = self.next_id
            self.next_id += 1
            status = item.get("status") or ST_WAIT
            if status in PAUSED_STATES:
                status = ST_STOP
            task = {"id": tid, "url": url,
                    "title": item.get("title") or url[:60],
                    "status": status,
                    "pct": item.get("pct", 0.0) if status not in END_STATES else 100.0,
                    "filename": item.get("filename", ""),
                    "outname": item.get("outname", ""),
                    "path": item.get("path", ""),
                    "vid": item.get("vid", ""),
                    "thumb": item.get("thumb", ""),
                    "no_archive": status == ST_STOP}
            self.tasks[tid] = task
            self.order.append(tid)
            self.tasklist.add(task)
            restored += 1
        if restored:
            paused = sum(1 for t in self.tasks.values() if t["status"] == ST_STOP)
            self._log("已恢复上次的 %d 个任务（其中 %d 个是上次中断/下载中的，右键“继续下载”即可断点续传）"
                      % (restored, paused), "info")
            self._update_overall()
            self.dirty = True

    def _ensure_tray(self):
        if self.tray is not None:
            return self.tray
        try:
            self.tray = TrayIcon(self.tray_queue, ICON_FILE)
            self.tray.start()
        except Exception as exc:                   # noqa: BLE001
            self.tray = None
            self._log("托盘图标不可用：%s" % exc, "warn")
        return self.tray

    def _on_close(self):
        """点右上角关闭 = 收进托盘继续在后台跑"""
        self._save_queue()
        if self._ensure_tray() is not None:
            self.withdraw()
            self._log("已收进托盘：程序还在后台运行，右键任务栏小图标可以退出。", "info")
            return
        self._quit_app()

    def _show_window(self):
        try:
            self.deiconify()
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def _quit_app(self):
        self._closed = True
        if self.runners:
            for runner in list(self.runners.values()):
                runner.cancel()
            deadline = time.time() + 3
            while self.runners and time.time() < deadline:
                for tid, runner in list(self.runners.items()):
                    if not runner.is_alive():
                        self.runners.pop(tid, None)
                time.sleep(0.05)
        self._save_queue()
        self._save_common()
        save_json(RECORDS_FILE, self.records)
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        try:
            self.destroy()
        except Exception:
            pass


# ---------------------------------------------------------------- 入口


def main():
    VdownApp().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
