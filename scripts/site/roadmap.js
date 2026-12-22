// 全画布交互式学习路线图（#roadmap）：拖拽平移、滚轮与双指缩放、节点镜头聚焦、右侧详情抽屉与进度双向同步。
(() => {
  const root = document.getElementById("roadmap");
  const dataEl = document.getElementById("rm-data");
  if (!root || !dataEl) return;

  const $ = (s, r = root) => r.querySelector(s);
  const $$ = (s, r = root) => [...r.querySelectorAll(s)];
  const escHtml = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const mobile = matchMedia("(max-width: 860px)");

  const data = JSON.parse(dataEl.textContent);
  const stage = $(".rm-stage"), board = $(".rm-board"), drawer = $(".rm-drawer");
  const BW = +stage.dataset.w, BH = +stage.dataset.h;
  const nodes = $$(".rm-node"), groups = $$(".rm-group"), edges = $$(".rm-edge");
  const nodeMap = new Map(nodes.map((n) => [n.dataset.unit, n]));
  const trackBtns = $$(".rm-tracks button[data-track]");
  const allUnits = Object.keys(data);
  const trackUnits = new Map(trackBtns.map((b) => [b.dataset.track, b.dataset.units ? b.dataset.units.split(",") : null]));
  const ringFill = $(".rm-rf"), ringTxt = $(".rm-rtxt"), nextBtn = $(".rm-next"), nextLbl = $(".rm-nlbl");

  let tx = 0, ty = 0, scale = 1, animTimer = 0;
  let activeTrack = "all";
  try {
    const saved = localStorage.getItem("rmTrack");
    if (saved && trackUnits.has(saved)) activeTrack = saved;
  } catch (e) {}
  let state = { read: new Set(), track: activeTrack, units: trackUnits.get(activeTrack) || allUnits };
  let selected = null, nextTarget = "u01", mobileOverview = false, inited = false;

  function applyTransform(animate = false) {
    clearTimeout(animTimer);
    if (animate && !still.matches) {
      board.classList.add("anim");
      animTimer = setTimeout(() => board.classList.remove("anim"), 300);
    } else {
      board.classList.remove("anim");
    }
    board.style.transform = `translate3d(${tx.toFixed(1)}px,${ty.toFixed(1)}px,0) scale(${scale.toFixed(4)})`;
  }

  function fit(animate = false) {
    const r = stage.getBoundingClientRect();
    if (r.width < 20 || r.height < 20) return;
    const padX = mobile.matches ? 14 : 28;
    const padTop = mobile.matches || r.width < 920 ? 58 : 24;
    const padBot = mobile.matches ? 64 : 58;
    const availW = Math.max(120, r.width - padX * 2);
    const availH = Math.max(120, r.height - padTop - padBot);
    scale = Math.min(1.08, Math.max(0.24, Math.min(availW / BW, availH / BH)));
    tx = (r.width - BW * scale) / 2;
    ty = padTop + (availH - BH * scale) / 2;
    mobileOverview = true;
    applyTransform(animate);
  }

  function focusNode(uid, animate = true, targetScale = null) {
    const n = nodeMap.get(uid);
    const r = stage.getBoundingClientRect();
    if (!n || r.width < 20 || r.height < 20) return;
    const cx = +n.dataset.cx, cy = +n.dataset.cy;
    scale = targetScale != null ? targetScale : Math.min(1.02, Math.max(scale, mobile.matches ? 0.66 : 0.82));
    const padX = mobile.matches ? 16 : 28;
    const topPad = mobile.matches ? 64 : 32;
    const botPad = mobile.matches && !drawer.hidden ? Math.min(r.height * 0.68, 460) : 64;
    const visH = Math.max(80, r.height - topPad - botPad);
    const desiredTx = r.width / 2 - cx * scale;
    const desiredTy = topPad + visH / 2 - cy * scale;
    const minTx = r.width - padX - BW * scale, maxTx = padX;
    const minTy = r.height - botPad - BH * scale, maxTy = topPad;
    tx = minTx > maxTx ? (minTx + maxTx) / 2 : Math.max(minTx, Math.min(maxTx, desiredTx));
    ty = minTy > maxTy ? (minTy + maxTy) / 2 : Math.max(minTy, Math.min(maxTy, desiredTy));
    mobileOverview = false;
    applyTransform(animate);
  }

  function initCamera() {
    const r = stage.getBoundingClientRect();
    if (r.width < 20 || r.height < 20) return;
    inited = true;
    if (mobile.matches) {
      // 手机端初始给可读比例，聚焦在入口或当前学习节点，打开即可直接阅读和点按卡片
      const uid = nextTarget || "u01";
      const n = nodeMap.get(uid) || nodeMap.get("u01");
      scale = 0.64;
      const cx = +n.dataset.cx, cy = +n.dataset.cy;
      tx = r.width / 2 - cx * scale;
      ty = cy < 200 ? 74 : Math.max(74, r.height * 0.34 - cy * scale);
      mobileOverview = false;
      applyTransform(false);
    } else {
      fit(false);
    }
  }

  function zoomAt(factor, cx, cy, animate = false) {
    const r = stage.getBoundingClientRect();
    const px = cx - r.left, py = cy - r.top;
    const next = Math.min(1.85, Math.max(0.24, scale * factor));
    const ratio = next / scale;
    tx = px - (px - tx) * ratio;
    ty = py - (py - ty) * ratio;
    scale = next;
    mobileOverview = false;
    applyTransform(animate);
  }

  /* 滚轮 / 触控板缩放 */
  stage.addEventListener("wheel", (e) => {
    e.preventDefault();
    const factor = Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0016));
    zoomAt(factor, e.clientX, e.clientY, false);
  }, { passive: false });

  /* 拖拽平移与双指缩放（不拦截点击节点或悬浮按钮） */
  const ptrs = new Map();
  let drag = null, pinch = null, suppressClick = false;

  stage.addEventListener("pointerdown", (e) => {
    if (e.button && e.button !== 0) return;
    if (e.target.closest(".rm-tools,.rm-tracks")) return;
    ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (ptrs.size === 1) {
      drag = { id: e.pointerId, sx: e.clientX, sy: e.clientY, lx: e.clientX, ly: e.clientY, moved: false };
    } else if (ptrs.size === 2) {
      drag = null;
      const [a, b] = [...ptrs.values()];
      pinch = { dist: Math.hypot(b.x - a.x, b.y - a.y) || 1, mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2 };
    }
  });

  stage.addEventListener("pointermove", (e) => {
    if (!ptrs.has(e.pointerId)) return;
    ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (ptrs.size === 2 && pinch) {
      const [a, b] = [...ptrs.values()];
      const dist = Math.hypot(b.x - a.x, b.y - a.y) || 1;
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      tx += mx - pinch.mx;
      ty += my - pinch.my;
      zoomAt(dist / pinch.dist, mx, my, false);
      pinch = { dist, mx, my };
      suppressClick = true;
      return;
    }
    if (drag && drag.id === e.pointerId) {
      if (!drag.moved && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) > 5) {
        drag.moved = true;
        suppressClick = true;
        stage.classList.add("dragging");
        try { stage.setPointerCapture(e.pointerId); } catch (err) {}
      }
      if (drag.moved) {
        tx += e.clientX - drag.lx;
        ty += e.clientY - drag.ly;
        drag.lx = e.clientX;
        drag.ly = e.clientY;
        mobileOverview = false;
        applyTransform(false);
      }
    }
  });

  function endPtr(e) {
    const wasDrag = drag && drag.id === e.pointerId && drag.moved;
    ptrs.delete(e.pointerId);
    if (drag && drag.id === e.pointerId) drag = null;
    if (ptrs.size < 2) pinch = null;
    if (wasDrag) {
      stage.classList.remove("dragging");
      setTimeout(() => { suppressClick = false; }, 0);
    } else if (ptrs.size === 0) {
      suppressClick = false;
    }
  }
  stage.addEventListener("pointerup", endPtr);
  stage.addEventListener("pointercancel", endPtr);

  stage.addEventListener("click", (e) => {
    if (suppressClick) return;
    if (e.target.closest(".rm-node,.rm-tools,.rm-tracks")) return;
    if (selected) closeDrawer();
  });

  /* 缩放按钮、适应画布切换与「继续/开始」快捷定位 */
  $(".rm-zi").addEventListener("click", () => {
    const r = stage.getBoundingClientRect();
    zoomAt(1.24, r.left + r.width / 2, r.top + r.height / 2, true);
  });
  $(".rm-zo").addEventListener("click", () => {
    const r = stage.getBoundingClientRect();
    zoomAt(1 / 1.24, r.left + r.width / 2, r.top + r.height / 2, true);
  });
  $(".rm-fit").addEventListener("click", () => {
    if (mobile.matches && mobileOverview) focusNode(selected || nextTarget || "u01", true, 0.64);
    else fit(true);
  });
  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      const target = nextTarget || state.units[0] || "u01";
      openDrawer(target);
    });
  }
  function setTrack(tid) {
    if (!trackUnits.has(tid)) return;
    activeTrack = tid;
    try { localStorage.setItem("rmTrack", tid); } catch (e) {}
    state = { ...state, track: activeTrack, units: trackUnits.get(activeTrack) || allUnits };
    paintAll();
  }
  for (const b of trackBtns) {
    b.addEventListener("click", () => setTrack(b.dataset.track));
  }

  /* 节点悬停 / 选中时点亮相连曲线 */
  function paintEdges(hoverUid = null) {
    const t = state.track;
    const hGroup = hoverUid ? (nodeMap.get(hoverUid)?.dataset.group || "") : "";
    for (const e of edges) {
      const tracks = (e.dataset.tracks || "").split(" ");
      const inT = t === "all" || tracks.includes(t);
      const hit = hoverUid && (e.dataset.from === hoverUid || e.dataset.to === hoverUid
        || (hGroup && (e.dataset.from === hGroup || e.dataset.to === hGroup)));
      e.classList.toggle("dim", !inT);
      e.classList.toggle("active", inT && (t !== "all" || !!hit));
    }
  }

  for (const n of nodes) {
    const uid = n.dataset.unit;
    n.addEventListener("click", () => {
      if (suppressClick) return;
      if (selected === uid) closeDrawer(); else openDrawer(uid);
    });
    n.addEventListener("dblclick", () => {
      document.dispatchEvent(new CustomEvent("book:go", { detail: "#" + uid }));
    });
    n.addEventListener("mouseenter", () => paintEdges(uid));
    n.addEventListener("mouseleave", () => paintEdges(selected));
  }

  /* 抽屉内容与进度渲染 */
  function unitStats(uid) {
    const u = data[uid];
    if (!u) return { done: 0, total: 0, doneMin: 0, totalMin: 0, leftMin: 0, pct: 0, firstUnread: null };
    let done = 0, doneMin = 0, totalMin = 0, firstUnread = null;
    for (const [hid, key, , , m] of u.secs) {
      totalMin += m;
      if (state.read.has(key)) { done++; doneMin += m; }
      else if (!firstUnread) firstUnread = hid;
    }
    const pct = totalMin ? Math.round((doneMin / totalMin) * 100) : 0;
    return { done, total: u.secs.length, doneMin, totalMin, leftMin: totalMin - doneMin, pct, firstUnread };
  }

  function renderDrawer() {
    if (!selected || !data[selected]) return;
    const u = data[selected], st = unitStats(selected);
    const goHref = st.firstUnread && st.done > 0 ? `#${st.firstUnread}` : `#${selected}`;
    const goLabel = st.total && st.done === st.total ? "重读" : st.done > 0 ? "继续阅读" : "开始阅读";
    const leftText = !st.leftMin && st.total ? "已读完" : `${st.done}/${st.total} · 剩 ${st.leftMin} 分钟`;

    const secRows = u.secs.map(([hid, key, no, title, m]) => {
      const done = state.read.has(key);
      return `<li class="${done ? "read" : ""}">`
        + `<button type="button" class="rm-chk${done ? " on" : ""}" data-key="${escHtml(key)}" `
        + `aria-pressed="${done}" aria-label="${done ? "标为未读" : "标为已读"}" title="${done ? "标为未读" : "标为已读"}">`
        + `<svg class="i" aria-hidden="true"><use href="#i-check"/></svg></button>`
        + `<a class="rm-sl" href="#${escHtml(hid)}">${no ? `<span class="n">${escHtml(no)}</span>` : ""}<span>${title}</span></a>`
        + `<span class="rm-sm">${m} 分钟</span></li>`;
    }).join("");

    const chips = (ids) => ids.map((id) => {
      const v = data[id];
      return v ? `<button type="button" class="rm-chip" data-sel="${id}"><span class="n">${String(v.num).padStart(2, "0")}</span>${escHtml(v.short)}</button>` : "";
    }).join("");

    const allDone = st.total > 0 && st.done === st.total;
    const subParts = [u.part, u.chars ? `约 ${u.chars.toLocaleString("en-US")} 字` : ""].filter(Boolean);
    const filtered = state.track !== "all";
    const order = Object.keys(data).filter(id => id === selected || state.units.includes(id));
    const idx = order.indexOf(selected);
    const prev = filtered ? order.slice(Math.max(0, idx - 1), idx) : u.prev;
    const next = filtered ? order.slice(idx + 1, idx + 2) : u.next;
    drawer.innerHTML =
      `<div class="rm-dh"><div>${subParts.length ? `<div class="rm-dpart">${escHtml(subParts.join(" · "))}</div>` : ""}`
      + `<h2><span class="no">${u.num}</span>${escHtml(u.short)}</h2></div>`
      + `<button type="button" class="icon rm-close" aria-label="关闭" title="关闭"><svg class="i" aria-hidden="true"><use href="#i-x"/></svg></button></div>`
      + `<div class="rm-dmeta"><div class="rm-dbar"><i style="--p:${st.pct}%"></i></div>`
      + `<span class="rm-dcnt">${leftText}</span>`
      + `<a class="rm-go" href="${escHtml(goHref)}">${goLabel}</a></div>`
      + (u.thesis ? `<div class="rm-thesis">${u.thesis}</div>` : "")
      + `<div class="rm-dsec-row"><div class="rm-dsec-h">小节</div>`
      + `<button type="button" class="rm-all" data-unit="${escHtml(selected)}">${allDone ? "清空" : "全选"}</button></div>`
      + `<ul class="rm-list">${secRows}</ul>`
      + (prev.length ? `<div class="rm-dsec-h">${filtered ? "上一单元" : "相关基础"}</div><div class="rm-rel">${chips(prev)}</div>` : "")
      + (next.length ? `<div class="rm-dsec-h">${filtered ? "下一单元" : "延伸阅读"}</div><div class="rm-rel">${chips(next)}</div>` : "");
  }

  drawer.addEventListener("click", (e) => {
    if (e.target.closest(".rm-close")) { closeDrawer(); return; }
    const allBtn = e.target.closest(".rm-all[data-unit]");
    if (allBtn) {
      document.dispatchEvent(new CustomEvent("read:unit-toggle", { detail: allBtn.dataset.unit }));
      return;
    }
    const chk = e.target.closest(".rm-chk");
    if (chk) {
      document.dispatchEvent(new CustomEvent("read:toggle", { detail: chk.dataset.key }));
      return;
    }
    const chip = e.target.closest(".rm-chip[data-sel]");
    if (chip) { openDrawer(chip.dataset.sel); return; }
  });

  function openDrawer(uid) {
    selected = uid;
    nodes.forEach((n) => n.classList.toggle("sel", n.dataset.unit === uid));
    renderDrawer();
    drawer.hidden = false;
    drawer.scrollTop = 0;
    paintEdges(uid);
    requestAnimationFrame(() => focusNode(uid, true));
  }

  function closeDrawer() {
    if (!selected && drawer.hidden) return;
    selected = null;
    nodes.forEach((n) => n.classList.remove("sel"));
    drawer.hidden = true;
    paintEdges(null);
    if (!mobile.matches) requestAnimationFrame(() => fit(true));
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !drawer.hidden && root.classList.contains("on")) closeDrawer();
  });

  /* 同步阅读进度与路线高亮 */
  function paintAll() {
    const activeSet = new Set(state.units);
    let doneUnits = 0, totalMin = 0, doneMin = 0, firstNext = null;
    for (const uid of state.units) {
      const st = unitStats(uid);
      if (!firstNext && st.done < st.total) firstNext = uid;
    }
    nextTarget = firstNext;
    for (const n of nodes) {
      const uid = n.dataset.unit, st = unitStats(uid);
      const inT = state.track === "all" || activeSet.has(uid);
      n.classList.toggle("dim", !inT);
      n.classList.toggle("done", st.total > 0 && st.done === st.total);
      n.classList.toggle("part", st.done > 0 && st.done < st.total);
      const fill = $(".rm-bar i", n);
      if (fill) fill.style.setProperty("--p", `${st.pct}%`);
      if (inT) {
        totalMin += st.totalMin;
        doneMin += st.doneMin;
        if (st.total > 0 && st.done === st.total) doneUnits++;
      }
    }
    for (const g of groups) {
      const us = (g.dataset.units || "").split(",");
      const any = state.track === "all" || us.some((u) => activeSet.has(u));
      g.classList.toggle("dim", !any);
    }
    for (const b of trackBtns) {
      const on = b.dataset.track === state.track;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", String(on));
    }
    const circ = 2 * Math.PI * 14;
    const ratio = totalMin ? doneMin / totalMin : 0;
    const leftMin = Math.max(0, totalMin - doneMin);
    if (ringFill) ringFill.style.setProperty("--off", (circ * (1 - ratio)).toFixed(1));
    if (ringTxt) ringTxt.textContent = `${doneUnits}/${state.units.length}`;
    if (nextLbl) {
      if (!firstNext && state.units.length) nextLbl.textContent = "已读完";
      else if (firstNext) {
        const no = String(data[firstNext].num).padStart(2, "0");
        nextLbl.textContent = doneMin > 0 ? `继续 ${no}` : `从 ${no} 开始`;
      }
    }
    if (nextBtn) {
      const leftStr = !leftMin && state.units.length ? "已全部读完"
        : `剩 ${leftMin >= 120 ? (leftMin / 60).toFixed(1) + " 小时" : leftMin + " 分钟"}`;
      nextBtn.title = `当前路线 ${doneUnits}/${state.units.length} 单元 · ${leftStr}`;
    }
    paintEdges(selected);
    if (!drawer.hidden) renderDrawer();
  }

  document.addEventListener("read:change", (e) => {
    const d = e.detail || {};
    state = { read: new Set(d.read || []), track: activeTrack, units: trackUnits.get(activeTrack) || allUnits };
    paintAll();
  });

  document.addEventListener("nav:settled", () => {
    if (root.classList.contains("on") && !selected && !mobile.matches) fit(true);
  });

  document.addEventListener("unit:show", (e) => {
    if (e.detail === root) requestAnimationFrame(() => { if (!inited) initCamera(); else if (!selected && !mobile.matches) fit(false); });
  });
  addEventListener("resize", () => { if (root.classList.contains("on") && !selected) fit(false); });

  document.dispatchEvent(new CustomEvent("read:sync"));
  if (root.classList.contains("on")) requestAnimationFrame(initCamera);
})();
