"""从图书馆文件夹 + LIBRAIR 数据库生成整个网站。

用法:  python build.py
- 扫描 LIBRARY_DIR 下所有 "[编号]书名" 文件夹，压缩封面到 covers/
- 从 LIBRAIR 数据库读取每本书的分类
- 生成 books.js、index.html（全部）和每个分类的页面
新增图书或修改分类后重新运行一次即可。
"""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

LIBRARY_DIR = Path(r"H:\[LIB图书系统]")
DB_PATH = Path(os.path.expandvars(r"%APPDATA%\LIBRAIR\books.db"))
SITE_DIR = Path(__file__).resolve().parent
COVER_DIR = SITE_DIR / "covers"
COVER_WIDTH = 400
MIN_CATEGORY_SIZE = 5  # 少于这么多本书的标签不单独建页面
EXCLUDE_TAGS = {"18+设定集"}  # 带这些分类的书完全不放到网站上
NAME_RE = re.compile(r"^\[([A-Za-z]{2}\d{3})\](.+)$")
COVER_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif")

# 分类 -> 网页文件名（新出现的分类会自动编号为 cat-N.html）
SLUGS = {
    "游戏设定集": "game",
    "动漫设定集": "anime",
    "艺术画集": "artbook",
    "绘画教材": "tutorial",
    "影视设定集": "film",
    "动画设定原稿": "anime-genga",
    "动画线稿及分镜": "storyboard",
    "机甲系列": "mecha",
    "短篇画集": "short",
    "特摄系列": "tokusatsu",
    "动漫杂志": "magazine",
    "知识书籍": "knowledge",
}


# ---------- 读取分类 ----------
def load_db() -> tuple[dict[str, list[str]], dict[str, str]]:
    """返回 ({编号: [分类, ...]}, {编号: 加入日期})。复制一份数据库再读，避免和正在运行的 LIBRAIR 冲突。"""
    if not DB_PATH.is_file():
        print(f"找不到数据库 {DB_PATH}，所有书将不分类")
        return {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        for suffix in ("", "-wal", "-shm"):
            src = Path(str(DB_PATH) + suffix)
            if src.exists():
                shutil.copy2(src, Path(tmp) / (DB_PATH.name + suffix))
        conn = sqlite3.connect(Path(tmp) / DB_PATH.name)
        rows = conn.execute(
            "SELECT serial, tags, add_time FROM books WHERE library_id = 'default'"
        ).fetchall()
        conn.close()
    tag_map, added_map = {}, {}
    for serial, tags, add_time in rows:
        if not serial:
            continue
        key = serial.strip().upper()
        tag_map[key] = [t.strip() for t in re.split(r"[,，、]", tags or "") if t.strip()]
        added_map[key] = str(add_time or "")[:10]  # YYYY-MM-DD
    return tag_map, added_map


# ---------- 封面 ----------
def find_cover(folder: Path) -> Path | None:
    for ext in COVER_EXTS:
        p = folder / f"cover{ext}"
        if p.is_file():
            return p
    for p in folder.iterdir():
        if p.stem.lower() == "cover" and p.suffix.lower() in COVER_EXTS:
            return p
    return None


def process(folder: Path):
    m = NAME_RE.match(folder.name)
    if not m:
        return None, f"文件夹名无编号: {folder.name}"
    serial, title = m.group(1).upper(), m.group(2).strip()
    src = find_cover(folder)
    if src is None:
        return None, f"无封面: {folder.name}"

    out = COVER_DIR / f"{serial}.jpg"
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        try:
            with Image.open(src) as img:
                img.seek(0)
                img = img.convert("RGB")
                if img.width > COVER_WIDTH:
                    h = round(img.height * COVER_WIDTH / img.width)
                    img = img.resize((COVER_WIDTH, h), Image.LANCZOS)
                img.save(out, "JPEG", quality=80, optimize=True, progressive=True)
        except Exception as e:
            return None, f"封面读取失败: {folder.name} ({e})"
    return {"serial": serial, "title": title}, None


# ---------- 页面 ----------
PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="style.css">
</head>
<body data-category="{category}">
<header>
  <div class="bar">
    <h1><a href="index.html">我的图书馆</a></h1>
    <span id="count"></span>
  </div>
  <div class="tools">
    <input id="search" type="search" placeholder="搜索书名或编号" autocomplete="off" aria-label="搜索书名或编号">
    <select id="sort" aria-label="排序方式">
      <option value="serial-asc">编号 A→Z</option>
      <option value="serial-desc">编号 Z→A</option>
      <option value="title-asc">名称 A→Z</option>
      <option value="title-desc">名称 Z→A</option>
      <option value="added-desc">最新加入</option>
      <option value="added-asc">最早加入</option>
    </select>
  </div>
  <nav id="nav"></nav>
</header>
<main id="grid"></main>
<script src="books.js"></script>
<script src="app.js"></script>
</body>
</html>
"""


def write_page(filename: str, category: str, title: str) -> None:
    html = PAGE.format(category=category, title=title)
    (SITE_DIR / filename).write_text(html, encoding="utf-8")


def main() -> int:
    if not LIBRARY_DIR.is_dir():
        print(f"找不到图书馆文件夹: {LIBRARY_DIR}")
        return 1
    COVER_DIR.mkdir(exist_ok=True)
    tag_map, added_map = load_db()
    folders = sorted(p for p in LIBRARY_DIR.iterdir() if p.is_dir())

    def excluded(folder: Path) -> bool:
        m = NAME_RE.match(folder.name)
        return bool(m) and bool(EXCLUDE_TAGS & set(tag_map.get(m.group(1).upper(), [])))

    hidden = [f for f in folders if excluded(f)]
    folders = [f for f in folders if not excluded(f)]

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(process, folders))

    books = [b for b, _ in results if b]
    problems = [e for _, e in results if e]

    # 删除已不存在的书的封面
    keep = {f"{b['serial']}.jpg" for b in books}
    for f in COVER_DIR.glob("*.jpg"):
        if f.name not in keep:
            f.unlink()

    # 统计分类
    counts: dict[str, int] = {}
    for b in books:
        for t in tag_map.get(b["serial"], []):
            counts[t] = counts.get(t, 0) + 1
    cat_names = sorted(
        (t for t, n in counts.items() if n >= MIN_CATEGORY_SIZE),
        key=lambda t: -counts[t],
    )
    cat_set = set(cat_names)
    for b in books:
        b["tags"] = [t for t in tag_map.get(b["serial"], []) if t in cat_set]
        b["added"] = added_map.get(b["serial"], "")
    if any(not b["tags"] for b in books):
        cat_names.append("未分类")

    # 分配页面文件名
    categories, n = [], 1
    for name in cat_names:
        slug = SLUGS.get(name) or ("uncategorized" if name == "未分类" else None)
        if slug is None:
            slug = f"cat-{n}"
            n += 1
        cnt = counts.get(name) if name != "未分类" else sum(1 for b in books if not b["tags"])
        categories.append({"name": name, "page": f"{slug}.html", "count": cnt})

    # 删除旧的分类页面（只删由本脚本生成的）
    for f in SITE_DIR.glob("*.html"):
        if f.name != "index.html" and "data-category=" in f.read_text(encoding="utf-8", errors="ignore")[:2000]:
            f.unlink()

    books.sort(key=lambda b: b["serial"])
    data = {"categories": categories, "books": books}
    js = "window.LIBRARY = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    (SITE_DIR / "books.js").write_text(js, encoding="utf-8")

    write_page("index.html", "", "我的图书馆")
    for c in categories:
        write_page(c["page"], c["name"], f"{c['name']} · 我的图书馆")

    print(f"已生成 {len(books)} 本书，{len(categories)} 个分类（已排除 {len(hidden)} 本 {'/'.join(EXCLUDE_TAGS)}）：")
    for c in categories:
        print(f"  {c['name']}: {c['count']} 本 -> {c['page']}")
    for p in problems:
        print("  跳过 -", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
