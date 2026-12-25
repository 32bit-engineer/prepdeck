// Countdown for timed interviews. The server writes the deadline (epoch seconds) into #deadline; at zero we press Finish, or in a Build with AI interview the button to its next round.
(() => {
  let fired = "";
  setInterval(() => {
    const value = document.querySelector("#deadline textarea")?.value || "";
    const el = document.getElementById("interview_timer");
    if (!el) return;
    if (el.hidden !== !value) el.hidden = !value;
    if (!value) return;
    const left = Math.max(0, Math.round(parseFloat(value) - Date.now() / 1000));
    const h = Math.floor(left / 3600), m = String(Math.floor(left / 60) % 60).padStart(2, "0"), s = String(left % 60).padStart(2, "0");
    const text = left ? (h ? h + ":" : "") + m + ":" + s : "Time is up";
    if (el.textContent !== text) el.textContent = text;
    el.dataset.tone = left <= 60 ? "bad" : left <= 300 ? "warn" : "ok";
    if (!left && fired !== value) {
      const b = document.querySelector("#next_btn:is(.to-build, .to-review):not(.hidden)") || document.getElementById("end_btn");
      if (b && !b.disabled) { fired = value; b.click(); }
    }
  }, 500);
})();
