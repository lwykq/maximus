import { Face, OUTFITS } from "/face.js";
import { render as md, plain } from "/md.js";

// ---------- small helpers ----------
const h = (tag, props, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "style") e.style.cssText = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && !["list", "for"].includes(k)) e[k] = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.flat(9).filter(k => k != null && k !== false));
  return e;
};
const PATHS = {
  menu: "M4 7h16M4 12h16M4 17h16", down: "M6 9l6 6 6-6", back: "M15 6l-6 6 6 6", plus: "M12 5v14M5 12h14", close: "M6 6l12 12M18 6L6 18",
  up: "M12 19V5M6 11l6-6 6 6", stop: "M7 7h10v10H7z", mic: "M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3zM6 11a6 6 0 0 0 12 0M12 17v4",
  eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z", image: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15 9h.01",
  chat: "M4 5h16v11H9l-5 4z", check: "M5 12.5l4.5 4.5L19 7.5", clock: "M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM12 7.5V12l3 2", brain: "M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V6a3 3 0 0 0-3-2zM15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z", pc: "M3 5h18v11H3zM9 20h6M12 16v4", phone: "M7 3h10v18H7zM11 18h2", call: "M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A15 15 0 0 1 3 6a2 2 0 0 1 2-2z", brush: "M4 20c3 0 4-1 4-3a2.5 2.5 0 0 1 5 0c0 3-4 4-9 3zM12 14l8-10-10 8",
  sound: "M4 10v4h4l5 4V6l-5 4zM16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11", gear: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1",
  key: "M14 4a6 6 0 1 0 0 12 6 6 0 0 0 0-12zM10 14l-6 6M6 18l2 2", chart: "M5 20V10M12 20V4M19 20v-7", bolt: "M13 3L5 14h6l-1 7 8-11h-6z", scales: "M12 4v16M7 20h10M5 7h14M5 7l-3 7h6zM19 7l-3 7h6z",
  trash: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13", pin: "M9 4h6l-1 6 3 3H7l3-3zM12 13v7", edit: "M4 20h4L19 9l-4-4L4 16z", play: "M7 5l12 7-12 7z", undo: "M9 7L4 12l5 5M4 12h11a5 5 0 0 1 0 10", term: "M4 5h16v14H4zM7 9l3 3-3 3M12 15h5", file: "M6 3h8l4 4v14H6zM14 3v4h4", globe: "M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM3.5 12h17M12 3.5c5 5 5 12 0 17c-5-5-5-12 0-17", hand: "M8 12V6a1.5 1.5 0 0 1 3 0v5V4.500a1.500 1.500 0 0 1 3 0V11V6a1.500 1.500 0 0 1 3 0v8a6 6 0 0 1-6 6c-3 0-4-2-7-6.500a1.500 1.500 0 0 1 2.500-1.500z", power: "M12 3v9M6.500 7a8 8 0 1 0 11 0", keyb: "M3 7h18v10H3zM7 11h.01M11 11h.01M15 11h.01M8 14h8",
};
const icon = name => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS(s.namespaceURI, "path"); s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "i"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", PATHS[name] || PATHS.bolt); s.append(p); return s; };
const ib = (name, title, onclick, on) => h("button", { class: "ib" + (on ? " on" : ""), title, "aria-label": title, type: "button", onclick }, icon(name));

async function api(path, body, method) {
  const r = await fetch("/api/" + path, body === undefined && !method ? {} : { method: method || "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data.error || "Something went wrong"), { status: r.status });
  return data;
}
const attempt = async (fn, done) => { try { const r = await fn(); if (done) toast(done); return r; } catch (e) { toast(e.message); face.feel("sad", 2500); } };
const ago = t => { const s = Date.now() / 1000 - t; return s < 60 ? "just now" : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" }); };
const at = t => new Date(t * 1000).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" });

// ---------- state ----------
const root = document.getElementById("root"), face = new Face(), wantsOverlay = new URLSearchParams(location.search).has("overlay");
let st = null, set = {}, chat = null, page = "chat", shape = "buddy", side = { right: true, bottom: true }, busy = new Set(), asks = new Map(), images = [], draft = "",
  today = 0, live = { running: false }, bubble = null, stream = null, prompts = [], adopting = false, voiceOn = false, control = "", escWorks = true, lastWords = "", unread = false, senate = null, ws;
const overlay = () => wantsOverlay && st?.overlay;
const $ = q => root.querySelector(q);

// ---------- voice ----------
let saying = null, player = null;                                  // while he talks, his own voice must not count as yours
const tellEars = body => { if (overlay() && set.wake_word) api("ears", body).catch(() => {}); };
const quietDown = () => { saying = null; window.speechSynthesis?.cancel(); player?.pause(); player = null; };
function shush() { if (!saying) return; quietDown(); tellEars({ speaking: false }); }
// Sentence by sentence, so he starts talking before the whole answer has been made.
const pieces = words => { const out = []; for (const p of words.split(/(?<=[.!?])\s+|\n+/)) if (/[\p{L}\p{N}]/u.test(p)) out.length > 1 && out.at(-1).length + p.length < 220 ? out[out.length - 1] += " " + p : out.push(p.trim()); return out; };
const sound = async text => { const r = await fetch("/api/speech", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) }); if (!r.ok) throw new Error("no voice"); return r.blob(); };
const play = blob => new Promise((ok, no) => { const url = URL.createObjectURL(blob), a = player = new Audio(url), end = f => () => { URL.revokeObjectURL(url); f(); }; a.onended = end(ok); a.onpause = () => a.ended || end(ok)(); a.onerror = end(no); a.play().then(() => face.feel("talking"), end(no)); });
// "Re-totem!" can't wait for the rest of a sentence. These few are made ahead of time, so they start at once.
async function shout(text) {
  quietDown();
  const me = saying = { tip: true };
  tellEars({ speaking: true, words: text });
  try { await play(await sound(text)); } catch { if (saying === me) { saying = null; return speak(text); } }
  if (saying === me) { shush(); rest(); }
}
async function speak(text, { then } = {}) {
  const words = plain(text).slice(0, 900);
  if (!words) return;
  quietDown();
  const me = saying = {}, done = ended => { if (saying !== me) return; shush(); rest(); if (ended) then?.(); };
  tellEars({ speaking: true, words });
  if (st.voice_ready) try {
    const parts = pieces(words), make = i => { const p = parts[i] && sound(parts[i]); p?.catch?.(() => {}); return p; };
    for (let i = 0, next = make(0); i < parts.length; i++) {
      const clip = await next;
      if (saying !== me) return;
      next = make(i + 1);
      await play(clip);
      if (saying !== me) return;
    }
    return done(true);
  } catch { if (saying !== me) return; }
  if (!("speechSynthesis" in window)) return done(false);          // the computer's own voice, if his isn't installed
  const u = new SpeechSynthesisUtterance(words);
  u.voice = speechSynthesis.getVoices().find(v => /^en/.test(v.lang) && /Daniel|Ryan|Guy|David/.test(v.name)) || null;
  u.onstart = () => saying === me && face.feel("talking");
  u.onend = () => done(true); u.onerror = () => done(false);
  speechSynthesis.speak(u);
}
function chime(high) {
  if (!set.sound) return;
  try {
    const a = chime.ctx ||= new AudioContext(), g = a.createGain(); g.connect(a.destination); g.gain.setValueAtTime(.0001, a.currentTime); g.gain.exponentialRampToValueAtTime(.09, a.currentTime + .02); g.gain.exponentialRampToValueAtTime(.0001, a.currentTime + .5);
    (high ? [660, 880] : [520, 660]).forEach((f, i) => { const o = a.createOscillator(); o.type = "triangle"; o.frequency.value = f; o.connect(g); o.start(a.currentTime + i * .11); o.stop(a.currentTime + .5); });
  } catch { /* no sound device */ }
}

// ---------- his mood when nothing special is happening ----------
let sleepTimer, hearing = false, muted = false;
function rest() {
  clearTimeout(sleepTimer);
  if (saying && player) return face.feel("talking");
  face.feel(asks.size ? "alert" : voiceOn || hearing ? "listening" : busy.size ? "working" : live.running ? "watching" : "idle");
  if (!busy.size && !live.running && !asks.size && !voiceOn && !hearing && set.sleep_after) sleepTimer = setTimeout(() => face.feel("sleepy"), set.sleep_after * 60000);
}
// A stretch and a yawn if he was asleep, then whatever he should be doing.
function wake() { const slept = face.base === "sleepy"; rest(); if (slept) face.feel("waking", 900); }
const react = (mood, ms) => { clearTimeout(sleepTimer); face.feel(mood, ms); sleepTimer = setTimeout(rest, ms + 60); };
addEventListener("pointerdown", () => { if (face.base === "sleepy") wake(); });
document.addEventListener("visibilitychange", () => face.run());

// ---------- look ----------
const darkQuery = matchMedia("(prefers-color-scheme: dark)");
function dress() {
  const d = document.documentElement;
  d.classList.toggle("dark", set.theme === "dark" || (set.theme === "auto" && darkQuery.matches));
  d.style.setProperty("--accent", set.accent); d.style.setProperty("--size", set.text_size + "px"); d.style.setProperty("--opacity", overlay() ? set.opacity / 100 : 1);
  d.classList.toggle("full", !overlay());
  face.style(set.face, set.accent);
}
darkQuery.onchange = dress;
root.onmouseenter = () => document.documentElement.style.setProperty("--opacity", 1);
root.onmouseleave = () => overlay() && document.documentElement.style.setProperty("--opacity", set.opacity / 100);

function toast(text, act) { $(".toast")?.remove(); const host = $(".panel"); if (!host) return say("", text); const t = h("div", { class: "toast", role: "status" }, h("span", {}, text), act && h("button", { class: "btn main", onclick: () => { t.remove(); act(); } }, "Open")); host.append(t); setTimeout(() => t.remove(), act ? 20000 : 4200); }

// ---------- window shapes ----------
async function go(next, w, hgt) {
  if (!overlay()) { shape = "panel"; return draw(); }
  const shrinking = next !== "panel" && shape === "panel";
  if (shrinking) { shape = next; root.replaceChildren(); }
  const r = await api("overlay/shape", { shape: next, w: w || 0, h: hgt || 0 }).catch(() => null);
  if (r && next !== "hud") side = r;
  shape = next; draw();
}
let bubbleTimer;
function say(title, text, more = {}) {
  if (shape === "panel") return title ? toast(`${title}: ${text}`) : toast(text);
  if (shape === "hud") return hudSay(text);
  bubble = { title, text, ...more };
  clearTimeout(bubbleTimer);
  go("bubble").then(() => {
    const b = $(".bubble");
    if (b) api("overlay/shape", { shape: "bubble", h: Math.min(320, Math.max(112, b.scrollHeight + 44)) });
  });
  if (!more.ask) bubbleTimer = setTimeout(quiet, more.keep || 9000);
}
function quiet() { clearTimeout(bubbleTimer); bubble = null; if (shape === "bubble") { const a = [...asks.values()][0]; a ? say("", "", { ask: a }) : go("buddy"); } }

function draw() {
  if (shape === "panel") drawPanel(); else if (shape === "hud") drawHud(); else drawBuddy();
  rest();
}
const pic = () => face.attach(h("canvas", { "aria-hidden": "true" }));

function drawBuddy() {
  let from;
  const me = h("div", { class: "me pywebview-drag-region", title: "Click to open. Drag to move.", role: "button", tabIndex: 0, onmousedown: e => from = [e.screenX, e.screenY],
    onkeydown: e => e.key === "Enter" && go("panel"),
    onclick: e => { if (from && Math.hypot(e.screenX - from[0], e.screenY - from[1]) > 4) return api("overlay/moved", {}); unread = false; bubble = null; page = "chat"; go("panel"); } }, pic(), unread && h("i", { class: "dot" }));
  const b = shape === "bubble" && bubble && h("div", { class: "bubble" }, bubble.ask ? askCard(bubble.ask, true) : [bubble.title && h("h4", {}, bubble.title), h("p", {}, bubble.text),
    bubble.chat && h("div", { class: "row" }, h("button", { class: "btn", onclick: () => { open(bubble.chat); } }, "Open"))]);
  root.replaceChildren(h("div", { class: `buddy ${side.right ? "" : "left"} ${side.bottom ? "" : "top"}` }, b, me));
}

function drawHud() { root.replaceChildren(h("div", { class: "hud" }, h("div", {}, pic(), h("p", { id: "caption" }, lastWords || "Watching. I'll speak up when it matters.")))); }
function hudSay(text) { lastWords = text; const c = $("#caption"); if (c) c.textContent = text; }

// ---------- the panel ----------
const inApp = /MaximusApp/.test(navigator.userAgent);   // the iPhone app
const callHim = () => { location.href = "maximus://call"; };   // the app switches calls on by itself if they were off
const MENU = [
  ["chats", "chat", "Chats", "Past conversations"], ["live", "bolt", "Live", "Watches your screen"], ["today", "check", "Today", "To-dos, reminders, routines"], ["widgets", "grid", "Widgets", "Things he built for you"],
  ["business", "chart", "Business", "Customers, money, drafts"], ["memory", "brain", "Memory", "What he knows about you"], ["prompts", "keyb", "Shortcuts", "Saved prompts and hotkeys"], ["pc", "pc", "This PC", "Speed, memory, temperature"], ["devices", "phone", "Devices", "Phone and other computers"], ...(inApp ? [["calls", "phone", "Calls", "Talk to him for free"]] : []),
  ["style", "brush", "Look", "Colours, outfit, size"], ["voice", "sound", "Voice", "Listening and talking"], ["backup", "call", "Backup & calls", "Grok and phone calls"], ["settings", "gear", "Settings", "Eye, hands, folder"],
];
const REMOTE_MENU = ["chats", "today", "business", "memory", "pc", ...(inApp ? ["calls"] : [])];

function drawPanel() {
  const title = page === "chat" ? "Maximus" : page === "menu" ? "Menu" : (MENU.find(m => m[0] === page) || [])[2] || { usage: "Key & costs", screen: "Your screen" }[page] || "Maximus";
  const top = h("header", { class: "top" + (overlay() ? " pywebview-drag-region" : ""), onmouseup: () => overlay() && setTimeout(() => api("overlay/moved", {}), 200) },
    page === "chat" ? pic() : ib("back", "Back", () => show(page === "menu" ? "chat" : "menu")),
    h("div", { class: "who" }, h("b", {}, title), page === "chat" && h("small", { id: "status" }, status())),
    page === "chat" && inApp && ib("call", "Call Maximus", callHim), page === "chat" && ib("plus", "New chat", newChat), page === "chat" && ib("menu", "Menu", () => show("menu")), overlay() && ib("down", "Shrink", () => { page = "chat"; go("buddy"); }));
  root.replaceChildren(h("main", { class: "panel" }, top, h("div", { id: "live" }), h("section", { class: "scroll", id: "body", tabIndex: -1 }), page === "chat" && awake() && composer(), overlay() && grip()));
  drawLive(); body();
  if (page === "chat" && !st.remote) $("textarea")?.focus();
}
const status = () => asks.size ? "Waiting for you" : control ? (st.remote ? "Using your PC" : escWorks ? "In control. Esc stops him" : "In control. Ctrl+Alt+X stops him") : hearing ? "Listening" : busy.has(chat) ? "Working on it" : live.running ? "Watching your screen" : st.remote ? `On ${st.name}` : muted && set.wake_word ? "Muted until you say Maximus" : set.eye === "off" ? "Eye closed" : "Ready";
const refreshStatus = () => { const s = $("#status"); if (s) s.textContent = status(); const b = $("#send"); if (b) b.replaceWith(sendButton()); };

function grip() {
  const g = h("div", { class: "grip" + (side.right ? " left" : ""), title: "Drag to resize", style: side.bottom ? "top:0;bottom:auto;cursor:" + (side.right ? "nwse-resize" : "nesw-resize") : "" });
  g.onpointerdown = e => {
    g.setPointerCapture(e.pointerId);
    const x = e.screenX, y = e.screenY, w0 = innerWidth, h0 = innerHeight; let waiting = false, last = e;
    g.onpointermove = m => { last = m; if (waiting) return; waiting = true; setTimeout(async () => { await api("overlay/resize", { w: Math.round(w0 + (last.screenX - x) * (side.right ? -1 : 1)), h: Math.round(h0 + (last.screenY - y) * (side.bottom ? -1 : 1)) }).catch(() => {}); waiting = false; }, 30); };
    g.onpointerup = () => { g.onpointermove = null; setTimeout(() => api("overlay/moved", {}), 100); };
  };
  return g;
}
function show(p) { page = p; if (shape !== "panel") go("panel"); else drawPanel(); }
function body() { const b = $("#body"); if (!b) return; if (page === "chat") return drawChat(); const f = PAGES[page]; b.replaceChildren(h("div", { class: "page" }, h("p", { class: "empty" }, "Loading"))); Promise.resolve(f()).then(nodes => { if ($("#body") === b) b.replaceChildren(h("div", { class: "page" }, ...[nodes].flat())); }).catch(e => b.replaceChildren(h("p", { class: "err" }, e.message))); }

// ---------- chat ----------
let readied = ["", 0];
function ready(now) { if (!chat || !now && readied[0] === chat && Date.now() - readied[1] < 60000) return; readied = [chat, Date.now()]; api("ready", { chat }).catch(() => {}); }  // so he has started by the time you're done
async function open(id) { chat = id; ready(); stream = null; senate = null; unread = false; bubble = null; page = "chat"; shape === "panel" ? drawPanel() : await go("panel"); }
function newChat() { chat = null; stream = null; senate = null; page = "chat"; drawPanel(); }

async function drawChat() {
  const box = $("#body"), id = chat;
  if (!id) return box.replaceChildren(hello());
  let c;
  try { c = await api("chat/" + id); } catch (e) { chat = null; return box.replaceChildren(hello()); }
  if (chat !== id || $("#body") !== box) return;
  c.busy ? busy.add(id) : busy.delete(id);
  box.replaceChildren(...c.messages.flatMap(m => m.role === "user" ? [userEl(m.blocks)] : m.blocks.map(blockEl)));
  if (stream?.chat === id && stream.text) { stream.el = h("div", { class: "msg md" }, md(stream.text)); box.append(stream.el); }
  for (const a of asks.values()) if (a.chat === id) box.append(askCard(a));
  if (busy.has(id)) working("Working on it");
  refreshStatus(); bottom(true);
}
const money = v => v > 0 && v < .01 ? "under $0.01" : "$" + v.toFixed(2);
const LIMITS = [[1, "$1 a day"], [2, "$2 a day"], [5, "$5 a day"], [10, "$10 a day"], [20, "$20 a day"], [50, "$50 a day"], [0, "No limit"]];
const away = (href, text, main) => h("a", { class: "btn" + (main ? " main" : ""), href, target: "_blank", rel: "noopener noreferrer" }, text);
// He can't think without a key. It goes straight to this computer's safe, and only Anthropic ever gets it.
function keyField(first) {
  const said = h("p", { class: "err", role: "alert", hidden: true });
  const save = async () => { if (go.disabled) return; said.hidden = true; go.disabled = true; go.textContent = "Checking";
    try { st.keys = await api("keys/claude_key", { value: box.value }); box.value = ""; await reload(); drawPanel(); toast("That works. Ask me anything!"); react("love", 3000); }
    catch (e) { said.textContent = e.message; said.hidden = false; said.scrollIntoView({ block: "center" }); face.feel("confused", 3000); }
    go.disabled = false; go.textContent = first ? "Check it and start" : "Save"; };
  const box = h("input", { class: "in", type: "password", autocomplete: "off", spellcheck: false, placeholder: st.keys.claude_key ? "Saved. Paste a new one" : "sk-ant-...", "aria-label": "Your API key", onkeydown: e => e.key === "Enter" && save() });
  const go = h("button", { class: "btn main", onclick: save }, first ? "Check it and start" : "Save");
  return [h("div", { class: "field" }, box, go, st.keys.claude_key && h("button", { class: "btn danger", onclick: async () => { st.keys = await api("keys/claude_key", { value: "" }); await reload(); drawPanel(); } }, "Remove")), said];
}
const awake = () => st.claude || set.model === "grok";
const SAFE = () => [["Big things:", "I ask before I delete, install or buy something, and before I send something you didn't ask for."],
  ["Your screen:", "I look when you ask, or when I need it for a task. Watching all the time is off."],
  ["Mouse, keyboard, microphone:", st.windows ? "Off. You can turn them on in the menu later." : "I can't use them on a Mac."],
  ["Your chats:", "They're saved on this computer. What I need to answer you goes to Anthropic with your key. lwykq gets nothing."],
  st.windows && ["Stop:", "Ctrl+Alt+X stops everything right away."],
  ["Mistakes:", "I can get things wrong, so keep backups of files you care about."]].filter(Boolean);
function setUp() {
  if (st.remote) return h("div", { class: "hello" }, pic(), h("h1", {}, "Almost there"), h("p", {}, `He needs an API key first. Put it in on ${st.name}, not here.`));
  return h("div", { class: "setup" }, pic(), h("h1", {}, "Ave! I'm Maximus."), lead("I think with Claude, and for that I need your own API key from Anthropic. It takes about three minutes."),
    h("details", { class: "safe" }, h("summary", {}, icon("check"), h("span", {}, h("b", {}, "I ask before big things. "), "See my rules.")), h("ul", {}, SAFE().map(([b, t]) => h("li", {}, h("b", {}, b + " "), t))),
      h("div", { class: "row" }, away("https://github.com/lwykq/maximus#read-this-before-you-turn-things-on", "Read all of it"), away("https://github.com/lwykq/maximus#install", "Watch the setup"))),
    h("ol", {}, h("li", {}, h("b", {}, "Make an account and add some credit. "), "$5 is the smallest amount. Claude Max, Ultra and Team plans come with some: claim it on claude.ai under Settings, Billing.", h("div", { class: "row" }, away("https://platform.claude.com/spending/billing", "Open the billing page"))),
      h("li", {}, h("b", {}, "Create a key and copy it. "), "If it asks for a scope, pick a workspace.", h("div", { class: "row" }, away("https://platform.claude.com/keys/api-keys", "Open the keys page"))),
      h("li", {}, h("b", {}, "Paste it here."), keyField(true)),
      h("li", {}, h("b", {}, "Pick what I may spend. "), "I stop for the day when I get there.", h("div", { class: "row" }, select("day_limit", LIMITS, true))),
      h("li", {}, h("b", {}, "Pick how careful I am. "), "You can change all of this later.", h("div", { class: "row" }, select("mode", [["default", "Ask me before almost everything"], ["smart", "Only ask before big things"]]), select("eye", [["ask", "Look at my screen when it helps"], ["off", "Never look at my screen"]])))),
    h("p", { class: "empty" }, `The key is locked away ${st.windows ? "with your Windows login" : "in your Keychain"} and only goes to Anthropic. They bill you for what I do. Set a limit in the Console too, because mine is my own count.`));
}
function hello() {
  if (!awake()) return setUp();
  const ideas = st.remote ? ["What's on my PC screen?", "How is my PC doing?", "Play or pause my music"] : ["What's on my screen?", "Build me a clock widget", "What's slowing my PC down?", "Remind me in 20 minutes to stretch"];
  return h("div", { class: "hello" }, pic(), h("h1", {}, set.name ? `Ave, ${set.name}!` : "Ave! What shall we conquer?"), h("p", {}, "Ask me anything, or tell me to do it."),
    inApp && h("button", { class: "btn main call-him", onclick: callHim }, icon("call"), "Call Maximus"),
    h("div", { class: "chips" }, ideas.map(i => h("button", { class: "chip", onclick: () => send(i) }, i))));
}
const userEl = blocks => h("div", { class: "msg user" }, blocks.map(b => b.type === "image" ? h("img", { src: "/api/image/" + b.name, alt: "Attached picture" }) : b.text));
function blockEl(b) {
  if (b.type === "text") return h("div", { class: "msg md" }, md(b.text));
  if (b.type === "tool") return toolEl(b);
  if (b.type === "error") return h("div", { class: "err" }, b.text);
  if (b.type === "note") return h("p", { class: "note" }, b.text);
  if (b.type === "senate") return senateEl(b.speeches, b.verdict);
  return "";
}

const base = p => String(p || "").split(/[\\/]/).pop();
const TOOLS = {
  Bash: i => ["term", i.description || i.command], PowerShell: i => ["term", i.description || i.command], Read: i => ["file", "Read " + base(i.file_path)], Write: i => ["file", "Wrote " + base(i.file_path)], Edit: i => ["edit", "Edited " + base(i.file_path)],
  Glob: i => ["file", "Looked for " + i.pattern], Grep: i => ["file", "Searched for " + i.pattern], WebSearch: i => ["globe", "Searched the web: " + i.query], WebFetch: i => ["globe", "Read " + i.url], AskUserQuestion: () => ["chat", "Asked you a question"], Skill: i => ["bolt", "Used a skill: " + (i.skill || "")],
  look_at_screen: i => ["eye", i.box ? "Zoomed in on your screen" : "Looked at your screen"], what_just_happened: () => ["eye", "Rewound the last few seconds"], remember: i => ["brain", "Remembered: " + i.fact], forget: () => ["brain", "Forgot something"], add_todo: i => ["check", "Added to-do: " + i.task], finish_todo: () => ["check", "Ticked off a to-do"], list_todos: () => ["check", "Checked your list"],
  remind_me: i => ["clock", "Set a reminder: " + i.about], call_phone: i => ["phone", "Phone call: " + i.message], add_routine: i => ["clock", "New routine: " + i.name], pc_stats: () => ["pc", "Checked this PC"], media_control: i => ["sound", "Media: " + String(i.action).replace("_", " ")], open_thing: i => ["play", "Opened " + i.target], read_clipboard: () => ["file", "Read your clipboard"], write_clipboard: () => ["file", "Copied to your clipboard"],
  style_overlay: () => ["brush", "Changed his look"], add_widget: i => ["grid", "Built a widget: " + i.name], list_widgets: () => ["grid", "Checked your widgets"], undo_widget: i => ["undo", "Undid widget: " + i.name], list_computers: () => ["pc", "Checked your computers"], ask_computer: i => ["pc", `Asked ${i.computer}: ${i.job}`],
  set_up_business: i => ["chart", "Set up your business" + (i.name ? ": " + i.name : "")], business_look: () => ["chart", "Checked your business notes"], save_customer: i => ["chart", "Saved a customer" + (i.name ? ": " + i.name : "")], log_money: i => ["chart", `Noted ${i.amount} ${i.kind}: ${i.what}`], save_draft: i => ["file", "Saved a draft: " + (i.title || "")],
  click: i => ["hand", `Clicked at ${Math.round(i.x)}, ${Math.round(i.y)}`], type_text: i => ["keyb", "Typed: " + i.text], press_keys: i => ["keyb", "Pressed " + i.keys], scroll: () => ["hand", "Scrolled"],
  do_steps: i => ["hand", many(i.steps, "with your mouse")], app_look: i => ["eye", i.window ? "Looked at " + i.window : "Checked which windows are open"], app_do: i => ["hand", many(i.steps, "with his own cursor")],
  web_open: i => ["globe", "Opened " + String(i.url).replace(/^https?:\/\/(www\.)?/, "").slice(0, 70)], always_allow: i => ["check", "Always allowed: " + [i.what, i.where].filter(Boolean).join(" in ")], ask_again: () => ["check", "Checked what is always allowed"], when_to_ask: i => ["check", "Switched to " + (MODES.find(m => m[0] === i.mode) || [, i.mode])[1]], web_look: () => ["globe", "Looked at the page"], web_do: i => ["globe", many(i.steps, "on the page")], side_task: i => ["bolt", "Started on the side: " + i.title], side_tasks: () => ["bolt", "Checked his side tasks"], watch_live: i => ["eye", i.on === false ? "Stopped watching" : "Watching your screen live"], geometry_dash: i => ["play", "Played " + i.level], minecraft: i => ["play", "Minecraft: " + (i.steps || []).map(s => String(s.do).replace(/_/g, " ")).join(", ")],
};
const many = (steps, where) => { const n = (steps || []).length, first = steps?.[0] || {}; return n === 1 ? `${{ click: "Clicked", type: "Typed", press: "Pressed keys", key: "Pressed a key", scroll: "Scrolled", wait: "Waited", pick: "Picked something" }[first.do] || "Did one thing"} ${where}` : `Did ${n} things ${where}`; };
const short = name => name.replace("mcp__maximus__", "");
const describe = (name, input) => (TOOLS[short(name)] || (() => ["bolt", short(name).replace(/^mcp__/, "").replace(/__/g, ": ").replace(/_/g, " ")]))(input || {});

function toolEl(b) {
  const [ic, label] = describe(b.name, b.input), done = b.result != null;
  const inner = b.patch ? h("pre", {}, b.patch.map(l => h("div", { class: l[0] === "+" ? "add" : l[0] === "-" ? "del" : "" }, l))) :
    [(b.input?.command) && h("pre", {}, "> " + b.input.command), h("pre", {}, b.result || (done ? "(no output)" : "Running"))];
  return h("details", { class: "tool" + (done ? b.error ? " bad" : " ok" : ""), "data-id": b.id }, h("summary", {}, icon(ic), h("span", {}, label), done ? icon(b.error ? "close" : "check") : h("i", { class: "spin" })), inner);
}
const SENATORS = [["cato", "Cato", "the sceptic", "confused", "helmet"], ["livia", "Livia", "the strategist", "thinking", "crown"], ["gaius", "Gaius", "the doer", "working", "headset"], ["consul", "The Consul decides", "", "happy", "laurel"]];
function senateEl(speeches, verdict) {
  return h("div", { class: "senate" }, SENATORS.map(([k, name, role, mood, outfit]) => {
    const text = k === "consul" ? verdict : speeches?.[k];
    if (!text && k === "consul") return null;
    const f = new Face(), c = h("canvas"); f.mood = mood; f.outfit = outfit; f.accent = set.accent; f.attach(c);
    return h("article", { class: "senator" + (k === "consul" ? " verdict" : ""), "data-who": k }, h("header", {}, c, h("div", {}, h("b", {}, name), role && h("small", {}, " " + role))), h("div", { class: "md" }, text ? md(text) : h("i", { class: "spin" })));
  }));
}

const near = () => { const b = $("#body"); return b && b.scrollHeight - b.scrollTop - b.clientHeight < 90; };
const bottom = force => { const b = $("#body"); if (b && page === "chat" && (force || near())) b.scrollTop = b.scrollHeight; };
function put(node) { const b = $("#body"); if (!b || page !== "chat") return; const stick = near(); b.querySelector(".hello")?.remove(); const w = b.querySelector(".busy"); w ? w.before(node) : b.append(node); if (stick) bottom(true); }
function working(text) { const b = $("#body"); if (!b || page !== "chat") return; let w = b.querySelector(".busy"); if (!w) { w = h("div", { class: "busy" }, h("i", { class: "spin" }), h("span")); b.append(w); } w.lastChild.textContent = text; b.append(w); bottom(); }

let paint = 0;
function onDelta(text) {
  if (!stream) stream = { chat, text: "", el: null };
  stream.text += text;
  if (paint || page !== "chat" || shape !== "panel") return;
  paint = setTimeout(() => {                                     // at most ~16 redraws a second, however fast words arrive
    paint = 0;
    if (!stream) return;
    const stick = near();
    if (!stream.el?.isConnected) { stream.el = h("div", { class: "msg md" }); put(stream.el); }
    stream.el.replaceChildren(md(stream.text));
    if (stick) bottom(true);
  }, 60);
}

// ---------- cards that need an answer ----------
// "This deletes something. Can I clear out the old screenshots?", and then he listens for a yes or no.
const spokenQuestion = q => { const o = (q.options || []).map(x => x.label); return q.question + (o.length ? " " + (o.length > 1 ? o.slice(0, -1).join(", ") + " or " : "") + o.at(-1) + "?" : ""); };
const MODES = [["all", "Allow all"], ["smart", "He decides"], ["default", "Ask first"], ["acceptEdits", "Auto edit"], ["plan", "Plan only"]];
const setMode = async mode => { if (await save({ mode }) && mode === "all") toast(set.ask_money ? "Allow all is on. He only asks before spending money." : "Allow all is on. He won't ask about anything."); };
const HANDS = ["click", "type_text", "press_keys", "scroll", "do_steps", "app_do", "web_do", "minecraft", "geometry_dash"];
// One step he stops at: "Press “Buy now” in Fruit shop"
const pressing = i => (i.name ? `Press “${i.name}”` : i.do === "type" ? "Type something" : /^(key|press)$/.test(i.do) ? `Press ${i.text || "a key"}` : "Do the next step") + (i.where ? ` in ${String(i.where).slice(0, 60)}` : "");
function spokenAsk(a) {
  if (a.kind === "question") return spokenQuestion(a.questions[0]);
  const i = a.input || {}, name = short(a.tool), file = String(i.file_path || "").split(/[\\/]/).pop(), lower = s => s.charAt(0).toLowerCase() + s.slice(1);
  let host = ""; try { host = new URL(i.url || i.target).hostname.replace(/^www\./, ""); } catch {}
  const what = a.step || i.name && HANDS.includes(name) ? pressing(i).charAt(0).toLowerCase() + pressing(i).slice(1) : HANDS.includes(name) ? "use the mouse and keyboard here" : name === "call_phone" ? "call your phone" : name === "always_allow" ? `stop asking about ${i.label || i.what}` : name === "when_to_ask" ? `switch to ${describe(a.tool, i)[1].replace("Switched to ", "")}` : file ? `${name === "Read" ? "read" : "change"} ${file}` : host || i.target ? `open ${host || i.target}` : i.description ? lower(String(i.description).replace(/[.?!]+$/, "")).slice(0, 140) : "go ahead with this";
  return `${a.reason ? a.reason + ". " : ""}Can I ${what}${a.computer ? ` on ${a.computer}` : ""}?`;
}
const askAloud = (a, words) => speak(words || spokenAsk(a), { then: () => asks.has(a.id) && tellEars({ listen: true, ask: true }) });
async function answerAloud(a, said) {
  outLoud = a.chat; lastTalk = Date.now();
  const r = await attempt(() => api("answer", { id: a.id, said }));
  if (r?.state === "gone") sayToHim(said);
  else if (r?.say) speak(r.say);
  else if (r?.state === "again") askAloud(a, "Sorry, was that a yes or a no?");
  else if (r?.state === "next") askAloud(a, spokenQuestion(r.question));
}
const answer = (a, reply) => { attempt(() => api("answer", { id: a.id, reply })); };
function askCard(a, small) {
  const where = a.computer ? ` on ${a.computer}` : "";
  if (a.kind === "question") {
    const picks = {};
    const other = h("input", { class: "in", placeholder: "Or type your own answer", onkeydown: e => e.key === "Enter" && done.click() });
    const done = h("button", { class: "btn main", onclick: () => { const answers = {}; a.questions.forEach((q, n) => { answers[q.question] = [...(picks[n] || [])].join(", ") || other.value.trim() || "No preference"; }); answer(a, { allow: true, answers, note: Object.values(picks).some(p => p.size) ? "" : other.value.trim() }); } }, "Send");
    return h("div", { class: small ? "" : "ask", "data-ask": a.id }, a.questions.map((q, n) => h("div", { class: "q" }, h("p", {}, q.question), q.options.map(o => h("button", { class: "opt", onclick: e => {
      const s = picks[n] ||= new Set(), b = e.currentTarget;
      if (!q.multiSelect) { s.clear(); b.parentElement.querySelectorAll(".opt").forEach(x => x.classList.remove("on")); }
      s.has(o.label) ? s.delete(o.label) : s.add(o.label); b.classList.toggle("on", s.has(o.label));
      if (a.questions.length === 1 && !q.multiSelect) done.click();
    } }, o.label, o.description && !small && h("small", {}, o.description))))), h("div", { class: "row" }, other, done));
  }
  const i = a.input || {}, name = short(a.tool);
  const hands = HANDS.includes(name), one = a.step || i.name && hands;
  const [title, detail] = one ? [pressing(i), i.do === "type" ? i.text : null] : hands ? [name === "web_do" ? "Let me work in my own browser window for this task" : name === "app_do" ? "Let me use your open windows for this task" : "Let me use your mouse and keyboard for this task", (small ? "" : "First step: " + describe(a.tool, i)[1] + "\n") + (st.remote || /^(app|web)_do$/.test(name) ? "Stop me any time with the stop button." : "Press Esc any time to stop me.")] : {
    Bash: ["Run this command", i.command], PowerShell: ["Run this command", i.command], Write: ["Write this file", `${i.file_path}\n\n${String(i.content || "").slice(0, 1500)}`], Edit: ["Change this file", null], WebFetch: ["Open this web page", i.url], web_open: ["Open this in my own browser window", i.url], Read: ["Read this file", i.file_path],
    always_allow: ["Stop asking about this", i.label], when_to_ask: [describe(a.tool, i)[1].replace("Switched", "Switch"), null], open_thing: ["Open this", i.target], read_clipboard: ["Read your clipboard", null], write_clipboard: ["Replace what's on your clipboard", i.text], click: ["Click the mouse", `${i.button || "left"} click at ${Math.round(i.x)}, ${Math.round(i.y)}`], type_text: ["Type this", i.text], press_keys: ["Press these keys", i.keys], scroll: ["Scroll the page", null],
    add_widget: [`Put a widget on your screen: ${i.name}`, i.needs_internet ? "It can fetch data from the internet." : "It runs in a locked box with no internet and no access to your files."], add_routine: [`Add a routine: ${i.name}`, `${i.time} ${(i.days || []).join(", ") || "every day"}\n${i.prompt}`], call_phone: ["Call your phone (Twilio charges a little)", i.message], ask_computer: [`Send a job to ${i.computer}`, i.job],
  }[name] || [`Use ${describe(a.tool, i)[1]}`, JSON.stringify(i, null, 1).slice(0, 1500)];
  const why = h("input", { class: "in", placeholder: "No, do this instead", onkeydown: e => e.key === "Enter" && answer(a, { allow: false, note: why.value }) });
  return h("div", { class: small ? "" : "ask", "data-ask": a.id }, h("h4", {}, title + where + "?"), a.reason && h("p", { class: "why" }, a.reason + "."), overlay() && set.wake_word && h("p", { class: "why" }, "Click, or say “Maximus, yes” or “Maximus, no”."),
    name === "Edit" ? h("pre", {}, h("div", {}, i.file_path), String(i.old_string || "").split("\n").slice(0, 30).map(l => h("div", { class: "del" }, "- " + l)), String(i.new_string || "").split("\n").slice(0, 30).map(l => h("div", { class: "add" }, "+ " + l))) : detail && h("pre", { style: small ? "max-height:74px" : "" }, detail),
    h("div", { class: "row" }, h("button", { class: "btn main", onclick: () => answer(a, { allow: true }) }, "Allow"), a.always && (a.covers || !small) && h("button", { class: "btn", title: a.covers ? "Never ask again about " + a.covers : "", onclick: () => answer(a, { allow: true, always: true }) }, a.always === "edits" ? "Allow all edits in this chat" : a.covers ? "Always allow" : "Always in this chat"), h("button", { class: "btn", onclick: () => answer(a, { allow: false, note: why.value }) }, "Don't allow"), !small && why), a.covers && h("p", { class: "covers" }, "Always covers " + a.covers + "."));
}

// ---------- composer ----------
const LIVE_MODES = [["coach", "Coach", "Tips out loud while you play, and you can talk to him"], ["copilot", "Helper", "Speaks up when you're stuck"], ["narrator", "Narrator", "Dramatic emperor commentary"], ["guard", "Guard", "Tells you when something happens"]];
const COMMANDS = [["new", "Start a new chat", () => newChat()], ["live", "Watch my screen live", () => show("live")], ["senate", "Let the Senate debate a question", null], ["stop", "Stop everything", () => api("halt", {})]];
function sendButton() { const b = busy.has(chat); return h("button", { id: "send", class: "send", type: "button", title: b && !draft.trim() ? "Stop" : "Send", "aria-label": b && !draft.trim() ? "Stop" : "Send", onclick: () => b && !draft.trim() ? api("stop", { chat }) : send() }, icon(b && !draft.trim() ? "stop" : "up")); }

function composer() {
  const ta = h("textarea", { rows: 1, placeholder: "Message Maximus, or type /", value: draft, "aria-label": "Message", oninput: () => { draft = ta.value; ready(); if (control) typing(!!draft.trim()); fit(); slash(); const b = $("#send"), want = busy.has(chat) && !draft.trim() ? "Stop" : "Send"; if (b.title !== want) b.replaceWith(sendButton()); if (voiceOn) heard(); },
    onkeydown: e => { const m = $(".slash"); if (m && ["ArrowDown", "ArrowUp", "Tab"].includes(e.key)) { e.preventDefault(); const all = [...m.children], n = all.findIndex(x => x.classList.contains("on")); all[n]?.classList.remove("on"); all[(n + (e.key === "ArrowUp" ? -1 : 1) + all.length) % all.length].classList.add("on"); return; }
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); m ? m.querySelector(".on").click() : send(); } if (e.key === "Escape") { if (m) m.remove(); else if (overlay()) go("buddy"); } },
    onpaste: e => { const files = [...e.clipboardData.files].filter(f => f.type.startsWith("image/")); if (files.length) { e.preventDefault(); files.forEach(addImage); } } });
  const fit = () => { ta.style.height = "auto"; ta.style.height = ta.scrollHeight + "px"; };
  setTimeout(fit);
  const file = h("input", { type: "file", accept: "image/*", multiple: true, hidden: true, onchange: () => { [...file.files].forEach(addImage); file.value = ""; } });
  const pick = (key, options, title) => h("select", { title, "aria-label": title, onchange: e => save({ [key]: e.target.value }) }, options.map(([v, l]) => h("option", { value: v, selected: set[key] === v }, l)));
  return h("div", { class: "compose", ondragover: e => e.preventDefault(), ondrop: e => { e.preventDefault(); [...e.dataTransfer.files].filter(f => f.type.startsWith("image/")).forEach(addImage); } },
    h("div", { class: "box" }, h("div", { class: "thumbs", id: "thumbs" }), ta, h("div", { class: "bar" }, file, ib("image", "Add a picture", () => file.click()),
      !st.remote && ib("eye", set.attach_screen ? "He watches your screen all the time" : "Let him watch my screen all the time", () => save({ attach_screen: !set.attach_screen }), set.attach_screen), overlay() && st.windows && ib("mic", "Talk (Windows voice typing)", talk, voiceOn),
      ib("scales", "Ask the Senate to debate this", () => draft.trim() ? senateAsk(draft) : toast("Type a question first, then tap the scales")), h("span", { class: "sp" }),
      !st.remote && h("select", { id: "mode", title: "When he asks you first", "aria-label": "When he asks you first", onchange: e => setMode(e.target.value) }, MODES.map(([v, l]) => h("option", { value: v, selected: set.mode === v }, l))), !st.remote && pick("model", [["haiku", "Haiku"], ["sonnet", "Sonnet"], ["opus", "Opus"], ["fable", "Fable"], ...(st.keys.grok_key ? [["grok", "Grok"]] : [])], "Which model answers"), sendButton())),
    h("div", { class: "meter", id: "meter" }, meter()));
}
function meter() { if (!st.claude) return []; const most = set.day_limit, pct = most ? Math.min(100, today / most * 100) : 0; return [h("div", { title: "What he spent today, by his own count" }, "Today " + money(today) + (most ? ` of $${most}` : ""), most > 0 && h("span", { class: "track" + (pct >= 85 ? " hot" : "") }, h("i", { style: `width:${pct}%` })))]; }

function slash() {
  $(".slash")?.remove();
  const m = draft.match(/^\/([\w-]*)$/);
  if (!m) return;
  const rows = [...COMMANDS.map(([n, d, f]) => [n, d, f || (() => { draft = "/senate "; $("textarea").value = draft; $("textarea").focus(); $(".slash")?.remove(); })]), ...prompts.map(p => [p.name, p.text, () => { draft = ""; send(p.text); }])].filter(r => r[0].startsWith(m[1].toLowerCase()));
  if (rows.length) $(".compose").append(h("div", { class: "slash" }, rows.map(([n, d, f], i) => h("button", { class: i ? "" : "on", onclick: () => { if (n !== "senate") { draft = ""; const t = $("textarea"); if (t) t.value = ""; } $(".slash")?.remove(); f(); } }, h("b", {}, "/" + n), h("span", {}, d)))));
}
function addImage(f) { const r = new FileReader(); r.onload = () => { images.push(r.result); thumbs(); }; r.readAsDataURL(f); }
function thumbs() { $("#thumbs")?.replaceChildren(...images.map((src, i) => h("div", {}, h("img", { src, alt: "Attached" }), h("button", { "aria-label": "Remove picture", onclick: () => { images.splice(i, 1); thumbs(); } }, "×")))); }

let typed = 0;                                                     // tell him to keep his hands still while you write
function typing(on) { if (on && Date.now() - typed < 3000) return; typed = on ? Date.now() : 0; api("typing", { on }).catch(() => {}); }
async function send(text) {
  text = (text ?? draft).trim();
  if (!text && !images.length) return;
  const m = text.match(/^\/([\w-]+)\s*([\s\S]*)$/);
  if (m?.[1] === "senate" && m[2]) return senateAsk(m[2]);
  const saved = m && prompts.find(p => p.name === m[1]);
  if (saved) text = saved.text + (m[2] ? "\n\n" + m[2] : "");
  const pics = images; images = []; draft = "";
  if (page !== "chat") { page = "chat"; drawPanel(); }
  const ta = $("textarea"); if (ta) { ta.value = ""; ta.style.height = "auto"; } thumbs();
  adopting = !chat;
  if (/\b(thank|thanks|thx|love you|good job|ur the best)\b/i.test(text)) react("love", 2500);
  try { const r = await api("send", { chat, text, images: pics }); if (!chat) { chat = r.chat; } } catch (e) { toast(e.message); images = pics; draft = text; if (ta) ta.value = text; thumbs(); }
  adopting = false; if (control) typing(false);
}
async function senateAsk(q) { draft = ""; const ta = $("textarea"); if (ta) ta.value = ""; adopting = !chat; const r = await attempt(() => api("senate", { chat, text: q })); if (r && !chat) chat = r.chat; adopting = false; }
async function save(changes) { const r = await attempt(() => api("settings", changes)); if (r) { set = r; st.settings = r; dress(); if (page === "chat") drawPanelSoft(); } return r; }
function drawPanelSoft() { const c = $(".compose"); if (c) { c.replaceWith(composer()); thumbs(); } refreshStatus(); }

// ---------- talking to him ----------
let hearTimer, talkLimit;
async function talk() {
  if (voiceOn) return hush(true);
  voiceOn = true; shush();
  if (shape !== "panel" || page !== "chat") { page = "chat"; await go("panel"); }
  $("textarea")?.focus(); rest(); drawPanelSoft(); $("textarea")?.focus();
  await attempt(() => api("overlay/dictate", {}));
  $("textarea")?.focus();
  talkLimit = setTimeout(() => hush(true), 25000);
}
function heard() { clearTimeout(hearTimer); clearTimeout(talkLimit); if (draft.trim()) hearTimer = setTimeout(() => { hush(true); outLoud = chat || "new"; send(); }, 2000); }
let outLoud = "", told = "", lastTalk = 0;                                    // the chat that was asked by voice, so it is answered by voice
async function sayToHim(text, also, cut) {
  if (!chat || Date.now() - lastTalk > 20 * 60000 && !busy.has(chat)) { chat = null; if (shape === "panel" && page === "chat") drawPanel(); }
  lastTalk = Date.now(); adopting = !chat; outLoud = chat || "new";
  if (shape !== "panel") say("You said", text, { keep: 5000 });
  const r = await attempt(() => api("send", { chat, text, spoken: true, also, cut }));
  if (r) { chat = r.chat; outLoud = r.chat; } adopting = false;
}
function hush(close) { if (!voiceOn) return; voiceOn = false; clearTimeout(hearTimer); clearTimeout(talkLimit); if (close) api("overlay/dictate", { stop: true }).catch(() => {}); rest(); drawPanelSoft(); }

// ---------- live bar ----------
function drawLive() { const l = $("#live"); if (!l) return; l.replaceChildren(...(live.running ? [h("div", { class: "live" }, h("i"), h("span", {}, `${(LIVE_MODES.find(m => m[0] === live.mode) || [, "Live"])[1]}: ${lastWords || "watching"}`), h("small", {}, live.reaction ? live.reaction.toFixed(1) + " s" : ""), overlay() && h("button", { class: "btn", onclick: () => go("hud") }, "Captions"), h("button", { class: "btn", onclick: () => api("live", { on: false }) }, "Stop"))] : [])); }

// ---------- pages ----------
const lead = t => h("p", { class: "lead" }, t);
const sw = (on, change, label) => h("input", { type: "checkbox", class: "sw", checked: !!on, "aria-label": label, onchange: e => change(e.target.checked) });
const row = (title, small, control) => h("div", { class: "set" }, h("div", { class: "t" }, title, small && h("small", {}, small)), control);
const toggle = (key, title, small, after) => row(title, small, sw(set[key], async v => { await save({ [key]: v }); after?.(); }, title));
const select = (key, options, num) => h("select", { "aria-label": key, onchange: e => save({ [key]: num ? +e.target.value : e.target.value }) }, options.map(([v, l]) => h("option", { value: v, selected: String(set[key]) === String(v) }, l)));
const adder = (placeholder, add, extra) => { const i = h("input", { class: "in", placeholder, onkeydown: e => e.key === "Enter" && go_() }); const go_ = async () => { if (i.value.trim() && await attempt(() => add(i.value.trim()))) body(); }; return h("div", { class: "field" }, i, extra, h("button", { class: "btn main", onclick: go_ }, "Add")); };

const KNOW_ME = "Get to know me. Check what you already remember, then ask me five short, friendly questions with your question tool, one at a time, with easy choices. Skip anything too private. Save what's useful, then tell me in two sentences what you learned.";
const PAGES = {
  menu: () => h("div", { class: "menu" }, MENU.filter(m => !st.remote || REMOTE_MENU.includes(m[0])).map(([id, ic, name, small]) => h("button", { onclick: () => show(id) }, icon(ic), h("span", {}, name, h("small", {}, small)))), st.remote && h("button", { onclick: () => show("screen") }, icon("eye"), h("span", {}, "Screen", h("small", {}, "See your PC now"))), h("button", { onclick: () => show("usage") }, icon("key"), h("span", {}, "Key & costs", h("small", {}, "Your key, limit and spending"))), inApp && h("button", { onclick: () => location.href = "maximus://switch" }, icon("pc"), h("span", {}, "Switch computer", h("small", {}, "Your PC, your Mac")))),

  chats: async () => {
    const list = h("div"), find = h("input", { class: "in", placeholder: "Search every chat", oninput: () => { clearTimeout(find.t); find.t = setTimeout(load, 200); } });
    const load = async () => { const rows = await api("chats?q=" + encodeURIComponent(find.value)); list.replaceChildren(...(rows.length ? rows.map(c => h("div", { class: "item" }, h("button", { class: "t", onclick: () => open(c.id) }, c.title, h("small", {}, ago(c.updated))), ib("pin", c.pinned ? "Unpin" : "Pin", async () => { await api("chat/" + c.id, { pinned: !c.pinned }); load(); }, c.pinned),
      ib("edit", "Rename", e => { const t = e.currentTarget.parentElement.querySelector(".t"), i = h("input", { class: "in", value: c.title, onkeydown: async k => { if (k.key === "Enter") { await api("chat/" + c.id, { title: i.value }); load(); } if (k.key === "Escape") load(); } }); t.replaceWith(i); i.select(); }),
      sure("trash", "Delete chat", async () => { await api("chat/" + c.id, undefined, "DELETE"); if (chat === c.id) chat = null; load(); }))) : [h("p", { class: "empty" }, find.value ? "Nothing matches that." : "No chats yet.")])); };
    await load(); return [h("div", { class: "field" }, find), list];
  },

  live: () => {
    if (st.remote) return lead("Start Live on the computer itself.");
    let mode = live.mode || "coach";
    const goal = h("input", { class: "in", placeholder: "Anything to focus on? (optional)" }), pickers = h("div", { class: "menu" });
    const paintModes = () => { pickers.replaceChildren(...LIVE_MODES.map(([id, n, d]) => h("button", { style: id === mode ? "border-color:var(--accent);background:var(--tint)" : "", onclick: () => { mode = id; paintModes(); } }, h("span", {}, n, h("small", {}, d))))); goal.placeholder = mode === "guard" ? "What should I watch for? e.g. the download finishes" : "Anything to focus on? (optional)"; };
    paintModes();
    const start = async captions => { if (await attempt(() => api("live", { on: true, mode, goal: goal.value }))) { if (mode !== "guard") localStorage.live = mode; if (captions && overlay()) go("hud"); else { page = "chat"; drawPanel(); } } };
    return [lead("He watches your screen and reacts in under a second. Pictures of your screen go to Claude while it runs."), pickers, h("div", { class: "field" }, goal), h("div", { class: "row" }, live.running ? h("button", { class: "btn main", onclick: async () => { await api("live", { on: false }); body(); } }, "Stop watching") : [h("button", { class: "btn main", onclick: () => start(false) }, "Start watching"), overlay() && h("button", { class: "btn", onclick: () => start(true) }, "Start with captions")]),
      row("Stop by itself after", "Live costs money the whole time it runs", select("live_minutes", [[5, "5 minutes"], [10, "10 minutes"], [20, "20 minutes"], [45, "45 minutes"], [120, "2 hours"]], true)), row("Stop coaching after", "Coaching goes on longer, because a game does", select("coach_minutes", [[30, "30 minutes"], [60, "1 hour"], [120, "2 hours"], [240, "4 hours"]], true)), toggle("coach_aloud", "Tips out loud while I play", "Say “Maximus” to talk back to your coach"), row("Speed or smarts", "Haiku is fastest and costs the least", select("live_model", [["haiku", "Haiku"], ["sonnet", "Sonnet"], ["opus", "Opus"]])), toggle("speak", "Say it out loud", "Reads replies and callouts aloud")];
  },

  today: async () => {
    const [todos, rem, routines] = await Promise.all([api("todos"), api("reminders"), api("routines")]);
    const time = h("select", { class: "btn", "aria-label": "When" }, [[5, "in 5 min"], [15, "in 15 min"], [30, "in 30 min"], [60, "in 1 hour"], [180, "in 3 hours"], [1440, "tomorrow"]].map(([v, l]) => h("option", { value: v }, l)));
    const call = st.can_call && h("label", { class: "row" }, h("input", { type: "checkbox" }), "call me");
    const rn = h("input", { class: "in", placeholder: "Name, like Morning briefing" }), rp = h("textarea", { class: "in", placeholder: "What should he do?" }), rt = h("input", { class: "in", type: "time", value: "08:00", style: "flex:0 0 144px" }); const days = new Set();
    return [h("h3", { style: "margin-top:0" }, "To-dos"), adder("Something to do", text => api("todos", { text })), todos.map(t => h("div", { class: "item" + (t.done ? " done" : "") }, h("input", { type: "checkbox", checked: !!t.done, "aria-label": "Done", onchange: async e => { if (e.target.checked) react("happy", 1800); await api("todos/" + t.id, { done: e.target.checked }); } }), h("span", { class: "t" }, t.text), ib("close", "Remove", async () => { await api("todos/" + t.id, undefined, "DELETE"); }))),
      h("h3", {}, "Reminders"), adder("Remind me to", text => api("reminders", { text, in_minutes: +time.value, call: !!call && call.querySelector("input").checked }), [time, call]), rem.map(r => h("div", { class: "item" }, icon(r.call ? "phone" : "clock"), h("span", { class: "t" }, r.text, h("small", {}, at(r.due))), ib("close", "Remove", () => api("reminders/" + r.id, undefined, "DELETE")))),
      h("h3", {}, "Routines"), lead("He runs these by himself. He can search the web and read your working folder, but can't change anything while you're away."), routines.map(r => h("div", { class: "item" }, sw(r.enabled, v => api("routines/" + r.id, { enabled: v }), r.name), h("span", { class: "t" }, r.name, h("small", {}, `${r.at}, ${r.days || "every day"}`)), ib("play", "Run now", async () => { const x = await attempt(() => api("routines/" + r.id, { run: true })); if (x) open(x.chat); }), sure("trash", "Delete routine", () => api("routines/" + r.id, undefined, "DELETE")))),
      h("div", { class: "field" }, rn, rt), rp, h("div", { class: "field" }, ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map(d => h("button", { class: "chip", onclick: e => { days.has(d) ? days.delete(d) : days.add(d); e.currentTarget.classList.toggle("on"); } }, d))), h("button", { class: "btn main", onclick: async () => { if (await attempt(() => api("routines", { name: rn.value, prompt: rp.value, at: rt.value, days: [...days] }))) body(); } }, "Add routine")];
  },

  widgets: async () => {
    const rows = await api("widgets"), act = (w, a, b) => attempt(() => api(`widgets/${w.slug}/${a}`, b || {}));
    const want = h("textarea", { class: "in", placeholder: "Describe it: a small clock, a crosshair, a game timer, a water reminder" });
    return [lead("Tell him what you wish was on your screen and he'll build it. Hover a widget to move or hide it."), want, h("div", { class: "field" }, h("button", { class: "btn main", onclick: () => { if (want.value.trim()) { chat = null; send("Build me a floating widget: " + want.value.trim()); } } }, "Build it")),
      rows.length ? rows.map(w => h("div", { class: "item" }, sw(w.enabled, v => act(w, v ? "show" : "hide"), w.name), h("span", { class: "t" }, w.name, h("small", {}, `Version ${w.version}${w.internet ? ", uses the internet" : ""}${w.click_through ? ", clicks pass through" : ""}`)), ib("hand", w.click_through ? "Make it clickable" : "Let clicks pass through", () => act(w, "ghost", { on: !w.click_through }), w.click_through), w.version > 1 && ib("undo", "Undo the last change", () => act(w, "undo")), sure("trash", "Delete widget", () => act(w, "remove")))) : h("p", { class: "empty" }, "No widgets yet.")];
  },

  business: async () => {
    const b = await api("business"), put = async (what, data) => { const r = await attempt(() => api("business/" + what, data)); if (r) body(); }, drop = (what, x) => sure("trash", "Delete", () => api(`business/${what}/${x.id}`, undefined, "DELETE"));
    const cash = n => (n < 0 ? "-" : "") + Math.abs(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const ask = (label, text, main) => h("button", { class: "btn" + (main ? " main" : ""), onclick: () => { chat = null; send(text); } }, label);
    if (!b.on) {
      const idea = h("textarea", { class: "in", placeholder: "Like: I sell stickers online. Or: help me find a business I'd be good at" });
      return [lead("Maximus can help you start or run a business: plan it, keep track of customers and money, and write your emails and posts. He never sends or spends anything by himself."), idea, h("div", { class: "field" }, h("button", { class: "btn main", onclick: () => { chat = null; send("I want you to help me run a business. " + (idea.value.trim() || "I don't have an idea yet, so help me find one.") + " Ask me what you need to know, one question at a time, set it up, and save a simple first plan as a draft."); } }, "Get started"))];
    }
    const name = h("input", { class: "in", placeholder: "Customer name" }), contact = h("input", { class: "in", placeholder: "Email or phone" });
    const amount = h("input", { class: "in", type: "number", min: 0, step: .01, placeholder: "0.00", style: "flex:0 0 84px" }), what = h("input", { class: "in", placeholder: "What for" });
    return [h("h3", { style: "margin-top:0" }, b.name || "Your business"), b.about && lead(b.about),
      h("div", { class: "cash" }, [["In", b.totals.month.in], ["Out", b.totals.month.out], ["Left", b.totals.month.left]].map(([t, n]) => h("div", {}, h("small", {}, t + " this month"), h("b", { class: t === "Left" && n < 0 ? "bad" : "" }, cash(n))))),
      h("div", { class: "field" }, ask("What should I do today?", "Look at my business notes and tell me the three most useful things to do today. Offer to start on the first one.", true), ask("Find customers", "Look at my business notes and give me five realistic ways to find my next customers. Save a first message I could send as a draft.")),
      h("h3", {}, "Drafts to check"), b.drafts.length ? b.drafts.map(d => h("details", { class: "tool" }, h("summary", {}, icon("file"), h("span", {}, d.title + (d.person ? `, to ${d.person}` : ""))), h("pre", {}, d.text), h("div", { class: "row", style: "padding:0 0 10px" }, h("button", { class: "btn", onclick: () => attempt(() => navigator.clipboard.writeText(d.text), "Copied") }, "Copy"), drop("drafts", d)))) : h("p", { class: "empty" }, "Ask him to write an email, a post or an invoice and it waits here for you to send."),
      h("h3", {}, "Customers"), h("div", { class: "field" }, name, contact, h("button", { class: "btn main", onclick: () => put("customers", { name: name.value, contact: contact.value }) }, "Add")),
      b.customers.map(c => h("div", { class: "item" }, h("span", { class: "t" }, c.name, h("small", {}, [c.contact, c.note].filter(Boolean).join(". "))), h("select", { class: "mini", "aria-label": "Stage", onchange: e => put("customers", { id: c.id, stage: e.target.value }) }, [["lead", "Lead"], ["talking", "Talking"], ["customer", "Customer"], ["past", "Past"]].map(([v, l]) => h("option", { value: v, selected: c.stage === v }, l))), drop("customers", c))),
      h("h3", {}, "Money notes"), h("div", { class: "field" }, amount, what, ["in", "out"].map(kind => h("button", { class: "btn", onclick: () => put("money", { kind, amount: amount.value, what: what.value }) }, kind === "in" ? "In" : "Out"))),
      b.money.slice(0, 60).map(m => h("div", { class: "item" }, h("span", { class: "t" }, m.what, h("small", {}, new Date(m.day + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }))), h("b", { class: m.kind === "in" ? "good" : "" }, (m.kind === "in" ? "+" : "-") + cash(m.cents / 100)), drop("money", m))),
      !st.remote && h("div", { class: "field", style: "margin-top:18px" }, h("button", { class: "btn", onclick: async () => { await save({ business: false }); body(); } }, "Turn the business side off")), h("p", { class: "empty" }, "These are your own notes, not proper accounts. Check tax questions with an accountant.")];
  },

  memory: async () => { const rows = await api("memories"); return [lead("He picks these up as you talk and uses them in every new chat. You can add or delete any of them."), h("div", { class: "field" }, h("button", { class: "btn main", onclick: () => { chat = null; send(KNOW_ME); } }, rows.length ? "Let him ask more about you" : "Let him get to know you")), adder("Something he should know", text => api("memories", { text })), rows.length ? rows.map(m => h("div", { class: "item" }, h("span", { class: "t" }, m.text), sure("trash", "Forget this", () => api("memories/" + m.id, undefined, "DELETE")))) : h("p", { class: "empty" }, "Nothing yet.")]; },

  prompts: async () => {
    prompts = await api("prompts");
    const n = h("input", { class: "in", placeholder: "name", style: "flex:0 0 110px" }), t = h("input", { class: "in", placeholder: "What it should ask" });
    return [st.hotkeys.length && [h("h3", { style: "margin-top:0" }, "Hotkeys, from any app"), st.hotkeys.map(([k, w]) => row(w, st.failed_hotkeys.includes(k) ? "Another program is using this one" : "", h("kbd", {}, k)))], h("h3", {}, "Saved prompts"), lead("Type / in the message box to use them."), prompts.map(p => h("div", { class: "item" }, h("span", { class: "t" }, "/" + p.name, h("small", {}, p.text)), sure("trash", "Delete", async () => { await api("prompts/" + p.id, undefined, "DELETE"); }))), !st.remote && h("div", { class: "field" }, n, t, h("button", { class: "btn main", onclick: async () => { if (await attempt(() => api("prompts", { name: n.value, text: t.value }))) body(); } }, "Save"))];
  },

  pc: async () => {
    const box = h("div"), top = h("div");
    const bar = (name, pct, text) => h("div", { class: "stat" }, h("b", {}, name), h("span", { class: "track" + (pct >= 88 ? " hot" : "") }, h("i", { style: `width:${pct}%` })), h("span", {}, text));
    const tick = async () => { if (!box.isConnected && box.started) return; box.started = true; if (!document.hidden) { const s = await api("stats"); box.replaceChildren(bar("Processor", s.cpu, Math.round(s.cpu) + "%"), bar("Memory", s.ram.percent, `${s.ram.used_gb} of ${s.ram.total_gb} GB`), s.gpu ? bar("Graphics", s.gpu.percent, `${Math.round(s.gpu.percent)}%, ${Math.round(s.gpu.temp_c)}°C`) : "", bar("Disk", s.disk.percent, `${s.disk.free_gb} GB free`)); top.replaceChildren(...s.top.map(p => h("div", { class: "item" }, h("span", { class: "t" }, p.name.replace(/\.exe$/i, ""), p.count > 1 && h("small", {}, `${p.count} running`)), h("span", { style: "color:var(--soft)" }, p.mb > 1024 ? (p.mb / 1024).toFixed(1) + " GB" : p.mb + " MB")))); } setTimeout(tick, 2500); };
    await tick(); return [box, h("h3", {}, "Using the most memory"), top, h("div", { class: "field" }, h("button", { class: "btn main", onclick: () => { chat = null; send("Check my PC stats and tell me what's slowing it down and what's safe to close."); } }, "Ask Maximus to check it"))];
  },

  screen: () => { setTimeout(function again() { const i = $(".shot"); if (!i) return; if (!document.hidden && i.complete) i.src = "/api/screen.jpg?" + Date.now(); setTimeout(again, 2000); }, 2000); const img = h("img", { class: "shot", alt: "Your PC screen", src: "/api/screen.jpg?" + Date.now() }); return [h("div", { class: "field" }, h("button", { class: "btn main", onclick: () => img.src = "/api/screen.jpg?" + Date.now() }, "Refresh")), img]; },

  calls: async () => {                                               // only in the iPhone app, which handles maximus:// links
    st.app_line = (await api("state")).app_line;
    return [lead("He can ring this iPhone like a normal call, for free. You talk, he answers. It works on your Wi-Fi, or anywhere with Tailscale."),
      row("Let him ring me", st.app_line ? "Ready" : "Off, or still connecting", sw(st.app_line, v => { location.href = "maximus://calls-" + (v ? "on" : "off"); setTimeout(body, 2500); }, "Let him ring me")),
      h("div", { class: "field" }, h("button", { class: "btn main", onclick: callHim }, "Call Maximus")),
      h("p", { class: "empty" }, "Leave the app open in the background. If you swipe it away, he can't ring until you open it again. Staying ready uses some battery. When he needs an OK, press 1 or 2 on the call's keypad.")];
  },

  devices: async () => {
    const d = await api("devices"), pairBox = h("div"), addr = h("input", { class: "in", placeholder: "Address, like 192.168.1.20" }), code = h("input", { class: "in", placeholder: "Code", style: "flex:0 0 110px" });
    return [row("Let my phone and other computers connect", "Only devices you pair, on your own network. Traffic isn't encrypted, so skip it on public Wi-Fi.", sw(d.on, async v => { await save({ lan: v }); body(); }, "Allow devices")),
      d.on && [h("h3", {}, "Pair a phone"), lead(`On your phone, open ${d.address} in Safari, tap Share, then Add to Home Screen. Open it from there and type the code.`), pairBox, h("button", { class: "btn main", onclick: async e => { const c = await attempt(() => api("devices/code", {})); if (c) { pairBox.replaceChildren(h("div", { class: "codebig" }, c.code), h("p", { class: "empty", style: "text-align:center" }, "Works once, for 3 minutes")); e.target.textContent = "New code"; } } }, "Show a code"),
        h("h3", {}, "Link another computer"), lead("Run Maximus there too, turn this on, and tap Show a code. Then type what it shows here."), h("div", { class: "field" }, addr, code, h("button", { class: "btn main", onclick: async () => { const r = await attempt(() => api("devices/link", { address: addr.value, code: code.value })); if (r) { toast(`${r.name} is linked. Try “on ${r.name}, open Spotify”.`); body(); } } }, "Link"))],
      d.devices.length > 0 && [h("h3", {}, "Paired"), d.devices.map(x => { const pc = d.computers.find(c => c.name === x.name); return h("div", { class: "item" }, icon(x.kind === "computer" ? "pc" : "phone"), h("span", { class: "t" }, x.name, h("small", {}, pc ? pc.online ? "Online" : "Offline" : "Last seen " + ago(x.seen))), sure("trash", "Remove access", async () => { await api("devices/" + x.id, undefined, "DELETE"); })); })]];
  },

  style: () => {
    const colours = ["#3E6C96", "#2F3E55", "#2E8C8C", "#5E9A5B", "#7D74C9", "#C25B7C", "#E0A03B"], custom = h("input", { type: "color", value: set.accent, "aria-label": "Any colour", onchange: async e => { await save({ accent: e.target.value }); body(); } });
    const range = (key, min, max, step, unit) => { const out = h("small", {}, set[key] + unit); return h("div", { class: "row" }, out, h("input", { type: "range", min, max, step, value: set[key], "aria-label": key, oninput: e => out.textContent = e.target.value + unit, onchange: e => save({ [key]: +e.target.value }) })); };
    return [h("h3", { style: "margin-top:0" }, "Colour"), h("div", { class: "swatches" }, colours.map(c => h("button", { class: set.accent.toLowerCase() === c.toLowerCase() ? "on" : "", style: "background:" + c, "aria-label": c, onclick: async () => { await save({ accent: c }); body(); } })), h("label", { style: "background:conic-gradient(#d95757,#d9c357,#57d96b,#57b8d9,#8a57d9,#d957a5,#d95757)", title: "Any colour" }, custom)),
      h("h3", {}, "Outfit"), h("div", { class: "outfits" }, Object.entries(OUTFITS).map(([id, n]) => { const f = new Face(), c = h("canvas"); f.outfit = id; f.accent = set.accent; f.attach(c); return h("button", { class: set.face === id ? "on" : "", onclick: async () => { await save({ face: id }); react("happy", 1800); body(); } }, c, n); })),
      h("h3", {}, "Overlay"), row("Theme", "", select("theme", [["auto", "Match my PC"], ["light", "Light"], ["dark", "Dark"]])), row("Text size", "", range("text_size", 12, 20, 1, " px")), overlay() && [row("See-through", "He turns solid when you point at him", range("opacity", 30, 100, 5, "%")), row("Corner", "Or drag him anywhere", select("corner", [["bottom-right", "Bottom right"], ["bottom-left", "Bottom left"], ["top-right", "Top right"], ["top-left", "Top left"]])), toggle("hide_from_capture", "Hide from recordings", "Streams, recordings and screenshots won't show him")], row("Falls asleep after", "When you haven't talked to him for a while", select("sleep_after", [[1, "1 minute"], [3, "3 minutes"], [10, "10 minutes"], [30, "30 minutes"], [0, "Never"]], true)), toggle("sound", "Sounds", "A soft chime for reminders and questions")];
  },

  voice: () => {
    const e = st.ears || {}, meterBar = h("i", { style: "width:0" }), heardNote = h("small", {}, "Say “Maximus” and watch him wake up."), using = x => x.mic ? "Using your main microphone, " + x.mic + "." : "", micName = h("small", {}, using(e));
    const watch = async () => { if (!meterBar.isConnected && watch.on) return; watch.on = true; const x = await api("ears").catch(() => null); if (x) { meterBar.style.width = Math.min(100, x.level) + "%"; if (x.woke_at) heardNote.textContent = "Last heard his name " + ago(x.woke_at) + "."; micName.textContent = using(x); } setTimeout(watch, 250); };
    if (overlay() && set.wake_word && !e.error) setTimeout(watch, 100);
    const files = h("div"), mb = n => (n / 1e6).toFixed(0) + " MB";
    const fetching = async start => {                                // his voice and hearing are too big to come with the app
      const m = await api("models", start ? {} : undefined).catch(() => null); if (!m || files.was && !files.isConnected) return;
      if (files.was && !m.busy && !m.missing) { await reload(); return body(); }
      files.was = m.busy; if (m.busy) setTimeout(fetching, 1000);
      files.replaceChildren(...(m.busy ? [row("Getting his voice and hearing", `${mb(m.done)} so far. You can go on using him.`)] : m.missing ? [row("His voice and hearing", `Lets him listen for his name and talk with his own voice, all on this PC. Free, ${mb(m.missing)} to download once: Kokoro and NVIDIA Parakeet.`, h("button", { class: "btn main", onclick: () => fetching(true) }, "Get them")), m.error && h("p", { class: "err" }, m.error)].filter(Boolean) : []));
    };
    if (st.windows && !st.remote) fetching();
    return [files, overlay() && e.available && [toggle("wake_word", "Listen for his name", "Say “Maximus”, then talk. The microphone stays on, but the sound never leaves this PC, and anything before his name is thrown away. Say “stop listening” and he waits for his name again.", () => setTimeout(async () => { st.ears = await api("ears"); body(); }, 1200)), set.wake_word && (e.error ? h("p", { class: "err" }, e.error) : h("div", { class: "stat" }, h("b", {}, "Microphone"), h("span", { class: "track" }, meterBar), h("span"))), set.wake_word && !e.error && h("p", { class: "empty", style: "text-align:left;padding:0 0 8px" }, micName, h("br"), heardNote)],
      toggle("speak_back", "Answer out loud when I talk to him", "Typing still gets a quiet answer"), toggle("speak", "Read replies aloud", "Every reply, plus Live callouts and reminders"),
      h("div", { class: "field", style: "margin-top:14px" }, h("button", { class: "btn main", onclick: () => speak("Ave! I am Maximus, at your service.") }, "Hear him")), !st.voice_ready && !st.remote && h("p", { class: "empty" }, "His own voice isn't installed on this computer, so he borrows one that is.")];
  },

  backup: () => {
    const key = (name, title, small) => { const i = h("input", { class: "in", type: "password", autocomplete: "off", placeholder: st.keys[name] ? "Saved. Paste a new one" : "Paste it here" }); return h("div", {}, h("h3", {}, title), small && lead(small), h("div", { class: "field" }, i, h("button", { class: "btn main", onclick: async () => { const r = await attempt(() => api("keys/" + name, { value: i.value }), "Saved"); if (r) { st.keys = r; await reload(); body(); } } }, "Save"), st.keys[name] && h("button", { class: "btn danger", onclick: async () => { st.keys = await api("keys/" + name, { value: "" }); await reload(); body(); } }, "Remove"))); };
    const num = (k, title, ph) => { const i = h("input", { class: "in", value: set[k], placeholder: ph, onchange: async () => { if (await save({ [k]: i.value })) { await reload(); body(); } } }); return h("div", {}, h("h3", {}, title), h("div", { class: "field" }, i)); };
    return [lead("Keys are encrypted on this computer and never shown again."), key("grok_key", "Grok, for when Claude can't answer", "Get a key at console.x.ai. xAI bills it separately. Grok can chat and see your screen, but can't use your computer."), toggle("grok_auto", "Switch to Grok by itself", "When Claude isn't reachable or your limit for today is used up"), num("grok_model", "Grok model", "grok-4.7"),
      (st.iphone_app !== false || st.app_line) && [h("h2", { style: "margin-top:28px" }, "Free calls to your iPhone"), lead("He rings the Maximus app on your iPhone and you talk like on a normal call. In the app, open Calls and switch on “Let him ring me”."), row(st.app_line ? "Your iPhone is ready" : "No iPhone connected", st.app_line ? "" : "The app comes with Maximus for Mac, and you install it from your Mac", h("button", { class: "btn main", disabled: !st.app_line, onclick: () => attempt(() => api("ring-test", {}), "Ringing now") }, "Test call"))],
      h("h2", { style: "margin-top:28px" }, "Calls to your real number"), lead("He rings your phone and speaks. Needs your own Twilio account, which charges per call. He can only ever call the number below."), key("twilio_sid", "Twilio Account SID"), key("twilio_token", "Twilio Auth Token"), num("twilio_from", "Your Twilio number", "+15551234567"), num("phone_number", "Your own phone", "+15557654321"), h("button", { class: "btn main", disabled: !st.phone_ready, onclick: () => attempt(() => api("call-test", {}), "Ringing now") }, "Test call"),
      toggle("calls_free", "Call me without asking first", "So “call me when it's done” works while you're away. At most 10 calls a day."),
      h("h2", { style: "margin-top:28px" }, "Call him"), lead("Ring your Twilio number and talk to him. He only picks up for your phone, then asks for your PIN. This computer has to be on. Twilio turns what you say into text."), key("phone_pin", "Your PIN, 6 to 10 digits"),
      row("Let me call Maximus", st.calls.on ? st.calls.error || (st.calls.ready ? "Ready. Call " + set.twilio_from : "Connecting") : "Points your Twilio number at this computer while it's on, through a free Cloudflare connection", sw(set.calls_in, async v => { await save({ calls_in: v }); await reload(); body(); }, "Let me call Maximus")),
      !st.calls.connector && [lead("One thing to install first. Paste this into a terminal, then switch it on:"), h("pre", { class: "cmd" }, st.windows ? "winget install --id Cloudflare.cloudflared" : "brew install cloudflared")]];
  },

  settings: async () => {
    const allowed = await api("allowed"), auto = overlay() && st.windows ? await api("overlay/autostart", {}) : null, folder = h("small", {}, set.workspace), name = h("input", { class: "in", value: set.name, placeholder: "Your name", style: "max-width:170px", onchange: () => save({ name: name.value.trim() }) });
    return [row("What should he call you?", "", name), row("The Eye", "Closed means he never gets a picture of your screen. With Hands on he can still read the words in a window, but he can't play games.", select("eye", [["ask", "Look when useful"], ["off", "Closed"]])), toggle("attach_screen", "Always watch my screen", "He sees it like a film, the whole time. Claude only gets the last seconds when you talk to him, which costs a bit more."),  st.monitors > 1 && row("Which screen", "All of them: he sees and uses every screen, and starts with the one you're on", select("monitor", [[-1, "All of them"], ...Array.from({ length: st.monitors }, (_, i) => [i, `Screen ${i + 1} first`])], true)),
      st.windows && toggle("hands", "Hands", "Lets him use your mouse and keyboard, also when you message him from your phone. Esc stops him. Never in online games."), row("How hard he thinks", "Higher is smarter, slower and costs more", select("effort", [["low", "Quick"], ["medium", "Normal"], ["high", "Deep"], ["xhigh", "Deeper"], ["max", "Maximum"]])),
      h("div", { class: "set" }, h("div", { class: "t" }, "Working folder", folder), h("button", { class: "btn", onclick: async () => { const r = overlay() ? await api("overlay/folder", {}) : { folder: prompt("Folder path", set.workspace) }; if (r.folder && await save({ workspace: r.folder })) folder.textContent = r.folder; } }, "Change")),
      auto && row("Icon on your desktop", "", h("button", { class: "btn", onclick: () => attempt(() => api("overlay/shortcut", {}), "It's on your desktop") }, "Make one")), auto && row("Start with Windows", "", sw(auto.on, v => api("overlay/autostart", { on: v }), "Start with Windows")),
      h("h3", {}, "When he asks you first"), h("div", { class: "modes" }, [["all", "Allow all", "He just does it and only asks before spending money. Quickest, but nothing stops a mistake or a trick on a web page. Esc still stops him."], ["smart", "He decides", "Small things just happen. He asks before big ones: spending, deleting, installing, accounts, passwords, how your PC works, or sending something you didn't ask for."], ["default", "Ask first", "He asks before almost everything he does."]].map(([id, title, small]) => h("button", { class: "opt" + (set.mode === id ? " on" : ""), "aria-pressed": String(set.mode === id), onclick: async () => { await setMode(id); body(); } }, title, h("small", {}, small)))),
      set.mode === "all" && toggle("ask_money", "Still ask before spending money", "He shows a card before he presses anything that buys or pays"),
      h("h3", {}, "Always allowed"), lead("Tap Always allow on a card, or tell him: “always allow python”. Remove one and he asks about it again."), allowed.length ? allowed.map(r => h("div", { class: "item" }, icon("check"), h("span", { class: "t" }, r.label.charAt(0).toUpperCase() + r.label.slice(1)), ib("close", "Ask about this again", () => api("allowed/" + r.id, undefined, "DELETE")))) : h("p", { class: "empty" }, "Nothing yet."),
      h("div", { class: "row", style: "margin-top:18px" }, overlay() && h("button", { class: "btn", onclick: () => api("overlay/hide", {}) }, "Hide (Ctrl+Alt+C brings him back)"), overlay() && h("button", { class: "btn danger", onclick: () => api("overlay/quit", {}) }, "Quit")), h("p", { class: "empty" }, `Version ${st.version}. Powered by Claude, but not made by Anthropic.`)];
  },

  usage: async () => {
    const rows = await api("usage"), days = {}, kinds = {}, month = new Date().toLocaleDateString("sv").slice(0, 7); let total = 0;
    for (const r of rows) { const d = days[r.day] ||= { turns: 0, cost: 0 }; d.turns += r.turns; d.cost += r.cost || 0; if (r.day.startsWith(month)) { total += r.cost || 0; kinds[r.kind] = (kinds[r.kind] || 0) + (r.cost || 0); } }
    const list = Object.entries(days).slice(0, 21), most = Math.max(.01, ...list.map(d => d[1].cost)), NAMES = { chat: "Chats", live: "Live and coaching", senate: "The Senate", routine: "Routines", check: "Quick checks" };
    return [!st.remote && [h("h3", { style: "margin-top:0" }, "Your API key"), lead("He uses your own key from Anthropic, and they bill you for what he does. It's encrypted on this computer and never shown again."), keyField(), h("div", { class: "row" }, away("https://platform.claude.com/keys/api-keys", "Get a key"), away("https://platform.claude.com/spending/billing", "Add credit")),
        h("h3", {}, "Limit"), row("Stop after", "He stops in the middle of a job if he has to. It counts from midnight.", select("day_limit", LIMITS, true)), lead("This is his own count and can be a little off. What Anthropic really charges is in the Claude Console, and you can set a limit there too.")],
      h("h3", {}, "Spent"), h("div", { class: "stat" }, h("b", {}, "Today"), h("span"), h("span", {}, money(today))), h("div", { class: "stat" }, h("b", {}, "This month"), h("span"), h("span", {}, money(total))),
      Object.entries(kinds).filter(k => k[1] > 0).sort((a, b) => b[1] - a[1]).map(([k, v]) => h("div", { class: "stat" }, h("span", {}, NAMES[k] || k), h("span", { class: "track" }, h("i", { style: `width:${v / total * 100}%` })), h("span", {}, money(v)))),
      list.length > 0 && [h("h3", {}, "Day by day"), list.map(([d, v]) => h("div", { class: "stat" }, h("b", {}, new Date(d + "T12:00").toLocaleDateString(undefined, { day: "numeric", month: "short" })), h("span", { class: "track" }, h("i", { style: `width:${v.cost / most * 100}%` })), h("span", {}, `${money(v.cost)} for ${v.turns} ${v.turns === 1 ? "reply" : "replies"}`)))],
      h("p", { class: "empty" }, "Haiku costs the least, then Sonnet, then Opus and Fable. Live and always watching your screen add up the fastest.")]; },
};
// First tap asks, second tap does it.
function sure(ic, title, fn) { const b = ib(ic, title, async () => { if (b.dataset.sure) { await attempt(fn); return; } b.dataset.sure = 1; b.style.color = "var(--bad)"; b.title = "Tap again to confirm"; setTimeout(() => { delete b.dataset.sure; b.style.color = ""; b.title = title; }, 2500); }); return b; }

// ---------- live updates ----------
const WATCH = { todos: ["today"], reminders: ["today"], routines: ["today"], memories: ["memory"], widgets: ["widgets"], chats: [], devices: ["devices"], prompts: ["prompts"], calls: ["backup"], business: ["business"], allowed: ["settings"] };
const on = {
  user(e) { if (adopting && !chat) chat = e.chat; if (e.chat === chat) { put(userEl(e.blocks)); bottom(true); } },
  turn_start(e) { busy.add(e.chat); rest(); if (e.chat === chat) { stream = null; working("Thinking"); } refreshStatus(); },
  thinking(e) { react("working", 60000); if (e.chat === chat) working("Thinking"); },
  preparing(e) { react(/look_at|what_just/.test(e.tool) ? "watching" : "working", 60000); if (e.chat === chat) working("Getting ready"); },
  delta(e) { if (face.mood !== "talking") react("talking", 60000); if (e.chat === chat) { if (stream && stream.chat !== chat) stream = null; onDelta(e.text); } },
  text(e) { replies[e.chat] = e.text; if (e.aloud && set.speak_back && overlay()) { told = plain(e.text); speak(e.text); } if (e.chat !== chat) return; clearTimeout(paint); paint = 0; const el = h("div", { class: "msg md" }, md(e.text)); if (stream?.el?.isConnected) stream.el.replaceWith(el); else put(el); stream = null; bottom(); },
  aside(e) {                                                  // he answers in between, and keeps working
    react("talking", 2600);
    if (e.chat === chat) { const el = h("div", { class: "msg md" }, md(e.text)); stream?.el?.isConnected ? stream.el.before(el) : put(el); bottom(); }
    if (e.aloud && set.speak_back && overlay()) speak(e.text, { then: () => tellEars({ listen: true, soft: !/\?\s*$/.test(plain(e.text)) }) });
    if (shape === "hud") hudSay(plain(e.text)); else if (shape !== "panel") say("", plain(e.text), { keep: 8000, chat: e.chat });
  },
  tool(e) { if (e.chat === chat) { put(toolEl(e.block)); working("Working on it"); } },
  tool_result(e) { if (e.chat === chat) root.querySelector(`[data-id="${CSS.escape(e.block.id)}"]`)?.replaceWith(toolEl(e.block)); },
  note(e) { if (e.chat === chat) put(h("p", { class: "note" }, e.text)); },
  remote(e) { if (e.chat === chat) put(h("p", { class: "note" }, `${e.computer}: ${plain(e.text)}`)); },
  senate_open(e) { if (e.chat === chat) { senate = {}; const n = senateEl({}, ""); n.id = "senate"; put(n); working("The Senate is debating"); } },
  senate(e) { if (e.chat !== chat || !senate) return; senate[e.who] = e.text; const box = $("#senate"); if (!box) return; const c = box.querySelector(`[data-who="${e.who}"] .md`), stick = near(); if (c) c.replaceChildren(md(e.text)); else box.append(...[...senateEl({}, e.text).children].filter(x => x.dataset.who === "consul")); if (stick) bottom(true); },
  turn_end(e) {
    const reply = plain(replies[e.chat] || ""); delete replies[e.chat];
    busy.delete(e.chat); clearTimeout(paint); paint = 0;
    react(e.error ? "sad" : "happy", e.error ? 4000 : 2600); refreshStatus();
    if (e.chat === chat) { if (stream?.text && stream.el && !e.senate) stream = null; $(".busy")?.remove(); $("#senate")?.removeAttribute("id"); if (e.error) put(h("div", { class: "err" }, e.error)); else if (e.stopped) put(h("p", { class: "note" }, "Stopped.")); senate = null; }
    const spoken = outLoud && (outLoud === e.chat || outLoud === "new" && e.chat === chat);
    if (spoken) { outLoud = ""; lastTalk = Date.now(); }
    if (spoken && reply && reply === told) told = "";
    else if (spoken && set.speak_back) speak(e.error || reply || "Done.", { then: () => tellEars({ listen: true, soft: !/\?\s*$/.test(reply) }) });
    else if (set.speak && !e.error && reply && e.chat === chat) speak(reply);
    if (shape !== "panel" && shape !== "hud") { unread = true; e.error ? say("That didn't work", e.error, { chat: e.chat }) : say("Done", reply.length > 170 ? reply.slice(0, 170) + "…" : reply || "All finished.", { chat: e.chat }); }
  },
  ask(e) { asks.set(e.ask.id, e.ask); chime(true); if (outLoud && (outLoud === e.ask.chat || outLoud === "new") && set.speak_back) askAloud(e.ask); rest(); refreshStatus(); if (shape === "panel" && page === "chat" && (e.ask.chat === chat)) { put(askCard(e.ask)); bottom(true); } else if (shape === "panel") toast("I need your OK in another chat", () => open(e.ask.chat)); else if (shape === "hud") hudSay("I need your OK. Press Ctrl+Alt+H, then click me."); else say("", "", { ask: e.ask }); },
  ask_done(e) { asks.delete(e.id); root.querySelectorAll(`[data-ask="${e.id}"]`).forEach(n => n.remove()); rest(); refreshStatus(); if (bubble?.ask?.id === e.id) quiet(); },
  ears(e) {
    if (!overlay()) return;
    if (e.state === "status") return void api("ears").then(x => { st.ears = x; if (x.error) say("I can't hear you", x.error, { keep: 15000 }); if (page === "voice") body(); });
    if (e.state === "hush") { const answering = saying && !saying.tip; shush(); const c = control || (busy.has(outLoud) ? outLoud : busy.has(chat) ? chat : ""); if (c) api("stop", { chat: c }); else if (live.running && live.mode === "coach" && !answering) api("live", { on: false }).then(() => say("Coaching stopped", "Say “Maximus, coach me” when you want me back.")); outLoud = ""; return rest(); }
    const was = hearing || muted; hearing = e.state === "woke" || e.state === "unclear"; if (e.state === "woke") muted = false; if (e.state === "away") muted = true;
    if (e.state === "woke") { ready(true); shush(); if (st.voice_ready && set.speak_back) sound("").catch(() => {}); wake(); if (e.more && !e.soft) { chime(true); say("I'm listening", "Go ahead.", { keep: 12000, ears: true }); } }
    else if (e.state === "unclear") { rest(); say("I didn't catch that", "Say it once more?", { keep: 12000, ears: true }); }
    else { rest(); if (bubble?.ears) quiet(); if (e.state === "heard") { const open = [...asks.values()].reverse(), a = open.find(x => x.chat === outLoud) || open[0]; a ? answerAloud(a, e.text) : sayToHim(e.text, e.also, e.cut); } if (e.state === "sleep") { clearTimeout(sleepTimer); face.feel("sleepy"); } if (e.state === "away") { shush(); say("Muted", "I’m not listening. Say “Maximus” when you need me.", { keep: 5000 }); } }
    if (was || hearing || muted) refreshStatus();
  },
  control(e) {
    control = e.chat; if (control) escWorks = e.esc; refreshStatus();
    if (control && overlay() && shape === "buddy") say("I've got the mouse", `Press ${escWorks ? "Esc" : "Ctrl+Alt+X"} to stop me, or click me to tell me something.`, { keep: 7000 });
  },
  let_go() { shush(); outLoud = ""; say("Hands off", "You have the mouse and keyboard back."); },
  live(e) { const was = live.running; live = e; if (was !== e.running) { if (e.running && e.mode === "coach") { if (st.voice_ready) sound("").catch(() => {}); if (shape === "buddy") say("I’m your coach now", set.wake_word ? "Say “Maximus” any time to talk to me. “Maximus, stop” ends it." : "Ctrl+Alt+L ends it.", { keep: 7000 }); } rest(); refreshStatus(); if (!e.running) { lastWords = ""; if (shape === "hud") go("buddy").then(() => e.why && say("Live ended", e.why)); else if (e.why) say("Live ended", e.why); } if (page === "live") body(); } drawLive(); },
  live_words(e) { lastWords = e.text; react("talking", 1600); drawLive(); if (shape === "hud") hudSay(e.text); else if (shape !== "panel" && e.done) say("", e.text, { keep: 6000 }); if (e.now) { if (e.aloud && overlay() && !hearing && (!saying || saying.tip)) shout(e.text); return; } if (e.done && (e.aloud || set.speak && live.mode !== "coach") && overlay() && !(e.aloud && (hearing || saying))) { speak(e.text, { then: () => e.aloud && tellEars({ listen: true, soft: true }) }); if (saying) saying.tip = e.aloud; } },
  notify(e) { chime(); say(e.title, e.text, { chat: e.chat, keep: 20000 }); react("alert", 5000); if (set.speak || e.side && set.speak_back && overlay() && Date.now() - lastTalk < 900000) speak(`${e.title}. ${e.text}`); },
  settings(e) { set = e.settings; if (st) st.settings = set; dress(); rest(); if (page === "chat" && shape === "panel") drawPanelSoft(); },
  costs(e) { today = e.today; $("#meter")?.replaceChildren(...meter()); },
  halted() { shush(); outLoud = ""; asks.clear(); rest(); say("Stopped", "Everything is stopped and Hands is off."); },
  async changed(e) { if (e.what === "calls") await reload(); if ((WATCH[e.what] || []).includes(page)) { const a = document.activeElement; if (!(a && a.matches("input:not([type=checkbox]),textarea") && a.value)) body(); } if (e.what === "prompts") api("prompts").then(p => prompts = p); },
  async hotkey(e) {
    if (e.action === "toggle") { page = "chat"; if (shape !== "panel") go("panel"); else $("textarea")?.focus(); }
    if (e.action === "snap") { const r = await attempt(() => api("snap", {})); if (!r) return; images = ["data:image/jpeg;base64," + r.image]; chat = null; page = "chat"; await go("panel"); thumbs(); await api("overlay/focus", {}); $("textarea")?.focus(); }
    if (e.action === "voice") talk();
    if (e.action === "live") live.running ? api("live", { on: false }) : attempt(() => api("live", { on: true, mode: localStorage.live || "coach" }));
    if (e.action === "hud") go(shape === "hud" ? "buddy" : "hud");
    if (e.action === "halt") api("halt", {});
  },
};
const replies = {};
let tries = 0;
function connect() {
  ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onopen = async () => { if (tries) { await reload(); if (shape === "panel" && page === "chat") drawChat(); } tries = 0; };
  ws.onmessage = m => { const e = JSON.parse(m.data); try { on[e.type]?.(e); } catch (x) { console.error(e.type, x); } };
  ws.onclose = () => { tries++; setTimeout(connect, Math.min(8000, 400 * 2 ** tries)); };
}
async function reload() { st = await api("state"); control = st.control || ""; set = st.settings; live = st.live; busy = new Set(st.busy); asks = new Map(st.asks.map(a => [a.id, a])); }

// ---------- pairing a phone ----------
function pairScreen() {
  dress();
  const code = h("input", { class: "in", inputMode: "numeric", maxLength: 6, placeholder: "000000", "aria-label": "Code", autocomplete: "one-time-code", oninput: () => code.value.length === 6 && go_() }), msg = h("p", { role: "alert" });
  const go_ = async () => { try { await api("pair", { code: code.value, name: /iPhone/.test(navigator.userAgent) ? "iPhone" : /iPad/.test(navigator.userAgent) ? "iPad" : /Android/.test(navigator.userAgent) ? "Android phone" : "Browser", kind: "phone" }); location.reload(); } catch (e) { msg.textContent = e.message; code.value = ""; face.feel("confused", 3000); } };
  const loose = /iPhone|iPad/.test(navigator.userAgent) && !navigator.standalone && !inApp;
  root.replaceChildren(h("div", { class: "pair" }, pic(), h("h1", {}, "Pair with your computer"), h("p", {}, "On your computer, open Maximus, then Devices, and tap Show a code."), code, msg, loose && h("p", {}, "Want an app icon? Tap Share, Add to Home Screen first, then pair from there.")));
  face.feel("happy", 1500);
}

(async () => {
  try { await reload(); } catch (e) {
    if (e.status === 401) { set = { theme: "auto", accent: "#3E6C96", text_size: 16, face: "laurel", opacity: 100 }; return pairScreen(); }
    return setTimeout(() => location.reload(), 1500);
  }
  dress(); connect(); api("prompts").then(p => prompts = p);
  if (overlay()) { shape = "buddy"; const r = await api("overlay/shape", { shape: "buddy" }).catch(() => null); if (r) side = r; draw(); react("happy", 2200); if (!awake()) say("Ave! I’m Maximus", "Click me and I’ll get us set up.", { keep: 30000 }); } else { shape = "panel"; draw(); }
})();
