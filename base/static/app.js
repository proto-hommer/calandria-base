// Calandria Base. Misma identidad que CalandriApp 2.0: formas de nodo (Hud.kt NodeGlyph), colores de
// identidad (Color.kt memberColor), reglas de perdido (mesh/Signal.kt) y textos de estado (ChatScreens.kt).
// Todo texto que viene de la red se pone con textContent, nunca como HTML.
const MAX_BYTES = 200;
const S = { me: null, connected: false, channels: [], nodes: new Map(), convs: new Map(), msgs: new Map(),
  cur: null, reply: null, view: "chat" };
const $ = (id) => document.getElementById(id);
const enc = new TextEncoder();
const now = () => Date.now() / 1000;

function lsGet(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } }
function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} }
const readUpTo = lsGet("readUpTo", {});

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
}

// --- apariencia: Noche (por defecto, como la app), Día o Auto ---
const THEMES = [["night", "Noche"], ["day", "Día"], ["auto", "Auto"]];
function isDay() {
  const t = document.documentElement.dataset.theme;
  return t === "day" || (t === "auto" && matchMedia("(prefers-color-scheme: light)").matches);
}
function applyTheme(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("theme", t); } catch {}
  $("themeBtn").textContent = THEMES.find((x) => x[0] === t)[1];
  rerenderAll();
}
$("themeBtn").onclick = () => {
  const i = THEMES.findIndex((x) => x[0] === document.documentElement.dataset.theme);
  applyTheme(THEMES[(i + 1) % THEMES.length][0]);
};
$("themeBtn").textContent = (THEMES.find((x) => x[0] === document.documentElement.dataset.theme) || THEMES[0])[1];
matchMedia("(prefers-color-scheme: light)").addEventListener?.("change", () => rerenderAll());
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

// --- color de identidad de cada nodo del grupo (el mismo número da el mismo color que en la app) ---
const IDENTITY_NIGHT = ["#6EA8FE", "#7BD88F", "#F78FB3", "#F2D06B", "#C5E478", "#E8C4A0", "#9CC3FF", "#FFB3C7"];
const IDENTITY_DAY = ["#1F5FBF", "#1E7B3A", "#B83280", "#8A6D0B", "#5F7A12", "#8A5A2B", "#2F6FA8", "#A8325A"];
const M64 = (1n << 64n) - 1n;
function memberColor(num) {
  let h = BigInt(num >>> 0);
  h = ((h ^ (h >> 16n)) * 0x45d9f3bn) & M64;
  h = ((h ^ (h >> 16n)) * 0x45d9f3bn) & M64;
  h = h ^ (h >> 16n);
  const list = isDay() ? IDENTITY_DAY : IDENTITY_NIGHT;
  return list[Number((h & 0x7fffffffn) % BigInt(list.length))];
}

// --- qué es cada nodo (mesh/Signal.kt) ---
const QUIET = new Set(["ROUTER", "ROUTER_LATE", "CLIENT_BASE"]);
const FIXED = new Set(["ROUTER", "ROUTER_LATE", "CLIENT_BASE", "REPEATER", "ROUTER_CLIENT"]);
const lostAfter = (n) => (QUIET.has(n.role) ? 13 * 3600 : 3600);
const hideAfter = (n) => (QUIET.has(n.role) ? 13 * 3600 : 1800);
const isLost = (n) => !n.lastHeard || now() - n.lastHeard > lostAfter(n);
const isStale = (n) => !n.lastHeard || now() - n.lastHeard > hideAfter(n);
const isMe = (n) => n.num === S.me?.num;
const repeats = (n) => n.role !== "CLIENT_MUTE" && n.role !== "CLIENT_HIDDEN";

function glyphOf(n) {
  if (isMe(n)) return "ME";
  if (n.member) {
    if (isLost(n)) return "LOST";
    return n.role === "CLIENT_BASE" ? "BASE" : FIXED.has(n.role) ? "FIXED" : "MEMBER";
  }
  return n.role === "CLIENT_BASE" ? "FOREIGN_BASE" : FIXED.has(n.role) ? "FOREIGN_FIXED" : "FOREIGN";
}
const isForeign = (g) => g.startsWith("FOREIGN");
// Calidad por saltos: directo o 1 = 3 barras, 2-3 = 2, 4-5 = 1, más o perdido = 0.
function bars(n) {
  if (isLost(n)) return 0;
  const h = n.hops;
  if (h == null) return 2;
  return h <= 1 ? 3 : h <= 3 ? 2 : h <= 5 ? 1 : 0;
}
function inkOf(n, g = glyphOf(n)) {
  if (g === "ME") return css("--me");
  if (g === "LOST") return css("--attn");
  if (isForeign(g)) return repeats(n) ? css("--relay") : css("--mute");
  return memberColor(n.num);
}
const hopsText = (h) => (h === 0 ? "directo" : h === 1 ? "1 salto" : `${h} saltos`);

// --- formas en SVG (las mismas medidas que NodeGlyph y chipIcon) ---
const NS = "http://www.w3.org/2000/svg";
function svg(w, h) { const s = document.createElementNS(NS, "svg"); s.setAttribute("width", w); s.setAttribute("height", h); s.setAttribute("viewBox", `0 0 ${w} ${h}`); return s; }
function shape(tag, attrs) { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; }
const diamondPts = (c, r) => `${c},${c - r} ${c + r},${c} ${c},${c + r} ${c - r},${c}`;
const hexPts = (c, r) => [...Array(6)].map((_, i) => { const a = (Math.PI / 180) * (60 * i - 90); return `${c + r * Math.cos(a)},${c + r * Math.sin(a)}`; }).join(" ");

function glyph(n, size = 30) {
  const g = glyphOf(n), ink = inkOf(n, g), c = size / 2, s = svg(size, size), k = size / 30;
  const bg = css("--marker-bg");
  const stroke = { fill: bg, stroke: ink, "stroke-width": 2.2, "stroke-linejoin": "round" };
  if (g === "MEMBER") s.append(shape("circle", { cx: c, cy: c, r: 9 * k, ...stroke }));
  else if (g === "FIXED") s.append(shape("polygon", { points: diamondPts(c, 11 * k), ...stroke }));
  else if (g === "BASE") s.append(shape("polygon", { points: hexPts(c, 10.5 * k), ...stroke }));
  else if (g === "FOREIGN") s.append(shape("circle", { cx: c, cy: c, r: 6.5 * k, fill: bg }), shape("circle", { cx: c, cy: c, r: 5.5 * k, fill: ink }));
  else if (g === "FOREIGN_FIXED") s.append(shape("polygon", { points: diamondPts(c, 8.5 * k), fill: bg }), shape("polygon", { points: diamondPts(c, 7.5 * k), fill: ink }));
  else if (g === "FOREIGN_BASE") s.append(shape("polygon", { points: hexPts(c, 8 * k), fill: bg }), shape("polygon", { points: hexPts(c, 7 * k), fill: ink }));
  else if (g === "LOST") s.append(shape("circle", { cx: c, cy: c, r: 9 * k, fill: "none", stroke: ink, "stroke-width": 2.2, "stroke-dasharray": "4 3" }));
  else {
    s.append(shape("circle", { cx: c, cy: c, r: 12 * k, fill: ink, "fill-opacity": 0.14 }), shape("circle", { cx: c, cy: c, r: 4 * k, fill: ink }));
    const a = 7 * k, b = 14.5 * k;
    for (const [x1, y1, x2, y2] of [[c, c - b, c, c - a], [c, c + a, c, c + b], [c - b, c, c - a, c], [c + a, c, c + b, c]])
      s.append(shape("line", { x1, y1, x2, y2, stroke: ink, "stroke-width": 2.2 }));
  }
  return s;
}
function barsSvg(nBars, ink) {
  const s = svg(15, 11);
  for (let i = 0; i < 3; i++) {
    const h = 4 + i * 3.5;
    s.append(shape("rect", { x: i * 5.4, y: 11 - h, width: 3.4, height: h, rx: 0.8, fill: ink, "fill-opacity": i < nBars ? 1 : 0.22 }));
  }
  return s;
}

// --- nombres y tiempos ---
function nodeName(num) {
  if (num === S.me?.num) return S.me.long || "Base";
  const n = S.nodes.get(num);
  return n?.long || n?.short || "!" + (num >>> 0).toString(16).padStart(8, "0");
}
function nodeShort(num) {
  const n = S.nodes.get(num);
  return n?.short || (num >>> 0).toString(16).slice(-4);
}
function ago(sec) {
  if (!sec) return "nunca";
  const d = now() - sec;
  if (d < 60) return "recién";
  if (d < 3600) return `hace ${Math.floor(d / 60)} min`;
  if (d < 86400) return `hace ${Math.floor(d / 3600)} h`;
  return `hace ${Math.floor(d / 86400)} d`;
}
const hhmm = (ts) => new Date(ts * 1000).toLocaleTimeString("es-AR", { hour: "2-digit", minute: "2-digit", hour12: false });
const dayOf = (ts) => new Date(ts * 1000).toLocaleDateString("es-AR", { weekday: "long", day: "numeric", month: "long" });

function convTitle(conv) {
  const [k, v] = conv.split(":");
  if (k === "ch") {
    const c = S.channels.find((c) => c.index === +v);
    if (!c) return `Canal ${v}`;
    return c.primary && !c.public ? `Grupo: ${c.name}` : `Canal ${c.name}`;
  }
  return `DM: ${nodeName(+v)}`;
}

// --- barra de arriba ---
function renderTop() {
  $("meShort").textContent = S.me?.short || "—";
  $("conn").classList.toggle("on", S.connected);
  $("connText").textContent = S.connected ? "enlazado" : "sin enlace";
  const group = S.channels.find((c) => c.primary && !c.public);
  $("stGroup").textContent = group?.name || "—";
  const all = [...S.nodes.values()];
  $("stMembers").textContent = all.filter((n) => n.member).length;
  const foreign = all.filter((n) => !n.member && !isMe(n));
  $("stRelays").textContent = `${foreign.filter((n) => !isStale(n) && repeats(n)).length}/${foreign.length}`;
}

// --- conversaciones ---
function renderConvs() {
  const ul = $("convList");
  ul.replaceChildren();
  const keys = S.channels.map((c) => `ch:${c.index}`);
  const dms = [...S.convs.values()].filter((m) => m.conv.startsWith("dm:")).sort((a, b) => b.id - a.id).map((m) => m.conv);
  for (const conv of [...keys, ...dms]) {
    const last = S.convs.get(conv);
    const li = el("li", "item" + (conv === S.cur ? " sel" : ""));
    li.append(el("span", "conv-bar" + (conv.startsWith("dm:") ? " dm" : "")));
    const body = el("div", "body");
    const name = el("div", "name");
    name.append(el("span", "t", convTitle(conv)), el("span", "when", last ? hhmm(last.ts) : ""));
    const who = last ? (last.dir === "out" ? (last.origin === "bot" ? "Bot: " : "Vos: ") : conv.startsWith("ch:") ? nodeShort(last.from_num) + ": " : "") : "";
    body.append(name, el("div", "sub", last ? who + last.text : "Sin mensajes"));
    li.append(body);
    const list = S.msgs.get(conv);
    const unread = conv === S.cur || !last ? 0 : list ? list.filter((m) => m.dir === "in" && m.id > (readUpTo[conv] || 0)).length
      : last.dir === "in" && last.id > (readUpTo[conv] || 0) ? 1 : 0;
    if (unread) li.append(el("span", "unread", String(unread)));
    li.onclick = () => openConv(conv);
    ul.append(li);
  }
}

async function openConv(conv) {
  if (S.view !== "chat") setView("chat");
  S.cur = conv; clearReply();
  $("layout").classList.add("open");
  $("chatTitle").textContent = convTitle(conv);
  const [k, v] = conv.split(":");
  if (k === "dm") {
    const n = S.nodes.get(+v);
    $("chatSub").textContent = n ? `${n.short} · oído ${ago(n.lastHeard)}${n.hops != null ? " · " + hopsText(n.hops) : ""}` : "Privado";
  } else {
    const c = S.channels.find((c) => c.index === +v);
    $("chatSub").textContent = c?.public ? "Canal público: lo lee cualquiera" : "Canal privado del grupo";
  }
  $("input").placeholder = k === "ch" ? "Mensaje al grupo" : "Mensaje";
  updateBytes();
  if (!S.msgs.has(conv)) S.msgs.set(conv, await api(`/api/messages?conv=${encodeURIComponent(conv)}`));
  renderMsgs(); markRead(); renderConvs();
  $("input").focus();
}
function markRead() {
  const list = S.msgs.get(S.cur) || [];
  if (list.length) { readUpTo[S.cur] = list[list.length - 1].id; lsSet("readUpTo", readUpTo); }
}

// Estado de un mensaje propio, con las palabras de la app.
function statusText(m) {
  const s = m.status || "";
  if (s === "entregado") return " · ✓✓ entregado";
  if (s === "repetido") return m.to_num === 0xffffffff ? " · ✓ salió" : " · ✓ repetido";
  if (s.startsWith("error:")) return " · ✗ " + errorText(s.slice(6));
  return " · enviando…";
}
function errorText(e) {
  return ({ MAX_RETRANSMIT: "no hubo respuesta", NO_RESPONSE: "no hubo respuesta", PKI_FAILED: "falta la clave pública del destino",
    PKI_UNKNOWN_PUBKEY: "falta la clave pública del destino", NO_CHANNEL: "sin canal", TOO_LARGE: "muy largo",
    TIMEOUT: "no hubo respuesta", DUTY_CYCLE_LIMIT: "límite de uso del canal" })[e] || e.toLowerCase().replace(/_/g, " ");
}

function renderMsgs() {
  const box = $("msgs");
  if (!S.cur) { box.replaceChildren(); return; }
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
  box.replaceChildren();
  const list = S.msgs.get(S.cur) || [];
  if (!list.length) box.append(el("div", "empty", "Todavía no hay mensajes acá."));
  const byPkt = new Map(list.filter((m) => m.pkt_id).map((m) => [m.pkt_id, m]));
  const isCh = S.cur.startsWith("ch:");
  let lastDay = "";
  for (const m of list) {
    const day = dayOf(m.ts);
    if (day !== lastDay) { box.append(el("div", "day label", day)); lastDay = day; }
    const mine = m.dir === "out";
    const row = el("div", "row" + (mine ? " mine" : ""));
    const n = S.nodes.get(m.from_num) || { num: m.from_num, member: false, role: "CLIENT" };
    const color = mine ? null : n.member ? memberColor(m.from_num) : repeats(n) ? css("--relay") : css("--dim");
    if (!mine && isCh) {
      const av = el("div", "avatar", nodeShort(m.from_num).slice(0, 2).toUpperCase());
      av.style.color = color; av.style.background = `color-mix(in srgb, ${color} 16%, transparent)`;
      row.append(av);
    }
    const failed = (m.status || "").startsWith("error:");
    const b = el("div", "bubble" + (failed ? " failed" : ""));
    if (!mine && color) b.style.borderColor = `color-mix(in srgb, ${color} 55%, transparent)`;
    if (!mine && isCh) {
      const who = el("div", "who", nodeName(m.from_num));
      who.style.color = color; who.title = "Escribirle en privado";
      who.onclick = () => openConv(`dm:${m.from_num}`);
      b.append(who);
    }
    if (m.reply_id) {
      const q = byPkt.get(m.reply_id);
      const qd = el("div", "quote"); qd.append(el("span", "bar"));
      const qb = el("div"); qb.append(el("div", "label", "↩ " + (q ? (q.dir === "out" ? "Vos" : nodeName(q.from_num)) : "Respuesta")),
        el("div", "q", q ? q.text : "un mensaje que no está acá"));
      qd.append(qb); b.append(qd);
    }
    b.append(el("div", "text", m.text));
    const meta = el("div", "meta");
    if (m.origin === "bot") meta.append(el("span", "bot", "BOT"));
    let t = hhmm(m.ts);
    if (!mine && m.hops != null) t += " · " + hopsText(m.hops) + (m.hops === 0 && m.snr != null ? ` · SNR ${m.snr}` : "");
    if (mine) t += statusText(m);
    meta.append(document.createTextNode(t));
    b.append(meta);
    b.ondblclick = () => setReply(m);
    b.title = "Doble clic para responder";
    row.append(b);
    box.append(row);
  }
  if (atBottom || box.dataset.conv !== S.cur) box.scrollTop = box.scrollHeight;
  box.dataset.conv = S.cur;
}

function setReply(m) {
  if (!m.pkt_id) return;
  S.reply = m;
  $("replyWho").textContent = "Respondiendo a " + (m.dir === "out" ? "vos" : nodeName(m.from_num));
  $("replyText").textContent = m.text;
  $("replyBar").classList.remove("hidden");
  $("input").focus();
}
function clearReply() { S.reply = null; $("replyBar").classList.add("hidden"); }
$("replyCancel").onclick = clearReply;

// --- nodos: el grupo arriba, después repetidores y otros (como la pestaña Nodos de la app) ---
function nodeRow(n) {
  const li = el("li", "item");
  li.append(glyph(n, 30));
  const body = el("div", "body");
  const name = el("div", "name");
  const t = el("span", "t", n.long || n.id || "?");
  const g = glyphOf(n);
  if (isForeign(g) && repeats(n)) t.style.color = css("--relay");
  name.append(t, el("span", "when", ago(n.lastHeard)));
  const bits = [n.short];
  if (n.role && n.role !== "CLIENT") bits.push(n.role.replace(/_/g, " "));
  if (n.hops != null && !isLost(n)) bits.push(hopsText(n.hops) + (n.hops === 0 && n.snr != null ? ` · SNR ${n.snr}` : ""));
  if (n.battery != null) bits.push(n.battery > 100 ? "enchufado" : `${n.battery}%`);
  if (isLost(n) && n.member) bits.push("perdido");
  const sub = el("div", "sub label", bits.join(" · "));
  if (isLost(n) && n.member) sub.style.color = css("--attn");
  body.append(name, sub);
  li.append(body);
  if (!isMe(n) && !isLost(n)) li.append(barsSvg(bars(n), css("--text")));
  li.onclick = () => (isMe(n) ? null : openConv(`dm:${n.num}`));
  return li;
}
function renderNodes() {
  const q = $("nodeSearch").value.trim().toLowerCase();
  const box = $("nodeList");
  box.replaceChildren();
  const all = [...S.nodes.values()].filter((n) => !q || `${n.long} ${n.short} ${n.id || ""}`.toLowerCase().includes(q))
    .sort((a, b) => (b.lastHeard || 0) - (a.lastHeard || 0));
  const group = all.filter((n) => n.member).sort((a, b) => (isMe(b) - isMe(a)) || (b.lastHeard || 0) - (a.lastHeard || 0));
  const others = all.filter((n) => !n.member && !isMe(n));
  $("nodeCount").textContent = S.nodes.size ? `· ${S.nodes.size}` : "";
  const section = (title, list) => {
    box.append(el("div", "section label", title));
    const ul = el("ul", "list");
    list.forEach((n) => ul.append(nodeRow(n)));
    box.append(ul);
  };
  section(`Grupo · ${group.length}`, group);
  section(`Repetidores y otros · ${others.length} · ${others.filter((n) => !isStale(n)).length} activos`, others);
}
$("nodeSearch").oninput = renderNodes;

function switchTab(t) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === t));
  $("pane-chats").classList.toggle("hidden", t !== "chats");
  $("pane-nodes").classList.toggle("hidden", t !== "nodes");
}
document.querySelectorAll(".tab").forEach((b) => (b.onclick = () => switchTab(b.dataset.tab)));

// --- vistas: mensajes, mapa, bot ---
function setView(v) {
  S.view = v;
  document.querySelectorAll(".view").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
  $("chat").classList.toggle("hidden", v !== "chat");
  $("mapView").classList.toggle("hidden", v !== "map");
  $("botView").classList.toggle("hidden", v !== "bot");
  if (v !== "chat") $("layout").classList.add("open");
  else if (!S.cur) $("layout").classList.remove("open");
  if (v === "map") showMap();
}
document.querySelectorAll(".view").forEach((b) => (b.onclick = () => setView(b.dataset.view)));
$("back").onclick = () => { $("layout").classList.remove("open"); S.cur = null; setView("chat"); renderConvs(); };

// --- enviar ---
function updateBytes() {
  const n = enc.encode($("input").value.trim()).length;
  const over = n > MAX_BYTES;
  $("bytes").textContent = n > (MAX_BYTES * 3) / 4 ? `${n}/${MAX_BYTES}` : "";
  $("bytes").classList.toggle("over", over);
  $("input").classList.toggle("over", over);
  $("input").disabled = !S.connected || !S.cur;
  $("sendBtn").disabled = !S.connected || !S.cur || !n || over;
  const ta = $("input"); ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 120) + "px";
}
$("input").oninput = updateBytes;
$("input").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("composer").requestSubmit(); } };
$("composer").onsubmit = async (e) => {
  e.preventDefault();
  if ($("sendBtn").disabled) return;
  const text = $("input").value.trim();
  $("sendBtn").disabled = true;
  try {
    await api("/api/send", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ conv: S.cur, text, replyId: S.reply?.pkt_id ?? null }) });
    $("input").value = ""; clearReply();
  } catch (err) { $("chatSub").textContent = "✗ " + err.message; }
  updateBytes();
};

// --- mapa ---
const MAP = { map: null, markers: new Map(), track: null, fitted: false, all: false };
function showMap() {
  if (!MAP.map) {
    MAP.map = L.map("map", { zoomControl: true, attributionControl: true }).setView([-31.4, -64.2], 9);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(MAP.map);
    renderLegend();
  }
  setTimeout(() => { MAP.map.invalidateSize(); renderMap(); if (!MAP.fitted) fitMap(); }, 0);
}
function chipFor(n) {
  const g = glyphOf(n);
  const wrap = el("div", "chip" + (isForeign(g) ? " foreign" : "") + (g === "LOST" ? " lost" : "") + (g === "ME" ? " me" : ""));
  wrap.append(glyph(n, 30));
  const tag = el("div", "tag");
  const label = el("span", "", g === "LOST" ? `${n.short || "?"} · ${ago(n.lastHeard).replace("hace ", "")}` : (n.short || "?").slice(0, 6));
  if (g !== "LOST" && g !== "ME") label.style.color = isForeign(g) ? (repeats(n) ? css("--relay") : css("--dim")) : inkOf(n, g);
  tag.append(label);
  if (n.member && !isMe(n) && !isLost(n)) tag.append(barsSvg(bars(n), css("--text")));
  wrap.append(tag);
  return wrap;
}
function popupFor(n) {
  const d = el("div", "pop");
  d.append(el("div", "t", n.long || n.short || n.id || "?"));
  const bits = [ago(n.lastHeard)];
  if (n.hops != null) bits.push(hopsText(n.hops) + (n.hops === 0 && n.snr != null ? ` · SNR ${n.snr}` : ""));
  if (n.battery != null) bits.push(n.battery > 100 ? "enchufado" : `batería ${n.battery}%`);
  if (n.alt != null) bits.push(`${n.alt} m`);
  d.append(el("div", "label", bits.join(" · ")));
  const acts = el("div", "acts");
  if (!isMe(n)) { const b = el("button", "btn primary", "Mensaje"); b.onclick = () => { switchTab("chats"); openConv(`dm:${n.num}`); }; acts.append(b); }
  const r = el("button", "btn", "Recorrido 24 h"); r.onclick = () => showTrack(n.num); acts.append(r);
  d.append(acts);
  return d;
}
function renderMap() {
  if (!MAP.map) return;
  const seen = new Set();
  for (const n of S.nodes.values()) {
    if (n.lat == null || n.lon == null) continue;
    // Como en la app: los del grupo siempre (perdidos con anillo naranja); los ajenos, solo si se oyeron hace poco.
    if (!isMe(n) && !n.member && !MAP.all && isStale(n)) continue;
    seen.add(n.num);
    const icon = L.divIcon({ className: "", html: chipFor(n), iconSize: null, iconAnchor: [15, 15] });
    let mk = MAP.markers.get(n.num);
    if (!mk) { mk = L.marker([n.lat, n.lon], { icon, zIndexOffset: isMe(n) ? 1000 : n.member ? 500 : 0 }).addTo(MAP.map); MAP.markers.set(n.num, mk); }
    else { mk.setLatLng([n.lat, n.lon]); mk.setIcon(icon); }
    mk.unbindPopup(); mk.bindPopup(() => popupFor(S.nodes.get(n.num) || n));
  }
  for (const [num, mk] of MAP.markers) if (!seen.has(num)) { mk.remove(); MAP.markers.delete(num); }
}
function renderLegend() {
  const lg = $("legend"); lg.replaceChildren();
  const ex = (role, member, extra = {}) => ({ num: 1, short: "", role, member, lastHeard: now(), ...extra });
  for (const [n, t] of [
    [{ ...ex("CLIENT", true), num: S.me?.num ?? -1 }, "La base"],
    [ex("CLIENT", true), "Del grupo"], [ex("ROUTER", true), "Fijo del grupo"],
    [ex("CLIENT", true, { lastHeard: 0 }), "Perdido"], [ex("ROUTER", false), "Ajeno que repite"], [ex("CLIENT_MUTE", false), "Ajeno que no repite"],
  ]) { lg.append(glyph(n, 22), el("span", "label", t)); }
}
function fitMap() {
  const pts = [...MAP.markers.values()].map((m) => m.getLatLng());
  if (pts.length) { MAP.map.fitBounds(L.latLngBounds(pts).pad(0.15), { maxZoom: 14 }); MAP.fitted = true; }
}
async function showTrack(num) {
  const pts = await api(`/api/track/${num}?hours=24`);
  if (MAP.track) MAP.track.remove();
  MAP.map.closePopup();
  if (pts.length < 2) { L.popup().setLatLng(MAP.map.getCenter()).setContent(el("div", "pop", "Sin recorrido guardado en las últimas 24 h.")).openOn(MAP.map); return; }
  MAP.track = L.polyline(pts.map((p) => [p.lat, p.lon]), { color: css("--attn"), weight: 4, opacity: 0.9 }).addTo(MAP.map);
  MAP.map.fitBounds(MAP.track.getBounds().pad(0.2));
  $("trackClear").classList.remove("hidden");
}
$("trackClear").onclick = () => { if (MAP.track) MAP.track.remove(); MAP.track = null; $("trackClear").classList.add("hidden"); };
$("allBtn").onclick = () => { MAP.all = !MAP.all; $("allBtn").classList.toggle("on", MAP.all); renderMap(); };
$("fitBtn").onclick = fitMap;

// --- bot ---
const MODES = [["siempre", "Siempre"], ["nombrado", "Si lo nombran"], ["pruebas", "Solo pruebas de señal"], ["nunca", "Nunca"]];
document.querySelectorAll("#botView select").forEach((s) => {
  for (const [v, t] of MODES) s.append(new Option(t, v));
  s.onchange = () => setBot({ [s.dataset.k]: s.value });
});
document.querySelectorAll("#botView input[data-n]").forEach((i) => (i.onchange = () => setBot({ [i.dataset.n]: +i.value })));
$("botOn").onchange = () => setBot({ enabled: $("botOn").checked });
$("botModel").onchange = () => setBot({ model: $("botModel").value.trim() });
async function setBot(changes) {
  try { renderBot(await api("/api/bot", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(changes) })); }
  catch (e) { $("botStatus").textContent = "✗ " + e.message; $("botStatus").classList.add("err"); }
}
function renderBot(b) {
  $("botOn").checked = b.enabled;
  $("botDot").classList.toggle("on", b.enabled);
  document.querySelectorAll("#botView select").forEach((s) => (s.value = b[s.dataset.k]));
  document.querySelectorAll("#botView input[data-n]").forEach((i) => { if (document.activeElement !== i) i.value = b[i.dataset.n]; });
  if (document.activeElement !== $("botModel")) $("botModel").value = b.model;
  const st = b.status || {};
  const parts = [b.enabled ? "prendido" : "apagado", `${st.answered || 0} respuestas`];
  if (st.last) parts.push(`última ${hhmm(st.last)}`);
  $("botStatus").textContent = parts.join(" · ") + (st.error ? ` · ✗ ${st.error}` : "");
  $("botStatus").classList.toggle("err", !!st.error);
}

// --- estado y tiempo real ---
function applyState(st) {
  S.connected = st.connected; S.me = st.me || S.me;
  if (st.channels?.length) S.channels = st.channels;
  renderTop(); updateBytes(); renderConvs();
}
function onMessage(m) {
  S.convs.set(m.conv, m);
  if (S.msgs.has(m.conv)) {
    const list = S.msgs.get(m.conv);
    const i = list.findIndex((x) => x.id === m.id);
    if (i >= 0) list[i] = m; else list.push(m);
  }
  if (m.conv === S.cur) { renderMsgs(); markRead(); }
  renderConvs();
}
let nodesTimer = null;
function scheduleNodes() { clearTimeout(nodesTimer); nodesTimer = setTimeout(() => { renderNodes(); renderTop(); renderMap(); renderConvs(); }, 300); }
function rerenderAll() { renderTop(); renderNodes(); renderConvs(); renderMsgs(); if (MAP.map) { MAP.markers.forEach((m) => m.remove()); MAP.markers.clear(); renderMap(); renderLegend(); } }

function connectWs() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    if (ev.type === "state") applyState(ev.state);
    else if (ev.type === "message" || ev.type === "status") onMessage(ev.message);
    else if (ev.type === "node") { S.nodes.set(ev.node.num, ev.node); scheduleNodes(); }
    else if (ev.type === "position") {
      const n = S.nodes.get(ev.node);
      if (n) { n.lat = ev.lat; n.lon = ev.lon; n.lastHeard = Math.max(n.lastHeard || 0, ev.ts); scheduleNodes(); }
    } else if (ev.type === "bot") renderBot(ev.bot);
  };
  ws.onclose = () => { applyState({ connected: false }); setTimeout(connectWs, 3000); };
}

async function init() {
  const [st, nodes, convs, bot] = await Promise.all([api("/api/state"), api("/api/nodes"), api("/api/conversations"), api("/api/bot")]);
  nodes.forEach((n) => S.nodes.set(n.num, n));
  convs.forEach((m) => S.convs.set(m.conv, m));
  applyState(st); renderNodes(); renderBot(bot);
  connectWs();
  setInterval(() => { renderNodes(); renderTop(); renderMap(); }, 60000);
}
// --- panel "Preguntale al bot": charla con el modelo de la PC, sin la radio. Queda en este navegador. ---
const ASK = { history: lsGet("askHistory", []), busy: false };
function renderAsk() {
  const box = $("askMsgs");
  box.querySelectorAll(".ask-msg").forEach((e) => e.remove());
  for (const m of ASK.history) box.append(el("div", "ask-msg" + (m.role === "user" ? " me" : ""), m.content));
  if (ASK.busy) box.append(el("div", "ask-msg wait", "pensando…"));
  box.scrollTop = box.scrollHeight;
}
function toggleAsk(open) {
  const body = $("askBody");
  const show = open ?? body.classList.contains("hidden");
  body.classList.toggle("hidden", !show);
  $("askArrow").textContent = show ? "▾" : "▴";
  $("askToggle").setAttribute("aria-expanded", show);
  lsSet("askOpen", show);
  if (show) { renderAsk(); $("askInput").focus(); }
}
$("askToggle").onclick = () => toggleAsk();
$("askClear").onclick = () => { ASK.history = []; lsSet("askHistory", []); renderAsk(); };
$("askForm").onsubmit = async (e) => {
  e.preventDefault();
  const q = $("askInput").value.trim();
  if (!q || ASK.busy) return;
  ASK.history.push({ role: "user", content: q });
  $("askInput").value = ""; ASK.busy = true; renderAsk();
  try {
    const r = await api("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages: ASK.history.slice(-10) }) });
    ASK.history.push({ role: "assistant", content: r.answer });
  } catch (err) {
    ASK.history.pop();
    $("askInput").value = q;
    ASK.busy = false; renderAsk();
    $("askMsgs").append(el("div", "ask-msg err", "✗ " + err.message));
    return;
  }
  ASK.history = ASK.history.slice(-20); lsSet("askHistory", ASK.history);
  ASK.busy = false; renderAsk();
};
if (lsGet("askOpen", false)) toggleAsk(true);

init();
