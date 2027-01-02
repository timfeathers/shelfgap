"use strict";
// Dragging playlists and collections to folders, from the side panel or a folder's page. This uses the pointer instead of the
// browser's own dragging, because Firefox doesn't let you drag from a button. On touch screens a finger scrolls, as always.
const DG = { from: null, lists: null, x: 0, y: 0, ghost: null, spots: null, over: null, timer: 0 };
const picks = new Set(); // what you chose in the side panel with Ctrl or Shift, by id
let pickedLast = null;
const listById = (id) => everyList().find((l) => listId(l) === id);
/** A click on a list in the side panel. Ctrl adds it to the chosen ones, Shift adds all up to it. */
function sideClick(e, l) {
  const id = listId(l);
  if (e.ctrlKey || e.metaKey) { picks.has(id) ? picks.delete(id) : picks.add(id); pickedLast = id; return drawSide(); }
  if (e.shiftKey && pickedLast) {
    const all = [...document.querySelectorAll("#lists [data-drag]")].map((x) => x.dataset.drag), a = all.indexOf(pickedLast), b = all.indexOf(id);
    if (a >= 0) for (const x of all.slice(Math.min(a, b), Math.max(a, b) + 1)) picks.add(x);
    getSelection().removeAllRanges(); return drawSide();
  }
  picks.clear(); pickedLast = id; openList(l);
}
function dragStart() {
  const id = DG.from.dataset.drag, side = !!DG.from.closest("#lists"), group = side ? picks : F.picked;
  DG.lists = (group.has(id) ? [...group] : [id]).map(listById).filter(Boolean);
  if (!DG.lists.length) return dragEnd();
  DG.folders = byFolder(DG.lists).map(([f]) => f);
  document.body.classList.add("dragging"); getSelection().removeAllRanges();
  DG.ghost = h("div", { className: "ghost", "aria-hidden": "true" }, DG.lists.length === 1 ? DG.lists[0].title : plural(DG.lists.length, "list")); document.body.append(DG.ghost);
  // The heading and the other folders may be scrolled away, so these stand at the top of the panel meanwhile.
  DG.spots = h("div", { className: "spots", style: `height:${$("lists").offsetTop}px` }, DG.folders.some(Boolean) && h("div", { "data-drop": "" }, MAIN), h("div", { "data-drop-new": "" }, "＋ New folder")); $("side").append(DG.spots);
  DG.timer = setInterval(() => { // near the top or bottom the side panel scrolls along
    const nav = $("lists"), b = nav.getBoundingClientRect();
    if (DG.x < b.left || DG.x > b.right) return;
    const d = DG.y < b.top ? 0 : DG.y < b.top + 40 ? -12 : DG.y > b.bottom - 40 ? 12 : 0; if (d) { nav.scrollTop += d; dragOver(); }
  }, 30);
}
/** The folder under the pointer: its name, "" for the lists without one, or null. */
function dragOver() {
  DG.ghost.style.transform = `translate(${DG.x + 12}px, ${DG.y + 8}px)`;
  const at = document.elementFromPoint(DG.x, DG.y)?.closest("#side [data-drop], #side [data-drop-new]");
  const over = !at ? null : "dropNew" in at.dataset ? { fresh: true } : { folder: at.dataset.drop };
  DG.over = over && (over.fresh || DG.folders.some((f) => f !== over.folder)) ? over : null;
  for (const x of document.querySelectorAll(".drop")) x.classList.remove("drop");
  if (!DG.over) return;
  const mark = over.fresh ? [at] : [...document.querySelectorAll(over.folder ? "#lists .dir" : "#lists h3[data-drop], .spots [data-drop]")].filter((x) => x.dataset.drop === over.folder);
  for (const x of mark) x.classList.add("drop");
}
function dragEnd(drop) {
  const { lists, over } = DG;
  clearInterval(DG.timer); DG.ghost?.remove(); DG.spots?.remove(); document.body.classList.remove("dragging");
  for (const x of document.querySelectorAll(".drop")) x.classList.remove("drop");
  Object.assign(DG, { from: null, lists: null, ghost: null, over: null });
  if (!drop || !over || !lists) return;
  picks.clear();
  if (over.fresh) newFolder("", lists); else putIn(lists.filter((l) => folderFor(l) !== over.folder), over.folder);
}
document.addEventListener("pointerdown", (e) => {
  if (e.button || e.pointerType === "touch" || e.ctrlKey || e.metaKey || e.shiftKey) return;
  const from = e.target.closest?.("[data-drag]");
  if (from && !e.target.closest("input, label")) Object.assign(DG, { from, x: e.clientX, y: e.clientY });
});
document.addEventListener("pointermove", (e) => {
  if (!DG.from) return;
  if (!DG.lists) {
    if (!e.buttons) { DG.from = null; return; }
    if (Math.hypot(e.clientX - DG.x, e.clientY - DG.y) < 6) return;
    dragStart(); if (!DG.lists) return;
  }
  e.preventDefault(); DG.x = e.clientX; DG.y = e.clientY; dragOver();
});
document.addEventListener("pointerup", () => {
  if (!DG.lists) { DG.from = null; return; }
  const stop = (e) => { e.preventDefault(); e.stopImmediatePropagation(); }; // letting go isn't a click
  window.addEventListener("click", stop, { capture: true, once: true }); setTimeout(() => window.removeEventListener("click", stop, { capture: true }));
  dragEnd(true);
});
document.addEventListener("pointercancel", () => dragEnd());
window.addEventListener("blur", () => { if (DG.lists) dragEnd(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { if (DG.lists) dragEnd(); else if (picks.size) { picks.clear(); drawSide(); } } });
