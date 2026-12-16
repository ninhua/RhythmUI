# -*- coding: utf-8 -*-
"""
把弹琴助手的曲库 songs.txt 转成 7 轨悬浮谱面 chart.json。
音符 1~7 直接对应 7 条轨道（A S D F J K L）。
用法：python make_chart7.py [歌名关键字]
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
SONGS = os.path.join(os.path.dirname(BASE), "songs.txt")
OUT = os.path.join(BASE, "chart.json")

# 每行：歌名 = 音符；节奏默认按八分音符（BPM 可调）
BPM = 108.0
LEAD_IN = 1800.0


def parse_songs(path):
    songs = []
    if not os.path.isfile(path):
        return songs
    with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            sep = None
            for s in ("＝", "=", "：", ":", "\t"):
                if s in line:
                    sep = s
                    break
            if sep is None:
                continue
            name, seq = line.split(sep, 1)
            notes = [c for c in seq if c in "12345670"]
            if notes:
                songs.append((name.strip().strip('"“”'), notes))
    return songs


def build(name, seq):
    step = 60000.0 / BPM / 2.0
    t = LEAD_IN
    out = []
    for ch in seq:
        if ch == "0":
            t += step
            continue
        out.append({"lane": int(ch) - 1, "time": round(t, 1)})
        t += step
    return {"title": name, "bpm": BPM, "lanes": 7, "notes": out}


def main():
    keyword = sys.argv[1] if len(sys.argv) > 1 else None
    songs = parse_songs(SONGS)
    if not songs:
        print("没读到曲库:", SONGS)
        return
    picked = [s for s in songs if not keyword or keyword in s[0]]
    if not picked:
        print("没有匹配的曲目")
        return
    name, seq = picked[0]
    chart = build(name, seq)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(chart, f, ensure_ascii=False, indent=1)
    print("写出 %s：%s，%d 个音符，BPM %g" % (OUT, name, len(chart["notes"]), BPM))


if __name__ == "__main__":
    main()
