"use strict";
// Shows that something is happening whenever an action takes more than a moment, and ignores a second press meanwhile.
// Loaded before app.js, whose helper h it uses once running.
const busyNow = new Set();
let busyBox, busyTimer, busyEnd, pressed = null, touched = Date.now();
/** Call this when work starts. It returns the function to call when the work is done. say is what to tell the user. */
function busy(say = "") {
  const work = { say, since: Date.now() };
  busyNow.add(work); drawBusy();
  return () => { busyNow.delete(work); clearTimeout(busyEnd); busyEnd = setTimeout(drawBusy, 120); }; // the next step may start right away
}
function drawBusy() {
  clearTimeout(busyTimer);
  const now = Date.now(), all = [...busyNow], due = (w) => w.since + (w.say ? 250 : 700);
  document.documentElement.classList.toggle("waiting", all.length > 0);
  busyBox ||= h("div", { id: "busy", role: "status", popover: "manual" }, h("span", { className: "spin", "aria-hidden": "true" }), h("span", {}));
  if (!busyBox.isConnected) document.body.append(busyBox);
  const shown = all.filter((w) => due(w) <= now), told = shown.findLast((w) => w.say) || shown[0], open = busyBox.matches(":popover-open");
  if (told) {
    const text = told.say || "Working…", long = now - told.since > 8000 ? " This can take a while." : "";
    if (busyBox.lastChild.textContent !== text + long) busyBox.lastChild.textContent = text + long;
    if (open && $("dialog").open !== busyBox.over) busyBox.hidePopover(); // a window that opened since would cover it
    if (!busyBox.matches(":popover-open")) { busyBox.over = $("dialog").open; busyBox.showPopover(); }
  } else if (open) busyBox.hidePopover();
  if (all.length) busyTimer = setTimeout(drawBusy, 250);
}
document.addEventListener("click", (e) => {
  touched = Date.now();
  const button = e.target.closest?.("button");
  if (button?.getAttribute("aria-busy") === "true") { e.preventDefault(); e.stopImmediatePropagation(); return; }
  pressed = button; setTimeout(() => { pressed = null; });
}, true);
for (const what of ["change", "keydown"]) document.addEventListener(what, () => { touched = Date.now(); }, true);
/** Marks the button that was just pressed until the work is done. */
async function holding(work) {
  const button = pressed;
  button?.setAttribute("aria-busy", "true");
  try { return await work(); } finally { button?.removeAttribute("aria-busy"); }
}
