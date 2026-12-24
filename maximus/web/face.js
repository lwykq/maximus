// Maximus himself: a little emperor penguin drawn on a 24 x 24 grid. No image files, any colour, any outfit.
// He only redraws when something moves, and stops completely while hidden.

const INK = "#1c2430", SNOW = "#fbfdff", SHADE = "#d5e0ea", LEAF = "#7fa650", LEAF2 = "#5d8038", GOLD = "#f5b82e",
  GOLD2 = "#d08a1c", STEEL = "#c3c8cf", STEEL2 = "#8d949e", RED = "#c23a3f", RED2 = "#8f262c", PINK = "#f3a6ad", BLUE = "#6fb4e8";

export const OUTFITS = { laurel: "Laurel", helmet: "Legion helmet", crown: "Gold crown", headset: "Gamer headset", plain: "No hat" };

// speed = ms per animation frame while the mood lasts. Calm moods use slow, rare frames.
export const MOODS = {
  idle: { speed: 900 }, happy: { speed: 170 }, thinking: { speed: 260 }, working: { speed: 120 }, talking: { speed: 120 },
  watching: { speed: 420 }, confused: { speed: 420 }, sleepy: { speed: 1000 }, waking: { speed: 170 }, alert: { speed: 200 }, sad: { speed: 900 },
  love: { speed: 260 }, cool: { speed: 700 }, listening: { speed: 220 },
};

const mix = (hex, to, amount) => {
  const n = parseInt(hex.slice(1), 16), m = parseInt(to.slice(1), 16);
  const f = s => Math.round(((n >> s) & 255) * (1 - amount) + ((m >> s) & 255) * amount);
  return `rgb(${f(16)},${f(8)},${f(0)})`;
};

export function draw(ctx, mood, t, outfit, accent, blink) {
  const coat = accent, dark = mix(accent, "#0a1220", .35), light = mix(accent, "#ffffff", .2);
  ctx.clearRect(0, 0, 24, 24);
  const p = (c, x, y, w = 1, h = 1) => { ctx.fillStyle = c; ctx.fillRect(x, y, w, h); };
  const odd = t % 2 === 1;
  const hop = mood === "happy" || mood === "love" ? [0, -1, -2, -1][t % 4] : mood === "alert" ? (odd ? -1 : 0) : 0;
  const asleep = mood === "sleepy";
  const bob = hop || (asleep ? 4 : mood === "working" ? 1 : ["idle", "watching", "cool"].includes(mood) ? (odd ? 0 : 1) : 0);
  const y = 1 + bob;                                             // everything above the feet moves with him

  // feet, coat and belly
  if (!asleep) {
    const air = hop < 0 ? 1 : 0;
    p(GOLD, 6, 22 - air, 5, 1); p(GOLD, 13, 22 - air, 5, 1); p(GOLD2, 8, 22 - air); p(GOLD2, 15, 22 - air);
    const low = 21 - air;
    p(coat, 5, y + 13, 14, low - y - 12); p(coat, 4, y + 15, 16, low - y - 15); p(dark, 18, y + 14, 1, low - y - 13); p(dark, 19, y + 15, 1, low - y - 15);
    p(SNOW, 7, y + 14, 10, low - y - 14); p(SNOW, 8, low, 8, 1); p(SHADE, 15, y + 15, 2, low - y - 15); p(SHADE, 13, low, 3, 1);
  }

  // flippers say a lot (asleep, they are under the blanket)
  const down = side => { const x = side < 0 ? 3 : 19; p(coat, x, y + 14, 2, 4); p(dark, side < 0 ? 2 : 21, y + 16, 1, 3); };
  const up = (side, lift = 0) => { const x = side < 0 ? 3 : 19; p(coat, x, y + 11 - lift, 2, 4); p(dark, side < 0 ? 2 : 21, y + 9 - lift, 1, 4); };
  if (mood === "happy" || mood === "love") { up(-1, odd ? 1 : 0); up(1, odd ? 0 : 1); }
  else if (mood === "waking") { up(-1, odd ? 3 : 2); up(1, odd ? 3 : 2); }
  else if (mood === "working" || asleep) { /* they are on the keyboard, drawn with the laptop */ }
  else if (mood === "thinking") { down(-1); p(coat, 17, y + 13, 3, 2); p(dark, 14, y + 13, 3, 2); }
  else if (mood === "alert") { down(-1); up(1, 1); }
  else if (mood === "confused") { p(coat, 2, y + 13, 3, 2); p(coat, 19, y + 13, 3, 2); p(dark, 1, y + 12, 1, 2); p(dark, 22, y + 12, 1, 2); }
  else if (mood === "listening") { down(-1); p(coat, 19, y + 8, 2, 4); p(dark, 20, y + 6, 1, 3); }
  else { down(-1); down(1); }

  // head, with the snow-white face
  p(coat, 7, y + 2, 10, 1); p(coat, 6, y + 3, 12, 1); p(coat, 5, y + 4, 14, 9); p(coat, 6, y + 13, 12, 1);
  p(light, 7, y + 3, 9, 1); p(dark, 18, y + 5, 1, 8); p(dark, 6, y + 13, 12, 1);
  p(SNOW, 7, y + 6, 4, 1); p(SNOW, 13, y + 6, 4, 1); p(SNOW, 6, y + 7, 12, 5); p(SNOW, 7, y + 12, 10, 1);
  p(GOLD, 5, y + 11, 1, 2); p(GOLD, 6, y + 12); p(GOLD, 18, y + 11, 1, 2); p(GOLD, 17, y + 12);   // the golden patches of an emperor

  // red scarf with a gold clasp
  if (!asleep) { p(RED, 6, y + 13, 12, 1); p(RED2, 7, y + 14, 10, 1); p(GOLD, 11, y + 13, 2, 2); }

  // eyes
  const L = 8, R = 14, E = y + 7;
  const open = (dx = 0, dy = 0, h = 3) => { for (const x of [L, R]) { p(INK, x + dx, E + dy, 2, h); p(SNOW, x + dx + 1, E + dy, 1, 1); } };
  const shut = () => { p(INK, L - 1, E + 2, 3, 1); p(INK, R, E + 2, 3, 1); };
  const smile = () => { for (const x of [L - 1, R]) { p(INK, x, E + 1); p(INK, x + 1, E); p(INK, x + 2, E + 1); } };
  if (blink) shut();
  else if (mood === "happy") smile();
  else if (mood === "love") for (const x of [L - 1, R]) { p(RED, x, E, 1, 2); p(RED, x + 2, E, 1, 2); p(RED, x + 1, E + 1, 1, 2); }
  else if (asleep) for (const x of [L - 1, R]) { p(INK, x, E + 1); p(INK, x + 1, E + 2); p(INK, x + 2, E + 1); }
  else if (mood === "waking") { p(INK, L - 1, E + 2, 3, 1); p(INK, R, E + (odd ? 0 : 1), 2, odd ? 3 : 2); p(SNOW, R + 1, E + (odd ? 0 : 1)); }
  else if (mood === "thinking") open([0, 1, 1, 0][t % 4], -1);
  else if (mood === "watching") {
    const dx = [-1, 0, 1, 0][t % 4];
    for (const x of [L - 1, R - 1]) { p(SHADE, x, E - 1, 4, 4); p(INK, x + 1 + dx, E, 2, 3); p(SNOW, x + 2 + dx, E); }
  }
  else if (mood === "working") {                                  // locked in: low brows, narrow eyes reading the screen
    const dx = [-1, -1, 0, 0, 1, 1, 0, 0][(t >> 1) % 8];
    for (const x of [L, R]) { p(INK, x + dx, E + 1, 2, 2); p(BLUE, x + dx + 1, E + 1); }
    p(INK, L - 2, E - 1, 2, 1); p(INK, L - 1, E, 4, 1); p(INK, R + 2, E - 1, 2, 1); p(INK, R - 1, E, 4, 1);
  }
  else if (mood === "confused") { open(); p(INK, R - 1, E - 2, 4, 1); p(INK, L - 1, E - 1, 3, 1); }
  else if (mood === "alert") { open(0, -1, 4); }
  else if (mood === "sad") { open(0, 1, 2); p(INK, L + 2, E - 1); p(INK, L + 1, E - 1); p(INK, R - 1, E - 1); p(INK, R, E - 1); p(BLUE, R + 2, E + 3 + (odd ? 1 : 0), 1, 2); }
  else if (mood === "cool") { p(INK, 6, E, 12, 1); p(INK, 7, E + 1, 4, 2); p(INK, 13, E + 1, 4, 2); p(SNOW, 8, E + 1); p(SNOW, 14, E + 1); }
  else open();

  // cheeks and beak
  if (["happy", "love", "idle", "talking"].includes(mood)) { p(PINK, 7, E + 4, 2, 1); p(PINK, 15, E + 4, 2, 1); }
  const M = y + 10, gape = h => { p(GOLD, 10, M, 4, 1); p(RED2, 11, M + 1, 2, h); p(GOLD2, 11, M + 1 + h, 2, 1); };
  if (mood === "talking") { const h = [0, 1, 2, 1][t % 4]; h ? gape(h - 1 || 1) : (p(GOLD, 10, M, 4, 1), p(GOLD2, 11, M + 1, 2, 1)); }
  else if (mood === "happy" || mood === "love" || mood === "alert" || mood === "waking") gape(1);
  else if (asleep) { p(GOLD, 10, M, 4, 1); p(odd ? RED2 : GOLD2, 11, M + 1, 2, 1); }
  else if (mood === "sad") { p(GOLD, 10, M + 1, 4, 1); p(GOLD2, 11, M, 2, 1); }
  else if (mood === "confused") { p(GOLD, 10, M, 3, 1); p(GOLD2, 12, M + 1, 2, 1); }
  else { p(GOLD, 10, M, 4, 1); p(GOLD2, 11, M + 1, 2, 1); }

  // what he is wearing
  if (outfit === "laurel") {
    for (let i = 0; i < 4; i++) { p(LEAF, 5 + i * 2 - (i ? 0 : 1), y + 4 - Math.min(i, 2), 2, 2); p(LEAF2, 5 + i * 2, y + 5 - Math.min(i, 2)); }
    for (let i = 0; i < 4; i++) { p(LEAF, 17 - i * 2 + (i ? 0 : 1), y + 4 - Math.min(i, 2), 2, 2); p(LEAF2, 17 - i * 2, y + 5 - Math.min(i, 2)); }
    p(GOLD, 11, y + 2, 2, 2);
  } else if (outfit === "helmet") {
    p(STEEL, 5, y + 2, 14, 4); p(STEEL, 7, y + 1, 10, 1); p(STEEL2, 5, y + 6, 14, 1); p(STEEL, 4, y + 6, 2, 7); p(STEEL2, 18, y + 6, 2, 7);
    p(RED, 11, y - 1, 2, 4); p(RED, 9, y - 1, 6, 1); p(RED, 8, y, 8, 1); p(GOLD, 5, y + 5, 14, 1);
  } else if (outfit === "crown") {
    p(GOLD, 6, y + 2, 12, 2); p(GOLD2, 6, y + 4, 12, 1);
    for (const x of [6, 9, 11, 14, 17]) p(GOLD, x, y, x === 11 ? 2 : 1, 2);
    p(RED, 11, y + 2, 2, 1); p(BLUE, 8, y + 2); p(BLUE, 15, y + 2);
  } else if (outfit === "headset") {
    p(INK, 6, y + 1, 12, 2); p(INK, 4, y + 3, 2, 4); p(INK, 18, y + 3, 2, 4); p(RED, 3, y + 7, 3, 5); p(INK, 3, y + 8, 1, 3);
    p(RED, 18, y + 7, 3, 5); p(INK, 20, y + 8, 1, 3); p(INK, 5, y + 13, 1, 1); p(INK, 6, y + 14, 3, 1);
  }

  // little extras in the air around him
  if (mood === "thinking") [[20, 6, 1], [21, 3, 2], [19, 0, 2]].forEach(([x, dy, s], i) => { if (i < t % 4) p(GOLD, x, dy, s, s); });
  if (asleep) {
    const rise = odd ? 0 : 1, z = t % 4;                              // the blanket rises and falls as he breathes
    p(RED, 3, 18 + rise, 18, 5 - rise); p(GOLD, 3, 18 + rise, 18, 1); p(mix(RED, "#000000", .25), 3, 22, 18, 1);
    for (const x of [6, 11, 16]) p(GOLD2, x, 20 + rise);
    p(coat, 6, 17 + rise, 3, 1); p(coat, 15, 17 + rise, 3, 1);    // flippers holding the edge
    if (z > 0) { p(BLUE, 21, 5, 3, 1); p(BLUE, 22, 6); p(BLUE, 21, 7, 3, 1); }
    if (z > 1) { p(BLUE, 18, 0, 4, 1); p(BLUE, 20, 1); p(BLUE, 19, 2); p(BLUE, 18, 3, 4, 1); }
  }
  if (mood === "working") {
    p(mix(SNOW, BLUE, .35), 8, y + 12, 8, 1);                     // light from the screen on his chin
    p(STEEL, 6, 17, 12, 5); p(STEEL2, 6, 17, 12, 1); p(STEEL2, 4, 22, 16, 1); p(accent, 11, 19, 2, 2);
    p(coat, 3, 20 + (odd ? 0 : 1), 3, 2); p(coat, 18, 20 + (odd ? 1 : 0), 3, 2);
    const d = (t >> 1) % 9; if (d < 5) { p(BLUE, 20, 6 + d, 1, 2); }        // one drop of sweat
    if (odd) { p(GOLD, 2, 15); p(GOLD, 21, 16); } else { p(GOLD, 1, 18); p(GOLD, 22, 14); }
  }
  if (mood === "confused") { p(GOLD, 20, 1, 3, 1); p(GOLD, 22, 2); p(GOLD, 21, 3); p(GOLD, 21, 5); }
  if (mood === "alert") { p(GOLD, 1, 1, 2, 4); p(GOLD, 1, 6, 2, 1); }
  if (mood === "love") { const h = 5 - (t % 4); p(RED, 1, h, 1, 2); p(RED, 3, h, 1, 2); p(RED, 2, h + 1, 1, 2); }
  if (mood === "listening") { const k = t % 3; p(GOLD, 22, 7 - k, 1, 3 + k * 2); }
}

// Keeps one or more canvases in step with the current mood.
export class Face {
  constructor() { this.canvases = new Set(); this.shown = new WeakSet(); this.mood = "idle"; this.base = "idle"; this.t = 0; this.outfit = "laurel"; this.accent = "#3E6C96"; this.timer = 0; this.back = 0; }
  attach(canvas) { canvas.width = canvas.height = 24; canvas.classList.add("face"); this.canvases.add(canvas); this.paint(); return canvas; }
  style(outfit, accent) { this.outfit = outfit; this.accent = accent; this.paint(); }
  // hold = ms before going back to the resting mood. 0 means this becomes the resting mood.
  feel(mood, hold = 0) {
    clearTimeout(this.back);
    if (!MOODS[mood]) mood = "idle";
    if (hold) this.back = setTimeout(() => this.feel(this.base), hold); else this.base = mood;
    if (mood !== this.mood) { this.mood = mood; this.t = 0; }
    this.run();
  }
  run() {
    clearTimeout(this.timer);
    this.paint();
    if (document.hidden) return;
    this.timer = setTimeout(() => { this.t++; this.run(); }, MOODS[this.mood].speed);
  }
  paint() {
    const blink = this.mood === "idle" && this.t % 5 === 4;
    for (const c of this.canvases) {
      if (c.isConnected) this.shown.add(c);
      else if (this.shown.has(c)) { this.canvases.delete(c); continue; }   // it was on the page and has been removed
      draw(c.getContext("2d"), this.mood, this.t, this.outfit, this.accent, blink);
    }
  }
}
