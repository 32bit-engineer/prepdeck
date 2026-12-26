// The voice call: choosing how to talk, the two engines, and the animated stage above the chat.
//   live   one speech model hears you and answers by itself; Python opens the session and checks code for it. OpenAI GPT-Live is reached over
//          WebRTC, every other provider through this app's relay (api/relay.py).
//   steps  your speech becomes text, goes out as a normal chat message, and the reply is read aloud sentence by sentence.
// Which provider does which part is the user's choice; api/voice.py knows them. Nothing here is specific to one, except the WebRTC messages.
// What is decided from words alone (when a turn is over, how a reply is said) is in voice-text.js, and what the stage draws in voice-look.js.
// Other scripts end a call with  await window.stopVoice("why, shown to the user")  : it resolves once the last words are in the chat.
(() => {
  const $ = (id) => document.getElementById(id);
  const val = (id) => document.querySelector(`#${id} textarea`)?.value ?? "";
  const put = (id, text) => {
    const ta = document.querySelector(`#${id} textarea`);
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(ta, text);
    ta.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const clock = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const MAY_DIFFER = "Prices are estimates. What you actually pay may differ: your provider sets the price and bills you.";
  const money = (d) => (d < 0.01 ? "under $0.01" : `about $${d.toFixed(2)}`);
  const practice = () => val("session_mode") === "practice";
  const meeting = () => !!val("intro_state") && !!$("intro_call");  // the introduction before an interview: the call has its place on that screen (intro.js)
  const look = () => voiceLook.chosen(practice() ? "orb" : "dots");  // the same one in the introduction and after it
  const who = () => (practice() ? "Your teacher" : "Interviewer");
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const LANG = navigator.language || "en-US";

  // ---------- what can be offered, and the choice ----------
  // The ways to talk, by price: step by step (listen, think, speak) or live.
  const ENGINE = { budget: "steps", premium: "live" };
  let options = null, tier = { live: "premium", steps: "budget" }[localStorage.getItem("voice")] || localStorage.getItem("voice");  // the one used last time, offered first
  if (!ENGINE[tier]) tier = "budget";  // also what an earlier Free choice becomes
  const load = async () => {
    try { const r = await fetch("/voice/options"); options = r.ok ? await r.json() : { guest: true }; } catch { options = { guest: true }; }
    return options;
  };
  const own = { get url() { return localStorage.getItem("voice_url") || ""; }, set url(v) { v ? localStorage.setItem("voice_url", v) : localStorage.removeItem("voice_url"); } };
  let forced = {};  // for this call: the half (listen, speak) whose service refused, where the browser's own speech stands in
  const using = (half) => (forced[half] ? { provider: "browser", model: "", no: "", limit: 1000, offers: [] } : options[half]);
  const offer = (half) => options[half].offers.find((o) => o.id === options[half].provider);
  const text = (t) => { const d = document.createElement("i"); d.textContent = t; return d.innerHTML.replace(/"/g, "&quot;"); };
  const missing = (half) => {  // why one part cannot be used yet
    const u = using(half);
    if (u.no) return u.no;
    if (u.provider === "own" && !own.url) return "Give the address of your speech server.";
    if (u.provider === "browser" && half === "speak" && !window.speechSynthesis) return "This browser has no voice of its own. Pick another provider.";
    return "";
  };
  const keeping = () => options?.keep || sessionStorage.getItem("voice_keep") === val("attempt_ref");
  const why = (engine) => {
    if (!options) return "Checking what is available";
    if (options.guest) return "Sign in to talk";
    if (!navigator.mediaDevices || !window.RTCPeerConnection) return "Needs a secure page (https or localhost)";
    return engine === "live" ? missing("live") : missing("listen") || missing("speak");
  };
  const minute = (half) => (["browser", "own"].includes(using(half).provider) ? 0 : offer(half)?.minute || 0);
  const native = () => using("live").provider === "openai" && using("live").model.startsWith("gpt-live");  // over WebRTC, with a standby of its own
  const idle = () => (native() ? offer("live").idle : 0);  // a minute in which nobody talks
  // a 45 minute interview: you talk for about 20 minutes, the interviewer for about 10, and for 15 you work in silence
  const cost = (engine) => (engine === "live" ? 30 * minute("live") + 15 * idle() : 20 * minute("listen") + 10 * minute("speak"));
  const chatCost = (engine) => options.brain_cost * (engine === "live" ? 0.2 : 1);  // behind a live voice it only checks your work now and then
  const KINDS = {
    text: { name: "Text chat", tag: "Quiet", what: "You type and the interviewer replies in writing." },
    budget: { name: "Budget", tag: "Cheap", what: "Natural voices from a speech service, with a wait of about 5 to 15 seconds before each reply, depending on the models. Works with any chat model, and with a key on a free plan: the provider sets its limits." },
    premium: { name: "Premium", tag: "Most real", what: "One speech model listens and speaks at the same time. You can interrupt it, and it reacts at once." },
  };
  const face = (id) => `<span class="vp-top"><i class="vp-art" aria-hidden="true"><u></u><u></u><u></u><u></u><u></u></i><em>${KINDS[id].tag}</em></span><b>${KINDS[id].name}</b><span class="vp-what">${KINDS[id].what}</span>`;
  // New interview: what the ways to talk are. The choice is made in the interview.
  const drawPicker = () => {
    const root = $("voice_pick");
    if (!root) return;
    const paid = (half) => (options?.[half]?.offers || []).filter((o) => o.minute);
    const names = (half) => paid(half).map((o) => o.name).join(", ") || "any provider you have a key for";
    const range = (half, price) => { const all = paid(half).map(price); return all.length ? [Math.min(...all), Math.max(...all)] : [0, 0]; };
    const [a, b] = range("live", (o) => 30 * o.minute + 15 * o.idle), [c, d] = range("listen", (o) => 20 * o.minute), [e, f] = range("speak", (o) => 10 * o.minute);
    const rows = {
      text: [["Feels like", "Messaging"], ["You pay for", "Your chat model only"]],
      budget: [["Feels like", "A call with a delay"], ["Speaks with", names("speak")], ["You pay for", c ? `About $${(c + e).toFixed(2)} to $${(d + f).toFixed(2)} for 45 minutes, plus your chat model` : "Speech by the minute, and your chat model"]],
      premium: [["Feels like", "A real call"], ["Runs on", names("live")], ["You pay for", a ? `About $${a.toFixed(2)} to $${b.toFixed(2)} for 45 minutes, plus your chat model when it checks your code` : "The speech model, by the minute"]],
    };
    root.innerHTML = `<div class="vp">${Object.keys(KINDS).map((id) => `<div class="vp-card" data-engine="${ENGINE[id] || id}">${face(id)}<span class="vp-rows">${rows[id].map(([k, v]) => `<span><u>${k}</u> ${text(v)}</span>`).join("")}</span></div>`).join("")}</div><p class="vp-note">${MAY_DIFFER} Probeora never stores your audio, only the words, in the chat.</p>`;
  };

  // ---------- one request at a time to Python ----------
  let line = Promise.resolve();
  const ask = (op, extra = {}, limit = 60000) => {
    const turns = call ? call.turns.splice(0) : [];  // now: by the time it is our turn the call may be over
    const go = async () => {
      const id = Math.random().toString(36).slice(2), until = Date.now() + limit;
      put("voice_in", JSON.stringify({ id, op, turns, ...extra }));
      await wait(60);
      window.quietNext = true;  // busy.js: no loading bar for this one
      $("voice_go")?.click();
      while (Date.now() < until) {
        await wait(80);
        const out = val("voice_out");
        if (out.includes(id)) return JSON.parse(out);
      }
      return { error: "The server did not answer in time." };
    };
    return (line = line.then(go, go));
  };

  // ---------- the call ----------
  let call = null, rejoin = false, audio = null;  // rejoin: the voice to go on with after the move
  const context = () => { audio ||= new (window.AudioContext || window.webkitAudioContext)(); audio.resume(); return audio; };
  const analyser = (stream) => { const a = context().createAnalyser(); a.fftSize = 512; a.smoothingTimeConstant = 0.6; if (stream) context().createMediaStreamSource(stream).connect(a); return a; };
  const samples = new Float32Array(512);
  const level = (a) => { if (!a) return 0; a.getFloatTimeDomainData(samples); let sum = 0; for (const v of samples) sum += v * v; return Math.sqrt(sum / samples.length); };
  const microphone = async () => {
    // echoCancellation "all" also takes out the voice of the computer itself; a browser that does not know it reads it as true
    try { return await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: "all", noiseSuppression: true, autoGainControl: true } }); }
    catch (e) { throw new Error(e.name === "NotAllowedError" ? "Your browser blocked the microphone. Allow it for this site to talk, or type meanwhile." : "No microphone was found. You can type instead."); }
  };

  // Typing instead of talking, with the replies still read aloud: for a browser that cannot turn speech into text, a refused microphone, a service that fails.
  const type = (c, note = "") => {
    c.typed = true; c.talking = false; c.note = note;
    c.mic?.getTracks().forEach((t) => t.stop()); c.mic = null;
    document.body.setAttribute("data-typed", ""); document.body.setAttribute("data-script", "");
  };
  async function start(engine, mic, left) {  // left: what a call that failed had not said yet (speaker.left)
    rejoin = false;
    if (call) return;
    const c = call = { engine, left, turns: [], heard: 0, spoken: 0, began: Date.now(), quiet: Date.now(), stops: [], state: "connecting", said: { user: "", assistant: "" }, at: { user: 0, assistant: 0 }, floor: 0.004, note: "" };
    document.body.dataset.voice = engine;
    context();  // now, while we still count as answering a click
    if (engine === "steps") put("voice_on", "1");  // the chat model is told that its replies are heard
    const byBrowser = engine === "steps" && using("listen").provider === "browser";
    c.pack = byBrowser && Recognition ? languagePack() : null;  // also during the click: a download is refused later
    if (byBrowser && !Recognition) type(c, "This browser cannot turn speech into text, so type your answers and hear the replies. To talk, stop voice and choose a speech service, or use Chrome, Edge or Safari.");
    drawStage();
    try {
      if (!c.typed) {
        try { c.mic = mic || await microphone(); } catch (e) { if (engine === "live" || call !== c) throw e; type(c, `${e.message} The replies are still read aloud.`); }
      }
      if (call !== c) return c.mic?.getTracks().forEach((t) => t.stop());
      if (c.mic) c.in = analyser(c.mic);
      await (engine !== "live" ? steps(c) : native() ? live(c) : relayed(c));
      if (call !== c) return;
      c.began = c.quiet = Date.now();
      c.ready = true;
    } catch (e) { stop(e.message || "The voice call could not start."); }
  }
  function stop(message) {
    const c = call;
    if (!c) return;
    keep(c, true);
    if (c.unsent) { const said = c.unsent(); if (said) c.turns.push({ role: "user", text: said }); }  // said, but its turn was not over yet
    if (c.turns.length && val("session_state") === "active") ask("say");  // takes the last words with it
    call = null;
    put("voice_on", "");
    c.stops.forEach((f) => { try { f(); } catch {} });
    c.mic?.getTracks().forEach((t) => t.stop());
    delete document.body.dataset.voice; document.body.removeAttribute("data-script"); document.body.removeAttribute("data-typed");
    drawStage(message);
  }
  window.stopVoice = (message) => { stop(message); return Promise.race([line, wait(5000)]); };
  const mute = (c) => {
    if (!c.mic) return;
    c.muted = !c.muted;
    c.mic.getAudioTracks().forEach((t) => { t.enabled = !c.muted; });
    if (c.muted) c.onmute?.();
  };

  // Whether you are speaking, against the noise of the room.
  const loudNow = (c, busy) => {
    const v = c.muted ? 0 : level(c.in), loud = Math.max(0.012, c.floor * 3);
    c.floor = v < c.floor ? v * 0.2 + c.floor * 0.8 : Math.min(0.03, c.floor * 1.002);
    // shortcut: a fixed bar while it speaks, as browsers do not fully remove this page's own sound from the microphone; compare with the output level if quiet voices cannot interrupt
    return v > (busy ? Math.max(loud * 2, 0.06) : loud);
  };
  // Live providers bill silence too. After a while without a word the session is paused, and a quarter second of speech brings it back.
  const QUIET = 20000;
  function doze(c, sleep, wake) {
    let over = 0;
    c.sound = Date.now();
    const timer = setInterval(() => {
      over = loudNow(c, false) ? over + 1 : 0;
      if (over >= 5 || c.thinking || level(c.out) > 0.006) c.sound = Date.now();
      if (c.asleep) { if (over >= 5) wake(); }
      else if (Date.now() - c.sound > QUIET) { c.sound = Date.now(); keep(c, true); sleep(); }
    }, 50);
    c.stops.push(() => clearInterval(timer));
  }

  // ---------- live ----------
  // Speech arrives as fragments. One speaker's fragments are gathered until they pause, then go to the chat as one message.
  function keep(c, all) {
    for (const role of ["user", "assistant"].sort((a, b) => c.at[a] - c.at[b])) {
      const text = c.said[role].trim();
      if (text && (all || Date.now() - c.at[role] > 1600)) { c.turns.push({ role, text }); c.said[role] = ""; }
    }
  }
  const HANGUP = 2500;
  async function live(c) {
    const player = new Audio();
    let link = null;  // the session in use; another one takes over when it goes quiet
    player.autoplay = true;
    c.stops.push(() => { link?.close(); player.srcObject = null; });
    const send = (type, content, delegation_id = null) => link?.send({ type, event_id: crypto.randomUUID(), delegation_id, content });
    const review = async (id) => {
      c.thinking = (c.thinking || 0) + 1;
      keep(c, true);
      const r = await ask("review");
      c.thinking--;
      if (call === c) send("session.commentary.append", r.text || "The check could not be done. Ask the candidate to walk through an example instead.", id);
    };
    const play = (stream) => { if (!stream) return; player.srcObject = stream; player.play().catch(() => {}); c.out = analyser(stream); };
    // state: "" greets, "sleep" starts on standby (cheaper, and it wakes by itself when you speak), "nudge" checks in after a long silence
    const join = async (state) => {
      const asked = Date.now(), pc = new RTCPeerConnection(), events = pc.createDataChannel("oai-events");
      const mine = {
        standby: state === "sleep", stream: null,
        send: (m) => { if (events.readyState === "open") events.send(JSON.stringify(m)); },
        close: () => { mine.send({ type: "session.close" }); setTimeout(() => pc.close(), HANGUP); },  // the session is billed until it closes, so give the message time to arrive
      };
      try {
        pc.addEventListener("track", (e) => { mine.stream = new MediaStream([e.track]); if (!link || link === mine) play(mine.stream); });
        c.mic.getAudioTracks().forEach((t) => pc.addTrack(t, c.mic));
        const started = new Promise((ok, no) => {
          setTimeout(() => no(new Error("The live session did not start in time. Try again, or use step-by-step voice.")), 30000);
          events.addEventListener("message", ({ data }) => {
            const m = JSON.parse(data);
            if (m.type === "session.started") ok();
            else if (m.type === "error") { console.warn("voice:", m.error?.code || "", m.error?.message || ""); no(new Error("The live session was refused. Try step-by-step voice.")); }
            if (link && link !== mine) return;  // the other session has the call
            if (c.asleep && /^session\.(input|output)_transcript\.delta$/.test(m.type)) { c.asleep = false; c.forget?.(); }  // some models never send session.resumed: words mean it is awake
            if (m.type === "session.input_transcript.delta") hear(c, "user", m.delta);
            else if (m.type === "session.output_transcript.delta") hear(c, "assistant", m.delta);
            else if (m.type === "session.delegation.created") review(m.delegation.id);
            else if (m.type === "session.paused") c.asleep = true;
            else if (m.type === "session.resumed") { c.asleep = false; c.forget?.(); }  // what changed meanwhile was not sent
            else if (m.type === "session.closed" && call === c) stop({ expired: "The live session reached its time limit. Start voice again to carry on.", content: "The live session was ended by the provider's safety filter." }[m.reason] || "The live session ended.");
          });
        });
        started.catch(() => {});
        pc.addEventListener("connectionstatechange", () => { if (pc.connectionState === "failed" && link === mine && call === c) stop("The connection was lost. Start voice again to carry on."); });
        await pc.setLocalDescription(await pc.createOffer());
        if (pc.iceGatheringState !== "complete") await Promise.race([new Promise((r) => pc.addEventListener("icegatheringstatechange", () => pc.iceGatheringState === "complete" && r())), wait(4000)]);
        const answer = await ask("live", { sdp: pc.localDescription.sdp, state, look: look() });
        if (answer.error) throw new Error(answer.error);
        await pc.setRemoteDescription({ type: "answer", sdp: answer.sdp });
        await started;
      } catch (e) { mine.close(); throw e; }
      if (call !== c || (mine.standby && c.sound > asked)) return mine.close();  // someone spoke meanwhile: the session they spoke to stays
      const old = link;
      link = mine; c.asleep = mine.standby; c.sound = Date.now();  // the quiet is counted anew, or a check-in would be cut off
      if (old) { old.close(); play(mine.stream); }
    };
    const swap = async (state) => {
      if (c.swapping) return;
      c.swapping = true;
      try { await join(state); } catch { c.stay = true; }  // the session in use goes on; do not try again and again
      c.swapping = false;
    };
    await join("");
    if (call !== c) return;
    watch(c, { background: (t) => c.asleep || send("session.thinking.append", t), nudge: (t) => (link.standby ? swap("nudge") : send("session.instructions.append", t)) });
    doze(c, () => link.standby || c.stay || swap("sleep"), () => {});
  }
  const hear = (c, role, text) => {
    const other = role === "user" ? "assistant" : "user";
    if (!c.said[role]) c.at[role] = Date.now();
    if (c.said[other] && Date.now() - c.at[other] > 700) { c.turns.push({ role: other, text: c.said[other].trim() }); c.said[other] = ""; }
    c.said[role] += text; c.at[role] = c.quiet = Date.now(); c.nudged = false;
  };
  // What is on their screen: sent once they stop typing, only the part that changed. And a nudge after a long silence.
  function watch(c, tell) {
    let seen = val("code"), result = val("run_output"), drawn = val("diagram_xml"), last = seen, lastDrawn = drawn, changed = 0, work = null;
    const timer = setInterval(async () => {
      keep(c);
      if (c.turns.length) ask("say");
      const code = val("code"), diagram = val("diagram_xml"), now = Date.now();
      if (code !== last || diagram !== lastDrawn) { last = code; lastDrawn = diagram; changed = c.quiet = now; c.nudged = false; }
      if (changed && now - changed > 3000 && (code !== seen || diagram !== drawn)) {
        seen = code; drawn = diagram; changed = 0;
        const r = await ask("look");
        if (r.work && call === c) { tell.background("The candidate's editor changed. Background only, do not comment unless it matters now.\n" + difference(work, r.work)); work = r.work; }
      }
      const out = val("run_output");
      if (out && out !== result) { result = out; c.quiet = now; tell.background("The candidate just ran their code. The app shows them: " + out.slice(0, 700)); }
      if (now - c.quiet > 90000 && !c.nudged && !c.muted) { c.nudged = true; tell.nudge("The candidate has been silent and has not typed for a while. Check in now with one short, courteous sentence, then wait."); }
    }, 1000);
    c.stops.push(() => clearInterval(timer));
    c.forget = () => { seen = drawn = work = null; result = ""; changed = 1; };  // a session that takes over is told again what is on the screen
  }

  // ---------- live, through the relay ----------
  const RATE = 24000;
  // The microphone as 16-bit 24 kHz sound, 40 ms at a time. It runs beside the page, so a busy page does not chop up your voice.
  const TAP = `registerProcessor("tap", class extends AudioWorkletProcessor {
    constructor() { super(); this.out = new Int16Array(960); this.n = 0; this.at = 0; this.sum = 0; this.count = 0; }
    process([[input]]) {
      if (!input) return true;
      const step = sampleRate / ${RATE};
      for (const v of input) {
        this.sum += v; this.count++; this.at++;
        if (this.at < step) continue;
        this.at -= step;
        this.out[this.n++] = Math.max(-1, Math.min(1, this.sum / this.count)) * 32767; this.sum = this.count = 0;
        if (this.n === 960) { this.port.postMessage(this.out.slice().buffer); this.n = 0; }
      }
      return true;
    }
  });`;
  async function relayed(c) {
    const answer = await ask("live", { sdp: "", look: look() });
    if (answer.error) throw new Error(answer.error);
    if (call !== c) return;
    const room = context(), node = c.out = analyser(), ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/voice/live?ticket=${encodeURIComponent(answer.ticket)}`);
    node.connect(room.destination);
    ws.binaryType = "arraybuffer";
    const send = (m) => { if (ws.readyState === 1) ws.send(JSON.stringify(m)); };
    let playing = [], next = 0;
    const hush = () => { playing.forEach((p) => { try { p.stop(); } catch {} }); playing = []; next = 0; };
    const play = (bytes) => {
      const pcm = new Int16Array(bytes), buffer = room.createBuffer(1, pcm.length, RATE), to = buffer.getChannelData(0), src = room.createBufferSource();
      for (let i = 0; i < pcm.length; i++) to[i] = pcm[i] / 32768;
      src.buffer = buffer; src.connect(node); src.onended = () => { playing = playing.filter((p) => p !== src); };
      next = Math.max(next, room.currentTime + 0.05); src.start(next); next += buffer.duration;
      playing.push(src);
    };
    const review = async (id) => {
      c.thinking = (c.thinking || 0) + 1;
      keep(c, true);
      const r = await ask("review");
      c.thinking--;
      if (call === c) send({ id, result: r.text || "The check could not be done. Ask the candidate to walk through an example instead." });
    };
    c.stops.push(() => { hush(); ws.close(); node.disconnect(); });
    const started = new Promise((ok, no) => {
      setTimeout(() => no(new Error("The live session did not start in time. Try again, or use step-by-step voice.")), 30000);
      ws.onmessage = ({ data }) => {
        if (call !== c) return;
        if (typeof data !== "string") return play(data);
        const m = JSON.parse(data);
        if (m.t === "ready") ok();
        else if (m.t === "hear") hear(c, m.role, m.text);
        else if (m.t === "stop") hush();
        else if (m.t === "review") review(m.id);
        else if (m.t === "end") c.ready ? stop(m.text) : no(new Error(m.text));
      };
      ws.onclose = (e) => {
        const text = e.code === 4409 ? "Voice was started in another tab." : "The connection was lost. Start voice again to carry on.";
        if (call === c) c.ready ? stop(text) : no(new Error(text));
      };
    });
    started.catch(() => {});
    const url = URL.createObjectURL(new Blob([TAP], { type: "text/javascript" }));
    await room.audioWorklet.addModule(url).catch(() => {});  // a second call finds it registered already
    URL.revokeObjectURL(url);
    await started;
    const tap = new AudioWorkletNode(room, "tap", { numberOfOutputs: 0 }), mic = room.createMediaStreamSource(c.mic);
    let recent = [];  // the last second and a half while paused, so that the words that end the pause are not lost
    tap.port.onmessage = ({ data }) => { if (c.asleep) { recent.push(data); if (recent.length > 38) recent.shift(); } else if (ws.readyState === 1) ws.send(data); };
    const wake = () => { c.asleep = false; recent.splice(0).forEach((data) => { if (ws.readyState === 1) ws.send(data); }); };
    mic.connect(tap);
    c.stops.push(() => { mic.disconnect(); tap.port.onmessage = null; });
    watch(c, { background: (note) => send({ note, speak: false }), nudge: (note) => { send({ note, speak: true }); if (c.asleep) { recent = []; wake(); } c.sound = Date.now(); } });
    doze(c, () => { c.asleep = true; send({ sleep: true }); c.forget(); }, wake);
  }
  // the changed lines with a little around them, small enough for one background update
  function difference(before, after) {
    const MAX = 1500;
    if (after.length <= MAX) return after;
    const a = (before || "").split("\n"), b = after.split("\n");
    let top = 0, end = 0;
    while (top < b.length && a[top] === b[top]) top++;
    while (end < b.length - top && a[a.length - 1 - end] === b[b.length - 1 - end]) end++;
    return `(lines ${Math.max(1, top - 2)} to ${b.length - end + 3} of ${b.length}; delegate to read all of it)\n` + b.slice(Math.max(0, top - 3), b.length - end + 3).join("\n").slice(0, MAX);
  }

  // ---------- step by step ----------
  // A silence of END ms sends what you just said to be turned into text, and the words then decide how long to wait for more (voiceText.patience).
  // So the text is usually there before the wait is over, and going on after a pause only adds to it. A recording of LONGEST ms is sent as well.
  const LATE = 0.6, END = 700, LONGEST = 240000;
  const MURMUR = /^((mm+|mhm|hm+|uh huh|yeah|yes|yep|okay|ok|right|sure|i see|got it)[\s,.!-]*)+$/i;  // said while the other one talks, it means: go on
  // Firefox (160 and later) listens on the computer itself, and has to be asked once for the language it needs. "": nothing to do, "local": ready, "none": it could not.
  async function languagePack() {
    if (!Recognition.available || !Recognition.install) return "";
    const has = (processLocally) => Recognition.available({ langs: [LANG], processLocally }).catch(() => "unavailable");
    if ((await has(false)) === "available") return "";
    const here = await has(true);
    if (here === "unavailable" || here === "available") return here === "available" ? "local" : "";  // some browsers say unavailable and still listen: trying tells
    return (await Recognition.install({ langs: [LANG], processLocally: true }).catch(() => false)) ? "local" : "none";
  }
  async function steps(c) {
    if (!options) await load();
    const inBrowser = using("listen").provider === "browser", { patience, unecho } = voiceText;
    // A speech service refused: carry on with the browser's own speech for that half instead of going silent, or with typing when it has none.
    const fallback = async (half, message) => {
      if (call !== c || c.typed && forced[half]) return;
      if (forced[half] || !window.speechSynthesis) { if (c.mic) type(c, `${message} You can type meanwhile.`); else c.note = message; return; }
      const name = offer(half)?.name;
      const left = mouth.left();
      stop(); forced = { ...forced, [half]: true }; await start("steps", null, left);
      if (call) call.note = `${message} ${call.note || `This call goes on with your browser's own ${half === "speak" ? "voice" : "speech recognition"}${name ? ` instead of ${name}` : ""}.`}`;  // its own note: what the browser needs first
    };
    const mouth = speaker(c, fallback);
    c.words = () => mouth.saying();
    const queue = [];  // what you said, as text, and not sent yet
    let ended = 0, over = 0, voiced = 0, sent = 0, text = () => "";
    c.pace = 0;
    c.unsent = () => [...queue, text()].filter((x) => x && !x.startsWith("(no answer")).join(" ").trim();
    const take = (heard, own) => {
      const words = unecho(heard, own);
      if (!/[\p{L}\p{N}]/u.test(words) || (own.trim() && MURMUR.test(words))) return false;
      queue.push(words); c.caption = c.unsent(); c.note = ""; mouth.hush();  // a reply to less than this is out of date
      return true;
    };

    // --- by a speech service: record what is loud enough, and send it off
    let speaking = 0, quietSince = 0, under = false, recorder = null, last = Promise.resolve(), tap = null;
    const mime = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find((m) => window.MediaRecorder?.isTypeSupported(m)) || "";
    const record = () => {
      const parts = [], before = last, from = Date.now(), r = recorder = new MediaRecorder(tap.stream, { mimeType: mime, audioBitsPerSecond: 32000 });
      let done;
      last = new Promise((ok) => { done = ok; });  // two pieces may be on their way together: they are taken in the order they were said
      r.ondataavailable = (e) => parts.push(e.data);
      r.onstop = async () => {
        if (call !== c || r.dropped) return done();
        const seconds = (Date.now() - from) / 1000, echo = mouth.saying(from - LATE * 1000, true), sound = new Blob(parts, { type: mime.split(";")[0] });
        const read = async () => {
          const res = await listenTo(sound), out = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(out.error || "Your speech could not be turned into text.");
          return out.text || "";
        };
        try {
          const heard = await read().catch(async () => { await wait(500); return read(); });  // once more: these words cannot be said again
          await before;
          if (call !== c) return;
          c.heard += seconds;
          if (!take(heard, echo) && !mouth.saying(r.until - 700) && !queue.length)  // speech that went on after the voice was not only the voice
            c.note = "That was not clear. Could you say it again?";
        } catch (e) { fallback("listen", e.message); } finally { c.thinking--; done(); }
      };
      r.start();
    };
    const finish = (drop) => { if (recorder?.state === "recording") { recorder.dropped = drop; recorder.until = quietSince || Date.now(); if (!drop) c.thinking = (c.thinking || 0) + 1; recorder.stop(); } recorder = null; ended = quietSince || Date.now(); speaking = quietSince = over = 0; };

    // --- by the browser: it gives words while you talk, some of them not certain yet
    let closing = 0, deaf = 0, since = 0, finishWords = () => {};
    const ears = () => {
      const rec = new Recognition(), track = c.mic.getAudioTracks()[0];
      let words = "", rough = "", taint = null, failed = 0, tracked = true;  // tracked: it is given our microphone, from which this page's own voice is taken out, where the browser can do that
      text = () => (words + rough).trim();
      Object.assign(rec, { continuous: true, interimResults: true, lang: LANG });
      if ("unspokenPunctuation" in rec) rec.unspokenPunctuation = true;  // a full stop tells that a thought is finished
      if (c.local) rec.processLocally = true;
      const begin = () => {
        if (call !== c || c.typed) return;
        try { tracked ? rec.start(track) : rec.start(); } catch (e) { if (tracked && e.name !== "InvalidStateError") { tracked = false; begin(); } }
      };
      const giveUp = (why) => { rec.onend = null; rec.abort(); const said = c.unsent(); queue.length = 0; text = () => ""; type(c, `${why} Type your answers instead, or stop voice and choose a speech service.`); if (said) put("msg", said); };
      rec.onresult = (e) => {
        if (c.muted) return;
        const now = mouth.saying();
        if (now) taint = { until: e.results.length - 1, text: now };  // these results can hold its own words, also once it is silent
        rough = ""; deaf = failed = 0;
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const said = unecho(e.results[i][0].transcript, now || (taint && i <= taint.until ? taint.text : ""));
          if (said) e.results[i].isFinal ? (words += said + " ") : (rough += said + " ");
        }
        if (mouth.busy()) {
          if (MURMUR.test(text())) { words = rough = ""; return; }
          if (text().split(/\s+/).length >= 3 || /^(wait|stop|no|sorry|hold on)\b/i.test(text())) mouth.hush();  // you interrupted
        }
        if (text()) { since = Date.now(); c.caption = c.unsent(); c.note = ""; }
      };
      finishWords = () => { words += rough; rough = ""; const all = words.trim(); words = ""; closing = 0; if (all) queue.push(all); };
      rec.onend = () => { words += rough; rough = ""; taint = null; closing = 0; setTimeout(begin, failed * 400); };  // browsers stop it after a while; what was not certain yet is kept
      rec.onerror = (e) => {
        if (e.error === "no-speech" || e.error === "aborted") return;
        if (e.error === "language-not-supported" && rec.lang !== "en-US") rec.lang = "en-US";
        else if (e.error === "audio-capture" && tracked) tracked = false;
        else if (e.error === "not-allowed" || e.error === "service-not-allowed") giveUp("Your browser refused speech recognition.");
        else if (++failed >= 3) giveUp("Your browser's speech recognition is not answering. Chrome and Edge need an internet connection for it.");
      };
      c.still = () => { if (tracked) { tracked = false; rec.abort(); } else c.note = "Your microphone works, but the browser returns no words. You can stop voice and choose a speech service, or type."; };
      c.settle = () => { if (!rough) return finishWords(); if (!closing) { closing = Date.now(); rec.stop(); } else if (Date.now() - closing > 1000) finishWords(); };  // asks for the last words first
      begin();
      c.stops.push(() => { rec.onend = null; rec.abort(); });
    };

    const timer = setInterval(() => {
      if (c.typed || !c.mic) return;
      const now = Date.now(), busy = mouth.busy();
      const loud = loudNow(c, busy);
      over = loud ? Math.min(12, over + 1) : Math.max(0, over - 0.5);  // speech dips between syllables, so a quiet moment only takes half a step back
      const heard = loud && over >= 3;
      if (heard) { c.nudged = false; if (!busy) voiced = now; }
      if (busy || heard) c.quiet = now;
      if (heard && !busy && now - sent < 4000 && !mouth.begun()) { c.pace = Math.min(1500, c.pace + 600); sent = 0; }  // it took your pause for the end: wait a little longer from now on
      if (busy && over >= 8 && !mouth.ownVoice) mouth.hush();  // about half a second of clear, close speech: you interrupted
      if (inBrowser) {
        if (heard && !busy && ++deaf > 100) { deaf = 0; c.still?.(); }  // five seconds of speech without a word
        if (text()) { const quiet = now - Math.min(Math.max(since, voiced), since + 3000); if (quiet > patience(c.unsent()) + c.pace) { ended = now - quiet; c.settle(); } }
      } else if (!speaking && over >= (busy ? 8 : 3)) { speaking = now; quietSince = 0; under = busy && mouth.ownVoice; record(); }
      else if (speaking) {
        if (loud) quietSince = 0; else quietSince ||= now;
        if ((quietSince && now - quietSince > END) || now - speaking > LONGEST) finish(false);
      }
      if (!busy) under = false;  // recorded while the browser's voice spoke, which the microphone may hear: the words tell whose they are, and until then it goes on
      c.talking = (!!speaking && !under) || !!c.thinking || !!text();  // still being said, or being turned into text: no reply starts now
      c.holding = !!queue.length;
      if (queue.length && !mouth.writing() && !c.talking && !heard && now - ended > patience(queue.join(" ")) + c.pace && !$("send_btn")?.disabled) {  // what you added while it was thinking goes out together
        mouth.expect(); c.quiet = sent = now;
        put("msg", queue.splice(0).join(" "));
        setTimeout(() => $("send_btn")?.click(), 30);
      }
      if (now - c.quiet > 120000 && !c.nudged && !c.muted && !busy) { c.nudged = true; queue.push("(no answer for two minutes)"); }
    }, 50);
    let code = val("code");
    const typing = setInterval(() => { if (val("code") !== code) { code = val("code"); c.quiet = Date.now(); } }, 1000);
    c.stops.push(() => { clearInterval(timer); clearInterval(typing); finish(true); mouth.hush(); });
    if (c.left) mouth.say(c.left.text);
    else {
      const hi = await ask("hello", { look: look() }, 8000);  // the server knows whether they have met
      if (call !== c) return;
      mouth.say(hi.text || "I'm here. Go ahead whenever you are ready.");
    }
    if (c.typed) return;
    if (inBrowser) {
      const open = (pack) => {
        if (call !== c) return;
        if (pack === "none") return type(c, "Your browser could not get what it needs to turn speech into text. Type your answers, or stop voice and choose a speech service.");
        if (c.typed) { c.typed = false; c.note = ""; ["data-typed", "data-script"].forEach((x) => document.body.removeAttribute(x)); }
        c.local = pack === "local";
        ears();
      };
      const pack = await Promise.race([c.pack, wait(1500).then(() => "late")]);
      if (pack !== "late") return open(pack);
      const mic = c.mic; c.mic = null; type(c, "Your browser is getting what it needs to turn speech into text on this computer, once. Allow it if it asks. Type meanwhile: the call switches to your voice by itself. If that takes too long, stop voice and choose a speech service."); c.mic = mic;
      c.pack.then(open);
      return;
    }
    // The microphone, a little late: recording starts when speech is noticed, and still catches its first syllable.
    const late = context().createDelay(1);
    tap = context().createMediaStreamDestination(); late.delayTime.value = LATE;
    context().createMediaStreamSource(c.mic).connect(late).connect(tap);
    c.onmute = () => finish(false);
  }

  // The two speech services: through this app, or straight to the user's own server (then it needs to allow this page: CORS).
  const direct = (path, init) => fetch(`${own.url.replace(/\/+$/, "")}/audio/${path}`, { method: "POST", ...init }).catch(() => { throw new Error("Your speech server did not answer. Check that it is running and that it allows this site (CORS)."); });
  const listenTo = (blob) => {
    if (using("listen").provider !== "own") return fetch("/voice/transcribe", { method: "POST", credentials: "same-origin", headers: { "Content-Type": blob.type }, body: blob });
    const form = new FormData();
    form.append("file", blob, "speech." + (blob.type.split("/")[1] || "webm")); form.append("model", using("listen").model || "whisper-1");
    return direct("transcriptions", { body: form });
  };
  const readAloud = (text, signal) => using("speak").provider !== "own" ? fetch("/voice/speak", { method: "POST", signal, credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) })
    : direct("speech", { signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model: using("speak").model || "tts-1", input: text, voice: "alloy", response_format: "mp3" }) });

  // Voices for the browser's speech: the one you picked, else the best one installed here (the default can be robotic or break up).
  const englishVoices = () => voiceText.english(window.speechSynthesis?.getVoices() || [], LANG);
  const browserVoice = (offline) => {
    const all = englishVoices(), mine = localStorage.getItem("voice_name");
    if (offline) return all.find((v) => v.localService) || null;
    return all.find((v) => v.name === mine) || all.find((v) => voiceText.rank(v) < 7) || null;
  };
  window.speechSynthesis?.getVoices();  // the list loads on first asking

  // Reads replies aloud. The reply is still being written while its first sentences are already spoken, and a service's sound plays while it is still arriving.
  function speaker(c, fallback) {
    const ready = [];           // pieces to say, each with its sound on the way
    let playing = null, id = c.left ? c.left.id : JSON.parse(val("speech") || "{}").id, at = c.left?.at || 0, asked = 0, done = c.left?.done ?? true, run = 0, known = new Set(), begun = true, seen = "", offline = false;
    const errors = () => [...document.querySelectorAll(".toast-body.error .toast-message-text")];  // an error stays on screen until it is closed, so older ones are left out
    const room = context(), node = analyser();
    const press = room.createDynamicsCompressor(), boost = room.createGain();  // speech services differ in loudness: even it out, then lift it
    boost.gain.value = 1.6;
    node.connect(press).connect(boost).connect(room.destination);
    c.out = node;
    const inBrowser = using("speak").provider === "browser", piece = new RegExp(`[^]{1,${using("speak").limit}}(?=\\s|$)|[^]{1,${using("speak").limit}}`, "g");
    let lines = [];  // what is being said, and was a moment ago: the microphone may hear it
    const saying = (from = Date.now() - 1500, tail = false) => { lines = lines.filter((x) => !x.until || Date.now() - x.until < LONGEST + 60000); return voiceText.saidSince(lines, from, tail); };

    // The sound of one piece as it arrives: raw 24 kHz pieces from most services, or one finished file.
    const fetchAudio = (text) => {
      const s = { parts: [], length: 0, done: false, error: null, stop: new AbortController() };
      const add = (buffer) => { s.parts.push(buffer); s.length += buffer.duration; };
      (async () => {
        const r = await readAloud(text, s.stop.signal);
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "The reply could not be read aloud.");
        if (!(r.headers.get("content-type") || "").startsWith("audio/pcm")) return add(await room.decodeAudioData(await r.arrayBuffer()));
        const from = r.body.getReader();
        let rest = new Uint8Array(0);
        for (;;) {
          const { done, value } = await from.read(), all = new Uint8Array(rest.length + (value?.length || 0));
          all.set(rest); if (value) all.set(value, rest.length);
          const whole = done || all.length >= 4800 ? all.length - (all.length % 2) : 0;  // a tenth of a second at least, and never half a sample
          if (whole) { const pcm = new Int16Array(all.buffer, 0, whole / 2), buffer = room.createBuffer(1, pcm.length, RATE), to = buffer.getChannelData(0); for (let i = 0; i < pcm.length; i++) to[i] = pcm[i] / 32768; add(buffer); }
          rest = all.slice(whole);
          if (done) return;
        }
      })().catch((e) => { s.error = e; }).finally(() => { s.done = true; });
      return s;
    };
    const say = (text) => {
      const said = voiceText.aloud(text);
      for (const p of inBrowser ? voiceText.phrases(said, voiceText.natural(browserVoice(offline) || { name: "" })) : (said.match(piece) || []).map((x) => ({ text: x, gap: 120 }))) {
        if (!/[\p{L}\p{N}]/u.test(p.text)) continue;
        c.spoken += p.text.length;
        ready.push({ ...p, sound: inBrowser ? null : fetchAudio(p.text) });
      }
      next();
    };
    const next = async () => {
      if (playing || !ready.length || call !== c) return;
      const mine = run, p = ready.shift(), me = playing = { on: false, text: p.text, left: () => Infinity, sources: [] }, here = () => mine === run && call === c;
      const line = { text: p.text, until: 0 };
      let ended = false;  // the safety timer below may fire after the voice has already said it is done
      const end = (gap = p.gap) => { if (ended) return; ended = true; line.until = Date.now(); if (!p.sound?.error) me.text = ""; if (here()) setTimeout(() => { if (playing === me) { playing = null; next(); } }, gap); };
      me.end = () => end(0);
      while (c.talking && here()) await wait(30);  // you went on: let you finish first
      if (!here()) return;
      if (inBrowser) {
        const utter = () => {
          const u = me.voice = new SpeechSynthesisUtterance(p.text), voice = browserVoice(offline);
          let started = false;
          if (voice) u.voice = voice;
          u.lang = voice?.lang || "en-US"; u.rate = p.rate; u.pitch = p.pitch;
          const plain = () => { if (me.voice !== u || ended || !here()) return; offline = true; me.voice = null; speechSynthesis.cancel(); utter(); };  // an online voice that does not come: one of this computer, for the rest of the call
          const online = voice && !voice.localService && englishVoices().some((v) => v.localService);
          u.onstart = () => { started = true; };
          u.onboundary = () => { c.beat = performance.now(); };
          u.onend = () => { if (me.voice === u) end(); };
          u.onerror = (e) => { if (me.voice !== u) return; online && !started && !["interrupted", "canceled"].includes(e.error) ? plain() : end(); };
          if (online) setTimeout(() => { if (!started) plain(); }, 2500);
          speechSynthesis.speak(u);
        };
        me.on = begun = true; me.left = () => 0; lines.push(line);
        utter();
        setTimeout(end, 6000 + p.text.length * 120);  // some browsers forget to say that they are done
        return;
      }
      const s = p.sound;
      let i = 0, until = 0;
      me.left = () => (s.done ? Math.max(0, until - room.currentTime) + s.parts.slice(i).reduce((sum, b) => sum + b.duration, 0) : Infinity);
      while (here()) {
        if (i < s.parts.length && (i || s.done || s.length > 0.2)) {  // a fifth of a second in hand, so that a slow moment is not heard
          const src = room.createBufferSource(), buffer = s.parts[i++];
          src.buffer = buffer; src.connect(node); me.sources.push(src);
          until = Math.max(until, room.currentTime + 0.02); src.start(until); until += buffer.duration;
          if (!me.on) { me.on = begun = true; lines.push(line); }
        } else if (s.done && i >= s.parts.length) break;
        else await wait(15);
      }
      while (here() && room.currentTime < until) await wait(15);
      if (!here()) return;
      end();
      if (s.error) fallback("speak", s.error.message);
    };
    const hush = () => {
      run++; hushed = !!asked || !done; c.cut = true;
      ready.splice(0).forEach((p) => p.sound?.stop.abort());
      if (inBrowser) speechSynthesis.cancel();
      playing?.sources.forEach((x) => { try { x.stop(); } catch {} });
      lines.forEach((x) => { x.until ||= Date.now(); });
      playing = null;
    };
    let hushed = false;
    const timer = setInterval(() => {
      const raw = val("speech");
      if (raw === seen && !asked && done) return;
      let m; try { m = JSON.parse(raw || "{}"); } catch { return; }
      const failed = asked && errors().find((e) => !known.has(e));  // the chat model refused: say so instead of waiting for a reply
      const broken = asked && Date.now() - asked > 1500 && [...document.querySelectorAll('#chat [data-testid="status-tracker"]')].some((e) => e.textContent.trim() === "Error");  // some failures only mark the chat
      if (failed || broken) { asked = 0; done = true; c.note = failed ? `Your chat model did not answer: ${failed.textContent.trim().slice(0, 200)}` : "Your chat model did not answer. Check its key on the Models page, then say that again."; }
      if (asked && Date.now() - asked > 90000) { asked = 0; done = true; c.note = "The reply did not arrive. Please say that again."; }
      seen = raw;
      if (!m.id) return;
      if (m.id !== id) { if (!asked) hush(); hushed = hushed && !!asked; id = m.id; at = 0; done = false; asked = 0; }  // not asked for: you typed, and what was still being read is out of date
      if (done) return;
      if (c.example !== id && m.text.includes("```")) { c.example = id; if (!document.body.hasAttribute("data-script")) transcript(); }  // it says that there is an example in the chat: show it, once, so that it can be closed again
      const rest = m.text.slice(at), cut = voiceText.ready(rest, { first: !at, dry: !ready.length && (!playing || playing.left() < 1.6), done: m.done });
      if (cut) { if (!hushed) say(rest.slice(0, cut)); at += cut; }
      if (m.done) { done = true; hushed = false; }
    }, 40);
    c.stops.push(() => { clearInterval(timer); hush(); });
    // a browser voice cannot be measured, so its words, or failing that a rhythm, move the picture
    c.speaking = () => (!inBrowser || !playing?.on || playing.voice === null ? 0 : performance.now() - (c.beat || -1e9) < 900 ? 0.05 + 0.1 * Math.exp(-(performance.now() - c.beat) / 160) : 0.07 + 0.05 * Math.abs(Math.sin(performance.now() / 170) * Math.sin(performance.now() / 430)));
    // for the call that takes over: what was not said to the end, and how far a reply that is still being written was read
    const left = () => ({ id, at, done: done || hushed, text: [playing?.text, ...ready.map((p) => p.text)].filter(Boolean).join(" ") });
    c.waiting = () => ready.length > 0 || !!playing && !playing.on;  // words without their sound yet
    return { say, hush, saying, left, ownVoice: inBrowser, begun: () => begun, busy: () => !!playing?.on, writing: () => !!asked || !done, expect: () => { asked = Date.now(); known = new Set(errors()); hushed = begun = false; } };
  }

  // ---------- the stage ----------
  const MIC = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.500 11a6.500 6.500 0 0 0 13 0M12 17.500V21"/></svg>';
  function drawStage(message) {
    const intro = meeting(), host = $(intro ? "intro_call" : "voice_host");
    if (!host) return;
    $(intro ? "voice_host" : "intro_call")?.replaceChildren();  // one stage at a time
    if (call) {
      host.innerHTML = `<div id="voice_stage" data-state="connecting">${intro ? "" : '<canvas aria-hidden="true"></canvas>'}` + '<div class="vs-line"><b role="status"></b><span class="vs-cost"></span></div>' +
        `<div class="vs-acts"><button type="button" data-voice="mute" aria-pressed="false">Mute</button><button type="button" data-voice="hangup">Stop voice</button></div><button type="button" class="vs-script" data-voice="script" aria-pressed="false">Show transcript</button><p class="vs-said" hidden></p><p class="vs-note" role="alert" hidden></p></div>`;
      requestAnimationFrame(paint);
    } else {
      const open = val("session_state") === "active" && !options?.guest;
      host.innerHTML = (message ? '<p class="vs-note" role="alert"></p>' : "") + (open ? `<button type="button" class="vs-talk" data-voice="choose">${MIC}<span>${intro ? "Talk" : practice() ? "Talk to your teacher" : "Talk to the interviewer"}</span></button>` : "");
      if (message) host.querySelector(".vs-note").textContent = message;
    }
  }
  // The transcript, under the picture: that slides up to make room, and back to the middle. Also with a click on the picture.
  function transcript() {
    const canvas = document.querySelector("#panel_chat #voice_stage canvas"), b = document.querySelector("#panel_chat .vs-script");
    if (!canvas || !call || call.typed) return;
    const was = canvas.getBoundingClientRect(), on = document.body.toggleAttribute("data-script");
    b.setAttribute("aria-pressed", String(on)); b.textContent = on ? "Hide transcript" : "Show transcript";
    const lines = document.querySelector("#chat .bubble-wrap");
    if (on && lines) lines.scrollTop = lines.scrollHeight;  // at what was said last
    const now = canvas.getBoundingClientRect(), down = was.top + was.height / 2 - now.top - now.height / 2;
    if (now.height && !matchMedia("(prefers-reduced-motion: reduce)").matches) canvas.animate([{ transform: `translateY(${down}px) scale(${was.height / now.height})` }, { transform: "none" }], { duration: 350, easing: "cubic-bezier(.22, 1, .36, 1)" });
  }
  document.addEventListener("click", (e) => { if (e.target.matches?.("#panel_chat #voice_stage canvas")) transcript(); });
  const WORDS = { connecting: () => "Connecting", speaking: () => `${who()} is speaking`, hearing: () => "Listening to you", listening: () => (call?.typed ? "Your turn. Type your answer" : "Your turn. Go ahead"), thinking: () => (practice() ? "Thinking" : "Considering your answer"), muted: () => "You are muted", resting: () => "Paused while you work. Just start talking" };
  let ai = 0, me = 0, frame = 0;
  function paint(t) {
    const c = call, stage = $("voice_stage"), canvas = stage?.querySelector("canvas") || meeting() && $("intro_look");
    if (!c || !canvas) return;
    requestAnimationFrame(paint);
    const own = c.speaking?.() || 0, loud = own || level(c.out), mic = c.muted || c.typed || !c.mic ? 0 : level(c.in);
    if (c.cut) { ai = 0; c.cut = false; }  // stopped short: the picture stops with it
    ai += (loud - ai) * (loud > ai ? 0.5 : 0.08);
    me += (mic - me) * (mic > me ? 0.5 : 0.08);
    const state = !c.ready ? "connecting" : ai > 0.006 ? "speaking" : c.muted ? "muted" : me > Math.max(0.012, c.floor * 3) || (c.talking || c.holding) && !c.typed ? "hearing" : (c.engine === "steps" ? replying() || c.waiting?.() : c.thinking) ? "thinking" : c.asleep ? "resting" : "listening";
    if (state !== c.state || !stage.dataset.set) {
      if (state !== "listening" || !c.since || t - c.since > 350) { c.state = stage.dataset.state = state; stage.dataset.set = 1; stage.querySelector("b").textContent = WORDS[state](); c.since = 0; } else c.since ||= t;
    }
    if (state !== "listening") c.since = t;
    const button = stage.querySelector("[data-voice=mute]");
    if (button.hidden !== !!c.typed) button.hidden = stage.querySelector(".vs-script").hidden = !!c.typed;
    if ((button.getAttribute("aria-pressed") === "true") !== !!c.muted) { button.setAttribute("aria-pressed", String(!!c.muted)); button.textContent = c.muted ? "Unmute" : "Mute"; }
    if (!c.tick || t - c.tick > 500) {
      if (c.engine === "live" && c.ready && c.tick) c.spent = (c.spent || 0) + (t - c.tick) / 60000 * (c.asleep ? idle() : minute("live"));
      c.tick = t;
      const s = c.ready ? (Date.now() - c.began) / 1000 : 0;
      const spent = c.engine === "live" ? c.spent || 0 : c.heard / 60 * minute("listen") + c.spoken / 900 * minute("speak");
      stage.querySelector(".vs-cost").title = MAY_DIFFER;
      stage.querySelector(".vs-cost").textContent = `${clock(s)} · ${(c.engine === "live" ? minute("live") : (c.typed ? 0 : minute("listen")) + minute("speak")) ? money(spent) : "voice is free"}`;
      const note = stage.querySelector(".vs-note");
      note.hidden = !c.note; note.textContent = c.note;
      const said = stage.querySelector(".vs-said");  // what was understood, so you can tell that you are being heard
      said.hidden = !c.caption; said.textContent = c.caption ? `You: ${c.caption.slice(-160)}` : "";
    }
    if (state !== "speaking" && state !== "hearing" && ++frame % 2) return;  // slow states do not need every frame
    let freq = null;
    if (state === "speaking" && c.out && !own) { freq = new Uint8Array(c.out.frequencyBinCount); c.out.getByteFrequencyData(freq); }
    if (state === "speaking") {  // a feeling lasts a few seconds longer than the words it came from
      const feels = voiceText.mood(c.words ? c.words() : c.said.assistant.slice(-120));
      if (feels !== "calm") { c.mood = feels; c.felt = t; }
    }
    voiceLook.draw(canvas, { look: look(), state, mood: t - c.felt < 5000 ? c.mood : "calm", t, voice: ai * 7, mic: me * 9, freq });
  }
  const replying = () => { try { const m = JSON.parse(val("speech") || "{}"); return document.querySelector("#chat .generating, #chat .pending") || (m.id && !m.done); } catch { return false; } };

  // ---------- the buttons ----------
  const post = async (path, body) => {
    const r = await fetch(path, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }), out = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(out.error || "That could not be saved. Try again.");
    options = out;
  };
  const PRIVATE = "On a Gemini key without billing, Google limits use per day and may use what you say to improve its products, so leave out private details.";
  const LABEL = { live: "Voice model", listen: "Turns your speech into text", speak: "Reads the answers aloud" };
  const voicePicker = () => {
    const all = englishVoices(), mine = browserVoice()?.name || "";
    return all.length ? `<div class="vd-row"><select data-voice-name aria-label="Voice">${mine ? "" : '<option value="">Browser default</option>'}${all.map((v) => `<option value="${text(v.name)}"${v.name === mine ? " selected" : ""}>${text(v.name)} (${text(v.lang)}${v.localService ? "" : ", online"})</option>`).join("")}</select><button type="button" data-hear>Hear it</button></div><p class="vd-hint">These come from your computer and browser. Premium or enhanced voices sound the most natural; a speech service sounds better still.</p>` : "";
  };
  const keyForm = (o) => (options.can_save ? `<form class="vd-row" data-key="${o.id}"><input type="password" aria-label="${text(o.name)} API key" placeholder="Paste your ${text(o.name)} API key" autocomplete="off" required minlength="8"><button type="submit">Save key</button></form><p class="vd-hint">Stored encrypted, and also used for ${text(o.name)} chat models. You can remove it on the Models page.</p>` : `<p class="vd-hint">Set ${text(o.env)} in .env, then restart the app.</p>`);
  const estimate = () => {
    const engine = ENGINE[tier], speech = cost(engine), chat = options.brain_cost == null ? null : chatCost(engine);
    const total = speech + (chat || 0), plus = chat == null ? ", plus your chat model" : "";
    return total < 0.005 ? (plus ? "Speech is free, you pay for your chat model only" : "$0") : `About $${Math.max(0.01, total).toFixed(2)} for 45 minutes${plus || ", chat model included"}`;
  };
  let rekey = "";  // the part whose saved key is being replaced
  // One part of a voice: who does it, with which model, and a place for the key when there is none yet.
  const part = (half) => {
    const u = options[half], o = offer(half), offers = u.offers, listed = ["browser", "own"].includes(u.provider) ? [] : o?.models || [];
    return `<div class="vd-part" data-half="${half}"><label for="vd_${half}">${LABEL[half]}</label><div class="vd-row"><select id="vd_${half}" data-provider>${offers.map((x) => `<option value="${x.id}"${x.id === u.provider ? " selected" : ""}>${text(x.name)}${x.key ? "" : " (needs a key)"}</option>`).join("")}</select>` +
      (["browser", "server"].includes(u.provider) ? "" : `<input id="vd_${half}_model" data-model aria-label="Model" value="${text(u.model || listed[0] || "")}" placeholder="Model name"${listed.length ? ` list="vd_${half}_list"` : ""} spellcheck="false" autocomplete="off">` +
        (listed.length ? `<datalist id="vd_${half}_list">${listed.map((m) => `<option value="${text(m)}"></option>`).join("")}</datalist>` : "")) + (options.can_save && o?.key && o.env ? `<button type="button" data-rekey aria-expanded="${rekey === half}">${rekey === half ? "Keep key" : "Change key"}</button>` : "") + "</div>" +
      (u.provider === "browser" && half === "speak" ? voicePicker() : "") +
      (u.provider === "browser" && half === "listen" && !Recognition ? '<p class="vd-hint">This browser cannot turn speech into text. You can still start: you type, and the replies are read aloud. To talk, pick a speech service here, or use Chrome, Edge or Safari.</p>' : "") +
      (u.provider === "own" ? `<div class="vd-row"><input data-url type="url" aria-label="Address of your speech server" value="${text(own.url)}" placeholder="http://localhost:8000/v1" spellcheck="false"></div><p class="vd-hint">Any server with OpenAI-style /audio addresses. Your browser talks to it directly, so it has to allow this site (CORS).</p>` : "") +
      (o && (!o.key || rekey === half) ? keyForm(o)
        : u.no ? `<p class="vd-no" role="alert">${text(u.no)}</p>` : "") + "</div>";
  };
  const chooser = async () => {
    await load();
    forced = {};
    const d = document.createElement("dialog"), them = practice() ? "teacher" : "interviewer";
    const before = tier;
    let busy = false, wrong = "", going = false;
    rekey = "";
    d.className = "voice-dialog list-dialog";
    d.setAttribute("aria-label", `Talk to your ${them}`);
    let shown = "";  // what the dialog shows now: drawing the same thing again must not touch the page
    const draw = () => {
      if (options.guest) { d.innerHTML = `<h3>Talk to your ${them}</h3><p class="vd-lead">Sign in to talk. Voice runs on your own API keys, or on your browser.</p><div class="vd-acts"><button type="button" data-close>Close</button></div>`; return; }
      const engine = ENGINE[tier], no = why(engine), google = engine === "steps" && using("listen").provider === "browser" && Recognition && !/firefox/i.test(navigator.userAgent);  // Firefox does it on the computer itself
      const next = `<h3>Talk to your ${them}</h3><p class="vd-lead">While you talk, the chat is closed: it is just the two of you. Stop voice at any time to type again.</p>` +
        `<fieldset class="vp"><legend class="vp-legend">Ways to talk</legend>${Object.keys(ENGINE).map((id) => `<label class="vp-card" data-engine="${ENGINE[id]}"><input type="radio" name="voice_now" value="${id}"${id === tier ? " checked" : ""}>${face(id)}</label>`).join("")}</fieldset>` +
        (options.mute ? `<p class="vd-note">${text(options.brain.split(" · ").pop())} thinks and writes the replies, but it cannot listen or speak. Choose who does that below.</p>` : "") +
        `<div class="vd-parts">${engine === "live" ? part("live") : part("listen") + part("speak")}${`<p class="vd-hint">${engine === "live" ? `When it needs to check your code it asks your chat model: ${text(options.brain)}. While you work in silence the voice is paused, so you pay little or nothing for it.${using("live").provider === "gemini" ? ` ${PRIVATE}` : ""}` : `The answers come from your chat model: ${text(options.brain)}.${["listen", "speak"].some((h) => using(h).provider === "gemini") ? ` ${PRIVATE}` : ""}`} ${practice() ? "" : "Change it on the Models page."}</p>`}</div>` +
        `<p class="vd-cost">${estimate()}<span>${MAY_DIFFER} Your audio is never stored.${google ? " In Chrome, the browser sends your speech to Google to turn it into text." : ""}</span></p>` +
        `<label class="vd-keep"><input type="checkbox" data-keep${keeping() ? " checked" : ""}${options.keep ? " disabled" : ""}><span>Use this for the whole interview<small>${options.keep ? "Always on: change it on the Models page." : "If you stop the call, Talk starts again without asking."}</small></span></label>` +
        voiceLook.tiles("call", look()) +
        `${wrong ? `<p class="vd-no" role="alert">${text(wrong)}</p>` : ""}<div class="vd-acts"><button type="button" data-close>Cancel</button><button type="button" class="go" data-go>Start talking</button></div>`;
      if (next !== shown) { shown = next; d.innerHTML = next; }
      const go = d.querySelector("[data-go]");
      if (go) go.disabled = !!(no || busy);  // set apart from the markup, so waiting for the server never redraws the dialog
    };
    const save = async (path, body) => {
      const on = document.activeElement, at = on?.matches("[data-model]") ? "" : on?.id;  // a model box lets go: given the focus again it would empty itself
      if (!at) on?.blur?.();
      if (path === "/voice/choose") {  // the new choice shows at once; the server's answer follows and only changes what differs
        const u = options[body.half], o = u.offers.find((x) => x.id === body.provider);
        if (o) Object.assign(u, { provider: o.id, model: body.model || o.models[0] || "", no: "" });
      }
      busy = true; wrong = ""; rekey = ""; draw(); if (at) document.getElementById(at)?.focus();
      try { await post(path, body); } catch (e) { wrong = e.message; await load(); }  // the server refused: show what it really has
      busy = false; draw(); if (at) document.getElementById(at)?.focus();
    };
    // Budget: a speech service instead of the browser, the cheapest one there is a key for. Once only: after that, what you pick stays.
    const fit = async () => {
      if (options.guest || tier === "premium" || localStorage.getItem("voice_fit")) return;
      const all = ["listen", "speak"], to = {};
      if (all.every((half) => options[half].provider === "browser")) {
        const both = options.listen.offers.filter((o) => o.minute).map((o) => ({ ...o, sum: 20 * o.minute + 10 * options.speak.offers.find((x) => x.id === o.id).minute }));
        const best = both.sort((a, b) => b.key - a.key || a.sum - b.sum)[0];
        if (best.key) to.listen = to.speak = best.id;  // without a key the browser's own speech works right away
      }
      for (const half in to) await save("/voice/choose", { half, provider: to[half], model: "" });
      localStorage.setItem("voice_fit", "1");
    };
    draw();
    fit();
    window.speechSynthesis?.addEventListener("voiceschanged", draw);  // some browsers list their voices late
    document.body.appendChild(d);
    d.addEventListener("close", () => { if (!going) tier = before; window.speechSynthesis?.removeEventListener("voiceschanged", draw); window.speechSynthesis?.cancel(); d.remove(); });
    // A model box with a list shows only the names that match what is in it: empty while it has the focus, so the whole list opens, and put back if nothing was chosen.
    d.addEventListener("focusin", (e) => { const t = e.target; if (t.matches?.("input[data-model][list]")) { t.dataset.was = t.value; t.placeholder = t.value; t.value = ""; } });
    d.addEventListener("focusout", (e) => { const t = e.target; if (t.matches?.("input[data-model][list]") && !t.value.trim()) t.value = t.dataset.was || ""; });
    d.addEventListener("change", (e) => {
      const t = e.target, half = t.closest("[data-half]")?.dataset.half;
      if (t.name === "voice_now") { tier = t.value; wrong = ""; draw(); d.querySelector("input:checked").focus(); fit(); }
      else if (t.matches("[data-keep]")) { const ref = val("attempt_ref"); t.checked && ref ? sessionStorage.setItem("voice_keep", ref) : sessionStorage.removeItem("voice_keep"); }
      else if (t.matches("[data-voice-name]")) localStorage.setItem("voice_name", t.value);
      else if (t.matches("[data-provider]")) save("/voice/choose", { half, provider: t.value, model: "" });
      else if (t.matches("[data-model]")) save("/voice/choose", { half, provider: options[half].provider, model: t.value });
      else if (t.matches("[data-url]")) { own.url = /^https?:\/\/[^\s]+$/.test(t.value.trim()) ? t.value.trim() : ""; draw(); }
    });
    d.addEventListener("submit", (e) => { e.preventDefault(); save("/voice/key", { provider: e.target.dataset.key, key: e.target.querySelector("input").value }); });
    d.addEventListener("click", async (e) => {
      if (e.target === d || e.target.closest("[data-close]")) return d.close();
      if (e.target.closest("[data-rekey]")) {
        const half = e.target.closest("[data-half]").dataset.half;
        rekey = rekey === half ? "" : half; draw();
        return d.querySelector(`[data-half=${half}] ${rekey ? "[data-key] input" : "[data-rekey]"}`).focus();
      }
      if (e.target.closest("[data-hear]")) {
        const voice = browserVoice();
        speechSynthesis.cancel();
        for (const p of voiceText.phrases("Okay, that makes sense. So what is the time complexity of your approach?", voiceText.natural(voice || { name: "" }))) {
        const u = new SpeechSynthesisUtterance(p.text);
        if (voice) u.voice = voice;
        u.rate = p.rate; u.pitch = p.pitch; speechSynthesis.speak(u); }
        return;
      }
      if (!e.target.closest("[data-go]") || busy) return;
      going = true; localStorage.setItem("voice", tier);
      d.close();
      const off = practice() && $("teach_toggle")?.querySelector("input:not(:checked)");
      if (off) { off.click(); for (let i = 0; i < 40 && $("send_btn")?.disabled; i++) await wait(100); }  // the teacher was switched off: asking to talk switches it on
      start(ENGINE[tier]);
    });
    d.showModal();
    d.querySelector("input:checked")?.focus();  // a dialog puts the focus on its first card otherwise
  };
  document.addEventListener("click", async (e) => {
    const b = e.target.closest?.("[data-voice]");
    if (b) {
      if (b.dataset.voice === "choose") {
        await load();  // asked once for the whole interview (the box in the chooser), or always (Models page): start with the last choice, if it still works
        const engine = ENGINE[tier];
        if (!options.guest && keeping() && localStorage.getItem("voice") && !why(engine)) { forced = {}; start(engine); } else chooser();
      }
      else if (b.dataset.voice === "mute" && call?.mic) mute(call);
      else if (b.dataset.voice === "hangup") stop();
      else if (b.dataset.voice === "script") { transcript(); }
    }
  });
  // Leaving the problem while words are still on their way: hand them over first, then let the click through. The call goes on in the next problem, but not in a build round (.to-build): its interviewer has left.
  document.addEventListener("click", async (e) => {
    const b = e.target.closest?.("#end_btn, #next_btn, #exit_btn, #review_btn, #intro_go");
    if (!b || !call || b.dataset.through) return;
    e.preventDefault(); e.stopImmediatePropagation();
    const c = call;
    if (b.id === "review_btn") { keep(c, true); if (c.turns.length) await Promise.race([ask("say"), wait(5000)]); }
    else { rejoin = (b.id === "intro_go" || b.id === "next_btn" && !b.classList.contains("to-build")) && c.engine; stop(); await Promise.race([line, wait(5000)]); }
    b.dataset.through = 1; b.click(); delete b.dataset.through;
  }, true);
  let was = "", drawn = null;
  const building = () => !!document.querySelector('#panel_chat [aria-label$=" Assistant"]');  // as in style.css: the interviewer has left, whichever way the round began
  setInterval(async () => {
    if (building()) { rejoin = false; if (call) stop(); }
    if (location.hash !== "#session") rejoin = false;  // the move failed and the interview was left: another one does not start with a call
    const pick = $("voice_pick"), looks = $("voice_looks");
    if (looks && !looks.firstChild) looks.innerHTML = voiceLook.tiles("page");
    voiceLook.preview();
    if (pick && pick !== drawn) { drawn = pick; drawPicker(); if (!options) { await load(); drawPicker(); } }
    if (call?.ready && practice() && $("teach_toggle")?.querySelector("input:not(:checked)")) stop("AI teaching was switched off.");
    const host = $(meeting() ? "intro_call" : "voice_host"), state = val("session_state") + "|" + val("attempt_ref") + "|" + val("session_mode") + "|" + meeting();
    if (!host || (state === was && host.dataset.on)) return;
    host.dataset.on = 1; was = state;
    if (val("session_state") !== "active") { if (call) stop(); else drawStage(); return; }
    if (!options) await load();
    if (!val("attempt_ref")) { was = ""; return; }
    if (rejoin) start(rejoin);
    else if (!call) drawStage();
  }, 300);
  addEventListener("pagehide", () => call && stop());
})();
