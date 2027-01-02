// 以脚本自身为基准：Turbo 切换详情页时会改变文档的 <base>。
const vendorRoot = new URL("vendor/", document.currentScript.src);

// 浏览器没有统一 API 告知网页「请求桌面站」状态。自动识别之外保留站内选项。
const layoutPreferenceKey = "ow-layout";
let preferDesktopLayout = false;
try { preferDesktopLayout = localStorage.getItem(layoutPreferenceKey) === "desktop"; } catch {}

function syncBrowserViewport() {
  const viewport = document.querySelector('meta[name="viewport"]');
  if (!viewport) return;
  const ua = navigator.userAgent;
  const phoneScreen = Math.min(screen.width, screen.height);
  const androidDesktopHint = navigator.userAgentData?.platform === "Android" &&
    navigator.userAgentData.mobile === false;
  const desktopIdentity = androidDesktopHint || (!/Mobile/i.test(ua) &&
    (/Android/i.test(ua) || /(?:X11; Linux x86_64|Windows NT).*?(?:Chrome|Chromium)\//i.test(ua)));
  const desktopMode = preferDesktopLayout || (navigator.maxTouchPoints > 0 &&
    phoneScreen > 0 && phoneScreen <= 600 && desktopIdentity);
  const target = desktopMode ? "width=980" : "width=device-width, initial-scale=1";
  if (viewport.content !== target) viewport.content = target;
}

function initLayoutPreference() {
  const main = document.querySelector("main");
  if (!main || !(preferDesktopLayout || navigator.maxTouchPoints > 0 ||
      matchMedia("(any-pointer: coarse)").matches || /Android|iPhone|iPad/i.test(navigator.userAgent))) {
    return;
  }
  let panel = document.getElementById("layout-preference");
  if (!panel) {
    panel = document.createElement("p");
    panel.id = "layout-preference";
    const footer = document.querySelector("footer");
    if (footer) footer.append(panel);
    else main.after(panel);
  }
  const button = document.createElement("button");
  button.type = "button";
  button.className = "chip";
  const update = () => {
    button.textContent = t(preferDesktopLayout ? "layout.auto" : "layout.desktop");
  };
  button.onclick = () => {
    preferDesktopLayout = !preferDesktopLayout;
    try {
      if (preferDesktopLayout) localStorage.setItem(layoutPreferenceKey, "desktop");
      else localStorage.removeItem(layoutPreferenceKey);
    } catch {}
    syncBrowserViewport();
    update();
  };
  update();
  panel.replaceChildren(button);
}

syncBrowserViewport();
window.addEventListener("pageshow", syncBrowserViewport);

// zh_cn 数据在根 data/ 下,其余语言在 data/<lang_dir>/ 下;统一带 DATA_V 缓存戳
function contentUrl(name) {
  const base = (window.LANG_DIR_CODE === "zh_cn") ? "data/" : "data/" + window.LANG_DIR_CODE + "/";
  return base + name + "?v=" + (window.DATA_V || "");
}

async function loadMods() {
  return fetchContent("mods.json", (data) => Array.isArray(data?.mods));
}

function esc(s) {
  const div = document.createElement("div");
  div.textContent = String(s == null ? "" : s);
  return div.innerHTML.replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function normLines(s) {
  return String(s == null ? "" : s).replace(/\r\n?/g, "\n");
}

function thumbUrl(m) {
  return m.thumbnail && m.thumbnail.main
    ? "https://ow-mods.github.io/ow-mod-db/thumbnails/" + m.thumbnail.main
    : "";
}

function setupThumbBox(box) {
  const img = box.querySelector("img");
  if (!img) return;
  const apply = () => {
    if (!img.naturalWidth || !img.naturalHeight) return;
    box.style.aspectRatio = `${img.naturalWidth} / ${img.naturalHeight}`;
    if (box.id === "hero-thumb") box.closest(".detail")?.classList.add("detail-cover-loaded");
  };
  const fallback = () => box.classList.add("thumb-unavailable");
  if (img.complete && img.getAttribute("src")) {
    if (img.naturalWidth) apply();
    else fallback();
  } else {
    img.addEventListener("load", apply, { once: true });
    img.addEventListener("error", fallback, { once: true });
  }
}

function setupAllThumbs(root) {
  [...(root || document).querySelectorAll(".thumb-box")].forEach(setupThumbBox);
}

// ---- 缩略图预载策略: 首屏若干张直接加载,其余在进入视口前固定约 1.5 屏预载(慢网下浏览器自带 lazy 的提前量会收缩) ----
const THUMB_EAGER_N = 9;
let thumbObserver = null;

function stopLazyThumbs() {
  thumbObserver?.disconnect();
  thumbObserver = null;
}

function setupLazyThumbs(root) {
  stopLazyThumbs();
  const imgs = [...(root || document).querySelectorAll("img[data-src]")];
  if (!imgs.length) return;
  if (!("IntersectionObserver" in window)) {
    imgs.forEach((img) => { img.src = img.getAttribute("data-src"); img.removeAttribute("data-src"); });
    return;
  }
  thumbObserver = new IntersectionObserver((entries, observer) => {
    for (const { target: img, isIntersecting } of entries) {
      if (!img.isConnected) { observer.unobserve(img); continue; }
      if (!isIntersecting) continue;
      const src = img.getAttribute("data-src");
      if (src) { img.src = src; img.removeAttribute("data-src"); }
      observer.unobserve(img);
    }
  }, { rootMargin: "1200px 0px" });
  imgs.forEach((img) => thumbObserver.observe(img));
}

function tagLabel(tag) {
  const key = "tag." + tag;
  const label = t(key);
  return label === key ? tag : label;
}

function modHasDlc(mod) {
  return (mod.tags || []).includes("requires-dlc");
}

function verifiedChinese(mod) {
  return mod.facts?.chinese === true;
}

function publicUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? url.href : "";
  } catch { return ""; }
}

function cardHtml(m, idx, catalogQuery = "") {
  const thumb = thumbUrl(m);
  const img = !thumb ? ""
    : ((idx || 0) < THUMB_EAGER_N
      ? `<img src="${esc(thumb)}" alt="" loading="eager" fetchpriority="high" decoding="async">`
      : `<img data-src="${esc(thumb)}" alt="" decoding="async">`);
  const visual = `<span class="thumb-box mod-cover${thumb ? "" : " ph-thumb"}" aria-hidden="true">
    ${img}<span class="ph-text">${esc(m.name || m.uniqueName || "?")}</span>
  </span>`;
  const context = catalogQuery ? "?" + new URLSearchParams({ catalog: catalogQuery }) : "";
  return `<a class="mod-card has-cover" href="mod/${encodeURIComponent(m.uniqueName)}.html${esc(context)}">
    ${visual}
    <div class="mod-card-body">
      <h3>${esc(m.name)}</h3>
      ${m.originalName && m.originalName !== m.name ? `<p class="catalog-original">${esc(m.originalName)}</p>` : ""}
      <div class="meta">${esc(m.authorDisplay)} · v${esc(m.version)} · ${window.t ? t("meta.downloads", { n: m.downloadCount }) : (m.downloadCount + " 次下载")}</div>
      ${(verifiedChinese(m) || modHasDlc(m)) ? `<div class="catalog-badges">
        ${verifiedChinese(m) ? `<span>${t("catalog.zhConfirmed")}</span>` : ""}
        ${modHasDlc(m) ? `<span>${t("tag.requires-dlc")}</span>` : ""}
    </div>` : ""}
    <p class="desc">${esc(m.description)}</p>
    </div>
  </a>`;
}

function installs(m) {
  return (m.installCount || 0) || (m.downloadCount || 0);
}

function sortMods(mods, mode) {
  const copy = [...mods];
  if (mode === "installs") {
    return copy.sort((a, b) => installs(b) - installs(a));
  }
  if (mode === "updated") {
    return copy.sort((a, b) => String(b.latestReleaseDate).localeCompare(String(a.latestReleaseDate)));
  }
  if (mode === "newest") {
    return copy.sort((a, b) => String(b.firstReleaseDate).localeCompare(String(a.firstReleaseDate)));
  }
  if (mode === "name") {
    const collator = new Intl.Collator(document.documentElement.lang || "zh-CN");
    return copy.sort((a, b) => collator.compare(a.name, b.name));
  }
  if (mode === "popularNew") {
    const cutoff = Date.now() - 60 * 24 * 3600 * 1000;
    const recent = copy.filter((m) => m.firstReleaseDate && new Date(m.firstReleaseDate).getTime() >= cutoff);
    return recent.sort((a, b) => installs(b) - installs(a));
  }
  return copy;
}

function jamKey(mod) {
  const label = mod.uniqueName + " " + (mod.originalName || mod.name || "");
  const hit = label.match(/jam[\s._-]*(\d+)/i);
  return hit ? "jam" + Number(hit[1]) : "other";
}

function renderJams(mods, signal) {
  const root = document.getElementById("jams");
  if (!root) return;
  const restored = Boolean(root.querySelector(".jam-directory"));
  const expanded = new Set([...root.querySelectorAll(".jam-event")].filter(
    (node) => node.querySelector("details[open]")).map((node) => node.id));
  const byId = new Map(mods.map((m) => [m.uniqueName, m]));
  const urlOf = (value) => {
    try {
      const url = new URL(value);
      return url.protocol === "https:" ? url.href : "";
    } catch { return ""; }
  };

  Promise.all([
    fetchContent("jams.json").catch(() => ({})),
    fetchContent("jam_content.json"),
  ]).then(([cfg, content]) => {
    if (signal.aborted || !root.isConnected) return;
    const groups = new Map();
    const assigned = new Set();
    const ranks = new Map();
    const group = (key) => {
      if (!groups.has(key)) groups.set(key, { key, works: [] });
      return groups.get(key);
    };

    // 官方人工名单优先；名字或标签只用于未归档的条目。
    for (const [key, info] of Object.entries(content)) {
      if (!/^jam\d+$/.test(key) || !Array.isArray(info?.members)) continue;
      group(key).info = info;
      for (const uid of info.members) {
        if (byId.has(uid) && !assigned.has(uid)) {
          assigned.add(uid);
          group(key).works.push(byId.get(uid));
        }
      }
      ranks.set(key, new Map((info.results || []).flatMap((ids, i) =>
        ids.map((uid) => [uid, i + 1]))));
    }
    for (const mod of mods) {
      if (assigned.has(mod.uniqueName) || !mod.tags?.includes("jam")) continue;
      const key = jamKey(mod);
      group(Array.isArray(content[key]?.members) ? "other" : key).works.push(mod);
    }

    const entries = [];
    const displayed = new Set();
    for (const item of content.index || []) {
      const key = item.key || item.page;
      if (!key || displayed.has(key)) continue;
      displayed.add(key);
      const current = groups.get(key);
      const info = { ...content.pages?.[item.page], ...content[item.key] };
      entries.push({ ...item, key, info, works: current?.works || [], local: Boolean(current || Object.keys(info).length) });
    }
    for (const [key, current] of groups) {
      if (!displayed.has(key)) entries.push({ ...current, local: true });
    }
    if (!entries.length) {
      root.innerHTML = `<p class="placeholder">${t("jams.placeholder")}</p>`;
      return;
    }

    const monthFormat = new Intl.DateTimeFormat(document.documentElement.lang, {
      year: "numeric", month: "long", timeZone: "UTC",
    });
    const dateText = (entry) => /^\d{4}-(0[1-9]|1[0-2])$/.test(entry.date || "")
      ? monthFormat.format(new Date(entry.date + "-01T00:00:00Z")) : "";
    const title = (entry) => entry.info?.name || entry.info?.titleZh || entry.label ||
      cfg.overrides?.[entry.key]?.name ||
      (entry.key === "other" ? t("jams.unfiled") : t("jams.round", { n: entry.key.slice(3) }));
    const anchor = (entry) => "jam-event-" + entry.key;
    const officialURL = (entry) => urlOf(entry.info?.officialUrl || entry.info?.url || entry.url ||
      cfg.overrides?.[entry.key]?.officialUrl);
    const jumpLink = (entry) => entry.local ? `href="${esc(location.pathname)}#${esc(anchor(entry))}" data-turbo="false"` :
      `href="${esc(officialURL(entry))}" target="_blank" rel="noopener noreferrer"`;
    const indexed = entries.filter((entry) => entry.local || officialURL(entry));
    const directory = indexed.map((entry) => `
      <li><a class="jam-index-link" ${jumpLink(entry)}>
        <span><span class="jam-index-date">${esc(dateText(entry) || t("jams.archive"))}</span>
        <strong>${esc(entry.label || title(entry))}</strong></span>
        <span aria-hidden="true">${entry.local ? "↓" : "↗"}</span>
      </a></li>`).join("");

    const local = entries.filter((entry) => entry.local);
    root.innerHTML = `
      <nav class="jam-directory" aria-label="${esc(t("jams.directory"))}">
        <h2>${t("jams.directory")}</h2>
        <ul>${directory}</ul>
      </nav>
      <div class="jam-events">${local.map((entry, i) => {
        const info = entry.info || {};
        const cuts = Array.isArray(info.sections) ? info.sections : [];
        const intro = Boolean(info.introZh);
        const details = intro || cuts.length;
        const rank = ranks.get(entry.key) || new Map();
        const works = [...entry.works].sort((a, b) =>
          (rank.get(a.uniqueName) || Infinity) - (rank.get(b.uniqueName) || Infinity) || installs(b) - installs(a));
        const gameResults = Array.isArray(info.gameResults) ? info.gameResults : [];
        const gameResultsHtml = gameResults.length ? `
          <section class="jam-game-results" aria-labelledby="${esc(anchor(entry))}-results">
            <h3 id="${esc(anchor(entry))}-results">${t("jams.gameResults")}</h3>
            <ol>${gameResults.map((game, index) => {
              const url = urlOf(game.url);
              return `<li>
                <span class="jam-game-place">${t("jams.rank", { n: index + 1 })}</span>
                <div>
                  ${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(game.title)}</a>` : `<strong>${esc(game.title)}</strong>`}
                  <span class="jam-game-authors">${esc(game.authors.join(", "))}</span>
                </div>
              </li>`;
            }).join("")}</ol>
          </section>` : "";
        const official = officialURL(entry);
        const date = dateText(entry);
        const detailCopy = details ? `
          <details class="jam-rules"${expanded.has(anchor(entry)) ? " open" : ""}>
            <summary>${t("jams.details")}</summary>
            <div class="jam-rules-content">
              ${intro ? '<div class="readme" data-jam-intro></div>' : ""}
              ${cuts.map((section, j) => `<section class="jam-note"><h3>${esc(section.h)}</h3><div class="readme" data-jam-note="${j}"></div></section>`).join("")}
              <p class="foot-note">${t("jams.groupNote")}</p>
            </div>
          </details>` : "";
        return `
          <section class="jam-event${i === 0 ? " jam-event-lead" : ""}" id="${esc(anchor(entry))}" data-jam="${esc(entry.key)}" aria-labelledby="${esc(anchor(entry))}-title">
            <header class="jam-event-header">
              <div>
                <p class="jam-event-kicker">${esc(date || t("jams.archive"))}</p>
                <h2 id="${esc(anchor(entry))}-title">${esc(title(entry))}</h2>
              </div>
              ${official ? `<a class="jam-official" href="${esc(official)}" target="_blank" rel="noopener noreferrer">${t("jams.officialLink")} <span aria-hidden="true">↗</span></a>` : ""}
            </header>
            ${info.summary ? `<p class="jam-summary">${esc(info.summary)}</p>` : ""}
            ${gameResultsHtml}
            ${works.length ? `<div class="jam-work-heading"><h3>${entry.key === "other" ? t("jams.unfiled") : t("jams.submissions")}</h3><span>${t("jams.works", { n: works.length })}</span></div>
              <div class="grid jam-work-grid">${works.map((mod, j) => `<div class="jam-work">${rank.has(mod.uniqueName) ? `<span class="jam-rank">${t("jams.rank", { n: rank.get(mod.uniqueName) })}</span>` : ""}${cardHtml(mod, i === 0 ? j : THUMB_EAGER_N)}</div>`).join("")}</div>` : ""}
            ${detailCopy}
          </section>`;
      }).join("")}</div>`;

    const eventNodes = root.querySelectorAll(".jam-event");
    local.forEach((entry, i) => {
      const node = eventNodes[i];
      const initNotes = () => {
        if (!node.isConnected || node.dataset.notesReady) return;
        node.dataset.notesReady = "true";
        const intro = node.querySelector("[data-jam-intro]");
        if (intro && entry.info?.introZh) renderMarkdownInto(intro, entry.info.introZh, "", true);
        node.querySelectorAll("[data-jam-note]").forEach((box) => {
          const md = entry.info?.sections?.[Number(box.dataset.jamNote)]?.md;
          if (md) renderMarkdownInto(box, md, "", true);
        });
      };
      const details = node.querySelector("details");
      if (details?.open) initNotes();
      else details?.addEventListener("toggle", () => { if (details.open) initNotes(); });
    });
    setupAllThumbs(root);
    setupLazyThumbs(root);

    // 原生链接管理历史与复制地址，首次直达等数据渲染完再定位。
    const hash = location.hash.slice(1);
    if (hash && !restored) {
      const legacy = /^(jam\d+|sec-[\w-]+)$/.test(hash) ? "jam-event-" + hash.replace(/^sec-/, "") : hash;
      const target = document.getElementById(legacy);
      if (target && root.contains(target)) target.scrollIntoView();
    }
  }).catch((err) => {
    if (signal.aborted || !root.isConnected) return;
    root.innerHTML = `<p class="placeholder" role="alert">${t("jams.renderFailed")} ${esc(err?.message || err)}</p>`;
  });
}

function renderHome(mods) {
  const total = document.getElementById("mod-total");
  if (total) total.textContent = window.t ? t("home.total", { n: mods.length }) : `目前共有 ${mods.length} 个 MOD、扩展与工具。`;
  const featured = document.getElementById("featured");
  if (!featured) return;
  const sections = [
    ["home.popular", "installs"],
    ["home.popularNew", "popularNew"],
    ["home.updated", "updated"],
  ];
  featured.innerHTML = sections.map(([title, mode]) => {
    const items = sortMods(mods, mode).slice(0, 3);
    return `<section><h2>${window.t ? t(title) : title}</h2><div class="grid">${items.map((mod, i) => cardHtml(mod, i)).join("")}</div></section>`;
  }).join("");
  setupAllThumbs(featured);
  setupLazyThumbs(featured);
}

const catalogKeys = ["q", "type", "lang", "dlc", "sort"];

function catalogParams(params) {
  const selected = new URLSearchParams();
  for (const [key, value] of params) if (catalogKeys.includes(key) && !selected.has(key)) selected.set(key, value);
  return selected;
}

function catalogBackHref() {
  const supplied = new URLSearchParams(location.search).get("catalog");
  const query = catalogParams(new URLSearchParams(supplied || "")).toString();
  return "mods.html" + (query ? "?" + query : "");
}

// 数据还没到时也允许输入；不要用链接中的旧查询覆盖本次输入。
const editedCatalogSearch = new WeakSet();
document.addEventListener("input", ({ target }) => {
  if (target?.id === "search") editedCatalogSearch.add(target);
});

function renderList(mods) {
  const grid = document.getElementById("mod-grid");
  const search = document.getElementById("search");
  const sort = document.getElementById("sort");
  const chips = document.getElementById("tag-chips");
  const count = document.getElementById("count");
  const language = document.getElementById("game-language");
  const dlc = document.getElementById("dlc-filter");
  const reset = document.getElementById("reset-filters");
  if (!grid) return;

  const tags = [...new Set(mods.flatMap((m) => m.tags || []))].sort(
    (a, b) => a === b ? 0 : a === "story" ? -1 : b === "story" ? 1 : a.localeCompare(b));
  const params = new URLSearchParams(location.search);
  const initialTag = params.get("type");
  let tag = tags.includes(initialTag) ? initialTag : "";
  const setSelect = (select, value, fallback = "") => {
    select.value = [...select.options].some((option) => option.value === value) ? value : fallback;
  };
  if (!editedCatalogSearch.has(search) && search.value === search.defaultValue) {
    search.value = params.get("q") || "";
  }
  setSelect(sort, params.get("sort"), "installs");
  setSelect(language, params.get("lang"));
  setSelect(dlc, params.get("dlc"));

  chips.replaceChildren(...["", ...tags].map((value) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "chip";
    button.textContent = value ? tagLabel(value) : t("mods.allTag");
    button.dataset.tag = value;
    button.onclick = () => {
      tag = tag === value ? "" : value;
      draw();
    };
    return button;
  }));

  function draw() {
    if (!grid.isConnected) return;
    const url = new URL(location.href);
    for (const [key, value] of Object.entries({
      q: search.value.trim(), type: tag, lang: language.value, dlc: dlc.value,
      sort: sort.value === "installs" ? "" : sort.value,
    })) {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    if (url.href !== location.href) history.replaceState(history.state, "", url);
    const returnQuery = catalogParams(url.searchParams).toString();
    reset.hidden = !(search.value || tag || language.value || dlc.value || sort.value !== "installs");
    for (const button of chips.children) {
      const active = button.dataset.tag === tag;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    }

    const q = search.value.trim().toLocaleLowerCase();
    const entries = mods.filter((m) => {
      if (tag && !(m.tags || []).includes(tag)) return false;
      if (language.value === "zh" && !verifiedChinese(m)) return false;
      if (dlc.value && modHasDlc(m) !== (dlc.value === "required")) return false;
      const haystack = [m.name, m.originalName, m.uniqueName, m.description, m.authorDisplay]
        .join(" ").toLocaleLowerCase();
      return !q || haystack.includes(q);
    });
    const shown = sortMods(entries, sort.value);
    count.textContent = t("mods.count", { n: shown.length, m: mods.length });
    grid.innerHTML = shown.map((mod, i) => cardHtml(mod, i, returnQuery)).join("") || `<p class="placeholder">${t("mods.none")}</p>`;
    setupAllThumbs(grid);
    setupLazyThumbs(grid);
  }

  let searchTimer = 0;
  search.oninput = () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(draw, 120);
  };
  for (const select of [sort, language, dlc]) select.onchange = draw;
  reset.onclick = () => {
    search.value = tag = language.value = dlc.value = "";
    sort.value = "installs";
    draw();
    search.focus();
  };
  draw();
}

async function fetchJson(url) {
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(url + " " + resp.status);
  return resp.json();
}

// 所选语言请求、解析或校验失败时回退到官方英文数据。
async function fetchContent(name, validate = () => true) {
  const local = contentUrl(name);
  const english = "data/en/" + name + "?v=" + (window.DATA_V || "");
  let error;
  for (const url of new Set([local, english])) {
    try {
      const data = await fetchJson(url);
      if (validate(data)) return data;
      error = new Error("数据格式不匹配: " + name);
    } catch (err) {
      error = err;
    }
  }
  throw new Error("content 加载失败: " + name, { cause: error });
}

// ---- 按需翻译: 微软 Edge 免费端点(KISS Translator 同源实现,免鉴权,浏览器直连) ----
async function msTranslateTexts(texts, to) {
  if (!texts.length) return [];
  const url = "https://edge.microsoft.com/translate/translatetext?from=&to="
    + encodeURIComponent(to || "zh-Hans") + "&isEnterpriseClient=false";
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(texts),
  });
  if (!resp.ok) throw new Error("翻译服务 " + resp.status);
  const data = await resp.json();
  return data.map((item) => (item.translations || []).map((t) => t.text).join(" "));
}

let mermaidLoad = null;   // mermaid(~3MB) 按需加载: 仅页面真含图表时才拉取, 不拖慢所有详情页

function ensureMermaid() {
  if (window.mermaid) return Promise.resolve();
  if (!mermaidLoad) {
    mermaidLoad = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js";
      s.onload = resolve;
      s.onerror = reject;
      document.head.appendChild(s);
    });
  }
  return mermaidLoad;
}

async function renderMermaidBlocks(scope) {
  const blocks = [...(scope || document).querySelectorAll("pre > code.language-mermaid")];
  if (!blocks.length) return;                        // 无图表: 完全不加载
  try { await ensureMermaid(); } catch (e) { return; }   // 加载失败: 保留代码块原文
  mermaid.initialize({ startOnLoad: false, theme: "dark" });
  blocks.forEach(async (code) => {
    try {
      const id = "mmd-" + Math.random().toString(36).slice(2, 9);
      const { svg } = await mermaid.render(id, code.textContent);
      const pre = code.closest("pre");
      if (pre?.isConnected && typeof svg === "string") pre.outerHTML = svg;
    } catch (e) {
      // 图语法错误则保留代码原文展示
    }
  });
}

function initSlugMap(mods) {
  window.__slugMap = {};
  for (const m of mods) {
    if (m.slug) window.__slugMap[m.slug] = m.uniqueName;
  }
}

// 内容(简介/更新说明/README)里指向官方 mod 详情页的链接 → 改写回本站详情页
function rewriteOfficialModLinks(scope) {
  const slugMap = window.__slugMap;
  if (!slugMap) return;
  [...(scope || document).querySelectorAll("a[href]")].forEach((a) => {
    const h = a.getAttribute("href") || "";
    const m = h.match(/^https?:\/\/outerwildsmods\.com\/mods\/([^/?#]+)/);
    if (!m) return;
    const uid = slugMap[m[1]];
    if (uid) {
      a.href = "mod/" + encodeURIComponent(uid) + ".html";
      a.removeAttribute("target");
    }
  });
}

const markdownJobs = new WeakMap();
const vendorLoading = new Map();

function loadVendor(file, ready) {
  if (ready()) return Promise.resolve();
  if (!vendorLoading.has(file)) {
    const loading = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = new URL(file, vendorRoot).href;
      const finish = () => {
        clearTimeout(timer);
        if (ready()) resolve();
        else {
          script.remove();
          reject(new Error(file + " is unavailable"));
        }
      };
      const timer = setTimeout(finish, 8000);
      script.addEventListener("load", finish, { once: true });
      script.addEventListener("error", finish, { once: true });
      document.head.appendChild(script);
    }).finally(() => vendorLoading.delete(file));
    vendorLoading.set(file, loading);
  }
  return vendorLoading.get(file);
}

const hasMarked = () => typeof window.marked?.parse === "function";
const hasPurify = () => typeof window.DOMPurify?.sanitize === "function" && window.DOMPurify.isSupported;

async function renderMarkdownInto(el, md, baseUrl, breaks) {
  const job = {};
  markdownJobs.set(el, job);
  const plain = () => {
    el.classList.add("markdown-plain");
    el.textContent = md;
  };

  if (!hasMarked() || !hasPurify()) {
    plain();
    try {
      await Promise.all([
        loadVendor("marked.min.js", hasMarked),
        loadVendor("purify.min.js", hasPurify),
      ]);
    } catch {
      return;  // 不管失败原因，原文仍可读；后续渲染可再次请求。
    }
    if (!el.isConnected || markdownJobs.get(el) !== job) return;
  }

  try {
    const raw = window.marked.parse(md, { gfm: true, breaks: !!breaks });
    el.innerHTML = window.DOMPurify.sanitize(raw);
    el.classList.remove("markdown-plain");
  } catch {
    plain();
    return;
  }
  renderMermaidBlocks(el);
  // 加载失败的图(如徽章图无法访问)直接隐藏,不显示 alt 文本噪音; 懒加载避免一次性拉取大量图片
  el.querySelectorAll("img").forEach((img) => {
    img.loading = "lazy";
    img.decoding = "async";
    img.addEventListener("error", () => { img.style.visibility = "hidden"; }, { once: true });
  });
  // 相对路径图片/链接补全为 raw 绝对地址
  if (baseUrl) {
    el.querySelectorAll("img[src]").forEach((img) => {
      const s = img.getAttribute("src") || "";
      if (!/^(https?:|data:)/i.test(s) && !s.startsWith("#")) {
        img.src = baseUrl + s.replace(/^\.\//, "");
      }
    });
    el.querySelectorAll("a[href]").forEach((a) => {
      const h = a.getAttribute("href") || "";
      if (!/^(https?:|mailto:|#)/i.test(h)) {
        a.href = baseUrl + h.replace(/^\.\//, "");
        a.target = "_blank";
        a.rel = "noopener";
      }
    });
  }
  // 官方 mod 页链接改写必须在 base 补全之后,否则刚生成的本站内部链接会被前缀成 raw 地址
  rewriteOfficialModLinks(el);
}

function initPatchBlock(mod) {
  const section = document.getElementById("patch-section");
  const box = document.getElementById("patch-box");
  if (!section || !box) return;
  fetchContent("patches.json")
    .then((patches) => {
      const p = patches[mod.uniqueName];
      if (!p) { section.remove(); return; }
      section.hidden = false;
      const installBtn = p.install === "owmm" && p.uniqueName
        ? `<a class="cta" href="owmods://install-mod/${encodeURIComponent(p.uniqueName)}"
             title="${window.t ? t("detail.installHint") : "需已安装 Outer Wilds Mod Manager"}">${window.t ? t("patch.install") : "一键安装补丁"}</a>`
        : (p.url ? `<a class="cta" href="${esc(p.url)}" target="_blank" rel="noopener">${window.t ? t("patch.download") : "下载补丁"}</a>` : "");
      const manualNote = p.install === "manual"
        ? `<p class="foot-note">${window.t ? t("patch.hint") : "下载后放入 Mods 文件夹,或用 OWMM 安装 zip。"}</p>` : "";
      box.innerHTML =
        `<div><p style="margin:0 0 .4rem;">${esc(p.name || (window.t ? t("detail.patchSection") : "中文支持"))}</p>
         <div class="cta-row">${installBtn}</div>
         ${p.note ? `<p class="foot-note">${esc(p.note)}</p>` : ""}
         ${manualNote}
         <p class="foot-note">${window.t ? t("patch.note") : "补丁为社区作品,版权归作者所有。"}</p></div>`;
    })
    .catch(() => section.remove());
}

function initReleases(mod) {
  const section = document.getElementById("releases-section");
  const list = document.getElementById("releases-list");
  if (!section || !list) return;
  fetchContent("releases/" + encodeURIComponent(mod.uniqueName) + ".json")
    .then((data) => {
      const rels = (data && data.releases) || [];
      if (!rels.length) { section.remove(); return; }
      section.hidden = false;
      const SHOW = 5;
      const msCache = new Map();     // 版本索引 -> 微软即时译文(仅本次阅读,不保存)
      let currentItems = [];
      const isTranslated = (i, r) => !!(r.bodyZh || msCache.has(i));

      const allBtn = document.getElementById("releases-translate-all");
      const updateTranslateAll = () => {
        if (!allBtn) return;
        allBtn.hidden = !rels.some((r, i) => r.body && !isTranslated(i, r));
      };

      function renderItems(items) {
        currentItems = items;
        const itemHtml = (r) => {
          const gi = rels.indexOf(r);
          const done = isTranslated(gi, r);
          return `<div class="rel-item">
          <div class="rel-head">
            <a class="rel-tag" href="${esc(r.zipUrl || r.releaseUrl || "#")}" target="_blank" rel="noopener">${esc(r.tag)}</a>
            <span class="rel-meta">${esc(r.name !== r.tag ? r.name : "")} · ${esc(r.date)}</span>
            ${r.zipUrl ? `<a class="rel-zip" href="${esc(r.zipUrl)}" target="_blank" rel="noopener">zip</a>` : ""}
            ${r.body ? `<button class="chip rel-tr" data-showing="${done ? "translation" : "original"}">${done ? (window.t ? t("releases.original") : "原文") : (window.t ? t("readme.msView") : "翻译")}</button>` : ""}
          </div>
          ${r.body ? `<div class="readme rel-body"></div>` : ""}
        </div>`;
        };
        list.innerHTML = items.map(itemHtml).join("");
        [...list.querySelectorAll(".rel-item")].forEach((el, i) => {
          const r = items[i];
          const gi = rels.indexOf(r);
          const bodyEl = el.querySelector(".rel-body");
          const btn = el.querySelector(".rel-tr");
          if (!r || !r.body) return;
          renderMarkdownInto(bodyEl, msCache.get(gi) || r.bodyZh || r.body, "");
          if (btn) {
            btn.onclick = async () => {
              if (btn.classList.contains("busy")) return;
              if (btn.dataset.showing === "translation") {
                // 译文 → 英文原文
                renderMarkdownInto(bodyEl, r.body, "");
                btn.dataset.showing = "original";
                btn.textContent = (r.bodyZh || msCache.has(gi))
                  ? (window.t ? t("releases.translation") : "中文译文")
                  : (window.t ? t("readme.msView") : "翻译");
                return;
              }
              const cached = msCache.get(gi) || r.bodyZh;
              if (cached) {
                // 已有现成译文(预翻译或已即时翻译过) → 直接切回, 不重复请求机翻
                renderMarkdownInto(bodyEl, cached, "");
                btn.dataset.showing = "translation";
                btn.textContent = window.t ? t("releases.original") : "原文";
                return;
              }
              btn.classList.add("busy");
              btn.textContent = window.t ? t("readme.msLoading") : "翻译中…";
              try {
                const zh = await msTranslateTexts([r.body]);
                msCache.set(gi, zh[0] || r.body);
                renderMarkdownInto(bodyEl, zh[0] || r.body, "");
                btn.dataset.showing = "translation";
                btn.textContent = window.t ? t("releases.original") : "原文";
                updateTranslateAll();
              } catch (e) {
                btn.textContent = window.t ? t("readme.msFailed") : "翻译失败";
              } finally {
                btn.classList.remove("busy");
              }
            };
          }
        });
      }

      if (allBtn) {
        allBtn.onclick = async () => {
          if (allBtn.classList.contains("busy")) return;
          allBtn.classList.add("busy");
          const origin = window.t ? t("releases.translateAll") : "全部翻译";
          allBtn.textContent = window.t ? t("readme.msLoading") : "翻译中…";
          try {
            const todo = rels.map((r, i) => ({ r, i })).filter(({ r, i }) => r.body && !isTranslated(i, r));
            for (let s = 0; s < todo.length;) {
              const group = [];
              let glen = 0;
              while (s < todo.length && group.length < 4 && (glen === 0 || glen + todo[s].r.body.length <= 4000)) {
                group.push(todo[s]);
                glen += todo[s].r.body.length;
                s++;
              }
              const zhArr = await msTranslateTexts(group.map(({ r }) => r.body));
              group.forEach(({ r, i }, k) => {
                if (!zhArr[k]) return;
                msCache.set(i, zhArr[k]);
                const ci = currentItems.indexOf(r);
                if (ci < 0) return;
                const el = list.querySelectorAll(".rel-item")[ci];
                const bodyEl = el && el.querySelector(".rel-body");
                if (bodyEl) renderMarkdownInto(bodyEl, zhArr[k], "");
                const btn = el && el.querySelector(".rel-tr");
                if (btn) {
                  btn.dataset.showing = "translation";
                  btn.textContent = window.t ? t("releases.original") : "原文";
                }
              });
            }
            allBtn.textContent = origin;
          } catch (e) {
            allBtn.textContent = window.t ? t("readme.msFailed") : "翻译失败";
            setTimeout(() => { allBtn.textContent = origin; }, 1500);
          } finally {
            allBtn.classList.remove("busy");
            updateTranslateAll();
          }
        };
      }

      const more = rels.length > SHOW;
      renderItems(more ? rels.slice(0, SHOW) : rels);
      if (more) {
        const btn = document.createElement("button");
        btn.className = "chip";
        btn.textContent = window.t ? t("releases.showAll", { n: rels.length }) : `显示全部 ${rels.length} 个版本`;
        btn.onclick = () => { renderItems(rels); btn.remove(); };
        list.appendChild(btn);
      }
      updateTranslateAll();
    })
    .catch(() => section.remove());
}

function initComments(mod) {
  const section = document.getElementById("comments-section");
  if (!section) return;
  section.hidden = false;
  if (document.getElementById("giscus-frame") || document.querySelector("#giscus script")) return;
  const script = document.createElement("script");
  script.src = "https://giscus.app/client.js";
  script.setAttribute("data-repo", "dslsdzc/ow-mod-db");
  script.setAttribute("data-repo-id", "R_kgDOULlpLw");
  script.setAttribute("data-category", "General");
  script.setAttribute("data-category-id", "DIC_kwDOULlpL84DEuQA");
  script.setAttribute("data-mapping", "specific");
  // 与官网同款: 讨论串标题 "mod: <uniqueName>" 预建在仓库 Discussions 里
  // (GitHub 限制每日预建数;未预建的串由首位评论者自动创建,strict=0 自愈)
  script.setAttribute("data-term", "mod: " + mod.uniqueName);
  script.setAttribute("data-strict", "0");
  script.setAttribute("data-reactions-enabled", "0");
  script.setAttribute("data-emit-metadata", "1");
  script.setAttribute("data-input-position", "top");
  script.setAttribute("data-theme", "dark");
  script.setAttribute("data-lang", "zh-CN");
  script.setAttribute("crossorigin", "anonymous");
  script.async = true;
  document.getElementById("giscus").appendChild(script);
}

function collectTextNodes(root) {
  const out = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!node.nodeValue || !node.nodeValue.trim()) continue;
    const parent = node.parentElement;
    if (parent && parent.closest("pre, code")) continue;  // 代码块不翻
    out.push(node);
  }
  return out;
}

// 先渲染英文 HTML,再只翻译文本节点 —— markdown 结构/链接/图片完全不受影响
async function translateReadmeDom(root) {
  const nodes = collectTextNodes(root);
  const batches = [];
  let cur = [], curLen = 0;
  for (const node of nodes) {
    const len = node.nodeValue.length;
    if (cur.length && curLen + len > 700) { batches.push(cur); cur = []; curLen = 0; }
    cur.push(node);
    curLen += len;
  }
  if (cur.length) batches.push(cur);
  for (const batch of batches) {
    const texts = batch.map((n) => n.nodeValue);
    const zh = await msTranslateTexts(texts);
    batch.forEach((n, i) => { if (zh[i]) n.nodeValue = zh[i]; });
  }
}

function initAddons(mod, allMods) {
  const wrap = document.getElementById("addons-section");
  if (!wrap) return;
  const children = allMods.filter((m) => m.parent === mod.uniqueName && m.uniqueName !== mod.uniqueName);
  const variations = (mod.repoVariations || []).map((v) => typeof v === "string" ? { uniqueName: v } : v)
    .filter((v) => v && (v.uniqueName || v.repo || v.repoUrl || v.name));
  if (!children.length && !variations.length) { wrap.remove(); return; }
  wrap.hidden = false;
  const list = document.getElementById("addons-list");
  const shortLabel = (s) => {
    if (!s) return "";
    const t = String(s);
    const m = t.match(/^https?:\/\/(?:www\.)?github\.com\/([^/]+\/[^/]+?)\/?$/);
    return m ? m[1] : t;
  };
  const card = (m, label) => `<a class="mod-card" href="${m.uniqueName && !/^https?:/.test(m.uniqueName)
      ? "mod/" + encodeURIComponent(m.uniqueName) + ".html"
      : (esc(m.repoUrl || m.repo || "#"))}" target="${m.uniqueName && !/^https?:/.test(m.uniqueName) ? "" : "_blank"}" rel="noopener">
      <div><h3>${esc(label || m.name || shortLabel(m.repo || m.repoUrl || m.uniqueName) || m.uniqueName)}</h3>
      <div class="meta">${esc(shortLabel(m.repo || m.repoUrl || m.uniqueName) || "")}</div></div></a>`;
  const html = [];
  for (const c of children) html.push(card(c, c.name || c.uniqueName));
  for (const v of variations) {
    html.push(card(v, v.name || shortLabel(v.uniqueName) || shortLabel(v.repo || v.repoUrl)));
  }
  list.innerHTML = `<div class="grid">${html.join("")}</div>`;
}

function arrangeReadmeHeader(content, mod) {
  const lead = content.firstElementChild;
  if (lead?.tagName !== "P" || lead.textContent.trim()) return;
  const badges = [];
  for (const node of lead.children) {
    const img = node.matches("img") ? node : node.matches("a") && node.childNodes.length === 1
      ? node.querySelector(":scope > img") : null;
    const src = img && publicUrl(img.src);
    if (!src) continue;
    const url = new URL(src);
    if (url.protocol === "https:" && url.hostname === "img.shields.io") badges.push(node);
    else if (mod.uniqueName === "Alek.OWML" && url.hostname === "raw.githubusercontent.com"
      && /^\/(?:ow-mods|amazingalek)\/owml\/[^/]+\/owmllogo\.png$/i.test(url.pathname)) {
      // OWML's catalog cover and README header use the same artwork.
      node.classList.add("readme-repeated-cover");
    }
  }
  if (badges.length) {
    const row = document.createElement("div");
    row.className = "readme-intro-badges";
    row.append(...badges);
    lead.after(row);
  }
  if (lead.children.length === 1 && lead.firstElementChild.classList.contains("readme-repeated-cover")) {
    lead.classList.add("readme-repeated-cover");
  } else if (!lead.children.length) {
    lead.remove();
  }
}

function initReadme(mod) {
  const section = document.getElementById("readme-section");
  if (!section || !mod.readmeDownloadUrl) return;
  section.hidden = false;
  const actions = document.getElementById("readme-actions");
  const content = document.getElementById("readme-content");
  const setHint = (text) => {
    // 只更新提示文字, 不清空容器(否则会把旁边注入的按钮一起销毁)
    let h = actions.querySelector("span.hint");
    if (!h) {
      h = document.createElement("span");
      h.className = "hint";
      actions.prepend(h);
    }
    h.textContent = text;
  };
  const baseUrl = mod.readmeDownloadUrl.slice(0, mod.readmeDownloadUrl.lastIndexOf("/") + 1);

  async function fetchEn() {
    const resp = await fetch(mod.readmeDownloadUrl);
    if (!resp.ok) throw new Error("README 抓取失败 " + resp.status);
    return resp.text();
  }

  async function showMd(md) {
    await renderMarkdownInto(content, md, baseUrl);
    if (content.isConnected) arrangeReadmeHeader(content, mod);
  }

  (async () => {
    try {
      const [readmes, licenses] = await Promise.all([
        fetchContent("readmes.json").catch(() => ({})),
        fetchContent("licenses.json").catch(() => ({})),
      ]);
      const zh = readmes[mod.uniqueName];
      const lic = licenses[mod.uniqueName] || "";
      const permissive = ["MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC",
                          "Unlicense", "0BSD", "MIT-0", "MPL-2.0"].includes(lic);

      if (zh && zh.zh) {
        setHint(window.t ? t("readme.aiNote", { lic }) : "译文由 AI 生成 · 原文版权归作者所有 · " + lic);
        showMd(zh.zh);
        // 两个显式按钮互相切换(比单按钮改文字更可靠,无状态残留)
        const zhBtn = document.createElement("button");
        zhBtn.textContent = window.t ? t("readme.backTranslation") : "回到中文译文";
        zhBtn.hidden = true;
        const enBtn = document.createElement("button");
        enBtn.textContent = window.t ? t("readme.viewOriginal") : "查看英文原文";
        const setActive = (zhActive) => {
          zhBtn.hidden = zhActive;    // 译文态: 隐藏"回到译文", 显示"查看原文"
          enBtn.hidden = !zhActive;
        };
        zhBtn.onclick = () => {
          showMd(zh.zh);
          setHint(window.t ? t("readme.aiNote", { lic }) : "译文由 AI 生成 · 原文版权归作者所有 · " + lic);
          setActive(true);
        };
        enBtn.onclick = async () => {
          if (enBtn.classList.contains("busy")) return;
          enBtn.classList.add("busy");
          try {
            showMd(await fetchEn());
            setHint(window.t ? t("readme.originalNote") : "英文原文 · 原文版权归作者所有");
            setActive(false);
          } catch (e) { setHint((window.t ? t("readme.loadFailed") : "加载失败:") + e.message); }
          finally { enBtn.classList.remove("busy"); }
        };
        actions.prepend(enBtn);
        actions.prepend(zhBtn);
        return;
      }
      // 无预翻译: 拉英文原文展示
      const md = await fetchEn();
      const addMsButton = (hintBase) => {
        const btn = document.createElement("button");
        btn.dataset.showing = "original";
        btn.textContent = window.t ? t("readme.msView") : "翻译";
        btn.onclick = async () => {
          if (btn.classList.contains("busy")) return;
          if (btn.dataset.showing === "translated") {
            // 当前显示微软翻译 → 切回英文原文
            showMd(md);
            setHint(window.t ? t("readme.originalNote") : "英文原文 · 原文版权归作者所有");
            btn.dataset.showing = "original";
            btn.textContent = window.t ? t("readme.msView") : "翻译";
            return;
          }
          btn.classList.add("busy");
          btn.textContent = window.t ? t("readme.msLoading") : "翻译中…";
          try {
            // 先渲染英文 HTML(链接/图片/代码块保持原样),再只翻译可见文本
            await showMd(md);
            await translateReadmeDom(content);
            setHint(window.t ? t("readme.msResult", { base: hintBase }) : "即时翻译结果 · " + hintBase);
            btn.dataset.showing = "translated";
            btn.textContent = window.t ? t("readme.viewOriginal") : "查看英文原文";
          } catch (e) {
            setHint(window.t ? t("readme.msFailedMsg", { msg: e.message }) : "翻译失败:" + e.message + " (可换用浏览器自带翻译)");
            btn.dataset.showing = "original";
            btn.textContent = window.t ? t("readme.msView") : "翻译";
          } finally {
            btn.classList.remove("busy");
          }
        };
        actions.prepend(btn);
      };
      if (permissive) {
        setHint(window.t ? t("readme.msHint", { lic }) : lic + " 许可 · 译文生成中,可用「翻译」即时浏览(不保存)");
        showMd(md);
        addMsButton(window.t ? t("readme.msOnlyOnce") : "仅本次查看,不保存");
      } else {
        // 非开放许可(AGPL/GPL/无): 尊重版权不预翻不保存;
        // 但用户即时浏览性翻译等同于浏览器翻译,仍提供按钮
        setHint(window.t
          ? t("readme.noLicenseHint", { lic: lic === "none" ? t("readme.licenseNone") : lic })
          : "仓库许可为 " + (lic === "none" ? "未声明(保留所有权利)" : lic)
            + ",未保存译文;下方按钮为即时翻译,仅供本次阅读、不保存");
        showMd(md);
        addMsButton(window.t ? t("readme.msCopyright") : "原文版权归作者所有 · 仅本次阅读,不保存");
      }
    } catch (e) {
      setHint((window.t ? t("readme.fetchFailed") : "README 加载失败:") + e.message);
    }
  })();
}

function initShare(mod) {
  const btn = document.getElementById("share-btn");
  if (!btn) return;
  const label = btn.textContent;
  btn.addEventListener("click", async () => {
    const address = new URL(location.href);
    address.hash = "";
    address.searchParams.delete("catalog");
    const url = address.href;
    const title = `${mod.name} — ${window.t ? t("site.name") : "星际拓荒 MOD 数据库"}`;
    if (navigator.share) {
      try { await navigator.share({ title, url }); return; } catch (e) { /* 取消或失败则走复制 */ }
    }
    try {
      await navigator.clipboard.writeText(url);
      btn.textContent = window.t ? t("detail.copied") : "已复制链接";
      setTimeout(() => { btn.textContent = label; }, 2000);
    } catch (e) {
      window.prompt(window.t ? t("detail.share") : "分享", url);
    }
  });
}

// ---- 下载趋势(页面末尾): 滚动到视口时才按需拉官方统计 API, 失败优雅降级 ----
function trendChartHtml(rows) {
  const pts = rows
    .filter((r) => r && typeof r.DownloadCount === "number" && typeof r.UnixTimestamp === "number")
    .sort((a, b) => a.UnixTimestamp - b.UnixTimestamp);
  const W = 720, H = 220, PL = 10, PR = 10, PT = 16, PB = 22;
  const xs = pts.map((p) => p.UnixTimestamp);
  const ys = pts.map((p) => p.DownloadCount);
  const x0 = xs[0], x1 = xs[xs.length - 1];
  const y0 = Math.min(...ys), y1 = Math.max(...ys);
  const sx = (t) => PL + (t - x0) / Math.max(1, x1 - x0) * (W - PL - PR);
  const sy = (v) => PT + (1 - (v - y0) / Math.max(1, y1 - y0)) * (H - PT - PB);
  const step = Math.max(1, Math.ceil(pts.length / 160));
  const sampled = pts.filter((_, i) => i % step === 0 || i === pts.length - 1);
  const line = sampled.map((p) => `${sx(p.UnixTimestamp).toFixed(1)},${sy(p.DownloadCount).toFixed(1)}`).join(" ");
  const first = sampled[0], last = sampled[sampled.length - 1];
  const area = `${sx(first.UnixTimestamp).toFixed(1)},${H - PB} ${line} ${sx(last.UnixTimestamp).toFixed(1)},${H - PB}`;
  const fmtDate = (t) => new Date(t * 1000).toISOString().slice(0, 10);
  const fmtNum = (v) => (v >= 10000 ? Math.round(v / 1000) + "k" : String(v));
  const html = `
    <svg class="trend-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${window.t ? t("trend.title") : "下载趋势"}">
      <defs><linearGradient id="trend-fill" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#ff9c86" stop-opacity="0.32"/>
        <stop offset="100%" stop-color="#ff9c86" stop-opacity="0.02"/>
      </linearGradient></defs>
      <polygon fill="url(#trend-fill)" points="${area}"/>
      <polyline fill="none" stroke="#ff9c86" stroke-width="2" points="${line}"/>
      <circle cx="${sx(last.UnixTimestamp).toFixed(1)}" cy="${sy(last.DownloadCount).toFixed(1)}" r="3" fill="#ff9c86"/>
      <text x="${PL}" y="${H - 6}" class="trend-axis">${fmtDate(first.UnixTimestamp)}</text>
      <text x="${W - PR}" y="${H - 6}" class="trend-axis" text-anchor="end">${fmtDate(last.UnixTimestamp)}</text>
      <text x="${W - PR}" y="${PT + 10}" class="trend-axis" text-anchor="end">${fmtNum(last.DownloadCount)}</text>
    </svg>
    <p class="trend-src">${window.t ? t("trend.source") : "数据来自 outerwildsmods.com"}</p>`;
  return { html, pts, geo: { W, H, PL, PR, PT, PB, x0, x1, sx, sy } };
}

function setupTrendInteractions(box, pts, geo) {
  const svg = box.querySelector("svg");
  if (!svg || !pts.length) return;
  const NS = "http://www.w3.org/2000/svg";
  const guide = document.createElementNS(NS, "line");
  guide.setAttribute("class", "trend-guide");
  guide.setAttribute("y1", geo.PT);
  guide.setAttribute("y2", geo.H - geo.PB);
  guide.style.display = "none";
  const dot = document.createElementNS(NS, "circle");
  dot.setAttribute("class", "trend-dot");
  dot.setAttribute("r", "4");
  dot.style.display = "none";
  svg.appendChild(guide);
  svg.appendChild(dot);
  const tip = document.createElement("div");
  tip.className = "trend-tip";
  tip.hidden = true;
  box.appendChild(tip);

  const fmtNum = (v) => Number(v).toLocaleString("en-US");
  const fmtDate = (t) => new Date(t * 1000).toISOString().slice(0, 10);
  let hideTimer = 0;
  const hide = () => {
    guide.style.display = "none";
    dot.style.display = "none";
    tip.hidden = true;
  };
  const scheduleHide = () => {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(hide, 1400);
  };
  const show = (clientX) => {
    clearTimeout(hideTimer);
    const rect = svg.getBoundingClientRect();
    if (!rect.width) return;
    const k = geo.W / rect.width;   // 屏幕像素 -> SVG 坐标
    const gx = Math.min(Math.max((clientX - rect.left) * k, geo.PL), geo.W - geo.PR);
    const when = geo.x0 + (gx - geo.PL) / (geo.W - geo.PL - geo.PR) * (geo.x1 - geo.x0);
    let lo = 0, hi = pts.length - 1;   // 二分找最近时间点
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (pts[mid].UnixTimestamp <= when) lo = mid; else hi = mid;
    }
    const p = Math.abs(pts[lo].UnixTimestamp - when) <= Math.abs(pts[hi].UnixTimestamp - when) ? pts[lo] : pts[hi];
    const px = geo.sx(p.UnixTimestamp), py = geo.sy(p.DownloadCount);
    guide.setAttribute("x1", px);
    guide.setAttribute("x2", px);
    guide.style.display = "";
    dot.setAttribute("cx", px);
    dot.setAttribute("cy", py);
    dot.style.display = "";
    tip.innerHTML = `<b>${fmtDate(p.UnixTimestamp)}</b><span>${window.t ? t("meta.downloads", { n: fmtNum(p.DownloadCount) }) : fmtNum(p.DownloadCount) + " 次下载"}</span>`;
    tip.hidden = false;
    const pxScreen = px / k;
    const half = tip.offsetWidth / 2;
    const left = Math.min(Math.max(pxScreen, half + 2), rect.width - half - 2);
    tip.style.left = left + "px";
    tip.style.top = (py / k - 10) + "px";
  };

  svg.addEventListener("pointerdown", (e) => show(e.clientX));
  svg.addEventListener("pointermove", (e) => {
    if (e.pointerType === "mouse" || e.buttons) show(e.clientX);
  });
  svg.addEventListener("pointerup", scheduleHide);
  svg.addEventListener("pointercancel", scheduleHide);
  svg.addEventListener("pointerleave", (e) => {
    if (e.pointerType === "mouse") hide(); else scheduleHide();
  });
}

let trendIO = null;   // 趋势懒加载观察器单例: 导航重建时先断开旧的, 防累积

function initTrend(mod) {
  const section = document.getElementById("trend-section");
  const box = document.getElementById("trend-chart");
  if (!section || !box) return;
  const fallback = () => {
    const link = mod.slug
      ? ` · <a class="link" href="https://outerwildsmods.com/mods/${encodeURIComponent(mod.slug)}/downloads/#downloads" target="_blank" rel="noopener">${window.t ? t("trend.viewOnOfficial") : "在官方站查看"}</a>`
      : "";
    box.innerHTML = `<p class="placeholder">${window.t ? t("trend.failed") : "趋势数据暂时无法获取"}${link}</p>`;
  };
  const noData = () => {
    // 新上传的 MOD 官方统计尚未积累历史(返回空数组/404), 属正常现象
    box.innerHTML = `<p class="placeholder">${window.t ? t("trend.noData") : "该 MOD 暂无趋势数据"}</p>`;
  };
  let started = false;
  const load = async () => {
    if (started) return;
    started = true;
    try {
      const url = `https://outerwildsmods.com/api/${encodeURIComponent(mod.uniqueName)}/downloads.json`;
      const resp = await fetch(url, { mode: "cors" });
      if (resp.status === 404) { noData(); return; }   // 统计服务暂无此 MOD 记录
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const rows = await resp.json();
      if (!Array.isArray(rows) || rows.length < 2) { noData(); return; }   // 历史数据尚未积累
      const chart = trendChartHtml(rows);
      box.innerHTML = chart.html;
      setupTrendInteractions(box, chart.pts, chart.geo);
    } catch (e) {
      fallback();
    }
  };
  if (trendIO) { trendIO.disconnect(); trendIO = null; }
  if ("IntersectionObserver" in window) {
    trendIO = new IntersectionObserver((entries) => {
      if (entries.some((en) => en.isIntersecting)) {
        trendIO.disconnect();
        trendIO = null;
        load();
      }
    }, { rootMargin: "300px 0px" });
    trendIO.observe(section);
  } else {
    load();
  }
}

function installSummary(mod, mods) {
  const facts = mod.facts || {};
  const names = new Map(mods.map((m) => [m.uniqueName, m.name]));
  const modLinks = (ids) => (ids || []).map((id) => names.has(id)
    ? `<a class="link" href="mod/${encodeURIComponent(id)}.html">${esc(names.get(id))}</a>`
    : esc(id)).join(" · ");
  const manifest = publicUrl(facts.manifestSource);
  const languageSource = publicUrl(facts.languageSource);
  const sourceLink = (url, key) => url
    ? `<a class="link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${t(key)}</a>` : "";
  const zip = publicUrl(mod.downloadUrl);
  return `<section class="install-summary" aria-labelledby="install-heading">
    <h2 id="install-heading">${t("catalog.compatibility")}</h2>
    <ul class="catalog-badges">
      <li>${t(modHasDlc(mod) ? "catalog.dlcRequired" : "catalog.dlcUnmarked")}</li>
      <li>${t(verifiedChinese(mod) ? "catalog.zhConfirmed" : "catalog.languageUnknown")}</li>
    </ul>
    ${manifest ? `<div class="install-facts">
      <p>${facts.owml ? esc(t("catalog.owml", { v: facts.owml })) : ""}</p>
      <p>${facts.dependencies?.length ? `<strong>${t("catalog.deps")}：</strong>${modLinks(facts.dependencies)}` : t("catalog.noDeps")}</p>
      ${facts.conflicts?.length ? `<p><strong>${t("catalog.conflicts")}：</strong>${modLinks(facts.conflicts)}</p>` : ""}
    </div>` : `<p class="catalog-note">${t("catalog.requirementsUnknown")}</p>`}
    <div class="catalog-shortcuts">${sourceLink(manifest, "catalog.manifest")}${sourceLink(languageSource, "catalog.languageSource")}</div>
    <div class="buttons">
      <a href="owmods://install-mod/${encodeURIComponent(mod.uniqueName)}">${t("detail.install")}</a>
      ${zip ? `<a class="secondary" href="${esc(zip)}" target="_blank" rel="noopener noreferrer">${t("detail.downloadZip")}${mod.version ? ` (v${esc(mod.version)})` : ""}</a>` : ""}
      <a class="secondary" href="mod-manager.html">${t("catalog.getManager")}</a>
    </div>
    <p class="catalog-note">${t("catalog.installHelp")}${zip ? "" : " " + t("catalog.installUnavailable")}</p>
  </section>`;
}

function renderDetail(mods) {
  const params = new URLSearchParams(location.search);
  const pathHit = location.pathname.match(/\/mod\/([^/]+)\.html$/);
  const uniqueName = pathHit ? decodeURIComponent(pathHit[1]) : params.get("uniqueName");
  const mod = mods.find((m) => m.uniqueName === uniqueName);
  const main = document.getElementById("detail");
  if (!main) return;
  if (!mod) {
    main.innerHTML = `<p class="placeholder">${window.t ? t("detail.notFound") : "未找到该 MOD,"}<a class="link" href="mods.html">${window.t ? t("detail.backList") : "返回列表"}</a></p>`;
    document.title = (window.t ? t("detail.notFoundTitle") : "未找到") + " — " + (window.t ? t("site.name") : "星际拓荒 MOD 数据库");
    return;
  }
  document.title = mod.name + " — " + (window.t ? t("site.name") : "星际拓荒 MOD 数据库");
  const thumb = thumbUrl(mod);
  const repoParts = (mod.repo || "").split("/");
  const reportBody = `MOD: ${mod.name} (${mod.uniqueName})\n页面: ${location.href}\n\n## 问题描述\n\n(哪里的翻译有问题? 原文是什么?)\n\n## 建议译法\n\n(可选)\n`;
  const reportUrl = "https://github.com/dslsdzc/ow-mod-db/issues/new?template=translation.md&title="
    + encodeURIComponent(`[翻译] ${mod.name} (${mod.uniqueName})`)
    + "&body=" + encodeURIComponent(reportBody);
  const repoOwner = repoParts.length >= 2 ? (repoParts[repoParts.length - 2] || "") : "";
  const releaseDate = (mod.latestReleaseDate || "").slice(0, 10);
  const releaseVersion = mod.version ? String(mod.version).replace(/^v?/i, "v") : "";
  main.innerHTML = `
    <div class="detail">
      <a class="link catalog-back" href="${esc(catalogBackHref())}">← ${t("detail.backList")}</a>
      <h1>${esc(mod.name)}</h1>
      <div class="meta">${repoOwner ? `<a class="link" href="https://github.com/${esc(repoOwner)}" target="_blank" rel="noopener">@${esc(repoOwner)}</a>` : esc(mod.authorDisplay)} · ${t("meta.downloads", { n: mod.downloadCount })}</div>
      <div class="detail-layout">
        <div class="detail-cover-slot">
          ${thumb
            ? `<span class="thumb-box detail-thumb" id="hero-thumb"><img src="${esc(thumb)}" alt="" fetchpriority="high" decoding="async"></span>`
            : `<span class="thumb-box detail-thumb ph-thumb" style="background-image:url('png/21to9.webp')"><span class="ph-text">${esc(mod.name || mod.uniqueName)}</span></span>`}
        </div>
        <aside class="detail-sidebar" aria-label="${esc(t("detail.releaseSidebar"))}">
          ${releaseVersion || releaseDate ? `<section class="detail-current-release">
            <h2>${t("detail.currentRelease")}</h2>
            <div>${releaseVersion ? `<strong>${esc(releaseVersion)}</strong>` : ""}
              ${releaseDate ? `<time datetime="${esc(releaseDate)}">${esc(releaseDate)}</time>` : ""}</div>
          </section>` : ""}
          ${installSummary(mod, mods)}
          <details class="section" id="releases-section" hidden open>
            <summary>${t("detail.releaseHistory")}</summary>
            <button id="releases-translate-all" class="chip" hidden>${t("releases.translateAll")}</button>
            <div id="releases-list"></div>
          </details>
        </aside>
        <div class="detail-content">
      <div class="buttons-links">
        ${mod.repo ? `<a href="${esc(mod.repo)}" target="_blank" rel="noopener">${window.t ? t("detail.repoLink") : "源代码仓库"}</a>` : ""}
        <button type="button" id="share-btn">${window.t ? t("detail.share") : "分享"}</button>
        <a href="${reportUrl}" target="_blank" rel="noopener">${window.t ? t("detail.reportIssue") : "报告翻译问题"}</a>
      </div>
      ${mod.description ? `<div class="section"><h3>${window.t ? t("detail.desc") : "简介"}</h3><div class="readme" id="desc-md"></div></div>` : ""}
      ${mod.latestReleaseDescription ? `<div class="section"><h3>${window.t ? t("detail.latestRelease") : "最新版本更新说明"}</h3><div class="readme" id="release-md"></div></div>` : ""}
      <section class="section readme-panel" id="readme-section" aria-labelledby="readme-title" hidden>
        <header class="readme-toolbar">
          <h3 id="readme-title">README</h3>
          <div class="readme-actions" id="readme-actions"></div>
        </header>
        <div class="readme" id="readme-content"></div>
      </section>
      <div class="section" id="addons-section" hidden>
        <h3>${window.t ? t("detail.addons") : "附属与变体"}</h3>
        <div id="addons-list"></div>
      </div>
      <div class="section" id="patch-section" hidden>
        <h3>${window.t ? t("detail.patchSection") : "中文支持"}</h3>
        <div id="patch-box"></div>
      </div>
      <div class="section" id="comments-section" hidden>
        <h3>${window.t ? t("detail.comments") : "讨论区"}</h3>
        <div class="readme-actions"><span class="hint">${window.t ? t("detail.commentsHint") : "评论由 GitHub Discussions 驱动 · 英文评论可用浏览器自带翻译阅读"}</span></div>
        <div id="giscus"></div>
      </div>
      <div class="section" id="trend-section">
        <h3>${window.t ? t("trend.title") : "下载趋势"}</h3>
        <div id="trend-chart"><p class="placeholder">${window.t ? t("trend.loading") : "加载趋势中…"}</p></div>
      </div>
        </div>
      </div>
    </div>`;
  const hero = document.getElementById("hero-thumb");
  if (hero) setupThumbBox(hero);
  const descEl = document.getElementById("desc-md");
  if (descEl && mod.description) renderMarkdownInto(descEl, normLines(mod.description), "", true);
  const relEl = document.getElementById("release-md");
  if (relEl && mod.latestReleaseDescription) {
    renderMarkdownInto(relEl, normLines(mod.latestReleaseDescription), "", true);
  }
  initReadme(mod);
  initAddons(mod, mods);
  initReleases(mod);
  initPatchBlock(mod);
  initComments(mod);
  initShare(mod);
  initTrend(mod);
}

function initToTop(signal) {
  const old = document.getElementById("to-top");
  if (old) old.remove();   // Turbo 快照可能带旧按钮: 移除重建, 保证监听绑定到新节点
  const btn = document.createElement("button");
  btn.id = "to-top";
  btn.className = "to-top";
  btn.title = window.t ? t("backTop") : "回到顶部";
  btn.type = "button";
  btn.setAttribute("aria-label", window.t ? t("backTop") : "回到顶部");
  btn.innerHTML =
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 8l-6 6 1.41 1.41L12 10.83l4.59 4.58L18 14z"/></svg>';
  const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  btn.addEventListener("click", () => {
    window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
    btn.blur();
  });
  let ticking = false;
  const update = () => {
    ticking = false;
    btn.classList.toggle("show", window.scrollY > 320);
  };
  window.addEventListener("scroll", () => {
    if (!ticking) { ticking = true; requestAnimationFrame(update); }
  }, { passive: true, signal });
  document.body.appendChild(btn);
}

// ---- 缩略图本地缓存(Service Worker): 回访时图片秒出; 不支持或注册失败则静默跳过 ----
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  });
}

// ---- Turbo 生命周期: 首次加载与每次"无刷新导航"后, 都按当前页面重新初始化 ----
// (turbo:load 首次也会派发, 所以无需另挂 DOMContentLoaded; Turbo 缺失时走兜底)
let bootAbort = null;     // 清理上一页面挂在 window 上的监听
let bootSeq = 0;          // 快速连续导航时放弃过期的初始化
let modsDataCache = null; // 数据跨导航复用, 无刷新切页不再重复拉取

async function boot() {
  syncBrowserViewport();
  const seq = ++bootSeq;
  if (bootAbort) bootAbort.abort();
  stopLazyThumbs();
  bootAbort = new AbortController();
  if (trendIO) { trendIO.disconnect(); trendIO = null; }
  initToTop(bootAbort.signal);
  initLayoutPreference();
  try {
    if (!modsDataCache) modsDataCache = await loadMods();
    if (seq !== bootSeq) return;             // 期间又发生了新导航: 放弃本次初始化
    const data = modsDataCache;
    const mods = data.mods || [];
    const meta = data.meta || {};
    initSlugMap(mods);
    const syncInfo = document.getElementById("sync-info");
    if (syncInfo && meta.generatedAt) {
      const ts = String(meta.generatedAt).replace("T", " ").slice(0, 16);
      syncInfo.textContent = window.t
        ? t("home.syncInfo", { t: ts, done: meta.zhDescriptions, total: meta.mods })
        : `数据同步于 ${ts} UTC · ${meta.zhDescriptions}/${meta.mods} 个简介已汉化`;
    }
    if (document.getElementById("featured")) renderHome(mods);
    else if (document.getElementById("jams")) renderJams(mods, bootAbort.signal);
    else if (document.getElementById("mod-grid")) renderList(mods);
    else renderDetail(mods);
  } catch (err) {
    if (seq !== bootSeq) return;  // 较早的请求失败也不能覆盖新页面。
    const target = document.getElementById("detail")
      || document.getElementById("mod-grid")
      || document.getElementById("featured")
      || document.getElementById("jams");
    if (target && !target.querySelector(".catalog-error")) {
      const failure = document.createElement("p");
      failure.className = "placeholder catalog-error";
      failure.setAttribute("role", "alert");
      failure.append(t("catalog.loadFailed") + " ");
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "chip";
      retry.textContent = t("catalog.retry");
      retry.onclick = () => { failure.remove(); boot(); };
      failure.append(retry);
      target.prepend(failure);
    }
  }
}

document.addEventListener("turbo:load", boot);
document.addEventListener("DOMContentLoaded", () => { if (!window.Turbo) boot(); });   // Turbo 缺席时保持传统加载

// 快照清理: 动态注入的内容不进 Turbo 页面缓存, 避免返回时重复/残留
document.addEventListener("turbo:before-cache", () => {
  stopLazyThumbs();
  const tt = document.getElementById("to-top");
  if (tt) tt.remove();
  document.getElementById("layout-preference")?.remove();
  const g = document.getElementById("giscus");
  if (g) g.innerHTML = "";
});
