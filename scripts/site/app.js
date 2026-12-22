// 一次只显示一个单元（导读也算一个），地址栏的 #id 决定显示哪个、滚到哪。
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement;
  const body = document.body;
  const units = $$("article.unit");
  const toc = $(".toc"), results = $(".results"), q = $("#q"), clearBtn = $(".search .clear"), menuBtn = $(".menu");
  const navViews = $(".nav-views"), viewLinks = $$(".nav-views .nv"), tocAllBtn = $(".toc-all");
  const navFoldBtn = $(".nav-fold"), navUnfoldBtn = $(".nav-unfold"), navCloseBtn = $(".nav-close");
  const progEl = $(".prog"), progBar = $(".prog-bar"), progGo = $(".prog-go"), progTxt = $(".prog-txt");
  const progExp = $(".prog-exp"), progImp = $(".prog-imp"), progFile = $(".prog-file");
  const barTitle = $(".bar-title"), barProg = $(".bar-prog");
  const parts = $$(".toc .part");
  const unitItems = new Map($$(".toc .u-item").map((el) => [el.dataset.unit, el]));
  const pipEls = new Map($$(".part-pips i[data-unit]").map((el) => [el.dataset.unit, el]));
  const allUnitIds = [...unitItems.keys()].filter((uid) => /^u\d+$/.test(uid));
  const SPY = 96;                      // 标题滚到离顶部这么近，就算读到了这一节
  const RING_C = 2 * Math.PI * 6;
  let current = null, spyId = null, pin = null;
  let nextResume = { href: "#u01", title: "从单元 1 开始阅读" };

  try { history.scrollRestoration = "manual"; } catch (e) {}

  const decode = (h) => { try { return decodeURIComponent(h); } catch (e) { return h; } };
  const escHtml = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

  /* 深浅色；手机浏览器的地址栏颜色跟着底色走 */
  const themeColor = $('meta[name="theme-color"]');
  const syncBar = () => themeColor.setAttribute("content", getComputedStyle(root).getPropertyValue("--bg").trim());
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  function toggleTheme() {
    const flip = () => {
      const now = root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
      root.dataset.theme = now === "dark" ? "light" : "dark";
      try { localStorage.setItem("theme", root.dataset.theme); } catch (e) {}
      syncBar();
    };
    if (document.startViewTransition && !still.matches) document.startViewTransition(flip);
    else flip();
  }
  $$(".theme").forEach((b) => b.addEventListener("click", toggleTheme));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", syncBar);
  syncBar();

  /* 五部分折叠书脊：默认聚焦当前部分（其余四部分收起成一目了然的书脊），也可一键展开全部 */
  let tocMode = "focus";
  try {
    const saved = localStorage.getItem("tocMode");
    if (saved === "all" || saved === "focus") tocMode = saved;
  } catch (e) {}

  function setPartOpen(part, open) {
    if (!part) return;
    part.classList.toggle("open", open);
    const hd = $(".part-hd", part);
    if (hd) hd.setAttribute("aria-expanded", String(open));
  }

  function syncAllBtn() {
    if (!tocAllBtn) return;
    const allOpen = parts.length > 0 && parts.every((p) => p.classList.contains("open"));
    tocAllBtn.setAttribute("aria-pressed", String(allOpen));
    tocAllBtn.setAttribute("aria-label", allOpen ? "仅展开当前部分" : "展开全部");
    tocAllBtn.title = allOpen ? "仅展开当前部分" : "展开全部章节";
  }

  function focusPartsFor(uid) {
    const item = unitItems.get(uid);
    const activePart = item ? item.closest(".part") : null;
    const openTarget = activePart || parts[0];
    for (const p of parts) {
      p.classList.toggle("cur", p === activePart);
      if (tocMode === "all") setPartOpen(p, true);
      else setPartOpen(p, p === openTarget);
    }
    pipEls.forEach((pip, id) => pip.classList.toggle("cur", id === uid));
    syncAllBtn();
  }

  for (const part of parts) {
    const hd = $(".part-hd", part);
    if (!hd) continue;
    hd.addEventListener("click", () => {
      setPartOpen(part, !part.classList.contains("open"));
      syncAllBtn();
      setTimeout(rail, 260);
    });
  }

  if (tocAllBtn) {
    tocAllBtn.addEventListener("click", () => {
      const allOpen = parts.length > 0 && parts.every((p) => p.classList.contains("open"));
      tocMode = allOpen ? "focus" : "all";
      try { localStorage.setItem("tocMode", tocMode); } catch (e) {}
      focusPartsFor(current ? current.dataset.unit : "guide");
      setTimeout(() => { rail(); revealInNav(); }, 260);
    });
  }

  /* 桌面侧栏收起 / 展开 */
  const mobile = matchMedia("(max-width: 860px)");
  function setCollapsed(val, notify = true) {
    body.classList.toggle("nav-collapsed", val);
    try { localStorage.setItem("navCollapsed", val ? "1" : "0"); } catch (e) {}
    if (notify) {
      document.dispatchEvent(new CustomEvent("nav:toggle", { detail: val }));
      setTimeout(() => document.dispatchEvent(new CustomEvent("nav:settled", { detail: val })), 280);
    }
  }
  try {
    if (localStorage.getItem("navCollapsed") === "1") setCollapsed(true, false);
  } catch (e) {}
  if (navFoldBtn) navFoldBtn.addEventListener("click", () => setCollapsed(true));
  if (navUnfoldBtn) navUnfoldBtn.addEventListener("click", () => setCollapsed(false));

  /* 路由 */
  function target(hash) {
    const id = decode((hash || "").replace(/^#/, ""));
    return (id && document.getElementById(id)) || units[0];
  }

  function show(el, position) {
    const art = el.closest("article.unit") || units[0];
    if (art !== current) {
      if (current) current.classList.remove("on");
      art.classList.add("on");
      current = art;
      const uid = art.dataset.unit, label = art.dataset.label;
      body.classList.toggle("on-roadmap", uid === "roadmap");
      viewLinks.forEach((a) => a.classList.toggle("on", a.dataset.unit === uid));
      unitItems.forEach((item, id) => {
        const on = id === uid;
        item.classList.toggle("on", on);
        item.classList.remove("folded", "peek");
        const pk = $(".u-peek", item);
        if (pk) {
          pk.setAttribute("aria-expanded", String(on));
          pk.title = on ? "收起小节" : "预览小节";
        }
      });
      focusPartsFor(uid);
      stay = null;
      document.title = uid === "guide" ? "learn-agent" : `${label} · learn-agent`;
      barTitle.textContent = uid === "guide" ? "learn-agent" : label;
      revealInNav();
      setTimeout(revealInNav, 260);
      document.dispatchEvent(new CustomEvent("unit:show", { detail: art }));
    }
    showQuestionReturn(art);
    // 搜索可以命中收起的答案或资料。先按完整高度排版，再定位到命中的那一行。
    const details = el.closest("details");
    if (details) art.classList.add("locating");
    for (let d = details; d; d = d.parentElement.closest("details")) d.open = true;
    const restoring = position && position.unit === art.dataset.unit && position.width === innerWidth;
    if (restoring) scrollTo(0, position.y);
    else if (el === art || el.tagName === "H1" || el.classList.contains("part-intro")) scrollTo(0, 0);
    else el.scrollIntoView();
    if (details) art.classList.remove("locating");
    pin = el.matches("h2[id],h3[id],details.fold[id]") ? { el, y: scrollY } : null;
    spyId = null;
    spy();
    rail();
  }

  // 同一节可能有好几屏。浏览器后退时优先回到离开的那一行，换了屏宽再按小节定位。
  function positionHere() {
    return { unit: current.dataset.unit, width: innerWidth, y: scrollY, from: history.state?.from };
  }
  function rememberPosition() {
    if (current) history.replaceState(positionHere(), "");
  }
  addEventListener("scrollend", rememberPosition);

  // 速查题跳到正文时，读完所查小节即可返回，不用一直翻到章末。
  const questionReturn = document.createElement("a");
  questionReturn.className = "question-return";
  questionReturn.setAttribute("data-return", "");
  questionReturn.textContent = "返回速查题";
  function showQuestionReturn(art) {
    const from = history.state?.from;
    const heading = from?.section && document.getElementById(from.section);
    questionReturn.remove();
    if (!heading || heading.parentElement !== art) return;
    let last = heading;
    while (last.nextElementSibling && !last.nextElementSibling.matches("h2, .fold, .pager")) {
      last = last.nextElementSibling;
    }
    questionReturn.setAttribute("href", from.hash);
    last.after(questionReturn);
  }

  function go(hash, el, link) {
    const dest = el || target(hash);
    const position = link?.hasAttribute("data-return") ? history.state?.from : null;
    if (el || decode(location.hash) !== decode(hash)) {
      rememberPosition();
      const lookup = link?.matches("p small a") && dest.matches("h2");
      let from;
      if (current && lookup) {
        const here = history.state;
        from = { unit: here.unit, hash: location.hash, width: here.width, y: here.y, section: dest.id };
      }
      history.pushState({ from }, "", hash);
    }
    show(dest, position);
    closeNav();
  }

  document.addEventListener("click", (e) => {
    const a = e.target.closest('a[href^="#"]');
    if (!a || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (a.getAttribute("href") === "#main") {
      closeNav();
      const heading = $("h1", current);
      heading.tabIndex = -1;
      heading.focus({ preventScroll: true });
      scrollTo(0, 0);
      return;
    }
    const hit = hitTarget.get(a);
    go(a.getAttribute("href"), hit ? hit.el : null, a);
    if (hit) {
      if (hit.step != null) hit.el.dispatchEvent(new CustomEvent("dg:goto", { detail: hit.step }));
      flash(hit.el);
    }
  });
  addEventListener("popstate", (e) => { show(target(location.hash), e.state); closeNav(); });

  /* 读到哪一节：高亮导航，地址栏跟着改，刷新后回到原处。 */
  function spy() {
    if (!current) return;
    const heads = [...current.querySelectorAll("h2[id],h3[id],details.fold[open][id]")];
    let k = -1;
    if (pin && Math.abs(scrollY - pin.y) < 4) k = heads.indexOf(pin.el);
    else {
      pin = null;
      while (k + 1 < heads.length && heads[k + 1].getBoundingClientRect().top <= SPY) k++;
    }
    const head = heads[k];
    let j = k;
    while (j >= 0 && heads[j].tagName !== "H2") j--;
    const h2 = heads[j];
    const atEnd = innerHeight + scrollY >= root.scrollHeight - 2;
    track(heads.filter((h) => h.tagName === "H2"), h2, atEnd);
    const id = head ? head.id : current.dataset.unit;
    if (id === spyId) return;
    spyId = id;
    history.replaceState(positionHere(), "", "#" + id);
    const href = h2 ? "#" + h2.id : "";
    $$(".u-item.on .secs a").forEach((a) => a.classList.toggle("on", a.getAttribute("href") === href));
  }

  /* 读过的小节：在一节里待够估计时间的四分之一（10～60 秒，切后台暂停），再往下滚过它的结尾，就记下来。 */
  const secLinks = $$(".toc .secs a[data-min]");
  const secLink = new Map(), idToKey = new Map(), validKeys = new Set();
  for (const a of secLinks) {
    const id = decode(a.getAttribute("href").slice(1));
    const key = a.dataset.key || id;
    secLink.set(id, a);
    idToKey.set(id, key);
    if (a.dataset.key) validKeys.add(key);
  }
  const CHECK = '<svg class="i" aria-hidden="true"><use href="#i-check"/></svg>';
  const icon = (id) => `<svg class="i" aria-hidden="true"><use href="#i-${id}"/></svg>`;
  const ringSvg = (ratio) => {
    const off = (RING_C * (1 - ratio)).toFixed(1);
    return `<svg class="ring" viewBox="0 0 18 18" aria-hidden="true">`
      + `<circle class="rt" cx="9" cy="9" r="6"/>`
      + `<circle class="rf" cx="9" cy="9" r="6" style="--off:${off}"/></svg>`;
  };

  function migrateKey(raw) {
    if (typeof raw !== "string") return null;
    if (validKeys.has(raw)) return raw;
    if (idToKey.has(raw)) return idToKey.get(raw);
    const m = raw.match(/^u\d+-(\d{1,2})-(\d{1,2})-/);
    if (m) {
      const no = `${m[1]}.${m[2]}`;
      if (validKeys.has(no)) return no;
    }
    return null;
  }

  let read = new Set(), stay = null;
  try {
    const raw = JSON.parse(localStorage.getItem("read") || "[]");
    let migrated = false;
    for (const item of Array.isArray(raw) ? raw : []) {
      const k = migrateKey(item);
      if (k) {
        read.add(k);
        if (k !== item) migrated = true;
      } else if (typeof item === "string") {
        read.add(item);
      }
    }
    if (migrated) localStorage.setItem("read", JSON.stringify([...read]));
  } catch (e) { read = new Set(); }

  function emitState() {
    document.dispatchEvent(new CustomEvent("read:change", { detail: { read: [...read] } }));
  }

  let progFlashTimer = null, progNotice = "";
  const fmtMin = (m) => (m >= 120 ? `${(m / 60).toFixed(1)} 小时` : `${m} 分钟`);

  function paintProg() {
    if (!progEl) return;
    let totalMin = 0, leftMin = 0, doneUnits = 0, firstUnread = null;
    for (const uid of allUnitIds) {
      const links = $$(`.secs[data-unit="${uid}"] a[data-min]`);
      let uLeft = 0;
      for (const a of links) {
        const m = +a.dataset.min;
        const key = a.dataset.key || decode(a.getAttribute("href").slice(1));
        totalMin += m;
        if (!read.has(key)) {
          uLeft += m;
          if (!firstUnread) {
            const label = a.textContent.replace(/\s+/g, " ").trim();
            firstUnread = { href: a.getAttribute("href"), label, uid };
          }
        }
      }
      leftMin += uLeft;
      if (links.length && !uLeft) doneUnits++;
    }
    const pct = totalMin ? Math.round(((totalMin - leftMin) / totalMin) * 100) : 0;
    progBar.style.setProperty("--pct", pct + "%");
    progEl.classList.toggle("done", !leftMin && allUnitIds.length > 0);
    if (!leftMin && allUnitIds.length) {
      nextResume = { href: "#roadmap", title: "已全部读完 · 查看路线图" };
    } else if (leftMin === totalMin) {
      nextResume = { href: "#u01", title: "从单元 1 开始阅读" };
    } else if (firstUnread) {
      nextResume = { href: firstUnread.href, title: `继续阅读：${firstUnread.label}` };
    }
    if (progGo) progGo.title = nextResume.title;
    if (progNotice) { progTxt.textContent = progNotice; return; }
    progTxt.textContent = !leftMin && allUnitIds.length
      ? `${allUnitIds.length}/${allUnitIds.length} · 已读完`
      : leftMin === totalMin
        ? `${doneUnits}/${allUnitIds.length} · ${fmtMin(totalMin)}`
        : `${doneUnits}/${allUnitIds.length} · 剩 ${fmtMin(leftMin)}`;
  }

  function flashProg(msg) {
    clearTimeout(progFlashTimer);
    progNotice = msg;
    paintProg();
    progFlashTimer = setTimeout(() => { progNotice = ""; paintProg(); }, 2200);
  }

  if (progGo) progGo.addEventListener("click", () => go(nextResume.href));

  document.addEventListener("book:go", (e) => { if (typeof e.detail === "string") go(e.detail); });
  document.addEventListener("read:sync", emitState);
  document.addEventListener("read:toggle", (e) => {
    const key = e.detail;
    if (typeof key !== "string" || !validKeys.has(key)) return;
    if (read.has(key)) read.delete(key); else read.add(key);
    saveRead();
  });
  document.addEventListener("read:unit-toggle", (e) => {
    const uid = e.detail;
    const keys = $$(`.secs[data-unit="${uid}"] a[data-min]`)
      .map((a) => a.dataset.key || decode(a.getAttribute("href").slice(1)));
    if (!keys.length) return;
    const allDone = keys.every((k) => read.has(k));
    keys.forEach((k) => (allDone ? read.delete(k) : read.add(k)));
    saveRead();
  });

  function saveRead() {
    try { localStorage.setItem("read", JSON.stringify([...read])); } catch (e) {}
    paintRead();
  }

  function paintRead() {
    secLink.forEach((a, id) => {
      const key = idToKey.get(id);
      const done = read.has(key);
      const li = a.parentElement;
      const t = li && $(".t", li);
      a.classList.toggle("read", done);
      if (li) li.classList.toggle("read", done);
      if (t) {
        if (!t.firstElementChild) t.innerHTML = CHECK;
        t.title = done ? "标为未读" : "标为已读";
        t.setAttribute("aria-label", t.title);
      }
    });
    unitItems.forEach((item, uid) => {
      const t = $(":scope > .u-row > .t", item);
      const links = $$(`.secs[data-unit="${uid}"] a[data-min]`);
      let doneCount = 0;
      for (const a of links) {
        if (read.has(a.dataset.key || decode(a.getAttribute("href").slice(1)))) doneCount++;
      }
      const total = links.length;
      const isDone = total > 0 && doneCount === total;
      const isPart = doneCount > 0 && doneCount < total;
      item.classList.toggle("read", isDone);
      item.classList.toggle("part", isPart);
      if (t) {
        if (isPart) {
          t.innerHTML = ringSvg(doneCount / total);
          t.title = `已读 ${doneCount}/${total} 节 · 点击整单元标为已读`;
        } else {
          if (t.dataset.kind !== "ck") { t.innerHTML = CHECK; }
          t.title = isDone ? "整单元标为未读" : "整单元标为已读";
        }
        t.dataset.kind = isPart ? "ring" : "ck";
        t.setAttribute("aria-label", t.title);
      }
      const pip = pipEls.get(uid);
      if (pip) {
        pip.classList.toggle("read", isDone);
        pip.classList.toggle("part", isPart);
      }
    });
    for (const p of parts) {
      const items = $$(".u-item", p);
      p.classList.toggle("done", items.length > 0 && items.every((it) => it.classList.contains("read")));
    }
    paintProg();
    emitState();
  }

  const stayMs = () => (stay ? stay.acc + (stay.since != null ? Date.now() - stay.since : 0) : 0);
  document.addEventListener("visibilitychange", () => {
    if (!stay) return;
    if (document.hidden) {
      if (stay.since != null) { stay.acc += Date.now() - stay.since; stay.since = null; }
    } else if (stay.since == null) {
      stay.since = Date.now();
    }
  });

  function track(h2s, h2, atEnd) {
    const k = h2s.indexOf(h2), now = Date.now();
    const a = stay && secLink.get(stay.id);
    const key = stay && stay.id && idToKey.get(stay.id);
    const ready = a && key && !pin && !read.has(key)
      && stayMs() >= Math.min(60, Math.max(10, a.dataset.min * 15)) * 1000;
    const isLastSec = stay && stay.id && !h2s.slice(stay.k + 1).some((h) => secLink.has(h.id));
    const pastTail = !isLastSec || atEnd || (h2 && h2.textContent.trim() === "自测");
    if (stay && stay.k === k) {
      if (ready && atEnd) { read.add(key); saveRead(); }
      return;
    }
    if (ready && k > stay.k && pastTail) {
      read.add(key);
      saveRead();
    }
    if (ready && k > stay.k && !pastTail) return;
    stay = { k, id: h2 ? h2.id : null, acc: 0, since: document.hidden ? null : now };
  }

  /* 目录内交互：原位预览小节、整单元 / 单小节已读切换 */
  toc.addEventListener("click", (e) => {
    const pk = e.target.closest(".u-peek");
    if (pk) {
      const item = pk.closest(".u-item");
      if (!item) return;
      if (item.classList.contains("on")) {
        const folded = item.classList.toggle("folded");
        pk.setAttribute("aria-expanded", String(!folded));
        pk.title = folded ? "展开小节" : "收起小节";
        if (!folded) setTimeout(rail, 240);
      } else {
        const open = item.classList.toggle("peek");
        pk.setAttribute("aria-expanded", String(open));
        pk.title = open ? "收起小节" : "预览小节";
      }
      return;
    }
    const t = e.target.closest(".t");
    if (!t) return;
    if (t.dataset.unit) {
      const keys = $$(`.secs[data-unit="${t.dataset.unit}"] a[data-min]`)
        .map((a) => a.dataset.key || decode(a.getAttribute("href").slice(1)));
      const allDone = keys.every((k) => read.has(k));
      keys.forEach((k) => (allDone ? read.delete(k) : read.add(k)));
      saveRead();
    } else if (t.dataset.key) {
      const key = t.dataset.key;
      if (read.has(key)) read.delete(key); else read.add(key);
      saveRead();
    }
  });

  /* 导出 / 导入阅读进度 */
  function pulseOk(btn, ico) {
    btn.innerHTML = icon("check");
    btn.classList.add("ok");
    setTimeout(() => { btn.innerHTML = icon(ico); btn.classList.remove("ok"); }, 1500);
  }
  if (progExp) {
    progExp.addEventListener("click", () => {
      const data = JSON.stringify({ v: 2, read: [...read].sort() }, null, 2);
      const blob = new Blob([data], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "learn-agent-progress.json";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      pulseOk(progExp, "export");
      flashProg("已导出");
    });
  }
  if (progImp && progFile) {
    progImp.addEventListener("click", () => { progFile.value = ""; progFile.click(); });
    progFile.addEventListener("change", async () => {
      const file = progFile.files && progFile.files[0];
      if (!file) return;
      try {
        const d = JSON.parse(await file.text());
        if (!d || !Array.isArray(d.read)) throw new Error("bad");
        const keys = [...new Set(d.read.map(migrateKey).filter(Boolean))];
        read = new Set(keys);
        saveRead();
        pulseOk(progImp, "import");
        flashProg(`已导入 ${keys.length} 节`);
      } catch (e) {
        flashProg("格式无效");
      }
    });
  }
  paintRead();

  /* 小节目录左边那根线：标记滑到正在读的小节，线从上往下填到读到的位置 */
  function rail() {
    if (barProg) {
      const uid = current && current.dataset.unit;
      if (!uid || uid === "guide" || uid === "roadmap") barProg.style.setProperty("--rp", "0%");
      else {
        const max = Math.max(1, root.scrollHeight - innerHeight);
        barProg.style.setProperty("--rp", Math.max(0, Math.min(100, (scrollY / max) * 100)).toFixed(1) + "%");
      }
    }
    const list = $(".u-item.on:not(.folded) .secs");
    if (!list || !current || toc.hidden || !list.closest(".part.open")) return;
    const links = $$("a", list);
    const h2s = [...current.querySelectorAll("h2[id]")];
    const on = $("a.on", list);
    let fill, a = on;
    if (on) {
      const h = document.getElementById(decode(on.getAttribute("href").slice(1)));
      const next = h2s[h2s.indexOf(h) + 1];
      const top = h.getBoundingClientRect().top;
      const end = next ? next.getBoundingClientRect().top : current.getBoundingClientRect().bottom;
      const atEnd = innerHeight + scrollY >= root.scrollHeight - 2;
      const p = atEnd ? 1 : Math.max(0, Math.min(1, (SPY - top) / Math.max(1, end - top)));
      fill = on.offsetTop + p * on.offsetHeight;
    } else {
      const first = links[0] && document.getElementById(decode(links[0].getAttribute("href").slice(1)));
      const before = !first || first.getBoundingClientRect().top > SPY;
      fill = before ? 0 : list.scrollHeight;
      a = null;
    }
    list.style.setProperty("--fill", fill.toFixed(1) + "px");
    if (a) {
      list.style.setProperty("--mark-y", a.offsetTop + "px");
      list.style.setProperty("--mark-h", a.offsetHeight + "px");
    }
    list.classList.toggle("marked", !!a);
  }

  let ticking = false;
  addEventListener("scroll", () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => { ticking = false; spy(); rail(); });
  }, { passive: true });

  function revealInNav() {
    const row = $(".toc .u-item.on > .u-row");
    if (!row || toc.hidden) return;
    const r = row.getBoundingClientRect(), box = toc.getBoundingClientRect();
    if (r.top < box.top + 42 || r.bottom > box.bottom - 110) toc.scrollTop += r.top - box.top - 52;
  }

  /* 手机抽屉 */
  const nav = $("nav");
  function setNav(open) {
    if (!open && mobile.matches && nav.contains(document.activeElement)) menuBtn.focus({ preventScroll: true });
    nav.inert = mobile.matches && !open;
    body.classList.toggle("nav-open", open);
    menuBtn.setAttribute("aria-expanded", String(open));
    if (open) revealInNav();
  }
  function closeNav() { setNav(false); }
  mobile.addEventListener("change", closeNav);
  closeNav();
  menuBtn.addEventListener("click", () => setNav(!body.classList.contains("nav-open")));
  if (navCloseBtn) navCloseBtn.addEventListener("click", closeNav);
  $(".scrim").addEventListener("click", closeNav);

  /* 搜索：结构标题（单元 / 小节）置顶成紧凑直达条，正文与图说命中按段落紧随其后 */
  const hitTarget = new WeakMap();
  let index = null, sel = -1;

  function buildIndex() {
    index = [];
    for (const art of units) {
      if (art.classList.contains("roadmap-view")) continue;
      let sec = null;
      for (const el of art.querySelectorAll("h1,h2,h3,p,li,th,td,pre,blockquote,summary,.ans,figure.dg")) {
        if (el.matches("ol.quiz>li")) continue;
        if (/^H[123]$/.test(el.tagName)) sec = el;
        else if (el.matches("details.fold[id]>summary")) sec = el.parentElement;
        if (el.matches("figure.dg")) {
          const svg = $("svg", el);
          const label = (svg && svg.getAttribute("aria-label")) || "";
          if (label) index.push({ el, art, sec, text: label, low: label.toLowerCase(), head: false, struct: false });
          if (el.dataset.play) {
            try {
              const sp = JSON.parse(el.dataset.play);
              const paths = sp.paths || (sp.steps ? [{ steps: sp.steps }] : []);
              paths.forEach((p, pi) => (p.steps || []).forEach((st, si) => {
                if (st.say) index.push({ el, art, sec, text: st.say, low: st.say.toLowerCase(), head: false, struct: false, step: { path: pi, step: si } });
              }));
              (sp.pick || []).forEach((st, si) => {
                if (st.say) index.push({ el, art, sec, text: st.say, low: st.say.toLowerCase(), head: false, struct: false, step: { pick: si } });
              });
              if (sp.say) index.push({ el, art, sec, text: sp.say, low: sp.say.toLowerCase(), head: false, struct: false });
              if (sp.clock && sp.clock.done) {
                const t = sp.clock.done;
                index.push({ el, art, sec, text: t, low: t.toLowerCase(), head: false, struct: false });
              }
            } catch (e) {}
          }
          continue;
        }
        const text = el.textContent.replace(/\s+/g, " ").trim();
        if (!text) continue;
        const struct = (el.tagName === "H1" || el.tagName === "H2") && !!el.id;
        let no = "", title = text;
        if (struct) {
          const noEl = $(".no", el);
          if (noEl) {
            no = noEl.textContent.trim();
            title = text.slice(no.length).trim();
          }
        }
        const low = (text + (el.tagName === "H1" ? " " + art.dataset.unit : "")).toLowerCase();
        index.push({ el, art, sec, text, title, no, low, head: el === sec, struct });
      }
    }
  }

  function highlight(text, terms) {
    const re = new RegExp(terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "gi");
    let out = "", last = 0;
    text.replace(re, (m, i) => {
      out += escHtml(text.slice(last, i)) + "<mark>" + escHtml(m) + "</mark>";
      last = i + m.length;
      return m;
    });
    return out + escHtml(text.slice(last));
  }

  function snippet(text, terms) {
    const low = text.toLowerCase();
    const at = Math.max(0, Math.min(...terms.map((t) => low.indexOf(t)).filter((i) => i >= 0)));
    const from = Math.max(0, at - 24), to = Math.min(text.length, at + 90);
    const part = (from ? "…" : "") + text.slice(from, to) + (to < text.length ? "…" : "");
    return highlight(part, terms);
  }

  function moveSel(delta) {
    const items = $$(".hit", results);
    if (!items.length) return;
    sel = sel < 0 ? (delta > 0 ? 0 : items.length - 1) : (sel + delta + items.length) % items.length;
    items.forEach((a, k) => a.classList.toggle("sel", k === sel));
    items[sel].scrollIntoView({ block: "nearest" });
  }

  let searched = "";
  function search() {
    searched = q.value;
    const terms = searched.toLowerCase().split(/\s+/).filter(Boolean);
    clearBtn.hidden = !q.value;
    if (navViews) navViews.hidden = !!terms.length;
    if (tocAllBtn) tocAllBtn.hidden = !!terms.length;
    toc.hidden = !!terms.length;
    results.hidden = !terms.length;
    sel = -1;
    if (!terms.length) { rail(); return revealInNav(); }
    if (!index) buildIndex();
    const match = index.filter((it) => terms.every((t) => it.low.includes(t)));
    const structHits = match.filter((it) => it.struct).slice(0, 24);
    const bodyHits = match.filter((it) => !it.struct).slice(0, 80);
    const nodes = [];
    for (const it of structHits) {
      const a = document.createElement("a");
      a.className = "hit hit-struct";
      a.href = "#" + (it.el.tagName === "H1" ? it.art.dataset.unit : it.el.id);
      const badge = it.no || (it.art.dataset.unit === "guide" ? "导读" : "");
      a.innerHTML = `<span class="hn">${escHtml(badge)}</span><span class="ht">${highlight(it.title, terms)}</span>`;
      hitTarget.set(a, { el: it.el });
      nodes.push(a);
    }
    if (structHits.length && bodyHits.length) {
      const sep = document.createElement("div");
      sep.className = "hit-sep";
      nodes.push(sep);
    }
    for (const it of bodyHits) {
      const a = document.createElement("a");
      a.className = "hit";
      a.href = "#" + (it.sec && it.sec.tagName !== "H1" ? it.sec.id : it.art.dataset.unit);
      const section = it.sec?.matches("details") ? it.sec.querySelector("summary") : it.sec;
      const where = it.art.dataset.label + (section && section.tagName !== "H1" && !it.head ? " · " + section.textContent : "");
      a.innerHTML = `<div class="where">${escHtml(where)}</div><div class="snip">${snippet(it.text, terms)}</div>`;
      hitTarget.set(a, { el: it.el, step: it.step });
      nodes.push(a);
    }
    results.replaceChildren(...nodes);
    if (!nodes.length) results.innerHTML = '<div class="none">无结果</div>';
    results.scrollTop = 0;
  }

  function flash(el) {
    el.classList.remove("flash");
    void el.offsetWidth;
    el.classList.add("flash");
  }

  let timer;
  q.addEventListener("input", () => { clearBtn.hidden = !q.value; clearTimeout(timer); timer = setTimeout(search, 120); });
  clearBtn.addEventListener("click", () => { q.value = ""; search(); q.focus(); });
  q.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { q.value = ""; search(); if (!mobile.matches) q.blur(); }
    else if (e.key === "ArrowDown" && !results.hidden) { e.preventDefault(); moveSel(1); }
    else if (e.key === "ArrowUp" && !results.hidden) { e.preventDefault(); moveSel(-1); }
    else if (e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      clearTimeout(timer);
      if (q.value !== searched) search();
      if (results.hidden) return;
      const a = $(".hit.sel", results) || $(".hit", results);
      if (a) a.click();
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && body.classList.contains("nav-open")) { closeNav(); return; }
    if (e.metaKey || e.ctrlKey || e.altKey || /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)
        || document.activeElement.isContentEditable) return;
    if (e.key === "/") {
      e.preventDefault();
      if (mobile.matches) setNav(true);
      else if (body.classList.contains("nav-collapsed")) setCollapsed(false);
      q.focus();
      q.select();
    } else if (e.key === "\\" && !mobile.matches) {
      e.preventDefault();
      setCollapsed(!body.classList.contains("nav-collapsed"));
    } else if ((e.key === "[" || e.key === "]") && current) {
      const link = $(e.key === "[" ? ".pager .prev" : ".pager .next", current);
      if (link) { e.preventDefault(); link.click(); }
    }
  });

  /* 代码块的复制按钮 */
  const copyTimers = new WeakMap();
  for (const box of $$(".code")) {
    const b = document.createElement("button");
    b.className = "copy";
    b.type = "button";
    b.title = "复制";
    b.setAttribute("aria-label", "复制");
    b.innerHTML = icon("copy");
    b.addEventListener("click", async () => {
      const pre = $("pre", box);
      clearTimeout(copyTimers.get(b));
      b.classList.remove("swap");
      void b.offsetWidth;
      b.classList.add("swap");
      try {
        await navigator.clipboard.writeText(pre.innerText);
        b.innerHTML = icon("check");
        b.classList.add("ok");
        b.setAttribute("aria-label", "已复制");
      } catch (e) {
        getSelection().selectAllChildren(pre);
      }
      copyTimers.set(b, setTimeout(() => {
        b.innerHTML = icon("copy");
        b.classList.remove("ok", "swap");
        b.setAttribute("aria-label", "复制");
      }, 1500));
    });
    box.append(b);
  }

  show(target(location.hash));
})();
