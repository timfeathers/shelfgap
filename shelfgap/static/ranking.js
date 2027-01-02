"use strict";
// One ranking made from the lists you keep, and what a playlist says about where it came from.
const LEAN = { count: "On the most lists first", even: "Most points first", high: "High places first" };
const R = { data: null, tab: "all", have: "", lean: "count", q: "", take: 100, at: 0, folder: null, off: new Set((() => { try { return JSON.parse(localStorage.getItem("sources-off")) || []; } catch { return []; } })()) };
const onDay = (at) => (at ? new Date(at * 1000).toLocaleDateString(undefined, { dateStyle: "medium" }) : "");
const loadCharts = async () => {
  const mine = [...MV.open], since = MV.log.length, d = await api("/api/charts");
  S.charts = d.charts; MV.folders = d.folders; MV.placed = d.placed;
  for (const m of [...mine, ...MV.log.slice(since)]) if (m.ok) applyMove(m, MV); // this answer may be from before them
  withMoves();
};
const chartsOf = (l) => S.charts.filter((c) => c.lists.some((x) => same(x, l)));
const chartName = (c) => (c.link ? h("a", { href: c.link, target: "_blank", rel: "noopener noreferrer" }, c.name) : c.name);
const chartFacts = (c) => [plural(c.count, "title"), c.ranked ? "in order" : "no order", c.at ? `imported ${onDay(c.at)}` : "imported before sources were kept apart"];

function importTabs(here) {
  const tab = (id, text, go) => h("button", { "aria-pressed": String(here === id), onclick: go }, text);
  return h("div", { className: "bar" }, h("div", { className: "tabs" }, tab("import", "Import a list", () => showImport()), tab("people", "Filmographies", () => showPeople()), tab("sources", `Kept lists ${S.charts.length.toLocaleString()}`, () => { K.folder = null; showKept(); }), tab("ranking", "Most listed", () => { R.tab = "all"; showRanking(); })));
}
function openTab(id) {
  S.view = { name: "import", tab: id }; S.target = null; document.body.classList.remove("show-side"); drawSide();
}
const importPage = (tab) => (tab === "people" ? showPeople() : tab === "sources" ? showKept() : tab === "ranking" ? showRanking() : showImport());

function editChart(c, then) {
  const name = h("input", { value: c.name, required: true, maxLength: 200 }), folder = folderPick(c.folder), link = h("input", { value: c.link, inputMode: "url", placeholder: "https://…" }), ranked = h("input", { type: "checkbox", checked: c.ranked }), error = h("p", { className: "error", role: "alert" });
  dialog(h("form", { onsubmit: async (e) => {
    e.preventDefault(); error.textContent = "";
    try { await holding(async () => { await api(`/api/charts/${c.id}`, "PATCH", { name: name.value, folder: folder.value, link: link.value, ranked: ranked.checked }); await loadCharts(); closeDialog(); then(); }); } catch (err) { error.textContent = err.message; }
  } }, h("h2", {}, "Edit list"), h("label", { className: "field" }, "Name", name), h("label", { className: "field" }, "Folder", folder), h("label", { className: "field" }, "Link, if there is one", link),
  h("label", { className: "check" }, ranked, "The titles are in order, best first"), error, h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), h("button", { className: "primary" }, "Save"))));
  name.focus();
}
/** The credits of a playlist or collection. */
function listSources(l) {
  const list = chartsOf(l), again = () => { if (same(S.view, l)) { drawList(0); } if (chartsOf(l).length) listSources(l); else closeDialog(); };
  dialog(h("div", { className: "stack" }, h("h2", {}, `Sources of ${l.title}`), h("div", { className: "choices" }, list.map((c) => h("div", { className: "kept" },
    h("div", { className: "what" }, h("div", { className: "t" }, chartName(c)), h("div", { className: "s" }, chartFacts(c).join(" · "))),
    h("button", { onclick: () => editChart(c, again) }, "Edit"), h("button", { title: "The titles stay in this list", onclick: () => attempt(async () => { await api("/api/charts/use", "POST", { kind: l.kind, key: l.key, charts: [c.id], on: false }); await loadCharts(); again(); }) }, "Remove")))),
  h("div", { className: "buttons" }, h("button", { onclick: () => { closeDialog(); editList(l, true); } }, "Put them in the description"), h("button", { className: "primary", onclick: closeDialog }, "Close"))));
}
/** The sources as text, for the description that Plex shows. */
const creditText = (l) => { const c = chartsOf(l); return c.length ? `Sources: ${c.map((x) => x.name + (x.link ? ` (${x.link})` : "")).join("; ")}.` : ""; };

// --- the ranking -----------------------------------------------------------------
let rankRows;
async function showRanking() {
  openTab("ranking");
  if (R.folder !== null && !listsIn(R.folder).length) R.folder = null;
  const ids = (R.folder === null ? counting() : listsIn(R.folder)).filter((c) => !R.off.has(c.id)).map((c) => c.id), view = S.view;
  if (!ids.length) return $("main").replaceChildren(importTabs("ranking"), R.folder !== null ? scope() : "", h("div", { className: "empty" }, h("h1", {}, "Nothing to count yet"), h("p", {}, S.charts.length ? "All of these lists are left out here. To count one, tick it under Kept lists and press More." : "Import a few top lists first. Then you see here which movies and shows are on the most of them.")));
  $("main").replaceChildren(importTabs("ranking"), h("div", { className: "empty soft" }, "Loading…"));
  await attempt(async () => {
    const d = await api("/api/ranking", "POST", { charts: ids, lean: R.lean }, "Counting your lists…");
    if (S.view !== view) return;
    d.titles.forEach((t, n) => { t.place = n + 1; });
    d.by = new Map(d.charts.map((c) => [c.id, c])); R.data = d; drawRanking();
  });
}
/** Titles that only one list has, the ones it puts highest first. */
const oddOnes = (d) => d.titles.filter((t) => t.places.length === 1).sort((a, b) => (a.places[0][1] || 9999) - (b.places[0][1] || 9999) || (b.rating || 0) - (a.rating || 0) || a.place - b.place);
/** The kept lists that say what is good. A filmography has everything someone made, so it isn't one of them. */
const counting = () => S.charts.filter((c) => !c.person);
/** The kept lists that belong to a folder: those in it, and those that the playlists in it were made from. */
const listsIn = (folder) => { const there = (byFolder(everyList()).find(([f]) => f === folder) || [, []])[1]; const ids = new Set(there.filter((l) => chartsOf(l).length < 3).map(listId)); return counting().filter((c) => c.folder === folder || c.lists.some((x) => ids.has(listId(x)))); };
const openRanking = (folder = null, tab = "all") => { Object.assign(R, { folder, tab, at: 0, q: "" }); return showRanking(); };
/** What is counted, all lists or one folder. This is the first choice on the page. */
function scope() {
  const all = folders().map((f) => [f, listsIn(f).length]).filter(([, n]) => n), go = (f) => { R.folder = f; R.at = 0; showRanking(); }, text = (f, n) => `${f === null ? "All lists" : `📁 ${f}`} ${n.toLocaleString()}`;
  const choices = [[null, counting().length], ...all];
  return h("div", { className: "bar scope" }, h("h1", {}, R.tab === "next" ? "Watch next from" : R.tab === "odd" ? "On one list only in" : "Most listed in"),
    choices.length > 5 ? h("select", { "aria-label": "Which lists to count", onchange: (e) => go(choices[e.target.selectedIndex][0]) }, choices.map(([f, n]) => h("option", { selected: R.folder === f }, text(f, n))))
      : h("div", { className: "tabs" }, choices.map(([f, n]) => h("button", { "aria-pressed": String(R.folder === f), onclick: () => go(f) }, text(f, n)))));
}
function drawRanking() {
  const d = R.data, total = d.charts.length, odd = R.tab === "odd", next = R.tab === "next", unseen = d.titles.filter((t) => S.byKey.get(t.key) && !S.byKey.get(t.key).watched), name = (id) => d.by.get(id).name;
  const visible = () => { const q = fold(R.q); return (odd ? oddOnes(d) : next ? unseen : d.titles).filter((t) => (next || !R.have || (R.have === "mine") === !!t.key) && (!q || (" " + fold(t.title)).includes(" " + q))); };
  const about = (t) => {
    const [first] = t.places, best = Math.min(...t.places.map((p) => p[1] || Infinity));
    if (odd) return first[1] ? `Number ${first[1]} on ${name(first[0])}, and on no other list` : `Only on ${name(first[0])}, which has no order`;
    const mine = next && S.byKey.get(t.key), has = mine && [mine.type === "show" ? plural(mine.episodes || 0, "episode") : mine.minutes > 0 && time(mine.minutes), mine.genres.slice(0, 2).join(", ")];
    return [...(has || []), `On ${t.places.length} of ${plural(total, "list")}`, best < Infinity && `highest place ${best}`, !t.key && (t.maybe ? "you may have it" : "not in your library")].filter(Boolean).join(" · ");
  };
  rankRows = new Rows((t, n) => {
    const row = h("div", { className: "row", "data-more": t.key }, h("span", { className: "num pos-n" }, odd || next ? n + 1 : t.place), t.key ? poster(t.key) : wantedCover(t),
      h("div", { className: "what" }, opener(t.key || "r" + t.place, t.title + (t.year ? ` (${t.year})` : "")), h("div", { className: "s", title: about(t) }, about(t))),
      h("span", { className: "num extra" }, t.rating ? `★ ${t.rating.toFixed(1)}` : ""), !odd && h("span", { className: "num" }, R.lean === "count" ? plural(t.places.length, "list") : `${Math.round(t.points).toLocaleString()} points`), h("button", { "data-f": "y" + t.place, onclick: () => whyThere(t) }, "Why?"));
    return t.key ? row : wanted(t, row);
  });
  rankRows.el.addEventListener("scroll", () => { if (rankRows.el.isConnected) R.at = rankRows.at; });
  const redraw = (at = 0) => { const data = visible(); rankRows.el.hidden = !data.length; none.hidden = data.length > 0; rankRows.set(data, at); R.at = at; const n = Math.min(R.take || Infinity, data.length); go.textContent = `Make a list of ${n < data.length ? `the first ${n.toLocaleString()}` : `all ${n.toLocaleString()}`}…`; go.disabled = !n; };
  const pick = (key, label, options, then) => h("select", { "aria-label": label, onchange: (e) => { R[key] = e.target.value; then(); } }, options.map(([v, t]) => h("option", { value: v, selected: String(R[key]) === String(v) }, t)));
  const tab = (id, text) => h("button", { "aria-pressed": String(R.tab === id), onclick: () => { R.tab = id; R.at = 0; drawRanking(); } }, text);
  const none = h("div", { className: "empty", hidden: true }, h("p", {}, "Nothing fits what you chose above."));
  const go = h("button", { className: "primary", onclick: () => listFromRanking(visible().slice(0, R.take || undefined), d, R.tab) });
  $("main").replaceChildren(importTabs("ranking"), scope(),
    h("div", { className: "bar" }, h("div", { className: "tabs" }, tab("all", `All ${d.titles.length.toLocaleString()}`), tab("next", `Watch next ${unseen.length.toLocaleString()}`), tab("odd", `On one list only ${oddOnes(d).length.toLocaleString()}`)), total < (R.folder === null ? counting().length : listsIn(R.folder).length) && h("span", { className: "soft" }, `${plural(total, "list")} counted, the others are left out`), h("button", { className: "quiet", onclick: howCounted }, "How is this counted?")),
    h("div", { className: "bar" }, h("input", { type: "search", value: R.q, placeholder: "Find a title", "aria-label": "Find a title", oninput: (e) => { R.q = e.target.value; redraw(); } }),
      !next && pick("have", "Which titles", [["", "All titles"], ["mine", "In your library"], ["not", "Not in your library"]], () => redraw()), !odd && pick("lean", "Order", Object.entries(LEAN), () => { R.at = 0; showRanking(); }), viewBar(() => rankRows)),
    ...(odd && total < 3 ? [h("div", { className: "bar soft" }, "This gets interesting with more lists. With only a few, most titles are on just one.")] : []), rankRows.el, none,
    h("div", { className: "bar picked" }, h("span", { className: "grow soft" }, odd ? "The titles that one list loves and the others don't mention." : next ? "What you own and haven't watched." : ""), pick("take", "How many", [[10, "First 10"], [25, "First 25"], [50, "First 50"], [100, "First 100"], [250, "First 250"], [500, "First 500"], [0, "All of them"]], () => { R.take = +R.take; redraw(R.at); }), go));
  redraw(R.at);
}
function whyThere(t) {
  const d = R.data, on = new Set(t.places.map((p) => p[0])), off = d.charts.filter((c) => !on.has(c.id));
  dialog(h("div", { className: "stack" }, h("h2", {}, `${t.title}${t.year ? ` (${t.year})` : ""}`), h("p", { style: "margin:0" }, `Number ${t.place.toLocaleString()} of ${d.titles.length.toLocaleString()}, on ${t.places.length.toLocaleString()} of ${plural(d.charts.length, "list")}, with ${Math.round(t.points).toLocaleString()} points.`),
    h("div", { className: "choices" }, t.places.map(([id, place, points]) => { const c = d.by.get(id); return h("div", { className: "kept" }, h("div", { className: "what" }, h("div", { className: "t" }, chartName(c)), h("div", { className: "s" }, place ? `Number ${place} of ${c.count.toLocaleString()}` : `One of ${plural(c.count, "title")}, no order`)), h("span", { className: "num" }, `${Math.round(points)} points`)); })),
    off.length > 0 && h("p", { className: "soft", style: "margin:0" }, `Not on ${names(off.map((c) => c.name), 6)}.`),
    h("div", { className: "buttons" }, h("button", { onclick: () => howCounted(() => whyThere(t)) }, "How is this counted?"), h("button", { className: "primary", onclick: closeDialog }, "Close"))));
}
function howCounted(back) {
  const go = typeof back === "function" ? back : closeDialog;
  dialog(h("div", { className: "stack" }, h("h2", {}, "How titles are counted"),
    h("p", { style: "margin:0" }, `“${LEAN.count}” goes by how many of the lists a title is on. Titles on as many lists are put in order by points.`),
    h("p", { style: "margin:0" }, "For the points, think of every list as a jury member who hands out points. First place gets 100 points and each next place a little less: number 10 gets 87, number 50 gets 55 and number 100 gets 38. The points from all lists are added up."),
    h("ul", {}, h("li", {}, "Only the place counts, not how long a list is. Number 10 is worth the same in a top 10 as in a top 500."), h("li", {}, "A list without an order gives all its titles the same: 73 points if it has up to 50 titles, and fewer if it is longer."),
      h("li", {}, "With equal points, the title on more lists goes first, then the one with the highest place, then the better rated one."), h("li", {}, `“${LEAN.high}” gives first places more points than the numbers above, compared with the other places.`)),
    h("div", { className: "buttons" }, h("button", { className: "primary", onclick: go }, typeof back === "function" ? "Back" : "Close"))));
}
/** Asks for the name, the kind and the folder, and makes the list. Titles you don't have are remembered with it. */
function listFromRanking(titles, d, tab) {
  const where = R.folder || "all lists", all = titles.length === (tab === "odd" ? oddOnes(d).length : d.titles.length);
  const [first, what] = { odd: [`Only on one list of ${where}`, "Titles that only one list mentions"], next: [`Watch next from ${where}`, "The most listed titles you hadn't watched"] }[tab] || [all ? `Most listed in ${where}` : `Top ${titles.length} of ${where}`, "Most listed titles"];
  const im = { name: first, charts: d.charts.map((c) => c.id), show: "all", left: [], folder: "",
    about: `${what}, from ${plural(d.charts.length, "list")} on ${new Date().toLocaleDateString(undefined, { dateStyle: "medium" })}.`,
    rows: titles.map((t, n) => ({ title: t.title, year: t.year, imdb: t.imdb, tmdb: t.tmdb, kind: t.kind, original: t.original, status: t.key ? "owned" : t.maybe ? "check" : "missing", keys: [t.key || t.maybe].filter(Boolean), key: t.key || t.maybe, use: !!t.key, n: n + 1 })) };
  const name = h("input", { value: im.name, required: true, maxLength: 200 }), folder = folderPick(), error = h("p", { className: "error", role: "alert" }), note = h("p", { className: "soft", style: "margin:0" }), go = h("button", { className: "primary" });
  const kind = h("select", { onchange: () => sync() }, h("option", { value: "playlist" }, "Playlist"), S.sections.map((s) => h("option", { value: s.id }, `Collection in ${s.title}`)));
  const target = () => (kind.value === "playlist" ? { kind: "playlist" } : { kind: "collection", section: +kind.value }), unsure = im.rows.filter((r) => r.status === "check").length;
  const sync = () => {
    const t = target(), keys = keysFor(im, t), shows = t.kind === "playlist" ? keys.map((k) => S.byKey.get(k)).filter((i) => i?.type === "show") : [];
    note.textContent = [`You have ${keys.length.toLocaleString()} of these ${plural(titles.length, "title")}${t.kind === "collection" ? " in that library" : ""}.`, keys.length < titles.length && "The others are saved with the list, so you can add them when you have them.",
      shows.length > 0 && `A playlist holds episodes, so ${plural(shows.length, "TV show brings", "TV shows bring")} ${plural(shows.reduce((n, i) => n + (i.episodes || 0), 0), "episode")}.`, unsure > 0 && `${plural(unsure, "title")} may be yours too, but the year or name is a little different.`].filter(Boolean).join(" ");
    go.textContent = `Create ${t.kind}`; go.disabled = !keys.length;
  };
  // The page of an import shows every title, and can also add them to a list that is there already.
  const look = () => { closeDialog(); Object.assign(im, { name: name.value, folder: folder.value.trim(), to: kind.value === "playlist" ? "playlist" : "c" + kind.value }); S.imported = im; showImport(); };
  dialog(h("form", { onsubmit: async (e) => {
    e.preventDefault(); error.textContent = "";
    const t = target(), title = name.value.trim();
    if (S.lists.some((l) => l.kind === t.kind && (t.kind === "playlist" || l.section === t.section) && fold(l.title) === fold(title))) { error.textContent = `You have a ${t.kind} with that name already. Choose another one.`; return name.focus(); }
    im.folder = folder.value.trim(); go.disabled = true;
    const done = busy(`Creating ${title}…`);
    try { await holding(async () => { await putImport(im, t, title); closeDialog(); }); } catch (err) { error.textContent = err.message; go.disabled = false; } finally { done(); }
  } }, h("h2", {}, `New list with ${plural(titles.length, "title")}`), h("label", { className: "field" }, "Name", name), h("label", { className: "field" }, "Kind", kind), h("label", { className: "field" }, "Folder", folder), note, error,
  h("div", { className: "buttons" }, h("button", { type: "button", onclick: look }, unsure ? `Check ${plural(unsure, "title")} first` : "See the titles first"), h("span", { className: "grow" }), h("button", { type: "button", onclick: closeDialog }, "Cancel"), go)));
  sync(); name.focus(); name.select();
}
