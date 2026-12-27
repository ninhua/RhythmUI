"""布谷小调公开目录、单曲下载与本地导入。"""
import json
import os
from pathlib import Path
import queue
import re
import sys
from tempfile import NamedTemporaryFile
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

SITE = "https://bugu-tunes.yixiaojiu.top/"
PUBLIC_ID = re.compile(r"[a-z0-9]{8}")
USER_AGENT = "RhythmUI/1.0 (Bugu Tunes catalog)"
CATALOG_FEEDS = ("client/v3/songs.json", "api/v3/songs")
CATALOG_CACHE = Path(__file__).resolve().with_name("bugu-catalog-v3.json")
CATALOG_LIMIT = 12_000_000


def catalog_rows(songs):
    rows = {}
    for song in songs:
        if not isinstance(song, dict):
            continue
        song_id = song.get("id")
        title = song.get("title")
        if not isinstance(song_id, str) or not PUBLIC_ID.fullmatch(song_id):
            continue
        if not isinstance(title, str) or not title.strip():
            continue
        if song.get("instrument", "recorder") != "recorder":
            rows.pop(song_id, None)
            continue
        row = {"id": song_id, "title": title}
        for key in ("subtitle", "author", "author_url"):
            if isinstance(song.get(key), str):
                row[key] = song[key]
        for key in ("difficulty", "bpm"):
            if type(song.get(key)) is int:
                row[key] = song[key]
        if isinstance(song.get("tags"), list):
            row["tags"] = [tag for tag in song["tags"] if isinstance(tag, str)]
        rows[song_id] = row
    return list(rows.values())


def catalog_songs(raw):
    if len(raw) > CATALOG_LIMIT:
        raise ValueError("目录文件过大")
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("songs"), list):
        raise ValueError("目录缺少 songs 列表")
    return data["songs"]


def catalog():
    songs = []
    for feed in CATALOG_FEEDS:
        request = Request(SITE + feed, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urlopen(request, timeout=12) as response:
            songs.extend(catalog_songs(response.read(CATALOG_LIMIT + 1)))
    return catalog_rows(songs)


def load_catalog_cache():
    try:
        with CATALOG_CACHE.open("rb") as stream:
            return catalog_rows(catalog_songs(stream.read(CATALOG_LIMIT + 1)))
    except FileNotFoundError:
        return None


def save_catalog_cache(rows):
    raw = json.dumps({"songs": rows}, ensure_ascii=False).encode("utf-8")
    write_atomic(CATALOG_CACHE, raw)


class SongUnavailable(ValueError):
    pass


def download_song(song_id):
    if not isinstance(song_id, str) or not PUBLIC_ID.fullmatch(song_id):
        raise ValueError("布谷小调曲谱 ID 应为 8 位小写字母或数字")
    request = Request(SITE + "api/v3/songs/" + song_id,
                      headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urlopen(request, timeout=12) as response:
            limit = 2_000_000
            raw = response.read(limit + 1)
    except HTTPError as exc:
        if exc.code == 404:
            raise SongUnavailable("这首曲谱已下架或不可用。") from exc
        raise ValueError(f"布谷小调返回 HTTP {exc.code}，请稍后重试。") from exc
    except (URLError, OSError) as exc:
        raise ValueError("无法连接布谷小调，请检查网络后重试。") from exc
    if len(raw) > limit:
        raise ValueError("曲谱文件过大。")
    try:
        song = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("网站返回的曲谱 JSON 无法读取。") from exc
    if (not isinstance(song, dict) or song.get("id") != song_id
            or song.get("instrument", "recorder") != "recorder"
            or not isinstance(song.get("title"), str) or not song["title"].strip()
            or type(song.get("bpm")) is not int or song["bpm"] < 1
            or not isinstance(song.get("sheet"), str) or not song["sheet"].strip()):
        raise ValueError("网站未返回所选曲目的竖笛谱。")
    return song, raw


def download_filename(song):
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", song["title"])[:60].strip(" .")
    return f"{title or '布谷小调'} [{song['id']}].json"


def write_atomic(path, raw):
    path = Path(path)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(raw)
            stream.close()
            pending.replace(path)
        finally:
            stream.close()
            pending.unlink(missing_ok=True)


def author_homepage(row):
    url = row.get("author_url")
    if not isinstance(url, str) or not row.get("author"):
        return None
    try:
        parsed = urlsplit(url)
        if parsed.scheme in ("https", "http") and parsed.hostname:
            return url
    except ValueError:
        pass
    return None


def convert(raw, choose=None):
    song = json.loads(raw.lstrip('\ufeff'))
    if isinstance(song, dict) and isinstance(song.get("songs"), list):
        songs = [s for s in song["songs"] if isinstance(s, dict)
                 and s.get("instrument", "recorder") == "recorder" and s.get("sheet")]
        if not songs:
            raise ValueError("合集中没有竖笛单曲")
        if len(songs) == 1:
            song = songs[0]
        elif choose:
            song = choose(songs)
            if song is None:
                return None
        else:
            raise ValueError("请选择一首竖笛谱")
    if isinstance(song, dict) and isinstance(song.get("song"), dict):
        song = song["song"]
    if not isinstance(song, dict) or not isinstance(song.get("sheet"), str):
        raise ValueError("请选择包含 sheet 字段的单曲 JSON")
    if song.get("instrument", "recorder") != "recorder":
        raise ValueError("当前仅支持竖笛谱")
    bpm = song.get("bpm")
    if type(bpm) is not int or not 1 <= bpm <= 1000:
        raise ValueError("BPM 应为 1 至 1000 的整数")
    steps = []
    for beat, token in enumerate(song["sheet"].replace("|", " ").split()):
        if not re.fullmatch(r'[0-7-]|\[[0-7-]+\]', token):
            raise ValueError(f"第 {beat+1} 拍无法识别：{token[:24]}")
        parts = token.strip("[]")
        for i, digit in enumerate(parts):
            end = round((beat + (i+1)/len(parts))*60000/bpm)
            if digit == "-":
                if not steps:
                    raise ValueError("开头不能使用延音")
                steps[-1][1] = end
            else:
                steps.append([digit, end])
    return arrangement(song.get("title"), steps)


def arrangement(name, steps):
    previous = 0
    holds, body = [], []
    for digit, end in steps:
        gap = end - previous
        if gap < 1:
            raise ValueError("分拍过密，无法转换为毫秒")
        body.append(f"[{gap}]{digit}")
        if digit != "0":
            holds.append(str(gap))
        previous = end
    if not holds:
        raise ValueError("没有可演奏的音符")
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', str(name or '未命名'))[:60]
    return "布谷 · "+title.strip(" ."), "# RhythmUI arrangement 1\n# holds "+" ".join(holds)+"\n"+"".join(body)+"\n"


def show(app):
    import encore
    base = Path(__file__).resolve().parent
    lib = str(base/"随心弹")
    if lib not in sys.path:
        sys.path.append(lib)
    for key in ("TCL", "TK"):
        os.environ[key+"_LIBRARY"] = str(base/"lib"/(key.lower()+"8.6"))
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("在线曲库 · 布谷小调 · 竖笛")
    root.geometry("820x500")
    panel = ttk.Frame(root, padding=16)
    panel.pack(fill="both", expand=True)
    query = tk.StringVar(root)
    status = tk.StringVar(root)
    search_status = tk.StringVar(root)
    downloads_dir = Path(app._sheet_dir()) / "布谷小调下载"
    ttk.Label(panel, text="搜索曲名、作者、出处、标签或 ID").pack(anchor="w")
    entry = ttk.Entry(panel, textvariable=query)
    entry.pack(fill="x", pady=8)
    entry.focus_set()
    table = ttk.Treeview(panel, columns=("title","author","difficulty","bpm"), show="headings", selectmode="browse")
    for key, label, width in zip(table["columns"], ("曲名","作者","难度","BPM"), (300,170,70,70)):
        table.heading(key, text=label)
        table.column(key, width=width)
    bar = ttk.Scrollbar(panel, command=table.yview)
    table.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    table.pack(fill="both", expand=True)
    ttk.Label(panel, textvariable=search_status).pack(anchor="w", pady=(8, 0))
    ttk.Label(panel, textvariable=status, wraplength=610).pack(anchor="w", pady=10)
    rows = []
    library = {}
    visible = {}
    results = queue.Queue()
    downloads = queue.Queue()
    unavailable = set()
    catalog_refreshing = False
    download_in_progress = False

    def selection_changed(*_):
        selected = table.selection()
        available = selected and selected[0] in library
        add.config(state="normal" if available else "disabled")
        row = visible.get(selected[0], {}) if selected else {}
        song_id = row.get("id")
        has_source = (isinstance(song_id, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", song_id)
                      and song_id not in unavailable)
        busy = catalog_refreshing or download_in_progress
        can_download = has_source and PUBLIC_ID.fullmatch(song_id) and not busy
        download.config(state="normal" if can_download else "disabled")
        refresh.config(state="disabled" if busy else "normal")
        source.config(state="normal" if has_source else "disabled")
        author = row.get("author")
        author_link.config(
            text=f"整理者 · {author}" if author else "整理者",
            state="normal" if author_homepage(row) else "disabled",
        )
        if author:
            author_link.grid()
        else:
            author_link.grid_remove()

    def search(*_):
        table.delete(*table.get_children())
        visible.clear()
        selection_changed()
        terms = query.get().casefold().split()
        combined = {row["id"]: row for row in rows}
        for key, song in library.items():
            combined[key] = {**combined.get(key, {}), **song}
        for key, row in combined.items():
            fields = ' '.join(str(row.get(k,'')) for k in ('title','subtitle','author','tags','id')).casefold()
            if all(term in fields for term in terms):
                values = [row.get(k,'') for k in table["columns"]]
                if key in library:
                    values[0] = "〔可入库〕"+str(values[0])
                table.insert("", "end", iid=key, values=values)
                visible[key] = row
        search_status.set(f"在线目录 {len(rows)} 首 · 匹配 {len(visible)} 首 · 已载入 {len(library)} 首本地谱")

    def fetch():
        try:
            results.put(list(catalog()))
        except Exception as exc:
            results.put(str(exc))

    def poll():
        nonlocal catalog_refreshing
        if results.empty():
            root.after(100, poll)
            return
        result = results.get()
        catalog_refreshing = False
        selection_changed()
        if isinstance(result, str):
            if rows:
                status.set("刷新失败，已保留本地目录。 " + result)
            else:
                status.set("目录加载失败，可继续导入本地文件。 " + result)
        else:
            unavailable.clear()
            rows[:] = result
            search()
            try:
                save_catalog_cache(rows)
            except OSError as exc:
                status.set("目录已刷新，但无法保存本地副本。 " + str(exc))
            else:
                status.set("目录已刷新并保存到本地。")

    def reload_catalog():
        nonlocal catalog_refreshing
        if catalog_refreshing or download_in_progress:
            return
        catalog_refreshing = True
        selection_changed()
        status.set("正在读取布谷小调目录…")
        threading.Thread(target=fetch, daemon=True).start()
        poll()

    def detail(event=None):
        if table.selection():
            song_id = visible.get(table.selection()[0], {}).get("id")
            if (isinstance(song_id, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", song_id)
                    and song_id not in unavailable):
                os.startfile(SITE+"song?id="+song_id)
            else:
                status.set("没有可查看的原谱")

    def open_author():
        selected = table.selection()
        if selected:
            url = author_homepage(visible.get(selected[0], {}))
            if url:
                os.startfile(url)

    def start_download():
        nonlocal download_in_progress
        selected = table.selection()
        if not selected or download_in_progress or catalog_refreshing:
            return
        song_id = visible.get(selected[0], {}).get("id")
        if not isinstance(song_id, str) or not PUBLIC_ID.fullmatch(song_id) or song_id in unavailable:
            return
        download_in_progress = True
        selection_changed()
        status.set("正在下载布谷小调谱面…")

        def worker():
            try:
                downloads.put(download_song(song_id))
            except Exception as exc:
                downloads.put(exc)

        def finish():
            nonlocal download_in_progress
            try:
                result = downloads.get_nowait()
            except queue.Empty:
                root.after(100, finish)
                return
            try:
                if isinstance(result, SongUnavailable):
                    unavailable.add(song_id)
                    if any(row["id"] == song_id for row in rows):
                        rows[:] = [row for row in rows if row["id"] != song_id]
                        try:
                            save_catalog_cache(rows)
                        except OSError as exc:
                            result = ValueError(f"{result} 无法更新本地目录。 {exc}")
                    search()
                if isinstance(result, Exception):
                    status.set(str(result))
                    messagebox.showerror("下载失败", str(result), parent=root)
                    return
                song, raw = result
                downloads_dir.mkdir(parents=True, exist_ok=True)
                filename = download_filename(song)
                write_atomic(downloads_dir / filename, raw)
                status.set(f"已保存到「乐谱/布谷小调下载」 · {filename}")
            except OSError as exc:
                status.set("保存谱面失败。")
                messagebox.showerror("保存失败", str(exc), parent=root)
            finally:
                download_in_progress = False
                selection_changed()

        threading.Thread(target=worker, daemon=True).start()
        root.after(100, finish)

    def connect():
        path = filedialog.askopenfilename(parent=root, filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("请选择单曲或 songs 合集")
            songs = data.get("songs", [data.get("song", data)])
            if not isinstance(songs, list):
                raise ValueError("songs 应为数组")
            pending = {}
            for index, song in enumerate(songs):
                if (not isinstance(song, dict) or song.get("instrument", "recorder") != "recorder"
                        or not isinstance(song.get("sheet"), str) or not song["sheet"].strip()):
                    continue
                key = song.get("id")
                if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
                    key = f"local:{index}"
                pending[key] = song
            if not pending:
                raise ValueError("没有可载入的竖笛谱")
        except (ValueError, OSError, RecursionError) as exc:
            messagebox.showerror("载入失败", str(exc), parent=root)
            return
        library.clear()
        library.update(pending)
        search()

    def choose(songs):
        dialog = tk.Toplevel(root)
        dialog.title("选择要导入的竖笛谱")
        dialog.transient(root)
        selected = []
        listing = tk.Listbox(dialog, width=65, height=16, exportselection=False)
        listing.pack(fill="both", expand=True)
        for song in songs:
            listing.insert("end", f"{song.get('title','未命名')}   {song.get('author','')}   {song.get('id','')}")

        def accept(event=None):
            if listing.curselection():
                selected.append(songs[listing.curselection()[0]])
                dialog.destroy()

        listing.bind("<Double-1>", accept)
        ttk.Button(dialog, text="导入选中曲目", command=accept).pack(pady=8)
        dialog.grab_set()
        root.wait_window(dialog)
        return selected[0] if selected else None

    def save(paste=False, song=None):
        try:
            if song is not None:
                result = convert(json.dumps(song))
            elif paste:
                result = convert(root.clipboard_get(), choose)
            else:
                initial_dir = {"initialdir": str(downloads_dir)} if downloads_dir.is_dir() else {}
                path = filedialog.askopenfilename(
                    parent=root, filetypes=[("布谷小调", "*.json *.mid *.midi"), ("所有文件", "*")],
                    **initial_dir,
                )
                if not path:
                    return
                path = Path(path)
                if path.suffix.lower() in (".mid", ".midi"):
                    from bugu_midi import read_midi
                    result = arrangement(*read_midi(path.read_bytes(), path.stem))
                else:
                    result = convert(path.read_text(encoding="utf-8-sig"), choose)
            if result is None:
                return
            title, text = result
            folder = Path(app._sheet_dir())
            folder.mkdir(exist_ok=True)
            for i in range(1, 10000):
                name = title if i == 1 else f"{title} ({i})"
                try:
                    with (folder/(name+".txt")).open("x", encoding="utf-8") as stream:
                        stream.write(text)
                    break
                except FileExistsError:
                    if (folder/(name+".txt")).read_bytes().replace(b"\r\n", b"\n") == text.encode("utf-8"):
                        break
                    continue
            else:
                raise ValueError("同名曲目过多")
        except (ValueError, OSError, tk.TclError, RecursionError) as exc:
            messagebox.showerror("导入失败", str(exc), parent=root)
            return
        app.sheets = encore.load(folder)
        app.sheet_index = -1
        app.list_scroll = next((i for i,s in enumerate(app.sheets) if s["name"] == name), 0)
        app.cfg["sheet"] = name
        root.destroy()
        app._toast("已加入音游 · "+name)

    def add_selected():
        selected = table.selection()
        if selected and selected[0] in library:
            save(song=library[selected[0]])

    online_actions = ttk.Frame(panel)
    online_actions.pack(fill="x", pady=(0, 8))
    download = ttk.Button(online_actions, text="下载谱面", command=start_download, state="disabled")
    download.grid(row=0, column=0)
    source = ttk.Button(online_actions, text="布谷小调 · 查看原谱", command=detail, state="disabled")
    source.grid(row=0, column=1, padx=5)
    author_link = ttk.Button(online_actions, command=open_author)
    author_link.grid(row=0, column=2, sticky="w")
    author_link.grid_remove()

    add = ttk.Button(panel, text="加入曲库", command=add_selected, state="disabled")
    add.pack(side="left")
    ttk.Button(panel, text="载入合集", command=connect).pack(side="left", padx=5)
    table.bind("<<TreeviewSelect>>", selection_changed)
    query.trace_add("write", search)
    table.bind("<Double-1>", detail)
    refresh = ttk.Button(panel, text="刷新目录", command=reload_catalog)
    refresh.pack(side="left")
    for label, action in [("导入 JSON/MIDI",save),("粘贴 JSON",lambda: save(True)),("返回选曲",root.destroy)]:
        ttk.Button(panel, text=label, command=action).pack(side="left", padx=5)
    try:
        cached = load_catalog_cache()
    except (OSError, ValueError, RecursionError):
        cached = None
    if cached is None:
        reload_catalog()
    else:
        rows[:] = cached
        search()
        status.set("已加载本地目录。点击「刷新目录」获取最新曲目。")
    root.mainloop()
