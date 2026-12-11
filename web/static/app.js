(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  const GROUPS = [
    { key: "sites", filter: "site", title: "来源站点", type: "site" },
    { key: "categories", filter: "category", title: "内容主题" },
    { key: "roles", filter: "role", title: "角色", collapsed: true },
    { key: "scenes", filter: "scene", title: "剧情 / 场景", collapsed: true },
    { key: "props", filter: "prop", title: "道具 / 触发物", collapsed: true },
    { key: "languages", filter: "language", title: "语言" },
    { key: "media", filter: "media", title: "内容形式" },
    { key: "regions", filter: "region", title: "地区" },
    { key: "platforms", filter: "platform", title: "平台", collapsed: true },
    { key: "access", filter: "access", title: "获取方式", collapsed: true },
    { key: "durations", filter: "duration", title: "时长", collapsed: true },
  ];

  const FILTER_KEYS = GROUPS.map((group) => group.filter);
  const MEDIA_LABEL = { video: "视频", audio: "音频", author: "作者" };
  const VALUE_LABELS = {
    language: { zh: "中文", ja: "日语", ko: "韩语", en: "英语", other: "其他" },
    region: { cn: "国内", overseas: "海外", unknown: "未知" },
    media: { video: "视频", audio: "音频", author: "作者" },
    access: { free: "免费", member: "会员限定", unknown: "未知" },
    duration: { short: "15 分钟内", mid: "15–30 分钟", long: "30–60 分钟", epic: "60 分钟以上" },
  };

  const state = {
    q: "",
    kind: "",
    fav: false,
    sort: "smart",
    sets: Object.fromEntries(FILTER_KEYS.map((key) => [key, new Set()])),
    labels: Object.fromEntries(FILTER_KEYS.map((key) => [key, new Map()])),
    requestSeq: 0,
    page: 1,
    perPage: 48,
    items: [],
    total: 0,
    hasMore: false,
    loading: false,
    refreshing: false,
    facets: null,
    siteMap: {},
    lastSync: "",
    collapsed: {},
    abort: null,
  };

  const els = {
    grid: $("#grid"),
    empty: $("#empty"),
    filters: $("#filters"),
    active: $("#activeFilters"),
    search: $("#searchInput"),
    searchClear: $("#searchClear"),
    summary: $("#resultSummary"),
    hint: $("#resultHint"),
    loadWrap: $("#loadWrap"),
    loadMore: $("#loadMore"),
    endNote: $("#endNote"),
    sentinel: $("#sentinel"),
    sort: $("#sortSelect"),
    statTotal: $("#statTotal"),
    statAuthors: $("#statAuthors"),
    statSites: $("#statSites"),
    navAll: $("#navAll"),
    navWork: $("#navWork"),
    navAuthor: $("#navAuthor"),
    navFav: $("#navFav"),
    syncDot: $("#syncDot"),
    syncText: $("#syncText"),
    toast: $("#toast"),
  };

  const nf = new Intl.NumberFormat("zh-CN");
  let searchTimer = null;
  let toastTimer = null;
  let statusTimer = null;
  let autoSyncStarted = false;
  let loadObserver = null;

  /* ---------------------------------------------------------------- helpers */

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }

  function attr(value) {
    return esc(value).replace(/`/g, "&#96;");
  }

  function safeColor(value) {
    return /^#[0-9a-f]{3,8}$/i.test(value || "") ? value : "#b99cff";
  }

  function escapeRegExp(value) {
    return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function highlight(text, query) {
    const safe = esc(text);
    if (!query) return safe;
    try {
      return safe.replace(new RegExp(`(${escapeRegExp(query)})`, "gi"), "<mark>$1</mark>");
    } catch {
      return safe;
    }
  }

  function fmtNum(value) {
    return nf.format(Number(value) || 0);
  }

  function fmtDuration(seconds) {
    if (!seconds || seconds <= 0) return "";
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = Math.floor(seconds % 60);
    if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function fmtDate(value) {
    if (!value) return "";
    return value.slice(0, 10).replace(/-/g, ".");
  }

  function toast(message, ms = 2400) {
    if (!els.toast) return;
    els.toast.textContent = message;
    els.toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => els.toast.classList.remove("show"), ms);
  }

  function selectedCount() {
    return FILTER_KEYS.reduce((sum, key) => sum + state.sets[key].size, 0);
  }

  function labelFor(filter, value) {
    return state.labels[filter]?.get(value) || VALUE_LABELS[filter]?.[value] || value;
  }

  /* --------------------------------------------------------------- bootstrap */

  async function init() {
    applyTheme(localStorage.getItem("asmr-theme") || "dark", false);
    applyPrivacy(localStorage.getItem("asmr-privacy") === "1", false);

    bindEvents();
    renderSkeleton();

    try {
      const meta = await fetchJSON("/api/meta");
      state.lastSync = meta.last_sync || "";
      const versionTag = $("#appVersion");
      if (versionTag && meta.version) versionTag.textContent = `v${meta.version}`;
      state.siteMap = Object.fromEntries(
        (meta.sites || []).map((site) => [site.key, { ...site, label: site.label || site.name }])
      );
      setSyncStatus(meta);
      if (meta.syncing) {
        state.refreshing = true;
        updateRefreshButtons();
        pollStatus();
      } else if (meta.needs_sync) {
        startRefresh(true);
      }
    } catch (error) {
      console.warn(error);
    }

    await fetchItems(true);
    setupInfiniteScroll();
  }

  /* ------------------------------------------------------------------- fetch */

  function buildParams(page) {
    const params = new URLSearchParams();
    if (state.q) params.set("q", state.q);
    if (state.kind) params.set("kind", state.kind);
    if (state.fav) params.set("fav", "1");
    if (state.sort) params.set("sort", state.sort);
    params.set("page", String(page));
    params.set("per_page", String(state.perPage));
    for (const key of FILTER_KEYS) {
      const values = [...state.sets[key]];
      if (values.length) params.set(key, values.join(","));
    }
    return params;
  }

  async function fetchItems(reset) {
    if (!reset && state.loading) return;
    if (reset) {
      state.page = 1;
      state.abort?.abort();
      state.abort = new AbortController();
      renderSkeleton();
      els.empty.hidden = true;
    }
    const seq = ++state.requestSeq;
    state.loading = true;
    els.loadMore.disabled = true;
    if (!reset) els.loadMore.textContent = "正在加载…";

    const requestController = reset ? state.abort : null;
    try {
      const response = await fetch(`/api/items?${buildParams(state.page)}`, {
        signal: requestController?.signal,
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      if (seq !== state.requestSeq) return;

      state.items = reset ? data.items : state.items.concat(data.items);
      state.total = data.total;
      state.hasMore = data.has_more;
      state.facets = data.facets;
      state.labels = Object.fromEntries(FILTER_KEYS.map((key) => [key, new Map()]));
      for (const group of GROUPS) {
        for (const facet of data.facets[group.key] || []) {
          state.labels[group.filter].set(facet.value, facet.label);
        }
      }
      updateFacetLabels(data.facets);
      renderItems(reset);
      renderFilters();
      renderNav();
      renderStats();
      renderActiveFilters();
      renderResultSummary();
      updateLoadState();
      els.empty.hidden = state.items.length > 0;
    } catch (error) {
      if (error.name === "AbortError") return;
      console.error(error);
      if (reset && !state.items.length) {
        els.grid.innerHTML = "";
        els.empty.hidden = false;
      }
      toast("读取失败了，稍后再试一次");
    } finally {
      if (seq === state.requestSeq) {
        state.loading = false;
        els.loadMore.disabled = false;
        els.loadMore.textContent = "加载更多";
      }
    }
  }

  function updateFacetLabels(facets) {
    // Persist site colours/labels for card badges; facets are authoritative.
    for (const site of facets.sites || []) {
      state.siteMap[site.value] = {
        ...(state.siteMap[site.value] || {}),
        key: site.value,
        label: site.label,
        color: site.color,
      };
    }
  }

  async function fetchJSON(url, options) {
    const response = await fetch(url, options);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  /* ------------------------------------------------------------------ cards */

  function renderSkeleton() {
    const count = 10;
    els.grid.innerHTML = Array.from({ length: count }, () => `
      <div class="skeleton" aria-hidden="true">
        <div class="sk-cover"></div>
        <div class="sk-body">
          <div class="sk-line"></div>
          <div class="sk-line short"></div>
          <div class="sk-line tiny"></div>
        </div>
      </div>`).join("");
  }

  function renderItems(reset) {
    if (!state.items.length) {
      els.grid.innerHTML = "";
      return;
    }
    if (reset) els.grid.innerHTML = "";
    const start = reset ? 0 : els.grid.children.length;
    const html = state.items.slice(start).map(cardHTML).join("");
    els.grid.insertAdjacentHTML("beforeend", html);
  }

  function cardHTML(item) {
    const site = state.siteMap[item.site] || { label: item.site, color: "#b99cff" };
    const color = safeColor(site.color);
    const title = highlight(item.title, state.q);
    const duration = fmtDuration(item.duration);
    const date = fmtDate(item.published);
    const author = item.author || (item.kind === "author" ? "作者主页" : site.label);
    const specific = [
      item.traits?.role?.[0],
      item.traits?.scene?.[0],
      item.traits?.prop?.[0],
    ].filter(Boolean);
    const broad = (item.categories || []).slice(0, 1);
    const tagValues = (specific.length ? [...broad, ...specific] : (item.categories || []))
      .slice(0, 3);
    const tags = tagValues
      .map((tag) => `<span class="card-tag">${esc(tag)}</span>`).join("");
    const media = MEDIA_LABEL[item.media] || (item.kind === "author" ? "作者" : "作品");
    const imageSrc = item.image
      ? `/api/img?w=560&u=${encodeURIComponent(item.image)}`
      : "";
    const image = imageSrc
      ? `<img src="${attr(imageSrc)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer"
              onerror="this.closest('.cover').classList.add('no-img');this.remove()">`
      : "";
    const meta = [
      `<span class="author">${esc(author)}</span>`,
      date ? `<span class="sep">·</span><span>${esc(date)}</span>` : "",
    ].join("");
    const aria = `${item.title}${item.author ? `，${item.author}` : ""}，点击打开原站`;

    return `
      <article class="card" data-kind="${attr(item.kind)}" data-id="${attr(item.id)}"
               data-url="${attr(item.url)}"${item.description ? ` title="${attr(item.description.slice(0, 220))}"` : ""}
               tabindex="0" role="button" aria-label="${attr(aria)}">
        <div class="cover${item.image ? "" : " no-img"}">
          ${image}
          <svg class="cover-moon" viewBox="0 0 24 24"><path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5 8.6 8.6 0 1 0 20.5 14.2Z"/></svg>
          <span class="site-badge"><i class="site-dot" style="background:${color};color:${color}"></i>${esc(site.label)}</span>
          <button class="fav${item.favorite ? " active" : ""}" data-fav="${attr(item.id)}"
                  aria-label="${item.favorite ? "取消收藏" : "收藏"}" aria-pressed="${item.favorite ? "true" : "false"}">
            <svg><use href="#i-heart"/></svg>
          </button>
          ${duration ? `<span class="duration">${esc(duration)}</span>` : ""}
          <span class="kind-pill">${esc(media)}</span>
          <span class="open-hint">打开原站 <svg><use href="#i-external"/></svg></span>
        </div>
        <div class="card-body">
          <h3 class="card-title">${title}</h3>
          <div class="card-meta">${meta}</div>
          <div class="card-tags">${tags}</div>
        </div>
      </article>`;
  }

  /* ---------------------------------------------------------------- filters */

  function updateTraitButton() {
    const button = $("#expandTraits");
    if (!button) return;
    const keys = ["roles", "scenes", "props"];
    const allOpen = keys.every((key) => state.collapsed[key] === false);
    button.textContent = allOpen ? "收起细分" : "展开细分";
  }

  function renderFilters() {
    if (!state.facets) return;
    const scrollTop = $("#filterScroll")?.scrollTop || 0;
    const html = GROUPS.map((group) => {
      const items = state.facets[group.key] || [];
      const selected = state.sets[group.filter];
      const values = items.filter((item) => item.count > 0 || selected.has(item.value));
      if (!values.length) return "";
      const collapsed = state.collapsed[group.key] ?? !!group.collapsed;
      const options = values.map((item) => {
        const active = selected.has(item.value);
        const dot = group.type === "site"
          ? `<i class="site-dot" style="background:${safeColor(item.color)};color:${safeColor(item.color)}"></i>`
          : "";
        return `<button class="opt${active ? " active" : ""}" data-filter="${group.filter}"
                         data-value="${attr(item.value)}" aria-pressed="${active}">
                  ${dot}<span class="label">${esc(item.label)}</span>
                  <span class="num">${fmtNum(item.count)}</span>
                </button>`;
      }).join("");
      return `
        <section class="filter-group${collapsed ? " collapsed" : ""}" data-group="${group.key}">
          <button class="filter-title" type="button" aria-expanded="${!collapsed}">
            ${esc(group.title)}
            <svg class="chevron"><use href="#i-chevron"/></svg>
          </button>
          <div class="filter-body">${options}</div>
        </section>`;
    }).join("");
    els.filters.innerHTML = html;
    const scroller = $("#filterScroll");
    if (scroller) scroller.scrollTop = scrollTop;
    updateTraitButton();
  }

  function renderNav() {
    if (!state.facets) return;
    const kinds = Object.fromEntries((state.facets.kinds || []).map((item) => [item.value, item.count]));
    const all = (kinds.work || 0) + (kinds.author || 0);
    els.navAll.textContent = fmtNum(all);
    els.navWork.textContent = fmtNum(kinds.work || 0);
    els.navAuthor.textContent = fmtNum(kinds.author || 0);
    els.navFav.textContent = fmtNum(state.facets.favorites_count || 0);

    const active = state.fav ? "fav" : (state.kind || "all");
    $$(".nav-item").forEach((button) => {
      button.classList.toggle("active", button.dataset.nav === active);
    });
  }

  function renderStats() {
    if (!state.facets) return;
    els.statTotal.textContent = fmtNum(state.facets.total || 0);
    const kinds = Object.fromEntries((state.facets.kinds || []).map((item) => [item.value, item.count]));
    els.statAuthors.textContent = fmtNum(kinds.author || 0);
    const sites = (state.facets.sites || []).filter((site) => site.count > 0).length;
    els.statSites.textContent = fmtNum(sites || 5);
  }

  function renderResultSummary() {
    const parts = [];
    if (state.q) parts.push(`「${state.q}」`);
    if (state.fav) parts.push("我的收藏");
    else if (state.kind === "work") parts.push("作品");
    else if (state.kind === "author") parts.push("作者");
    const selected = selectedCount();
    if (selected) parts.push(`${selected} 项筛选`);
    const label = parts.length ? parts.join(" · ") : "全部内容";
    els.summary.textContent = `${label} · ${fmtNum(state.total)} 条`;
    const hints = {
      smart: state.q ? "按相关度排序" : "按最新收录排序",
      latest: "按最新收录排序",
      oldest: "按最早收录排序",
      title: "按标题顺序",
      random: "随机漫游",
    };
    els.hint.textContent = `${hints[state.sort] || ""} · 点击卡片打开原站`;
  }

  function renderActiveFilters() {
    const chips = [];
    if (state.q) {
      chips.push(`<span class="active-filter">搜索：${esc(state.q)}
        <button data-clear="q" aria-label="清除搜索"><svg><use href="#i-close"/></svg></button></span>`);
    }
    for (const group of GROUPS) {
      for (const value of state.sets[group.filter]) {
        chips.push(`<span class="active-filter">${esc(group.title)}：${esc(labelFor(group.filter, value))}
          <button data-clear-filter="${group.filter}" data-clear-value="${attr(value)}" aria-label="移除筛选">
            <svg><use href="#i-close"/></svg></button></span>`);
      }
    }
    if (chips.length) {
      chips.push(`<button class="active-filter clear" data-clear-all>清空全部</button>`);
      els.active.innerHTML = chips.join("");
      els.active.hidden = false;
    } else {
      els.active.innerHTML = "";
      els.active.hidden = true;
    }
  }

  function updateLoadState() {
    els.loadWrap.hidden = !state.items.length;
    els.loadMore.hidden = !state.hasMore;
    els.endNote.hidden = state.hasMore || !state.items.length;
    els.empty.hidden = state.items.length > 0;
  }

  function clearAll() {
    state.q = "";
    state.kind = "";
    state.fav = false;
    state.sort = "smart";
    els.sort.value = "smart";
    els.search.value = "";
    els.searchClear.hidden = true;
    for (const key of FILTER_KEYS) state.sets[key].clear();
    state.collapsed = {};
    loadPage(true);
  }

  function loadPage(reset) {
    if (reset) state.page = 1;
    fetchItems(reset);
  }

  /* ---------------------------------------------------------------- actions */

  function setKind(nav) {
    if (nav === "fav") {
      state.fav = true;
      state.kind = "";
    } else {
      state.fav = false;
      state.kind = nav === "all" ? "" : nav;
    }
    closeSidebar();
    loadPage(true);
  }

  function toggleFilter(filter, value) {
    const set = state.sets[filter];
    if (!set) return;
    if (set.has(value)) set.delete(value);
    else set.add(value);
    loadPage(true);
  }

  function toggleFavorite(button) {
    const id = button.dataset.fav;
    const item = state.items.find((entry) => entry.id === id);
    if (!item) return;
    const next = !button.classList.contains("active");
    button.classList.toggle("active", next);
    button.setAttribute("aria-pressed", next ? "true" : "false");
    button.setAttribute("aria-label", next ? "取消收藏" : "收藏");
    item.favorite = next;

    if (state.facets) {
      state.facets.favorites_count = Math.max(
        0, (state.facets.favorites_count || 0) + (next ? 1 : -1)
      );
      renderNav();
    }
    if (state.fav && !next) {
      const card = button.closest(".card");
      card?.remove();
      state.items = state.items.filter((entry) => entry.id !== id);
      state.total = Math.max(0, state.total - 1);
      if (state.facets) state.facets.total = Math.max(0, state.facets.total - 1);
      renderResultSummary();
      updateLoadState();
    }

    fetchJSON("/api/fav", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, value: next }),
    }).catch(() => {
      toast("收藏没有保存成功");
      button.classList.toggle("active", !next);
      item.favorite = !next;
    });
  }

  async function openItem(id, url) {
    try {
      const response = await fetch("/api/open", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id }),
      });
      if (!response.ok) throw new Error("open failed");
      toast("已在浏览器打开原站");
    } catch (error) {
      console.warn(error);
      if (url) window.open(url, "_blank", "noopener");
      else toast("打不开这个链接");
    }
  }

  async function openExternalSearch(platform) {
    const q = state.q || "ASMR";
    const labels = {
      bilibili: "B站", douyin: "抖音", google: "Google",
      tieba: "贴吧", zhihu: "知乎", xiaohongshu: "小红书",
    };
    const label = labels[platform] || platform;
    try {
      const response = await fetch("/api/open-search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ platform, q }),
      });
      if (!response.ok) throw new Error("open search failed");
      toast(`已在浏览器打开${label}搜索：${q}`);
    } catch {
      toast("打开搜索失败");
    }
  }

  async function shuffle() {
    try {
      const data = await fetchJSON(`/api/random?${buildParams(1)}`);
      if (!data.item) {
        toast("当前筛选下没有内容");
        return;
      }
      openItem(data.item.id, data.item.url);
      toast(`随机挑到：${data.item.title.slice(0, 36)}${data.item.title.length > 36 ? "…" : ""}`, 3000);
    } catch {
      toast("暂时挑不出来，稍后再试");
    }
  }

  /* ------------------------------------------------------------------ sync */

  function setSyncStatus(meta) {
    state.lastSync = meta.last_sync || state.lastSync;
    if (meta.syncing) {
      els.syncDot.classList.add("busy");
      els.syncDot.classList.remove("error");
      els.syncText.textContent = meta.status_message || "正在更新内容…";
    } else if (meta.error) {
      els.syncDot.classList.remove("busy");
      els.syncDot.classList.add("error");
      els.syncText.textContent = "上次更新失败，已用本地缓存";
    } else if (state.lastSync) {
      els.syncDot.classList.remove("busy", "error");
      els.syncText.textContent = `索引更新于 ${state.lastSync.slice(0, 16).replace("T", " ")}`;
    } else {
      els.syncDot.classList.remove("busy", "error");
      els.syncText.textContent = "本地索引已就绪";
    }
  }

  async function startRefresh(silent = false) {
    if (state.refreshing) return;
    autoSyncStarted = true;
    state.refreshing = true;
    updateRefreshButtons();
    try {
      const response = await fetch("/api/refresh", { method: "POST" });
      if (!response.ok && response.status !== 409) throw new Error("refresh failed");
      if (!silent) toast("开始更新，书架会在后台慢慢补全");
      pollStatus();
    } catch {
      state.refreshing = false;
      updateRefreshButtons();
      if (!silent) toast("更新没有启动起来");
    }
  }

  function pollStatus() {
    clearInterval(statusTimer);
    statusTimer = setInterval(async () => {
      try {
        const status = await fetchJSON("/api/status");
        setSyncStatus(status);
        if (!status.syncing) {
          clearInterval(statusTimer);
          state.refreshing = false;
          updateRefreshButtons();
          if (autoSyncStarted || status.finished_at) {
            autoSyncStarted = false;
            await fetchItems(true);
          }
        }
      } catch {
        clearInterval(statusTimer);
        state.refreshing = false;
        updateRefreshButtons();
      }
    }, 1800);
  }

  function updateRefreshButtons() {
    const busy = state.refreshing;
    for (const selector of ["#refreshBtn", "#refreshBtn2"]) {
      const button = $(selector);
      if (!button) continue;
      button.classList.toggle("spinning", busy);
      button.disabled = busy;
    }
  }

  /* ------------------------------------------------------------------ theme */

  function applyTheme(theme, persist = true) {
    const next = theme === "light" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    const toggle = $("#themeToggle");
    if (toggle) {
      toggle.setAttribute("aria-pressed", next === "light" ? "true" : "false");
      const label = toggle.querySelector("span");
      if (label) label.textContent = next === "light" ? "深色" : "浅色";
      const icon = $("#themeIcon use");
      if (icon) icon.setAttribute("href", next === "light" ? "#i-moon" : "#i-sun");
    }
    if (persist) localStorage.setItem("asmr-theme", next);
  }

  function applyPrivacy(enabled, persist = true) {
    document.body.classList.toggle("privacy", enabled);
    const toggle = $("#privacyToggle");
    if (toggle) toggle.setAttribute("aria-pressed", enabled ? "true" : "false");
    if (persist) localStorage.setItem("asmr-privacy", enabled ? "1" : "0");
  }

  /* ------------------------------------------------------------- interaction */

  function bindEvents() {
    els.filters.addEventListener("click", (event) => {
      const title = event.target.closest(".filter-title");
      if (title) {
        const group = title.closest(".filter-group");
        group.classList.toggle("collapsed");
        const key = group.dataset.group;
        state.collapsed[key] = group.classList.contains("collapsed");
        title.setAttribute("aria-expanded", String(!group.classList.contains("collapsed")));
        updateTraitButton();
        return;
      }
      const option = event.target.closest(".opt");
      if (option) {
        toggleFilter(option.dataset.filter, option.dataset.value);
      }
    });

    $$(".nav-item").forEach((button) => {
      button.addEventListener("click", () => setKind(button.dataset.nav));
    });

    els.active.addEventListener("click", (event) => {
      const clearAllButton = event.target.closest("[data-clear-all]");
      if (clearAllButton) return clearAll();
      const clearSearch = event.target.closest("[data-clear='q']");
      if (clearSearch) {
        state.q = "";
        els.search.value = "";
        els.searchClear.hidden = true;
        return loadPage(true);
      }
      const chip = event.target.closest("[data-clear-filter]");
      if (chip) {
        state.sets[chip.dataset.clearFilter]?.delete(chip.dataset.clearValue);
        return loadPage(true);
      }
    });

    $("#clearAll").addEventListener("click", clearAll);
    $("#expandTraits").addEventListener("click", () => {
      const keys = ["roles", "scenes", "props"];
      const allOpen = keys.every((key) => state.collapsed[key] === false);
      keys.forEach((key) => { state.collapsed[key] = allOpen; });
      renderFilters();
    });
    $("#emptyClear").addEventListener("click", clearAll);

    els.search.addEventListener("input", () => {
      const value = els.search.value.trim();
      els.searchClear.hidden = !value;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        if (state.q === value) return;
        state.q = value;
        loadPage(true);
      }, 260);
    });
    els.search.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        clearTimeout(searchTimer);
        state.q = els.search.value.trim();
        loadPage(true);
      }
    });
    els.searchClear.addEventListener("click", () => {
      els.search.value = "";
      els.searchClear.hidden = true;
      if (!state.q) return;
      state.q = "";
      loadPage(true);
      els.search.focus();
    });

    els.sort.addEventListener("change", () => {
      state.sort = els.sort.value;
      loadPage(true);
    });

    els.grid.addEventListener("click", (event) => {
      const favorite = event.target.closest(".fav");
      if (favorite) {
        event.stopPropagation();
        return toggleFavorite(favorite);
      }
      const card = event.target.closest(".card");
      if (card) openItem(card.dataset.id, card.dataset.url);
    });
    els.grid.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      const card = event.target.closest(".card");
      if (!card || event.target.closest(".fav")) return;
      event.preventDefault();
      openItem(card.dataset.id, card.dataset.url);
    });

    els.loadMore.addEventListener("click", () => {
      if (!state.hasMore || state.loading) return;
      state.page += 1;
      fetchItems(false);
    });

    $$("[data-search]").forEach((button) => {
      button.addEventListener("click", () => openExternalSearch(button.dataset.search));
    });
    $("#refreshBtn").addEventListener("click", () => startRefresh());
    $("#refreshBtn2").addEventListener("click", () => startRefresh());
    $("#shuffleBtn").addEventListener("click", shuffle);
    $("#themeToggle").addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
      applyTheme(next);
    });
    $("#privacyToggle").addEventListener("click", () => {
      const next = !document.body.classList.contains("privacy");
      applyPrivacy(next);
      toast(next ? "封面已模糊，适合公共场合" : "已显示封面");
    });

    $("#menuBtn").addEventListener("click", openSidebar);
    $("#sidebarClose").addEventListener("click", closeSidebar);
    $("#sidebarBackdrop").addEventListener("click", closeSidebar);

    document.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openSidebar();
        els.search.focus();
        els.search.select();
        return;
      }
      if (event.key === "/" && !/input|textarea|select/i.test(document.activeElement?.tagName || "")) {
        event.preventDefault();
        els.search.focus();
        return;
      }
      if (event.key === "Escape") {
        closeSidebar();
        if (document.activeElement === els.search && els.search.value) {
          els.search.value = "";
          els.searchClear.hidden = true;
          state.q = "";
          loadPage(true);
        }
      }
    });
  }

  function openSidebar() {
    document.body.classList.add("sidebar-open");
  }

  function closeSidebar() {
    document.body.classList.remove("sidebar-open");
  }

  function setupInfiniteScroll() {
    if (!("IntersectionObserver" in window)) return;
    loadObserver?.disconnect();
    loadObserver = new IntersectionObserver((entries) => {
      if (!entries.some((entry) => entry.isIntersecting)) return;
      if (!state.hasMore || state.loading) return;
      state.page += 1;
      fetchItems(false);
    }, { rootMargin: "700px 0px" });
    loadObserver.observe(els.sentinel);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
