"use strict";
// Kept lists: every list you imported, as it was published, in folders. You choose which of them become playlists in Plex.
const K = { folder: null, q: "", show: "", at: 0, picked: new Set() }; // folder null is the top, where the folders are
const order = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
const folders = () => [...new Set(S.charts.map((c) => c.folder).filter(Boolean))].sort((a, b) => order.compare(a, b));
const inPlex = (c) => c.lists.map((x) => S.lists.find((y) => same(x, y))).filter(Boolean);
/** Playlists and collections by the folder of the kept list they were made from: [[folder, lists], ...], those without one last.
 One that was made from several lists, such as a combined ranking, stands apart. */
function byFolder(lists) {
  const from = new Map(), out = new Map();
  for (const c of S.charts) for (const x of c.lists) { const id = `${x.kind}/${x.key}`; from.set(id, from.has(id) && from.get(id) !== c.folder ? "" : c.folder); }
  for (const l of lists) { const f = from.get(`${l.kind}/${l.key}`) || ""; if (!out.has(f)) out.set(f, []); out.get(f).push(l); }
  return [...out].sort(([a], [b]) => !a - !b || order.compare(a, b));
}
/** Its name without the words that only repeat the folder: "Kate" for "Critics: Kate". */
const inFolder = (l, folder) => {
  const name = fold(l.title), f = S.folders[folder];
  const front = folder && [folder, f?.code, ...(f?.old || [])].filter(Boolean).sort((a, b) => b.length - a.length).find((x) => fold(x) && name.startsWith(fold(x) + " ") && l.title.toLowerCase().startsWith(x.toLowerCase()));
  return (front && l.title.slice(front.length).replace(/^\s*[:–—-]\s*/, "").trim()) || l.title;
};
/** A short name for a folder that no other folder has: CC for The Corner Cinema. */
function suggestCode(folder) {
  const words = folder.split(/[^\p{L}\p{N}]+/u).filter(Boolean), main = words.filter((w) => !/^(the|a|an|of|and|for|in|on|by|my|best)$/i.test(w)), use = main.length ? main : words;
  if (!use.length) return "";
  const first = use.length > 1 ? use.map((w) => w[0]).join("").slice(0, 4).toUpperCase() : use[0].slice(0, 2).toUpperCase(), taken = new Set(Object.entries(S.folders).filter(([f]) => f !== folder).map(([, x]) => (x.code || "").toUpperCase()));
  let code = first; for (let n = 2; taken.has(code); n++) code = first + n;
  return code;
}
/** The choices of a menu, each folder under its own heading. */
const listOptions = (lists, draw) => byFolder(lists).flatMap(([f, some]) => (f ? [h("optgroup", { label: f }, some.map(draw))] : some.map(draw)));
const keptFacts = (c) => [plural(c.count, "title"), `${c.have.toLocaleString()} in your library`, c.unsure && `${c.unsure.toLocaleString()} to check`].filter(Boolean).join(" · ");
const saveOff = () => localStorage.setItem("sources-off", JSON.stringify([...R.off]));
const folderInput = (value, set) => h("input", { value: value || "", maxLength: 100, placeholder: "No folder", "aria-label": "Folder", list: "folders", autocomplete: "off", oninput: (e) => set(e.target.value) });
const folderNames = () => h("datalist", { id: "folders" }, folders().map((f) => h("option", { value: f })));

function showKept(at = 0) {
  openTab("sources");
  if (K.folder !== null && !S.charts.some((c) => c.folder === K.folder)) K.folder = null;
  for (const id of K.picked) if (!S.charts.some((c) => c.id === id)) K.picked.delete(id);
  const top = K.folder === null, fits = (c) => !K.show || (K.show === "plex") === inPlex(c).length > 0;
  const visible = () => {
    const q = fold(K.q), all = S.charts.filter((c) => fits(c) && (top || c.folder === K.folder) && (!q || (" " + fold(`${c.name} ${top ? c.folder : ""}`)).includes(" " + q)));
    if (!top || q) return all;
    return [...folders().map((f) => ({ dir: f, lists: all.filter((c) => c.folder === f) })).filter((d) => d.lists.length), ...all.filter((c) => !c.folder)];
  };
  const under = (data) => data.flatMap((x) => (x.dir ? x.lists : [x]));
  const tick = (list, on) => { for (const c of list) on ? K.picked.add(c.id) : K.picked.delete(c.id); rows.paint(); say(); };
  const usedAs = (c) => { const l = inPlex(c); return l.length ? `In Plex: ${names(l.map((x) => x.title), 2)}` : ""; };
  const rows = new Rows((x) => {
    if (x.dir) {
      const n = x.lists.filter((c) => K.picked.has(c.id)).length, there = x.lists.filter((c) => inPlex(c).length).length;
      return h("div", { className: "row folder" + (n ? " on" : "") }, h("label", {}, h("input", { type: "checkbox", checked: n === x.lists.length, indeterminate: n > 0 && n < x.lists.length, "aria-label": `Choose all in ${x.dir}`, "data-f": "d" + x.dir, onchange: (e) => tick(x.lists, e.target.checked) })),
        h("div", { className: "what" }, h("button", { className: "t", "data-f": "o" + x.dir, onclick: () => { Object.assign(K, { folder: x.dir, q: "" }); showKept(); } }, `📁 ${x.dir}`), h("div", { className: "s" }, `${plural(x.lists.length, "list")} · ${there.toLocaleString()} in Plex${S.folders[x.dir]?.code ? ` as “${S.folders[x.dir].code} …”` : ""}`)),
        h("button", { onclick: () => editFolder(x.dir) }, "Edit"));
    }
    const facts = [top && x.folder, keptFacts(x), usedAs(x), R.off.has(x.id) && "not counted in the ranking"].filter(Boolean).join(" · ");
    return h("div", { className: "row" + (K.picked.has(x.id) ? " on" : "") }, h("label", {}, h("input", { type: "checkbox", checked: K.picked.has(x.id), "aria-label": `Choose ${x.name}`, "data-f": "c" + x.id, onchange: (e) => tick([x], e.target.checked) })),
      h("div", { className: "what" }, h("button", { className: "t", "data-f": "k" + x.id, onclick: () => { K.at = rows.at; openKept(x.id); } }, x.name), h("div", { className: "s", title: facts }, facts)),
      h("button", { onclick: () => editChart(x, () => showKept(rows.at)) }, "Edit"));
  }, { plain: true });
  const chosen = () => S.charts.filter((c) => K.picked.has(c.id)), note = h("span", { className: "grow soft" });
  const make = h("button", { className: "primary", onclick: () => makePlaylists(chosen()) }, "Make playlists in Plex"), move = h("button", { onclick: () => moveTo(chosen()) }, "Move to folder"), more = h("button", { onclick: () => moreFor(chosen()) }, "More");
  const say = () => { const n = K.picked.size; note.textContent = n ? `${plural(n, "list")} chosen` : "Tick the lists you want to do something with."; make.disabled = move.disabled = more.disabled = !n; make.textContent = n === 1 ? "Make a playlist in Plex" : n ? `Make ${n.toLocaleString()} playlists in Plex` : "Make playlists in Plex"; };
  const none = h("div", { className: "empty", hidden: true }, h("p", {}, "Nothing fits what you chose above."));
  const redraw = (n = 0) => { const data = visible(); rows.el.hidden = !data.length; none.hidden = data.length > 0; rows.set(data, n); };
  $("main").replaceChildren(importTabs("sources"), ...(S.charts.length ? [
    h("div", { className: "bar" }, !top && h("button", { onclick: () => { Object.assign(K, { folder: null, q: "" }); showKept(); } }, "‹ All folders"), h("h1", { className: "wide" }, top ? plural(S.charts.length, "kept list") : `📁 ${K.folder}`), !top && K.folder && h("button", { onclick: () => editFolder(K.folder) }, "Edit folder"),
      h("input", { type: "search", value: K.q, placeholder: "Find a list", "aria-label": "Find a list", oninput: (e) => { K.q = e.target.value; redraw(); } }),
      h("select", { "aria-label": "Which lists", onchange: (e) => { K.show = e.target.value; redraw(); } }, [["", "All lists"], ["plex", "In Plex"], ["not", "Not in Plex"]].map(([v, t]) => h("option", { value: v, selected: K.show === v }, t)))),
    top && h("div", { className: "bar tools" }, why("kept", "Why keep lists here?")), rows.el, none, h("div", { className: "bar picked" }, h("button", { onclick: () => tick(under(visible()), true) }, "Select all"), h("button", { onclick: () => { K.picked.clear(); tick([], false); } }, "Select none"), note, move, more, make)]
    : [h("div", { className: "empty" }, h("h1", {}, "No lists yet"), h("p", {}, "Every list you import is kept here as it was published. You can sort them into folders, make playlists of the ones you like, or combine them all into one ranking."))]));
  if (S.charts.length) { redraw(at); say(); }
}
const reloadKept = async () => { await loadLists(); if (S.view.name === "import" && S.view.tab === "sources") showKept(K.at); };

/** A small form: a heading, a line to fill in and what to do with it. */
function askLine(title, label, input, yes, go, ...more) {
  const error = h("p", { className: "error", role: "alert" });
  dialog(h("form", { onsubmit: async (e) => { e.preventDefault(); error.textContent = ""; try { await holding(async () => { await go(input.value.trim()); }); } catch (err) { error.textContent = err.message; } } },
    h("h2", {}, title), h("label", { className: "field" }, label, input), ...more, error, h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), h("button", { className: "primary" }, yes))));
  input.focus(); input.select();
}
function moveTo(list) {
  const input = folderInput(K.folder ?? list[0].folder, () => {});
  askLine(`Move ${plural(list.length, "list")}`, "Folder. Type a new name to make one, or leave it empty for none.", input, "Move", async (folder) => {
    await api("/api/charts/move", "POST", { charts: list.map((c) => c.id), folder }); closeDialog(); K.picked.clear(); K.folder = null; await reloadKept(); toast(folder ? `Moved ${plural(list.length, "list")} to ${folder}.` : `Took ${plural(list.length, "list")} out of the folder.`);
  }, folderNames());
}
/** The name of a folder and its short name, which stands in front of its playlists in Plex. */
function editFolder(old) {
  const f = S.folders[old] || {}, name = folderInput(old, () => {}), code = h("input", { value: f.code ?? suggestCode(old), maxLength: 12, autocomplete: "off" }), error = h("p", { className: "error", role: "alert" });
  const some = S.charts.filter((c) => c.folder === old), example = h("p", { className: "soft", style: "margin:0" }), show = () => { example.textContent = `In Plex: ${names(some.map((c) => `“${withCode(code.value, c.name)}”`), 2)}`; };
  code.addEventListener("input", show); show();
  dialog(h("form", { onsubmit: async (e) => {
    e.preventDefault(); error.textContent = "";
    try {
      await holding(async () => {
        const to = name.value.trim().replace(/\s+/g, " "); if (!to) throw new Error("Give the folder a name.");
        const plan = await api("/api/folders/plan", "POST", { folder: old, code: code.value }, "Looking at your playlists…"); // also refuses a short name that is taken
        if (to !== old) { await api("/api/charts/move", "POST", { charts: some.map((c) => c.id), folder: to }); if (K.folder === old) K.folder = to; }
        if (!plan.names.length) await api("/api/folders/code", "POST", { folder: to, code: code.value });
        closeDialog(); await reloadKept();
        if (plan.names.length) previewNames(to, code.value.trim(), plan); else toast("Saved.");
      });
    } catch (err) { error.textContent = err.message; }
  } }, h("h2", {}, "Edit folder"), h("label", { className: "field" }, "Name of the folder", name), h("label", { className: "field" }, "Short name, in front of each playlist in Plex. Plex often shows only the start of a name.", code), why("codes"), example,
  f.undo > 0 && h("button", { type: "button", onclick: () => oldNames(old) }, `Put ${plural(f.undo, "old name")} back`), error, h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), h("button", { className: "primary" }, "Save"))));
  code.focus(); code.select();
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
function moreFor(list) {
  const there = list.filter((c) => inPlex(c).length), counted = list.filter((c) => !R.off.has(c.id)), ids = list.map((c) => c.id);
  const count = (on) => { for (const id of ids) on ? R.off.delete(id) : R.off.add(id); saveOff(); closeDialog(); showKept(); };
  dialog(h("div", { className: "stack" }, h("h2", {}, list.length === 1 ? list[0].name : plural(list.length, "list")),
    counted.length > 0 && h("button", { onclick: () => count(false) }, "Leave out of the combined ranking"), counted.length < list.length && h("button", { onclick: () => count(true) }, "Count in the combined ranking"),
    there.length > 0 && h("button", { onclick: () => takeOut(there) }, `Take ${there.length === 1 ? "its playlist" : `${there.length.toLocaleString()} of them`} out of Plex`),
    h("button", { className: "danger", onclick: async () => {
      if (!(await ask(`Delete ${list.length === 1 ? list[0].name : plural(list.length, "list")} from Shelfgap?`, "Playlists and collections made from them stay in Plex. To get a list back you have to import it again.", "Delete", true))) return;
      await attempt(async () => { await api("/api/charts/drop", "POST", { charts: ids }); K.picked.clear(); await reloadKept(); toast(`Deleted ${plural(list.length, "list")}.`); });
    } }, "Delete from Shelfgap"), h("div", { className: "buttons" }, h("button", { onclick: closeDialog }, "Close"))));
}
async function takeOut(list) {
  const lists = [...new Map(list.flatMap(inPlex).map((l) => [`${l.kind}/${l.key}`, l])).values()], what = plural(lists.length, "playlist or collection", "playlists and collections");
  if (!(await ask(`Take ${what} out of Plex?`, `${names(lists.map((l) => l.title), 5)}. The lists stay here in Shelfgap, and the playlists go to Recently deleted, so you can bring them back.`, "Take out of Plex", true))) return;
  let n = 0;
  await attempt(async () => { for (const l of lists) { await api(path(l), "DELETE", undefined, `Taking ${(n + 1).toLocaleString()} of ${lists.length.toLocaleString()} out of Plex…`); n++; } });
  await reloadKept(); if (n) toast(`Took ${n.toLocaleString()} out of Plex.`);
}
function makePlaylists(list) {
  const old = list.filter((c) => inPlex(c).length), empty = list.filter((c) => !c.have && !old.includes(c)), todo = list.filter((c) => c.have && !old.includes(c));
  if (!todo.length) return void toast(old.length ? "These are in Plex already." : "You have none of these titles yet.");
  const folder = todo.every((c) => c.folder === todo[0].folder) ? todo[0].folder : "", coded = todo.filter((c) => S.folders[c.folder]?.code != null);
  const input = h("input", { value: folder ? suggestCode(folder) : "", maxLength: 12 }), title = (c) => withCode(S.folders[c.folder]?.code ?? input.value, c.name), episodes = todo.reduce((n, c) => n + c.episodes, 0);
  const example = h("p", { className: "soft", style: "margin:0" }), show = () => { example.textContent = `In Plex: ${names(todo.map((c) => `“${title(c)}”`), 3)}`; };
  input.addEventListener("input", show); show();
  const skipped = [old.length && `${plural(old.length, "list is", "lists are")} in Plex already`, empty.length && `you have none of the titles on ${plural(empty.length, "list")}`].filter(Boolean).join(", and ");
  askLine(todo.length === 1 ? "Make a playlist in Plex" : `Make ${plural(todo.length, "playlist")} in Plex`,  folder ? `Short name for ${folder}, in front of each. Plex often shows only the start of a name.` : "In front of each name, if you like. Plex sorts by name, so these stay together.", input, todo.length === 1 ? "Make it" : "Make them", async () => {
    const made = new Map(todo.map((c) => [c, title(c)]));
    if (folder && !coded.length) await api("/api/folders/code", "POST", { folder, code: input.value });
    closeDialog();
    let n = 0, was = 0;
    await attempt(async () => { for (const c of todo) { const r = await api(`/api/charts/${c.id}/playlist`, "POST", { title: made.get(c) }, `Making ${(n + 1).toLocaleString()} of ${todo.length.toLocaleString()} in Plex…`); was += !!r.already; K.picked.delete(c.id); n++; } });
    await reloadKept(); if (n) toast(n === todo.length ? [n > was && `Made ${plural(n - was, "playlist")} in Plex.`, was && `${was.toLocaleString()} ${was === 1 ? "was" : "were"} there already, so no second copy was made.`].filter(Boolean).join(" ") : `Made ${n.toLocaleString()} of ${plural(todo.length, "playlist")}, then it stopped. The rest is still ticked.`);
  }, folder && why("codes"), example, skipped && h("p", { className: "soft", style: "margin:0" }, `Left out: ${skipped}.`), episodes > 0 && h("p", { className: "soft", style: "margin:0" }, `A playlist holds episodes, not whole shows. The TV shows on ${todo.length === 1 ? "it" : "them"} bring ${plural(episodes, "episode")}.`),
  h("p", { className: "soft", style: "margin:0" }, "Titles you're missing are remembered with each playlist, so you can add them when you have them."));
  if (coded.length === todo.length) { input.closest("label").hidden = true; $("dialog").querySelector("button.primary").focus(); }
}

/** One kept list and its titles. */
async function openKept(id) {
  openTab("sources");
  const view = S.view;
  await attempt(async () => {
    const c = await api("/api/charts/" + id, "GET", undefined, "Opening the list…");
    if (S.view !== view) return;
    const at = S.charts.find((x) => x.id === id) || c, plex = inPlex(c), have = c.rows.filter((r) => r.key).length;
    const settle = (n, key, no) => attempt(async () => { await api(`/api/charts/${id}/settle`, "POST", { n, key, no }); await loadCharts(); if (S.view === view) { const spot = rows.at; await openKept(id); S.keptRows.at = spot; } });
    const rows = S.keptRows = new Rows((r) => {
      const mine = S.byKey.get(r.key), maybe = r.keys.map((k) => S.byKey.get(k)).filter(Boolean), title = r.title + (r.year ? ` (${r.year})` : "");
      const pick = maybe.length > 1 && h("select", { className: "which", "aria-label": `Match for ${r.title}`, onchange: (e) => { r.pick = +e.target.value; } }, maybe.map((i) => h("option", { value: i.key, selected: i.key === r.pick }, `${i.title} (${i.year || "?"})`)));
      const row = h("div", { className: "row", "data-more": r.key }, h("span", { className: "num pos-n" }, r.rank || r.n + 1), r.key ? poster(r.key) : wantedCover(r),
        h("div", { className: "what" }, opener(r.key || "n" + r.n, mine ? `${mine.title}${mine.year ? ` (${mine.year})` : ""}` : title), h("div", { className: "s" }, mine ? "In your library" : maybe.length > 1 ? "Which one is it?" : maybe.length ? `Is it ${maybe[0].title} (${maybe[0].year || "?"})?` : "Not in your library")),
        pick, maybe.length > 0 && h("button", { "data-f": "y" + r.n, onclick: () => settle(r.n, r.pick || maybe[0].key, []) }, "Yes"), maybe.length > 0 && h("button", { "data-f": "x" + r.n, onclick: () => settle(r.n, null, r.keys) }, "No"));
      return r.key ? row : wanted({ ...r, maybe: r.keys[0] }, row);
    }, { foot: 78 });
    c.rows.forEach((r, n) => { r.n = n; });
    const full = { ...at, ...c, have, count: c.rows.length };
    $("main").replaceChildren(importTabs("sources"), h("div", { className: "bar" }, h("button", { onclick: () => showKept(K.at) }, `‹ ${K.folder ?? "Kept lists"}`), h("div", { className: "info grow" }, h("h1", {}, c.name), h("p", { className: "soft" }, [`You have ${have.toLocaleString()} of ${c.rows.length.toLocaleString()}`, plex.length && `in Plex as ${names(plex.map((l) => l.title), 2)}`].filter(Boolean).join(" · "), c.link && " · ", c.link && h("a", { href: c.link, target: "_blank", rel: "noopener noreferrer" }, "Open its page"))),
      h("button", { onclick: () => editChart(full, () => openKept(id)) }, "Edit"), plex.length ? h("button", { className: "primary", onclick: () => openList(plex[0]) }, "Open in your lists") : h("button", { className: "primary", disabled: !have, onclick: () => makePlaylists([full]) }, "Make a playlist in Plex"), viewBar(() => rows)), rows.el);
    rows.set(c.rows, 0);
  });
}
