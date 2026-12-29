"use strict";
// How titles are drawn, remembered in this browser. Rows and posters each keep their own sizes.
// Each size is [smallest, largest, usual] in pixels. A cover is measured by its width.
const SIZES = { rows: { cover: [30, 200, 36], text: [12, 30, 15] }, posters: { cover: [120, 400, 165], text: [12, 30, 15] } };
const look = (() => {
  const old = { large: ["rows", 80, 21], posters: ["posters", 165, 15], huge: ["posters", 230, 18] }, raw = localStorage.getItem("look");
  let saved = {};
  if (old[raw]) saved = { mode: old[raw][0], [old[raw][0]]: { cover: old[raw][1], text: old[raw][2] } };
  else try { saved = JSON.parse(raw) || {}; } catch { /* start with the usual sizes */ }
  const out = { mode: saved.mode === "posters" ? "posters" : "rows" };
  for (const [mode, sizes] of Object.entries(SIZES)) {
    out[mode] = {};
    for (const [what, [min, max, usual]] of Object.entries(sizes)) out[mode][what] = Math.min(max, Math.max(min, +saved[mode]?.[what] || usual));
  }
  return out;
})();
const asCards = () => look.mode === "posters";
/** Whether covers are drawn large enough to need the sharper picture. */
const sharpCovers = () => look[look.mode].cover * Math.min(devicePixelRatio, 2) > 130;

/** Sizes for a panel this wide. foot is the height that a poster's buttons need. */
function layout(width, foot, plain) {
  const { cover: wanted, text } = plain ? { cover: 36, text: 15 } : look[look.mode], sub = Math.max(11, Math.round(text * 0.87));
  const lines = Math.ceil(text * 1.4) + Math.ceil(sub * 1.4);
  if (plain || !asCards()) {
    const cover = Math.min(wanted, Math.round(width * 0.4) || wanted);
    return { cards: false, cover, text, sub, cols: 1, left: 0, width, height: Math.max(Math.round(cover * 1.5) + 10, lines + 14, 50) };
  }
  const cover = Math.min(wanted, Math.max(80, width - 24)), card = cover + 24, cols = Math.max(1, Math.floor(width / card));
  return { cards: true, cover, text, sub, cols, left: Math.max(0, Math.floor((width - cols * card) / 2)), width: card, height: Math.round(cover * 1.5) + lines + 36 + foot };
}

/** The view controls. They sit right above the titles on every screen that shows them. rows returns what to redraw. */
function viewBar(rows) {
  const box = h("div", { className: "view", role: "group", "aria-label": "View" });
  const changed = () => { localStorage.setItem("look", JSON.stringify(look)); rows()?.relook(); };
  const slider = (what, name) => {
    const [min, max] = SIZES[look.mode][what];
    return h("label", {}, name, h("input", { type: "range", min, max, value: look[look.mode][what], "aria-label": `${name} size`, title: `${name} size`,
      oninput: (e) => { look[look.mode][what] = +e.target.value; changed(); } }));
  };
  const draw = () => box.replaceChildren(h("div", { className: "tabs" }, ...[["rows", "Rows"], ["posters", "Posters"]].map(([mode, name]) =>
    h("button", { "aria-pressed": String(look.mode === mode), onclick: () => { look.mode = mode; draw(); changed(); box.querySelector("[aria-pressed=true]").focus(); } }, name))),
  slider("cover", "Covers"), slider("text", "Text"));
  draw();
  return box;
}
