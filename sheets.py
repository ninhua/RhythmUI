# -*- coding: utf-8 -*-
"""
记事本乐谱解析器
--------------------------------------------------
一个 .txt 就是一首歌，放进「乐谱」文件夹即可被悬浮音游读取。

支持写法：
    # 井号开头是注释
    BPM=120          # 按八分音符算间隔（间隔 = 60000 / BPM / 2）
    间隔=300         # 直接指定每一步的毫秒数（优先于 BPM）
    1122334455       # 音符 1~7；0 = 空拍
    [500]1122        # 方括号临时改间隔，作用于后面的音符
    1 2 3 / 1-2-3    # 空格、逗号、横线都会被忽略

返回结构：
    {"name": 歌名, "steps": [(lane 或 None, 间隔毫秒), ...],
     "interval": 默认间隔, "path": 文件路径}
lane：0~6 对应 1~7 音；None 表示空拍。
"""
import os
import re

DEFAULT_INTERVAL = 260.0
DIGITS = "1234567"


def _strip_noise(line):
    line = line.split("#", 1)[0]
    line = line.split("//", 1)[0]
    return line.strip()


def parse_sheet(path):
    name = os.path.splitext(os.path.basename(path))[0]
    interval = DEFAULT_INTERVAL
    steps = []
    with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
        for raw in f:
            line = _strip_noise(raw)
            if not line:
                continue
            m = re.match(r"^(bpm|BPM)\s*[=:：]\s*([0-9.]+)$", line)
            if m:
                bpm = float(m.group(2))
                if bpm > 0:
                    interval = 60000.0 / bpm / 2.0
                continue
            m = re.match(r"^(间隔|interval)\s*[=:：]\s*([0-9.]+)$", line, re.IGNORECASE)
            if m:
                interval = float(m.group(2))
                continue
            # 逐字符扫描，支持 [500] 临时改间隔
            i = 0
            n = len(line)
            while i < n:
                ch = line[i]
                if ch == "[":
                    j = line.find("]", i + 1)
                    if j > i:
                        try:
                            interval = float(line[i + 1:j])
                        except ValueError:
                            pass
                        i = j + 1
                        continue
                    i += 1
                    continue
                if ch in DIGITS:
                    steps.append((int(ch) - 1, interval))
                elif ch == "0":
                    steps.append((None, interval))
                i += 1
    if not steps:
        return None
    # 统一 default interval 取第一次出现的间隔
    first_interval = steps[0][1] if steps else interval
    return {"name": name, "steps": steps, "interval": first_interval, "path": path}


def steps_to_notes(sheet, interval=None, lead_in_ms=2000.0):
    """把 steps 转成 notes；interval 覆盖时按比例缩放每一步。"""
    base = sheet.get("interval") or DEFAULT_INTERVAL
    scale = 1.0 if not interval else (float(interval) / base)
    t = float(lead_in_ms)
    notes = []
    for lane, dt in sheet["steps"]:
        if lane is not None:
            notes.append({"lane": lane, "t": round(t, 1)})
        t += dt * scale
    return notes


def steps_to_notes_custom(steps, lead_in_ms=2000.0):
    """按每个键自己的间隔生成 notes。steps: [(lane 或 None, 毫秒), ...]"""
    t = float(lead_in_ms)
    notes = []
    for lane, dt in steps:
        if lane is not None:
            notes.append({"lane": lane, "t": round(t, 1)})
        t += float(dt)
    return notes


def gaps_to_notes(lanes, gaps, lead_in_ms=2000.0):
    """lanes: 每个音的轨道；gaps: 相邻两个键之间的毫秒间隔。"""
    t = float(lead_in_ms)
    notes = []
    for i, lane in enumerate(lanes):
        notes.append({"lane": int(lane), "t": round(t, 1)})
        if i < len(gaps):
            t += float(gaps[i])
    return notes


def load_folder(folder):
    sheets = []
    if not os.path.isdir(folder):
        return sheets
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith((".txt", ".sheet", ".谱")):
            continue
        path = os.path.join(folder, name)
        try:
            sheet = parse_sheet(path)
        except Exception:
            sheet = None
        if sheet:
            sheets.append(sheet)
    return sheets
