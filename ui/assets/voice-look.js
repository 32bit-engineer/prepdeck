// What the interviewer or teacher looks like on a voice call: five looks for one canvas, and the row of previews to choose from.
// A look gets the state of the call and how loud each side is (0 to 1), and draws one frame. voice.js owns the call and calls draw().
// With reduced motion the clock stands still: a look then differs by state and follows the sound, and nothing moves by itself.
const voiceLook = (() => {
  const LOOKS = { orb: "Orb", face: "Face", dial: "Dial", dots: "Dots", waves: "Waves" };
  const TAU = Math.PI * 2, calm = matchMedia("(prefers-reduced-motion: reduce)");
  const chosen = (otherwise = "orb") => { const id = localStorage.getItem("voice_look"); return Object.hasOwn(LOOKS, id) ? id : otherwise; };

  // ---------- colours: read from the page about once a second, so a change of theme is followed ----------
  let tone = null, toned = -1e9;
  const rgb = (name) => { const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim(), n = parseInt(v.slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255]; };  // tokens.css: always #rrggbb
  const tones = () => { if (performance.now() - toned > 1000) { tone = { ai: rgb("--accent"), me: rgb("--mark"), rest: rgb("--line-hover"), back: rgb("--surface-2") }; toned = performance.now(); } return tone; };
  const css = (c, a = 1) => `rgb(${c.map(Math.round).join(" ")} / ${a})`;

  // Each canvas remembers where every value was, and moves a part of the way to where it should be: one state flows into the next.
  const memory = new WeakMap();
  const easing = (canvas) => {
    if (!memory.has(canvas)) memory.set(canvas, {});
    const m = memory.get(canvas);
    return (key, to, part = 0.14) => {
      if (Array.isArray(to)) return to.map((v, i) => ease(m, key + i, v, part));
      return ease(m, key, to, part);
    };
  };
  const ease = (m, key, to, part) => (m[key] = calm.matches || !(key in m) ? to : m[key] + (to - m[key]) * part);

  const ground = { speaking: "ai", thinking: "ai", connecting: "rest", listening: "ai", hearing: "me", muted: "rest", resting: "rest" };
  const dot = (g, x, y, r) => { g.beginPath(); g.arc(x, y, Math.max(0, r), 0, TAU); g.fill(); };
  const slash = (g, x, y, r, f, on) => {  // muted: a line through it, cut free from what is behind
    if (on < 0.02) return;
    g.lineCap = "round";
    for (const [wide, colour] of [[7, f.tone.back], [2.5, f.tone.me]]) { g.strokeStyle = css(colour, on); g.lineWidth = wide; g.beginPath(); g.moveTo(x - r * on, y + r * on); g.lineTo(x + r * on, y - r * on); g.stroke(); }
  };

  // One body that breathes, opens towards you while you talk, falls apart into three while it thinks, and is shaped by its own voice.
  function orb(g, w, h, f, to) {
    const { state, t, voice, mic, bands } = f, x = w / 2, y = h / 2, R = Math.min(w, h) * 0.29, on = (s) => (state === s ? 1 : 0);
    const colour = to("c", f.tone[ground[state]]), split = to("split", on("thinking"), 0.1), hollow = to("hollow", on("muted") || on("connecting")), ear = to("ear", on("hearing"));
    const size = R * to("size", { hearing: 0.72, resting: 0.45, muted: 0.8, connecting: 0.7, listening: 0.88 }[state] || 1) * (1 + 0.035 * Math.sin(t * 1.6) + voice * 0.12);
    const room = Math.min(w, h) / 2, soft = room * 0.7, fit = (r) => (r < soft ? r : room - (room - soft) * Math.exp((soft - r) / (room - soft)));  // a loud voice swells towards the edge and is never cut by it
    const body = (scale, alpha, amount) => {
      g.beginPath();
      for (let i = 0; i <= 72; i++) {
        const a = (i / 72) * TAU, wave = bands[0] * Math.sin(2 * a + t * 1.7) + bands[1] * 0.8 * Math.sin(3 * a - t * 2.3) + bands[2] * 0.6 * Math.sin(5 * a + t * 3.1);
        const r = fit(size * scale * (1 + amount * (0.16 * wave + 0.012 * Math.sin(3 * a + t * 0.9))));
        i ? g.lineTo(x + Math.cos(a) * r, y + Math.sin(a) * r) : g.moveTo(x + Math.cos(a) * r, y + Math.sin(a) * r);
      }
      g.closePath(); g.fillStyle = css(colour, alpha); g.fill();
    };
    const whole = 1 - split;
    if (whole > 0.02) { body((1 + voice * 0.5) * whole, 0.13, 1.6); body((1 + voice * 0.24) * whole, 0.25, 1.3); }
    if (ear > 0.02) for (let i = 0; i < 3; i++) {  // rings that travel in, towards the one who listens
      const p = (((i - t * 0.55) / 3) % 1 + 1) % 1;
      g.strokeStyle = css(colour, ear * (1 - p) * (0.25 + mic * 0.75)); g.lineWidth = 1.5 + mic * 2; g.beginPath(); g.arc(x, y, size + 5 + p * (R * 1.62 - size - 5), 0, TAU); g.stroke();
    }
    if (whole > 0.02) body(whole, 1 - hollow, 1);
    if (hollow > 0.02) { g.strokeStyle = css(colour, hollow); g.lineWidth = 2.5; g.lineCap = "round"; g.beginPath(); g.arc(x, y, size, t * 3, t * 3 + (state === "connecting" ? TAU * 0.7 : TAU)); g.stroke(); }
    if (split > 0.02) { g.fillStyle = css(colour); for (let i = 0; i < 3; i++) { const a = t * 2.1 + (i * TAU) / 3 - Math.PI / 2; dot(g, x + Math.cos(a) * R * 0.62 * split, y + Math.sin(a) * R * 0.62 * split, R * 0.27 * split * (1 + 0.18 * Math.sin(t * 4 + i * 2))); } }
    slash(g, x, y, R * 0.8, f, to("slash", on("muted")));
  }

  // Someone across the table: looks at you, blinks, glances away to think, and talks with its mouth.
  function face(g, w, h, f, to) {
    const { state, t, voice, mic, bands } = f, u = Math.min(h / 100, w / 170), on = (s) => (state === s ? 1 : 0), ink = to("ink", f.tone[state === "muted" || state === "connecting" ? "rest" : "me"]);
    const look = to("look", on("thinking") * 7 + (state === "listening" ? 2.5 * Math.sin(t * 0.5) : 0), 0.1) * u, lift = to("lift", on("thinking") * -8, 0.1) * u, nod = on("hearing") * Math.sin(t * 3.2) * (1 + mic * 2.5) * u;
    const x = w / 2 + look, y = h / 2 + lift + nod, blink = calm.matches ? 1 : Math.min(1, Math.abs(((t + 1.4) % 4.3) - 0.09) / 0.09);
    const open = to("open", { resting: 0.12, connecting: 0.12, hearing: 1.18, muted: 0.6 }[state] ?? 1, 0.2) * blink;
    g.fillStyle = css(ink);
    for (const side of [-1, 1]) { const tall = Math.max(4 * u, 27 * u * open); g.beginPath(); g.roundRect(x + side * 24 * u - 6.5 * u, y - 13 * u - tall / 2, 13 * u, tall, 6.5 * u); g.fill(); }
    const talk = to("talk", on("speaking")), wide = to("wide", { speaking: 34, hearing: 15, thinking: 13, muted: 24, connecting: 18, resting: 22 }[state] || 30) * u, tall = 4.5 * u + talk * Math.min(1, voice * 1.25) * 24 * u, my = h / 2 + 25 * u + nod * 0.6;
    const smile = to("smile", { listening: 8, resting: 5, hearing: 3 }[state] || 0) * u, mx = w / 2 + look * 0.6;
    if (talk > 0.05) { const m = wide * (1 - bands[2] * 0.3); g.fillStyle = css(to("mouth", f.tone[state === "speaking" ? "ai" : "me"])); g.beginPath(); g.roundRect(mx - m / 2, my - tall / 2, m, tall, Math.min(m, tall) / 2); g.fill(); }
    else { g.strokeStyle = css(ink); g.lineWidth = 4.5 * u; g.lineCap = "round"; g.beginPath(); g.moveTo(mx - wide / 2, my - smile / 2); g.quadraticCurveTo(mx, my + smile * 1.5, mx + wide / 2, my - smile / 2); g.stroke(); }
    if (state === "thinking") { g.fillStyle = css(f.tone.ai); for (let i = 0; i < 3; i++) dot(g, w / 2 + (52 + i * 11) * u, h / 2 - (20 + i * 9) * u, (2.2 + i * 0.9 + (calm.matches ? 0 : Math.max(0, Math.sin(t * 4 - i * 0.9)) * 1.6)) * u); }
    slash(g, w / 2, h / 2 + 2 * u, 44 * u, f, to("slash", on("muted")));
  }

  // A round scale of fine strokes: outwards with its voice, inwards with yours, and a hand that goes round while it thinks.
  function dial(g, w, h, f, to) {
    const { state, t, voice, mic, freq } = f, N = 60, R = Math.min(w, h) * 0.3, on = (s) => (state === s ? 1 : 0), colour = to("c", f.tone[ground[state]]);
    const speak = to("speak", on("speaking")), hear = to("hear", on("hearing")), turn = to("turn", on("thinking") || on("connecting")), dim = to("dim", { muted: 0.45, resting: 0.4, connecting: 0.5 }[state] ?? 0.85);
    g.lineCap = "round"; g.lineWidth = Math.max(1.8, R * 0.055);
    for (let i = 0; i < N; i++) {
      const a = (i / N) * TAU - Math.PI / 2, side = Math.abs(((i / N) * 2 + 1) % 2 - 1);  // the same on the left and the right, low notes on top
      const note = freq ? (freq[2 + Math.floor((1 - side) * 46)] / 255) ** 1.5 : voice * (0.55 + 0.45 * Math.sin(t * 8 + i * 1.9) * Math.sin(t * 5 + i * 0.7));
      const breath = 0.05 + 0.03 * Math.sin(t * 1.6 + side * 3), out = R * (breath + speak * note * 0.62), into = R * (0.06 + hear * mic * (0.32 + 0.3 * Math.sin(t * 7 + i * 1.3)));
      const behind = (((t * 0.55 - i / N) % 1) + 1) % 1, hand = Math.max(0, 1 - behind * 2.2);
      const alpha = state === "resting" && i % 5 ? 0.12 : dim * (1 - turn) + turn * (0.15 + 0.85 * hand);
      g.strokeStyle = css(colour, Math.min(1, alpha + (speak * note + hear * mic) * 0.3)); g.beginPath();
      g.moveTo(w / 2 + Math.cos(a) * (R - into), h / 2 + Math.sin(a) * (R - into)); g.lineTo(w / 2 + Math.cos(a) * (R + out + turn * hand * R * 0.14), h / 2 + Math.sin(a) * (R + out + turn * hand * R * 0.14)); g.stroke();
    }
    g.fillStyle = css(colour); dot(g, w / 2, h / 2, R * to("core", { speaking: 0.2, hearing: 0.34, muted: 0, connecting: 0, resting: 0.1 }[state] ?? 0.16) * (1 + 0.5 * voice + 0.5 * mic));
    slash(g, w / 2, h / 2, R * 0.75, f, to("slash", on("muted")));
  }

  // A field of dots that swells: out from the middle when it talks, in from the edges when you do.
  function dots(g, w, h, f, to) {
    const { state, t, voice, mic, bands } = f, step = Math.max(9, Math.min(13, h / 9)), cols = Math.floor(w / step) | 1, rows = Math.floor(h / step) | 1, on = (s) => (state === s ? 1 : 0);
    const speak = to("speak", on("speaking")), hear = to("hear", on("hearing")), think = to("think", on("thinking") || on("connecting")), idle = to("idle", on("listening") + on("resting") * 0.4), off = to("off", on("muted"));
    const hot = to("c", f.tone[ground[state]]), far = Math.hypot(cols, rows) / 2, sweep = calm.matches ? 0.5 : (t * 0.42) % 1.3 - 0.15;
    for (let i = 0; i < cols; i++) for (let j = 0; j < rows; j++) {
      const dx = i - (cols - 1) / 2, dy = j - (rows - 1) / 2, d = Math.hypot(dx * 0.62, dy), near = Math.exp(-((d / (rows * (0.26 + voice * 0.24))) ** 2)), edge = Math.min(1, Math.hypot(dx, dy) / far);
      let v = speak * near * (0.18 + voice * (0.85 + 0.45 * Math.sin(d * 1.25 - t * 8) + 0.3 * bands[2] * Math.sin(i * 2.1 + t * 11)));
      v += hear * (0.12 + mic * (0.3 + edge)) * (0.5 + 0.5 * Math.sin(d * 0.95 + t * 6.5));
      v += think * 0.75 * Math.exp(-((((i + j * 0.6) / (cols + rows * 0.6) - sweep) * 7) ** 2)) + idle * 0.42 * Math.exp(-((d / 2.1) ** 2)) * (1 + 0.25 * Math.sin(t * 1.7)) + off * (j === (rows - 1) / 2 ? 0.3 : 0);
      v = Math.max(0, Math.min(1, v));
      g.fillStyle = css(v > 0.06 ? hot : f.tone.rest, v > 0.06 ? 0.35 + v * 0.65 : 0.5);
      dot(g, w / 2 + dx * step, h / 2 + dy * step, 1.1 + v * step * 0.4);
    }
  }

  // The first look this app had: tall bars while the AI speaks, flowing lines while you do.
  function waves(g, w, h, f) {
    const { state, t: time, voice, mic: power, freq } = f, mid = h / 2;
    if (["speaking", "thinking", "connecting", "muted"].includes(state)) {
      const step = 9, n = Math.floor(w / step) | 1, left = (w - (n - 1) * step) / 2;
      g.fillStyle = css(state === "speaking" ? f.tone.ai : f.tone.rest);
      for (let i = 0; i < n; i++) {
        const far = Math.abs(i - (n - 1) / 2) / ((n - 1) / 2), hill = 1 - far * far * 0.85;
        let v = 0;
        if (state === "speaking") v = freq ? (freq[3 + Math.floor(far * 58)] / 255) ** 1.4 : voice * (0.55 + 0.45 * Math.sin(time * 9 + i * 1.7) * Math.sin(time * 5.3 + i * 0.6));
        else if (state !== "muted") v = 0.16 * Math.max(0, Math.sin(time * 3.2 - i * 0.28)) ** 3;
        const tall = Math.max(4, v * hill * h * 0.94);
        g.beginPath(); g.roundRect(left + i * step - 2.5, mid - tall / 2, 5, tall, 2.5); g.fill();
      }
      return;
    }
    g.lineCap = "round";
    for (let k = 0; k < 3; k++) {
      g.strokeStyle = css(f.tone.me, [1, 0.45, 0.22][k]); g.lineWidth = [2.5, 2, 1.5][k];
      g.beginPath();
      for (let x = 0; x <= w; x += 3) {
        const edge = Math.sin((x / w) * Math.PI) ** 1.5, y = mid + Math.sin(x / (34 + k * 13) + time * (2.2 + k * 0.9) + k) * edge * (2.5 + power * h * (0.42 - k * 0.09));
        x ? g.lineTo(x, y) : g.moveTo(x, y);
      }
      g.stroke();
    }
  }

  const DRAW = { orb, face, dial, dots, waves };
  // One frame. `freq` is the spectrum of what is being played, when there is one to measure; the browser's own voice has none.
  function draw(canvas, { look = chosen(), state, t, voice = 0, mic = 0, freq = null }) {
    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(2, devicePixelRatio || 1), g = canvas.getContext("2d");
    if (!w || !h) return;  // out of sight: a closed drawer, another tab of the page
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }  // showing the transcript changes the height too
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
    const time = calm.matches ? 0 : t / 1000, band = (from, to) => { let sum = 0; for (let i = from; i < to; i++) sum += freq[i]; return sum / (to - from) / 255; };
    const bands = state !== "speaking" ? [0, 0, 0] : freq ? [band(2, 8), band(8, 24), band(24, 60)] : [voice, voice * (0.6 + 0.4 * Math.sin(time * 7)), voice * (0.5 + 0.5 * Math.sin(time * 11))];
    DRAW[look](g, w, h, { state, t: time, tone: tones(), voice: state === "speaking" ? Math.min(1, voice) : 0, mic: state === "hearing" ? Math.min(1, mic) : 0, freq: state === "speaking" ? freq : null, bands }, easing(canvas));
  }

  // ---------- the previews ----------
  // Every tile runs through a turn of a conversation: you talk, it thinks, it answers.
  const scene = (t) => { const s = (t / 1000) % 8; return s < 2.4 ? "hearing" : s < 4.2 ? "thinking" : s < 7.4 ? "speaking" : "listening"; };
  const murmur = (t) => 0.5 + 0.35 * Math.sin(t / 130) * Math.sin(t / 310) + 0.15 * Math.sin(t / 71);
  const tiles = (place) => `<fieldset class="vl"><legend>How your interviewer or teacher looks</legend>${Object.entries(LOOKS).map(([id, name]) => `<label class="vl-tile"><input type="radio" name="voice_look_${place}" data-look-pick value="${id}"${id === chosen() ? " checked" : ""}><canvas aria-hidden="true" data-look="${id}"></canvas><span>${name}</span></label>`).join("")}</fieldset>`;
  let running = false;
  function preview() {  // for every tile that can be seen, until there are none. voice.js asks a few times a second
    if (running || document.hidden || !document.querySelector(".vl canvas")) return;
    running = true;
    let last = 0;
    const frame = (t) => {
      const all = [...document.querySelectorAll(".vl canvas")].filter((c) => c.clientWidth);
      if (!all.length) { running = false; return; }
      requestAnimationFrame(frame);
      if (t - last < (calm.matches ? 500 : 33)) return;
      last = t;
      const state = calm.matches ? "speaking" : scene(t), level = calm.matches ? 0.6 : murmur(t);
      for (const c of all) draw(c, { look: c.dataset.look, state, t, voice: level, mic: level });
    };
    requestAnimationFrame(frame);
  }
  document.addEventListener("change", (e) => {
    if (!e.target.matches?.("[data-look-pick]")) return;
    localStorage.setItem("voice_look", e.target.value);
    document.querySelectorAll(`[data-look-pick][value=${e.target.value}]`).forEach((x) => { x.checked = true; });
  });
  return { draw, tiles, preview, chosen, LOOKS };
})();
window.voiceLook = voiceLook;
