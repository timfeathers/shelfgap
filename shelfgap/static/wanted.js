"use strict";
// The Wanted page: everything you're missing in one list, and movies missing from a series.
const G = { tab: "all", data: null, q: "", from: "", kind: "", sort: "most", show: "now", own: "", order: "few", where: "" };
const byName = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
let wantedTimer;
async function showGaps(tab, keep) {
  clearTimeout(wantedTimer);
  if (tab) { G.tab = tab; G.q = ""; }
  if (!keep) { S.view = { name: "wanted" }; S.target = null; document.body.classList.remove("show-side"); drawSide(); $("main").replaceChildren(h("div", { className: "empty soft" }, "Loading…")); }
  await attempt(async () => {
    const asked = G.tab, d = await api(asked === "all" ? "/api/wanted" : "/api/series");
    if (S.view.name !== "wanted" || G.tab !== asked) return;
    if (d.where) Object.assign(W, { country: d.where.country, services: d.where.services });
    G.data = d; drawGaps(keep);
  });
}
const setUnwanted = (marks, on) => api("/api/unwanted", "POST", { marks, on });
async function checkSeries(key) {
  await attempt(async () => {
    const r = await api("/api/series/check", "POST", key ? { tmdb_key: key } : {});
    if (S.view.name !== "wanted") return;
    if (r.need_key) return $("main").replaceChildren(gapTabs(), keyForm(r.refused, "the series your movies belong to", checkSeries));
    await showGaps(null, true);
  });
}
function gapTabs(...more) {
  return h("div", { className: "bar" }, h("div", { className: "tabs" }, ...[["all", "Everything missing"], ["series", "Movie series"]].map(([id, name]) =>
    h("button", { "aria-pressed": String(G.tab === id), onclick: () => showGaps(id) }, name))), h("span", { className: "grow" }), ...more);
}
/** What the background check is doing. Redraws itself, so the list below stays where it is. */
function gapState() {
  const box = h("div", { className: "bar", hidden: true });
  const draw = (d) => {
    box.hidden = !d.running && !d.error && d.checked > 0;
    if (d.running) box.replaceChildren(h("span", {}, d.total ? `Looking up series on TMDB: ${d.done.toLocaleString()} of ${plural(d.total, "movie")}.` : "Looking up series on TMDB."), d.total > 0 && h("progress", { max: d.total, value: d.done, "aria-label": "Progress", style: "flex:1;min-width:120px" }) || "");
    else if (d.error) box.replaceChildren(h("span", { className: "error grow" }, d.error), h("button", { onclick: () => checkSeries() }, "Try again"));
    else if (!d.checked) box.replaceChildren(h("span", { className: "grow" }, "Shelfgap can find the movies missing from series you own part of. It sends TMDB the numbers of your movies. The first check takes about 20 minutes in the background, and later ones only look at new movies."), h("button", { className: "primary", onclick: () => checkSeries() }, "Check my movies"));
    if (d.running) wantedTimer = setTimeout(async () => {
      if (!box.isConnected) return;
      let now;
      try { now = await api("/api/series/state", "GET", undefined, false); } catch { now = d; } // try again next time
      if (box.isConnected) now.running ? draw(now) : $("dialog").open ? draw(d) : showGaps(null, true);
    }, 4000);
  };
  draw(G.data);
  return box;
}
let gapRows;
function drawGaps(keep) {
  const at = keep && gapRows?.el.isConnected ? gapRows.at : 0;
  G.tab === "all" ? drawWanted(at) : drawSeries(at);
}
const gapPick = (key, label, options, then) => h("select", { "aria-label": label, onchange: (e) => { G[key] = e.target.value; then(); } }, ...options.map(([v, t]) => h("option", { value: v, selected: G[key] === v }, t)));
const gapFind = (label, then) => h("input", { type: "search", value: G.q, placeholder: label, "aria-label": label, oninput: (e) => { G.q = e.target.value; then(); } });

function drawWanted(at) {
  const d = G.data, count = h("span", { className: "soft" }), newest = (t) => t.date || String(t.year || "");
  const visible = () => {
    const q = fold(G.q), out = d.titles.filter((t) => t.skip === (G.from === "skip") && (!G.from || G.from === "skip" || t.from.some((f) => f.type === G.from)) && (!G.kind || (t.kind === "show") === (G.kind === "show")) && OFFERS[G.where][1](t.offers)
      && (!q || fold(`${t.title} ${t.from.map((f) => f.name).join(" ")}`).includes(q)));
    const title = (a, b) => byName.compare(a.title, b.title), rated = (t) => (t.votes >= 20 ? t.score : 0);
    const by = { most: (a, b) => b.from.length - a.from.length || rated(b) - rated(a) || title(a, b), rated: (a, b) => rated(b) - rated(a) || title(a, b), new: (a, b) => newest(b).localeCompare(newest(a)) || title(a, b), title };
    return out.sort(by[G.sort]);
  };
  const redraw = (keepAt) => { const data = visible(); count.textContent = plural(data.length, "title"); empty.hidden = data.length > 0; gapRows.el.hidden = !data.length; gapRows.set(data, keepAt ? undefined : 0); };
  gapRows = new Rows((t) => {
    const about = t.from.length > 1 ? `Wanted by ${t.from.length}: ${names(t.from.map((f) => f.name), 3)}` : t.from[0].name, can = offerText(t.offers);
    return wanted(t, h("div", { className: "row" }, t.poster ? tmdbCover(t.poster) : wantedCover(t),
      h("div", { className: "what" }, opener("w" + t.marks[0], (t.title || t.imdb || "Unknown title") + (t.year ? ` (${t.year})` : "")), h("div", { className: "s", title: t.from.map((f) => f.name).join(", ") }, can && h("span", { className: mineOf(t.offers).length ? "can mine" : "can" }, can), can && " · ", about)),
      h("span", { className: "num" }, t.votes >= 20 ? `★ ${t.score.toFixed(1)}` : ""),
      h("button", { onclick: () => attempt(async () => { await setUnwanted(t.marks, !t.skip); t.skip = !t.skip; redraw(true); }) }, t.skip ? "Put back" : "Don't need")));
  });
  const csv = (v) => { const t = String(v ?? ""); return `"${(/^[=+\-@]/.test(t) ? "'" + t : t).replace(/"/g, '""')}"`; };
  const save = () => download("wanted.csv", "\ufeffTitle,Year,Type,IMDb ID,TMDB ID,Wanted by,Stream,Free,Rent,Buy\n" + visible().map((t) => [t.title, t.year, t.kind === "show" ? "TV show" : "Movie", t.imdb, t.tmdb, t.from.map((f) => f.name).join("; "), ...["stream", "free", "rent", "buy"].map((k) => (t.offers?.[k] || []).join("; "))].map(csv).join(",")).join("\n") + "\n");
  const empty = h("div", { className: "empty", hidden: true }, h("h1", {}, "Nothing here"), h("p", {}, "This page collects what is missing from the lists you import, from movie series, and from people you keep. To keep a person, open their page, choose Movies you don't have and tick Keep in Wanted."));
  $("main").replaceChildren(gapTabs(count, h("button", { onclick: save }, "Save as CSV"), d.checked > 0 && !d.running ? h("button", { onclick: () => checkSeries() }, "Check now") : ""), gapState(), whereState(),
    h("div", { className: "bar" }, gapFind("Find a title, list, series or person", () => redraw()),
      gapPick("from", "Wanted by", [["", "Wanted by anything"], ["list", "Wanted by a list"], ["series", "Missing from a series"], ["person", "By people you keep"], ["skip", "Don't need"]], () => redraw()),
      gapPick("kind", "Type", [["", "Movies and shows"], ["movie", "Movies"], ["show", "TV shows"]], () => redraw()),
      gapPick("sort", "Sort", [["most", "Most wanted first"], ["rated", "Best rated"], ["new", "Newest first"], ["title", "By title"]], () => redraw()), d.where.checked > 0 && gapPick("where", "Where to watch", Object.entries(OFFERS).map(([k, [t]]) => [k, t]), () => redraw()), d.where.checked > 0 && h("button", { onclick: () => whereSettings() }, "My services"), viewBar(() => gapRows)), gapRows.el, empty, d.where.checked > 0 ? h("div", { className: "bar credit" }, creditJustWatch()) : "");
  redraw(); if (at) gapRows.at = at;
}

function drawSeries(at) {
  const d = G.data, count = h("span", { className: "soft" }), year = (p) => (p.date ? p.date.slice(0, 4) : "no date");
  for (const s of d.series) { s.now = s.parts.filter((p) => p.out && !p.key && !p.skip); s.later = s.parts.filter((p) => !p.out && !p.key); s.have = s.parts.filter((p) => p.key).length; s.of = s.parts.filter((p) => p.out || p.key).length; }
  const visible = () => {
    const q = fold(G.q), out = d.series.filter((s) => (G.show === "ignored" ? s.ignored : !s.ignored && (G.show === "now" ? s.now : s.later).length > 0) && (!G.own || (G.own === "two" ? s.have > 1 : s.now.length === 1)) && (!q || fold(`${s.name} ${s.parts.map((p) => p.title).join(" ")}`).includes(q)));
    const title = (a, b) => byName.compare(a.name, b.name), best = (s) => Math.max(0, ...s.now.map((p) => (p.votes >= 20 ? p.score : 0)));
    return out.sort({ few: (a, b) => a.now.length - b.now.length || b.have - a.have || title(a, b), rated: (a, b) => best(b) - best(a) || title(a, b), title }[G.order]);
  };
  const redraw = (keepAt) => { const data = visible(); count.textContent = G.show === "now" ? `${plural(data.reduce((n, s) => n + s.now.length, 0), "movie")} missing from ${plural(data.length, "series", "series")}` : plural(data.length, "series", "series"); empty.hidden = data.length > 0; gapRows.el.hidden = !data.length; gapRows.set(data, keepAt ? undefined : 0); };
  gapRows = new Rows((s) => {
    const list = G.show === "later" ? s.later : s.now, about = `You have ${s.have} of ${s.of}` + (list.length ? `. ${G.show === "later" ? "Coming" : "Missing"}: ${names(list.map((p) => `${p.title} (${year(p)})`), 4)}` : "");
    const row = h("div", { className: "row", "data-more": "" }, tmdbCover(s.poster), h("div", { className: "what" }, opener("s" + s.id, s.name), h("div", { className: "s", title: about }, about)),
      h("button", { onclick: () => attempt(async () => { await setUnwanted([`series:${s.id}`], !s.ignored); s.ignored = !s.ignored; redraw(true); }) }, s.ignored ? "Stop ignoring" : "Ignore"));
    wantedRows.set(row, () => seriesParts(s, () => { drawSeries(gapRows.at); }));
    return row;
  });
  const empty = h("div", { className: "empty", hidden: true }, h("h1", {}, d.running ? "Nothing found yet" : "Nothing here"), h("p", {}, d.running ? "Series show up here as they are found." : d.checked ? "No series matches what you chose above." : "Check your movies first."));
  $("main").replaceChildren(gapTabs(count, d.checked > 0 && !d.running ? h("button", { onclick: () => checkSeries() }, "Check now") : ""), gapState(),
    h("div", { className: "bar" }, gapFind("Find a series or movie", () => redraw()),
      gapPick("show", "Show", [["now", "Missing now"], ["later", "Coming up"], ["ignored", "Ignored"]], () => redraw()),
      gapPick("own", "You own", [["", "You own at least one"], ["two", "You own two or more"], ["last", "Only one missing"]], () => redraw()),
      gapPick("order", "Sort", [["few", "Fewest missing first"], ["rated", "Best rated missing"], ["title", "By name"]], () => redraw()), viewBar(() => gapRows)), gapRows.el, empty);
  redraw(); if (at) gapRows.at = at;
}
/** Every movie of a series, in order of release. */
function seriesParts(s, changed) {
  const again = () => seriesParts(s, changed), today = new Date().toISOString().slice(0, 10);
  const box = dialog(h("button", { type: "button", className: "icon shut", "aria-label": "Close", onclick: closeDialog }, "✕"), h("h2", { id: "details-title" }, s.name),
    ...s.parts.map((p) => {
      const row = h("div", { className: "part-row", "data-more": "" }, p.poster ? h("img", { className: "poster", alt: "", loading: "lazy", referrerPolicy: "no-referrer", src: `https://image.tmdb.org/t/p/w92${p.poster}`, onerror: (e) => e.target.replaceWith(tmdbCover("")) }) : tmdbCover(""),
        h("div", { className: "what" }, opener("p" + p.tmdb, p.title + (p.date ? ` (${p.date.slice(0, 4)})` : "")), h("div", { className: "s" }, p.key ? "✓ In your library" : p.skip ? "You don't need this one" : p.out ? "Missing" : p.date > today ? `Expected ${day(p.date)}` : "No date yet")),
        !p.key && h("button", { type: "button", onclick: () => attempt(async () => { await setUnwanted([`movie:${p.tmdb}`], !p.skip); p.skip = !p.skip; again(); changed?.(); }) }, p.skip ? "Put back" : "Don't need"));
      wantedRows.set(row, () => (p.key ? showDetails(p.key) : showWanted({ title: p.title, original: p.original, year: +p.date.slice(0, 4) || null, tmdb: p.tmdb, kind: "movie", maybe: p.maybe })));
      return row;
    }), h("p", { className: "soft small-print" }, "Series come from TMDB. Shelfgap uses the TMDB API but is not endorsed or certified by TMDB."));
  box.className = "more"; box.setAttribute("aria-labelledby", "details-title");
}
