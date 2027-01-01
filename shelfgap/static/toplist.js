"use strict";
// Importing a list of episodes, such as the 25 best of a series, or of several together.
const seriesName = (i) => i.title + (i.year && !i.title.includes(`(${i.year})`) ? ` (${i.year})` : "");
/** Boxes to choose series in, one for each. Left empty, the list itself has to say it. */
function seriesBoxes(names, changed, hint = "Leave empty if the list says it") {
  const shows = [...S.byKey.values()].filter((i) => i.type === "show").sort((a, b) => byName.compare(a.title, b.title));
  const boxes = h("div", { className: "boxes" }), inputs = () => [...boxes.querySelectorAll("input")];
  const tidy = () => { const all = inputs(); all.forEach((x) => { x.nextSibling.hidden = all.length < 2 && !x.value; }); changed(all.map((x) => x.value)); };
  const add = (value = "") => {
    const input = h("input", { list: "series-names", value, placeholder: boxes.children.length ? "Another series" : hint, "aria-label": "Series", oninput: tidy, onchange: () => el.onpick?.(),
      onkeydown: (e) => { if (e.key === "Enter" && el.onpick) { e.preventDefault(); el.onpick(); } } });
    boxes.append(h("span", { className: "box" }, input, h("button", { type: "button", className: "x", title: "Remove", "aria-label": "Remove this series", onclick: () => {
      const had = input.value.trim(); if (inputs().length > 1) input.parentNode.remove(); else input.value = "";
      tidy(); (inputs().at(-1)).focus(); if (had) el.onpick?.();
    } }, "×")));
    return input;
  };
  const el = h("div", { className: "series" }, h("span", {}, "Which series?"), boxes,
    h("button", { type: "button", onclick: () => { const free = inputs().find((x) => !x.value.trim()) || add(); tidy(); free.focus(); } }, "Add another series"),
    h("datalist", { id: "series-names" }, ...shows.map((i) => h("option", { value: seriesName(i) }))));
  (names.length ? names : [""]).forEach((n) => add(n)); tidy();
  el.keys = () => [...new Set(inputs().filter((x) => fold(x.value)).map((input) => {
    const q = fold(input.value), same = shows.filter((i) => fold(seriesName(i)) === q), called = shows.filter((i) => fold(i.title) === q), like = shows.filter((i) => fold(seriesName(i)).includes(q));
    const found = [same, called, like].find((x) => x.length) || [];
    if (found.length !== 1) { input.focus(); throw new Error(found.length ? `You have ${found.length} series that fit "${input.value.trim()}". Choose one from the suggestions.` : `There is no series "${input.value.trim()}" in your library.`); }
    return found[0].key;
  }))];
  return el;
}
/** Returns what the review page works with, or null if it isn't clear which series it is. */
async function readEpisodes(text, shows, link) {
  const r = await api("/api/import/episodes", "POST", { text, shows }, "Finding the episodes…");
  if (r.need_show) return null;
  const rows = r.rows.map((x, n) => ({ ...x, n: n + 1, at: 0, use: x.status === "owned" && x.picks[0].some((e) => e.key) }));
  const ranks = rows.map((x) => x.rank).filter(Boolean), show = r.shows.length === 1 ? r.shows[0] : null;
  return { top: true, show, shows: r.shows, text: r.text, link: r.link || link || "", name: show ? `Best of ${show.title}` : (r.name || "Best episodes").slice(0, 200), rows, left: r.left, see: "all", order: ranks.length >= rows.length * 0.8 ? "best" : "list", ranked: ranks.length >= rows.length * 0.8 };
}
const spotOf = (e) => (e.season ? `S${e.season}E${e.number}` : `Special ${e.number}`);
function showTop() {
  const im = S.imported, count = (s) => im.rows.filter((r) => r.status === s).length, pick = (r) => r.picks[r.at] || [], have = (r) => pick(r).filter((e) => e.key);
  const called = (p, but) => p.map((e, n) => `${!im.show && e.show && e.show !== p[n - 1]?.show ? `${e.show} ` : ""}${spotOf(e)}${e.title && fold(e.title) !== fold(but || "") ? ` ${e.title}` : ""}`).join(" and ");
  const rows = new Rows((r) => h("div", { className: "row" + (r.use ? " on" : ""), "data-more": have(r)[0]?.key || null },
    h("label", {}, h("input", { type: "checkbox", checked: r.use, disabled: !have(r).length, "aria-label": `Use ${r.title}`, "data-f": "c" + r.n, onchange: (e) => { r.use = e.target.checked; rows.paint(); sync(); } })),
    h("span", { className: "num pos-n" }, r.rank || r.n),
    have(r).length ? poster(have(r)[0].key) : h("span", { className: "poster" }),
    h("div", { className: "what" }, opener(have(r)[0]?.key, r.title || called(pick(r))),
      h("div", { className: "s" }, r.status === "check" ? (r.picks.length > 1 ? "Which one is it?" : `Is it ${called(pick(r))}?`) : [called(pick(r), r.title), r.status === "missing" ? "not in your library" : have(r).length < pick(r).length && "you have part of it"].filter(Boolean).join(" · ").replace(/^n/, "N"))),
    r.status === "check" && r.picks.length > 1 && h("select", { className: "which", "aria-label": `Match for ${r.title}`, "data-f": "w" + r.n, onchange: (e) => { r.at = +e.target.value; r.use = true; rows.paint(); sync(); } }, ...r.picks.map((p, n) => h("option", { value: n, selected: n === r.at }, called(p)))),
    r.status === "check" && h("button", { "data-f": "y" + r.n, onclick: () => decide(r, true) }, "Yes"),
    r.status === "check" && h("button", { "data-f": "x" + r.n, title: "I don't have this one", onclick: () => decide(r, false) }, "No")), { foot: count("check") ? 78 : 38 });
  const decide = (r, yes) => {
    const before = { ...r }, at = rows.at, redraw = () => { if (S.imported === im && S.view.name === "import") { showTop(); S.topRows.at = at; } };
    Object.assign(r, yes ? { status: "owned", picks: [pick(r)], at: 0, use: true } : { status: "missing", picks: [], at: 0, use: false });
    if (im.see === "check" && !count("check")) im.see = "all";
    redraw();
    toast(yes ? `${called(pick(r))} it is.` : `${r.title} counts as missing.`, "Undo", () => { Object.assign(r, before); redraw(); });
  };
  const spots = (e) => e.season * 1000 + e.number, late = (r) => { const e = have(r)[0]; return e.season ? spots(e) : 1e7 + e.number; };
  const inOrder = () => {
    const list = im.rows.filter((r) => r.use && have(r).length);
    if (im.order === "best") list.sort((a, b) => (a.rank || 1e6) - (b.rank || 1e6));
    if (im.order === "aired") list.sort((a, b) => late(a) - late(b));
    return [...new Set(list.flatMap((r) => have(r).map((e) => e.key)))];
  };
  const leftRows = new Rows((x) => h("div", { className: "row" }, h("div", { className: "what" }, h("div", { className: "t", title: x.text }, x.text))), { plain: true });
  const tabs = h("div", { className: "tabs" }), view = viewBar(() => rows);
  const filter = () => {
    const left = im.see === "left";
    tabs.replaceChildren(...[["all", "All", im.rows.length], ...Object.entries(TICK).map(([s, t]) => [s, t, count(s)]), ...(im.left.length ? [["left", "Left out", im.left.length]] : [])].map(([s, t, n]) =>
      h("button", { "aria-pressed": String(im.see === s), onclick: () => { im.see = s; filter(); } }, `${t} ${n.toLocaleString()}`)));
    leftRows.el.hidden = !left; rows.el.hidden = view.hidden = left;
    left ? leftRows.set(im.left, 0) : rows.set(im.rows.filter((r) => im.see === "all" || r.status === im.see), 0);
  };
  const name = h("input", { value: im.name, placeholder: "Name for the new playlist", "aria-label": "Name", maxLength: 200, oninput: (e) => { im.name = e.target.value; im.renamed = true; } });
  const to = h("select", { "aria-label": "Where to put them", onchange: (e) => { im.to = e.target.value; sync(); } }, h("option", { value: "" }, "New playlist"), ...listOptions(S.lists.filter((l) => !l.smart && l.kind === "playlist"), (l) => h("option", { value: l.key }, `Add to ${l.title}`)));
  to.value = im.to || ""; if (to.selectedIndex < 0) to.value = "";
  const order = h("select", { "aria-label": "Order", onchange: (e) => { im.order = e.target.value; } }, ...[im.ranked && ["best", "Best first"], ["list", "In the list's order"], im.show && ["aired", "In season order"]].filter(Boolean).map(([v, t]) => h("option", { value: v }, t)));
  order.value = im.order;
  const go = h("button", { className: "primary", onclick: () => save() });
  let saving = false;
  const sync = () => { const n = inOrder().length; name.hidden = !!to.value; go.disabled = saving || !n; go.textContent = `${to.value ? "Add" : "Create with"} ${plural(n, "episode")}`; };
  const save = async () => {
    const keys = inOrder(), list = S.lists.find((l) => l.kind === "playlist" && String(l.key) === to.value), title = name.value.trim();
    if (saving) return;
    if (!list && !title) { toast("Give the new playlist a name first."); return name.focus(); }
    saving = true; sync();
    await attempt(async () => {
      const what = `${list ? "Adding" : `Creating ${title} with`} ${plural(keys.length, "episode")}…`;
      const r = list ? await api(path(list) + "/items", "POST", { items: keys }, what) : await api("/api/lists", "POST", { kind: "playlist", title, items: keys, keep_order: true }, what);
      S.imported = null; S.importKind = ""; S.importSeries = [];
      await loadLists();
      const made = list || S.lists.find((l) => l.kind === "playlist" && l.key === r.key) || { kind: "playlist", key: r.key, title };
      await openList(made);
      toast(list ? report(list, r) : `Created ${title} with ${plural(r.added, "episode")}.`);
    });
    saving = false; if (S.imported === im) sync();
  };
  // The list can be about other series than Shelfgap thought, or about more of them.
  const other = seriesBoxes(im.shows.map(seriesName), () => {}, "Only look in this series");
  other.firstChild.textContent = "Looking in"; other.onpick = () => attempt(async () => {
    const shows = other.keys(), now = im.shows.map((s) => s.key);
    if (!shows.length || (shows.length === now.length && shows.every((k) => now.includes(k)))) return;
    const next = await readEpisodes(im.text, shows, im.link);
    if (S.imported !== im || S.view.name !== "import") return;
    S.importSeries = next.shows.map(seriesName);
    S.imported = Object.assign(next, { to: im.to, ...(im.renamed && { name: im.name, renamed: true }) }); showTop();
  });
  const missing = im.rows.filter((r) => r.status === "missing");
  S.topRows = rows;
  $("main").replaceChildren(h("div", { className: "bar" }, h("h1", { style: "flex: 1 1 240px" }, `You have ${count("owned").toLocaleString()} of ${plural(im.rows.length, "episode")}`),
    missing.length > 0 && h("button", { onclick: () => download("missing-episodes.txt", missing.map((r) => `${im.show?.title || pick(r)[0]?.show || ""} ${pick(r).map(spotOf).join(" ")} ${r.title}`.replace(/ +/g, " ").trim()).join("\n") + "\n") }, "Save missing episodes"),
    h("button", { onclick: () => { S.imported = null; showImport(); } }, "Start over")),
  h("div", { className: "bar" }, other), h("div", { className: "bar" }, tabs, view), rows.el, leftRows.el, h("div", { className: "bar picked" }, to, name, order, h("span", { className: "grow" }), go));
  filter(); sync();
}
