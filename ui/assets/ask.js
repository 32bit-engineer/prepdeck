// One question before anything that cannot be taken back. window.ask({ title, text, yes, danger }) resolves to true or false.
// Buttons in ASK are asked about when a person presses them; a script pressing one (the clock running out) is not.
(() => {
  let box = null, opened = 0;
  window.ask = ({ title, text, yes, no = "Cancel", danger = false }) => new Promise((done) => {
    if (!box) {
      box = document.createElement("dialog");
      box.className = "ask";
      box.setAttribute("aria-labelledby", "ask_title");
      box.innerHTML = '<h3 id="ask_title"></h3><p></p><form method="dialog"><button value="" autofocus></button><button value="yes"></button></form>';
      box.addEventListener("click", (e) => { if (e.target === box) box.close(""); });
      // the second click of a double click lands on the question it opened, and would answer it unread
      box.addEventListener("click", (e) => { if (Date.now() - opened < 400) { e.stopImmediatePropagation(); e.preventDefault(); } }, true);
      document.body.appendChild(box);
    }
    const [n, y] = box.querySelectorAll("button");
    box.querySelector("h3").textContent = title;
    box.querySelector("p").textContent = text;
    n.textContent = no; y.textContent = yes;
    y.className = danger ? "stop confirm" : "primary"; n.className = "secondary";
    box.returnValue = "";
    box.onclose = () => done(box.returnValue === "yes");
    box.showModal();
    opened = Date.now();
  });
  // press a button for the person who just said yes: busy.js and the guards take it as their own click
  window.press = (b) => { window.sure = b; b.click(); window.sure = null; };
  const ASK = {
    reset_btn: { title: "Start over?", text: "Your code is replaced with the starter code.", yes: "Reset code", danger: true },
    clear_chat: { title: "Reset the chat?", yes: "Reset chat", danger: true, get text() {
      return value("session_mode") === "practice" ? "The conversation is deleted and your teacher forgets it. Your code stays."
        : "The conversation is deleted, the interviewer forgets it, and it is not graded. Your code stays, and any clock keeps running."; } },
    end_btn: { title: "End the interview?", text: "It is graded now, with what you have written so far. You cannot continue it afterwards.", yes: "End and grade" },
    get next_btn() {
      if (document.querySelector("#next_btn.to-review")) return { title: "Go to the review?", text: "Your code is handed in as it is now, and you cannot change it any more. The interviewer comes back with questions about it.", yes: "Hand in my code" };
      return document.querySelector("#next_btn.to-build") ? { title: "Go to the build round?", text: "The interviewer leaves and you cannot come back to this conversation. Your code opens, and a new clock starts.", yes: "Start building" }
        : { title: "Go to the next problem?", text: "You cannot come back to this one. Your work on it is saved and graded at the end.", yes: "Next problem" };
    },
    reset_go: { title: "Delete what you ticked?", text: "This cannot be undone.", yes: "Delete for good", danger: true },
    server_remove: { title: "Remove your server?", text: "Its address, key and headers are deleted. You would have to enter them again.", yes: "Remove server", danger: true },
    delete_post: { title: "Delete your post?", text: "It disappears for everyone. This cannot be undone.", yes: "Delete post", danger: true },
  };
  const value = (id) => document.querySelector(`#${id} textarea`)?.value;
  const ofData = (b) => {
    if (b.dataset.confirm) return { title: b.dataset.ask || `${b.textContent.trim()}?`, text: "This cannot be undone.", yes: b.textContent.trim(), danger: true };
    const running = ["starting", "active", "grading"].includes(value("session_state")) && value("session_mode") !== "practice";
    return b.dataset.guard && running && { title: "Leave your interview?", text: "It stays open, and its clock keeps running. You can continue it from the Interview page.", yes: "Leave" };
  };
  window.addEventListener("click", async (e) => {  // on window, so it comes before every other listener
    const b = e.target.closest?.("button, a[data-guard]"), q = b && (ASK[b.id] || ofData(b));
    if (e.detail > 1 && b?.closest("#accept_btn, #decline_btn")) { e.stopImmediatePropagation(); e.preventDefault(); return; }  // a double click answers one proposal, not the next one too
    if (!q || !e.isTrusted || b.disabled || (b.tagName === "A" && (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey))) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    if (!await window.ask(q)) return;
    b.dataset.armed = 1;  // bridge.js: already asked
    window.press(b);
    delete b.dataset.armed;
  }, true);
})();
