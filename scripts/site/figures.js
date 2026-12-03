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
    if (icon) { b.innerHTML = ICON[icon]; b.setAttribute("aria-label", label); } else b.textContent = label;
    return b;
  }
  function setIcon(b, icon, label) { b.innerHTML = ICON[icon]; b.setAttribute("aria-label", label); }
  const visible = (fig) => fig.offsetParent !== null;
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const starPath = (a, k) =>            // 和 diagrams.py 的 star_path() 同一个公式
    `M0 ${-a[0]}Q${k} ${-k} ${a[1]} 0Q${k} ${k} 0 ${a[2]}Q${-k} ${k} ${-a[3]} 0Q${-k} ${-k} 0 ${-a[0]}Z`;
  const DOTS = [[1, -1], [1, 1], [-1, 1], [-1, -1]];

  /* 计数器换值时从旧数走到新数（单位相同才走，比如 6 条 → 12 条、¥0.0109 → ¥0.0052），0.4 秒 */
  const NUM = /-?\d[\d,]*(?:\.\d+)?/, counting = new WeakMap();
  function count(e, to) {
    const from = e.textContent;
    cancelAnimationFrame(counting.get(e));
    const a = from.match(NUM), b = to.match(NUM);
    const pre = b && to.slice(0, b.index), post = b && to.slice(b.index + b[0].length);
    if (still.matches || from === to || !a || !b ||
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

  /* 滚到图上就自动放：图大半进了视野才开始，滚走了就停、滚回来接着放；读者自己动过控件就不再自动放 */
  function onView(fig, enter, leave) {
    new IntersectionObserver(([e]) => (e.isIntersecting ? enter() : leave()), { threshold: 0.55 }).observe(fig);
  }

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

  for (const fig of document.querySelectorAll("figure.dg")) {
    const svg = fig.querySelector("svg");
    tips(fig, svg);
    if (!fig.dataset.play) continue;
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
    if (spec.clock) clock(fig, svg, bar, caption, spec.clock);
    if (spec.sample) sampler(svg, bar, caption, spec.sample);
    if (spec.slider) slider(svg, bar, caption, spec.slider);
  }

  /* 拖动一个参数：每一行按“答错数 × r + 转人工数”重画，每组最短的那一行标出来 */
  function slider(svg, bar, caption, s) {
    const part = (id, seg) => svg.querySelector(`[data-row="${id}"][data-seg="${seg}"]`);
    const rows = s.rows.map(([id, panel, name, wrong, abst]) =>
      ({ panel, name, wrong, abst, n: part(id, "n"), w: part(id, "w"), a: part(id, "a"), v: part(id, "v") }));
    const label = svg.querySelector('[data-seg="r"]');
    const input = el("input", "dg-range");
    Object.assign(input, { type: "range", min: s.min, max: s.max, step: s.step, value: s.value });
    input.setAttribute("aria-label", s.aria);
    bar.append(input);
    const fmt = (x) => String(Math.round(x * 10) / 10);

    function draw() {
      const r = +input.value;
      const cost = (x) => x.wrong * r + x.abst;
      const scale = (s.x1 - s.x0) / Math.max(...rows.map(cost));
      const best = s.panels.map((_, p) => Math.min(...rows.filter((x) => x.panel === p).map(cost)));
      label.textContent = s.label.replace("{r}", fmt(r));
      for (const x of rows) {
        const ww = x.wrong * r * scale, aw = x.abst * scale, top = cost(x) === best[x.panel];
        x.w.setAttribute("width", ww.toFixed(1));
        x.a.setAttribute("x", (s.x0 + ww).toFixed(1));
        x.a.setAttribute("width", aw.toFixed(1));
        x.v.setAttribute("x", (s.x0 + ww + aw + 6).toFixed(1));
        x.v.textContent = fmt(cost(x));
        x.v.setAttribute("class", top ? "ka" : "m");
        x.n.setAttribute("class", top ? "t" : "m");
      }
      caption(s.panels.map((p, k) => `${p}时最划算：` +
        rows.filter((x) => x.panel === k && cost(x) === best[k]).map((x) => x.name).join("、")).join("；"));
    }
    input.addEventListener("input", draw);
    draw();
  }

  /* 分步：每一步点亮几个键，其余变淡；show 里的键到那一步才出现，off 里的键这一步藏起来；
     vals 改写带 data-v 的字（计数器），比上一步变了的标成强调色 */
  function stepper(fig, svg, bar, caption, spec) {
    const items = [...svg.querySelectorAll("[data-k]")].map((e) => ({ e, keys: e.dataset.k.split(" ") }));
    const vals = [...svg.querySelectorAll("[data-v]")].map((e) => ({ e, key: e.dataset.v, init: e.textContent }));
    if (spec.dim) fig.style.setProperty("--dg-dim", spec.dim);
    const paths = spec.paths || [{ steps: spec.steps }];
    let path = spec.paths ? -1 : 0, i = -1, timer = null;
    const mark = svg.querySelector("[data-spark]");
    const mood = mark ? spark(fig, mark) : null;

    const ctl = el("div", "dg-steps");
    const play = button("播放", "play"), prev = button("上一步", "prev"), next = button("下一步", "next");
    const dots = el("div", "dg-dots");
    ctl.append(play, prev, dots, next);
    bar.append(ctl);
    let chooser = null;
    if (spec.paths) {
      chooser = el("div", "dg-paths");
      spec.paths.forEach((p, k) => {
        const b = button(p.label);
        b.addEventListener("click", () => { choose(k); start(); });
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
        count(v.e, t);
        v.e.classList.toggle("chg", !!before && before[v.key] !== t);
      }
      caption(st ? st.say : "", true);
      if (mood) mood((st && st.spark) || "idle");
      fresh.forEach(appear);
      reveal(svg, items.filter((x) => x.e.classList.contains("on")).map((x) => x.e));
      [...dots.children].forEach((d, k) => {
        d.classList.toggle("cur", k === i);
        d.classList.toggle("done", k < i);
      });
      prev.disabled = i < 0;
      next.disabled = i >= ss.length - 1;
      ctl.hidden = !ss.length;
      if (chooser) [...chooser.children].forEach((b, k) => b.classList.toggle("sel", k === path));
    }

    function go(k) { i = Math.max(-1, Math.min(k, steps().length - 1)); render(); }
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
    function choose(k) { stop(); path = k; i = -1; buildDots(); render(); }

    play.addEventListener("click", () => (timer ? stop() : start()));
    prev.addEventListener("click", () => { stop(); go(i - 1); });
    next.addEventListener("click", () => { stop(); go(i + 1); });
    bar.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      stop();
      go(i + (e.key === "ArrowRight" ? 1 : -1));
    });
    if (path >= 0) buildDots();
    render();

    // 自动播放：先停在第 1 步，图进了视野再往下走
    if (path < 0 || still.matches) return;
    let auto = true;
    const manual = () => { auto = false; };
    bar.addEventListener("click", manual, true);
    bar.addEventListener("keydown", manual, true);
    go(0);
    onView(fig, () => {
      if (!auto || timer || i >= steps().length - 1) return;
      setIcon(play, "pause", "暂停");
      timer = setTimeout(tick, dwell(steps()[i].say));
    }, () => { if (auto && timer) stop(); });
  }

  /* 模型的状态标记（diagrams.py 的 spark()）：四角星和斜角上四个小点，每一步换一种动作。
     idle 慢慢呼吸；think 四个角轮流伸缩、慢慢转，小点跟着一圈圈亮；call 交出工具调用：一收一放、转过 45 度、
     小点往外弹；wait 等工具，缩小静止；done 转正、腰变粗、轻轻胀一下，小点散掉。
     每帧把当前姿态往目标姿态拉一点，所以换状态时是接着上一个姿态过渡，不会跳。 */
  function spark(fig, g) {
    const inner = g.firstElementChild, star = inner.querySelector("path"), dots = [...inner.querySelectorAll("circle")];
    const pose = { a: [1, 1, 1, 1], k: 0.16, rot: 0, s: 1, r: 0.62, o: [0.3, 0.3, 0.3, 0.3] };
    let mood = "idle", since = 0, base = 0, raf = 0, last = 0, onScreen = false;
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
      if (raf || !onScreen || document.hidden || still.matches) return;
      last = 0;
      raf = requestAnimationFrame(frame);
    }
    new IntersectionObserver(([e]) => { onScreen = e.isIntersecting; run(); }).observe(fig);
    document.addEventListener("visibilitychange", run);
    return (m) => {
      if (m === mood) return;
      base = Math.round(pose.rot / 90) * 90;   // 新动作从最近的正位开始转
      mood = m;
      since = now();
      if (still.matches) settle(m); else run();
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
    const play = button("播放", "play");
    bar.append(play);
    let elapsed = 0, last = 0, running = false;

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
      if (t >= c.end) { halt(); caption(c.done); return; }
      if (!visible(fig)) return halt();
      requestAnimationFrame(frame);
    }
    function halt() { running = false; setIcon(play, "play", "播放"); }
    function begin() {
      if (elapsed >= c.end) elapsed = 0;
      running = true;
      last = performance.now();
      setIcon(play, "pause", "暂停");
      requestAnimationFrame(frame);
    }
    play.addEventListener("click", () => (running ? halt() : begin()));
    if (still.matches) return;
    let auto = true;
    play.addEventListener("click", () => { auto = false; }, true);
    draw(0);
    onView(fig, () => { if (auto && !running && elapsed < c.end) begin(); }, () => { if (auto && running) halt(); });
  }

  /* 现场抽样：每次从录下的用例里有放回地抽 n 条、每条跑一遍，分数落成一个点 */
  function sampler(svg, bar, caption, s) {
    const layer = document.createElementNS(NS, "g");
    layer.setAttribute("class", "dg-sample");
    svg.append(layer);
    const one = button("抽 1 次"), many = button("抽 100 次"), clear = button("清空");
    bar.append(one, many, clear);
    const X = (v) => s.x0 + (v - s.lo) / (s.hi - s.lo) * (s.x1 - s.x0);
    let rounds = 0, busy = false;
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
      if (busy) return;
      busy = true;
      let left = 100;
      const batch = () => {
        for (let k = 0; k < 4 && left > 0; k++, left--) round();
        report();
        if (left > 0) requestAnimationFrame(batch); else busy = false;
      };
      batch();
    });
    clear.addEventListener("click", () => {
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
