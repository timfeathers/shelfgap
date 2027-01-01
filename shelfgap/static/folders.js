"use strict";
// Folders for playlists, collections and kept lists. They are only in Shelfgap: Plex has none.
const F = { folder: null, q: "", kind: "", at: 0, picked: new Set() }; // folder null is the top, where the folders are
const folders = () => Object.keys(S.folders).sort((a, b) => order.compare(a, b));
const keptFolders = () => folders().filter((f) => S.charts.some((c) => c.folder === f));
/** The folder you put it in, or else that of the kept list it was made from. One made from lists in several folders stands apart. */
function folderFor(l) {
  const id = `${l.kind}/${l.key}`;
  if (id in S.placed) return S.placed[id];
  const from = new Set(S.charts.filter((c) => c.lists.some((x) => same(x, l))).map((c) => c.folder));
  return from.size === 1 ? [...from][0] : "";
}
/** Playlists and collections by folder: [[folder, lists], ...], those without one last. */
function byFolder(lists) {
  const from = new Map(), out = new Map();
  for (const c of S.charts) for (const x of c.lists) { const id = `${x.kind}/${x.key}`; from.set(id, from.has(id) && from.get(id) !== c.folder ? "" : c.folder); }
  for (const l of lists) { const id = `${l.kind}/${l.key}`, f = S.placed[id] ?? from.get(id) ?? ""; if (!out.has(f)) out.set(f, []); out.get(f).push(l); }
  return [...out].sort(([a], [b]) => !a - !b || order.compare(a, b));
}
/** Folders without a playlist or collection, as byFolder gives them. */
const bareFolders = () => { const used = new Set(byFolder(S.lists).map(([f]) => f)); return folders().filter((f) => !used.has(f)).map((f) => [f, []]); };
const listId = (l) => `${l.kind}/${l.key}`;

function showFolders(at = 0) {
  S.view = { name: "folders" }; S.target = null; document.body.classList.remove("show-side");
  if (F.folder !== null && !S.folders[F.folder]) F.folder = null;
  for (const id of F.picked) if (!S.lists.some((l) => listId(l) === id)) F.picked.delete(id);
  drawSide();
  const top = F.folder === null, groups = new Map(byFolder(S.lists)), where = (l) => (l.kind === "playlist" ? "Playlist" : `Collection in ${S.sections.find((s) => s.id === l.section)?.title || "a library"}`);
  const visible = () => {
    const q = fold(F.q), fits = (l) => (!F.kind || l.kind === F.kind) && (!q || (" " + fold(l.title)).includes(" " + q));
    if (!top) return (groups.get(F.folder) || []).filter(fits);
    if (q) return S.lists.filter(fits);
    return [...folders().map((f) => ({ dir: f, lists: (groups.get(f) || []).filter(fits) })), ...(groups.get("") || []).filter(fits)];
  };
  const under = (data) => data.flatMap((x) => (x.dir ? x.lists : [x])), chosen = () => S.lists.filter((l) => F.picked.has(listId(l)));
  const tick = (list, on) => { for (const l of list) on ? F.picked.add(listId(l)) : F.picked.delete(listId(l)); rows.paint(); say(); };
  const home = new Map([...groups].flatMap(([f, some]) => some.map((l) => [l, f])));
  const rows = new Rows((x) => {
    if (x.dir) {
      const n = x.lists.filter((l) => F.picked.has(listId(l))).length, count = (kind) => x.lists.filter((l) => l.kind === kind).length, keeps = S.charts.filter((c) => c.folder === x.dir).length;
      return h("div", { className: "row folder" + (n ? " on" : "") }, h("label", {}, h("input", { type: "checkbox", checked: n > 0 && n === x.lists.length, disabled: !x.lists.length, indeterminate: n > 0 && n < x.lists.length, "aria-label": `Choose all in ${x.dir}`, "data-f": "d" + x.dir, onchange: (e) => tick(x.lists, e.target.checked) })),
        h("div", { className: "what" }, h("button", { className: "t", "data-f": "o" + x.dir, onclick: () => { Object.assign(F, { folder: x.dir, q: "" }); showFolders(); } }, `📁 ${x.dir}`),
          h("div", { className: "s" }, [count("playlist") && plural(count("playlist"), "playlist"), count("collection") && plural(count("collection"), "collection"), keeps && plural(keeps, "kept list")].filter(Boolean).join(" · ") || "Empty")),
        h("button", { onclick: () => editFolder(x.dir) }, "Edit"));
    }
    return h("div", { className: "row" + (F.picked.has(listId(x)) ? " on" : "") }, h("label", {}, h("input", { type: "checkbox", checked: F.picked.has(listId(x)), "aria-label": `Choose ${x.title}`, "data-f": "c" + listId(x), onchange: (e) => tick([x], e.target.checked) })),
      h("div", { className: "what" }, h("button", { className: "t", "data-f": "k" + listId(x), onclick: () => { F.at = rows.at; openList(x); } }, x.title), h("div", { className: "s" }, [top && home.get(x) && `📁 ${home.get(x)}`, where(x), x.smart ? "smart" : plural(x.count, x.kind === "playlist" ? "video" : "title")].filter(Boolean).join(" · "))));
  }, { plain: true });
  const note = h("span", { className: "grow soft" }), out = h("button", { onclick: () => putIn(chosen(), "") }, "Take out of folder"), move = h("button", { className: "primary", onclick: () => moveLists(chosen()) }, "Move to folder");
  const say = () => { const list = chosen(); note.textContent = list.length ? `${plural(list.length, "list")} chosen` : "Tick the lists you want to move."; move.disabled = !list.length; out.disabled = !list.some((l) => home.get(l)); };
  const none = h("div", { className: "empty", hidden: true }, h("p", {}, top || F.q || F.kind ? "Nothing fits what you chose above." : "This folder is empty. Go back to all folders, tick some lists and press Move to folder."));
  const redraw = (n = 0) => { const data = visible(); rows.el.hidden = !data.length; none.hidden = data.length > 0; rows.set(data, n); };
  $("main").replaceChildren(h("div", { className: "bar" }, !top && h("button", { onclick: () => { Object.assign(F, { folder: null, q: "" }); showFolders(); } }, "‹ All folders"),
    h("div", { className: "info" }, h("h1", {}, top ? "Folders" : `📁 ${F.folder}`), top && h("p", { className: "soft" }, "Folders are only in Shelfgap. Plex has none, and nothing changes there when you move a list.")),
    top ? h("button", { onclick: newFolder }, "New folder") : h("button", { onclick: () => editFolder(F.folder) }, "Edit folder")),
  h("div", { className: "bar" }, h("input", { type: "search", className: "grow", value: F.q, placeholder: "Find a list", "aria-label": "Find a list to move", oninput: (e) => { F.q = e.target.value; redraw(); } }),
    h("select", { "aria-label": "Which lists", onchange: (e) => { F.kind = e.target.value; redraw(); } }, [["", "Playlists and collections"], ["playlist", "Playlists"], ["collection", "Collections"]].map(([v, t]) => h("option", { value: v, selected: F.kind === v }, t)))),
  rows.el, none, h("div", { className: "bar picked" }, h("button", { onclick: () => tick(under(visible()), true) }, "Select all"), h("button", { onclick: () => { F.picked.clear(); tick([], false); } }, "Select none"), note, out, move));
  redraw(at); say();
}
function newFolder() {
  askLine("New folder", "Name of the folder", h("input", { maxLength: 100, autocomplete: "off" }), "Make it", async (folder) => { const r = await api("/api/folders", "POST", { folder }); closeDialog(); await reloadKept(); toast(`Made the folder ${r.folder}.`); });
}
function moveLists(list) {
  askLine(`Move ${plural(list.length, "list")}`, "Folder. Choose one, or type a new name to make one.", folderInput("", () => {}), "Move", async (folder) => { if (!folder) throw new Error("Give the folder a name."); closeDialog(); await putIn(list, folder); }, folderNames());
}
const putIn = (list, folder) => attempt(async () => {
  const to = (await api("/api/folders/place", "POST", { lists: list.map((l) => ({ kind: l.kind, key: l.key })), folder }, "Moving…")).folder;
  F.picked.clear(); await reloadKept();
  const code = S.folders[to]?.code, moved = new Set(list.map(listId)), plan = code ? await api("/api/folders/plan", "POST", { folder: to, code }, false) : { names: [] };
  const text = to ? `Moved ${plural(list.length, "list")} to ${to}.` : `Took ${plural(list.length, "list")} out of the folder.`;
  // Names in Plex only change if you ask for it.
  plan.names.some((r) => moved.has(`playlist/${r.key}`)) ? toast(`${text} The names in Plex are the same.`, `Put ${code} in front`, () => previewNames(to, code, plan)) : toast(text);
});
async function deleteFolder(folder) {
  if (!(await ask(`Delete the folder ${folder}?`, "Only the folder goes. Its lists stay, here and in Plex, and keep their names.", "Delete folder", true))) return;
  await attempt(async () => { await api("/api/folders/drop", "POST", { folder }); await reloadKept(); toast(`Deleted the folder ${folder}.`, "Undo", async () => { await api("/api/folders/restore", "POST", {}); await reloadKept(); toast("The folder is back."); }); });
}

/** The name of a folder, and the short name that stands in front of the playlists made from its kept lists. */
function editFolder(old) {
  const f = S.folders[old] || {}, name = folderInput(old, () => {}), code = h("input", { value: f.code ?? (S.charts.some((c) => c.folder === old) ? suggestCode(old) : ""), maxLength: 12, autocomplete: "off" }), error = h("p", { className: "error", role: "alert" });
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
  } }, h("h2", {}, "Edit folder"), h("label", { className: "field" }, "Name of the folder", name), h("label", { className: "field" }, "Short name, in front of the playlists you make from kept lists in this folder.", code), why("codes"), example,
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
