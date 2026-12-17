// Countdown for timed interviews. The server writes the deadline (epoch seconds) into #deadline; at zero we press Finish.
(() => {
  let fired = "";
  setInterval(() => {
    const value = document.querySelector("#deadline textarea")?.value || "";
    let el = document.getElementById("interview_timer");
    if (!value) { el?.remove(); return; }
    if (!el) {
      el = document.createElement("div");
      el.id = "interview_timer";
      el.setAttribute("role", "timer");
      document.body.appendChild(el);
    }
    const left = Math.max(0, Math.round(parseFloat(value) - Date.now() / 1000));
    const h = Math.floor(left / 3600), m = String(Math.floor(left / 60) % 60).padStart(2, "0"), s = String(left % 60).padStart(2, "0");
    el.textContent = left ? (h ? h + ":" : "") + m + ":" + s : "Time is up";
    el.dataset.tone = left <= 60 ? "bad" : left <= 300 ? "warn" : "ok";
    if (!left && fired !== value) {
      const b = document.getElementById("end_btn");
      if (b && !b.disabled) { fired = value; b.click(); }
    }
  }, 500);
})();
