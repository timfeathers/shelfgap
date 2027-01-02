"use strict";
// Plex's own filters, and the page of one person. Loaded before app.js, whose helpers it uses once running.
const plainFilters = () => ({ q: "", type: "", section: "", genre: "", decade: "", rating: "", unwatched: false, sort: "title", more: [], found: null });

// --- filters -----------------------------------------------------------------
/** Ask the server which titles fit the extra filters. The rest is filtered in the browser, as you type. */
let findRun;
async function findMore() {
  const f = S.f, run = findRun = {};
  if (!f.more.length) { f.found = null; return; }
  const r = await api("/api/filter", "POST", { conditions: f.more.map((c) => ({ field: c.field, ids: c.values.flatMap((v) => v.ids), not: c.not })) }, "Looking for titles that fit…");
  if (findRun === run) f.found = { keys: r.keys && new Set(r.keys), without: new Set(r.without) };
}
async function useFilters(change) {
  const before = S.f;
  change();
  S.libAt = 0;
  if (S.view.name === "library") { showLibrary(true); libCount.replaceChildren("Looking…"); }
  await attempt(async () => { try { await findMore(); } catch (e) { S.f = before; throw e; } });
  if (S.view.name === "library") showLibrary(true);
}
const setMore = (more) => useFilters(() => { S.f = { ...S.f, more }; });
/** Start again with one filter, from a title's details. */
async function filterBy(field, title, value) {
  S.person = null; S.view = { name: "library" };
  await useFilters(() => { S.f = { ...plainFilters(), sort: S.f.sort, more: [{ field, title, values: [value], not: false }] }; });
}
function chipText(c) {
  if (c.kind === "boolean") return `${c.not ? "Not " : ""}${c.title}`;
  const names = c.values.map((v) => v.title);
  return `${c.title}${c.not ? " is not" : ""}: ${(names.length > 3 ? [...names.slice(0, 2), `${names.length - 2} more`] : names).join(" or ")}`;
}
const chipList = (more, set) => more.map((c) => h("span", { className: "chip" },
  h("button", { title: "Change this filter", onclick: () => (c.kind === "boolean" ? chooseYes(c, c) : chooseValues(c, c)) }, chipText(c)),
  h("button", { className: "off", "aria-label": `Remove ${chipText(c)}`, onclick: () => set(more.filter((x) => x !== c)) }, "✕")));
function chips() {
  const f = S.f;
  if (!f.more.length) return [];
  return [h("div", { className: "bar chips" }, chipList(f.more, setMore),
  h("button", { className: "quiet", onclick: () => useFilters(() => { S.f = { ...plainFilters(), sort: f.sort }; }) }, "Clear all filters"))];
}
const GROUPS = [["People", ["actor", "director", "writer", "producer"]], ["About the title", ["genre", "year", "contentRating", "studio", "network", "country"]],
  ["Picture, sound and subtitles", ["resolution", "hdr", "dovi", "hdr10plus", "atmos", "videoCodec", "audioCodec", "audioLayout", "audioLanguage", "subtitleLanguage", "subtitleCodec"]]];
let filterFields = null;
async function chooseFilter() {
  await attempt(async () => {
    filterFields ||= (await api("/api/filters", "GET", undefined, "Asking Plex for its filters…")).fields;
    const left = new Set(filterFields.map((f) => f.field));
    const parts = [...GROUPS, ["In Plex", null]].map(([name, wanted]) => {
      const list = (wanted || [...left]).map((x) => filterFields.find((f) => f.field === x)).filter((f) => f && left.delete(f.field));
      return list.length > 0 && h("section", {}, h("h3", {}, name), h("div", { className: "tabs" }, list.map((f) => h("button", { type: "button", onclick: () => (f.kind === "boolean" ? chooseYes(f) : chooseValues(f)) }, f.title))));
    });
    dialog(h("div", { className: "stack fields" }, h("h2", {}, "Add a filter"), parts,
      h("p", { className: "soft" }, "Each filter narrows the list further. For shows, the picture, sound and subtitle filters find shows with at least one episode that fits."),
      h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"))));
  });
}
function putFilter(old, next) {
  closeDialog();
  // The surprise page picks from the same filters as the library.
  const { more, set } = S.view.name === "surprise" ? mixFilters : { more: () => S.f.more, set: setMore };
  set(old ? more().map((c) => (c === old ? next : c)) : [...more(), next]);
}
function chooseYes(f, old) {
  const put = (not) => putFilter(old, { field: f.field, title: f.title, kind: "boolean", values: [{ title: f.title, ids: ["1"] }], not });
  dialog(h("div", { className: "stack" }, h("h2", {}, f.title), h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"),
    h("button", { type: "button", onclick: () => put(true) }, "Leave these out"), h("button", { type: "button", className: "primary", onclick: () => put(false) }, "Show only these"))));
}
function chooseValues(f, old) {
  const chosen = new Map((old?.values || []).map((v) => [v.title, v])), box = h("div", { className: "choices" }, h("p", { className: "soft" }, "Loading…")), go = h("button", { className: "primary" });
  const not = h("select", { "aria-label": "How to use it" }, h("option", { value: "" }, "Is any of these"), h("option", { value: "1", selected: !!old?.not }, "Is none of these"));
  const people = GROUPS[0][1].includes(f.field), soft = (text) => h("p", { className: "soft" }, text);
  const count = () => { go.disabled = !chosen.size; go.textContent = chosen.size > 1 ? `Use ${chosen.size}` : "Use"; };
  let run, timer;
  const draw = async (q) => {
    const now = run = {};
    try {
      const r = await api(`/api/filters/${encodeURIComponent(f.field)}?q=${encodeURIComponent(q)}`, "GET", undefined, false);
      if (run !== now) return;
      const rows = q ? r.values : [...chosen.values(), ...r.values.filter((v) => !chosen.has(v.title))];
      box.replaceChildren(...(rows.length ? rows.map((v) => h("label", { className: "choice" }, h("input", { type: "checkbox", checked: chosen.has(v.title), onchange: (e) => { e.target.checked ? chosen.set(v.title, v) : chosen.delete(v.title); count(); } }), v.title))
        : [soft(q ? "Nothing with that name in your library." : "Your library has nothing to choose from here.")]),
      ...(r.more ? [soft(`${r.more.toLocaleString()} more. Type to find them.`)] : f.field === "actor" && !q ? [soft("Type a name to find anyone else in a cast.")] : []));
    } catch (e) { if (run === now) box.replaceChildren(h("p", { className: "error" }, e.message)); }
  };
  const find = h("input", { type: "search", placeholder: people ? "Type a name" : "Type to find", "aria-label": `Find: ${f.title}`, oninput: (e) => { clearTimeout(timer); timer = setTimeout(() => draw(e.target.value.trim()), 200); } });
  count(); draw("");
  dialog(h("form", { onsubmit: (e) => { e.preventDefault(); if (chosen.size) putFilter(old, { field: f.field, title: f.title, kind: f.kind, values: [...chosen.values()], not: !!not.value }); } },
    h("h2", {}, f.title), not, find, box, h("div", { className: "buttons" }, !old && h("button", { type: "button", onclick: chooseFilter }, "Back"), h("button", { type: "button", onclick: closeDialog }, "Cancel"), go)));
  find.focus();
}

// --- one person --------------------------------------------------------------
const ROLES = { actor: "Acting", director: "Directing", writer: "Writing", producer: "Producing" };
let personRun;
async function showPerson(name, known) {
  await attempt(async () => {
    const run = personRun = {}, view = S.view, before = S.person, window = $("dialog").open;
    const { roles } = await api("/api/person", "POST", { name, known }, `Finding everything with ${name}…`);
    // Someone who closed the window or went elsewhere in the meantime doesn't want this page any more.
    if (personRun !== run || S.view !== view || S.person !== before || (window && !$("dialog").open)) return;
    closeDialog();
    // Remember where this started, even after going from one person to another.
    const from = S.person?.from || { f: S.f, at: S.libAt, view: S.view, tab: S.tab, listAt: (S.view.name === "list" && (S.tab === "missing" ? missRows : listRows)?.at) || 0, open: S.open };
    const sets = Object.fromEntries(Object.entries(roles).map(([r, keys]) => [r, new Set(keys)]));
    sets.all = new Set(Object.values(roles).flat());
    S.person = { name, sets, tab: "all", from, missing: null, everything: false };
    S.f = { ...plainFilters(), sort: "year" }; S.libAt = 0;
    showLibrary();
  });
}
function leavePerson() {
  const { from } = S.person;
  S.person = null; S.f = from.f; S.libAt = from.at;
  return from;
}
async function backFromPerson() {
  const { view, tab, listAt, open } = leavePerson();
  if (view.name === "list") { await openList(open, false, tab); const rows = tab === "missing" ? missRows : listRows; if (rows) rows.at = listAt; }
  else if (view.name === "drive") showDrive(view.path);
  else if (view.name === "missing") view.tab === "soon" ? showSoon() : showMissing();
  else if (view.name === "import") importPage(view.tab);
  else if (view.name === "wanted") showGaps();
  else if (view.name === "surprise") surpriseMe();
  else if (view.name === "cleanup") showCleanup();
  else if (view.name === "records") showRecords();
  else if (view.name === "mistakes") showMistakes();
  else if (view.name === "naming") showNaming();
  else if (view.name === "credits") showCredits();
  else showLibrary();
}
function personBar() {
  const p = S.person;
  if (!p) return [];
  const held = (r) => S.items.reduce((n, i) => n + p.sets[r].has(i.key), 0).toLocaleString(), roles = Object.keys(ROLES).filter((r) => p.sets[r]?.size);
  const tab = (id, text) => h("button", { "aria-pressed": String(p.tab === id), onclick: () => { p.tab = id; S.libAt = 0; showLibrary(true); } }, text);
  return [h("div", { className: "bar person" }, h("button", { onclick: backFromPerson }, "‹ Back"), h("h1", {}, p.name),
    h("div", { className: "tabs" }, tab("all", `In your library ${held("all")}`), roles.length > 1 && roles.map((r) => tab(r, `${ROLES[r]} ${held(r)}`)), tab("missing", "Movies you don't have")),
    Object.keys(FILM_ROLES).filter((r) => p.sets[r]?.size).map((r) => h("button", { title: `Everything ${p.name} ${FILM_ROLES[r].did}, with what you don't have`, onclick: () => personList(p.name, r) }, FILM_ROLES[r].make)))];
}
function keyForm(refused, what, go) {
  const input = h("input", { autocomplete: "off", required: true, "aria-label": "TMDB key" });
  return h("form", { className: "empty", onsubmit: (e) => { e.preventDefault(); go(input.value.trim()); } }, h("h1", {}, refused ? "TMDB didn't accept that key" : "This needs a free TMDB key"),
    h("p", {}, `Shelfgap looks up ${what} on TMDB, a free movie database. Make an account there, `, h("a", { href: "https://www.themoviedb.org/settings/api", target: "_blank", rel: "noopener" }, "copy your API key"), " and paste it here. You only do this once."),
    input, " ", h("button", { className: "primary" }, "Save key"));
}
async function showNotOwned(key) {
  const p = S.person, show = (...kids) => { if (S.person === p && p.tab === "missing" && S.view.name === "library") $("main").replaceChildren(...personBar(), ...kids); };
  if (!p.missing) {
    show(h("div", { className: "empty soft" }, "Asking TMDB…"));
    let r;
    try { r = await api("/api/person/missing", "POST", { name: p.name, keys: [...p.sets.all], ...(key ? { tmdb_key: key } : {}) }); } catch (e) {
      return show(h("div", { className: "empty" }, h("p", { className: "error" }, e.message), h("button", { onclick: () => showNotOwned() }, "Try again")));
    }
    if (r.need_key) {
      return show(keyForm(r.refused, "a person's movies", showNotOwned));
    }
    p.missing = r;
  }
  const r = p.missing, today = new Date().toISOString().slice(0, 10);
  if (!r.found) return show(h("div", { className: "empty" }, h("h1", {}, "Not on TMDB"), h("p", {}, `TMDB doesn't know anyone called ${p.name}.`)));
  const lesser = r.movies.filter((m) => !m.main).length, data = r.movies.filter((m) => m.main || p.everything);
  const about = (m) => { const mine = S.byKey.get(m.maybe); return [!m.date ? "No date yet" : m.date > today ? `Expected ${day(m.date)}` : m.date.slice(0, 4), m.roles.join(", ") + (m.part ? ` as ${m.part}` : ""), mine && `You may have this as ${mine.title} (${mine.year || "?"})`].filter(Boolean).join(" · "); };
  const rows = new Rows((m) => wanted({ title: m.title, original: m.original, year: +m.date.slice(0, 4) || null, tmdb: m.tmdb, kind: "movie", maybe: m.maybe }, h("div", { className: "row" }, tmdbCover(m.poster),
    h("div", { className: "what" }, opener("t" + m.tmdb, m.title), h("div", { className: "s", title: about(m) }, about(m))),
    h("span", { className: "num" }, m.votes >= 20 ? `★ ${m.score.toFixed(1)}` : ""), h("a", { href: `https://www.themoviedb.org/movie/${m.tmdb}`, target: "_blank", rel: "noopener" }, "TMDB"))));
  show(h("div", { className: "bar" }, h("span", { className: "grow" }, h("strong", {}, `${plural(data.length, "movie")} you don't have`), !r.sure && h("span", { className: "soft" }, ". Found by name only, so check that this is the right person.")),
    lesser > 0 && h("label", { title: "Documentaries, unreleased or little-known movies, uncredited parts, producing, and appearances as themselves" }, h("input", { type: "checkbox", checked: p.everything, onchange: (e) => { p.everything = e.target.checked; showNotOwned(); } }), `Also show ${plural(lesser, "lesser credit")}`), h("label", { title: "Adds these movies to the Wanted page" }, h("input", { type: "checkbox", checked: r.followed, onchange: (e) => attempt(async () => { await api("/api/person/follow", "POST", { id: r.person, name: p.name, on: e.target.checked }); r.followed = e.target.checked; }) }), "Keep in Wanted"),
    data.length > 0 && viewBar(() => rows)),
  data.length ? rows.el : h("div", { className: "empty" }, h("h1", {}, "You have them all"), h("p", {}, lesser ? "Only lesser credits are left, such as documentaries, unreleased movies and appearances as themselves." : "Nothing is missing.")),
  h("div", { className: "bar soft small-print" }, "Shelfgap uses the TMDB API but is not endorsed or certified by TMDB."));
  if (data.length) rows.set(data, 0);
}

// --- a title you don't have -------------------------------------------------
const tmdbCover = (file) => (file ? h("img", { className: "poster", loading: "lazy", alt: "", draggable: false, referrerPolicy: "no-referrer", src: `https://image.tmdb.org/t/p/${sharpCovers() ? "w342" : "w92"}${file}`, onerror: (e) => e.target.replaceWith(tmdbCover("")) }) : h("span", { className: "poster" }));
// Covers are only looked up for titles on screen, a few at a time. The server keeps the answers.
const coversSeen = new Map(), coversAsked = new WeakMap();
let coversTimer, coversBusy = false, coversWait = 0;
function wantedCover({ title, original, year, tmdb, imdb, kind }) {
  const ref = { title, original, year, tmdb, imdb, kind }, id = JSON.stringify(ref);
  if (coversSeen.has(id)) return tmdbCover(coversSeen.get(id));
  const box = h("span", { className: "poster asked" });
  coversAsked.set(box, [id, ref]);
  clearTimeout(coversTimer); coversTimer = setTimeout(findCovers, 200);
  return box;
}
async function findCovers() {
  if (coversBusy || Date.now() < coversWait) return;
  const boxes = () => [...document.querySelectorAll(".poster.asked")], refs = new Map(boxes().map((b) => coversAsked.get(b)));
  const batch = [...refs].filter(([id]) => !coversSeen.has(id)).slice(0, 12);
  if (!batch.length) return;
  coversBusy = true;
  try {
    const { covers, stopped } = await api("/api/covers", "POST", { titles: batch.map(([, ref]) => ref) }, false);
    covers.forEach((file, n) => { if (file != null) coversSeen.set(batch[n][0], file); });
    if (stopped) coversWait = Date.now() + 60000;
  } catch { coversWait = Date.now() + 60000; } // covers are a nicety, so no message
  coversBusy = false;
  for (const box of boxes()) { const [id] = coversAsked.get(box); if (coversSeen.has(id)) box.replaceWith(tmdbCover(coversSeen.get(id))); }
  findCovers();
}
const wantedSeen = new Map();
/** Details from TMDB. ref is a title from a list: title, year, and tmdb, imdb and kind where known. maybe is a title of yours that could be it. */
async function showWanted(ref, key) {
  const { title, original, year, tmdb, imdb, kind, maybe } = ref, id = JSON.stringify([title, year, tmdb, imdb, kind]), run = detailsFor = {};
  const shut = h("button", { type: "button", className: "icon shut", "aria-label": "Close", onclick: closeDialog }, "✕");
  const show = (...kids) => { const box = dialog(shut, ...kids); box.className = "more"; return box; };
  const mine = S.byKey.get(maybe), full = title ? title + (year ? ` (${year})` : "") : imdb || "This title";
  const compare = mine && h("button", { type: "button", onclick: () => showDetails(mine.key) }, `You may have it as ${mine.title} (${mine.year || "?"})`);
  const imdbLink = (n) => n && h("a", { className: "button", target: "_blank", rel: "noopener", href: `https://www.imdb.com/title/${encodeURIComponent(n)}/` }, "IMDb");
  let d = wantedSeen.get(id);
  if (!d) {
    show(h("h2", {}, full), h("p", { className: "soft" }, "Asking TMDB…"));
    const current = () => detailsFor === run && $("dialog").open;
    try { d = await api("/api/title", "POST", { title, original, year, tmdb, imdb, kind, ...(key ? { tmdb_key: key } : {}) }); } catch (e) {
      return current() && show(h("h2", {}, full), h("p", { className: "error" }, e.message), h("div", { className: "buttons" }, compare, imdbLink(imdb), h("button", { type: "button", onclick: () => showWanted(ref) }, "Try again")));
    }
    if (key) coversWait = 0;
    if (d.need_key) return current() && show(keyForm(d.refused, "titles you don't have", (k) => showWanted(ref, k)));
    wantedSeen.set(id, d);
    if (!current()) return;
  }
  if (!d.found) return show(h("h2", {}, full), h("p", {}, "TMDB doesn't know this title."), h("div", { className: "buttons" }, compare, imdbLink(imdb)));
  const picture = (size, file, className) => file && h("img", { className, alt: "", referrerPolicy: "no-referrer", src: `https://image.tmdb.org/t/p/${size}${file}`, onerror: (e) => e.target.remove() });
  const person = (_, p) => h("button", { type: "button", className: "link", title: `Everything you own with ${p.name}`, onclick: () => showPerson(p.name, []) }, p.name);
  const people = (list) => list.length > 0 && list.map((name) => person(null, { name }));
  const isShow = d.type === "show", today = new Date().toISOString().slice(0, 10);
  const facts = [[isShow ? "Created by" : "Director", people(d.makers)], ["Writer", people(d.writers)], [isShow ? "Network" : "Studio", d.studio], ["Original title", d.original !== d.title && d.original],
    [isShow ? "First aired" : d.released > today ? "Expected" : "Released", d.released && day(d.released)], ["Status", isShow && d.status]].filter(([, v]) => v);
  const box = show(picture("w780", d.art, "art"),
    h("div", { className: "details" }, picture("w342", d.poster, "cover"),
      h("div", { className: "head" }, h("h2", { id: "details-title" }, d.title),
        h("p", { className: "soft" }, [d.year, isShow && "TV show", d.certificate, d.minutes > 0 && time(d.minutes), d.seasons > 0 && plural(d.seasons, "season"), d.episodes > 0 && plural(d.episodes, "episode"), d.votes >= 20 && `TMDB ${d.score.toFixed(1)}`].filter(Boolean).join(" · ")),
        d.genres.length > 0 && h("p", {}, d.genres.join(", ")),
        h("p", {}, h("strong", {}, d.owned ? "This is in your library" : "Not in your library")),
        h("div", { className: "buttons" }, d.owned ? h("button", { type: "button", className: "primary", onclick: () => showDetails(d.owned) }, "Open yours") : compare,
          h("a", { className: "button", target: "_blank", rel: "noopener", href: `https://www.themoviedb.org/${isShow ? "tv" : "movie"}/${d.tmdb}` }, "TMDB"), imdbLink(d.imdb || imdb)))),
    d.episode && h("p", { className: "soft" }, `Your list has one episode of this show: ${d.episode}.`),
    !d.sure && h("p", { className: "soft" }, `Found by name only, from ${full}, so check that this is the right one.`),
    d.tagline && h("p", { className: "tagline" }, d.tagline),
    h("p", { className: "summary" + (d.summary ? "" : " soft") }, d.summary || "TMDB has no description for this one."),
    h("dl", {}, facts.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
    whereBox(d),
    d.cast.length > 0 && h("section", {}, h("h3", {}, "Cast"), castList(d.cast, person)),
    h("p", { className: "soft small-print" }, "Shelfgap uses the TMDB API but is not endorsed or certified by TMDB."));
  if (d.art) box.classList.add("has-art");
  box.setAttribute("aria-labelledby", "details-title"); box.scrollTop = 0;
}
