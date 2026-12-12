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
// Safari (Mac, iPhone): el mapa oscuro va con filtros CSS en vez del SVG (ver style.css).
if (/^((?!chrome|chromium|crios|android|edg).)*safari/i.test(navigator.userAgent)) document.documentElement.classList.add("cssdark");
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
  if (isLost(n)) return "LOST"; // como en la app: del grupo o ajeno, sin noticias = anillo cortado rojo
  if (n.member) {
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
// Puntitos de Bluetooth (5, como la vieja señal del iPhone): qué tan bien llega el enlace con el nodo.
function bleDots(rssi) {
  if (rssi == null) return 0;
  return rssi >= -60 ? 5 : rssi >= -70 ? 4 : rssi >= -78 ? 3 : rssi >= -86 ? 2 : rssi >= -94 ? 1 : 0;
}
function dotsSvg(rssi) {
  const n = bleDots(rssi), ink = css(n <= 1 ? "--attn" : "--text"), s = svg(30, 6);
  for (let i = 0; i < 5; i++) {
    const on = i < n;
    s.append(shape("circle", { cx: 3 + i * 6, cy: 3, r: on ? 3 : 2.4, fill: on ? ink : "none",
      stroke: on ? "none" : css("--control"), "stroke-width": 1.2 }));
  }
  s.append(Object.assign(document.createElementNS(NS, "title"), { textContent: `Bluetooth ${rssi} dBm` }));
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
    return c.group ? `Grupo: ${c.name}` : `Canal ${c.name}`;
  }
  return `DM: ${nodeName(+v)}`;
}

// --- barra de arriba ---
function renderTop() {
  $("meShort").textContent = S.me?.short || "—";
  $("conn").classList.toggle("on", S.connected);
  const p = S.connected && S.panel?.mk3 ? ` · panel MK3${S.panel.clientes ? " (Vlad escuchando)" : ""}` : "";
  $("connText").textContent = (S.connected ? "enlazado" : "sin enlace") + p;
  $("bleDots").replaceChildren(...(S.connected && S.bleRssi != null ? [dotsSvg(S.bleRssi)] : []));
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
    const who = last ? (last.dir === "out" ? (last.origin === "bot" ? "Bot: " : last.origin === "vlad" ? "Vlad: " : "Vos: ") : conv.startsWith("ch:") ? nodeShort(last.from_num) + ": " : "") : "";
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
    $("chatSub").textContent = c?.public ? "Canal público: lo lee cualquiera" : c?.group ? "Canal privado del grupo" : "Canal";
  }
  $("input").placeholder = k === "ch" ? "Mensaje al grupo" : "Mensaje";
  updateBytes();
  if (!S.msgs.has(conv)) S.msgs.set(conv, await api(`/api/messages?conv=${encodeURIComponent(conv)}`));
  markRead(conv); // aunque mientras cargaba se haya tocado otra: esta se abrió, cuenta como leída
  if (S.cur !== conv) { renderConvs(); return; }
  renderMsgs(); renderConvs();
  if (CANNED.list === null) loadCanned(); else renderCanned();
  $("input").focus();
}
// Leída hasta el último mensaje de la conversación (el más alto entre lo cargado y lo último que llegó).
function markRead(conv = S.cur) {
  if (!conv) return;
  const list = S.msgs.get(conv) || [];
  const top = Math.max(list.length ? list[list.length - 1].id : 0, S.convs.get(conv)?.id || 0, readUpTo[conv] || 0);
  if (top && top !== readUpTo[conv]) { readUpTo[conv] = top; lsSet("readUpTo", readUpTo); }
}

// Estado de un mensaje propio, con las palabras de la app.
function statusText(m) {
  const s = m.status || "";
  if (s === "entregado") return " · ✓✓ entregado";
  if (s === "repetido") return m.to_num === 0xffffffff ? " · ✓ salió" : " · ✓ repetido";
  if (quietBroadcast(m)) return " · salió, nadie cerca lo repitió";
  if (s.startsWith("error:")) return " · ✗ " + errorText(s.slice(6));
  return " · enviando…";
}
// A todo el canal no hay acuse real: el nodo lo da por entregado si oye a un vecino repetirlo. Si no oye
// a nadie, marca MAX_RETRANSMIT, pero el mensaje salió igual (pudo llegar o no): no es un error.
const quietBroadcast = (m) => m.to_num === 0xffffffff && ["error:MAX_RETRANSMIT", "error:TIMEOUT", "error:NO_RESPONSE"].includes(m.status);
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
    const failed = (m.status || "").startsWith("error:") && !quietBroadcast(m);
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
    b.append(coordText(m.text));
    const meta = el("div", "meta");
    if (m.origin === "bot") meta.append(el("span", "bot", "BOT"));
    if (m.origin === "vlad") meta.append(el("span", "bot", "VLAD"));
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
  if (g === "LOST") t.style.color = css("--attn");
  else if (isForeign(g) && repeats(n)) t.style.color = css("--relay");
  name.append(t, el("span", "when", isMe(n) ? "esta base" : ago(n.lastHeard)));
  // Como en la app: "perdido" primero, si repite (ajenos) y los saltos de la última vez que se lo oyó.
  const bits = [n.short];
  if (g === "LOST") bits.push("perdido");
  if (!n.member && !isMe(n)) bits.push(repeats(n) ? "repite" : "no repite");
  if (n.role && n.role !== "CLIENT") bits.push(n.role.replace(/_/g, " "));
  if (n.hops != null) bits.push(hopsText(n.hops) + (n.hops === 0 && n.snr != null ? ` · SNR ${n.snr}` : ""));
  if (n.battery != null) bits.push(n.battery > 100 ? "enchufado" : `${n.battery}%`);
  const sub = el("div", "sub label", bits.join(" · "));
  if (g === "LOST") sub.style.color = css("--attn");
  body.append(name, sub);
  li.append(body);
  if (!isMe(n) && !isLost(n)) li.append(barsSvg(bars(n), css("--text")));
  if (isMe(n) && S.connected && S.bleRssi != null) li.append(dotsSvg(S.bleRssi));
  li.onclick = () => { setView("map"); selectNode(n.num, true); };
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
  $("groupView").classList.toggle("hidden", v !== "group");
  if (v === "group") renderGroup();
  if (v === "bot") renderUsers();
  if (v !== "chat") $("layout").classList.add("open");
  else if (!S.cur) $("layout").classList.remove("open");
  if (v === "map") showMap(); else renderCard();
}
document.querySelectorAll(".view").forEach((b) => (b.onclick = () => setView(b.dataset.view)));
$("nodeBtn").onclick = () => linkDialog();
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

// --- mapa (MapScreen.kt): ficha del nodo abajo, herramientas TODO / RAS / MED / REP a la derecha ---
const MAP = { map: null, markers: new Map(), wps: new Map(), track: null, tracks: [], meas: [], measLayer: null,
  fitted: false, showOthers: true, showTracks: false, showMeasured: false, measurements: [], waypoints: [],
  selected: null, collapsed: false, more: false, forgetAsk: false, note: null, hiddenUntil: new Map() };
const HIDE_MS = 60_000;
const SENS_DBM = -131.5;   // LongFast (Range.sensitivityDbm): SF11, 250 kHz, 6 dB de ruido
const FULL_SCALE_DB = 40;  // Coverage.FULL_SCALE_DB
const CMR = [[0, .15, .30, .60, 1, .90, .90, .90, 1], [0, .15, .15, .20, .25, .50, .75, .90, 1], [0, .50, .75, .50, .15, 0, .10, .50, 1]];
function cmr(t) {
  const x = Math.min(1, Math.max(0, t)) * 8, i = Math.min(7, Math.floor(x)), f = x - i;
  const ch = (a) => Math.round((a[i] + (a[i + 1] - a[i]) * f) * 255);
  return `rgb(${ch(CMR[0])},${ch(CMR[1])},${ch(CMR[2])})`;
}
const signalDbm = (m) => (m.snr < 0 ? m.rssi + m.snr : m.rssi);
const measColor = (m) => cmr(0.16 + 0.76 * Math.min(1, Math.max(0, (signalDbm(m) - SENS_DBM) / FULL_SCALE_DB)));

function basePos() { const b = S.nodes.get(S.me?.num); return b && b.lat != null ? b : null; }
function distBearing(n) {
  const b = basePos();
  if (!b || n.lat == null || isMe(n)) return null;
  const R = 6371000, toR = Math.PI / 180, p1 = b.lat * toR, p2 = n.lat * toR, dl = (n.lon - b.lon) * toR;
  const a = Math.sin((p2 - p1) / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  const d = 2 * R * Math.asin(Math.sqrt(a));
  const brg = (Math.atan2(Math.sin(dl) * Math.cos(p2), Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dl)) / toR + 360) % 360;
  const card = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"][Math.round(brg / 45) % 8];
  return `${d < 1000 ? Math.round(d) + " m" : (d / 1000).toFixed(d < 10000 ? 1 : 0).replace(".", ",") + " km"} ${card}`;
}

function showMap() {
  if (!MAP.map) {
    MAP.map = L.map("map", { zoomControl: true, attributionControl: true }).setView([-31.4, -64.2], 9);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(MAP.map);
    MAP.map.on("click", () => { if (MAP.selected != null) closeCard(); });
    MAP.map.on("contextmenu", (e) => waypointDialog(e.latlng)); // clic derecho, o mantener apretado en el celular
    loadAntennas();
    renderLegend();
    api("/api/waypoints").then((w) => { MAP.waypoints = w; renderWaypoints(); }).catch(() => {});
    api("/api/measurements").then((m) => { MAP.measurements = m; updateTools(); }).catch(() => {});
  }
  setTimeout(() => { MAP.map.invalidateSize(); renderMap(); if (!MAP.fitted) fitMap(); }, 0);
}

function chipFor(n) {
  const g = glyphOf(n);
  const wrap = el("div", "chip" + (isForeign(g) ? " foreign" : "") + (g === "LOST" ? " lost" : "") + (g === "ME" ? " me" : "")
    + (MAP.selected === n.num ? " sel" : ""));
  wrap.append(glyph(n, 30));
  const tag = el("div", "tag");
  const label = el("span", "", g === "LOST" && n.member ? `${n.short || "?"} · ${ago(n.lastHeard).replace("hace ", "")}` : (n.short || "?").slice(0, 6));
  if (g !== "LOST" && g !== "ME") label.style.color = isForeign(g) ? (repeats(n) ? css("--relay") : css("--dim")) : inkOf(n, g);
  tag.append(label);
  if (n.member && !isMe(n) && !isLost(n)) tag.append(barsSvg(bars(n), css("--text")));
  wrap.append(tag);
  return wrap;
}

function visibleOnMap(n) {
  if (n.lat == null || n.lon == null) return false;
  if ((MAP.hiddenUntil.get(n.num) || 0) > Date.now()) return false;
  if (isMe(n) || n.member) return true;            // los del grupo siempre (perdidos, con anillo naranja)
  return MAP.showOthers && !isStale(n);            // los ajenos: con REP, y solo si se oyeron hace poco
}

function renderMap() {
  if (!MAP.map) return;
  const seen = new Set();
  for (const n of S.nodes.values()) {
    if (!visibleOnMap(n)) continue;
    seen.add(n.num);
    const icon = L.divIcon({ className: "", html: chipFor(n), iconSize: null, iconAnchor: [15, 15] });
    let mk = MAP.markers.get(n.num);
    const z = isMe(n) ? 1000 : MAP.selected === n.num ? 900 : n.member ? 500 : 0;
    if (!mk) {
      mk = L.marker([n.lat, n.lon], { icon, zIndexOffset: z }).addTo(MAP.map);
      mk.on("click", (e) => { L.DomEvent.stopPropagation(e); selectNode(n.num); });
      MAP.markers.set(n.num, mk);
    } else { mk.setLatLng([n.lat, n.lon]); mk.setIcon(icon); mk.setZIndexOffset(z); }
  }
  for (const [num, mk] of MAP.markers) if (!seen.has(num)) { mk.remove(); MAP.markers.delete(num); }
  renderTracks(); renderMeasured(); updateTools(); renderCard();
}

function fitMap() {
  const pts = [...MAP.markers.values()].map((m) => m.getLatLng());
  if (pts.length) { MAP.map.fitBounds(L.latLngBounds(pts).pad(0.15), { maxZoom: 14 }); MAP.fitted = true; }
}

// RAS: los rastros de las últimas 24 h de los que están en el mapa.
async function renderTracks() {
  MAP.tracks.forEach((t) => t.remove()); MAP.tracks = [];
  if (!MAP.showTracks || !MAP.map) return;
  if (!MAP.trackData || Date.now() - MAP.trackData.at > 60_000) MAP.trackData = { at: Date.now(), data: await api("/api/tracks?hours=24") };
  MAP.tracks.forEach((t) => t.remove()); MAP.tracks = [];
  for (const [num, pts] of Object.entries(MAP.trackData.data)) {
    const n = S.nodes.get(+num);
    if (!n || pts.length < 2 || !visibleOnMap(n)) continue;
    MAP.tracks.push(L.polyline(pts, { color: inkOf(n), weight: 2.5, opacity: 0.75, interactive: false }).addTo(MAP.map));
  }
}

// MED: lo medido de verdad (paquetes que llegaron directo, desde donde estaba el otro), con la escala de la cobertura.
function renderMeasured() {
  if (MAP.measLayer) { MAP.measLayer.remove(); MAP.measLayer = null; }
  if (!MAP.showMeasured || !MAP.map || !MAP.measurements.length) return;
  MAP.measLayer = L.layerGroup(MAP.measurements.map((m) => L.circleMarker([m.lat, m.lon], {
    radius: 6, color: "rgba(0,0,0,.8)", weight: 1, fillColor: measColor(m), fillOpacity: 0.94,
  }).bindTooltip(`${nodeShort(m.node)} · ${(m.dist / 1000).toFixed(1).replace(".", ",")} km · RSSI ${m.rssi} · SNR ${m.snr}`)))
    .addTo(MAP.map);
}

function renderWaypoints() {
  if (!MAP.map) return;
  MAP.wps.forEach((m) => m.remove()); MAP.wps.clear();
  for (const w of MAP.waypoints) {
    const wrap = el("div", "chip wp");
    wrap.append(el("div", "wp-icon", w.icon ? String.fromCodePoint(w.icon) : "📍"));
    const tag = el("div", "tag"); tag.append(el("span", "", w.name || "Waypoint")); wrap.append(tag);
    const mk = L.marker([w.lat, w.lon], { icon: L.divIcon({ className: "", html: wrap, iconSize: null, iconAnchor: [12, 12] }) })
      .bindPopup(() => { const d = el("div", "pop"); d.append(el("div", "t", w.name || "Waypoint"));
        if (w.description) d.append(el("div", "s", w.description));
        d.append(el("div", "label", `de ${nodeShort(w.node)} · ${ago(w.ts)}`));
        if (isAdmin()) { const del = el("button", "tbtn dim", "Borrar"); del.onclick = () => deleteWaypoint(w); d.append(del); } return d; })
      .addTo(MAP.map);
    MAP.wps.set(w.id, mk);
  }
}

function updateTools() {
  $("medBtn").classList.toggle("hidden", !MAP.measurements.length);
  $("rasBtn").classList.toggle("on", MAP.showTracks);
  $("medBtn").classList.toggle("on", MAP.showMeasured);
  $("repBtn").classList.toggle("on", MAP.showOthers);
  $("medLegend").classList.toggle("hidden", !MAP.showMeasured);
}
$("todoBtn").onclick = fitMap;
$("rasBtn").onclick = () => { MAP.showTracks = !MAP.showTracks; renderMap(); };
$("medBtn").onclick = () => { MAP.showMeasured = !MAP.showMeasured; renderMap(); };
$("repBtn").onclick = () => { MAP.showOthers = !MAP.showOthers; renderMap(); };

function renderLegend() {
  const lg = $("legend"); lg.replaceChildren();
  const ex = (role, member, extra = {}) => ({ num: 1, short: "", role, member, lastHeard: now(), ...extra });
  for (const [n, t] of [
    [{ ...ex("CLIENT", true), num: S.me?.num ?? -1 }, "La base"],
    [ex("CLIENT", true), "Del grupo"], [ex("ROUTER", true), "Fijo del grupo"],
    [ex("CLIENT", true, { lastHeard: 0 }), "Perdido"], [ex("ROUTER", false), "Ajeno que repite"], [ex("CLIENT_MUTE", false), "Ajeno que no repite"],
  ]) { lg.append(glyph(n, 22), el("span", "label", t)); }
  const ml = $("medLegend"); ml.replaceChildren(el("span", "label", "al límite"));
  const bar = el("span", "medbar");
  bar.style.background = `linear-gradient(90deg, ${[0, .25, .5, .75, 1].map((m) => cmr(0.16 + 0.76 * m)).join(",")})`;
  ml.append(bar, el("span", "label", "fuerte"));
}

// --- la ficha del nodo (NodeCard) ---
// El texto de un mensaje con las coordenadas subrayadas: clic = verlas en el mapa (coords.js).
function coordText(text) {
  const d = el("div", "text");
  const hits = window.findCoords ? findCoords(text) : [];
  let i = 0;
  for (const h of hits) {
    d.append(document.createTextNode(text.slice(i, h.start)));
    const a = el("a", "coord", text.slice(h.start, h.end));
    a.href = "#"; a.title = "Ver en el mapa";
    a.onclick = (e) => { e.preventDefault(); e.stopPropagation(); showPoint(h.lat, h.lon); };
    d.append(a); i = h.end;
  }
  d.append(document.createTextNode(text.slice(i)));
  return d;
}

// Un punto de un mensaje en el mapa: pin, distancia desde la base, y guardarlo como waypoint.
function showPoint(lat, lon) {
  MAP.fitted = true; // que el primer encuadre del mapa no le gane al punto
  setView("map");
  setTimeout(() => {
    if (!MAP.map) return;
    MAP.point?.remove();
    const icon = L.divIcon({ className: "pt-pin", html: "📍", iconSize: [28, 28], iconAnchor: [14, 26], popupAnchor: [0, -26] });
    const box = el("div", "pt-pop");
    box.append(el("div", "label", "Ubicación de un mensaje"), el("div", "mono", `${lat.toFixed(6)}, ${lon.toFixed(6)}`));
    const db = distBearing({ num: -1, lat, lon });
    if (db) box.append(el("div", "muted small", `Desde la base: ${db}`));
    const acts = el("div", "card-acts");
    const save = el("button", "tbtn", "Guardar como waypoint");
    save.onclick = () => { MAP.point?.remove(); MAP.point = null; waypointDialog({ lat, lng: lon }); };
    const close = el("button", "tbtn", "Cerrar");
    close.onclick = () => { MAP.point?.remove(); MAP.point = null; };
    acts.append(save, close); box.append(acts);
    MAP.point = L.marker([lat, lon], { icon }).addTo(MAP.map).bindPopup(box, { closeButton: false }).openPopup();
    MAP.map.setView([lat, lon], Math.max(MAP.map.getZoom(), 14));
  }, 60);
}

function selectNode(num, center = false) {
  if (MAP.selected !== num) { MAP.more = MAP.more && true; MAP.forgetAsk = false; MAP.note = null; }
  MAP.selected = num; MAP.collapsed = false;
  const n = S.nodes.get(num);
  if (center && n?.lat != null && MAP.map) MAP.map.setView([n.lat, n.lon], Math.max(MAP.map.getZoom(), 13));
  renderMap();
}
function closeCard() { MAP.selected = null; MAP.forgetAsk = false; MAP.note = null; renderMap(); }

function groupNames(n) {
  const gs = S.channels.filter((c) => c.group);
  if (gs.length < 2 || isMe(n)) return "";
  const names = (n.groups || []).map((i) => gs.find((c) => c.index === i)?.name).filter(Boolean);
  return names.length ? " · " + names.join(", ") : "";
}
function kindOf(n) {
  return kindBase(n).replace(/^Grupo/, (m) => m + groupNames(n));
}
function kindBase(n) {
  const g = glyphOf(n), lost = !isMe(n) && isLost(n);
  if (g === "ME") return "Este nodo · la base";
  if (!n.member) return (repeats(n) ? "Repetidor ajeno" : "Ajeno · no repite") + (lost ? " · sin noticias" : "");
  if (g === "BASE" || (g === "LOST" && n.role === "CLIENT_BASE")) return "Grupo · base" + (lost ? " · sin noticias" : "");
  if (FIXED.has(n.role)) return "Grupo · fijo" + (lost ? " · sin noticias" : "");
  return lost ? "Grupo · sin noticias" : "Grupo";
}
function tile(label, value, { warn = false, nBars = null, grow = 1 } = {}) {
  const t = el("div", "tile"); t.style.flex = grow;
  t.append(el("div", "label", label));
  const v = el("div", "v" + (warn ? " warn" : ""), value);
  if (nBars != null) { const row = el("div", "vrow"); row.append(v, barsSvg(nBars, css("--text"))); t.append(row); } else t.append(v);
  return t;
}
function textBtn(label, onClick, cls = "") { const b = el("button", "tbtn " + cls, label); b.onclick = onClick; return b; }

function renderCard() {
  drawTrace();
  const box = $("card");
  const n = MAP.selected != null ? S.nodes.get(MAP.selected) : null;
  if (!n || S.view !== "map") { box.classList.add("hidden"); return; }
  box.classList.remove("hidden"); box.replaceChildren();
  const lost = !isMe(n) && isLost(n);
  box.style.borderLeftColor = lost ? css("--attn") : isMe(n) ? css("--me") : css("--text");
  const head = el("div", "card-head");
  const title = el("div", "label", MAP.collapsed ? `${kindOf(n)} · ${n.short || n.id}` : kindOf(n));
  head.append(title, textBtn(MAP.collapsed ? "▴" : "▾", () => { MAP.collapsed = !MAP.collapsed; renderCard(); }),
    textBtn("✕", closeCard));
  box.append(head);
  if (MAP.collapsed) return;

  // Varios nodos en el mismo lugar: se elige cuál ver.
  const stack = [...S.nodes.values()].filter((o) => o.lat != null && n.lat != null && visibleOnMap(o)
    && Math.abs(o.lat - n.lat) < 1e-4 && Math.abs(o.lon - n.lon) < 1e-4);
  if (stack.length > 1) {
    box.append(el("div", "label", `${stack.length} nodos en este lugar`));
    const row = el("div", "stack");
    for (const o of stack) { const c = el("button", "schip" + (o.num === n.num ? " on" : ""), o.short || o.id); c.onclick = () => selectNode(o.num); row.append(c); }
    box.append(row);
  }
  const name = el("div", "card-name");
  const sh = el("span", "big", (n.short || "?").toUpperCase());
  sh.style.color = lost ? css("--attn") : isMe(n) ? css("--me") : n.member ? memberColor(n.num) : css("--text");
  name.append(sh, el("span", "long", n.long || n.id || ""));
  box.append(name);

  const tiles = el("div", "tiles");
  tiles.append(
    tile("Oído", isMe(n) ? "ahora" : ago(n.lastHeard).replace("hace ", ""), { warn: lost }),
    tile("Enlace", n.hops == null ? "—" : n.hops === 0 ? "dir." : String(n.hops), { nBars: !isMe(n) && !lost ? bars(n) : null }),
    tile("Dist.", distBearing(n) || "—", { grow: 1.3 }));
  box.append(tiles);

  // Sin ficha: no se sabe nombre, rol ni clave (un privado falla "sin su clave"). Se pide por radio.
  if (!isMe(n) && !n.long) {
    const r = el("div", "card-row");
    r.append(el("div", "muted", "Todavía no llegó su ficha: no se sabe el nombre ni el rol."), textBtn("Pedir datos", () => askInfo(n)));
    box.append(r);
  }

  const acts = el("div", "card-acts");
  if (!isMe(n)) {
    const m = el("button", "btn primary", "Mensaje"); m.onclick = () => { switchTab("chats"); openConv(`dm:${n.num}`); }; m.style.flex = 1.4;
    const t = el("button", "btn", "Trazar ruta"); t.onclick = () => traceTo(n); t.style.flex = 1.2;
    t.disabled = TRACE.state === "pending";
    acts.append(m, t);
  }
  const more = el("button", "btn", MAP.more ? "Menos" : "Más"); more.style.flex = 1;
  more.onclick = () => { MAP.more = !MAP.more; renderCard(); };
  acts.append(more);
  box.append(acts);
  if (!isMe(n) || (!MAP.more && MAP.rangeNode === n.num)) {
    const r = el("div", "card-row" + (!MAP.more && MAP.rangeNode === n.num ? "" : " end"));
    if (!MAP.more && MAP.rangeNode === n.num) r.append(textBtn("Ocultar alcance", () => { stopRange(); renderCard(); }));
    if (!isMe(n)) r.append(textBtn("Ocultar 1 min", () => hideNode(n.num)));
    box.append(r);
  }

  if (TRACE.node === n.num && TRACE.state) box.append(traceView(n));

  if (MAP.more) {
    box.append(el("hr"));
    const extra = [];
    if (n.battery != null) extra.push(n.battery > 100 ? "batería: USB" : `batería ${n.battery} %`);
    if (n.hops === 0 && n.snr != null) extra.push(`SNR ${(+n.snr).toFixed(1)} dB`);
    if (n.chUtil != null) extra.push(`canal ${(+n.chUtil).toFixed(0)} %`);
    if (n.alt != null) extra.push(`altura ${n.alt} m`);
    const tr = MAP.trackData?.data?.[n.num]; if (tr?.length > 1) extra.push(`rastro ${tr.length} pts`);
    if (extra.length) box.append(el("div", "label extra", extra.join(" · ")));
    const hw = [n.hw, n.role && n.role !== "CLIENT" ? n.role : null, n.id].filter(Boolean).join(" · ");
    if (hw) box.append(el("div", "label", hw.replace(/_/g, " ")));
    const al = antennaLine(n);
    if (al) box.append(el("div", "label extra", al));
    if (MAP.rangeNode === n.num && MAP.coverageMsg) box.append(el("div", "muted note", MAP.coverageMsg));
    const r0 = el("div", "card-row");
    if (n.lat != null) r0.append(textBtn(MAP.rangeNode === n.num ? "Ocultar alcance" : "Ver alcance", () => (MAP.rangeNode === n.num ? (stopRange(), renderCard()) : startRange(n))));
    if (isAdmin()) r0.append(textBtn("Antena", () => antennaDialog(n)));
    if (!isMe(n) && n.lat != null && basePos()) r0.append(textBtn("Perfil", () => profileDialog(n)));
    box.append(r0);
    const r = el("div", "card-row");
    r.append(textBtn("Recorrido 24 h", () => showTrack(n.num)));
    if (!isMe(n)) {
      if (isAdmin()) r.append(textBtn(n.favorite ? "★ Favorito" : "☆ Favorito", () => setFavorite(n, !n.favorite), n.favorite ? "me" : ""));
      r.append(textBtn("Pedir datos", () => askInfo(n)));
      if (isAdmin()) r.append(textBtn("Olvidar", () => { MAP.forgetAsk = true; renderCard(); }, "dim"));
    }
    box.append(r);
    if (MAP.forgetAsk) {
      const q = el("div", "confirm");
      q.append(el("div", "", `¿Olvidar ${n.short || n.id}? La base lo borra de su lista y sale del mapa. Si en realidad sigue activo, vuelve a aparecer la próxima vez que transmita.`));
      const row = el("div", "card-row end");
      row.append(textBtn("Cancelar", () => { MAP.forgetAsk = false; renderCard(); }), textBtn("Olvidar", () => forgetNode(n), "warn"));
      q.append(row); box.append(q);
    }
  }
  if (MAP.note) box.append(el("div", "muted note", MAP.note));
}

function hideNode(num) {
  MAP.hiddenUntil.set(num, Date.now() + HIDE_MS);
  MAP.selected = null;
  setTimeout(() => { if ((MAP.hiddenUntil.get(num) || 0) <= Date.now()) { MAP.hiddenUntil.delete(num); renderMap(); } }, HIDE_MS + 100);
  renderMap();
}
async function nodeAction(path, okNote) {
  try { await api(path, { method: "POST" }); MAP.note = okNote; } catch (e) { MAP.note = "✗ " + e.message; }
  renderCard();
}
const askInfo = (n) => nodeAction(`/api/ask-info/${n.num}`, "Datos pedidos: si contesta, se actualizan en un rato (depende de los saltos).");
async function setFavorite(n, on) {
  await nodeAction(`/api/favorite/${n.num}?on=${on}`, on ? "Marcado como favorito en la base." : "Ya no es favorito.");
}
async function forgetNode(n) {
  try { await api(`/api/forget/${n.num}`, { method: "POST" }); S.nodes.delete(n.num); MAP.selected = null; MAP.forgetAsk = false; renderNodes(); renderMap(); renderTop(); }
  catch (e) { MAP.note = "✗ " + e.message; renderCard(); }
}
async function showTrack(num) {
  const pts = await api(`/api/track/${num}?hours=24`);
  if (MAP.track) MAP.track.remove();
  if (pts.length < 2) { MAP.note = "Sin recorrido guardado en las últimas 24 h."; renderCard(); return; }
  MAP.track = L.polyline(pts.map((p) => [p.lat, p.lon]), { color: css("--attn"), weight: 4, opacity: 0.9 }).addTo(MAP.map);
  MAP.map.fitBounds(MAP.track.getBounds().pad(0.2));
  $("trackClear").classList.remove("hidden");
}
$("trackClear").onclick = () => { if (MAP.track) MAP.track.remove(); MAP.track = null; $("trackClear").classList.add("hidden"); };

// --- Trazar ruta (como el MK1): IDA y VUELTA con el SNR de cada salto ---
const TRACE = { node: null, state: null, result: null, me: null };
async function traceTo(n) {
  try { Object.assign(TRACE, await api(`/api/trace/${n.num}`, { method: "POST" })); MAP.note = null; }
  catch (e) { MAP.note = "✗ " + e.message; }
  renderCard();
}
/** Los saltos de la ida (o la vuelta) de la última medición hasta `num`: {from, to, snr en dB o null}. */
function traceHops(num, towards) {
  const r = TRACE.result || {};
  const q4 = (v) => (v == null || v === -128 ? null : v / 4);
  const path = [towards ? TRACE.me : num, ...((towards ? r.route : r.routeBack) || []), towards ? num : TRACE.me];
  const snr = (towards ? r.snrTowards : r.snrBack) || [];
  return path.slice(0, -1).map((from, i) => {
    let s = q4(snr[i]);
    if (!towards && i === path.length - 2 && s == null && r.rxSnr != null) s = r.rxSnr;
    return { from, to: path[i + 1], snr: s };
  });
}
/**
 * La medición en el mapa: la ida con una línea llena de un color y la vuelta punteada de otro. En cada tramo,
 * un punto con el color de su SNR (verde, amarillo, rojo; gris si no se sabe). Los tramos con un nodo sin
 * posición (o un repetidor que no se anotó) no se dibujan.
 */
function drawTrace() {
  if (MAP.traceLayer) { MAP.traceLayer.remove(); MAP.traceLayer = null; }
  const num = MAP.selected;
  if (!MAP.map || S.view !== "map" || num == null || TRACE.node !== num || TRACE.state !== "done" || !TRACE.result) return;
  const pos = (k) => { const x = S.nodes.get(k); return x && x.lat != null ? [x.lat, x.lon] : null; };
  const g = L.layerGroup();
  const vuelta = traceHops(num, false);
  const hasBack = (TRACE.result.routeBack || TRACE.result.snrBack || []).length || vuelta.some((x) => x.snr != null);
  const legs = [[traceHops(num, true), css("--trace-ida"), null, 4, 0.4, "Ida"]];
  if (hasBack) legs.push([vuelta, css("--trace-vuelta"), "7 6", 3, 0.6, "Vuelta"]);
  for (const [hops, color, dash, weight, at, label] of legs) {
    // Un repetidor sin identificar (0xffffffff) o sin posición no corta la línea: se puentea desde el último
    // nodo con posición hasta el próximo, más tenue, y en el punto va el peor SNR conocido de ese tramo.
    let start = null, skipped = 0, worst = null;
    for (const h of hops) {
      if (start == null) { if (!pos(h.from)) { skipped++; continue; } start = h.from; }
      if (h.snr != null && (worst == null || h.snr < worst)) worst = h.snr;
      const b = pos(h.to);
      if (!b) { skipped++; continue; }
      const a = pos(start);
      const via = skipped ? ` (por ${skipped} repetidor${skipped === 1 ? "" : "es"} sin posición o sin identificar)` : "";
      const tip = `${label}: ${nodeShort(start)} → ${nodeShort(h.to)}${via} · ${worst == null ? "SNR ?" : `SNR ${worst.toFixed(1)} dB`}`;
      L.polyline([a, b], { color, weight, opacity: skipped ? 0.5 : 0.9, dashArray: skipped ? "2 6" : dash })
        .bindTooltip(tip, { sticky: true }).addTo(g);
      const m = [a[0] + (b[0] - a[0]) * at, a[1] + (b[1] - a[1]) * at];
      L.circleMarker(m, { radius: 6, color, weight: 2, fillColor: css("--snr-" + (worst == null ? "unk" : snrClass(worst))),
        fillOpacity: 1 }).bindTooltip(tip).addTo(g);
      start = h.to; skipped = 0; worst = null;
    }
  }
  MAP.traceLayer = g.addTo(MAP.map);
}
/** Calidad de un salto por su SNR (dB): mismos cortes que CalandriApp (mesh/TraceRoute.kt). */
function snrClass(snr) { return snr == null ? "unk" : snr >= -5 ? "good" : snr >= -12 ? "fair" : "bad"; }
function traceView(n) {
  const box = el("div", "trace");
  box.append(el("div", "label", "Trazar ruta"));
  if (TRACE.state === "pending") { box.append(el("div", "big2", "Midiendo…"), el("div", "muted", "puede tardar hasta 90 s")); return box; }
  if (TRACE.state === "failed") { box.append(el("div", "big2 warn", "Sin respuesta"), el("div", "muted", "No volvió en 90 s. Puede estar lejos, apagado o sin saltos libres.")); return box; }
  const r = TRACE.result || {};
  const hops = (towards) => traceHops(n.num, towards);
  // Cada salto con el color de su SNR: verde bueno, amarillo justo, rojo flojo (los mismos cortes que la app).
  const chain = (h) => {
    const d = el("div", "chain");
    h.forEach((x, i) => {
      if (i) d.append(" » ");
      d.append(nodeShort(x.from) + " ", el("span", "snr " + snrClass(x.snr), x.snr == null ? "?" : (x.snr >= 0 ? "+" : "") + x.snr.toFixed(0) + " dB"));
    });
    if (h.length) d.append(" » " + nodeShort(h[h.length - 1].to));
    return d;
  };
  const ida = hops(true), vuelta = hops(false);
  box.append(el("div", "label leg ida", "Ida"), chain(ida));
  if ((r.routeBack || r.snrBack || []).length || vuelta.some((x) => x.snr != null)) box.append(el("div", "label leg vuelta", "Vuelta"), chain(vuelta));
  const all = [...ida, ...vuelta].filter((x) => x.snr != null);
  if (all.length) {
    const worst = all.reduce((a, b) => (b.snr < a.snr ? b : a));
    const q = { good: "bueno", fair: "justo", bad: "flojo" }[snrClass(worst.snr)];
    const sum = el("div", "muted", `${ida.length - 1 === 0 ? "Directo" : `${ida.length - 1} salto${ida.length - 1 === 1 ? "" : "s"}`} · enlace `);
    sum.append(el("span", "snr " + snrClass(worst.snr), q), ` · el más débil: ${nodeShort(worst.from)} → ${nodeShort(worst.to)} ${worst.snr.toFixed(0)} dB`);
    box.append(sum);
  }
  const again = el("button", "tbtn", "Trazar otra vez"); again.onclick = () => traceTo(n); box.append(again);
  return box;
}


// ==================== diálogos ====================
function modal(title, body, buttons) {
  const back = el("div", "modal-back");
  const box = el("div", "modal");
  box.append(el("div", "modal-title label", title));
  const content = el("div", "modal-body"); content.append(...[].concat(body)); box.append(content);
  const row = el("div", "modal-acts");
  const close = () => back.remove();
  for (const [label, cls, fn] of buttons) {
    const b = el("button", "btn " + (cls || ""), label);
    b.onclick = async () => { if (!fn || (await fn(close)) !== false) close(); };
    row.append(b);
  }
  box.append(row); back.append(box);
  back.onclick = (e) => { if (e.target === back) close(); };
  document.body.append(back);
  box.querySelector("input, textarea, select")?.focus();
  return { close, box, content };
}
function field(label, input) { const l = el("label", "fld"); l.append(el("span", "label", label), input); return l; }
function inp(type, value, attrs = {}) { const i = el("input"); i.type = type; i.value = value ?? ""; Object.assign(i, attrs); return i; }
const fmtNum = (v) => (Math.abs(v - Math.round(v)) < 0.05 ? String(Math.round(v)) : v.toFixed(1).replace(".", ","));
const fmtDist = (m) => (m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(m < 10000 ? 1 : 0).replace(".", ",")} km`);
function errLine(box, msg) { box.querySelector(".err")?.remove(); box.append(el("p", "err", "✗ " + msg)); }

// ==================== antena (ANTENA DE …) ====================
const ANT = { list: {} };
async function loadAntennas() { try { ANT.list = await api("/api/antennas"); } catch {} }
function antennaDialog(n, onSaved) {
  const a = ANT.list[n.num] || { gainDbi: 2, heightM: 1.5, cableDb: 0, txDbm: 22 };
  const gain = inp("number", a.gainDbi, { step: "0.5" }), height = inp("number", a.heightM, { step: "0.5", min: 0 });
  const cable = inp("number", a.cableDb, { step: "0.5", min: 0 }), power = inp("number", a.txDbm, { step: 1, min: 0, max: 30 });
  const mine = n.num === S.me?.num;
  const body = [el("p", "muted", "Meshtastic no manda la ganancia ni la altura de la antena: se cargan acá y sirven para el alcance y el perfil."
    + (mine ? " La de la base se le pasa al grupo: CalandriApp y las otras bases la usan sin cargarla."
      : a.shared ? " Estos datos los cargó su dueño y llegaron por el grupo; si los cambiás, los tuyos les ganan." : "")),
    field("Ganancia (dBi)", gain), field("Altura sobre el suelo (m)", height), field("Pérdida del cable (dB)", cable), field("Potencia (dBm)", power)];
  const m = modal(`Antena de ${(n.short || n.id).toUpperCase()}`, body, [
    ["Cancelar", "", null],
    ["Borrar", "", async () => { ANT.list = await api(`/api/antenna/${n.num}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "null" }); stopRange(n.num); renderCard(); }],
    ["Guardar", "primary", async () => {
      try {
        ANT.list = await api(`/api/antenna/${n.num}`, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ gainDbi: +gain.value, heightM: +height.value, cableDb: +cable.value, txDbm: +power.value }) });
        if (onSaved) onSaved(); else if (MAP.rangeNode === n.num) startRange(n); else renderCard();
      } catch (e) { errLine(m.content, e.message); return false; }
    }],
  ]);
}

// ==================== alcance (Ver alcance: cobertura con relieve, monte y ciudad) ====================
function antennaLine(n) {
  const a = ANT.list[n.num];
  if (!a) return null;
  const sens = SENS_DBM, ht = Math.max(a.heightM, 0.5), rxH = 1.5;
  const maxLoss = a.txDbm + a.gainDbi - a.cableDb + 2 - sens - 10;
  const horizon = 4120 * (Math.sqrt(ht) + Math.sqrt(rxH));
  const reach = (loss) => Math.min(10 ** ((loss + 20 * Math.log10(ht) + 20 * Math.log10(rxH)) / 40), 10 ** ((loss - 20 * Math.log10(915) + 27.55) / 20), horizon);
  return `Antena ${fmtNum(a.gainDbi)} dBi a ${fmtNum(a.heightM)} m${a.shared ? " (la cargó su dueño)" : ""} · alcance ≈ ${fmtDist(reach(maxLoss - 20))} ciudad, ${fmtDist(reach(maxLoss))} campo`;
}
async function startRange(n) {
  stopRange();
  MAP.rangeNode = n.num; MAP.coverageMsg = "Calculando con el relieve… (la primera vez baja los mapas de relieve de la zona)"; renderCard();
  try {
    const r = await api(`/api/coverage/${n.num}`);
    if (MAP.rangeNode !== n.num) return;
    MAP.coverage = L.imageOverlay(r.png, [[r.south, r.west], [r.north, r.east]], { opacity: 1, interactive: false }).addTo(MAP.map);
    MAP.coverageMsg = `${r.usedCover ? "Con relieve, monte y ciudad" : "Con relieve"}: señal en ${r.coveredPct}% del círculo de ${Math.round(r.radiusM / 1000)} km. Sin pintar = sombra o muy lejos.`;
    $("medLegend").classList.remove("hidden");
  } catch (e) { MAP.coverageMsg = "✗ " + e.message; }
  renderCard();
}
function stopRange() {
  if (MAP.coverage) MAP.coverage.remove();
  MAP.coverage = null; MAP.rangeNode = null; MAP.coverageMsg = null;
  $("medLegend").classList.toggle("hidden", !MAP.showMeasured);
}

// ==================== perfil (PERFIL A → B) ====================
async function profileDialog(n) {
  const holder = el("div", "", "Leyendo el relieve…");
  const m = modal(`Perfil ${S.me?.short || "base"} → ${n.short || n.id}`, holder, [["Cerrar", "primary", null]]);
  let r;
  try { r = await api(`/api/profile/${n.num}`); } catch (e) { holder.textContent = "✗ " + e.message; return; }
  holder.replaceChildren();
  const tone = r.verdict === "PASA" ? css("--text") : r.verdict === "LIMITE" ? css("--attn") : css("--error");
  const stats = el("div", "tiles");
  const t1 = tile("Enlace", r.verdict === "PASA" ? "PASA" : r.verdict === "LIMITE" ? "AL LÍMITE" : "NO PASA"); t1.querySelector(".v").style.color = tone;
  stats.append(t1, tile("Distancia", fmtDist(r.distanceM)));
  if (r.marginDb != null) { const t3 = tile("Margen", `${r.marginDb >= 0 ? "+" : ""}${Math.round(r.marginDb)} dB`); t3.querySelector(".v").style.color = tone; stats.append(t3); }
  holder.append(stats, profileChart(r, tone));
  const ends = el("div", "ends"); ends.append(el("span", "label", r.aName), el("span", "label", r.bName)); holder.append(ends);
  const w = r.worst, at = fmtDist(r.xs[w]);
  const p = (t, cls = "") => holder.append(el("p", "small " + cls, t));
  if (r.worstRatio >= 0.6) p("Línea de vista despejada: el terreno deja libre la zona de Fresnel.");
  else if (r.worstRatio >= 0) p(`Hay línea de vista, pero a ${at} el terreno se mete en la zona de Fresnel (despeja ${Math.round(r.worstRatio * 100)} %).`);
  else p(`A ${at} el terreno tapa la línea de vista por ${Math.round(r.terrain[w] - r.los[w])} m.`);
  if (r.diffractionDb >= 1) p(`Pérdida extra por el relieve ≈ ${Math.round(r.diffractionDb)} dB (difracción).`);
  if (r.clutterDb >= 1) p(`Pérdida por monte o ciudad alrededor de las antenas ≈ ${Math.round(r.clutterDb)} dB.`);
  const end = (name, ground, a, guess) => `${name}: terreno ${Math.round(ground)} m, antena a ${fmtNum(a.heightM)} m${guess ? " (supuesta, de mano)" : ""}`;
  // Sin la antena de la base el cálculo supone una de mano: cargarla desde acá y volver al perfil.
  if (r.aGuess && isAdmin() && S.me) {
    const b = el("button", "tbtn", "Cargar la antena de la base");
    b.onclick = () => { m.close(); antennaDialog(S.nodes.get(S.me.num) || S.me, () => profileDialog(n)); };
    holder.append(b);
  }
  p(end(r.aName, r.ground[0], r.aAnt, r.aGuess), "dim"); p(end(r.bName, r.ground[r.ground.length - 1], r.bAnt, r.bGuess), "dim");
  p(`Frecuencia ${r.freqMHz.toFixed(3).replace(".", ",")} MHz`, "dim");
  p((r.obstacles ? "Estimado con el relieve del SRTM (≈30 m) y el monte y la ciudad de WorldCover (en verde, arriba del terreno). "
    : "Estimado con el relieve del SRTM (≈30 m), sin monte ni ciudad (no están los datos de la zona). ")
    + "Un margen de 10 dB o más es lo que da un enlace estable."
    + (r.aGuess ? " La antena de la base es supuesta: cargala y el cálculo mejora (y se le pasa al grupo)."
      : r.bGuess ? " La otra antena es supuesta: si su dueño la carga en CalandriApp o en su base, llega sola." : ""), "dim");
  p(r.attribution, "label"); if (r.obstacles) p(r.coverAttribution, "label");
  m.box.classList.add("wide");
}
function profileChart(r, losColor) {
  const W = 600, H = 190, s = svg(W, H); s.setAttribute("class", "chart"); s.setAttribute("preserveAspectRatio", "none");
  const n = r.xs.length - 1, top = r.obstacles || r.terrain;
  let lo = Infinity, hi = -Infinity;
  for (let i = 0; i <= n; i++) { lo = Math.min(lo, r.terrain[i], r.los[i] - r.fresnel[i]); hi = Math.max(hi, top[i], r.los[i] + r.fresnel[i]); }
  const pad = (hi - lo) * 0.08 + 5; lo -= pad; hi += pad;
  const x = (i) => (r.xs[i] / Math.max(r.distanceM, 1)) * W, y = (v) => H * (1 - (v - lo) / (hi - lo));
  for (let k = 1; k <= 3; k++) s.append(shape("line", { x1: 0, y1: (H * k) / 4, x2: W, y2: (H * k) / 4, stroke: css("--line"), "stroke-width": 1 }));
  const pts = (arr) => arr.map((v, i) => `${x(i)},${y(v)}`).join(" ");
  s.append(shape("polygon", { points: `0,${H} ${pts(r.terrain)} ${W},${H}`, fill: "#3B4A3A" }));
  if (r.obstacles) s.append(shape("polygon", { points: `${pts(r.obstacles)} ${r.terrain.map((v, i) => `${x(i)},${y(v)}`).reverse().join(" ")}`, fill: "rgba(46,125,50,.75)" }));
  s.append(shape("polyline", { points: pts(r.terrain), fill: "none", stroke: "#8DA77F", "stroke-width": 2 }));
  for (const sign of [-1, 1]) s.append(shape("polyline", { points: r.los.map((v, i) => `${x(i)},${y(v + sign * r.fresnel[i])}`).join(" "), fill: "none", stroke: css("--fixed"), "stroke-opacity": 0.7, "stroke-width": 2, "stroke-dasharray": "8 6" }));
  s.append(shape("line", { x1: x(0), y1: y(r.terrain[0]), x2: x(0), y2: y(r.los[0]), stroke: css("--text"), "stroke-width": 4 }));
  s.append(shape("line", { x1: x(n), y1: y(r.terrain[n]), x2: x(n), y2: y(r.los[n]), stroke: css("--text"), "stroke-width": 4 }));
  s.append(shape("line", { x1: x(0), y1: y(r.los[0]), x2: x(n), y2: y(r.los[n]), stroke: losColor, "stroke-width": 3 }));
  if (r.worstRatio < 0.6) s.append(shape("circle", { cx: x(r.worst), cy: y(r.terrain[r.worst]), r: 7, fill: css("--attn") }));
  return s;
}

// ==================== waypoints: nuevo (clic derecho o mantener apretado en el mapa) ====================
const WP_ICONS = [0x1F4CD, 0x26FA, 0x1F6A9, 0x26A0, 0x1F4A7, 0x1F697, 0x1F3E0, 0x2B50];
function waypointDialog(latlng) {
  const name = inp("text", "", { maxLength: 29, placeholder: "Campamento, punto de encuentro…" });
  const desc = inp("text", "", { maxLength: 99 });
  const exp = el("select"); for (const [v, t] of [[0, "No vence"], [24, "1 día"], [72, "3 días"], [168, "1 semana"]]) exp.append(new Option(t, v));
  let icon = WP_ICONS[0];
  const icons = el("div", "icons");
  for (const c of WP_ICONS) { const b = el("button", "ico" + (c === icon ? " on" : ""), String.fromCodePoint(c)); b.type = "button";
    b.onclick = () => { icon = c; icons.querySelectorAll(".ico").forEach((x) => x.classList.toggle("on", x === b)); }; icons.append(b); }
  const groups = S.channels.filter((c) => c.group);
  const grpSel = el("select"); for (const g of groups) grpSel.append(new Option(g.name, g.index));
  const parts = [el("p", "muted", groups.length > 1 ? "Lo ve solo el grupo que elijas." : "Lo ve todo el grupo: va por el canal privado."),
    field("Nombre", name), field("Descripción (opcional)", desc), field("Ícono", icons), field("Vence", exp)];
  if (groups.length > 1) parts.splice(1, 0, field("Para qué grupo", grpSel));
  const m = modal("Nuevo waypoint", parts, [
    ["Cancelar", "", null],
    ["Mandar", "primary", async () => {
      try { await api("/api/waypoints", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.value, description: desc.value, lat: latlng.lat, lon: latlng.lng, icon, expireHours: +exp.value,
          channel: groups.length ? +grpSel.value || groups[0].index : 0 }) }); }
      catch (e) { errLine(m.content, e.message); return false; }
    }],
  ]);
}
async function deleteWaypoint(w) {
  modal(`¿Borrar "${w.name || "waypoint"}"?`, el("p", "muted", "Se borra para todo el grupo."), [["Cancelar", "", null],
    ["Borrar", "warn", async () => { try { await api(`/api/waypoints/${w.id}`, { method: "DELETE" }); } catch (e) { alertNote(e.message); } }]]);
}
function alertNote(t) { MAP.note = "✗ " + t; renderCard(); }

// ==================== mensajes rápidos (los del nodo) ====================
const CANNED = { list: null };
async function loadCanned() { try { CANNED.list = await api("/api/canned"); } catch { CANNED.list = []; } renderCanned(); }
function renderCanned() {
  const row = $("canned"); row.replaceChildren();
  if (!S.cur) return;
  for (const q of CANNED.list || []) { const c = el("button", "qchip", q); c.type = "button";
    c.onclick = () => { $("input").value = q; updateBytes(); $("input").focus(); }; row.append(c); }
  if (isAdmin()) { const ed = el("button", "qchip edit label", CANNED.list?.length ? "Editar" : "+ Mensajes rápidos"); ed.type = "button"; ed.onclick = cannedDialog; row.append(ed); }
}
function cannedDialog() {
  const ta = el("textarea"); ta.rows = 8; ta.value = (CANNED.list || []).join("\n");
  const m = modal("Mensajes rápidos", [el("p", "muted", "Uno por línea. Quedan guardados en la base y aparecen arriba del cuadro para mandarlos con un toque (entre todos, menos de 200 letras)."), ta], [
    ["Cancelar", "", null],
    ["Guardar", "primary", async () => {
      try { CANNED.list = await api("/api/canned", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages: ta.value.split("\n") }) }); renderCanned(); }
      catch (e) { errLine(m.content, e.message); return false; }
    }],
  ]);
}

// ==================== grupo y la base ====================
const ROLE_TEXT = {
  CLIENT_BASE: "Base: fija, repite como un router solo lo de sus favoritos (el grupo). Ideal para una base en una casa.",
  ROUTER: "Router: fijo en alto, repite todo lo que oye para todos. Habla poco de sí mismo.",
  CLIENT: "Cliente: el normal de un nodo de mano; repite si hace falta.",
  CLIENT_MUTE: "Mudo: no repite nada de los demás.",
  ROUTER_LATE: "Router tardío: repite después que los demás, para cubrir huecos.",
};
async function renderGroup() {
  const box = $("groupBody"); box.replaceChildren(el("p", "muted", "Leyendo…"));
  let g;
  try { g = await api("/api/group"); } catch (e) {
    box.replaceChildren(el("p", "err", "✗ " + e.message));
    if (isAdmin()) box.append(linkCard());  // sin nodo, lo primero es poder elegir uno
    return;
  }
  box.replaceChildren();
  const groups = g.groups || [];
  const c1 = el("div", "card");
  c1.append(el("div", "label", groups.length > 1 ? `${groups.length} grupos` : "Grupo"),
    el("h2", "", groups.length ? (groups.length > 1 ? "Los grupos de la base" : `Grupo: ${groups[0].name}`) : "Esta base no tiene grupo privado"));
  if (!groups.length) c1.append(el("p", "muted", "Hoy usa el canal público como principal: lo que mande (incluida su posición) lo puede leer cualquiera."));
  if (groups.length > 1) c1.append(el("p", "muted small", "Cada grupo es un canal privado con su clave: los de un grupo no leen lo del otro. La posición automática sale solo por el principal; a los demás se la mandás con un toque."));
  for (const gr of groups) {
    const card = el("div", "gcard");
    card.append(el("div", "gname", gr.name), el("div", "label", `${gr.primary ? "Principal · recibe la posición automática" : "Canal " + gr.index} · ${gr.members} miembros oídos`));
    const qr = el("div", "qr hidden");
    card.append(qr);
    const row = el("div", "card-row");
    if (gr.url) {
      const show = textBtn(groups.length === 1 ? "Ocultar QR" : "Mostrar QR", () => {
        const hidden = qr.classList.toggle("hidden");
        show.textContent = hidden ? "Mostrar QR" : "Ocultar QR";
        if (!hidden && !qr.firstChild) try { new QRCode(qr, { text: gr.url, width: 220, height: 220, colorDark: "#0e1217", colorLight: "#f1f3f5", correctLevel: QRCode.CorrectLevel.M }); } catch { qr.textContent = "No se pudo dibujar el QR."; }
      });
      row.append(show);
      const copy = textBtn("Copiar link", async () => { try { await navigator.clipboard.writeText(gr.url); copy.textContent = "Copiado ✓"; } catch { copy.textContent = "No se pudo copiar"; } });
      row.append(copy);
      if (groups.length === 1) { qr.classList.remove("hidden"); try { new QRCode(qr, { text: gr.url, width: 220, height: 220, colorDark: "#0e1217", colorLight: "#f1f3f5", correctLevel: QRCode.CorrectLevel.M }); } catch {} }
    }
    if (isAdmin()) {
      if (groups.length > 1) row.append(textBtn("Mandar la posición de la base", async () => {
        try { await api(`/api/group/position/${gr.index}`, { method: "POST" }); alertGroup(c1, `Posición mandada a ${gr.name}.`); } catch (e) { errLine(c1, e.message); } }));
      if (!gr.primary) row.append(textBtn("Hacer principal", () => applyGroupDialog("Hacer principal", `${gr.name} pasa a ser el principal: recibe la posición automática de la base.`,
        () => api(`/api/group/primary/${gr.index}`, { method: "POST" }))));
      row.append(textBtn("Cambiar el nombre", () => renameDialog(gr)));
      row.append(textBtn("Salir", () => applyGroupDialog(`¿Salir de ${gr.name}?`, "La base deja de leer sus mensajes y de ver a sus miembros. Para volver hace falta el QR." + (gr.primary ? " Otro canal pasa a ser el principal." : ""),
        () => api(`/api/group/leave/${gr.index}`, { method: "POST" })), "warn"));
    }
    card.append(row);
    c1.append(card);
  }
  if (groups.length && isAdmin()) c1.append(el("p", "muted small", "Ojo: el link y el QR llevan la clave del grupo. Pasáselos solo a los de ese grupo."));
  if (!g.groups && g.private && !g.url) c1.append(el("p", "muted", "El QR para sumarse lo ve quien administra la base."));
  const acts = el("div", "card-acts");
  const join = el("button", "btn", groups.length ? "Sumarme a otro grupo (link)" : "Unirme pegando el link"); join.onclick = () => joinDialog(groups.length > 0);
  const create = el("button", "btn", groups.length ? "Crear otro grupo" : "Crear grupo nuevo"); create.onclick = () => createDialog(groups.length > 0);
  acts.append(join, create); if (isAdmin()) c1.append(acts);
  const ch = el("div", "chs");
  for (const c of g.channels) ch.append(el("div", "label", `${c.index === 0 ? "Principal" : "Secundario"}: ${c.name} · ${c.kind} · ${c.position}`));
  c1.append(ch);
  const l = g.lora || {};
  c1.append(el("div", "label", `Radio: ${l.region} · ${(l.preset || "").replace(/_/g, " ")} · slot ${l.slot} · ${(l.freqMHz || 0).toFixed(3).replace(".", ",")} MHz · ${l.hopLimit} saltos · ${l.txEnabled ? "transmite" : "NO transmite"}`));
  box.append(c1);

  const c2 = el("div", "card");
  c2.append(el("div", "label", "La base"), el("h2", "", g.me?.long || "Base"));
  const ln = inp("text", g.me?.long || "", { maxLength: 39 }), sn = inp("text", g.me?.short || "", { maxLength: 4 });
  const role = el("select"); for (const r of Object.keys(ROLE_TEXT)) role.append(new Option(r.replace(/_/g, " "), r)); role.value = g.role;
  const roleHelp = el("p", "muted small", ROLE_TEXT[g.role] || ""); role.onchange = () => (roleHelp.textContent = ROLE_TEXT[role.value] || "");
  const grid = el("div", "grid"); grid.append(field("Nombre largo", ln), field("Nombre corto (hasta 4)", sn), field("Rol", role));
  const save = el("button", "btn primary", "Aplicar a la base");
  save.onclick = async () => {
    try {
      // Nombre y rol juntos, en un solo pedido: el rol reinicia el nodo.
      if (ln.value !== g.me?.long || sn.value !== g.me?.short || role.value !== g.role)
        await api("/api/base/owner", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ long: ln.value, short: sn.value, role: role.value !== g.role ? role.value : null }) });
      save.textContent = "Aplicado ✓ (la base se reconecta en unos segundos)";
    } catch (e) { errLine(c2, e.message); }
  };
  c2.append(grid, roleHelp, save);
  if (!isAdmin()) { c2.replaceChildren(el("div", "label", "La base"), el("h2", "", g.me?.long || "Base"),
    el("p", "muted", `${(g.role || "").replace(/_/g, " ")} · ${ROLE_TEXT[g.role] || ""}`)); }
  box.append(c2);
  if (isAdmin()) box.append(linkCard(), await baseConfigCard());
}

// Conexión: con qué nodo habla la base (USB o Bluetooth). Buscar y elegir sin reiniciar el programa.
function linkCard() {
  const c = el("div", "card");
  c.append(el("div", "label", "Conexión"), el("h2", "", "El nodo de la base"));
  const now = el("p", "muted"); c.append(now);
  const list = el("div", "linklist");
  const search = el("button", "btn primary", "Buscar nodos");
  // El nodo actual por Bluetooth: si se reinició y perdió el emparejamiento, Windows lo sigue teniendo
  // "conectado", no se anuncia y no sale en la búsqueda. Por eso Olvidar va acá, no solo en la lista.
  const repair = el("button", "btn", "Volver a emparejar");
  repair.title = "Si el nodo se reinició y la base no lo ve (error de PIN): borra el emparejamiento con esta PC y lo hace de nuevo con el PIN.";
  repair.style.display = "none"; search.style.whiteSpace = repair.style.whiteSpace = "nowrap";
  api("/api/link").then((l) => {
    now.textContent = `Ahora: ${l.now}${l.connected ? " · enlazado" : " · sin enlace"}`;
    if (!l.ble) return;
    repair.style.display = "";
    repair.onclick = async () => {
      repair.disabled = true;
      try { await postJson("/api/link/unpair", { address: l.ble }); }
      catch (e) { errLine(c, e.message); repair.disabled = false; return; }
      repair.disabled = false;
      pinDialog({ address: l.ble, name: "el nodo" }, c, pick({ ble: l.ble }, l.ble));
    };
  }).catch(() => {});
  const pick = (body, label) => async () => {
    try {
      await api("/api/link", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      list.replaceChildren(el("p", "muted", `Conectando a ${label}… (por Bluetooth puede tardar un minuto)`));
    } catch (e) { errLine(c, e.message); }
  };
  search.onclick = async () => {
    search.disabled = true; search.textContent = "Buscando… (unos 8 s)";
    list.replaceChildren();
    try {
      const r = await api("/api/link/scan");
      const row = (title, sub, onclick) => { const b = el("button", "linkrow"); b.append(el("div", "", title), el("div", "label", sub)); b.onclick = onclick; return b; };
      list.append(row("Automático", "Como el celular: se conecta solo al nodo que haya, por USB o Bluetooth emparejado", pick({}, "el nodo que haya")));
      list.append(el("div", "label", "Por USB"));
      if (!r.usb.length) list.append(el("p", "muted small", "No hay nada enchufado por USB."));
      for (const u of r.usb) list.append(row(u.port, u.name, pick({ port: u.port }, u.port)));
      list.append(el("div", "label", "Por Bluetooth"));
      if (r.bleError) list.append(el("p", "muted small", "No se pudo buscar por Bluetooth: " + r.bleError));
      else if (!r.ble.length) list.append(el("p", "muted small", "No se ve ningún nodo Meshtastic. Si está emparejado y conectado a otro aparato (o al sistema), no se anuncia: soltalo de ahí."));
      for (const b of r.ble) {
        const st = b.paired === true ? " · emparejado" : b.paired === false ? " · sin emparejar" : "";
        const go = b.paired === false ? () => pinDialog(b, c, pick({ ble: b.address }, b.name)) : pick({ ble: b.address }, b.name);
        const r1 = row(b.name, `${b.rssi ?? "?"} dBm${st}`, go);
        if (b.paired === true) {
          const forget = el("button", "tbtn", "Olvidar");
          forget.title = "Borrar el emparejamiento con esta PC (si quedó trabado). Después se empareja de nuevo con el PIN.";
          forget.onclick = async (e) => {
            e.stopPropagation();
            try { await postJson("/api/link/unpair", { address: b.address }); forget.replaceWith(el("span", "label", "olvidado")); }
            catch (err) { errLine(c, err.message); }
          };
          const wrap = el("div", "linkpair"); wrap.append(r1, forget); list.append(wrap);
        } else list.append(r1);
      }
      list.append(el("p", "muted small", "Por USB es lo más firme. El Bluetooth de la base es experimental: si se traba, tocá «Volver a emparejar». El nodo atiende un solo aparato por Bluetooth a la vez."));
    } catch (e) { errLine(c, e.message); }
    search.disabled = false; search.textContent = "Buscar de nuevo";
  };
  const btns = el("div", "linkpair"); btns.append(search, repair);
  c.append(btns, list);
  return c;
}

// Emparejar por Bluetooth con el PIN del nodo, como en la app.
function pinDialog(b, card, then) {
  const pin = inp("text", "123456", { inputMode: "numeric", maxLength: 6 });
  const msg = el("p", "muted small", "Poné el que muestra la pantalla del nodo (por defecto 123456).");
  modal(`Emparejar ${b.name}`, [msg, field("PIN", pin)], [["Cancelar", "", null], ["Emparejar", "primary", async () => {
    msg.textContent = "Emparejando…";
    try { await postJson("/api/link/pair", { address: b.address, pin: pin.value.trim() }); }
    catch (e) { msg.textContent = "✗ " + e.message; msg.className = "err"; return false; }
    await then();
  }]]);
}

// Tocar el nodo de arriba (como en la app): cambiar de nodo o enlazar uno.
function linkDialog() { modal("Enlace con el nodo", [linkCard()], [["Cerrar", "", null]]); }

// Configuración de la base: lo básico de la radio y la posición, y reiniciarla.
async function baseConfigCard() {
  const c = el("div", "card");
  c.append(el("div", "label", "Configuración de la base"));
  let cfg;
  try { cfg = await api("/api/base/config"); } catch (e) { c.append(el("p", "err", "✗ " + e.message)); return c; }
  c.append(el("p", "muted small", `Conectada por ${cfg.connection}.`));
  const hop = inp("number", cfg.hopLimit, { min: 1, max: 7 }), pw = inp("number", cfg.txPower, { min: 0, max: 30 });
  const tx = el("select"); tx.append(new Option("Sí", "1"), new Option("No (solo escucha)", "0")); tx.value = cfg.txEnabled ? "1" : "0";
  const pos = inp("number", cfg.positionSecs, { min: 0, max: 86400, step: 60 }), ni = inp("number", Math.round(cfg.nodeInfoSecs / 3600), { min: 1, max: 72 });
  const grid = el("div", "grid");
  grid.append(field("Saltos (1 a 7)", hop), field("Potencia (dBm, 0 = máxima)", pw), field("Transmite", tx),
    field("Manda su posición cada (s)", pos), field("Manda su ficha cada (h)", ni));
  const save = el("button", "btn primary", "Aplicar");
  save.onclick = async () => {
    try {
      await api("/api/base/config", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
        hopLimit: +hop.value, txPower: +pw.value, txEnabled: tx.value === "1", positionSecs: +pos.value, nodeInfoSecs: +ni.value * 3600 }) });
      save.textContent = "Aplicado ✓ (la base se reconecta en unos segundos)";
    } catch (e) { errLine(c, e.message); }
  };
  const reboot = el("button", "btn warn", "Reiniciar la base");
  reboot.onclick = () => modal("¿Reiniciar la base?", el("p", "muted", "Se apaga y vuelve a prender en unos segundos; la página se reconecta sola. Mientras tanto no recibe nada."),
    [["Cancelar", "", null], ["Reiniciar", "warn", async () => { try { await api("/api/base/reboot", { method: "POST" }); } catch (e) { alert(e.message); } }]]);
  const acts = el("div", "card-acts"); acts.append(save, reboot);
  c.append(grid, acts, ghostsBox());
  return c;
}
// Limpiar fantasmas: el mismo criterio que la app (repetidos por nombre, o sin oírse hace más de 7 días).
function ghostsBox() {
  const box = el("div", "ghosts");
  const btn = el("button", "btn", "Buscando fantasmas…"); btn.disabled = true;
  box.append(btn, el("p", "muted small", "Fantasmas: nodos repetidos con el mismo nombre (queda el más reciente; pasa al " +
    "reflashear o cambiar de placa) y los que no se oyen hace más de 7 días, salvo favoritos e ignorados. Se borran solo " +
    "de la lista de la base, sin reiniciarla. Si alguno sigue activo, vuelve a aparecer cuando transmita."));
  const load = async () => {
    let g;
    try { g = await api("/api/ghosts"); } catch (e) { btn.textContent = "Fantasmas: " + e.message; return; }
    btn.textContent = g.length ? `Limpiar fantasmas (${g.length})` : "Sin fantasmas";
    btn.disabled = !g.length;
    btn.onclick = () => {
      const list = el("ul", "ghost-list");
      for (const n of g) list.append(el("li", "", `${n.short || n.id} · ${n.long || "sin nombre"} — ` +
        (n.why === "repetido" ? "hay otro con el mismo nombre más nuevo" : `no se oye ${ago(n.lastHeard)}`)));
      modal("Limpiar fantasmas", [el("p", "", `Se olvidan ${g.length} nodos:`), list], [
        ["Cancelar", "", null],
        ["Limpiar", "warn", async () => {
          try {
            const r = await postJson("/api/ghosts/forget", { nums: g.map((n) => n.num) });
            for (const n of g) S.nodes.delete(n.num);
            renderNodes(); renderMap(); renderTop();
            btn.textContent = `Olvidados ${r.forgotten} ✓`; btn.disabled = true;
            setTimeout(load, 3000);
          } catch (e) { alert(e.message); }
        }],
      ]);
    };
  };
  load();
  return box;
}
function applyGroupDialog(title, text, call) {
  modal(title, [el("p", "", text), el("p", "muted", "Se reemplazan los canales de la base y su radio. La base puede reiniciarse; la página se reconecta sola.")], [
    ["Cancelar", "", null],
    ["Aplicar a la base", "primary", async (close) => { try { await call(); renderGroup(); } catch (e) { alert(e.message); } }],
  ]);
}
const postJson = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
function alertGroup(box, t) { box.querySelector(".okline")?.remove(); box.append(el("p", "muted okline", t)); }
function joinDialog(hasGroups) {
  const url = inp("text", "", { placeholder: "https://meshtastic.org/e/#…" });
  const m = modal(hasGroups ? "Sumarme a otro grupo" : "Unirme con link", [field("Link del grupo", url)], [["Cancelar", "", null], ["Siguiente", "primary", async () => {
    if (!/meshtastic\.org\/e\//i.test(url.value)) { errLine(m.content, "Ese link no es un grupo de Meshtastic."); return false; }
    let chk;
    try { chk = await postJson("/api/group/check", { url: url.value }); } catch (e) { errLine(m.content, e.message); return false; }
    const lines = chk.channels.map((c) => `${c.index === 0 ? "Principal" : "Secundario"}: ${c.name} · ${c.kind}`).join("\n");
    const body = [el("pre", "chs", lines)];
    const buttons = [["Cancelar", "", null]];
    if (chk.hasGroups && chk.new.length && !chk.clash) {
      body.push(el("p", "", `Lo podés sumar: la base sigue en sus grupos y además entra a ${chk.new.join(", ")}.`));
      buttons.push(["Reemplazar todo", "", async () => { try { await postJson("/api/group/join", { url: url.value }); renderGroup(); } catch (e) { alert(e.message); } }]);
      buttons.push(["Sumar a los grupos", "primary", async () => { try { await postJson("/api/group/add", { url: url.value }); renderGroup(); } catch (e) { alert(e.message); } }]);
    } else {
      if (chk.clash) body.push(el("p", "err", `Este grupo usa otra radio (${chk.clash}). Un nodo tiene una sola radio para todos sus grupos: si lo aplicás, reemplaza a los que hay.`));
      else if (chk.hasGroups && !chk.new.length) body.push(el("p", "muted", "La base ya está en este grupo."));
      body.push(el("p", "muted", "Se reemplazan los canales de la base y su radio. Puede reiniciarse; la página se reconecta sola."));
      buttons.push([chk.hasGroups ? "Reemplazar todo" : "Aplicar a la base", "primary", async () => { try { await postJson("/api/group/join", { url: url.value }); renderGroup(); } catch (e) { alert(e.message); } }]);
    }
    modal("Revisá antes de aplicar", body, buttons);
  }]]);
}
function createDialog(hasGroups) {
  const name = inp("text", "", { maxLength: 11 });
  modal(hasGroups ? "Crear otro grupo" : "Crear grupo", [field("Nombre (hasta 11)", name), el("p", "muted", "Clave nueva al azar (AES-256), región ANZ, LongFast, slot 20. Los demás se suman con el QR.")], [["Cancelar", "", null], ["Siguiente", "primary", () => {
    if (hasGroups) {
      modal("Revisá antes de aplicar", [el("p", "", `Grupo nuevo "${name.value}".`), el("p", "muted", "Sumarlo deja a la base también en los grupos que tiene. Reemplazar borra los demás.")], [
        ["Cancelar", "", null],
        ["Reemplazar todo", "", async () => { try { await postJson("/api/group/create", { name: name.value }); renderGroup(); } catch (e) { alert(e.message); } }],
        ["Sumar a los grupos", "primary", async () => { try { await postJson("/api/group/add", { name: name.value }); renderGroup(); } catch (e) { alert(e.message); } }],
      ]);
    } else applyGroupDialog("Revisá antes de aplicar", `Grupo nuevo "${name.value}".`, () => postJson("/api/group/create", { name: name.value }));
  }]]);
}
function renameDialog(g) {
  const name = inp("text", g.name, { maxLength: 11 });
  modal("Cambiar el nombre del grupo", [field("Nombre nuevo (hasta 11)", name), el("p", "muted", "Ojo: el nombre es parte de la llave del canal. Después de cambiarlo, los demás tienen que escanear el QR nuevo; hasta entonces no se leen entre ustedes. La clave y la frecuencia no cambian.")],
    [["Cancelar", "", null], ["Cambiar", "primary", () => applyGroupDialog("Revisá antes de aplicar", `El grupo pasa a llamarse "${name.value}".`,
      () => postJson("/api/group/rename", { name: name.value, index: g.index ?? 0 }))]]);
}

// ==================== usuarios del bot ====================
async function renderUsers() {
  const box = $("users"); if (!box) return;
  let list;
  try { list = await api("/api/users"); } catch (e) { box.replaceChildren(el("p", "err", "✗ " + e.message)); return; }
  box.replaceChildren();
  for (const u of list) {
    const r = el("div", "urow");
    r.append(el("span", "u", u.user), el("span", "label", u.role === "admin" ? "administra la base" : "cliente + bot"));
    if (!u.fixed) r.append(textBtn("Borrar", async () => { try { await api(`/api/users/${encodeURIComponent(u.user)}`, { method: "DELETE" }); renderUsers(); } catch (e) { alert(e.message); } }, "dim"));
    else r.append(el("span", "label", "clave en data/clave.txt"));
    box.append(r);
  }
  const user = inp("text", "", { placeholder: "usuario", autocapitalize: "none" }), pw = inp("password", "", { placeholder: "contraseña (8 o más)" });
  const role = el("select"); role.append(new Option("Cliente + bot de IA", "user"), new Option("Administra la base", "admin"));
  const add = el("button", "btn primary", "Agregar");
  add.onclick = async () => { try { await api("/api/users", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ user: user.value, password: pw.value, role: role.value }) }); renderUsers(); } catch (e) { errLine(box, e.message); } };
  const f = el("div", "uadd"); f.append(user, pw, role, add); box.append(f);
}

// --- bot ---
const MODES = [["siempre", "Siempre"], ["nombrado", "Si lo nombran"], ["pruebas", "Solo pruebas de señal"], ["nunca", "Nunca"]];
document.querySelectorAll("#botView select").forEach((s) => {
  for (const [v, t] of MODES) s.append(new Option(t, v));
  s.onchange = () => setBot({ [s.dataset.k]: s.value });
});
document.querySelectorAll("#botView input[data-n]").forEach((i) => (i.onchange = () => setBot({ [i.dataset.n]: +i.value })));
$("botOn").onchange = () => setBot({ enabled: $("botOn").checked });
$("botModel").onchange = () => setBot({ model: $("botModel").value.trim() });
$("botOllama").onchange = () => setBot({ ollama: $("botOllama").value.trim().replace(/\/+$/, "") });
$("vladOn").onchange = () => setBot({ vlad: { enabled: $("vladOn").checked } });
$("vladUrl").onchange = () => setBot({ vlad: { url: $("vladUrl").value.trim() } });
$("vladToken").onchange = () => { const t = $("vladToken").value.trim(); $("vladToken").value = ""; if (t) setBot({ vlad: { token: t } }); };
const nodeId = (num) => "!" + (num >>> 0).toString(16).padStart(8, "0");
function renderVlad(v) {
  if (!v) return;
  S.vlad = v;
  $("vladOn").checked = v.enabled;
  if (document.activeElement !== $("vladUrl")) $("vladUrl").value = v.url;
  $("vladToken").placeholder = v.token_set ? "guardado (escribí otro para cambiarlo)" : "el que te dio Vlad";
  const mine = new Set(v.nodos || []);
  // Los del grupo (no la base) y los que ya estaban anotados aunque hoy no aparezcan.
  const list = [...S.nodes.values()].filter((n) => n.member && !isMe(n)).map((n) => [nodeId(n.num), n.short || nodeId(n.num), n.long || ""]);
  for (const id of mine) if (!list.some(([i]) => i === id)) list.push([id, id, "(no está en la lista de nodos)"]);
  const box = $("vladNodes");
  box.replaceChildren(...list.map(([id, short, long]) => {
    const l = el("label", "switch"), c = el("input");
    c.type = "checkbox"; c.checked = mine.has(id);
    c.onchange = () => { const s = new Set(mine); c.checked ? s.add(id) : s.delete(id); setBot({ vlad: { nodos: [...s] } }); };
    l.append(c, el("span", "", `${short} ${long ? "· " + long : ""} (${id})`));
    return l;
  }));
  if (!list.length) box.append(el("p", "muted", "Todavía no hay nodos del grupo."));
  const st = v.status || {};
  const parts = [v.enabled ? "prendido" : "apagado", `${st.answered || 0} respuestas`];
  if (st.last) parts.push(`última ${hhmm(st.last)}`);
  $("vladStatus").textContent = parts.join(" · ") + (st.error ? ` · ✗ ${st.error}` : "");
  $("vladStatus").classList.toggle("err", !!st.error);
}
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
  if (document.activeElement !== $("botOllama")) $("botOllama").value = b.ollama;
  const st = b.status || {};
  const parts = [b.enabled ? "prendido" : "apagado", `${st.answered || 0} respuestas`];
  if (st.last) parts.push(`última ${hhmm(st.last)}`);
  $("botStatus").textContent = parts.join(" · ") + (st.error ? ` · ✗ ${st.error}` : "");
  $("botStatus").classList.toggle("err", !!st.error);
  renderVlad(b.vlad);
}

// --- estado y tiempo real ---
function applyState(st) {
  S.connected = st.connected; S.me = st.me || S.me; S.bleRssi = st.bleRssi ?? null; S.panel = st.panel || null;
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
function scheduleNodes() { clearTimeout(nodesTimer); nodesTimer = setTimeout(() => { renderNodes(); renderTop(); renderMap(); renderConvs(); if (S.vlad && !$("botView").classList.contains("hidden")) renderVlad(S.vlad); }, 300); }
function rerenderAll() { renderTop(); renderNodes(); renderConvs(); renderMsgs(); if (MAP.map) { MAP.markers.forEach((m) => m.remove()); MAP.markers.clear(); renderMap(); renderLegend(); renderWaypoints(); } }

function connectWs() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    if (ev.type === "state") applyState(ev.state);
    else if (ev.type === "ble") { S.bleRssi = ev.rssi; renderTop(); scheduleNodes(); }
    else if (ev.type === "message" || ev.type === "status") onMessage(ev.message);
    else if (ev.type === "node") { S.nodes.set(ev.node.num, ev.node); scheduleNodes(); }
    else if (ev.type === "position") {
      const n = S.nodes.get(ev.node);
      if (n) { n.lat = ev.lat; n.lon = ev.lon; n.lastHeard = Math.max(n.lastHeard || 0, ev.ts); scheduleNodes(); }
    } else if (ev.type === "bot") renderBot(ev.bot);
    else if (ev.type === "trace") { Object.assign(TRACE, ev.trace); renderCard(); }
    else if (ev.type === "antennas") loadAntennas().then(renderCard);
    else if (ev.type === "measurement") { MAP.measurements.push(ev.measurement); if (MAP.showMeasured) renderMeasured(); updateTools(); }
    else if (ev.type === "waypoints") { MAP.waypoints = ev.waypoints; renderWaypoints(); }
    else if (ev.type === "forget") { S.nodes.delete(ev.node); scheduleNodes(); }
  };
  ws.onclose = () => { applyState({ connected: false }); setTimeout(connectWs, 3000); };
}

const ME = { role: "admin", user: "", local: true };
const isAdmin = () => ME.role === "admin";
async function init() {
  try { Object.assign(ME, await api("/api/me")); } catch {}
  document.body.dataset.role = ME.role;
  if (!ME.local) { $("whoName").textContent = ME.user; $("whoBox").classList.remove("hidden"); }
  const [st, nodes, convs, bot] = await Promise.all([api("/api/state"), api("/api/nodes"), api("/api/conversations"),
    isAdmin() ? api("/api/bot") : Promise.resolve(null)]);
  nodes.forEach((n) => S.nodes.set(n.num, n));
  convs.forEach((m) => S.convs.set(m.conv, m));
  applyState(st); renderNodes(); if (bot) renderBot(bot);
  api("/api/trace").then((t) => Object.assign(TRACE, t)).catch(() => {});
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
if (lsGet("askOpen", false) && document.body.dataset.role !== "guest") toggleAsk(true);

init();
