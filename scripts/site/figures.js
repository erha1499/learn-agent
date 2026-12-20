// 正文里的图（scripts/diagrams.py 生成）：分步看、按路线看、按时间回放、现场抽样、悬停提示。
// 每张图要做什么写在 <figure data-play> 里；元素用 data-k（键）、data-t（时刻）、data-tip（提示）标记。
(() => {
  const NS = "http://www.w3.org/2000/svg";
  const ICON = {
    play: '<svg viewBox="0 0 16 16"><path d="M4.5 2.8v10.4L13 8z"/></svg>',
    pause: '<svg viewBox="0 0 16 16"><path d="M4 3h3v10H4zM9 3h3v10H9z"/></svg>',
    prev: '<svg viewBox="0 0 16 16"><path d="M10.5 3 5.5 8l5 5" class="s"/></svg>',
    next: '<svg viewBox="0 0 16 16"><path d="m5.5 3 5 5-5 5" class="s"/></svg>',
  };

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function button(label, icon) {
    const b = el("button", "dg-btn" + (icon ? " dg-icon" : ""));
    b.type = "button";
    if (icon) { b.innerHTML = ICON[icon]; b.setAttribute("aria-label", label); b.title = label; } else b.textContent = label;
    return b;
  }
  function setIcon(b, icon, label) { b.innerHTML = ICON[icon]; b.setAttribute("aria-label", label); b.title = label; }
  const visible = (fig) => fig.offsetParent !== null;
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const starPath = (a, k) =>            // 和 diagrams.py 的 star_path() 同一个公式
    `M0 ${-a[0]}Q${k} ${-k} ${a[1]} 0Q${k} ${k} 0 ${a[2]}Q${-k} ${k} ${-a[3]} 0Q${-k} ${-k} 0 ${-a[0]}Z`;
  const DOTS = [[1, -1], [1, 1], [-1, 1], [-1, -1]];

  /* 计数器换值时从旧数走到新数（单位相同才走，比如 6 条 → 12 条、¥0.0109 → ¥0.0052），0.4 秒 */
  const NUM = /-?\d[\d,]*(?:\.\d+)?/, counting = new WeakMap();
  function count(e, to, animate = true) {
    const from = e.textContent;
    cancelAnimationFrame(counting.get(e));
    const a = from.match(NUM), b = to.match(NUM);
    const pre = b && to.slice(0, b.index), post = b && to.slice(b.index + b[0].length);
    if (!animate || still.matches || from === to || !a || !b ||
        from.slice(0, a.index) !== pre || from.slice(a.index + a[0].length) !== post) { e.textContent = to; return; }
    const x0 = +a[0].replace(/,/g, ""), x1 = +b[0].replace(/,/g, "");
    const dec = (b[0].split(".")[1] || "").length;
    const fmt = (x) => x.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec,
      useGrouping: /,/.test(a[0] + b[0]) });
    const t0 = performance.now();
    const step = (now) => {
      const k = Math.min(1, (now - t0) / 400), ease = 1 - Math.pow(1 - k, 3);
      e.textContent = k < 1 ? pre + fmt(x0 + (x1 - x0) * ease) + post : to;
      if (k < 1) counting.set(e, requestAnimationFrame(step));
    };
    counting.set(e, requestAnimationFrame(step));
  }
  const dwell = (text) => Math.min(6500, 1500 + (text || "").length * 85);

  /* 一步里新出现的元素：带 data-ty 的字一个个打出来，带 mv 的从 --dx/--dy 那边滑到位 */
  const typing = new WeakMap();
  const PER = 28;                       // data-ty 写了毫秒数的，按这个速度从那一刻开始打（和 diagrams.py 的 Fig.typed 一致）
  function type(e) {
    const full = e.dataset.full || (e.dataset.full = e.textContent);
    cancelAnimationFrame(typing.get(e));
    if (still.matches || !full) { e.textContent = full; return; }
    const at = e.dataset.ty === "" ? -1 : +e.dataset.ty;
    const per = at >= 0 ? PER : Math.min(34, 1100 / full.length), t0 = performance.now() + Math.max(0, at);
    const step = (now) => {
      const n = Math.max(0, Math.min(full.length, Math.ceil((now - t0) / per)));
      e.textContent = full.slice(0, n);
      if (n < full.length) typing.set(e, requestAnimationFrame(step));
    };
    e.textContent = "";
    typing.set(e, requestAnimationFrame(step));
  }
  function appear(e) {
    for (const t of e.matches("[data-ty]") ? [e] : e.querySelectorAll("[data-ty]")) type(t);
    if (e.classList.contains("mv") && !still.matches) {
      e.classList.remove("arrive");
      void e.getBoundingClientRect();
      e.classList.add("arrive");
    }
  }

  function initFigure(fig) {
    if (fig.dataset.dgInit) return;
    fig.dataset.dgInit = "1";
    const svg = fig.querySelector("svg");
    tips(fig, svg);
    if (!fig.dataset.play) return;
    const spec = JSON.parse(fig.dataset.play);
    const bar = el("div", "dg-bar");
    const say = el("div", "dg-say");
    say.setAttribute("aria-live", "polite");
    say.hidden = true;
    fig.append(bar, say);
    const caption = (text, fade) => {           // 分步换说明时淡入；回放每帧都在改，不淡
      if (fade && text && text !== say.textContent) { say.classList.remove("in"); void say.offsetWidth; say.classList.add("in"); }
      say.textContent = text || "";
      say.hidden = !text;
    };
    if (spec.steps || spec.paths) stepper(fig, svg, bar, caption, spec);
    if (spec.pick) picker(fig, svg, bar, caption, spec);
    if (spec.switches) switches(fig, svg, bar, caption, spec.switches);
    if (spec.costlab) costlab(svg, bar, caption, spec.costlab);
    if (spec.passklab) passklab(svg, bar, caption, spec.passklab);
    if (spec.budgetlab) budgetlab(svg, bar, caption, spec.budgetlab);
    if (spec.clock) clock(fig, svg, bar, caption, spec.clock);
    if (spec.sample) sampler(svg, bar, caption, spec.sample);
    if (spec.slider) slider(svg, bar, caption, spec.slider);
    if (spec.say && !spec.steps && !spec.paths && !spec.pick) caption(spec.say, false);
    if (!bar.childElementCount) bar.hidden = true;
  }
  function initUnit(root) {
    if (!root) return;
    for (const fig of root.querySelectorAll("figure.dg")) initFigure(fig);
  }
  document.addEventListener("unit:show", (e) => initUnit(e.detail));
  initUnit(document.querySelector("article.unit.on") || document);

  /* 每行显示原始代价，只在满足证据要求的方案中标出最低值。 */
  function slider(svg, bar, caption, s) {
    const part = (id, seg) => svg.querySelector(`[data-row="${id}"][data-seg="${seg}"]`);
    const rows = s.rows.map(([id, panel, name, wrong, abst, eligible]) =>
      ({ panel, name, wrong, abst, eligible, n: part(id, "n"), w: part(id, "w"), a: part(id, "a"), v: part(id, "v") }));
    const label = svg.querySelector('[data-seg="r"]');
    const fmt = (x) => String(Math.round(x * 10) / 10);
    const ctrl = ctrlRange(s.ctrl || "答错代价", s.min, s.max, s.step, s.value, (v) => `${fmt(v)}×`);
    ctrl.input.setAttribute("aria-label", s.aria);
    bar.append(ctrl.wrap);

    function draw() {
      const r = +ctrl.input.value;
      ctrl.out.textContent = `${fmt(r)}×`;
      const cost = (x) => x.wrong * r + x.abst;
      const scale = (s.x1 - s.x0) / Math.max(...rows.map(cost));
      const best = s.panels.map((_, p) => Math.min(...rows.filter((x) => x.panel === p && x.eligible).map(cost)));
      const isBest = (x) => x.eligible && cost(x) === best[x.panel];
      label.textContent = s.label.replace("{r}", fmt(r));
      for (const x of rows) {
        const ww = x.wrong * r * scale, aw = x.abst * scale, top = isBest(x);
        x.w.setAttribute("width", ww.toFixed(1));
        x.w.style.display = ww > 0 ? "" : "none";
        x.a.setAttribute("x", (s.x0 + ww).toFixed(1));
        x.a.setAttribute("width", aw.toFixed(1));
        x.a.style.display = aw > 0 ? "" : "none";
        x.v.setAttribute("x", (s.x0 + ww + aw + 6).toFixed(1));
        x.v.textContent = fmt(cost(x));
        x.v.setAttribute("class", top ? "ka" : "m");
        x.n.setAttribute("class", top ? "t" : "m");
        for (const label of [x.n, x.v]) label.style.fontWeight = top ? "700" : "400";
      }
      caption(s.panels.map((p, k) => {
        const winners = rows.filter((x) => x.panel === k && isBest(x)).map((x) => x.name);
        return `${p}时，${winners.join("和")}${winners.length > 1 ? "并列" : ""}代价最低（${fmt(best[k])}）。`;
      }).join(""));
    }
    ctrl.input.addEventListener("input", draw);
    draw();
  }

  /* 直接切换场景的对照按钮（如缓存前缀击穿、上下文压缩策略） */
  function picker(fig, svg, bar, caption, spec) {
    const items = [...svg.querySelectorAll("[data-k]")].map((e) => ({ e, keys: e.dataset.k.split(" ") }));
    const vals = [...svg.querySelectorAll("[data-v]")].map((e) => ({ e, key: e.dataset.v, init: e.textContent }));
    if (spec.dim) fig.style.setProperty("--dg-dim", spec.dim);
    const list = spec.pick;
    const row = el("div", "dg-paths");
    let cur = 0, touched = false;
    const btns = list.map((st, k) => {
      const b = button(st.label);
      b.addEventListener("click", () => { touched = true; fig.classList.add("live"); select(k); });
      row.append(b);
      return b;
    });
    bar.append(row);

    function select(k) {
      const prevVals = list[cur] && list[cur].vals;
      cur = Math.max(0, Math.min(k, list.length - 1));
      const st = list[cur];
      const on = new Set(st.on || []), off = new Set(st.off || []);
      for (const { e, keys } of items) {
        const hidden = keys.some((x) => off.has(x));
        const lit = !hidden && keys.some((x) => on.has(x));
        e.classList.toggle("off", hidden);
        e.classList.toggle("on", lit);
        e.classList.toggle("dim", !hidden && !lit && on.size > 0);
      }
      for (const v of vals) {
        const t = st.vals ? st.vals[v.key] : v.init;
        count(v.e, t);
        v.e.classList.toggle("chg", !!touched && !!prevVals && prevVals[v.key] !== t);
      }
      btns.forEach((b, idx) => b.classList.toggle("sel", idx === cur));
      caption(st.say, touched);
    }
    fig.addEventListener("dg:goto", (e) => {
      if (e.detail && e.detail.pick != null) select(e.detail.pick);
    });
    select(0);
  }

  /* 独立开关对照台（如 Harness 三个机制开关） */
  function switches(fig, svg, bar, caption, s) {
    const items = [...svg.querySelectorAll("[data-k]")].map((e) => ({ e, keys: e.dataset.k.split(" ") }));
    const state = s.items.map((it) => it.on !== false);
    const row = el("div", "dg-paths");
    const btns = s.items.map((it, idx) => {
      const b = button(it.label);
      b.classList.add("dg-tog");
      b.title = "点击开关此机制";
      b.addEventListener("click", () => { state[idx] = !state[idx]; draw(true); });
      row.append(b);
      return b;
    });
    bar.append(row);

    function draw(fade) {
      const activeKeys = new Set(s.base || []);
      const offKeys = new Set();
      s.items.forEach((it, idx) => {
        btns[idx].classList.toggle("sel", state[idx]);
        btns[idx].setAttribute("aria-pressed", String(state[idx]));
        const target = state[idx] ? activeKeys : offKeys;
        (it.keys || []).forEach((k) => target.add(k));
        const badge = svg.querySelector(`[data-seg="st-${it.id}"]`);
        const txt = svg.querySelector(`[data-seg="tx-${it.id}"]`);
        if (badge) badge.setAttribute("class", state[idx] ? "k" : "w");
        if (txt) {
          txt.textContent = state[idx] ? it.ok : it.fail;
          txt.setAttribute("class", state[idx] ? "ka" : "wa");
        }
      });
      for (const { e, keys } of items) {
        const dim = keys.some((k) => offKeys.has(k));
        const lit = !dim && keys.some((k) => activeKeys.has(k));
        e.classList.toggle("dim", dim);
        e.classList.toggle("on", lit);
      }
      const leaks = s.items.filter((_, idx) => !state[idx]).map((it) => it.leak);
      caption(leaks.length ? `关掉后漏过的失败：${leaks.join("；")}。` : s.all_ok, fade);
    }
    draw(false);
  }

  function ctrlRange(label, min, max, step, value, fmt) {
    const wrap = el("label", "dg-ctrl");
    wrap.append(document.createTextNode(label));
    const input = el("input");
    Object.assign(input, { type: "range", min, max, step, value });
    input.setAttribute("aria-label", label);
    const out = el("span", "v", fmt(value));
    wrap.append(input, out);
    return { wrap, input, out };
  }

  /* 单元一：每轮重发历史，只有前一轮已经输入过的部分参与缓存估算。 */
  function costlab(svg, bar, caption, s) {
    const q = (seg) => svg.querySelector(`[data-seg="${seg}"]`);
    const lab = el("div", "dg-lab");
    const turns = ctrlRange("轮数", 1, 12, 1, s.turns, (v) => `${v} 轮`);
    let noisy = true, cached = false;
    const bTool = button("长列表");
    const bCache = button("复用前缀");
    bTool.classList.add("dg-tog");
    bCache.classList.add("dg-tog");
    bTool.title = "切换工具返回长度（长列表 / 精简）";
    bCache.title = "假设重复输入的 80% 命中缓存";
    lab.append(turns.wrap, bTool, bCache);
    bar.append(lab);

    function draw() {
      const n = +turns.input.value;
      turns.out.textContent = `${n} 轮`;
      bTool.classList.toggle("sel", noisy);
      bCache.classList.toggle("sel", cached);
      bTool.setAttribute("aria-pressed", String(noisy));
      bCache.setAttribute("aria-pressed", String(cached));
      const base = s.base, out = s.out, tool = noisy ? s.noisy : s.clean;
      const totIn = n * base + (n * (n - 1) / 2) * (tool + out);
      const totOut = n * out;
      const lastIn = base + (n - 1) * (tool + out);
      const repeated = totIn - lastIn;
      const hitIn = cached ? Math.round(repeated * 0.8) : 0;
      const cost = ((totIn - hitIn) * 0.8 + hitIn * 0.16 + totOut * 2.0) / 1e6;
      const maxTotal = 12 * (base + out) + 66 * (s.noisy + out);
      const scale = (s.w - 2) / maxTotal;
      const wIn = Math.max(4, totIn * scale);
      const wHit = hitIn * scale;
      const wOut = Math.max(2, totOut * scale);
      q("in").setAttribute("width", wIn.toFixed(1));
      q("hit").setAttribute("width", wHit.toFixed(1));
      q("out").setAttribute("x", (s.x0 + wIn + 2).toFixed(1));
      q("out").setAttribute("width", wOut.toFixed(1));
      q("lbl").textContent = `${n} 轮 · ${noisy ? "长列表" : "精简"} · 缓存${cached ? "开" : "关"}`;
      q("cost").textContent = `¥${cost.toFixed(4)}`;
      q("nums").textContent = `累计输入 ${totIn.toLocaleString("en-US")} · 输出 ${totOut.toLocaleString("en-US")}（输入占 ${Math.round(totIn / (totIn + totOut) * 100)}%）`;
      caption(n === 1 ? "第一轮还没有上轮结果，改变列表长度或打开缓存都不影响这次估价。"
        : `第 ${n} 轮要带上前 ${n - 1} 轮的结果。累计有 ${repeated.toLocaleString("en-US")} 个输入 token 是重复发送的。`
          + (cached ? `假设其中 80% 命中缓存，约 ${hitIn.toLocaleString("en-US")} 个按折扣计费。` : "这里都按原价计费。"));
    }
    turns.input.addEventListener("input", draw);
    bTool.addEventListener("click", () => { noisy = !noisy; draw(); });
    bCache.addEventListener("click", () => { cached = !cached; draw(); });
    draw();
  }

  /* Lab 5：pass@k 与 pass^k 直觉滑块（单元十七 u17-passk） */
  function passklab(svg, bar, caption, s) {
    const q = (seg) => svg.querySelector(`[data-seg="${seg}"]`);
    const lab = el("div", "dg-lab");
    const cp = ctrlRange("单题成功率", 60, 98, 1, s.p, (v) => `${v}%`);
    const ck = ctrlRange("尝试次数 k", 1, 8, 1, s.k, (v) => `${v} 次`);
    lab.append(cp.wrap, ck.wrap);
    bar.append(lab);

    function draw() {
      const p = +cp.input.value / 100, k = +ck.input.value;
      cp.out.textContent = `${Math.round(p * 100)}%`;
      ck.out.textContent = `${k} 次`;
      const atK = (1 - Math.pow(1 - p, k)) * 100;
      const powK = Math.pow(p, k) * 100;
      q("atk-bar").setAttribute("width", (atK / 100 * s.w).toFixed(1));
      q("pow-bar").setAttribute("width", (powK / 100 * s.w).toFixed(1));
      q("atk-val").textContent = `${atK.toFixed(1)}%`;
      q("pow-val").textContent = `${powK.toFixed(1)}%`;
      const pPct = Math.round(p * 100);
      const pDec = (p).toFixed(2).replace(/0$/, ""), qDec = (1 - p).toFixed(2).replace(/0$/, "");
      q("atk-lbl").textContent = `pass@${k} = 1−${qDec}^${k}（至少对一次）`;
      q("pow-lbl").textContent = `pass^${k} = ${pDec}^${k}（${k} 次全对）`;
      const ttl = q("title");
      if (ttl) ttl.textContent = `假设单题成功率 ${pPct}%，独立尝试 ${k} 次`;
      caption(`单题独立尝试 ${k} 次，至少答对一次的概率为 ${atK.toFixed(1)}%，每次都对的概率为 ${powK.toFixed(1)}%。`);
    }
    cp.input.addEventListener("input", draw);
    ck.input.addEventListener("input", draw);
    draw();
  }

  /* Lab 6：固定运行次数下“加用例 vs 多跑几遍”误差条滑块（单元二十一 u21-budget） */
  function budgetlab(svg, bar, caption, s) {
    const q = (seg) => svg.querySelector(`[data-seg="${seg}"]`);
    const lab = el("div", "dg-lab");
    const sp = ctrlRange("预算分配", 0, s.splits.length - 1, 1, s.init, (i) => `${s.splits[i][0]}题×${s.splits[i][1]}遍`);
    lab.append(sp.wrap);
    bar.append(lab);

    function draw() {
      const [N, R] = s.splits[+sp.input.value];
      sp.out.textContent = `${N}题×${R}遍`;
      const luck = R > 1 ? 1.96 * Math.sqrt(s.vw / (N * R)) * 100 : null;
      const gen = 1.96 * Math.sqrt((s.vb + s.vw / R) / N) * 100;
      const clamp = (v) => Math.min(s.max, v);
      const lBar = q("luck-bar"), lVal = q("luck-val");
      if (luck != null) {
        lBar.setAttribute("width", (clamp(luck) / s.max * s.w).toFixed(1));
        lVal.textContent = luck.toFixed(1);
      } else {
        lBar.setAttribute("width", "0");
        lVal.textContent = "无法单独估计";
      }
      q("gen-bar").setAttribute("width", (clamp(gen) / s.max * s.w).toFixed(1));
      q("gen-val").textContent = gen.toFixed(1);
      q("split").textContent = `${N} 题 × ${R} 遍，共 ${N * R} 次运行`;
      for (const rEl of svg.querySelectorAll("[data-split]")) {
        const hit = rEl.dataset.split === `${N}x${R}`;
        rEl.setAttribute("class", hit ? "k" : "p");
      }
      caption(luck != null
        ? `每题跑 ${R} 遍。固定这 ${N} 题，区间半宽为 ${luck.toFixed(1)} 个百分点。换一批同类题，半宽为 ${gen.toFixed(1)} 个百分点。`
        : `每题只跑一遍，换题时的半宽估计为 ${gen.toFixed(1)} 个百分点。这一批结果本身无法分辨同一题重复运行会怎样波动。`);
    }
    sp.input.addEventListener("input", draw);
    draw();
  }

  /* 分步：每一步点亮几个键，其余变淡；show 里的键到那一步才出现，off 里的键这一步藏起来；
     vals 改写带 data-v 的字（计数器），比上一步变了的标成强调色 */
  function stepper(fig, svg, bar, caption, spec) {
    const items = [...svg.querySelectorAll("[data-k]")].map((e) => ({ e, keys: e.dataset.k.split(" ") }));
    const vals = [...svg.querySelectorAll("[data-v]")].map((e) => ({ e, key: e.dataset.v, init: e.textContent }));
    if (spec.dim) fig.style.setProperty("--dg-dim", spec.dim);
    const paths = spec.paths || [{ steps: spec.steps }];
    let path = 0, i = -1, timer = null;
    const mark = svg.querySelector("[data-spark]");
    const mood = mark ? spark(fig, mark) : null;

    const ctl = el("div", "dg-steps");
    const play = button("播放", "play"), prev = button("上一步", "prev"), next = button("下一步", "next");
    const dots = el("div", "dg-dots");
    const cnt = el("span", "dg-cnt");
    const overview = button("全图");
    ctl.append(play, prev, dots, next, cnt, overview);
    bar.append(ctl);
    let chooser = null;
    if (spec.paths) {
      chooser = el("div", "dg-paths");
      spec.paths.forEach((p, k) => {
        const b = button(p.label);
        b.addEventListener("click", () => { choose(k); go(0); });
        chooser.append(b);
      });
      bar.append(chooser);
    }

    const steps = () => (path < 0 ? [] : paths[path].steps);

    function buildDots() {
      dots.replaceChildren(...steps().map((s, k) => {
        const d = el("button", "dg-dot");
        d.type = "button";
        d.setAttribute("aria-label", `第 ${k + 1} 步`);
        d.title = `第 ${k + 1} 步`;
        d.addEventListener("click", () => { stop(); go(k); });
        return d;
      }));
    }

    function render() {
      const ss = steps(), st = ss[i];
      const on = new Set(st ? st.on || [] : []);
      const off = new Set(st ? st.off || [] : []);
      const gated = new Set(ss.flatMap((s) => s.show || []));
      const seen = new Set(ss.slice(0, i + 1).flatMap((s) => s.show || []));
      const shown = (k) => !gated.has(k) || seen.has(k);
      const fresh = [];
      for (const { e, keys } of items) {
        const hidden = !!st && (!keys.some(shown) || keys.some((k) => off.has(k)));
        const lit = !hidden && keys.some((k) => on.has(k));
        const only = e.hasAttribute("data-only");
        const was = !e.classList.contains("off") && (!only || e.classList.contains("on"));
        if (st && !was && !hidden && (!only || lit)) fresh.push(e);
        e.classList.toggle("off", hidden);
        e.classList.toggle("on", lit);
        e.classList.toggle("dim", !hidden && !lit && on.size > 0);
      }
      const now = st && st.vals, before = i > 0 && ss[i - 1].vals;
      for (const v of vals) {
        const t = now ? now[v.key] : v.init;
        count(v.e, t, !!st);
        v.e.classList.toggle("chg", !!before && before[v.key] !== t);
      }
      caption(st ? st.say : "", !!st);
      if (mood) mood((st && st.spark) || "idle", !!st);
      fresh.forEach(appear);
      reveal(svg, items.filter((x) => x.e.classList.contains("on")).map((x) => x.e));
      [...dots.children].forEach((d, k) => {
        d.classList.toggle("cur", k === i);
        d.classList.toggle("done", k < i);
      });
      prev.disabled = i <= 0;
      next.disabled = i >= ss.length - 1;
      overview.hidden = !st;
      cnt.textContent = st ? `${i + 1}/${ss.length}` : "";
      ctl.hidden = !ss.length;
      if (chooser) [...chooser.children].forEach((b, k) => b.classList.toggle("sel", !!st && k === path));
    }

    function go(k) {
      fig.classList.add("live");
      i = Math.max(0, Math.min(k, steps().length - 1));
      render();
    }
    function stop() { clearTimeout(timer); timer = null; setIcon(play, "play", "播放"); }
    function tick() {
      const ss = steps();
      if (i >= ss.length - 1 || !visible(fig)) return stop();
      go(i + 1);
      timer = setTimeout(tick, dwell(ss[i].say));
    }
    function start() {
      stop();
      if (i >= steps().length - 1) i = -1;
      setIcon(play, "pause", "暂停");
      tick();
    }
    function choose(k) { stop(); path = k; i = -1; buildDots(); }

    play.addEventListener("click", () => (timer ? stop() : start()));
    overview.addEventListener("click", () => {
      stop();
      i = -1;
      fig.classList.remove("live");
      for (const t of svg.querySelectorAll("[data-ty][data-full]")) {
        cancelAnimationFrame(typing.get(t));
        t.textContent = t.dataset.full;
      }
      svg.querySelectorAll(".arrive").forEach((e) => e.classList.remove("arrive"));
      play.focus({ preventScroll: true });
      render();
    });
    prev.addEventListener("click", () => { stop(); go(i - 1); });
    next.addEventListener("click", () => { stop(); go(i + 1); });
    bar.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      stop();
      if (i >= 0 || e.key === "ArrowRight") go(i + (e.key === "ArrowRight" ? 1 : -1));
    });
    fig.addEventListener("dg:goto", (e) => {
      const { path: p = 0, step = 0 } = e.detail || {};
      stop();
      if (p !== path && p >= 0 && p < paths.length) choose(p);
      go(step);
    });
    // 初看保持静态全图，播放或定位到某步时再突出局部。
    buildDots();
    render();
  }

  /* 模型的状态标记（diagrams.py 的 spark()）：四角星和斜角上四个小点，每一步换一种动作。
     idle 慢慢呼吸；think 四个角轮流伸缩、慢慢转，小点跟着一圈圈亮；call 交出工具调用：一收一放、转过 45 度、
     小点往外弹；wait 等工具，缩小静止；done 转正、腰变粗、轻轻胀一下，小点散掉。
     每帧把当前姿态往目标姿态拉一点，所以换状态时是接着上一个姿态过渡，不会跳。 */
  function spark(fig, g) {
    const inner = g.firstElementChild, star = inner.querySelector("path"), dots = [...inner.querySelectorAll("circle")];
    const pose = { a: [1, 1, 1, 1], k: 0.16, rot: 0, s: 1, r: 0.62, o: [0.3, 0.3, 0.3, 0.3] };
    let mood = "idle", since = 0, base = 0, raf = 0, last = 0, onScreen = false, live = false;
    const now = () => performance.now() / 1000;
    const W = Math.PI / 2;

    function aim(m, T, t) {          // T：全局时间；t：进入这个状态多久了
      const hold = (a, k, rot, s, r, o) => ({ a: [a, a, a, a], k, rot, s, r, o: [o, o, o, o] });
      if (m === "think") return {
        a: [0, 1, 2, 3].map((i) => 0.78 + 0.22 * Math.sin(3.4 * T - i * W)), k: 0.13, rot: base + 38 * t, s: 1, r: 0.66,
        o: [0, 1, 2, 3].map((i) => 0.18 + 0.5 * Math.max(0, Math.sin(3.4 * T - i * W - W / 2))) };
      if (m === "call") return hold(t < 0.16 ? 0.55 : 1.04, 0.15, base + 45, 1, t < 0.5 ? 0.86 : 0.7, t < 0.5 ? 0.6 : 0.3);
      if (m === "wait") return hold(0.82, 0.15, base, 0.92, 0.6, 0.18);
      if (m === "done") return hold(1, 0.21, base, 1 + 0.13 * Math.exp(-(((t - 0.28) / 0.14) ** 2)), 0.74, 0);
      return hold(1 + 0.035 * Math.sin(1.3 * T), 0.16, base, 1, 0.62, 0.3);
    }
    function draw() {
      const f = (x) => +x.toFixed(3);
      star.setAttribute("d", starPath(pose.a.map(f), f(pose.k)));
      inner.setAttribute("transform", `rotate(${f(pose.rot)}) scale(${f(pose.s)})`);
      dots.forEach((d, i) => {
        const r = pose.r / Math.SQRT2;
        d.setAttribute("cx", f(DOTS[i][0] * r));
        d.setAttribute("cy", f(DOTS[i][1] * r));
        d.setAttribute("opacity", f(pose.o[i]));
      });
    }
    function settle(m) {             // 不动的时候：直接摆到这个状态的代表姿态
      const p = aim(m, 0.9, 0.9);
      Object.assign(pose, p, { a: [...p.a], o: [...p.o] });
      draw();
    }
    function frame(ms) {
      raf = 0;
      if (!onScreen || document.hidden || still.matches) return;
      const T = ms / 1000, dt = Math.min(0.05, last ? T - last : 0.016);
      last = T;
      const p = aim(mood, T, T - since), pull = 1 - Math.exp(-dt / 0.09);
      for (let i = 0; i < 4; i++) {
        pose.a[i] += (p.a[i] - pose.a[i]) * pull;
        pose.o[i] += (p.o[i] - pose.o[i]) * pull;
      }
      for (const key of ["k", "rot", "s", "r"]) pose[key] += (p[key] - pose[key]) * pull;
      draw();
      raf = requestAnimationFrame(frame);
    }
    function run() {
      if (raf || !live || !onScreen || document.hidden || still.matches) return;
      last = 0;
      raf = requestAnimationFrame(frame);
    }
    new IntersectionObserver(([e]) => { onScreen = e.isIntersecting; run(); }).observe(fig);
    document.addEventListener("visibilitychange", run);
    return (m, moving = true) => {
      if (!moving) {
        live = false;
        cancelAnimationFrame(raf);
        raf = 0;
        mood = m;
        return settle(m);
      }
      if (m === mood && live) return;
      base = Math.round(pose.rot / 90) * 90;   // 新动作从最近的正位开始转
      mood = m;
      since = now();
      if (still.matches) return settle(m);
      live = true;       // 读者开始放以后才动
      run();
    };
  }

  /* 窄屏上图比屏幕宽、可以横向滚动：把点亮的部分滚进视野 */
  function reveal(svg, lit) {
    const wrap = svg.parentElement;
    if (!lit.length || wrap.scrollWidth <= wrap.clientWidth) return;
    const box = wrap.getBoundingClientRect();
    const rects = lit.map((e) => e.getBoundingClientRect());
    const left = Math.min(...rects.map((r) => r.left)) - box.left + wrap.scrollLeft;
    const right = Math.max(...rects.map((r) => r.right)) - box.left + wrap.scrollLeft;
    if (left >= wrap.scrollLeft && right <= wrap.scrollLeft + wrap.clientWidth) return;
    const target = right - left > wrap.clientWidth ? left - 8 : (left + right - wrap.clientWidth) / 2;
    wrap.scrollTo({ left: Math.max(0, target), behavior: "smooth" });
  }

  /* 按时间回放：data-t 是元素出现的时刻（秒），一条竖线跟着走，下面数着两行各写了多少 token */
  function clock(fig, svg, bar, caption, c) {
    const timed = [...svg.querySelectorAll("[data-t]")].map((e) => [e, +e.dataset.t]);
    const head = document.createElementNS(NS, "line");
    head.setAttribute("class", "dg-head");
    head.setAttribute("y1", c.top);
    head.setAttribute("y2", c.bottom);
    head.style.display = "none";
    svg.append(head);
    const play = el("button", "dg-btn dg-play-lbl");
    play.type = "button";
    const setPlay = (on) => {
      play.innerHTML = `${ICON[on ? "pause" : "play"]}<span>${on ? "暂停" : "回放"}</span>`;
      play.title = on ? "暂停" : "按时间回放";
    };
    setPlay(false);
    const overview = button("全图");
    overview.hidden = true;
    bar.append(play, overview);
    let elapsed = 0, last = 0, running = false, pending = null;

    function draw(t) {
      for (const [e, at] of timed) e.classList.toggle("off", at > t);
      const x = c.x0 + t * c.s;
      head.setAttribute("x1", x);
      head.setAttribute("x2", x);
      head.style.display = "";
      const tokens = c.rows.map(([name, n, end]) =>
        `${name} ${Math.round(Math.max(0, Math.min(1, (t - c.first) / (end - c.first))) * n)} token`);
      caption(`${t.toFixed(1)} 秒　${tokens.join(" · ")}`);
    }
    function frame(now) {
      if (!running) return;
      elapsed += (now - last) / 1000;
      last = now;
      const t = Math.min(elapsed, c.end);
      draw(t);
      if (t >= c.end) return reset();
      if (!visible(fig)) return halt();
      pending = requestAnimationFrame(frame);
    }
    function halt() { cancelAnimationFrame(pending); running = false; setPlay(false); }
    function reset() {
      halt();
      elapsed = c.end;
      for (const [e] of timed) e.classList.remove("off");
      head.style.display = "none";
      overview.hidden = true;
      caption(c.done);
    }
    function begin() {
      if (elapsed >= c.end) elapsed = 0;
      running = true;
      overview.hidden = false;
      last = performance.now();
      setPlay(true);
      pending = requestAnimationFrame(frame);
    }
    play.addEventListener("click", () => (running ? halt() : begin()));
    overview.addEventListener("click", () => { reset(); play.focus({ preventScroll: true }); });
    reset();
  }

  /* 现场抽样：每次从录下的用例里有放回地抽 n 条、每条跑一遍，分数落成一个点 */
  function sampler(svg, bar, caption, s) {
    const layer = document.createElementNS(NS, "g");
    layer.setAttribute("class", "dg-sample");
    svg.append(layer);
    const one = button("抽 1 次"), many = button("抽 100 次"), clear = button("清空");
    bar.append(one, many, clear);
    const X = (v) => s.x0 + (v - s.lo) / (s.hi - s.lo) * (s.x1 - s.x0);
    let rounds = 0, pending = null;
    const inside = s.rows.map(() => 0);

    function round() {
      s.rows.forEach(([n, y, lo, hi], r) => {
        let hits = 0;
        for (let k = 0; k < n; k++) if (Math.random() < s.p[Math.floor(Math.random() * s.p.length)]) hits++;
        const v = (hits / n) * 100;
        if (v >= lo - 0.05 && v <= hi + 0.05) inside[r]++;
        const dot = document.createElementNS(NS, "circle");
        dot.setAttribute("cx", X(v).toFixed(1));
        dot.setAttribute("cy", (y + (Math.random() - 0.5) * 14).toFixed(1));
        dot.setAttribute("r", 3);
        layer.append(dot);
      });
      rounds++;
      while (layer.childElementCount > 4000) layer.firstChild.remove();
    }
    function report() {
      const share = s.rows.map(([n], r) => `${n} 条 ${Math.round((inside[r] / rounds) * 100)}%`);
      caption(`抽了 ${rounds} 次，落在横条里的：${share.join(" · ")}`);
    }
    one.addEventListener("click", () => { round(); report(); });
    many.addEventListener("click", () => {
      if (pending !== null) return;
      let left = 100;
      const batch = () => {
        for (let k = 0; k < 4 && left > 0; k++, left--) round();
        report();
        pending = left > 0 ? requestAnimationFrame(batch) : null;
      };
      batch();
    });
    clear.addEventListener("click", () => {
      cancelAnimationFrame(pending);
      pending = null;
      layer.replaceChildren();
      rounds = 0;
      inside.fill(0);
      caption("");
    });
  }

  /* 悬停提示：鼠标停在带 data-tip 的元素上，或者手指点一下 */
  function tips(fig, svg) {
    if (!svg || !svg.querySelector("[data-tip]")) return;
    const tip = el("div", "dg-tip");
    tip.hidden = true;
    fig.append(tip);
    let cur = null;
    function show(e) {
      const t = e.target.closest && e.target.closest("[data-tip]");
      if (t !== cur) {
        if (cur) cur.classList.remove("hov");
        cur = t;
        if (t) { t.classList.add("hov"); tip.textContent = t.dataset.tip; }
        tip.hidden = !t;
      }
      if (!t) return;
      const box = fig.getBoundingClientRect();
      let x = e.clientX - box.left + 14;
      if (x + tip.offsetWidth > box.width) x = e.clientX - box.left - tip.offsetWidth - 14;
      tip.style.left = Math.max(0, x) + "px";
      tip.style.top = e.clientY - box.top + 16 + "px";
    }
    function hide() {
      if (cur) cur.classList.remove("hov");
      cur = null;
      tip.hidden = true;
    }
    svg.addEventListener("pointermove", show);
    svg.addEventListener("pointerdown", show);
    svg.addEventListener("pointerleave", (e) => { if (e.pointerType !== "touch") hide(); });
    document.addEventListener("pointerdown", (e) => { if (!svg.contains(e.target)) hide(); });
  }
})();
