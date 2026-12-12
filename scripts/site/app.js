// 一次只显示一个单元（导读也算一个），地址栏的 #id 决定显示哪个、滚到哪。
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement;
  const body = document.body;
  const units = $$("article.unit");
  const toc = $(".toc"), results = $(".results"), q = $("#q"), clearBtn = $(".search .clear"), menuBtn = $(".menu");
  const barTitle = $(".bar-title");
  const SPY = 96;                      // 标题滚到离顶部这么近，就算读到了这一节
  let current = null, spyId = null, pin = null;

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
    if (document.startViewTransition && !still.matches) document.startViewTransition(flip);   // 新旧两张整页画面交叉淡入
    else flip();
  }
  $$(".theme").forEach((b) => b.addEventListener("click", toggleTheme));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", syncBar);
  syncBar();

  /* 路由 */
  function target(hash) {
    const id = decode((hash || "").replace(/^#/, ""));
    return (id && document.getElementById(id)) || units[0];
  }

  function show(el) {
    const art = el.closest("article.unit") || units[0];
    if (art !== current) {
      if (current) current.classList.remove("on");
      art.classList.add("on");
      current = art;
      const uid = art.dataset.unit, label = art.dataset.label;
      $$(".toc .u").forEach((a) => a.classList.toggle("on", a.dataset.unit === uid));
      $$(".toc .secs").forEach((o) => o.classList.toggle("on", o.dataset.unit === uid));
      stay = null;
      document.title = uid === "guide" ? "learn-agent" : `${label} · learn-agent`;
      barTitle.textContent = uid === "guide" ? "learn-agent" : label;
      revealInNav();
      document.dispatchEvent(new CustomEvent("unit:show", { detail: art }));
    }
    for (let d = el.closest("details"); d; d = d.parentElement.closest("details")) d.open = true;
    if (el === art || el.tagName === "H1" || el.classList.contains("part-intro")) scrollTo(0, 0);
    else el.scrollIntoView();
    pin = /^H[23]$/.test(el.tagName) && el.id ? { el, y: scrollY } : null;
    spyId = null;
    spy();
    rail();
  }

  function go(hash, el) {
    if (decode(location.hash) !== decode(hash)) history.pushState(null, "", hash);
    show(el || target(hash));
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
    go(a.getAttribute("href"), hit ? hit.el : null);
    if (hit) {
      if (hit.step != null) hit.el.dispatchEvent(new CustomEvent("dg:goto", { detail: hit.step }));
      flash(hit.el);
    }
  });
  addEventListener("popstate", () => { show(target(location.hash)); closeNav(); });

  /* 读到哪一节：高亮导航，地址栏跟着改，刷新后回到原处。
     跳到页尾的短小节时它滚不到顶部，所以跳转的目标先钉住，用户自己滚了再按位置算。 */
  function spy() {
    if (!current) return;
    const heads = [...current.querySelectorAll("h2[id],h3[id]")];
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
    history.replaceState(null, "", "#" + id);
    const href = h2 ? "#" + h2.id : "";
    $$(".secs.on a").forEach((a) => a.classList.toggle("on", a.getAttribute("href") === href));
  }

  /* 读过的小节：在一节里待够估计时间的四分之一（10～60 秒），再往下滚过它的结尾，就记下来。
     目录里读过的小节换成勾，单元旁边的分钟数只算还没读的；全读过的单元也换成勾。跳转过去的不算。 */
  const secLink = new Map($$(".toc .secs a[data-min]").map((a) => [decode(a.getAttribute("href").slice(1)), a]));
  const CHECK = '<svg class="i" aria-label="读过"><use href="#i-check"/></svg>';
  let read, stay = null;
  try { read = new Set(JSON.parse(localStorage.getItem("read") || "[]")); } catch (e) { read = new Set(); }

  function saveRead() {
    try { localStorage.setItem("read", JSON.stringify([...read])); } catch (e) {}
    paintRead();
  }

  function paintRead() {
    secLink.forEach((a, id) => {
      const done = read.has(id), t = $(".t", a);
      a.classList.toggle("read", done);
      if (t) { t.innerHTML = done ? CHECK : `${a.dataset.min} 分钟`; t.title = done ? "标为未读" : "标为已读"; }
    });
    $$(".toc .u").forEach((u) => {
      const t = $(".t", u);
      if (!t) return;
      const left = $$(`.secs[data-unit="${u.dataset.unit}"] a`)
        .filter((a) => !read.has(decode(a.getAttribute("href").slice(1))))
        .reduce((s, a) => s + +a.dataset.min, 0);
      u.classList.toggle("read", !left);
      t.innerHTML = left ? `${left} 分钟` : CHECK;
      t.title = left ? "整单元标为已读" : "整单元标为未读";
    });
  }

  function track(h2s, h2, atEnd) {
    const k = h2s.indexOf(h2), now = Date.now();
    const a = stay && secLink.get(stay.id);
    const ready = a && !pin && !read.has(stay.id)
      && now - stay.since >= Math.min(60, Math.max(10, a.dataset.min * 15)) * 1000;
    const isLastSec = stay && stay.id && !h2s.slice(stay.k + 1).some((h) => secLink.has(h.id));
    const pastTail = !isLastSec || atEnd || (h2 && h2.textContent.trim() === "自测");
    if (stay && stay.k === k) {
      if (ready && atEnd) { read.add(stay.id); saveRead(); }
      return;
    }
    if (ready && k > stay.k && pastTail) {
      read.add(stay.id);
      saveRead();
    }
    if (ready && k > stay.k && !pastTail) return;
    stay = { k, id: h2 ? h2.id : null, since: now };
  }
  toc.addEventListener("click", (e) => {
    const t = e.target.closest(".t");
    if (!t) return;
    const link = t.closest("a");
    if (!link) return;
    e.preventDefault();
    e.stopPropagation();
    if (link.classList.contains("u")) {
      const ids = $$(`.secs[data-unit="${link.dataset.unit}"] a[data-min]`).map((a) => decode(a.getAttribute("href").slice(1)));
      const allDone = ids.every((id) => read.has(id));
      ids.forEach((id) => (allDone ? read.delete(id) : read.add(id)));
      saveRead();
    } else if (link.hasAttribute("data-min")) {
      const id = decode(link.getAttribute("href").slice(1));
      if (read.has(id)) read.delete(id); else read.add(id);
      saveRead();
    }
  });
  paintRead();

  /* 小节目录左边那根线：标记滑到正在读的小节，线从上往下填到读到的位置（当前小节读了几成，就填它那一行的几成） */
  function rail() {
    const list = $(".secs.on");
    if (!list || !current || toc.hidden) return;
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
      const before = !first || first.getBoundingClientRect().top > SPY;   // 还在单元开头，或已经读到小结之后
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
    const a = $(".toc .u.on");
    if (!a || toc.hidden) return;
    const r = a.getBoundingClientRect(), box = toc.getBoundingClientRect();
    if (r.top < box.top || r.bottom > box.bottom - 120) toc.scrollTop += r.top - box.top - 80;
  }

  /* 手机抽屉 */
  const mobile = matchMedia("(max-width: 860px)");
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
  $(".scrim").addEventListener("click", closeNav);

  /* 搜索：全书按块建索引（含图说），几个词都要出现 */
  const hitTarget = new WeakMap();
  let index = null, sel = -1;

  function buildIndex() {
    index = [];
    for (const art of units) {
      let sec = null;
      for (const el of art.querySelectorAll("h1,h2,h3,p,li,th,td,pre,blockquote,summary,.ans,figure.dg")) {
        if (el.matches("ol.quiz>li")) continue;
        if (/^H[123]$/.test(el.tagName)) sec = el;
        if (el.matches("figure.dg")) {
          const svg = $("svg", el);
          const label = (svg && svg.getAttribute("aria-label")) || "";
          if (label) index.push({ el, art, sec, text: label, low: label.toLowerCase(), head: false });
          if (el.dataset.play) {
            try {
              const sp = JSON.parse(el.dataset.play);
              const paths = sp.paths || (sp.steps ? [{ steps: sp.steps }] : []);
              paths.forEach((p, pi) => (p.steps || []).forEach((st, si) => {
                if (st.say) index.push({ el, art, sec, text: st.say, low: st.say.toLowerCase(), head: false, step: { path: pi, step: si } });
              }));
              (sp.pick || []).forEach((st, si) => {
                if (st.say) index.push({ el, art, sec, text: st.say, low: st.say.toLowerCase(), head: false, step: { pick: si } });
              });
              if (sp.say) index.push({ el, art, sec, text: sp.say, low: sp.say.toLowerCase(), head: false });
              if (sp.clock && sp.clock.done) {
                const t = sp.clock.done;
                index.push({ el, art, sec, text: t, low: t.toLowerCase(), head: false });
              }
            } catch (e) {}
          }
          continue;
        }
        const text = el.textContent.replace(/\s+/g, " ").trim();
        if (text) index.push({ el, art, sec, text, low: text.toLowerCase(), head: el === sec });
      }
    }
  }

  function snippet(text, terms) {
    const low = text.toLowerCase();
    const at = Math.max(0, Math.min(...terms.map((t) => low.indexOf(t)).filter((i) => i >= 0)));
    const from = Math.max(0, at - 24), to = Math.min(text.length, at + 90);
    const part = (from ? "…" : "") + text.slice(from, to) + (to < text.length ? "…" : "");
    const re = new RegExp(terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "gi");
    let out = "", last = 0;
    part.replace(re, (m, i) => {
      out += escHtml(part.slice(last, i)) + "<mark>" + escHtml(m) + "</mark>";
      last = i + m.length;
      return m;
    });
    return out + escHtml(part.slice(last));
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
    toc.hidden = !!terms.length;
    results.hidden = !terms.length;
    sel = -1;
    if (!terms.length) { rail(); return revealInNav(); }
    if (!index) buildIndex();
    const match = index.filter((it) => terms.every((t) => it.low.includes(t)));
    const hits = [...match.filter((it) => it.head), ...match.filter((it) => !it.head)].slice(0, 100);
    results.replaceChildren(...hits.map((it) => {
      const a = document.createElement("a");
      a.className = "hit";
      a.href = "#" + (it.sec && it.sec.tagName !== "H1" ? it.sec.id : it.art.dataset.unit);
      const where = it.art.dataset.label + (it.sec && it.sec.tagName !== "H1" && !it.head ? " · " + it.sec.textContent : "");
      a.innerHTML = `<div class="where">${escHtml(where)}</div><div class="snip">${snippet(it.text, terms)}</div>`;
      hitTarget.set(a, { el: it.el, step: it.step });
      return a;
    }));
    if (!hits.length) results.innerHTML = '<div class="none">无结果</div>';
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
      e.preventDefault();   // 跳转后焦点会回到手机目录按钮，避免同一次回车又打开目录。
      clearTimeout(timer);
      if (q.value !== searched) search();
      if (results.hidden) return;
      const a = $(".hit.sel", results) || $(".hit", results);
      if (a) a.click();
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && body.classList.contains("nav-open")) { closeNav(); return; }
    if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey || /INPUT|TEXTAREA/.test(document.activeElement.tagName)) return;
    e.preventDefault();
    if (mobile.matches) setNav(true);
    q.focus();
    q.select();
  });

  /* 代码块的复制按钮 */
  const icon = (id) => `<svg class="i" aria-hidden="true"><use href="#i-${id}"/></svg>`;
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
