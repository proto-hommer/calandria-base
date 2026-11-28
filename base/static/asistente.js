// La página de los usuarios "solo el bot": un chat con el modelo de la base. La charla queda en este navegador.
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const load = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } };
const save = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
let history = load("assistHistory", []);
let busy = false;

function render() {
  const box = $("msgs");
  box.querySelectorAll(".ask-msg").forEach((e) => e.remove());
  for (const m of history) box.append(el("div", "ask-msg" + (m.role === "user" ? " me" : ""), m.content));
  if (busy) box.append(el("div", "ask-msg wait", "pensando…"));
  box.scrollTop = box.scrollHeight;
}
function grow() { const t = $("q"); t.style.height = "auto"; t.style.height = Math.min(t.scrollHeight, 140) + "px"; }

$("q").addEventListener("input", grow);
$("q").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("form").requestSubmit(); } });
$("form").onsubmit = async (e) => {
  e.preventDefault();
  const q = $("q").value.trim();
  if (!q || busy) return;
  history.push({ role: "user", content: q });
  $("q").value = ""; grow(); busy = true; render();
  try {
    const r = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages: history.slice(-10) }) });
    const j = await r.json().catch(() => ({}));
    if (r.status === 401) { location.href = "/login"; return; }
    if (!r.ok) throw new Error(j.detail || r.statusText);
    history.push({ role: "assistant", content: j.answer });
    history = history.slice(-30); save("assistHistory", history);
  } catch (err) {
    history.pop(); $("q").value = q;
    busy = false; render();
    $("msgs").append(el("div", "ask-msg err", "✗ " + err.message));
    return;
  }
  busy = false; render();
};
fetch("/api/me").then((r) => r.json()).then((m) => { $("who").textContent = m.user || "—"; }).catch(() => {});
render();
