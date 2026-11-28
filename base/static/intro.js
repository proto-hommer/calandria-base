// La intro de CalandriApp (ui/brand/BrandIntro.kt), en canvas: se escanea el relieve, aparecen los nodos
// en el terreno con su pulso de radio, viajan al centro enlazándose hasta formar la calandria, se enciende
// el ojo y aparece el nombre. Un toque (o una tecla) la saltea. Se muestra una vez por sesión del navegador.
(() => {
  const DURATION = 4600;
  // ?intro=0.85 congela ese instante (para revisarla); ?intro=1 la muestra aunque ya se haya visto.
  const freeze = parseFloat(new URLSearchParams(location.search).get("intro"));
  let seen = false;
  try { seen = sessionStorage.getItem("introSeen") === "1"; } catch {}
  if (isNaN(freeze) && (seen || matchMedia("(prefers-reduced-motion: reduce)").matches)) return;

  // Geometría de la marca (BrandGeometry.kt, generada desde marca.svg).
  const G = {
    box: [24.8, 43.8, 146.4, 127.4],
    points: [168, 62, 138, 47, 124, 53, 98, 74, 72, 106, 28, 156, 36, 168, 84, 124, 120, 120, 146, 98, 152, 70, 108, 96, 128, 92, 136, 66],
    EYE: 13,
    outline: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
    edges: [0, 13, 1, 13, 2, 13, 10, 13, 3, 13, 3, 11, 13, 12, 10, 12, 9, 12, 8, 12, 11, 12, 11, 4, 11, 7, 11, 8, 4, 7, 7, 5, 11, 13],
    STROKE: 1.8, NODE_R: 3.2, EYE_R: 6, EYE_RING: 2,
  };
  // Paleta de la intro: siempre oscura (nocturno), aunque la página esté de día.
  const C = { bgTop: "#07090C", bgBottom: "#0A0D11", grid: "#10151B", contour: [28, 35, 44], scan: [213, 218, 224],
    copper: [138, 147, 157], copperDim: [58, 68, 80], nodeOn: [255, 122, 47], eye: [92, 225, 230], link: [42, 50, 60] };
  const rgba = (c, a = 1) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;
  const mix = (a, b, f) => a.map((v, i) => v + (b[i] - v) * f);
  const PEAKS = [[0.26, 0.25, 0.4, 14], [0.82, 0.68, 1.7, 12], [0.17, 0.90, 2.9, 8]];
  const STARTS = [0.88, 0.14, 0.55, 0.08, 0.30, 0.16, 0.12, 0.34, 0.10, 0.62, 0.22, 0.80, 0.45, 0.93,
    0.70, 0.86, 0.92, 0.74, 0.86, 0.44, 0.66, 0.27, 0.38, 0.58, 0.60, 0.55, 0.40, 0.33];
  const SCAN_FROM = 0.02, SCAN_TO = 0.36;

  // FastOutSlowInEasing = cubic-bezier(0.4, 0, 0.2, 1).
  function ease(x) {
    if (x <= 0) return 0; if (x >= 1) return 1;
    const bx = (t) => 3 * (1 - t) * (1 - t) * t * 0.4 + 3 * (1 - t) * t * t * 0.2 + t * t * t;
    const by = (t) => 3 * (1 - t) * t * t + t * t * t;
    let lo = 0, hi = 1;
    for (let i = 0; i < 24; i++) { const m = (lo + hi) / 2; if (bx(m) < x) lo = m; else hi = m; }
    return by((lo + hi) / 2);
  }
  const phase = (t, a, b) => Math.min(1, Math.max(0, (t - a) / (b - a)));
  function scanTimeAt(y) {
    let lo = 0, hi = 1;
    for (let i = 0; i < 18; i++) { const m = (lo + hi) / 2; if (ease(m) < y) lo = m; else hi = m; }
    return SCAN_FROM + (SCAN_TO - SCAN_FROM) * (lo + hi) / 2;
  }
  const APPEAR = Array.from({ length: STARTS.length / 2 }, (_, i) => scanTimeAt(STARTS[2 * i + 1]));

  const root = document.createElement("div");
  root.id = "intro";
  root.innerHTML = '<canvas></canvas><div class="intro-name"><div class="n">CALANDRIA BASE</div><div class="s">MESH · LORA · OFFLINE</div></div><div class="intro-foot">powered by Meshtastic®</div>';
  document.body.append(root);
  const canvas = root.querySelector("canvas"), ctx = canvas.getContext("2d");
  const nameEl = root.querySelector(".intro-name"), footEl = root.querySelector(".intro-foot");
  let W = 0, H = 0, dpr = 1;
  function resize() {
    dpr = window.devicePixelRatio || 1; W = innerWidth; H = innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr; canvas.style.width = W + "px"; canvas.style.height = H + "px";
  }
  resize(); addEventListener("resize", resize);

  let done = false;
  function finish() {
    if (done) return; done = true;
    try { sessionStorage.setItem("introSeen", "1"); } catch {}
    root.classList.add("out");
    setTimeout(() => root.remove(), 300);
  }
  root.addEventListener("click", finish);
  addEventListener("keydown", finish, { once: true });

  function contours(pk, color, lw) {
    const [px0, py0, ph, count] = pk, px = px0 * W, py = py0 * H, step = Math.min(W, H * 0.75) * 0.0486 * 1.6;
    ctx.strokeStyle = color; ctx.lineWidth = lw;
    for (let k = 1; k <= count; k++) {
      const r = step * k; ctx.beginPath();
      for (let a = 0; a <= 360; a += 4) {
        const rad = a * Math.PI / 180;
        const rr = r * (1 + 0.10 * Math.sin(3 * rad + ph + k * 0.3) + 0.05 * Math.sin(5 * rad + ph * 2));
        const x = px + rr * Math.cos(rad), y = py + rr * Math.sin(rad) * 1.15;
        a === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
  }

  function draw(t) {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const bg = ctx.createLinearGradient(0, 0, 0, H); bg.addColorStop(0, C.bgTop); bg.addColorStop(1, C.bgBottom);
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    // Grilla fina de 40 px, como un instrumento.
    ctx.strokeStyle = C.grid; ctx.lineWidth = 1; ctx.beginPath();
    for (let x = (W % 40) / 2; x < W; x += 40) { ctx.moveTo(x, 0); ctx.lineTo(x, H); }
    for (let y = (H % 40) / 2; y < H; y += 40) { ctx.moveTo(0, y); ctx.lineTo(W, y); }
    ctx.stroke();

    // 1 · El relieve, detrás de la línea de escaneo.
    const scan = ease(phase(t, SCAN_FROM, SCAN_TO)), scanY = H * scan;
    ctx.save(); ctx.beginPath(); ctx.rect(0, 0, W, scanY); ctx.clip();
    PEAKS.forEach((pk) => contours(pk, rgba(C.contour), 0.7)); ctx.restore();
    if (scan > 0.001 && scan < 0.999) {
      const band = 70;
      ctx.save(); ctx.beginPath(); ctx.rect(0, scanY - band, W, band); ctx.clip();
      PEAKS.forEach((pk) => contours(pk, rgba(C.scan, 0.35), 0.7)); ctx.restore();
      const gr = ctx.createLinearGradient(0, scanY - band, 0, scanY); gr.addColorStop(0, rgba(C.scan, 0)); gr.addColorStop(1, rgba(C.scan, 0.10));
      ctx.fillStyle = gr; ctx.fillRect(0, scanY - band, W, band);
      ctx.fillStyle = rgba(C.scan, 0.18); ctx.fillRect(0, scanY - 3, W, 6);
      ctx.fillStyle = rgba(C.scan, 0.85); ctx.fillRect(0, scanY - 0.75, W, 1.5);
    }

    // 2 · Los nodos: aparecen, laten y viajan al centro.
    const n = G.points.length / 2, box = G.box;
    const s = Math.min(W * 0.62, H * 0.42 * box[2] / box[3]) / box[2];
    const ox = W / 2 - (box[0] + box[2] / 2) * s, oy = H * 0.44 - (box[1] + box[3] / 2) * s;
    const appearOf = Array.from({ length: n }, (_, i) => phase(t, APPEAR[i], APPEAR[i] + 0.03));
    const pos = Array.from({ length: n }, (_, i) => {
      const tx = ox + G.points[2 * i] * s, ty = oy + G.points[2 * i + 1] * s;
      const sx = STARTS[2 * i] * W, sy = STARTS[2 * i + 1] * H;
      const k = ease(phase(t, 0.42 + i * 0.008, 0.66 + i * 0.008));
      return [sx + (tx - sx) * k, sy + (ty - sy) * k];
    });
    const travel = ease(phase(t, 0.42, 0.66));
    if (travel < 1) {
      ctx.lineWidth = 1;
      for (let i = 0; i < n; i++) for (let ring = 0; ring < 2; ring++) {
        const p = phase(t, APPEAR[i] + ring * 0.05, APPEAR[i] + 0.16 + ring * 0.05);
        if (p <= 0 || p >= 1) continue;
        ctx.strokeStyle = rgba(C.scan, 0.45 * (1 - p)); ctx.beginPath(); ctx.arc(pos[i][0], pos[i][1], 6 + 30 * p, 0, 2 * Math.PI); ctx.stroke();
      }
    }
    const linkFade = 0.5 * (1 - ease(phase(t, 0.66, 0.78)));
    if (linkFade > 0) {
      ctx.lineWidth = 1;
      const link = (a, b) => {
        const al = linkFade * Math.min(appearOf[a], appearOf[b]);
        if (al <= 0) return;
        ctx.strokeStyle = rgba(C.link, al); ctx.beginPath(); ctx.moveTo(...pos[a]); ctx.lineTo(...pos[b]); ctx.stroke();
      };
      const o = G.outline;
      for (let k = 0; k < o.length; k++) link(o[k], o[(k + 1) % o.length]);
      for (let k = 0; k < G.edges.length; k += 2) link(G.edges[k], G.edges[k + 1]);
    }

    // 3 · La calandria: el trazo crece por las conexiones.
    const lines = ease(phase(t, 0.62, 0.80)), fill = phase(t, 0.72, 0.86);
    if (fill > 0) {
      ctx.fillStyle = rgba(C.copper, 0.04 * fill); ctx.beginPath();
      G.outline.forEach((i, k) => (k === 0 ? ctx.moveTo(...pos[i]) : ctx.lineTo(...pos[i]))); ctx.closePath(); ctx.fill();
    }
    if (lines > 0) {
      const stroke = G.STROKE * s * 0.55;
      ctx.lineCap = "round";
      const seg = (a, b, color, width) => {
        const end = [pos[a][0] + (pos[b][0] - pos[a][0]) * lines, pos[a][1] + (pos[b][1] - pos[a][1]) * lines];
        ctx.strokeStyle = color; ctx.lineWidth = width; ctx.beginPath(); ctx.moveTo(...pos[a]); ctx.lineTo(...end); ctx.stroke();
      };
      for (let k = 0; k < G.edges.length; k += 2) seg(G.edges[k], G.edges[k + 1], rgba(C.copperDim, lines), stroke * 0.7);
      for (let k = 0; k < G.outline.length - 1; k++) seg(G.outline[k], G.outline[k + 1], rgba(C.copper, lines), stroke);
    }
    for (let i = 0; i < n; i++) {
      if (i === G.EYE && phase(t, 0.72, 0.84) > 0) continue;
      const arrived = phase(t, 0.62 + i * 0.008, 0.70 + i * 0.008);
      ctx.fillStyle = rgba(mix(C.scan, C.nodeOn, arrived), appearOf[i]);
      ctx.beginPath(); ctx.arc(pos[i][0], pos[i][1], G.NODE_R * s * 0.62, 0, 2 * Math.PI); ctx.fill();
    }
    // El ojo se enciende en cian ("vos").
    const glow = ease(phase(t, 0.72, 0.84));
    if (glow > 0) {
      const pop = 1 + 0.25 * Math.sin(Math.PI * glow), eye = pos[G.EYE];
      ctx.strokeStyle = rgba(C.eye, glow); ctx.lineWidth = G.EYE_RING * s * 0.5;
      ctx.beginPath(); ctx.arc(eye[0], eye[1], G.EYE_R * s * 0.62 * pop, 0, 2 * Math.PI); ctx.stroke();
      ctx.fillStyle = rgba(C.eye, glow); ctx.beginPath(); ctx.arc(eye[0], eye[1], G.EYE_R * s * 0.28 * pop, 0, 2 * Math.PI); ctx.fill();
    }

    // Nombre, bajada y pie.
    const nm = ease(phase(t, 0.74, 0.88));
    nameEl.style.opacity = nm; nameEl.style.transform = `translate(-50%, ${(1 - nm) * 16}px)`;
    footEl.style.opacity = ease(phase(t, 0.84, 0.94));
    root.style.opacity = 1 - phase(t, 0.95, 1);
  }

  const start = performance.now();
  if (freeze >= 0 && freeze < 1) { draw(freeze); return; }
  function frame(nowMs) {
    if (done) return;
    const t = Math.min(1, (nowMs - start) / DURATION);
    draw(t);
    if (t >= 1) finish(); else requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
})();
