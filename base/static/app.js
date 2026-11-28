// Calandria Base: chat y nodos. Todo texto que viene de la red se pone con textContent (nunca innerHTML).
const BROADCAST = 0xffffffff;
const MAX_BYTES = 200;
const S = { me: null, connected: false, channels: [], nodes: new Map(), convs: new Map(), msgs: new Map(),
  cur: null, reply: null };
const $ = (id) => document.getElementById(id);
const enc = new TextEncoder();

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
  const d = Date.now() / 1000 - sec;
  if (d < 60) return "recién";
  if (d < 3600) return `hace ${Math.floor(d / 60)} min`;
  if (d < 86400) return `hace ${Math.floor(d / 3600)} h`;
  return `hace ${Math.floor(d / 86400)} d`;
}
function hhmm(ts) { return new Date(ts * 1000).toLocaleTimeString("es-AR", { hour: "2-digit", minute: "2-digit" }); }
function dayOf(ts) { return new Date(ts * 1000).toLocaleDateString("es-AR", { weekday: "long", day: "numeric", month: "long" }); }

function convTitle(conv) {
  const [k, v] = conv.split(":");
  if (k === "ch") {
    const c = S.channels.find((c) => c.index === +v);
    return c ? (c.public ? `${c.name} (público)` : c.primary ? `${c.name} (grupo)` : c.name) : `Canal ${v}`;
  }
  return nodeName(+v);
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
    const isCh = conv.startsWith("ch:");
    li.append(el("div", "badge" + (isCh ? " ch" : ""), isCh ? "#" + conv.slice(3) : nodeShort(+conv.slice(3))));
    const body = el("div", "body");
    const name = el("div", "name");
    name.append(el("span", "", convTitle(conv)), el("span", "when", last ? hhmm(last.ts) : ""));
    body.append(name, el("div", "last", last ? (last.dir === "out" ? "Vos: " : (isCh ? nodeShort(last.from_num) + ": " : "")) + last.text : "Sin mensajes"));
    li.append(body);
    const unread = last && last.dir === "in" && last.id > (readUpTo[conv] || 0) && conv !== S.cur;
    if (unread) li.append(el("span", "unread", "•"));
    li.onclick = () => openConv(conv);
    ul.append(li);
  }
}

async function openConv(conv) {
  S.cur = conv; S.reply = null; $("replyBar").classList.add("hidden");
  $("layout").classList.add("open");
  $("chatTitle").textContent = convTitle(conv);
  const [k, v] = conv.split(":");
  if (k === "dm") {
    const n = S.nodes.get(+v);
    $("chatSub").textContent = n ? `Privado · ${n.short} · oído ${ago(n.lastHeard)}` : "Privado";
  } else {
    const c = S.channels.find((c) => c.index === +v);
    $("chatSub").textContent = c?.public ? "Canal público: lo lee cualquiera" : c?.primary ? "Canal privado del grupo" : "Canal privado";
  }
  $("input").disabled = !S.connected; updateBytes();
  if (!S.msgs.has(conv)) S.msgs.set(conv, await api(`/api/messages?conv=${encodeURIComponent(conv)}`));
  renderMsgs(); markRead(); renderConvs();
  $("input").focus();
}

function markRead() {
  const list = S.msgs.get(S.cur) || [];
  if (list.length) { readUpTo[S.cur] = list[list.length - 1].id; lsSet("readUpTo", readUpTo); }
}

function statusMark(m) {
  const s = m.status || "";
  if (s === "entregado") return ["✓✓", "ok", "Entregado"];
  if (s === "repetido") return ["✓", "ok", "Otro nodo lo repitió"];
  if (s.startsWith("error:")) return ["!", "bad", "No llegó: " + s.slice(6)];
  return ["·", "", "Enviado, sin confirmación todavía"];
}

function renderMsgs() {
  const box = $("msgs");
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
  box.replaceChildren();
  const list = S.msgs.get(S.cur) || [];
  if (!list.length) box.append(el("div", "empty", "Todavía no hay mensajes acá."));
  const byPkt = new Map(list.filter((m) => m.pkt_id).map((m) => [m.pkt_id, m]));
  let lastDay = "";
  for (const m of list) {
    const day = dayOf(m.ts);
    if (day !== lastDay) { box.append(el("div", "day", day)); lastDay = day; }
    const d = el("div", "msg" + (m.dir === "out" ? " out" : ""));
    if (m.dir === "in" && S.cur.startsWith("ch:")) {
      const who = el("div", "who", nodeName(m.from_num));
      who.title = "Escribirle en privado";
      who.onclick = () => openConv(`dm:${m.from_num}`);
      d.append(who);
    }
    if (m.reply_id && byPkt.has(m.reply_id)) d.append(el("div", "quote", byPkt.get(m.reply_id).text));
    d.append(el("div", "text", m.text));
    const meta = el("div", "meta");
    if (m.origin === "bot") meta.append(el("span", "bot", "bot"));
    let t = hhmm(m.ts);
    if (m.dir === "in") {
      t += m.hops === 0 ? " · directo" : m.hops != null ? ` · ${m.hops} salto${m.hops === 1 ? "" : "s"}` : "";
      if (m.hops === 0 && m.snr != null) t += ` · SNR ${m.snr}`;
    }
    meta.append(document.createTextNode(t));
    if (m.dir === "out") {
      const [sym, cls, tip] = statusMark(m);
      const s = el("span", cls, " " + sym); s.title = tip; meta.append(s);
    }
    d.append(meta);
    d.ondblclick = () => setReply(m);
    d.title = "Doble clic para responder";
    box.append(d);
  }
  if (atBottom || box.dataset.conv !== S.cur) box.scrollTop = box.scrollHeight;
  box.dataset.conv = S.cur;
}

function setReply(m) {
  if (!m.pkt_id) return;
  S.reply = m;
  $("replyText").textContent = "Respondiendo a: " + m.text;
  $("replyBar").classList.remove("hidden");
  $("input").focus();
}
$("replyCancel").onclick = () => { S.reply = null; $("replyBar").classList.add("hidden"); };

// --- nodos ---
function renderNodes() {
  const q = $("nodeSearch").value.trim().toLowerCase();
  const ul = $("nodeList");
  ul.replaceChildren();
  const list = [...S.nodes.values()].filter((n) => n.num !== S.me?.num)
    .filter((n) => !q || (n.long + " " + n.short + " " + (n.id || "")).toLowerCase().includes(q))
    .sort((a, b) => (b.lastHeard || 0) - (a.lastHeard || 0));
  $("nodeCount").textContent = S.nodes.size ? `(${S.nodes.size - (S.me ? 1 : 0)})` : "";
  for (const n of list) {
    const stale = !n.lastHeard || Date.now() / 1000 - n.lastHeard > 2 * 3600;
    const li = el("li", "item" + (stale ? " stale" : ""));
    li.append(el("div", "badge", n.short || "?"));
    const body = el("div", "body");
    const name = el("div", "name");
    name.append(el("span", "", n.long || n.id || "?"), el("span", "when", ago(n.lastHeard)));
    const bits = [];
    if (n.role && n.role !== "CLIENT") bits.push(n.role.toLowerCase().replace(/_/g, " "));
    if (n.hops === 0) bits.push("directo" + (n.snr != null ? ` · SNR ${n.snr}` : ""));
    else if (n.hops != null) bits.push(`${n.hops} salto${n.hops === 1 ? "" : "s"}`);
    if (n.battery != null) bits.push(n.battery > 100 ? "enchufado" : `batería ${n.battery}%`);
    if (n.lat != null) bits.push("con posición");
    if (n.mqtt) bits.push("MQTT");
    body.append(name, el("div", "last", bits.join(" · ") || "—"));
    li.append(body);
    li.onclick = () => { switchTab("chats"); openConv(`dm:${n.num}`); };
    ul.append(li);
  }
}
$("nodeSearch").oninput = renderNodes;

function switchTab(t) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === t));
  $("pane-chats").classList.toggle("hidden", t !== "chats");
  $("pane-nodes").classList.toggle("hidden", t !== "nodes");
}
document.querySelectorAll(".tab").forEach((b) => (b.onclick = () => switchTab(b.dataset.tab)));
$("back").onclick = () => { $("layout").classList.remove("open"); S.cur = null; renderConvs(); };

// --- enviar ---
function updateBytes() {
  const n = enc.encode($("input").value.trim()).length;
  $("bytes").textContent = n ? `${n}/${MAX_BYTES}` : "";
  $("bytes").classList.toggle("over", n > MAX_BYTES);
  $("sendBtn").disabled = !S.connected || !S.cur || !n || n > MAX_BYTES;
  const ta = $("input"); ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 140) + "px";
}
$("input").oninput = updateBytes;
$("input").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("composer").requestSubmit(); }
};
$("composer").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("input").value.trim();
  if ($("sendBtn").disabled) return;
  $("sendBtn").disabled = true;
  try {
    await api("/api/send", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ conv: S.cur, text, replyId: S.reply?.pkt_id ?? null }) });
    $("input").value = ""; $("replyCancel").onclick();
  } catch (err) { alertLine(err.message); }
  updateBytes();
};
function alertLine(t) { $("chatSub").textContent = "⚠ " + t; }

// --- estado y tiempo real ---
function applyState(st) {
  S.connected = st.connected; S.me = st.me || S.me;
  if (st.channels?.length) S.channels = st.channels;
  $("conn").classList.toggle("on", st.connected);
  $("connText").textContent = st.connected ? "base conectada" : "base desconectada";
  $("me").textContent = S.me ? `${S.me.long || ""} ${S.me.short ? "· " + S.me.short : ""}` : "—";
  $("input").disabled = !S.connected || !S.cur;
  updateBytes(); renderConvs();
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

function connectWs() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    if (ev.type === "state") applyState(ev.state);
    else if (ev.type === "message" || ev.type === "status") onMessage(ev.message);
    else if (ev.type === "node") { S.nodes.set(ev.node.num, ev.node); scheduleNodes(); }
  };
  ws.onclose = () => { applyState({ connected: false }); setTimeout(connectWs, 3000); };
}
let nodesTimer = null;
function scheduleNodes() { clearTimeout(nodesTimer); nodesTimer = setTimeout(() => { renderNodes(); renderConvs(); }, 300); }

async function init() {
  const [st, nodes, convs] = await Promise.all([api("/api/state"), api("/api/nodes"), api("/api/conversations")]);
  nodes.forEach((n) => S.nodes.set(n.num, n));
  convs.forEach((m) => S.convs.set(m.conv, m));
  applyState(st); renderNodes();
  connectWs();
  setInterval(renderNodes, 60000);
}
init();
