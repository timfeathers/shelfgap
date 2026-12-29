"use strict";
// Sources: each list you imported, as it was published. And one ranking made from all of them.
const LEAN = { even: "Balanced", many: "Favor being on many lists", high: "Favor high places" };
const R = { data: null, tab: "all", have: "", lean: "even", q: "", take: 100, at: 0, off: new Set((() => { try { return JSON.parse(localStorage.getItem("sources-off")) || []; } catch { return []; } })()) };
const onDay = (at) => (at ? new Date(at * 1000).toLocaleDateString(undefined, { dateStyle: "medium" }) : "");
const loadCharts = async () => { S.charts = (await api("/api/charts")).charts; };
const chartsOf = (l) => S.charts.filter((c) => c.lists.some((x) => same(x, l)));
const chartName = (c) => (c.link ? h("a", { href: c.link, target: "_blank", rel: "noopener noreferrer" }, c.name) : c.name);
const chartFacts = (c) => [plural(c.count, "title"), c.ranked ? "in order" : "no order", c.at ? `imported ${onDay(c.at)}` : "imported before sources were kept apart"];

function importTabs(here) {
  const tab = (id, text, go) => h("button", { "aria-pressed": String(here === id), onclick: go }, text);
  return h("div", { className: "bar" }, h("div", { className: "tabs" }, tab("import", "Import a list", () => showImport()), tab("sources", `Sources ${S.charts.length.toLocaleString()}`, showSources), tab("ranking", "Combined ranking", showRanking)));
}
function openTab(id) {
  S.view = { name: "import", tab: id }; S.target = null; document.body.classList.remove("show-side"); drawSide();
}
const importPage = (tab) => (tab === "sources" ? showSources() : tab === "ranking" ? showRanking() : showImport());

// --- the sources ---------------------------------------------------------------
function showSources() {
  openTab("sources");
  const rows = new Rows((c) => h("div", { className: "row" },
    h("label", { title: "Count it in the combined ranking" }, h("input", { type: "checkbox", checked: !R.off.has(c.id), "aria-label": `Count ${c.name} in the ranking`, "data-f": "c" + c.id, onchange: (e) => { e.target.checked ? R.off.delete(c.id) : R.off.add(c.id); localStorage.setItem("sources-off", JSON.stringify([...R.off])); say(); } })),
    h("div", { className: "what" }, h("div", { className: "t" }, chartName(c)), h("div", { className: "s", title: usedIn(c) }, [...chartFacts(c), usedIn(c)].filter(Boolean).join(" · "))),
    h("button", { onclick: () => editChart(c, showSources) }, "Edit"),
    h("button", { className: "icon", "aria-label": `Delete ${c.name}`, title: "Delete this source", onclick: async () => {
      if (!(await ask(`Delete the source ${c.name}?`, "It no longer counts in the ranking. Your playlists and collections stay as they are.", "Delete", true))) return;
      await attempt(async () => { await api(`/api/charts/${c.id}`, "DELETE"); await loadCharts(); showSources(); });
    } }, "✕")), { plain: true });
  const usedIn = (c) => { const l = c.lists.map((x) => S.lists.find((y) => same(x, y))?.title).filter(Boolean); return l.length ? `in ${names(l, 3)}` : ""; };
  const count = h("span", { className: "grow soft" }), say = () => { const n = S.charts.filter((c) => !R.off.has(c.id)).length; count.textContent = `${n.toLocaleString()} of ${plural(S.charts.length, "source")} counted in the ranking. Untick one to leave it out.`; };
  $("main").replaceChildren(importTabs("sources"), ...(S.charts.length ? [h("div", { className: "bar" }, count), rows.el]
    : [h("div", { className: "empty" }, h("h1", {}, "No sources yet"), h("p", {}, "Every list you import is kept here as it was published, with its name and link. You can put several in one playlist, or combine them all into one ranking."))]));
  say(); if (S.charts.length) rows.set(S.charts, 0);
}
function editChart(c, then) {
  const name = h("input", { value: c.name, required: true, maxLength: 200 }), link = h("input", { value: c.link, inputMode: "url", placeholder: "https://…" }), ranked = h("input", { type: "checkbox", checked: c.ranked }), error = h("p", { className: "error", role: "alert" });
  dialog(h("form", { onsubmit: async (e) => {
    e.preventDefault(); error.textContent = "";
    try { await holding(async () => { await api(`/api/charts/${c.id}`, "PATCH", { name: name.value, link: link.value, ranked: ranked.checked }); await loadCharts(); closeDialog(); then(); }); } catch (err) { error.textContent = err.message; }
  } }, h("h2", {}, "Edit source"), h("label", { className: "field" }, "Name", name), h("label", { className: "field" }, "Link, if there is one", link),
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
  const ids = S.charts.filter((c) => !R.off.has(c.id)).map((c) => c.id), view = S.view;
  if (!ids.length) return $("main").replaceChildren(importTabs("ranking"), h("div", { className: "empty" }, h("h1", {}, "Nothing to combine yet"), h("p", {}, S.charts.length ? "Tick at least one list under Sources." : "Import a few top lists first. Each movie then gets points for every list it is on and for how high it is there, and you see them all in one ranking.")));
  $("main").replaceChildren(importTabs("ranking"), h("div", { className: "empty soft" }, "Loading…"));
  await attempt(async () => {
    const d = await api("/api/ranking", "POST", { charts: ids, lean: R.lean }, "Combining your lists…");
    if (S.view !== view) return;
    d.titles.forEach((t, n) => { t.place = n + 1; });
    d.by = new Map(d.charts.map((c) => [c.id, c])); R.data = d; drawRanking();
  });
}
/** Titles that only one list has, the ones it puts highest first. */
const oddOnes = (d) => d.titles.filter((t) => t.places.length === 1).sort((a, b) => (a.places[0][1] || 9999) - (b.places[0][1] || 9999) || (b.rating || 0) - (a.rating || 0) || a.place - b.place);
function drawRanking() {
  const d = R.data, total = d.charts.length, odd = R.tab === "odd", next = R.tab === "next", unseen = d.titles.filter((t) => S.byKey.get(t.key) && !S.byKey.get(t.key).watched), name = (id) => d.by.get(id).name;
  const visible = () => { const q = fold(R.q); return (odd ? oddOnes(d) : next ? unseen : d.titles).filter((t) => (next || !R.have || (R.have === "mine") === !!t.key) && (!q || (" " + fold(t.title)).includes(" " + q))); };
  const about = (t) => {
    const [first] = t.places, best = Math.min(...t.places.map((p) => p[1] || Infinity));
    if (odd) return first[1] ? `Number ${first[1]} on ${name(first[0])}, and on no other list` : `Only on ${name(first[0])}, which has no order`;
    const mine = next && S.byKey.get(t.key), has = mine && [mine.type === "show" ? plural(mine.episodes || 0, "episode") : mine.minutes > 0 && time(mine.minutes), mine.genres.slice(0, 2).join(", ")];
    return [...(has || []), `On ${t.places.length} of ${plural(total, "list")}`, best < Infinity && `highest at ${best}`, !t.key && (t.maybe ? "you may have it" : "not in your library")].filter(Boolean).join(" · ");
  };
  rankRows = new Rows((t, n) => {
    const row = h("div", { className: "row", "data-more": t.key }, h("span", { className: "num pos-n" }, odd || next ? n + 1 : t.place), t.key ? poster(t.key) : wantedCover(t),
      h("div", { className: "what" }, opener(t.key || "r" + t.place, t.title + (t.year ? ` (${t.year})` : "")), h("div", { className: "s", title: about(t) }, about(t))),
      h("span", { className: "num extra" }, t.rating ? `★ ${t.rating.toFixed(1)}` : ""), !odd && h("span", { className: "num" }, `${Math.round(t.points).toLocaleString()} points`), h("button", { "data-f": "y" + t.place, onclick: () => whyThere(t) }, "Why?"));
    return t.key ? row : wanted(t, row);
  });
  rankRows.el.addEventListener("scroll", () => { if (rankRows.el.isConnected) R.at = rankRows.at; });
  const redraw = (at = 0) => { const data = visible(); rankRows.el.hidden = !data.length; none.hidden = data.length > 0; rankRows.set(data, at); R.at = at; const n = Math.min(R.take || Infinity, data.length); go.textContent = `Make a list from the first ${n.toLocaleString()}`; go.disabled = !n; };
  const pick = (key, label, options, then) => h("select", { "aria-label": label, onchange: (e) => { R[key] = e.target.value; then(); } }, options.map(([v, t]) => h("option", { value: v, selected: String(R[key]) === String(v) }, t)));
  const tab = (id, text) => h("button", { "aria-pressed": String(R.tab === id), onclick: () => { R.tab = id; R.at = 0; drawRanking(); } }, text);
  const none = h("div", { className: "empty", hidden: true }, h("p", {}, "Nothing fits what you chose above."));
  const go = h("button", { className: "primary", onclick: () => listFromRanking(visible().slice(0, R.take || undefined), d, R.tab) });
  $("main").replaceChildren(importTabs("ranking"),
    h("div", { className: "bar" }, h("div", { className: "tabs" }, tab("all", `Ranking ${d.titles.length.toLocaleString()}`), tab("next", `Watch next ${unseen.length.toLocaleString()}`), tab("odd", `On one list only ${oddOnes(d).length.toLocaleString()}`)), h("span", { className: "soft" }, `From ${plural(total, "source")}`), h("button", { className: "quiet", onclick: howCounted }, "How is this counted?")),
    h("div", { className: "bar" }, h("input", { type: "search", value: R.q, placeholder: "Find a title", "aria-label": "Find a title", oninput: (e) => { R.q = e.target.value; redraw(); } }),
      !next && pick("have", "Which titles", [["", "All titles"], ["mine", "In your library"], ["not", "Not in your library"]], () => redraw()), !odd && pick("lean", "What counts most", Object.entries(LEAN), () => { R.at = 0; showRanking(); }), viewBar(() => rankRows)),
    ...(odd && total < 3 ? [h("div", { className: "bar soft" }, "This gets interesting with more lists. With only a few, most titles are on just one.")] : []), rankRows.el, none,
    h("div", { className: "bar picked" }, h("span", { className: "grow soft" }, odd ? "The titles that one list loves and the others don't mention." : next ? "The best of your combined ranking that you own and haven't watched." : ""), pick("take", "How many", [[10, "First 10"], [25, "First 25"], [50, "First 50"], [100, "First 100"], [250, "First 250"], [500, "First 500"], [0, "All of them"]], () => { R.take = +R.take; redraw(R.at); }), go));
  redraw(R.at);
}
function whyThere(t) {
  const d = R.data, on = new Set(t.places.map((p) => p[0])), off = d.charts.filter((c) => !on.has(c.id));
  dialog(h("div", { className: "stack" }, h("h2", {}, `${t.title}${t.year ? ` (${t.year})` : ""}`), h("p", { style: "margin:0" }, `Number ${t.place.toLocaleString()} of ${d.titles.length.toLocaleString()}, with ${Math.round(t.points).toLocaleString()} points from ${plural(t.places.length, "list")}.`),
    h("div", { className: "choices" }, t.places.map(([id, place, points]) => { const c = d.by.get(id); return h("div", { className: "kept" }, h("div", { className: "what" }, h("div", { className: "t" }, chartName(c)), h("div", { className: "s" }, place ? `Number ${place} of ${c.count.toLocaleString()}` : `One of ${plural(c.count, "title")}, no order`)), h("span", { className: "num" }, `${Math.round(points)} points`)); })),
    off.length > 0 && h("p", { className: "soft", style: "margin:0" }, `Not on ${names(off.map((c) => c.name), 6)}.`),
    h("div", { className: "buttons" }, h("button", { onclick: () => howCounted(() => whyThere(t)) }, "How is this counted?"), h("button", { className: "primary", onclick: closeDialog }, "Close"))));
}
function howCounted(back) {
  const go = typeof back === "function" ? back : closeDialog;
  dialog(h("div", { className: "stack" }, h("h2", {}, "How the ranking is counted"),
    h("p", { style: "margin:0" }, "Think of every list as a jury member who hands out points. First place gets 100 points and each next place a little less: number 10 gets 87, number 50 gets 55 and number 100 gets 38. The points from all lists are added up."),
    h("ul", {}, h("li", {}, "Only the place counts, not how long a list is. Number 10 is worth the same in a top 10 as in a top 500."), h("li", {}, "A list without an order gives all its titles the same: 73 points if it has up to 50 titles, and fewer if it is longer."),
      h("li", {}, "With equal points, the title on more lists goes first, then the one with the highest place, then the better rated one."), h("li", {}, `“${LEAN.many}” makes places matter less, and “${LEAN.high}” makes them matter more. The numbers above are for “${LEAN.even}”.`)),
    h("div", { className: "buttons" }, h("button", { className: "primary", onclick: go }, typeof back === "function" ? "Back" : "Close"))));
}
/** Goes through the same page as an import, so titles you don't have are remembered with the new list. */
function listFromRanking(titles, d, tab) {
  const [name, what] = { odd: ["On one list only", "Titles that only one list mentions"], next: ["Watch next", "The best titles you hadn't watched"] }[tab] || [`Best of ${plural(d.charts.length, "list")}`, "Combined ranking"];
  S.imported = { name, charts: d.charts.map((c) => c.id), show: "all", left: [],
    about: `${what}, from ${plural(d.charts.length, "list")} on ${new Date().toLocaleDateString(undefined, { dateStyle: "medium" })}.`,
    rows: titles.map((t, n) => ({ title: t.title, year: t.year, imdb: t.imdb, tmdb: t.tmdb, kind: t.kind, original: t.original, status: t.key ? "owned" : t.maybe ? "check" : "missing", keys: [t.key || t.maybe].filter(Boolean), key: t.key || t.maybe, use: !!t.key, n: n + 1 })) };
  showImport();
}
