(() => {
  const { categories = [], books = [] } = window.LIBRARY || {};
  const current = document.body.dataset.category || "";
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  const $count = document.getElementById("count");
  const $grid = document.getElementById("grid");
  const $search = document.getElementById("search");
  const $sort = document.getElementById("sort");

  // 页眉分类导航
  const links = [{ name: "全部", page: "index.html", count: books.length, key: "" }]
    .concat(categories.map(c => ({ ...c, key: c.name })));
  document.getElementById("nav").innerHTML = links.map(l =>
    `<a href="${l.page}"${l.key === current ? ' class="active" aria-current="page"' : ""}>${esc(l.name)}<span>${l.count}</span></a>`
  ).join("");

  // 当前分类的书
  const base = current === ""
    ? books
    : current === "未分类"
      ? books.filter(b => !b.tags.length)
      : books.filter(b => b.tags.includes(current));

  // 排序
  const collator = new Intl.Collator("zh-CN", { numeric: true, sensitivity: "base" });
  // 排序时忽略书名开头的标点和符号，如 《 ( - 【
  const titleKey = new Map(base.map(b => [b, b.title.replace(/^[\s\p{P}\p{S}]+/u, "") || b.title]));
  const byTitle = (a, b) => collator.compare(titleKey.get(a), titleKey.get(b));
  const sorters = {
    "serial-asc": (a, b) => a.serial.localeCompare(b.serial),
    "serial-desc": (a, b) => b.serial.localeCompare(a.serial),
    "title-asc": byTitle,
    "title-desc": (a, b) => byTitle(b, a),
    "added-desc": (a, b) => (b.added || "").localeCompare(a.added || "") || a.serial.localeCompare(b.serial),
    "added-asc": (a, b) => (a.added || "").localeCompare(b.added || "") || a.serial.localeCompare(b.serial),
  };
  const saved = localStorage.getItem("library-sort");
  if (saved && sorters[saved]) $sort.value = saved;

  // 搜索：忽略大小写、空格和全角/半角差异
  const norm = s => String(s).normalize("NFKC").toLowerCase().replace(/\s+/g, "");
  const index = new Map(base.map(b => [b, norm(b.serial + b.title)]));

  // 支持通过链接带搜索词，例如 index.html?q=高达
  const params = new URLSearchParams(location.search);
  if (params.get("q")) $search.value = params.get("q");

  function render() {
    const q = norm($search.value);
    const list = (q ? base.filter(b => index.get(b).includes(q)) : base.slice())
      .sort(sorters[$sort.value]);

    $count.textContent = q ? `找到 ${list.length} 本` : `共 ${list.length} 本`;
    $grid.innerHTML = list.length
      ? list.map(b => `
        <figure class="book">
          <div class="cover"><img src="covers/${b.serial}.jpg" alt="${esc(b.title)}" loading="lazy" decoding="async"></div>
          <figcaption>
            <div class="serial">${b.serial}</div>
            <div class="title" title="${esc(b.title)}">${esc(b.title)}</div>
          </figcaption>
        </figure>`).join("")
      : `<p class="empty">没有找到与「${esc($search.value.trim())}」相关的书</p>`;
  }

  let timer;
  $search.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(render, 120);
  });
  $sort.addEventListener("change", () => {
    localStorage.setItem("library-sort", $sort.value);
    render();
  });

  render();
})();
