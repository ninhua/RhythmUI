# -*- coding: utf-8 -*-
"""
转调工具：把真实简谱/音名转换成游戏里 7 个键能弹的数字
- 支持音名: C D E F G A B（可带 # / b，可带八度数字，如 C4 F#5）
- 支持简谱数字: 1 2 3 4 5 6 7（默认 C 大调），带 + / - 表示高低八度
- 自动挑最省升降号的调，把音都折进一个八度，再输出 1~7
"""
import os
import sys
import ctypes
import tkinter as tk
from tkinter import messagebox

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)   # 和弹琴助手一致：按真实 DPI 排版
except Exception:
    pass

# 打成 exe 后 __file__ 在临时解包目录里, 曲库要和 exe 放在一起
if getattr(sys, "frozen", False):
    BASE = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE = os.path.dirname(os.path.abspath(__file__))
SONGS_FILE = os.path.join(BASE, "songs.txt")

# ---------------- 高 DPI 适配（和弹琴助手同一套） ----------------
SCALE = 1.0


def dp(v):
    return int(round(v * SCALE))


def apply_ui_scale(root, design_w=720, design_h=700):
    """按屏幕 DPI 算缩放；屏幕太小/太挤时自动收一点，保证窗口放得下"""
    global SCALE
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
    except Exception:
        sw, sh = 1920, 1080
    s = None
    env = os.environ.get("PIANO_UI_SCALE", "").strip()
    if env:
        try:
            v = float(env)
            if 0.5 <= v <= 4.0:
                s = v
        except ValueError:
            s = None
    if s is None:
        try:
            s = root.winfo_fpixels("1i") / 96.0
        except Exception:
            s = 1.0
    s = min(s, max(1.0, (sw - 60.0) / design_w), max(1.0, (sh - 120.0) / design_h))
    SCALE = max(1.0, round(s, 3))
    try:
        root.tk.call("tk", "scaling", SCALE * 96.0 / 72.0)
    except Exception:
        pass
    return SCALE

# 音名 -> 半音
NAME2PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
NATURALS = [0, 2, 4, 5, 7, 9, 11]          # do re mi fa so la ti
DEGREE = {0: 1, 2: 2, 4: 3, 5: 4, 7: 5, 9: 6, 11: 7}
SOLFA = {1: "do", 2: "re", 3: "mi", 4: "fa", 5: "so", 6: "la", 7: "ti"}
KEY_NAME = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def token_to_pc(tok: str):
    """把一个记号转成半音值(0-11)；不认识返回 None；休止返回 'rest'"""
    t = tok.strip().upper()
    if not t:
        return None
    if t in ("0", "-", "休止", "R", "REST"):
        return "rest"
    # 纯数字简谱 1-7
    if t[0] in "1234567":
        deg = int(t[0])
        return NATURALS[deg - 1]
    # 音名
    letter = t[0]
    if letter in NAME2PC:
        pc = NAME2PC[letter]
        rest = t[1:]
        if rest.startswith("#") or rest.startswith("+"):
            pc = (pc + 1) % 12
        if rest.startswith("b"):
            pc = (pc - 1) % 12
        return pc
    return None


NOTE_RE = __import__("re").compile(r"[A-Ga-g][#b]?(?:\d)?")


def parse_sequence(text: str):
    """把整段文本拆成半音列表（'rest' 表示休止）；C5 / F#4 这种会整体识别"""
    pcs = []
    i = 0
    n = len(text)
    while i < n:
        m = NOTE_RE.match(text, i)
        if m:
            v = token_to_pc(m.group(0))
            if v is not None:
                pcs.append(v)
            i = m.end()
            continue
        ch = text[i]
        if ch == "0":
            pcs.append("rest")
        elif ch in "1234567":
            pcs.append(NATURALS[int(ch) - 1])
        i += 1
    return pcs


def nearest_degree(pc: int):
    """半音 -> 最近的简谱级数(1-7)"""
    best, bestd = None, 99
    for n in NATURALS:
        d = min((pc - n) % 12, (n - pc) % 12)
        if d < bestd or (d == bestd and n > best):
            best, bestd = n, d
    return DEGREE[best], bestd


def convert(pcs):
    """自动选调 + 折八度 + 就近取整；返回 (数字序列, 说明)"""
    if not pcs:
        return [], "没有识别到音符"
    real = [p for p in pcs if p != "rest"]
    if not real:
        return [], "全是休止"

    best = None
    for shift in range(12):
        acc = 0
        total_off = 0
        for p in real:
            q = (p - shift) % 12
            _, off = nearest_degree(q)
            total_off += off
            if off > 0:
                acc += 1
        score = (acc, total_off)
        if best is None or score < best[0]:
            best = (score, shift)
    (acc, off), shift = best

    out = []
    for p in pcs:
        if p == "rest":
            out.append("0")
        else:
            d, _ = nearest_degree((p - shift) % 12)
            out.append(str(d))
    msg = (f"原曲音数 {len(real)}，转调到 {KEY_NAME[shift]} 调；"
           f"升降号 {acc} 个已就近处理，音域自动折进一个八度")
    return out, msg


# ---------------- 外观（与弹琴助手同一套） ----------------
BG        = "#fff9e8"
CARD      = "#fffdf7"
HAIR      = "#e8d9b9"
TEXT      = "#543e2f"
TEXT2     = "#715640"
TEXT3     = "#82674b"
ACCENT    = "#236e63"
BTN_BG    = "#f0e4ca"
BTN_HOV   = "#f7d890"
FIELD_BG  = "#fffaf1"

F_UI   = ("微软雅黑", 9)
F_UI_B = ("微软雅黑", 10, "bold")
F_TTL  = ("微软雅黑", 12, "bold")
F_MONO = ("Consolas", 11)


def hairline_frame(parent, bg=CARD):
    return tk.Frame(parent, bg=bg, highlightthickness=1,
                    highlightbackground=HAIR, highlightcolor=HAIR)


def flat_button(parent, text, command, bg=BTN_BG, fg=TEXT2, hover=BTN_HOV,
                font=F_UI, padx=12, pady=5):
    b = tk.Button(parent, text=text, command=command, font=font,
                  bg=bg, fg=fg, activebackground=hover, activeforeground=fg,
                  relief="flat", bd=0, highlightthickness=0,
                  cursor="hand2", padx=padx, pady=pady)
    b.bind("<Enter>", lambda e: b.config(bg=hover))
    b.bind("<Leave>", lambda e: b.config(bg=bg))
    return b


class App:
    def __init__(self):
        self.root = tk.Toplevel() if tk._default_root else tk.Tk()
        self.root.title("转调工具 · 音名/简谱 → 游戏数字")
        apply_ui_scale(self.root, 720, 700)   # 高 DPI 下窗口跟着放大, 免得文字被裁
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{dp(720)}x{dp(540)}+{max(dp(20), (sw - dp(720)) // 2)}+{dp(80)}")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)

        box = tk.Frame(self.root, bg=BG)
        box.pack(fill="both", expand=True, padx=17, pady=15)

        head = tk.Frame(box, bg=BG)
        head.pack(fill="x")
        tk.Label(head, text="转调工具", font=F_TTL, bg=BG, fg=TEXT).pack(side="left")
        tk.Label(head, text="音名 / 简谱 → 游戏里能弹的 1~7", font=F_UI,
                 bg=BG, fg=TEXT3).pack(side="left", padx=(10, 0))

        # 输入区
        c1 = hairline_frame(box)
        c1.pack(fill="x", pady=(13, 0))
        i1 = tk.Frame(c1, bg=CARD)
        i1.pack(fill="both", expand=True, padx=13, pady=11)
        tk.Label(i1, text="粘贴曲子的音符", font=F_UI, bg=CARD, fg=TEXT2).pack(anchor="w")
        tk.Label(i1, text="音名 C D E… 或简谱 1 2 3…，可带 # b", font=F_UI,
                 bg=CARD, fg=TEXT3).pack(anchor="w", pady=(1, 0))
        self.src = tk.Text(i1, height=6, bg=FIELD_BG, fg=TEXT, insertbackground=TEXT,
                           relief="flat", bd=0, highlightthickness=1,
                           highlightbackground=HAIR, highlightcolor=ACCENT,
                           font=("Consolas", 12), wrap="char")
        self.src.pack(fill="x", pady=(8, 0))
        self.src.insert("1.0", "C D E G G A G    F F E D C")

        # 转换按钮
        row = tk.Frame(box, bg=BG)
        row.pack(fill="x", pady=(11, 0))
        flat_button(row, "转换", self.do_convert, bg=ACCENT,
                    fg="#fff9e8", hover="#35796b", font=F_UI_B).pack(side="left")

        # 输出区
        c2 = hairline_frame(box)
        c2.pack(fill="x", pady=(11, 0))
        i2 = tk.Frame(c2, bg=CARD)
        i2.pack(fill="both", expand=True, padx=13, pady=11)
        tk.Label(i2, text="游戏里能弹的数字", font=F_UI, bg=CARD, fg=TEXT2).pack(anchor="w")
        tk.Label(i2, text="1~7 = do~ti，0 = 空拍", font=F_UI,
                 bg=CARD, fg=TEXT3).pack(anchor="w", pady=(1, 0))
        self.out = tk.Text(i2, height=4, bg=FIELD_BG, fg=ACCENT, insertbackground=TEXT,
                           relief="flat", bd=0, highlightthickness=1,
                           highlightbackground=HAIR, highlightcolor=ACCENT,
                           font=("Consolas", 14), wrap="char")
        self.out.pack(fill="x", pady=(8, 0))

        self.info = tk.Label(box, text="", font=F_UI, bg=BG, fg=TEXT2,
                             wraplength=dp(660), justify="left")
        self.info.pack(anchor="w", pady=(9, 0))

        # 曲名 + 入库
        c3 = hairline_frame(box)
        c3.pack(fill="x", pady=(11, 0))
        i3 = tk.Frame(c3, bg=CARD)
        i3.pack(fill="both", expand=True, padx=13, pady=11)
        r3 = tk.Frame(i3, bg=CARD)
        r3.pack(fill="x")
        tk.Label(r3, text="存成曲名", font=F_UI, bg=CARD, fg=TEXT2).pack(side="left")
        self.name = tk.Entry(r3, bg=FIELD_BG, fg=TEXT, insertbackground=TEXT,
                             relief="flat", bd=0, highlightthickness=1,
                             highlightbackground=HAIR, highlightcolor=ACCENT,
                             font=F_UI_B, width=22)
        self.name.pack(side="left", padx=(9, 8))
        flat_button(r3, "加入曲库", self.save_song).pack(side="left")

        tk.Label(box, bg=BG, fg=TEXT3, font=F_UI, justify="left",
                 anchor="w",
                 text=("说明：游戏只有 do~ti 七个音、没有升降号。\r\n"
                       "工具会自动挑一个最省升降号的调，把高/低八度折回同一个键，\r\n"
                       "把 #/b 就近取整到相邻自然音。旋律走向保留，音高会被简化。"
                       )).pack(fill="x", pady=(11, 0))

        # 高度按实际内容算, 免得底部内容被裁掉; 同时保证不会跑到屏幕下面
        self.root.update_idletasks()
        need = max(dp(540), self.root.winfo_reqheight())
        y = max(dp(20), min(dp(80), sh - need - dp(60)))
        x = max(dp(20), (sw - dp(720)) // 2)
        self.root.geometry(f"{dp(720)}x{need}+{x}+{y}")

    def do_convert(self):
        pcs = parse_sequence(self.src.get("1.0", "end"))
        nums, msg = convert(pcs)
        self.out.delete("1.0", "end")
        if nums:
            self.out.insert("1.0", " ".join(nums))
        self.info.config(text=msg)

    def save_song(self):
        nums = self.out.get("1.0", "end").split()
        name = self.name.get().strip()
        if not nums:
            messagebox.showwarning("提示", "先点转换")
            return
        if not name:
            messagebox.showwarning("提示", "先起个曲名")
            return
        line = f"{name} = {' '.join(nums)}\n"
        header = ""
        if not os.path.isfile(SONGS_FILE):
            header = "# 星布谷地 弹琴曲库\n"
        try:
            with open(SONGS_FILE, "a", encoding="utf-8") as f:
                if header:
                    f.write(header)
                f.write(line)
        except Exception as e:
            messagebox.showerror("存不进去",
                                 f"写 songs.txt 失败：{e}\n\n"
                                 "把工具放在桌面或文档里再试，别放在 Program Files 下面。")
            return
        self.info.config(text=f"已加入曲库：{name}（{len(nums)} 个音），回弹琴助手按 F6 就能看到")

    def run(self):
        self.root.mainloop()


def _show_fatal(exc_text: str):
    try:
        with open(os.path.join(BASE, "错误日志.log"), "a", encoding="utf-8") as f:
            f.write(exc_text + "\n")
    except Exception:
        pass
    try:
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror("转调工具 启动失败",
                             "程序没能启动，把窗口里这段发给我就能定位：\n\n" + exc_text[-1200:])
        r.destroy()
    except Exception:
        pass


if __name__ == "__main__":
    try:
        App().run()
    except Exception:
        import traceback
        _show_fatal(traceback.format_exc())
