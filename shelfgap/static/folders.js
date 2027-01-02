"use strict";
// Folders for playlists, collections and kept lists.
const F = { folder: null, q: "", show: "", picked: new Set() };
const folders = () => Object.keys(S.folders).sort((a, b) => order.compare(a, b));
/** The folder you put it in, or else that of the kept list it was made from. */
const folderFor = (l) => S.placed[listId(l)] ?? madeFrom().get(listId(l)) ?? "";
/** The folder of the kept list that each was made from. One made from many lists, such as a top 100 of a folder, isn't in any.
 Two are fine, because a list that was imported twice counts as two. The server has the same rule. */
function madeFrom() {
  const from = new Map();
  for (const c of S.charts) for (const x of c.lists) { const id = listId(x); from.has(id) ? from.get(id).push(c.folder) : from.set(id, [c.folder]); }
  return new Map([...from].map(([id, f]) => [id, f.length < 3 && new Set(f).size === 1 ? f[0] : ""]));
}
/** Playlists and collections by folder: [[folder, lists], ...], those without one last. */
function byFolder(lists) {
  const from = madeFrom(), out = new Map();
  for (const l of lists) { const id = listId(l), f = S.placed[id] ?? from.get(id) ?? ""; if (!out.has(f)) out.set(f, []); out.get(f).push(l); }
  return sorted([...out]);
}
const sorted = (groups) => groups.sort(([a], [b]) => !a - !b || order.compare(a, b));
/** Folders without a playlist or collection, as byFolder gives them. */
const bareFolders = () => { const used = new Set(byFolder(everyList()).map(([f]) => f)); return folders().filter((f) => !used.has(f)).map((f) => [f, []]); };
const listId = (l) => `${l.kind}/${l.key}`;

const whatIs = (l) => (l.kind === "playlist" ? "Playlist" : `Collection in ${S.sections.find((s) => s.id === l.section)?.title || "a library"}`);
const sizeOf = (l) => (l.smart ? "smart" : plural(l.count, l.kind === "playlist" ? "video" : "title"));

/** One folder and the playlists and collections in it. */
let folderRows;
function showFolder(folder, at = 0) {
  if (!S.folders[folder]) return showLibrary();
  if (F.folder !== folder) Object.assign(F, { folder, q: "", show: "" });
  S.view = { name: "folder" }; S.target = null; document.body.classList.remove("show-side");
  drawSide();
  const all = (byFolder(everyList()).find(([f]) => f === folder) || [, []])[1], keeps = S.charts.filter((c) => c.folder === folder).length;
  F.picked = new Set([...F.picked].filter((id) => all.some((l) => listId(l) === id)));
  const visible = () => { const q = fold(F.q); return all.filter((l) => (!F.show || away(l) === (F.show === "not")) && (!q || (" " + fold(l.title)).includes(" " + q))); }, chosen = () => all.filter((l) => F.picked.has(listId(l)));
  const tick = (list, on) => { for (const l of list) on ? F.picked.add(listId(l)) : F.picked.delete(listId(l)); rows.paint(); say(); };
  const rows = folderRows = new Rows((x) => h("div", { "data-drag": listId(x), className: "row" + (F.picked.has(listId(x)) ? " on" : "") }, h("label", {}, h("input", { type: "checkbox", checked: F.picked.has(listId(x)), "aria-label": `Choose ${x.title}`, "data-f": "c" + listId(x), onchange: (e) => tick([x], e.target.checked) })),
    h("div", { className: "what" }, h("button", { className: "t", "data-f": "k" + listId(x), onclick: () => openList(x) }, x.title), h("div", { className: "s" }, plexMark(x), `${whatIs(x)} · ${sizeOf(x)}`))), { plain: true });
  const note = h("span", { className: "grow soft" }), out = h("button", { onclick: () => putIn(chosen(), "") }, "Move to main list"), move = h("button", { onclick: () => moveLists(chosen()) }, "Move…");
  const into = h("button", { onclick: () => attempt(() => setInPlex(chosen(), true)) }, "Put in Plex"), from = h("button", { title: "Shelfgap keeps the lists, so you can put them back later", onclick: () => attempt(() => setInPlex(chosen(), false)) }, "Take out of Plex");
  const say = () => { const n = chosen().length; note.textContent = n ? `${plural(n, "list")} chosen` : ""; move.disabled = out.disabled = !n; into.hidden = !chosen().some(away); from.hidden = !chosen().some((l) => !away(l) && !l.smart); };
  const add = () => h("button", { className: "primary", onclick: () => addLists(folder) }, "Add lists"), none = h("div", { className: "empty", hidden: true });
  const draw = (n = 0) => { const data = visible(); rows.el.hidden = !data.length; none.hidden = data.length > 0; none.replaceChildren(...(all.length ? [h("p", {}, F.show ? "Nothing fits what you chose above." : "No list here has that in its name.")] : [h("h1", {}, "This folder is empty"), h("p", {}, "Add the playlists and collections you want to keep together."), add()])); rows.set(data, n); };
  $("main").replaceChildren(h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, `📁 ${folder}`), h("p", { className: "soft" }, plural(all.length, "list"), keeps > 0 && " · ", keeps > 0 && h("button", { className: "link", onclick: () => { Object.assign(K, { folder, q: "", show: "" }); showKept(); } }, plural(keeps, "kept list")))),
    all.length > 8 && h("input", { type: "search", value: F.q, placeholder: "Find a list", "aria-label": "Find a list in this folder", oninput: (e) => { F.q = e.target.value; draw(); } }), all.some(away) && h("select", { "aria-label": "Which lists", onchange: (e) => { F.show = e.target.value; draw(); } }, [["", "All lists"], ["plex", "In Plex"], ["not", "Not in Plex"]].map(([v, t]) => h("option", { value: v, selected: F.show === v }, t))), all.length > 0 && add(), listsIn(folder).length > 1 && h("button", { title: "The titles that are on the most lists in this folder", onclick: () => openRanking(folder) }, "Most listed"), h("button", { onclick: () => editFolder(folder) }, "Edit folder")),
  rows.el, none, h("div", { className: "bar picked", hidden: !all.length }, h("button", { onclick: () => tick(visible(), true) }, "Select all"), h("button", { onclick: () => { F.picked.clear(); tick([], false); } }, "Select none"), note, into, from, out, move));
  draw(at); say();
}
/** lists: what to put in it right away. */
function newFolder(name = "", lists = []) {
  askLine("New folder", "Name", h("input", { value: name, maxLength: 100, autocomplete: "off" }), "Make folder", async (folder) => { const r = await api("/api/folders", "POST", { folder }); closeDialog(); setFolded(`open:playlists:${r.folder}`, true); MV.folders[r.folder] ??= { code: null, old: [], undo: 0 }; withMoves(); if (lists.length) return putIn(lists, r.folder); showFolder(r.folder); });
}
/** Choose which lists go in the folder, those without one first. */
function addLists(folder) {
  const all = byFolder(everyList()).flatMap(([f, some]) => some.map((l) => [l, f])).filter(([, f]) => f !== folder).sort(([, a], [, b]) => !!a - !!b), picked = new Set(), box = h("div", { className: "choices" });
  const go = h("button", { className: "primary", disabled: true }, "Add"), say = () => { go.disabled = !picked.size; go.textContent = picked.size ? `Add ${plural(picked.size, "list")}` : "Add"; };
  const shown = () => all.filter(([l]) => (" " + fold(l.title)).includes(" " + fold(find.value)));
  const draw = () => { const some = shown(); box.replaceChildren(...(some.length ? some.map(([l, f]) => h("label", { className: "check" }, h("input", { type: "checkbox", checked: picked.has(l), onchange: (e) => { e.target.checked ? picked.add(l) : picked.delete(l); say(); } }), h("span", {}, l.title, h("span", { className: "soft" }, ` ${f ? `in 📁 ${f}` : whatIs(l)}`)))) : [h("p", { className: "soft" }, all.length ? "No list with that name." : "There are no other lists.")])); };
  const find = h("input", { type: "search", placeholder: "Find a list", "aria-label": "Find a list to add", oninput: draw });
  dialog(h("form", { onsubmit: (e) => { e.preventDefault(); if (picked.size) { closeDialog(); putIn([...picked], folder); } } }, h("h2", {}, `Add lists to ${folder}`), find, box,
    h("div", { className: "buttons" }, h("button", { type: "button", onclick: () => { for (const [l] of shown()) picked.add(l); draw(); say(); } }, "Select all"), h("span", { className: "grow" }), h("button", { type: "button", onclick: closeDialog }, "Cancel"), go)));
  draw(); find.focus();
}
function moveLists(list) {
  askLine(`Move ${plural(list.length, "list")}`, "Move to", folderPick("", new Set(list.map(folderFor)).size === 1 ? folderFor(list[0]) : null), "Move", async (folder) => { closeDialog(); await putIn(list, folder); });
}
/** Moves show at once, while the server still works on them: S.placed and S.folders are what it last said, here in MV, with the open moves on top. */
const MV = { placed: {}, folders: {}, open: [], log: [], queue: Promise.resolve() };
function applyMove(m, to) {
  if (m.folder) to.folders[m.folder] ??= { code: null, old: [], undo: 0 };
  for (const l of m.list) to.placed[listId(l)] = m.folder;
}
function withMoves() { S.placed = { ...MV.placed }; S.folders = { ...MV.folders }; for (const m of MV.open) applyMove(m, S); }
/** Draws the side panel again, and the page of a folder if that is open. */
const showMoves = () => { withMoves(); S.view.name === "folder" ? showFolder(F.folder, folderRows.at) : drawSide(); };
/** Moves groups of lists: [[folder, lists], ...]. They go to the server one after another, and back if it refuses. */
async function place(groups) {
  const moves = groups.map(([folder, list]) => ({ folder, list }));
  MV.open.push(...moves); MV.log.push(...moves); showMoves();
  const sent = MV.queue.then(async () => { for (const m of moves) {
    m.folder = (await api("/api/folders/place", "POST", { lists: m.list.map((l) => ({ kind: l.kind, key: l.key })), folder: m.folder }, "Saving…")).folder;
    m.ok = true; applyMove(m, MV);
  } });
  MV.queue = sent.catch(() => {});
  try { await sent; } catch (e) {
    loadLists().then(showMoves).catch(() => {}); // the answer may have been lost after the move was made
    throw new Error(`That move didn't go through. ${e.message}`);
  } finally { MV.open = MV.open.filter((m) => !moves.includes(m)); showMoves(); }
}
/** The folder that is meant, whatever its capitals, as on the server. */
const folderNamed = (name) => { const as = name.trim().replace(/\s+/g, " "); return folders().find((f) => f.toLowerCase() === as.toLowerCase()) ?? as; };
const putIn = (list, name) => attempt(async () => {
  const to = folderNamed(name), before = byFolder(list), what = list.length === 1 ? list[0].title : plural(list.length, "list");
  const text = to ? `Moved ${what} to ${to}.` : `Moved ${what} to the main list.`, undo = ["Undo", async () => { toast("Moved back."); await place(before); }];
  F.picked.clear(); toast(text, ...undo);
  await place([[to, list]]);
  const last = MV.log.length, code = S.folders[to]?.code; if (!code) return;
  // Names in Plex only change if you ask for it.
  const moved = new Set(list.map(listId)), plan = await api("/api/folders/plan", "POST", { folder: to, code }, false);
  if (MV.log.length === last && MV.log.at(-1).list === list && plan.names.some((r) => moved.has(`playlist/${r.key}`))) toast(text, ...undo, [`Put ${code} in front of the names`, () => previewNames(to, code, plan)]);
});
async function deleteFolder(folder) {
  if (!(await ask(`Delete the folder ${folder}?`, "Its lists stay. They move to the main list.", "Delete folder", true))) return;
  await attempt(async () => {
    await MV.queue; await api("/api/folders/drop", "POST", { folder });
    const was = [MV.placed, MV.folders, S.charts];
    MV.placed = Object.fromEntries(Object.entries(MV.placed).map(([id, f]) => [id, f === folder ? "" : f])); MV.folders = { ...MV.folders }; delete MV.folders[folder];
    S.charts = S.charts.map((c) => (c.folder === folder ? { ...c, folder: "" } : c)); showMoves();
    toast(`Deleted the folder ${folder}.`, "Undo", async () => { await api("/api/folders/restore", "POST", {}); [MV.placed, MV.folders, S.charts] = was; showMoves(); toast("The folder is back."); await reloadKept(); });
    await reloadKept();
  });
}

/** The name of a folder, and the short name that stands in front of the playlists made from its kept lists. */
function editFolder(old) {
  const f = S.folders[old] || {}, name = Object.assign(folderInput(old, () => {}), { placeholder: "" }), code = h("input", { value: f.code ?? (S.charts.some((c) => c.folder === old) ? suggestCode(old) : ""), maxLength: 12, autocomplete: "off" }), error = h("p", { className: "error", role: "alert" });
  const some = S.charts.filter((c) => c.folder === old), example = h("p", { className: "soft", style: "margin:0" }), show = () => { example.textContent = !some.length ? "" : `In Plex: ${names(some.map((c) => `“${withCode(code.value, c.name)}”`), 2)}`; };
  code.addEventListener("input", show); show();
  dialog(h("form", { onsubmit: async (e) => {
    e.preventDefault(); error.textContent = "";
    try {
      await holding(async () => {
        const to = name.value.trim().replace(/\s+/g, " "); if (!to) throw new Error("Give the folder a name.");
        const plan = await api("/api/folders/plan", "POST", { folder: old, code: code.value }, "Looking at your playlists…"); // also refuses a short name that is taken
        if (to !== old) { await api("/api/folders/name", "POST", { folder: old, to }); for (const at of [K, F, R]) if (at.folder === old) at.folder = to; if (folded.has(`open:playlists:${old}`)) setFolded(`open:playlists:${to}`, true); }
        if (!plan.names.length && (code.value.trim() || f.code)) await api("/api/folders/code", "POST", { folder: to, code: code.value });
        closeDialog(); await reloadKept();
        if (plan.names.length) previewNames(to, code.value.trim(), plan); else toast("Saved.");
      });
    } catch (err) { error.textContent = err.message; }
  } }, h("h2", {}, "Edit folder"), h("label", { className: "field" }, "Name of the folder", name), (some.length > 0 || f.code) && h("label", { className: "field" }, "Short name, in front of its playlists in Plex", code), (some.length > 0 || f.code) && why("codes"), example,
  f.undo > 0 && h("button", { type: "button", onclick: () => oldNames(old) }, `Put ${plural(f.undo, "old name")} back`), error, h("div", { className: "buttons" }, h("button", { type: "button", className: "danger", onclick: () => deleteFolder(old) }, "Delete folder"), h("span", { className: "grow" }), h("button", { type: "button", onclick: closeDialog }, "Cancel"), h("button", { className: "primary" }, "Save"))));
  name.focus(); name.select();
}
const withCode = (code, name) => [code.trim().replace(/\s+/g, " "), name].filter(Boolean).join(" ");
function previewNames(folder, code, plan) {
  dialog(h("div", { className: "stack" }, h("h2", {}, `Rename ${plural(plan.names.length, "playlist")} in Plex?`), h("p", { className: "soft", style: "margin:0" }, `Only the names change.${plan.left.length ? ` ${names(plan.left, 2)} ${plan.left.length === 1 ? "has" : "have"} a name of your own and ${plan.left.length === 1 ? "keeps" : "keep"} it.` : ""}`),
    h("div", { className: "choices" }, plan.names.map((r) => h("div", { className: "pair" }, h("div", {}, r.want), h("div", { className: "soft" }, r.now)))),
    h("div", { className: "buttons" }, h("button", { onclick: closeDialog }, "Not now"), h("button", { className: "primary", onclick: () => { closeDialog(); attempt(async () => {
      let n = 0, left = 1;
      try { while (left) { const r = await api("/api/folders/rename", "POST", { folder, code }, `Renaming ${Math.min(n + 20, plan.names.length).toLocaleString()} of ${plan.names.length.toLocaleString()}…`); n += r.done; left = r.left; } } finally { await reloadKept(); }
      toast(`Renamed ${plural(n, "playlist")}.`, "Undo", () => oldNames(folder));
    }); } }, `Rename ${plan.names.length === 1 ? "it" : "them"}`)))).classList.add("more");
}
const oldNames = (folder) => { closeDialog(); return attempt(async () => {
  let n = 0, left = 1;
  try { while (left) { const r = await api("/api/folders/undo", "POST", { folder }, `Putting the old names back${n ? `, ${n.toLocaleString()} done` : ""}…`); n += r.done; left = r.left; } } finally { await reloadKept(); }
  toast(`Put ${plural(n, "old name")} back.`);
}); };
