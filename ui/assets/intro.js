// The introduction before a graded interview (api/intro.py): the animated interviewer, one line of large text, and a way to answer.
// It shows what is in the chat, which is out of sight meanwhile, and answers through it: so typing, voice calls and a reload work here as they do there.
// The server says where it is in #intro_state ("open", "ready", or "" without one); routing.js puts that on the body as data-intro, and the style sheet does the rest.
(() => {
  const $ = (id) => document.getElementById(id);
  const val = (id) => document.querySelector(`#${id} textarea`)?.value ?? "";
  const stage = () => document.body.dataset.intro || "";
  const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
  const set = (el, words) => { if (el && el.textContent !== words) el.textContent = words; };
  const NO_ANSWER = "I could not reach your interviewer just now. You can begin whenever you like.";
  let was = "", said = "", until = 0, running = false, frames = 0, sent = -1e9;

  // The last thing each side said. A reply can be several bubbles; before the first answer there is only the welcome, which a voice call says once more.
  function talk() {
    const all = [...document.querySelectorAll("#chat :is([data-testid=user], [data-testid=bot])")], at = all.findLastIndex((x) => x.dataset.testid === "user");
    const reply = all.slice(at + 1).map(text).filter(Boolean), heard = document.querySelector("#intro .vs-said:not([hidden])")?.textContent;
    return { you: heard || (at < 0 ? "" : `You: ${text(all[at])}`), words: at < 0 ? reply.at(-1) || "" : reply.join(" "), answered: at >= 0 };
  }
  const waiting = () => !!$("send_btn")?.disabled;

  function draw() {
    const { you, words, answered } = talk(), line = $("intro_words"), call = document.body.dataset.voice;
    set($("intro_you"), you);
    const quiet = !words && answered && (waiting() ? "Considering your answer" : !call && stage() === "ready" ? NO_ANSWER : "");
    line.classList.toggle("wait", quiet === "Considering your answer");
    line.setAttribute("aria-busy", String(waiting()));  // a screen reader hears the whole reply once, not every few words of it
    if (words || quiet) set(line, words || quiet);
    line.toggleAttribute("data-long", line.textContent.length > 180);
    if (words && words !== said) {  // the picture talks for about as long as somebody would need to say it
      const now = performance.now(), more = words.length - (words.startsWith(said) ? said.length : 0);
      until = Math.min(now + 6000, Math.max(now, until) + 45 * more);
      said = words;
    }
    $("intro_send").disabled = waiting();
  }

  // Without a call the picture follows the text; in a call voice.js draws it, from the sound.
  function frame(t) {
    const canvas = $("intro_look");
    if (!stage() || !canvas) { running = false; return; }
    requestAnimationFrame(frame);
    if (document.body.dataset.voice) return;
    const state = waiting() && $("intro_words").classList.contains("wait") ? "thinking" : t < until ? "speaking" : "listening";
    if (state !== "speaking" && ++frames % 2) return;
    voiceLook.draw(canvas, { look: voiceLook.chosen("dots"), state, mood: t < until + 5000 ? voiceText.mood(said) : "calm", t, voice: 0.55 + 0.35 * Math.sin(t / 130) * Math.sin(t / 310) });
  }

  const send = () => {
    const field = $("intro_answer"), answer = field.value.trim(), box = document.querySelector("#msg textarea");
    if (!answer || waiting() || !box) return;
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(box, answer);
    box.dispatchEvent(new Event("input", { bubbles: true }));
    field.value = "";
    field.focus();
    sent = performance.now();
    setTimeout(() => $("send_btn").click(), 30);
  };
  // The workspace has been loading behind this all along; the loader covers what is left of it.
  const begin = () => {
    window.cover(() => !stage() && !val("intro_state") && window.editorReady(), { word: "Loading", now: true });
    setTimeout(() => $("intro_go").click(), Math.max(0, sent + 1000 - performance.now()));  // the reply to an answer sent just now has to begin before it can be cut off
  };
  document.addEventListener("click", (e) => {
    if (e.target.closest?.("#intro_send")) send();
    else if (e.target.closest?.("[data-intro-go]")) begin();
  });
  document.addEventListener("keydown", (e) => {
    if (e.target.id !== "intro_answer" || e.key !== "Enter" || e.shiftKey || e.isComposing) return;
    e.preventDefault();
    send();
  });

  const phone = () => document.documentElement.hasAttribute("data-phone");
  setInterval(() => {
    const now = stage();
    if (now && $("intro_look")) {
      draw();
      if (!running) { running = true; requestAnimationFrame(frame); }
    }
    if (now === was) return;
    if (now === "open" && !phone()) $("intro_answer")?.focus();  // on a phone the keyboard would cover the welcome
    else if (now === "ready") $("intro_ready")?.focus();
    else if (!now && location.hash === "#session" && val("session_state") === "active") {  // it is over: on to where the work is
      said = ""; until = 0;
      if (!phone()) (document.querySelector("#next_btn.to-build") ? document.querySelector("#msg textarea") : document.querySelector("#monaco textarea, #monaco .native-edit-context"))?.focus();
    }
    was = now;
  }, 100);
})();
