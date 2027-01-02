"use strict";
const $ = (id) => document.getElementById(id);
const S = {
  items: [], byKey: new Map(), sections: [], lists: [], resting: [], tag: 0,
  view: { name: "library" }, target: null, targetKeys: new Set(),
  picked: new Map(), lastPicked: null, open: null, libAt: 0, imported: null, saved: [], charts: [], folders: {}, placed: {},
  f: plainFilters(), person: null,
};

// --- small helpers -----------------------------------------------------
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k in el && k !== "list") el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter((x) => x != null && x !== false));
  return el;
}
const plural = (n, one, many = one + "s") => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const fold = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const time = (m) => (m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`);
const same = (a, b) => a && b && a.kind === b.kind && a.key === b.key;
const path = (l) => l.key < 0 ? `/api/resting/${-l.key}` : `/api/lists/${l.kind}/${l.key}`;

/** say: what to show while it runs, or false to show nothing. Without it, "Working…" shows if the user just did something. */
async function api(url, method = "GET", data, say) {
  const done = say || (say !== false && Date.now() - touched < 1500) ? busy(say) : () => {};
  try { return await call(url, method, data); } finally { done(); }
}
async function call(url, method, data) {
  let r;
  try {
    r = await fetch(url, { method, headers: { "X-Shelfgap": document.body.dataset.version, ...(data ? { "Content-Type": "application/json" } : {}) }, body: data && JSON.stringify(data) });
  } catch { throw new Error("Can't reach Shelfgap. Is the container running?"); }
  const now = r.headers.get("X-Shelfgap-Version");
  if (now && now !== document.body.dataset.version) outdated(now);
  const out = await r.json().catch(() => ({}));
  if (r.status === 401 && out.login) location.replace("/login");
  if (!r.ok) throw new Error(out.error || `Shelfgap answered with an error (${r.status}).`);
  return out;
}
$("updated").onclick = () => location.reload();
const born = touched; // the same until you do something on the page
/** Shelfgap was updated. The page reloads by itself, once, if that can't take anything away from you. */
function outdated(now) {
  $("updated").hidden = false;
  const idle = Date.now() - touched > 20000 || touched === born, clean = !$("dialog").open && !S.imported && !S.batch && !S.picked.size && !S.target && !K.picked.size && !F.picked.size && !busyNow.size && !document.querySelector("#main input[type=checkbox]:checked") && ![...document.querySelectorAll("#main textarea")].some((x) => x.value);
  if (!idle || !clean || sessionStorage.getItem("reloaded-for") === now) return;
  sessionStorage.setItem("reloaded-for", now); location.reload();
}
// Back at a page that was left open: see if Shelfgap was updated meanwhile.
document.addEventListener("visibilitychange", () => { if (!document.hidden) call("/api/status", "GET").catch(() => {}); });
let toastTimer;
function toast(text, label, act, ...more) {
  const box = $("toast");
  box.replaceChildren(h("span", {}, text));
  for (const [say, go] of label ? [[label, act], ...more] : []) box.append(h("button", { onclick: () => { box.classList.remove("show"); attempt(go); } }, say));
  ($("dialog").open ? $("dialog") : document.body).append(box); // a window covers everything outside it
  box.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("show"), label ? 12000 : 5000);
}
async function attempt(work) {
  try { return await holding(work); } catch (e) { toast(e.message); }
}
function dialog(...kids) {
  const d = $("dialog");
  d.className = "";
  d.removeAttribute("aria-labelledby");
  document.body.append($("toast"));
  d.replaceChildren(...kids.flat().filter((k) => k != null && k !== false));
  if (!d.open) d.showModal();
  return d;
}
const closeDialog = () => $("dialog").open && $("dialog").close();
$("dialog").addEventListener("click", (e) => { if (e.target === $("dialog")) closeDialog(); });
$("dialog").addEventListener("close", () => document.body.append($("toast")));

/** Only draws the rows on screen, so 8,000 titles scroll smoothly. */
class Rows {
  /** plain: no covers, so nothing to size. foot: the height a poster's buttons need, if more than one line. */
  constructor(draw, { plain = false, foot = 38 } = {}) {
    this.draw = draw; this.data = []; this.plain = plain; this.foot = foot;
    this.pad = h("div", { style: "position:relative" });
    this.el = h("div", { className: "scroll" }, this.pad);
    this.el.addEventListener("scroll", () => this.paint());
    new ResizeObserver(() => this.paint()).observe(this.el);
  }
  /** at: which title to have at the top, as a number that may be partway through one. It stays right when sizes change. */
  set(data, at) {
    this.data = data;
    this.measure();
    if (at != null) this.at = at;
    this.paint();
  }
  get at() { return (this.el.scrollTop / this.size.height) * this.size.cols; }
  set at(n) { this.el.scrollTop = (n / this.size.cols) * this.size.height; }
  measure() {
    const z = this.size = layout(this.pad.clientWidth, this.foot, this.plain);
    this.pad.style.height = Math.ceil(this.data.length / z.cols) * z.height + "px";
    this.pad.className = z.cards ? "cards" : "";
    for (const what of ["cover", "text", "sub"]) this.pad.style.setProperty("--" + what, z[what] + "px");
  }
  /** Redraw after the sizes changed, with the same title at the top. */
  relook() { const at = this.at; this.measure(); this.at = at; this.paint(); }
  paint() {
    this.measure();
    const { cols, height, width, left, cards } = this.size, top = this.el.scrollTop;
    const from = Math.max(0, (Math.floor(top / height) - 3) * cols);
    const to = Math.min(this.data.length, (Math.ceil((top + this.el.clientHeight) / height) + 3) * cols);
    const focus = this.pad.contains(document.activeElement) ? document.activeElement.dataset.f : null;
    const rows = [];
    for (let i = from; i < to; i++) {
      const row = this.draw(this.data[i], i);
      row.style.top = Math.floor(i / cols) * height + "px";
      row.style.height = height + "px";
      if (cards) { row.style.left = left + (i % cols) * width + "px"; row.style.width = width + "px"; }
      rows.push(row);
    }
    this.pad.replaceChildren(...rows);
    if (focus) this.pad.querySelector(`[data-f="${focus}"]`)?.focus({ preventScroll: true });
  }
}
const poster = (key, small) => h("img", { className: "poster", loading: "lazy", alt: "", draggable: false, src: `/thumb/${key}${!small && sharpCovers() ? "?size=large" : ""}`, onerror: (e) => e.target.replaceWith(h("span", { className: "poster" })) });

/** A title that opens its details. Its row carries data-more, so a click anywhere on the row works too, except on its own controls. */
const opener = (key, title) => h(key ? "button" : "div", { className: "t", "data-f": key ? "m" + key : null }, title);
/** The same, for a row about a title you don't have. ref says which: see showWanted. */
const wantedRows = new WeakMap();
const wanted = (ref, row) => { row.dataset.more = ""; wantedRows.set(row, ref); return row; };
document.addEventListener("click", (e) => {
  const row = e.target.closest?.("[data-more]");
  if (!row || e.target.closest("label, input, select, a, button:not(.t)")) return;
  const ref = wantedRows.get(row);
  !ref ? showDetails(+row.dataset.more) : typeof ref === "function" ? ref() : showWanted(ref);
});
const names = (list, most = 4) => list.slice(0, most).join(", ") + (list.length > most ? ` and ${list.length - most} more` : "");
const sharp = (r) => (/^\d+$/.test(r) ? r + "p" : r.toUpperCase());
let detailsFor;
async function showDetails(key, back) {
  const wanted = detailsFor = {};
  await attempt(async () => {
    const d = await api("/api/details/" + key, "GET", undefined, "Opening the details…");
    if (detailsFor === wanted) drawDetails(d, back);
  });
}
function drawDetails(d, back) {
  const known = S.byKey.get(d.key), add = known || { key: d.key, title: d.title, type: "episode", section: -1 };
  const fits = !S.target || S.target.kind === "playlist" || (known && known.section === S.target.section && known.type === S.target.subtype);
  const again = () => showDetails(d.key, back), wide = d.type === "episode";
  const person = (field, p) => h("button", { type: "button", className: "link", title: `Everything you own with ${p.name}`, onclick: () => showPerson(p.name, [[field, p.id]]) }, p.name);
  const crew = (field, list) => { const once = [...new Map(list.map((p) => [p.name, p])).values()]; return once.length > 0 && once.slice(0, 8).map((p) => person(field, p)); };
  const only = (field, title, name, id) => h("button", { type: "button", className: "link", title: `Everything you own with this ${title.toLowerCase()}`, onclick: () => { closeDialog(); filterBy(field, title, { title: name, ids: [id] }); } }, name);
  const facts = [["Director", crew("director", d.directors)], ["Writer", crew("writer", d.writers)], ["Producer", crew("producer", d.producers)], ["Studio", d.studio && (wide ? d.studio : only("studio", "Studio", d.studio, d.studio))], ["Original title", d.original !== d.title && d.original],
    ["In Plex since", d.added && new Date(d.added * 1000).toLocaleDateString(undefined, { dateStyle: "medium" })],
    ["Watched", d.type === "show" ? `${d.watched.toLocaleString()} of ${plural(d.episodes, "episode")}` : d.plays ? `${plural(d.plays, "time")}${d.last_played ? `, last on ${new Date(d.last_played * 1000).toLocaleDateString(undefined, { dateStyle: "medium" })}` : ""}` : "Not yet"]].filter(([, v]) => v);
  const lists = d.collections.map((t) => S.lists.find((l) => l.kind === "collection" && l.section === d.section && l.title === t)).filter(Boolean);
  const seasons = (d.seasons || []).map((s) => {
    const inside = h("div", {});
    return h("details", { ontoggle: (e) => { if (e.target.open && !inside.firstChild) { inside.append(h("p", { className: "soft" }, "Loading…")); attempt(async () => {
      const { episodes } = await api("/api/seasons/" + s.key);
      inside.replaceChildren(...episodes.map((x) => h("button", { type: "button", className: "episode", onclick: () => showDetails(x.key, { title: d.title, go: again }) },
        h("span", {}, `${x.number ?? "?"}. ${x.title}`, x.watched && h("span", { className: "soft" }, " ✓ watched")), h("span", { className: "soft" }, [x.aired && day(x.aired), x.minutes > 0 && time(x.minutes)].filter(Boolean).join(" · ")),
        x.summary && h("span", { className: "soft about" }, x.summary))));
    }).then(() => { if (inside.firstChild?.tagName === "P") inside.replaceChildren(); }); } } },
    h("summary", {}, `${s.title} `, h("span", { className: "soft" }, `${plural(s.episodes, "episode")}${s.watched >= s.episodes ? ", all watched" : s.watched ? `, ${s.watched} watched` : ""}`)), inside);
  });
  const series = d.series && d.series.parts.length > 1 && d.series;
  const missing = d.missing ? [...d.missing.gaps, ...d.missing.new] : [];
  const files = d.files.map((f) => h("div", { className: "file-info" }, h("div", {}, [f.resolution && sharp(f.resolution), f.video.toUpperCase(), [f.audio.toUpperCase(), { 1: "mono", 2: "stereo", 6: "5.1", 8: "7.1" }[f.channels]].filter(Boolean).join(" "), f.size > 0 && bytes(f.size)].filter(Boolean).join(" · ")),
    f.spoken.length > 0 && h("div", { className: "soft" }, `Audio: ${names(f.spoken, 6)}`), f.subtitles.length > 0 && h("div", { className: "soft" }, `Subtitles: ${names(f.subtitles, 6)}`), h("div", { className: "soft where" }, f.path)));
  const box = dialog(
    d.art && h("img", { className: "art", alt: "", src: `/thumb/${d.key}?size=art`, onerror: (e) => e.target.remove() }),
    h("button", { type: "button", className: "icon shut", "aria-label": "Close", onclick: closeDialog }, "✕"),
    h("div", { className: "details" + (wide ? " wide" : "") },
      h("img", { className: "cover", alt: "", src: `/thumb/${d.key}?size=${wide ? "wide" : "large"}`, onerror: (e) => e.target.remove() }),
      h("div", { className: "head" },
        d.show ? h("button", { type: "button", className: "link", onclick: () => (back ? back.go() : showDetails(d.show)) }, `‹ ${d.show_title}`) : null,
        h("h2", { id: "details-title" }, d.title),
        h("p", { className: "soft" }, [d.number != null && `Season ${d.season}, episode ${d.number}`, wide ? d.released && day(d.released) : d.year, d.certificate, d.minutes > 0 && (d.type === "show" ? `about ${time(d.minutes)} an episode` : time(d.minutes)), ...(d.ratings.map(([who, score]) => `${who} ${score}`))].filter(Boolean).join(" · ")),
        d.genres.length > 0 && h("p", {}, d.genres.map((g) => only("genre", "Genre", g.name, g.id))),
        h("div", { className: "buttons" },
          d.type !== "season" && h("button", { type: "button", className: "primary", disabled: !fits || (S.target && S.targetKeys.has(d.key)), onclick: () => { closeDialog(); S.target ? addToTarget(add) : chooseList([add]); } }, S.target ? (S.targetKeys.has(d.key) ? `In ${S.target.title}` : `Add to ${S.target.title}`) : "Add to a list"),
          h("a", { className: "button", target: "_blank", rel: "noopener", href: `https://app.plex.tv/desktop/#!/server/${d.server}/details?key=${encodeURIComponent("/library/metadata/" + d.key)}` }, "Open in Plex"),
          d.imdb && h("a", { className: "button", target: "_blank", rel: "noopener", href: `https://www.imdb.com/title/${encodeURIComponent(d.imdb)}/` }, "IMDb")))),
    d.tagline && h("p", { className: "tagline" }, d.tagline),
    h("p", { className: "summary" + (d.summary ? "" : " soft") }, d.summary || "Plex has no description for this one."),
    h("dl", {}, facts.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]), lists.length > 0 && [h("dt", {}, "Collections"), h("dd", {}, lists.map((l) => h("button", { type: "button", className: "link", onclick: () => { closeDialog(); openList(l); } }, l.title)))]),
    series && h("button", { type: "button", onclick: () => seriesParts(series) }, `${series.name}: you have ${series.parts.filter((p) => p.key).length} of ${series.parts.filter((p) => p.out || p.key).length}`),
    missing.length > 0 && h("button", { type: "button", onclick: () => episodesOf(d.missing, missing, again) }, `${plural(missing.length, "missing episode")}`),
    seasons.length > 0 && h("section", {}, h("h3", {}, "Seasons"), seasons),
    d.cast.length > 0 && h("section", {}, h("h3", {}, "Cast"), castList(d.cast, person)),
    files.length > 0 && h("section", {}, h("h3", {}, files.length > 1 ? "Files" : "File"), files));
  box.className = "more" + (d.art ? " has-art" : ""); box.setAttribute("aria-labelledby", "details-title"); box.scrollTop = 0;
}

function castList(cast, person) {
  const list = h("ul", { className: "cast" });
  const draw = (n) => list.replaceChildren(...cast.slice(0, n).map((c) => h("li", {}, person("actor", c), h("span", { className: "soft" }, c.role))), ...(cast.length > n ? [h("li", {}, h("button", { type: "button", onclick: () => draw(cast.length) }, `Show all ${cast.length}`))] : []));
  draw(cast.length > 16 ? 15 : 16);
  return list;
}

// --- data --------------------------------------------------------------
async function loadLibrary() {
  const data = await api("/api/library");
  const order = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  for (const i of data.items) i.find = " " + fold(i.title);
  data.items.sort((a, b) => order.compare(a.sort_title, b.sort_title) || (a.year || 0) - (b.year || 0));
  S.items = data.items; S.sections = data.sections;
  S.byKey = new Map(data.items.map((i) => [i.key, i]));
}
/** Draws the page again after the library or the lists were read, unless you are busy there. */
function redraw() {
  const v = S.view;
  if ($("dialog").open) return;
  if (v.name === "library") { const q = document.activeElement === $("search"); showLibrary(true); if (q) $("search")?.focus(); }
  else if (v.name === "folder") showFolder(F.folder, folderRows.at);
  else if (v.name === "import" && v.tab === "sources" && !v.one) showKept(keptRows.at);
  else if (v.name === "list" && S.tab === "missing") openList(S.open, false, "missing");
}
async function loadLists() {
  const order = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  const [all, kept] = await Promise.all([api("/api/lists"), api("/api/saved"), loadCharts(), api("/api/recipes").then((r) => { Q.recipes = r.recipes; })]);
  S.lists = all.lists.sort((a, b) => order.compare(a.title, b.title)); S.resting = all.resting.sort((a, b) => order.compare(a.title, b.title)); S.saved = kept.saved;
  drawSide();
}
function filtered() {
  const f = S.f, words = fold(f.q.replace(/\b(19|20)\d\d\b/g, (y) => (f.q.trim() === y ? y : ""))).split(" ").filter(Boolean);
  const year = f.q.trim().length > 4 ? +(f.q.match(/\b(?:19|20)\d\d\b/) || [0])[0] : 0;
  const raw = fold(f.q);
  const extra = f.found, who = S.person?.sets[S.person.tab];
  const out = S.items.filter((i) => (!extra?.keys || extra.keys.has(i.key)) && !extra?.without.has(i.key) && (!who || who.has(i.key)) &&
    (!f.type || i.type === f.type) && (!f.section || i.section === +f.section) &&
    (!f.genre || i.genres.includes(f.genre)) &&
    (!f.decade || (i.year && Math.floor(i.year / 10) * 10 === +f.decade)) &&
    (!f.rating || i.rating >= +f.rating) && (!f.unwatched || !i.watched) &&
    // "heat 1995" finds Heat from 1995, and "blade runner 2049" still finds that title.
    ((words.every((w) => i.find.includes(" " + w)) && (!year || i.year === year)) || (raw && i.find.includes(" " + raw))));
  const by = {
    added: (a, b) => b.added - a.added, year: (a, b) => (b.year || 0) - (a.year || 0),
    old: (a, b) => (a.year || 9999) - (b.year || 9999), rating: (a, b) => (b.rating || 0) - (a.rating || 0),
    short: (a, b) => (a.minutes || 9999) - (b.minutes || 9999),
  }[f.sort];
  if (by) out.sort(by);
  else if (raw) out.sort((a, b) => b.find.startsWith(" " + raw) - a.find.startsWith(" " + raw));
  return out;
}

const savedFor = (l) => S.saved.find((s) => same(s, l));

// --- side panel ----------------------------------------------------------
// Each library keeps its own color. Icons and names say the same, so color is never the only clue.
const HUES = [265, 28, 335, 215, 95, 300, 48, 5, 240, 130];
const hue = (l) => (l.kind === "playlist" ? 168 : HUES[Math.max(0, S.sections.findIndex((s) => s.id === l.section)) % HUES.length]);
const ICONS = { playlist: "M2 4h9M2 8h9M2 12h5M11 9.5l3.5 2.2-3.5 2.2z", movie: "M2 3h12v10H2zM5 3v10M11 3v10M2 8h12", show: "M2 5h12v8H2zM5 2l3 3 3-3", pin: "M8 1.8l1.9 4 4.3.5-3.2 3 .9 4.4L8 11.5l-3.9 2.2.9-4.4-3.2-3 4.3-.5z", sliders: "M2 5h6M12 5h2M10 3a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM2 11h2M8 11h6M6 9a2 2 0 1 0 0 4 2 2 0 0 0 0-4z", drive: "M2 4h12v8H2zM4.5 9.5h4M11.5 9.5h.01" };
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  svg.setAttribute("viewBox", "0 0 16 16"); svg.setAttribute("class", "icon-" + name); svg.setAttribute("aria-hidden", "true"); p.setAttribute("d", ICONS[name]); svg.append(p);
  return svg;
}
const iconOf = (l) => (l.kind === "playlist" ? "playlist" : S.sections.find((s) => s.id === l.section)?.type || "movie");
const kept = (key, other) => { try { return JSON.parse(localStorage.getItem(key)) ?? other; } catch { return other; } };
/** Folded sections, by id. The filter box opens them all while it has text. */
const folded = new Set(kept("folded", []));
function setFolded(id, on) { on ? folded.add(id) : folded.delete(id); localStorage.setItem("folded", JSON.stringify([...folded])); }
function sideGroups() {
  const order = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" }), name = (a, b) => order.compare(a.title, b.title);
  const ready = (l) => savedFor(l)?.ready || 0;
  const sort = { name, changed: (a, b) => b.changed - a.changed || name(a, b), count: (a, b) => b.count - a.count || name(a, b), ready: (a, b) => ready(b) - ready(a) || name(a, b) }[$("side-sort").value] || name;
  const all = everyList().sort(sort), of = (f) => all.filter(f);
  return [{ id: "pins", title: "Pinned", icon: "pin", lists: of((l) => l.pinned) },
    { id: "playlists", title: "Playlists", icon: "playlist", hue: 168, lists: of((l) => l.kind === "playlist") },
    ...S.sections.map((s) => { const l = { kind: "collection", section: s.id }; return { id: "c" + s.id, title: s.title, what: "Collections", icon: iconOf(l), hue: hue(l), lists: of((x) => x.kind === "collection" && x.section === s.id) }; })];
}
function drawSide() {
  const q = fold($("side-find").value), nav = $("lists"), top = nav.scrollTop, focus = nav.contains(document.activeElement) ? document.activeElement.dataset.f : null;
  const groups = sideGroups(), full = groups.filter((g) => g.lists.length || g.id === "playlists"), empty = groups.filter((g) => !g.lists.length && g.id[0] === "c");
  const head = (id, open, ...kids) => h("button", { className: "fold", "aria-expanded": String(open), "data-f": id, disabled: !!q, onclick: () => { setFolded(id, open); drawSide(); } }, h("span", { className: "chev", "aria-hidden": "true" }), ...kids);
  const row = (l, g, folder) => h("div", { className: "list" + (same(l, S.view) ? " here" : "") + (folder ? " deep" : "") + (picks.has(listId(l)) ? " chosen" : "") + (away(l) ? " away" : ""), style: `--h:${hue(l)}`, "data-drag": listId(l), "data-drop": q || g.id === "pins" ? null : folder || "" },
    h("button", { className: "open", title: away(l) ? `${l.title}, not in Plex` : l.title, "aria-current": same(l, S.view) ? "page" : null, "data-f": `${g.id}/${l.kind}/${l.key}`, onclick: (e) => sideClick(e, l) },
      g.id === "pins" && icon(iconOf(l)), h("span", { className: "name" }, inFolder(l, folder)),
      !away(l) && savedFor(l)?.ready > 0 && h("span", { className: "badge", title: "Missing titles that are now in your library" }, `${savedFor(l).ready} to add`), h("span", { className: "n" }, away(l) ? "not in Plex" : l.smart ? "smart" : l.count.toLocaleString())),
    !away(l) && h("button", { className: "pin", "aria-pressed": String(l.pinned), "aria-label": `${l.pinned ? "Unpin" : "Pin"} ${l.title}`, title: l.pinned ? "Unpin" : "Pin to the top", "data-f": `${g.id}/pin/${l.kind}/${l.key}`,
      onclick: () => attempt(async () => { await api(path(l) + "/pin", "POST", { pinned: !l.pinned }); l.pinned = !l.pinned; drawSide(); }) }, icon("pin")));
  // Lists made from kept lists in a folder stand behind one line with its name.
  const shelf = (g, lists) => (q || g.id === "pins" ? lists.map((l) => row(l, g)) : sorted([...byFolder(lists), ...(g.id === "playlists" ? bareFolders() : [])]).flatMap(([f, some]) => {
    if (!f) return some.map((l) => row(l, g));
    const id = `open:${g.id}:${f}`, open = folded.has(id), ready = some.filter((l) => savedFor(l)?.ready > 0).length, here = S.view.name === "folder" && F.folder === f || !open && some.some((l) => same(l, S.view));
    return [h("div", { className: "list dir" + (here ? " here" : ""), style: g.hue == null ? "" : `--h:${g.hue}`, "data-drop": f },
      h("button", { className: "turn", "aria-expanded": String(open), "aria-label": `${open ? "Close" : "Open"} ${f}`, "data-f": id, onclick: () => { setFolded(id, !open); drawSide(); } }, h("span", { className: "chev", "aria-hidden": "true" })),
      h("button", { className: "open", title: f, "data-f": "go" + id, "aria-current": S.view.name === "folder" && F.folder === f ? "page" : null, onclick: () => { setFolded(id, true); showFolder(f); } },
        h("span", { className: "name" }, `📁 ${f}`), !open && ready > 0 && h("span", { className: "badge", title: "Lists with titles ready to add" }, `${ready} ready`), h("span", { className: "n" }, some.length.toLocaleString())),
      h("button", { className: "pin", "aria-label": `Edit the folder ${f}`, title: "Edit folder", "data-f": "edit" + id, onclick: () => editFolder(f) }, icon("sliders"))),
    ...(open ? some.map((l) => row(l, g, f)) : [])];
  }));
  let hits = 0;
  const parts = full.flatMap((g) => {
    const lists = q ? g.lists.filter((l) => fold(l.title).includes(q)) : g.lists;
    if (q && (!lists.length || g.id === "pins")) return [];
    hits += lists.length;
    const open = !!q || !folded.has(g.id), waiting = g.id === "pins" ? 0 : g.lists.filter((l) => savedFor(l)?.ready > 0).length;
    return [h("section", { className: "group", style: g.hue == null ? "" : `--h:${g.hue}` },
      h("h3", { "data-drop": q || g.id === "pins" ? null : "" }, head(g.id, open, icon(g.icon), h("span", { className: "name" }, g.title, g.what && h("span", { className: "sr" }, ` ${g.what.toLowerCase()}`)),
        !open && waiting > 0 && h("span", { className: "badge", title: "Lists with titles ready to add" }, `${waiting} ready`), h("span", { className: "n" }, q ? `${lists.length} of ${g.lists.length}` : g.lists.length.toLocaleString()))),
      open && !q && g.id === "playlists" && h("button", { className: "add-folder", "data-f": "new-folder", "data-drop-new": "", title: "You can also drag lists here, or onto a folder", onclick: () => newFolder() }, "＋ New folder"),
      open && (lists.length || (!q && g.id === "playlists" && bareFolders().length) ? shelf(g, lists) : h("p", { className: "soft" }, "None yet. Use New to make one.")))];
  });
  // The heading between playlists and the libraries' collections.
  const at = q ? parts.findIndex((p, n) => full.filter((g) => g.id !== "pins" && g.lists.some((l) => fold(l.title).includes(q)))[n]?.id[0] === "c") : full.findIndex((g) => g.id[0] === "c");
  if (at >= 0) parts.splice(at, 0, h("h2", {}, "Collections by library"));
  if (q && !hits) parts.push(h("p", { className: "soft" }, "No list has that in its name."));
  if (!q && empty.length) {
    const open = folded.has("empty-open");
    parts.push(h("section", { className: "group none" }, h("h3", {}, h("button", { className: "fold", "aria-expanded": String(open), "data-f": "empty", onclick: () => { setFolded("empty-open", !open); drawSide(); } },
      h("span", { className: "chev", "aria-hidden": "true" }), h("span", { className: "name" }, `${plural(empty.length, "library", "libraries")} without collections`))),
    open && empty.map((g) => h("p", { className: "bare", style: `--h:${g.hue}` }, icon(g.icon), g.title))));
  }
  nav.replaceChildren(...parts);
  nav.scrollTop = top;
  if (focus) nav.querySelector(`[data-f="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  const ids = full.map((g) => g.id), anyOpen = ids.some((id) => !folded.has(id));
  $("side-fold").textContent = anyOpen ? "Fold all" : "Unfold all"; $("side-fold").disabled = !!q;
  $("side-fold").onclick = () => { for (const id of ids) setFolded(id, anyOpen); for (const id of [...folded]) if (anyOpen && id.startsWith("open:")) setFolded(id, false); drawSide(); };
  let tool = false;
  for (const b of document.querySelectorAll("#settings-menu [data-tool]")) S.view.name === b.dataset.tool ? (tool = true, b.setAttribute("aria-current", "page")) : b.removeAttribute("aria-current");
  const rank = S.view.name === "import" && S.view.tab === "ranking" && R.tab; $("most-listed").setAttribute("aria-pressed", String(rank === "all" || rank === "odd")); $("watch-next").setAttribute("aria-pressed", String(rank === "next"));
  $("settings").classList.toggle("on", tool);
  for (const n of ["library", "import", "missing", "wanted", "trash"]) S.view.name === n ? $("nav-" + n).setAttribute("aria-current", "page") : $("nav-" + n).removeAttribute("aria-current");
}

// --- library -------------------------------------------------------------
let libRows, libCount, libPicked;
function showLibrary(keepSide) {
  S.view = { name: "library" };
  if (!keepSide) document.body.classList.remove("show-side");
  drawSide();
  if (!S.items.length) return emptyLibrary();
  if (S.person?.tab === "missing") return showNotOwned();
  const f = S.f;
  const pick = (key, label, options) => h("select", { "aria-label": label, onchange: (e) => { f[key] = e.target.value; refilter(); } },
    ...options.map(([v, t]) => h("option", { value: v, selected: String(f[key]) === String(v) }, t)));
  const genres = [...new Set(S.items.flatMap((i) => i.genres))].sort();
  const decades = [...new Set(S.items.filter((i) => i.year).map((i) => Math.floor(i.year / 10) * 10))].sort((a, b) => b - a);
  const search = h("input", { id: "search", type: "search", value: f.q, placeholder: "Search titles, or a title and year", "aria-label": "Search your library",
    oninput: (e) => { f.q = e.target.value; refilter(); },
    onkeydown: (e) => { if (e.key === "Enter" && S.target && libRows.data.length) { addToTarget(libRows.data.find((i) => !S.targetKeys.has(i.key)) || libRows.data[0]); e.target.select(); } } });
  libCount = h("span", { className: "soft" });
  libRows = new Rows(drawItem);
  libRows.el.addEventListener("scroll", () => { if (libRows.el.isConnected) S.libAt = libRows.at; });
  libPicked = h("div", { className: "bar picked" });
  $("main").replaceChildren(
    ...(S.target ? [h("div", { className: "bar target" },
      h("span", { className: "grow" }, "Adding to ", h("strong", {}, S.target.title), ". Press Enter in the search box to add the top result."),
      h("button", { onclick: () => openList(S.target) }, "Done"))] : []),
    ...personBar(),
    h("div", { className: "bar" }, search,
      pick("type", "Type", [["", "Movies and shows"], ["movie", "Movies"], ["show", "TV shows"]]),
      S.sections.length > 2 && pick("section", "Library", [["", "All libraries"], ...S.sections.map((s) => [s.id, s.title])]),
      pick("genre", "Genre", [["", "Any genre"], ...genres.map((g) => [g, g])]),
      pick("decade", "Decade", [["", "Any decade"], ...decades.map((d) => [d, d + "s"])]),
      pick("rating", "Rating", [["", "Any rating"], ...[9, 8, 7, 6, 5].map((r) => [r, r + " and up"])]),
      h("label", {}, h("input", { type: "checkbox", checked: f.unwatched, onchange: (e) => { f.unwatched = e.target.checked; refilter(); } }), "Unwatched"),
      h("button", { onclick: chooseFilter }, "More filters"),
      pick("sort", "Sort", [["title", "By title"], ["added", "Recently added"], ["year", "Newest first"], ["old", "Oldest first"], ["rating", "Best rated"], ["short", "Shortest"]])),
    ...chips(), h("div", { className: "bar tools" }, libCount, viewBar(() => libRows)), libRows.el, libPicked);
  refilter(S.libAt);
  if (matchMedia("(min-width: 761px)").matches) search.focus({ preventScroll: true });
}
/** Starts from the top, unless told to keep a scroll position. */
function refilter(at = 0) {
  const data = filtered();
  const all = data.length > 0 && data.every((i) => S.picked.has(i.key));
  libCount.replaceChildren(h("button", { disabled: !data.length, onclick: () => { for (const i of data) all ? S.picked.delete(i.key) : S.picked.set(i.key, i); refilter(S.libAt); } },
    all ? "Unselect all" : `Select all ${data.length.toLocaleString()}`));
  libRows.set(data, at);
  drawPicked();
}
function drawItem(i, index) {
  const inside = S.target && S.targetKeys.has(i.key), on = S.picked.has(i.key);
  const fits = !S.target || S.target.kind === "playlist" || (i.section === S.target.section && i.type === S.target.subtype);
  return h("div", { className: "row" + (on ? " on" : ""), "data-more": i.key },
    h("label", {}, h("input", { type: "checkbox", checked: on, "aria-label": `Select ${i.title}`, "data-f": "c" + i.key, onclick: (e) => pickRow(i, index, e) })),
    poster(i.key),
    h("div", { className: "what" }, opener(i.key, i.title), h("div", { className: "s" }, [i.year, i.genres.slice(0, 3).join(", ")].filter(Boolean).join(" · "))),
    h("span", { className: "num extra" }, i.rating ? `★ ${i.rating.toFixed(1)}` : ""),
    h("span", { className: "num" }, i.type === "show" ? plural(i.episodes || 0, "episode") : i.minutes ? time(i.minutes) : ""),
    i.type === "show" && (!S.target || S.target.kind === "playlist") && h("button", { className: "act", "data-f": "e" + i.key, onclick: () => chooseEpisodes(i) }, "Episodes"),
    h("button", { className: "act", disabled: inside || !fits, "data-f": "a" + i.key, title: fits ? null : "This title doesn't fit in that collection", onclick: () => (S.target ? addToTarget(i) : chooseList([i])) }, inside ? "Added" : "Add"));
}
function pickRow(i, index, e) {
  const on = e.target.checked;
  const last = S.lastPicked == null ? -1 : libRows.data.findIndex((x) => x.key === S.lastPicked);
  const [a, b] = e.shiftKey && last >= 0 ? [Math.min(last, index), Math.max(last, index)] : [index, index];
  for (const x of libRows.data.slice(a, b + 1)) on ? S.picked.set(x.key, x) : S.picked.delete(x.key);
  S.lastPicked = i.key;
  libRows.paint(); drawPicked();
}
function drawPicked() {
  const n = S.picked.size;
  libPicked.hidden = !n; libPicked.style.display = n ? "" : "none";
  if (!n) return;
  const items = [...S.picked.values()];
  libPicked.replaceChildren(h("strong", { className: "grow" }, `${n.toLocaleString()} selected`),
    h("button", { onclick: () => { S.picked.clear(); refilter(S.libAt); } }, "Clear"),
    h("button", { onclick: () => newList(items) }, "New list from these"),
    h("button", { className: "primary", onclick: () => (S.target ? addTo(S.target, items) : chooseList(items)) }, S.target ? `Add to ${S.target.title}` : "Add to a list"));
}
function emptyLibrary() {
  $("main").replaceChildren(h("div", { className: "empty" }, h("h1", {}, "Reading your library"),
    h("p", {}, "The first read of a large library can take a few minutes. Titles appear here when it's done, and you can leave this page open.")));
}

// --- adding -----------------------------------------------------------------
const bigAdd = (list, items) => list.kind === "playlist" && items.some((i) => i.type === "show");
function report(list, r) {
  const parts = [r.added ? `Added ${plural(r.added, list.kind === "playlist" ? "video" : "title")} to ${list.title}.` : `Nothing new to add to ${list.title}.`];
  if (r.already) parts.push(`${r.already.toLocaleString()} already there.`);
  if (r.skipped) parts.push(`${r.skipped.toLocaleString()} skipped, because a collection only holds titles from its own library.`);
  return parts.join(" ");
}
function confirmShows(list, items) {
  const shows = items.filter((i) => i.type === "show"), n = shows.reduce((t, i) => t + (i.episodes || 0), 0);
  if (!bigAdd(list, items) || n <= 100) return Promise.resolve(true);
  return ask(`Add ${plural(n, "episode")}?`, `A playlist holds episodes, not whole shows. ${shows.length === 1 ? `${shows[0].title} has` : `These ${shows.length} shows have`} ${plural(n, "episode")}. To add only some, use the Episodes button on a show.`, "Add them all");
}
async function addTo(list, items) {
  if (!(await confirmShows(list, items))) return;
  await attempt(async () => {
    const r = await api(path(list) + "/items", "POST", { items: items.map((i) => i.key) }, `Adding ${items.length === 1 ? items[0].title : plural(items.length, "title")} to ${list.title}…`);
    S.picked.clear();
    if (same(list, S.target)) await loadTarget();
    if (S.view.name === "library") refilter(S.libAt);
    await loadLists();
    toast(report(list, r), "Open", () => openList(list));
  });
}
async function addToTarget(item) {
  if (S.targetKeys.has(item.key)) return toast(`${item.title} is already in ${S.target.title}.`);
  await addTo(S.target, [item]);
}
async function loadTarget() {
  const rows = (await api(path(S.target))).items;
  S.targetKeys = new Set(rows.map((r) => r.key));
}
function chooseList(items) {
  const keys = new Set(items.map((i) => i.section)), oneSection = keys.size === 1 ? [...keys][0] : null;
  const fits = S.lists.filter((l) => !l.smart && (l.kind === "playlist" || (l.section === oneSection && l.subtype === items[0].type)));
  const box = h("div", { className: "choices" });
  let shown = [];
  const go = (l) => { closeDialog(); addTo(l, items); };
  const draw = (q) => {
    shown = fits.filter((l) => fold(l.title).includes(fold(q)));
    const one = (l) => h("button", { type: "button", className: "list", onclick: () => go(l) }, h("span", { className: "name" }, l.title), h("span", { className: "n" }, l.kind));
    const groups = byFolder(shown), loose = groups.find(([f]) => !f)?.[1] || [];
    // Without a word to look for, each folder is one line at the end.
    box.replaceChildren(...(shown.length ? q ? shown.slice(0, 200).map(one) : [...loose.slice(0, 200).map(one), ...groups.filter(([f]) => f).map(([f, some]) => h("details", {}, h("summary", {}, `📁 ${f} (${plural(some.length, "list")})`), some.map(one)))]
      : [h("p", { className: "soft" }, "No list with that name.")]));
  };
  const find = h("input", { type: "search", placeholder: "Type to find a list", "aria-label": "Find a list", oninput: (e) => draw(e.target.value) });
  draw("");
  dialog(h("form", { onsubmit: (e) => { e.preventDefault(); if (shown.length) go(shown[0]); } },
    h("h2", {}, items.length === 1 ? `Add ${items[0].title} to` : `Add ${plural(items.length, "title")} to`), find, box,
    h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"),
      h("button", { type: "button", className: "primary", onclick: () => newList(items, find.value) }, "New list"))));
  find.focus();
}
function newList(items = [], name = "") {
  const sections = [...new Set(items.map((i) => i.section))];
  const canCollect = sections.length < 2 && items.every((i) => S.byKey.has(i.key));
  const title = h("input", { value: name, required: true, maxLength: 200 });
  const kind = h("select", { onchange: (e) => { if (e.target.value === "folder") newFolder(title.value); } }, h("option", { value: "playlist" }, "Playlist"),
    ...S.sections.filter((s) => canCollect && (!items.length || s.id === sections[0])).map((s) => h("option", { value: s.id }, `Collection in ${s.title}`)), !items.length && h("option", { value: "folder" }, "Folder for lists"));
  const summary = h("textarea", { rows: 2 }), folder = folderPick();
  const error = h("p", { className: "error", role: "alert" });
  const save = h("button", { className: "primary" }, "Create");
  dialog(h("form", { onsubmit: async (e) => {
    e.preventDefault();
    const list = kind.value === "playlist" ? { kind: "playlist" } : { kind: "collection", section: +kind.value };
    const many = items.filter((i) => i.type === "show").reduce((t, i) => t + (i.episodes || 0), 0);
    if (list.kind === "playlist" && many > 100 && save.textContent === "Create") {
      error.textContent = `A playlist holds episodes, so this adds ${plural(many, "episode")}.`; save.textContent = "Create anyway"; return;
    }
    save.disabled = true; error.textContent = "";
    try {
      const r = await api("/api/lists", "POST", { ...list, title: title.value, summary: summary.value.trim(), items: items.map((i) => i.key) }, `Creating ${title.value.trim()}…`);
      if (folder.value.trim()) await api("/api/folders/place", "POST", { lists: [{ kind: list.kind, key: r.key }], folder: folder.value });
      closeDialog(); S.picked.clear(); await loadLists();
      const made = S.lists.find((l) => l.kind === list.kind && l.key === r.key) || { ...list, key: r.key, title: title.value };
      await showNew(made);
      toast(`Created ${made.title}${r.added ? ` with ${plural(r.added, list.kind === "playlist" ? "video" : "title")}` : ""}.`);
    } catch (err) { error.textContent = err.message; save.disabled = false; }
  } }, h("h2", {}, items.length ? `New list from ${plural(items.length, "title")}` : "New list"),
  h("label", { className: "field" }, "Name", title), h("label", { className: "field" }, "Kind", kind), h("label", { className: "field" }, "Folder", folder), h("label", { className: "field" }, "Description, if you want one", summary),
  !canCollect && h("p", { className: "soft" }, "Collections hold titles from one library, so this selection can only be a playlist."),
  error, h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), save)));
  title.focus();
}
async function chooseEpisodes(show) {
  await attempt(async () => {
    const { seasons } = await api(`/api/shows/${show.key}/episodes`, "GET", undefined, "Loading the episodes…");
    const chosen = new Map(), go = h("button", { className: "primary", type: "button" });
    const sync = () => { go.disabled = !chosen.size; go.textContent = chosen.size ? `Add ${plural(chosen.size, "episode")}` : "Add"; };
    const parts = seasons.map((s) => {
      const boxes = s.episodes.map((e) => h("input", { type: "checkbox", onchange: (ev) => { ev.target.checked ? chosen.set(e.key, { ...e, type: "episode" }) : chosen.delete(e.key); sync(); } }));
      const all = h("input", { type: "checkbox", "aria-label": `All of season ${s.season}`, onclick: (e) => e.stopPropagation(), onchange: (e) => boxes.forEach((b) => { if (b.checked !== e.target.checked) b.click(); }) });
      return h("details", {}, h("summary", {}, all, ` ${s.season ? `Season ${s.season}` : "Specials"} `, h("span", { className: "soft" }, plural(s.episodes.length, "episode"))),
        ...s.episodes.map((e, n) => h("label", {}, boxes[n], `${e.number ?? "?"}. ${e.title}`)));
    });
    go.onclick = () => {
      const order = seasons.flatMap((s) => s.episodes).filter((e) => chosen.has(e.key)).map((e) => ({ ...e, type: "episode", section: -1 }));
      closeDialog(); S.target ? addTo(S.target, order) : chooseList(order);
    };
    sync();
    dialog(h("div", { className: "stack" }, h("h2", {}, show.title), h("div", { className: "choices" }, ...parts),
      h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), go)));
  });
}
function ask(title, text, yes = "Yes", danger) {
  return new Promise((done) => {
    const d = dialog(h("div", { className: "stack" }, h("h2", { style: "margin:0" }, title), h("p", { style: "margin:0" }, text),
      h("div", { className: "buttons" }, h("button", { onclick: closeDialog }, "Cancel"),
        h("button", { className: danger ? "danger" : "primary", onclick: () => { d.returnValue = "yes"; d.close("yes"); } }, yes))));
    d.returnValue = "";
    d.addEventListener("close", () => done(d.returnValue === "yes"), { once: true });
  });
}

// --- one list ------------------------------------------------------------------
let listRows;
async function openList(l, keepScroll, tab = "in") {
  await attempt(async () => {
    const view = { name: "list", kind: l.kind, key: l.key };
    S.view = view; S.target = null;
    document.body.classList.remove("show-side"); drawSide();
    const nav = $("lists").getBoundingClientRect(), here = [...document.querySelectorAll(".list.here")];
    if (!here.some((e) => { const b = e.getBoundingClientRect(); return b.bottom > nav.top && b.top < nav.bottom; })) here.at(-1)?.scrollIntoView({ block: "center" });
    if (!keepScroll) $("main").replaceChildren(h("div", { className: "empty soft" }, "Loading…"));
    let data, kept = null;
    try { data = await api(path(l)); } catch (e) {
      if (S.view === view) { showLibrary(); await loadLists(); }
      throw e;
    }
    if (savedFor(l) && !away(l)) kept = await api(`/api/saved/${l.kind}/${l.key}`).catch(() => null);
    if (S.view !== view) return;
    S.open = data; S.kept = kept; S.tab = kept ? tab : "in";
    const side = S.lists.find((x) => same(x, data));
    if (side && !data.smart && side.count !== data.count) { side.count = data.count; drawSide(); }
    drawList(keepScroll && listRows ? listRows.at : 0);
  });
}
function drawList(top) {
  const l = S.open, picked = new Set(), fixed = l.smart || away(l);
  const minutes = l.items.reduce((t, i) => t + i.minutes, 0);
  const kind = l.kind === "playlist" ? "Playlist" : `Collection in ${S.sections.find((s) => s.id === l.section)?.title || "Plex"}`;
  const act = h("div", { className: "bar picked", style: "display:none" });
  const drawAct = () => {
    act.style.display = picked.size ? "" : "none";
    act.replaceChildren(h("strong", { className: "grow" }, `${picked.size.toLocaleString()} selected`),
      h("button", { onclick: () => { picked.clear(); listRows.paint(); drawAct(); } }, "Clear"),
      h("button", { className: "danger", onclick: () => removeRows([...picked]) }, "Remove from list"));
  };
  let dragged = null;
  listRows = new Rows((i, index) => {
    const row = h("div", { className: "row" + (picked.has(i.entry) ? " on" : ""), draggable: !fixed, "data-more": i.key },
      !fixed && h("label", {}, h("input", { type: "checkbox", checked: picked.has(i.entry), "aria-label": `Select ${i.title}`, "data-f": "c" + i.entry, onchange: (e) => { e.target.checked ? picked.add(i.entry) : picked.delete(i.entry); listRows.paint(); drawAct(); } })),
      fixed ? h("span", { className: "num", style: "width:36px" }, index + 1)
        : h("input", { className: "pos", inputMode: "numeric", value: index + 1, "aria-label": `Position of ${i.title}`, title: "Type a new position", onfocus: (e) => e.target.select(),
          onkeydown: (e) => { if (e.key === "Enter") e.target.blur(); if (e.key === "Escape") { e.target.value = index + 1; e.target.blur(); } },
          onchange: (e) => { const n = parseInt(e.target.value, 10); if (n > 0) moveRow(index, Math.min(n, l.items.length) - 1); else e.target.value = index + 1; } }),
      poster(i.key),
      h("div", { className: "what" }, opener(i.key, i.title), h("div", { className: "s" }, [i.sub, i.year].filter(Boolean).join(" · "))),
      h("span", { className: "num" }, i.episodes ? plural(i.episodes, "episode") : i.minutes ? time(i.minutes) : ""),
      !fixed && h("button", { className: "icon", "aria-label": `Remove ${i.title}`, title: "Remove from list", onclick: () => removeRows([i.entry]) }, "✕"));
    if (!fixed) {
      const after = (e) => { const b = row.getBoundingClientRect(); return asCards() ? e.clientX > b.left + b.width / 2 : e.clientY > b.top + b.height / 2; };
      row.addEventListener("dragstart", (e) => { dragged = index; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", i.title); });
      row.addEventListener("dragover", (e) => { if (dragged == null) return; e.preventDefault(); row.classList.toggle("end", after(e)); row.classList.toggle("over", !after(e)); });
      row.addEventListener("dragleave", () => row.classList.remove("over", "end"));
      row.addEventListener("dragend", () => { dragged = null; });
      row.addEventListener("drop", (e) => {
        e.preventDefault(); row.classList.remove("over", "end");
        if (dragged == null) return;
        const from = dragged, spot = after(e) ? index + 1 : index, to = spot > from ? spot - 1 : spot;
        dragged = null; moveRow(from, to);
      });
    }
    return row;
  });
  $("main").replaceChildren(h("div", { className: "bar" },
    h("div", { className: "info", style: `--h:${hue(l)}` }, h("h1", {}, icon(iconOf(l)), l.title),
      h("p", { className: "soft" }, plexMark(l), [kind, plural(l.items.length, l.kind === "playlist" ? "video" : "title"), minutes && l.kind === "playlist" && time(minutes)].filter(Boolean).join(" · ")),
      l.summary && h("p", { className: "about" }, l.summary),
      away(l) ? h("p", { className: "soft" }, `Shelfgap keeps this list${savedFor(l)?.total > savedFor(l)?.have ? `, and the ${plural(savedFor(l).total - savedFor(l).have, "title")} it is missing` : ""}. To change its titles, put it in Plex first.`) : planLine(l),
      chartsOf(l).length > 0 && h("p", {}, h("button", { className: "link", onclick: () => listSources(l) }, chartsOf(l).length === 1 ? `Source: ${chartsOf(l)[0].name}` : `${chartsOf(l).length} sources: ${names(chartsOf(l).map((c) => c.name), 3)}`)),
      !l.summary && !l.smart && h("p", {}, h("button", { className: "link soft", onclick: () => editList(l) }, "Add a description")),
      l.smart && h("p", { className: "soft" }, "Plex fills this smart list from a filter, so you can rename or delete it here but not change its titles.")),
    !fixed && l.kind === "collection" && h("select", { "aria-label": "Order", onchange: (e) => attempt(async () => { await api(path(l), "PATCH", { sort: +e.target.value }); await openList(l); }) },
      ...[[0, "By release date"], [1, "By title"], [2, "My own order"]].map(([v, t]) => h("option", { value: v, selected: l.sort === v }, t))),
    !fixed && h("button", { className: "primary", onclick: () => addMode(l) }, "Add titles"),
    plexButton(l),
    h("button", { onclick: () => editList(l) }, "Edit"),
    h("button", { className: "danger", onclick: () => deleteList(l) }, "Delete")),
  ...(S.kept ? [listTabs(l)] : l.items.length ? [h("div", { className: "bar tools" }, viewBar(() => listRows))] : []),
  S.tab === "missing" ? stillMissing(l) : l.items.length ? listRows.el : h("div", { className: "empty" }, h("h1", {}, "Nothing in this list yet"), h("p", {}, fixed ? "It was empty when you took it out of Plex." : "Use Add titles to search your library and add as you go.")), act);
  if (S.tab === "missing") missRows.set(missRows.data, 0);
  else if (l.items.length) listRows.set(l.items, top);
}
let missRows;
function listTabs(l) {
  const open = S.kept.todo.filter((t) => !t.skip), sure = open.filter((t) => t.sure);
  const go = (tab) => { S.tab = tab; drawList(0); };
  return h("div", { className: "bar" }, h("div", { className: "tabs" },
    h("button", { "aria-pressed": String(S.tab === "in"), onclick: () => go("in") }, `In this list ${l.items.length.toLocaleString()}`),
    h("button", { "aria-pressed": String(S.tab === "missing"), onclick: () => go("missing") }, `Still missing ${open.length.toLocaleString()}`)),
  h("span", { className: "grow" }),
  sure.length > 0 && h("button", { className: "primary", onclick: () => addFound(l, sure) }, sure.length === 1 ? `Add ${sure[0].title}, now in your library` : `Add ${sure.length.toLocaleString()} now in your library`),
  S.kept.source && h("button", { title: "Reads the list on TMDB again. It also happens by itself once a day.", onclick: (e) => attempt(async () => {
    const last = S.kept.source.news[0]?.at, button = e.currentTarget;
    button.disabled = true; button.textContent = "Checking…";
    try { await api(`/api/saved/${l.kind}/${l.key}/recheck`, "POST", {}); } finally { button.disabled = false; button.textContent = "Check TMDB now"; }
    await loadLists();
    if (!same(S.view, l)) return;
    await openList(l, true, S.tab);
    const news = S.kept?.source?.news[0];
    toast(news && news.at !== last ? `TMDB changed: ${plural(news.added.length, "new title")}, ${news.left.length.toLocaleString()} no longer on it.` : "Nothing changed on TMDB.");
  }) }, "Check TMDB now"),
  S.kept.source && h("button", { onclick: () => followed(l) }, S.kept.source.news.length ? "What changed on TMDB" : "Follows TMDB"),
  S.tab === "missing" && open.length > 0 && h("button", { onclick: () => download(`${l.title} missing.txt`.replace(/[\\/:*?"<>|]/g, " "), open.map((t) => [t.title, t.year && `(${t.year})`, t.imdb].filter(Boolean).join(" ")).join("\n") + "\n") }, "Save as text"),
  (S.tab === "missing" ? S.kept.todo : l.items).length > 0 && viewBar(() => (S.tab === "missing" ? missRows : listRows)));
}
/** What changed on the TMDB list that this list came from. */
function followed(l) {
  const s = S.kept.source, url = `/api/saved/${l.kind}/${l.key}`, again = (what, then) => attempt(async () => { await api(url + what, "POST", {}); await loadLists(); await openList(l, false, S.tab); then(); });
  const part = (name, list) => list.length > 0 && h("div", {}, h("strong", {}, `${name}: `), names(list, 12));
  dialog(h("div", { className: "stack" }, h("h2", {}, "Follows a TMDB list"), h("p", { style: "margin:0" }, "Shelfgap reads ", h("a", { href: `https://www.themoviedb.org/list/${s.tmdb}`, target: "_blank", rel: "noopener" }, "the list on TMDB"), ` once a day, last on ${new Date(s.at * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}. New titles go to Still missing, or are offered to add if you have them. Nothing in Plex changes by itself.`),
    h("div", { className: "choices" }, s.news.length ? s.news.map((n) => h("section", { className: "card" }, h("div", { className: "soft" }, new Date(n.at * 1000).toLocaleDateString(undefined, { dateStyle: "medium" })), part("New", n.added), part("No longer on it", n.left))) : h("p", { className: "soft" }, "It hasn't changed since you imported it.")),
    h("div", { className: "buttons" }, h("button", { onclick: () => again("/unfollow", () => { closeDialog(); toast("This list no longer follows TMDB."); }) }, "Stop following"), h("button", { onclick: () => again("/recheck", () => followed(S.open)) }, "Check now"), h("button", { className: "primary", onclick: closeDialog }, "Close"))));
}
function stillMissing(l) {
  const todo = [...S.kept.todo].sort((a, b) => a.skip - b.skip || b.sure - a.sure || a.n - b.n);
  const skip = (t, on) => attempt(async () => { await api(`/api/saved/${l.kind}/${l.key}/skip`, "POST", { n: t.n, skip: on }); await loadLists(); await openList(l, false, "missing"); });
  missRows = new Rows((t) => {
    const i = S.byKey.get(t.keys[0]);
    const about = t.skip ? "You don't need this one" : t.sure ? "Now in your library" : i ? `Not found. Is it ${i.title} (${i.year || "?"})?` : "Not in your library yet";
    const row = h("div", { className: "row" + (t.sure && !t.skip ? " on" : ""), "data-more": i?.key }, h("span", { className: "num pos-n" }, t.n + 1), i ? poster(i.key) : wantedCover(t),
      h("div", { className: "what" }, opener(t.sure ? i?.key : "n" + t.n, t.title + (t.year ? ` (${t.year})` : "")), h("div", { className: "s" }, about)),
      t.imdb && h("a", { href: `https://www.imdb.com/title/${encodeURIComponent(t.imdb)}/`, target: "_blank", rel: "noopener" }, "IMDb"),
      i && !t.skip && h("button", { onclick: () => addFound(l, [t]) }, t.sure ? "Add" : "Yes, add"),
      h("button", { onclick: () => skip(t, !t.skip) }, t.skip ? "Put back" : "Don't need"));
    return t.sure && i ? row : wanted({ ...t, maybe: i?.key }, row);
  }, { foot: 78 });
  missRows.data = todo;
  return todo.length ? missRows.el : h("div", { className: "empty" }, h("h1", {}, "Nothing is missing"), h("p", {}, "You have every title from the list you imported."));
}
async function addFound(l, list) {
  const items = list.map((t) => S.byKey.get(t.keys[0])).filter(Boolean);
  if (!(await confirmShows(l, items))) return;
  await attempt(async () => {
    const r = await api(`/api/saved/${l.kind}/${l.key}/add`, "POST", { picks: list.map((t) => ({ n: t.n, key: t.keys[0] })) }, `Adding ${plural(list.length, "title")} to ${l.title}…`);
    await loadLists(); await openList(l, false, S.tab); toast(report(l, r));
  });
}
async function addMode(l) {
  await attempt(async () => { S.target = l; S.targetKeys = new Set(l.items.map((i) => i.key)); S.person = null; S.f = { ...plainFilters(), sort: S.f.sort }; S.picked.clear();
    if (l.kind === "collection") { S.f.type = l.subtype === "movie" || l.subtype === "show" ? l.subtype : ""; S.f.section = S.sections.length > 2 ? l.section : ""; }
    S.libAt = 0; showLibrary(); });
}
async function moveRow(from, to) {
  const l = S.open;
  if (from === to) return listRows.paint();
  const [item] = l.items.splice(from, 1);
  l.items.splice(to, 0, item);
  listRows.set(l.items);
  await attempt(() => api(path(l) + "/move", "POST", { entry: item.entry, after: to ? l.items[to - 1].entry : null }, "Moving it…"));
  if (S.open === l && same(l, S.view)) await openList(l, true);
}
async function removeRows(entries) {
  const l = S.open;
  if (entries.length > 1 && !(await ask(`Remove ${plural(entries.length, "title")}?`, `They leave ${l.title} but stay in your Plex library.`, "Remove", true))) return;
  await attempt(async () => {
    await api(path(l) + "/items", "DELETE", { entries }, `Removing ${plural(entries.length, "title")}…`);
    toast(entries.length === 1 ? `Removed ${l.items.find((i) => i.entry === entries[0]).title} from ${l.title}.` : `Removed ${plural(entries.length, "title")} from ${l.title}.`);
  });
  await loadLists().catch(() => {});
  if (same(l, S.view)) await openList(l, true);
}
function editList(l, credit) {
  const title = h("input", { value: l.title, required: true, maxLength: 200 }), summary = h("textarea", { rows: 4, value: l.summary }), was = folderFor(l), folder = folderPick(was);
  const error = h("p", { className: "error", role: "alert" }), sources = creditText(l);
  const addSources = () => { const old = summary.value.replace(/\s*Sources: [^]*$/, ""); summary.value = (old ? old + "\n\n" : "") + sources; };
  if (credit) addSources();
  dialog(h("form", { onsubmit: async (e) => {
    e.preventDefault();
    try { await holding(async () => { await api(path(l), "PATCH", { title: title.value, summary: summary.value }, "Saving…"); const there = everyList().find((x) => same(x, l)); if (there) there.title = title.value.trim(); drawSide(); if (folderNamed(folder.value) !== was) await place([[folderNamed(folder.value), [l]]]); closeDialog(); await loadLists(); await openList(l); }); } catch (err) { error.textContent = err.message; }
  } }, h("h2", {}, `Edit ${l.kind}`), h("label", { className: "field" }, "Name", title), h("label", { className: "field" }, "Folder", folder), h("label", { className: "field" }, away(l) ? "Description" : "Description. Plex shows it too.", summary), sources && h("p", { style: "margin:0" }, h("button", { type: "button", onclick: addSources }, "Add the sources to it")), error,
  h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), h("button", { className: "primary" }, "Save"))));
  title.focus();
}
async function deleteList(l) {
  const text = l.smart ? "This is a smart list. Shelfgap can't bring its filter back, so this can't be undone. Your movies and shows stay in Plex."
    : away(l) ? "It goes to Recently deleted, so you can bring it back." : "It goes from Plex and from Shelfgap. Your movies and shows stay. You can bring the list back from Recently deleted, but not a custom poster. To keep the list here, use Take out of Plex instead.";
  if (!(await ask(`Delete ${l.title}?`, text, "Delete", true))) return;
  await attempt(async () => {
    const { undo } = await api(path(l), "DELETE", undefined, `Deleting ${l.title}…`);
    showLibrary(); await loadLists();
    undo ? toast(`Deleted ${l.title}.`, "Undo", () => restore(undo)) : toast(`Deleted ${l.title}.`);
  });
}
async function restore(id) {
  const r = await api(`/api/trash/${id}/restore`, "POST", {}, "Bringing the list back…");
  await loadLists(); if (r.kind === "kept") await openKept(r.key); else await openList(r);
  toast(r.missing ? `Restored, without ${plural(r.missing, "title")} that Plex no longer has.` : "Restored.");
}
async function showTrash() {
  S.view = { name: "trash" }; S.target = null; document.body.classList.remove("show-side"); drawSide();
  await attempt(async () => {
    const { trash } = await api("/api/trash");
    if (S.view.name !== "trash") return;
    const rows = new Rows((t) => h("div", { className: "row" }, h("div", { className: "what" }, h("div", { className: "t" }, t.title),
      h("div", { className: "s" }, `${{ playlist: "Playlist", collection: "Collection", kept: "Kept list" }[t.kind]} · ${plural(t.count, "title")} · deleted ${new Date(t.deleted * 1000).toLocaleString()}`)),
    h("button", { onclick: () => attempt(() => restore(t.id)) }, "Restore")), { plain: true });
    $("main").replaceChildren(h("div", { className: "bar" }, h("h1", {}, "Recently deleted")), trash.length ? rows.el
      : h("div", { className: "empty" }, h("p", {}, "Lists you delete in Shelfgap show up here, so you can bring them back.")));
    if (trash.length) rows.set(trash);
  });
}

// --- import -------------------------------------------------------------------------------
const TICK = { owned: "In your library", check: "Please check", missing: "Not in your library" };
function showImport() {
  openTab();
  if (S.imported) return S.imported.top ? showTop() : showMatches();
  if (S.batch && !S.pasteFor) return showBatch();
  const forPage = S.pasteFor;
  const text = h("textarea", { rows: 12, "aria-label": "The list", placeholder: forPage ? "Open the page, select the list, copy it and paste it here." : "https://…\n\nor\n\nThe Godfather (1972)\nHeat (1995)\n…" });
  // Browsers take minutes to paste a hundred pages into a text box, but no time to be handed the same text.
  text.addEventListener("paste", (e) => {
    const more = e.clipboardData?.getData("text/plain") || "";
    if (more.length > 5000) { e.preventDefault(); text.setRangeText(more, text.selectionStart, text.selectionEnd, "end"); }
  });
  const key = h("input", { autocomplete: "off", "aria-label": "TMDB key" }), keyBox = h("div", { className: "field", hidden: true });
  const error = h("p", { className: "error", role: "alert" }), go = h("button", { className: "primary" }, "Check against my library");
  const about = h("select", { "aria-label": "What is on the list", onchange: (e) => { S.importKind = e.target.value; which.hidden = S.importKind !== "episodes"; } }, ...[["", "Movies and TV shows"], ["show", "TV shows"], ["movie", "Movies"], ...(S.batch ? [] : [["episodes", "Episodes"]])].map(([v, t]) => h("option", { value: v }, t)));
  const which = seriesBoxes(S.importSeries || [], (names) => { S.importSeries = names; });
  about.value = (forPage && S.batch ? S.batch.kind : S.importKind) || ""; which.hidden = about.value !== "episodes";
  let fileName = "", running = false;
  const run = async () => {
    if (running) return;
    const urls = addresses(text.value);
    if (urls.length > 1 && about.value === "episodes") return void (error.textContent = "Read one page of episodes at a time.");
    if (urls.length > 1 && !forPage) return urls.length > 200 ? void (error.textContent = "That's a lot of addresses. Up to 200 work at once.") : readPages(urls, about.value);
    running = go.disabled = true; error.textContent = "";
    try {
      if (about.value === "episodes") {
        const im = await readEpisodes(text.value, which.keys(), forPage?.url);
        if (im) { S.pasteFor = null; S.imported = im; if (S.view.name === "import" && !S.view.tab) showTop(); } else error.textContent = "Shelfgap can't tell which series this is about. Choose it above. If there are several, add each of them.";
        running = go.disabled = false;
        return;
      }
      const r = await api("/api/import", "POST", { text: text.value, kind: about.value, one: !!forPage, ...(key.value ? { tmdb_key: key.value } : {}) }, urls.length ? `Reading ${hostOf(urls[0])}…` : "Finding the titles in your library…");
      if (r.need_key) {
        keyBox.hidden = false;
        keyBox.replaceChildren(h("p", {}, r.refused ? "TMDB didn't accept that key. " : "TMDB links need a free key, once. ", h("a", { href: "https://www.themoviedb.org/settings/api", target: "_blank", rel: "noopener" }, "Get one from your TMDB account"), " and paste it here."), key);
        key.focus();
      } else if (r.lists && !forPage) {
        if (S.view.name === "import" && !S.view.tab) readLists(r, text.value, about.value);
      } else {
        const im = toReview({ ...r, name: r.name || fileName, link: r.link || forPage?.url }, text.value, { kind: about.value, to: S.keepOnly ? "source" : undefined });
        S.pasteFor = null;
        if (S.batch) Object.assign(forPage, { im: { ...im, from: im.from || hostOf(forPage.url), part: forPage }, state: "done", use: true });
        S.imported = S.batch ? forPage.im : im;
        if (S.view.name === "import") showMatches();
      }
    } catch (e) {
      if (urls.length && !forPage && S.view.name === "import" && !S.view.tab) { S.pasteFor = { url: urls[0], error: e.message }; showImport(); } else error.textContent = e.message;
    }
    running = go.disabled = false;
  };
  if (forPage?.error) error.textContent = forPage.error;
  $("main").replaceChildren(importTabs("import"), h("div", { className: "scroll" }, h("form", { className: "import", onsubmit: (e) => { e.preventDefault(); run(); } },
    h("h1", {}, forPage ? "Paste the list from this page" : "Import a list"),
    forPage ? h("p", { className: "kept" }, h("span", { className: "what" }, h("a", { href: /^https?:\/\//i.test(forPage.url) ? forPage.url : "https://" + forPage.url, target: "_blank", rel: "noopener noreferrer" }, forPage.url)), h("button", { type: "button", onclick: () => { S.pasteFor = null; showImport(); } }, S.batch ? "Back to all pages" : "Use another address"))
      : h("p", { className: "soft" }, "Paste the address of the page a list is on, or several addresses, one on each line. You can also paste the list itself, or everything on its page: Shelfgap finds the titles between the scores, plots and names, and shows you what it left out. Many pages pasted one after another become a list each."),
    forPage && error, text, h("label", { className: "line" }, "What is on it?", about), which, keyBox, !forPage && error,
    !forPage && h("p", { className: "soft" }, "Some sites, such as IMDb, don't let programs read their pages. Copy the list there, or use the site's Export button and choose the CSV file here."),
    h("div", { className: "line" }, go, h("label", { className: "file" }, "Choose a CSV or text file", h("input", { type: "file", accept: ".csv,.txt,.tsv,text/*", onchange: async (e) => {
      const file = e.target.files[0]; if (!file) return;
      text.value = await file.text(); fileName = file.name.replace(/\.\w+$/, ""); e.target.value = ""; run();
    } }))),
    savedLists(),
    h("p", { className: "soft small-print" }, "Shelfgap uses the TMDB API but is not endorsed or certified by TMDB."))));
  text.focus();
}
function savedLists() {
  if (!S.saved.length) return h("p", { className: "soft" }, "Shelfgap keeps the titles you're missing from each list you import, so you can come back and add them later.");
  const one = (s) => {
    const l = everyList().find((x) => same(x, s)), miss = s.total - s.have;
    return h("div", { className: "kept" }, h("div", { className: "what" }, h("div", { className: "t" }, l ? l.title : s.name),
      h("div", { className: "s" }, l ? `You have ${s.have.toLocaleString()} of ${s.total.toLocaleString()}${s.ready ? `, and ${s.ready.toLocaleString()} more turned up` : ""}` : "This list was deleted outside Shelfgap")),
    l ? h("button", { type: "button", onclick: () => openList(l, false, miss ? "missing" : "in") }, miss ? `See ${miss.toLocaleString()} missing` : "Open")
      : h("button", { type: "button", onclick: () => attempt(async () => { await api(`/api/saved/${s.kind}/${s.key}`, "DELETE"); await loadLists(); showImport(); }) }, "Forget it"));
  };
  return h("section", {}, h("h2", {}, "Lists you imported"), ...byFolder(S.saved).map(([f, some]) => (f ? h("details", { className: "kept-in" }, h("summary", {}, `📁 ${f} (${plural(some.length, "list")})`), some.map(one)) : some.map(one))).flat());
}
/** The copy to use: a film can be in two libraries, and a collection needs the one from its own. */
function copyFor(r, t) {
  if (t.kind !== "collection") return r.key;
  if (S.byKey.get(r.key)?.section === t.section) return r.key;
  const chosen = S.byKey.get(r.key);
  return r.keys.find((k) => { const i = S.byKey.get(k); return i?.section === t.section && chosen && i.title === chosen.title && i.year === chosen.year; });
}
const keysFor = (im, t) => [...new Set(im.rows.filter((r) => r.use).map((r) => copyFor(r, t)).filter(Boolean))];
/** Makes the new list, or adds to the list t, and remembers the whole source, so what's missing now can be added when it turns up. */
async function putImport(im, t, title) {
  const keys = keysFor(im, t);
  let list = t, r;
  if (t.key) r = await api(path(t) + "/items", "POST", { items: keys });
  else { r = await api("/api/lists", "POST", { ...t, title, items: keys, keep_order: true, summary: im.about }); list = { ...t, key: r.key, title: title.trim() }; }
  await api(`/api/saved/${list.kind}/${list.key}`, "POST", { source: im.source, rows: im.rows.map(({ title, year, imdb, tmdb, kind, original, ...x }) => ({ title, year, imdb, tmdb, kind, original,
    got: x.use ? copyFor(x, t) || null : null, skip: !x.use && x.status === "owned", no: x.refused || (!x.use && x.status === "check" ? x.keys : []) })) });
  if (im.charts) await api("/api/charts/use", "POST", { kind: list.kind, key: list.key, charts: im.charts, on: true });
  else await keepSource(im, list, title.trim() || list.title);
  if (im.charts && !t.key) await api("/api/folders/place", "POST", { lists: [{ kind: list.kind, key: list.key }], folder: im.folder || "" });
  await loadLists(); await showNew(list);
  const left = savedFor(list), more = left && left.total > left.have ? ` The ${plural(left.total - left.have, "missing title is", "missing titles are")} saved with it.` : "";
  toast((t.key ? report(list, r) : `Created ${list.title} with ${plural(r.added, list.kind === "playlist" ? "video" : "title")}.`) + more);
}
/** Opens a list and makes sure that you can see it in the side panel. */
function showNew(list) {
  const group = list.kind === "playlist" ? "playlists" : "c" + list.section, folder = folderFor(list);
  $("side-find").value = ""; setFolded(group, false); if (folder) setFolded(`open:${group}:${folder}`, true);
  return openList(list);
}
const importRow = (e, n) => ({ ...e, n: n + 1, use: e.tick && e.status !== "missing", key: e.keys[0] });
function showMatches() {
  const im = S.imported, count = (s) => im.rows.filter((r) => r.status === s).length;
  const name = h("input", { value: im.name, placeholder: "Name for the new list", "aria-label": "Name", maxLength: 200, oninput: (e) => { im.name = e.target.value; } });
  const to = h("select", { "aria-label": "Where to put them", onchange: (e) => { im.to = e.target.value; sync(); } },
    h("option", { value: "playlist" }, "New playlist"), !im.charts && !im.parts && h("option", { value: "source" }, "No playlist, only keep it in Shelfgap"), ...S.sections.map((s) => h("option", { value: "c" + s.id }, `New collection in ${s.title}`)),
    ...listOptions(S.lists.filter((l) => !l.smart), (l) => h("option", { value: `${l.kind}/${l.key}` }, `Add to ${l.title} (${l.kind})`)));
  const again = im.name && S.lists.find((l) => !l.smart && fold(l.title) === fold(im.name));
  if (im.to) to.value = im.to; else if (again) to.value = `${again.kind}/${again.key}`;
  if (!to.value) to.value = "playlist";
  const go = h("button", { className: "primary", onclick: () => save() });
  const target = () => {
    const v = to.value;
    if (v === "playlist" || v === "source") return { kind: v };
    if (v[0] === "c" && !v.includes("/")) return { kind: "collection", section: +v.slice(1) };
    return S.lists.find((l) => `${l.kind}/${l.key}` === v);
  };
  const chosen = () => keysFor(im, target());
  const note = h("span", { className: "soft" });
  const sync = () => {
    const n = chosen().length, ticked = im.rows.filter((r) => r.use).length, t = target();
    name.hidden = !!t.key || t.kind === "source"; go.disabled = saving; go.textContent = t.kind === "source" ? "Keep it" : t.key ? `Add ${plural(n, "title")}` : n ? `Create with ${plural(n, "title")}` : "Create an empty list";
    note.textContent = t.kind === "collection" && ticked > n ? `${plural(ticked - n, "ticked title isn't", "ticked titles aren't")} in that library.` : "";
  };
  const called = (k) => { const i = S.byKey.get(k); return i ? `${i.title}${i.title.includes(`(${i.year})`) ? "" : ` (${i.year || "?"})`}${i.type === "show" ? ", TV" : ""}${S.sections.length > 2 ? `, ${S.sections.find((s) => s.id === i.section)?.title}` : ""}` : "Unknown"; };
  const draw = (r) => h("div", { className: "row" + (r.use ? " on" : ""), "data-more": r.key || null },
    h("label", {}, h("input", { type: "checkbox", checked: r.use, disabled: !r.keys.length, "aria-label": `Use ${r.title}`, "data-f": "c" + r.n, onchange: (e) => { r.use = e.target.checked; rows.paint(); sync(); } })),
    h("span", { className: "num pos-n" }, r.n),
    r.key ? poster(r.key) : wantedCover(r),
    h("div", { className: "what" }, opener(r.status === "owned" ? r.key : "n" + r.n, [r.title, r.year && `(${r.year})`].filter(Boolean).join(" ")),
      h("div", { className: "s" }, r.status === "check" ? (r.keys.length > 1 ? "Which one is it?" : (!r.year && r.use ? `Taken as yours: ${called(r.key)}` : S.byKey.get(r.key)?.year && fold(S.byKey.get(r.key).title) === fold(r.title) ? `Yours is from ${S.byKey.get(r.key).year}. Is it the same?` : `Is it ${called(r.key)}?`)) : r.said ? "In your library, as you confirmed" : TICK[r.status])),
    r.status === "check" && r.keys.length > 1 && h("select", { className: "which", "aria-label": `Match for ${r.title}`, "data-f": "w" + r.n, onchange: (e) => { r.key = +e.target.value; r.use = true; rows.paint(); sync(); } },
      ...r.keys.map((k) => h("option", { value: k, selected: k === r.key }, called(k)))),
    r.status === "check" && h("button", { "data-f": "y" + r.n, onclick: () => decide([r], true) }, "Yes"),
    r.status === "check" && h("button", { "data-f": "x" + r.n, title: "I don't have this one", onclick: () => decide([r], false) }, "No"));
  /** Settle suggested matches: yes makes them yours, no makes them missing. */
  const decide = (list, yes) => {
    const before = list.map((r) => ({ ...r })), at = rows.at;
    for (const r of list) Object.assign(r, yes ? { status: "owned", said: true, use: true } : { status: "missing", refused: r.keys, keys: [], key: null, use: false });
    const show = () => { if (S.imported === im && S.view.name === "import") { showMatches(); } };
    if (im.show === "check" && !count("check")) im.show = "all";
    const same = im.show; show(); if (same === im.show && S.importRows) S.importRows.at = at;
    toast(yes ? (list.length === 1 ? `${S.byKey.get(list[0].key)?.title || list[0].title} it is.` : `Confirmed ${plural(list.length, "match", "matches")}.`) : `${list[0].title} counts as missing.`, "Undo", () => { list.forEach((r, n) => { delete r.said; delete r.refused; Object.assign(r, before[n]); }); show(); });
  };
  const rows = new Rows((r) => (r.status === "owned" ? draw(r) : wanted({ ...r, maybe: r.key }, draw(r))), { foot: count("check") ? 78 : 38 });
  // The lines that didn't look like titles. Any of them can still be put in, at its own place.
  const useLine = (x) => attempt(async () => {
    const { entries } = await api("/api/import", "POST", { text: x.text, plain: true, kind: im.kind });
    im.left = im.left.filter((y) => y !== x);
    im.rows = [...im.rows, ...entries.map((e) => ({ ...importRow(e, 0), line: x.line }))].sort((a, b) => a.line - b.line);
    im.rows.forEach((r, n) => { r.n = n + 1; });
    const at = leftRows.at; showMatches(); toast(`Added ${x.text.slice(0, 60)} as a title.`); im.at = at;
  });
  const everyLine = () => attempt(async () => {
    if (!(await ask("Use every line as a title?", "Do this if the titles were mostly missed. It replaces the titles found so far.", "Use every line"))) return;
    const r = await api("/api/import", "POST", { text: im.text, plain: true, kind: im.kind }, "Finding the titles in your library…");
    im.rows = r.entries.map(importRow); im.left = []; im.show = "all"; showMatches();
  });
  const leftRows = new Rows((x) => h("div", { className: "row" }, h("div", { className: "what" }, h("div", { className: "t", title: x.text }, x.text)), h("button", { onclick: () => useLine(x) }, "This is a title")), { plain: true });
  const leftBar = h("div", { className: "bar" }, h("span", { className: "soft grow" }, "These lines don't look like titles, so they are left out."), h("button", { onclick: everyLine }, "Use every line instead"));
  const filter = () => {
    const left = im.show === "left";
    leftRows.el.hidden = leftBar.hidden = !left; rows.el.hidden = view.hidden = left;
    if (left) leftRows.set(im.left, 0); else rows.set(im.rows.filter((r) => im.show === "all" || r.status === im.show), 0);
  };
  const view = viewBar(() => rows);
  const tabs = h("div", { className: "tabs" });
  const drawTabs = () => tabs.replaceChildren(...[["all", "All", im.rows.length], ...Object.entries(TICK).map(([s, t]) => [s, t, count(s)]), ...(im.left?.length ? [["left", "Left out", im.left.length]] : [])].map(([s, t, n]) =>
    h("button", { "aria-pressed": String(im.show === s), onclick: () => { im.show = s; drawTabs(); filter(); } }, `${t} ${n.toLocaleString()}`)));
  // Where the list came from. It is kept with the titles, for the credits and for Most listed.
  const from = h("input", { value: im.from || "", maxLength: 200, placeholder: "Name of the list", "aria-label": "Name of the source", oninput: (e) => { im.from = e.target.value; } });
  const where = h("input", { value: im.link || "", inputMode: "url", placeholder: "Its link, if you like", "aria-label": "Link to the source", oninput: (e) => { im.link = e.target.value; } });
  const sourceBar = im.parts ? h("div", { className: "bar soft" }, `From ${plural(im.parts.length, "list")}: ${names(im.parts.map((x) => x.from), 3)}`) : !im.charts && h("div", { className: "bar source" }, h("span", { className: "soft" }, "Source"), from, where, folderInput(im.folder, (v) => { im.folder = v; }), folderNames(), h("label", { title: "The place of each title then counts in Most listed" }, h("input", { type: "checkbox", checked: im.ranked, onchange: (e) => { im.ranked = e.target.checked; } }), "In order, best first"),
    im.next && h("button", { title: "This list is spread over several pages", onclick: () => holding(() => readRest(im)).then(() => { if (S.imported === im && S.view.name === "import" && !S.view.tab) showMatches(); }) }, "Goes on at another page. Read the rest"));
  const keepOnly = () => attempt(async () => {
    if (!im.from?.trim()) { toast("Give the list a name first."); return from.focus(); }
    const r = await keepSource(im); S.imported = null; S.importKind = ""; S.keepOnly = true; await loadCharts(); showImport();
    toast(`${r.updated ? "Updated" : "Kept"} ${im.from.trim()} with ${plural(r.count, "title")}. Paste the next one, or see your kept lists.`, "See kept lists", () => showKept());
  });
  let saving = false;
  async function save() {
    if (saving) return;
    if (to.value === "source") return keepOnly();
    const t = target(), keys = chosen(), items = keys.map((k) => S.byKey.get(k)).filter(Boolean);
    if (!t.key && !name.value.trim()) { toast("Give the new list a name first."); return name.focus(); }
    saving = true;
    if (!(await confirmShows(t, items))) { saving = false; return; }
    go.disabled = true;
    const done = busy(t.key ? `Adding ${plural(keys.length, "title")} to ${t.title}…` : `Creating ${name.value.trim()} with ${plural(keys.length, "title")}…`);
    await attempt(async () => {
      await putImport(im, t, name.value);
      S.imported = null; S.importKind = ""; if (im.parts) S.batch = null; S.keepOnly = false;
    });
    done(); saving = false;
    sync();
  }
  const missing = im.rows.filter((r) => r.status === "missing"), unsure = im.rows.filter((r) => r.status === "check");
  S.importRows = rows;
  $("main").replaceChildren(h("div", { className: "bar" }, h("h1", { className: "grow" }, im.settle ? `${plural(unsure.length, "title")} to check` : `You have ${(count("owned")).toLocaleString()} of ${im.rows.length.toLocaleString()}`),
    missing.length > 0 && !im.settle && h("button", { onclick: () => download("missing.txt", missing.map((r) => [r.title, r.year && `(${r.year})`, r.imdb].filter(Boolean).join(" ")).join("\n") + "\n") }, "Save missing titles"),
    h("button", { onclick: () => { S.imported = null; showImport(); } }, S.batch ? "Back to all lists" : "Start over")),
  h("div", { className: "bar" }, tabs, unsure.length > 0 && h("button", { className: "primary", title: "Uses the match shown beside each title", onclick: () => decide(unsure, true) }, unsure.length === 1 ? "Yes to the one to check" : `Yes to all ${unsure.length.toLocaleString()} to check`), view), sourceBar || "", leftBar, rows.el, leftRows.el, im.part || im.settle ? h("div", { className: "bar picked" }, h("span", { className: "grow" }), h("button", { className: "primary", onclick: () => { if (im.settle) share(im); S.imported = null; showImport(); } }, "Done")) : h("div", { className: "bar picked" }, to, name, note, h("span", { className: "grow" }), go));
  drawTabs(); filter(); sync();
}
function download(name, text) {
  const a = h("a", { href: URL.createObjectURL(new Blob([text], { type: "text/plain" })), download: name });
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// --- missing episodes ------------------------------------------------------------------------
const day = (d) => (d ? new Date(d + "T12:00:00").toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "no date");
const code = (e) => `S${String(e.season).padStart(2, "0")}E${String(e.number).padStart(2, "0")}`;
/** S01E02, S01E04 to E07 */
function ranges(list) {
  const out = [];
  for (const e of list) {
    const r = out[out.length - 1];
    if (r && r.b.season === e.season && r.b.number + 1 === e.number) r.b = e; else out.push({ a: e, b: e });
  }
  const text = out.slice(0, 4).map((r) => (r.a === r.b ? code(r.a) : `${code(r.a)} to E${String(r.b.number).padStart(2, "0")}`)).join(", ");
  return out.length > 4 ? `${text} and more` : text;
}
let missingTimer;
const M = { tab: "all", days: "", sort: "aired", q: "", data: null };
async function showMissing(quiet) {
  clearTimeout(missingTimer);
  if (!quiet) { S.view = { name: "missing" }; S.target = null; document.body.classList.remove("show-side"); drawSide(); $("main").replaceChildren(episodeTabs("missing"), h("div", { className: "empty soft" }, "Loading…")); }
  await attempt(async () => {
    const d = await api("/api/missing", "GET", undefined, false);
    if (S.view.name !== "missing" || S.view.tab) return;
    if (d.running) {
      $("main").replaceChildren(episodeTabs("missing"), h("div", { className: "empty" }, h("h1", {}, "Checking for missing episodes"),
        h("p", {}, d.total ? `${d.done.toLocaleString()} of ${plural(d.total, "show")} checked with TVmaze.` : "Reading your episodes from Plex."),
        d.total > 0 && h("progress", { max: d.total, value: d.done, "aria-label": "Progress" }),
        h("p", {}, "The first check looks up every show, about one a second. Later checks only look at shows that changed. You can keep using Shelfgap meanwhile.")));
      missingTimer = setTimeout(() => showMissing(true), 3000);
      return;
    }
    M.data = d; drawMissing();
  });
}
function drawMissing() {
  const d = M.data, live = d.shows.filter((s) => !s.ignored);
  const since = M.days ? new Date(Date.now() - M.days * 864e5).toISOString().slice(0, 10) : "";
  const inTime = (list) => (since ? list.filter((e) => e.aired >= since) : list);
  for (const s of d.shows) { s.after = inTime(s.new); s.before = inTime(s.gaps); s.all = [...s.before, ...s.after]; }
  const aired = (s) => s[KEY[M.tab]].reduce((m, e) => (e.aired > m ? e.aired : m), "");
  const KEY = { all: "all", after: "after", before: "before", ignored: "all" };
  const sets = { all: live.filter((s) => s.all.length), after: live.filter((s) => s.after.length), before: live.filter((s) => s.before.length),
    ignored: d.shows.filter((s) => s.ignored), unmatched: d.unmatched };
  const total = (k) => sets[k].reduce((n, s) => n + s[k].length, 0);
  const check = h("button", { onclick: () => attempt(async () => { await api("/api/missing/check", "POST", {}); await showMissing(); }) }, "Check now");
  if (!d.checked && !d.shows.length) {
    check.className = "primary";
    return $("main").replaceChildren(episodeTabs("missing"), h("div", { className: "empty" }, h("h1", {}, "Missing episodes"), d.error && h("p", { className: "error" }, d.error),
      h("p", {}, "Shelfgap compares your shows with TVmaze's free episode guide. It sends each show's public ID, or its title if there is no ID."), check));
  }
  const rows = new Rows((s) => {
    const list = M.tab === "unmatched" ? [] : s[KEY[M.tab]];
    const about = M.tab === "unmatched" ? "TVmaze doesn't have this show under your Plex match"
      : [ranges(list), list.length > 0 && `latest aired ${day(aired(s))}`, s.status === "Ended" && "ended", s.odd && "numbered differently on TVmaze, so check"].filter(Boolean).join(" · ");
    return h("div", { className: "row", "data-more": s.key }, poster(s.key),
      h("div", { className: "what" }, opener(s.key, s.title + (s.year ? ` (${s.year})` : "")), h("div", { className: "s", title: about }, about)),
      M.tab !== "unmatched" && h("span", { className: "num" }, plural(list.length, "episode")),
      M.tab !== "unmatched" && h("button", { onclick: () => episodesOf(s, list) }, "Episodes"),
      M.tab !== "unmatched" && h("button", { onclick: () => attempt(async () => { await api("/api/missing/ignore", "POST", { key: s.key, ignored: !s.ignored }); s.ignored = !s.ignored; drawMissing(); }) }, s.ignored ? "Stop ignoring" : "Ignore"));
  }, { foot: 78 });
  const visible = () => {
    const out = sets[M.tab].filter((s) => fold(s.title).includes(fold(M.q)));
    if (M.tab === "unmatched" || M.sort === "title") return out.sort((a, b) => a.title.localeCompare(b.title));
    return out.sort(M.sort === "most" ? (a, b) => b[KEY[M.tab]].length - a[KEY[M.tab]].length : (a, b) => aired(b).localeCompare(aired(a)));
  };
  const pick = (key, label, options) => h("select", { "aria-label": label, onchange: (e) => { M[key] = e.target.value; drawMissing(); } },
    ...options.map(([v, t]) => h("option", { value: v, selected: M[key] === v }, t)));
  const tabs = h("div", { className: "tabs" }, ...[["all", "Everything missing"], ["after", "After your last episode"], ["before", "Gaps"], ["ignored", "Ignored"], ["unmatched", "Not matched"]].map(([k, t]) =>
    h("button", { "aria-pressed": String(M.tab === k), onclick: () => { M.tab = k; drawMissing(); } }, `${t} ${sets[k].length.toLocaleString()}`)));
  const csv = (v) => { const t = String(v ?? ""); return `"${(/^[=+\-@]/.test(t) ? "'" + t : t).replace(/"/g, '""')}"`; };
  const save = () => download("missing-episodes.csv", "\ufeffShow,Year,Season,Episode,Title,Aired,Kind\n" + visible().flatMap((s) => [["before", "Gap"], ["after", "After your last episode"]].filter(([k]) => [k, "all", "ignored"].includes(M.tab)).flatMap(([k, t]) =>
    s[k].map((e) => [s.title, s.year, e.season, e.number, e.title, e.aired, t].map(csv).join(",")))).join("\n") + "\n");
  $("main").replaceChildren(episodeTabs("missing"), h("div", { className: "bar" },
    h("div", { className: "info" }, h("h1", {}, `${plural(total("all"), "missing episode")} in ${plural(sets.all.length, "show")}`),
      h("p", { className: "soft" }, `${total("after").toLocaleString()} after the last episode you have, ${total("before").toLocaleString()} in gaps before it. Compared ${plural(d.compared, "show")}, last on ${new Date(d.checked * 1000).toLocaleString()}. Guide by `, h("a", { href: "https://www.tvmaze.com", target: "_blank", rel: "noopener" }, "TVmaze"), "."),
      d.error && h("p", { className: "error" }, d.error)),
    h("button", { onclick: save, disabled: M.tab === "unmatched" || !sets[M.tab].length, title: "Saves what is shown below" }, "Save as CSV"), check),
  h("div", { className: "bar" }, tabs,
    pick("days", "Aired", [["", "Aired any time"], ["30", "Aired in the last month"], ["182", "Aired in the last 6 months"], ["365", "Aired in the last year"], ["1826", "Aired in the last 5 years"]]),
    pick("sort", "Sort", [["aired", "Latest aired first"], ["most", "Most missing first"], ["title", "By title"]]),
    h("input", { type: "search", value: M.q, placeholder: "Find a show", "aria-label": "Find a show", oninput: (e) => { M.q = e.target.value; rows.set(visible(), 0); } }), viewBar(() => rows)), rows.el);
  rows.set(visible(), 0);
}
function episodesOf(s, list, back) {
  const seasons = new Map();
  for (const e of list) seasons.set(e.season, [...(seasons.get(e.season) || []), e]);
  dialog(h("div", { className: "stack" }, h("h2", {}, s.title), s.next && h("p", { style: "margin:0", className: "soft" }, `Next: ${code(s.next)} on ${day(s.next.aired)}`),
    h("div", { className: "choices" }, ...[...seasons].map(([n, all]) => h("details", { open: seasons.size < 3 }, h("summary", {}, `Season ${n} `, h("span", { className: "soft" }, plural(all.length, "episode"))),
      ...all.map((e) => h("div", { className: "ep" }, h("span", {}, `${e.number}. ${e.title}`), h("span", { className: "soft" }, day(e.aired))))))),
    h("div", { className: "buttons" }, s.url && h("a", { href: /^https:/.test(s.url) ? s.url : null, target: "_blank", rel: "noopener", className: "grow" }, "Open on TVmaze"), back && h("button", { onclick: back }, "Back"), h("button", { onclick: closeDialog }, "Close"))));
}

// --- drives ---------------------------------------------------------------------------------
const bytes = (n) => (n >= 1e12 ? `${(n / 1e12).toFixed(n >= 1e13 ? 0 : 1)} TB` : n >= 1e10 || !n ? `${Math.round(n / 1e9)} GB` : n >= 1e8 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.ceil(n / 1e6)} MB`);
const driveName = (d) => (d.path === "/" ? "System drive" : d.path.split("/").pop());
const HEALTH = { good: ["✓", "Healthy"], watch: ["!", "Keep an eye on it"], bad: ["✕", "Needs attention"], unknown: ["?", "Health unknown"] };
async function loadDrives() {
  try {
    const { drives } = await api("/api/drives"), open = !folded.has("drives"), tight = drives.filter((d) => d.used / (d.used + d.free) >= 0.95).length, ill = drives.filter((d) => ["watch", "bad"].includes(d.health.state)).length;
    $("drives").replaceChildren(h("button", { className: "fold", "aria-expanded": String(open), onclick: () => { setFolded("drives", open); loadDrives(); } }, h("span", { className: "chev", "aria-hidden": "true" }), icon("drive"),
      h("span", { className: "name" }, "Drives"), !open && (ill > 0 ? h("span", { className: "warn" }, "Check health") : tight > 0 && h("span", { className: "state-watch" }, `${tight} low on space`))), ...(open ? drives : []).map((d) => {
      const used = Math.round((d.used / (d.used + d.free)) * 100);
      return h("button", { className: "drive" + (used >= 95 ? " full" : ""), "aria-current": S.view.name === "drive" && S.view.path === d.path ? "page" : null, onclick: () => showDrive(d.path), title: `${d.path}${d.libraries.length ? `, holds ${d.libraries.join(", ")}` : ""}` },
        h("div", { className: "drive-name" }, h("span", {}, driveName(d)), h("span", { className: used >= 95 ? "state-watch" : "soft" }, used >= 95 ? `Low space, ${used}% full` : `${used}% full`)),
        h("progress", { max: 100, value: used, "aria-label": `${d.path} is ${used}% full` }),
        h("div", { className: "drive-foot soft" }, h("span", {}, `${bytes(d.free)} free of ${bytes(d.total)}`), h("span", { className: "state-" + d.health.state }, HEALTH[d.health.state].join(" "))));
    }));
  } catch { $("drives").replaceChildren(); }
}
setInterval(loadDrives, 300000);

const D = { tab: "all", more: 100, unwatched: false };
async function showDrive(where) {
  await attempt(async () => {
    const view = { name: "drive", path: where };
    S.view = view; S.target = null; D.more = 100;
    document.body.classList.remove("show-side"); drawSide(); loadDrives();
    $("main").replaceChildren(h("div", { className: "empty soft" }, "Loading…"));
    const d = await api("/api/drive?path=" + encodeURIComponent(where)).catch((e) => { if (S.view === view) showLibrary(); throw e; });
    if (S.view === view) drawDrive(d);
  });
}
const span = (days) => (days < 45 ? plural(Math.max(1, Math.round(days)), "day") : days < 700 ? `${Math.round(days / 30.4)} months` : days < 1826 ? `${Math.round(days / 365)} years` : "more than 5 years");
function healthPanel(d) {
  const { health: s, hardware: w } = d, [mark, word] = HEALTH[s.state], facts = [];
  if (w.model) facts.push(["Drive", `${w.model}, ${w.kind}${w.usb ? " on USB" : ""}`]);
  if (s.temperature) facts.push(["Temperature", `${s.temperature} °C`]);
  if (s.hours != null) facts.push(["Running time", s.hours < 8766 ? `${plural(Math.round(s.hours / 24), "day")}` : `${(s.hours / 8766).toFixed(1)} years`]);
  if (s.told && s.bad != null) facts.push(["Damaged spots", s.bad.toLocaleString()]);
  if (s.wear != null) facts.push(["Wear", `${s.wear}% of its rated life`]);
  if (s.written) facts.push(["Written so far", bytes(s.written)]);
  if (w.file_errors != null) facts.push(["File system errors", w.file_errors.toLocaleString()]);
  if (s.told && s.read) facts.push(["Last checked", new Date(s.read * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })]);
  const note = s.told ? null : s.setup ? h("p", { className: "soft" }, w.usb ? "This drive's USB case doesn't pass its own health report on, so only the signs that Linux can see are shown. That is common with USB drives and doesn't mean anything is wrong."
    : "This drive doesn't share a health report, so only the signs that Linux can see are shown.")
    : h("p", { className: "soft" }, "To see the drive's own health report, turn on the drive health add-on: put ", h("code", {}, "COMPOSE_PROFILES=health"), " in the .env file next to compose.yaml and run ", h("code", {}, "docker compose up -d"), ". A sleeping drive is read once it wakes up.");
  return h("section", { className: "card" }, h("h2", {}, "Health"),
    h("p", { className: "verdict state-" + s.state }, h("span", { "aria-hidden": "true" }, mark), ` ${word}`),
    s.reasons.length ? h("ul", {}, s.reasons.map((r) => h("li", {}, r))) : s.state === "good" && h("p", { className: "soft" }, "The drive reports no problems. Any drive can still fail without warning, so keep a copy of what you can't replace."),
    note, h("dl", {}, facts.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])));
}
function monthsPanel(d) {
  const list = [], at = new Date(); at.setDate(1);
  for (let n = 0; n < 24; n++) { const id = `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, "0")}`; list.unshift({ id, size: d.months[id] || 0, name: at.toLocaleDateString(undefined, { month: "long", year: "numeric" }) }); at.setMonth(at.getMonth() - 1); }
  const top = Math.max(...list.map((m) => m.size));
  if (!top) return null;
  const said = h("p", { className: "soft said", "aria-live": "polite" }), rest = `Most in one month: ${bytes(top)}, in ${list.find((m) => m.size === top).name}`;
  said.textContent = rest;
  return h("section", { className: "card" }, h("h2", {}, "Added each month"), said,
    h("div", { className: "months", onmouseleave: () => { said.textContent = rest; } }, list.map((m) => {
      const say = () => { said.textContent = `${m.name}: ${bytes(m.size)}`; };
      return h("button", { className: "month", "aria-label": `${m.name}: ${bytes(m.size)}`, onmouseenter: say, onfocus: say, onclick: say }, h("span", { style: `height:${(m.size / top) * 100}%` }));
    })),
    h("div", { className: "drive-foot soft" }, h("span", {}, list[0].name), h("span", {}, list.at(-1).name)),
    h("p", { className: "soft" }, "From the dates Plex added each file. Files you have deleted since aren't counted."));
}
function drawDrive(d, top = 0) {
  const known = new Map(S.items.map((i) => [i.key, i])), listed = d.libraries.reduce((n, [, size]) => n + size, 0), rate = d.pace?.rate, days = rate > 0 ? d.free / rate : 0;
  const tile = (value, label, note) => h("div", { className: "tile" }, h("strong", {}, value), h("span", {}, label), note && h("span", { className: "soft" }, note));
  const parts = [...d.libraries.map(([id, size]) => ({ name: S.sections.find((s) => s.id === id)?.title || "A removed library", size, hue: hue({ section: id }) })), { name: "Everything else", size: Math.max(0, d.used - listed), other: true }].filter((p) => p.size > d.total / 1e5);
  const big = Math.max(...parts.map((p) => p.size), 1);
  const all = d.titles.map(([key, size, files]) => ({ i: known.get(key), size, files })).filter((t) => t.i);
  const sets = { all, movie: all.filter((t) => t.i.type === "movie"), show: all.filter((t) => t.i.type === "show"), extra: all.filter((t) => t.i.type === "movie" && t.files > 1) };
  const shown = sets[D.tab].filter((t) => !D.unwatched || !t.i.watched), sum = shown.reduce((n, t) => n + t.size, 0);
  const again = (change) => { const at = $("main").querySelector(".scroll").scrollTop; change(); drawDrive(d, at); };
  const each = (t) => (t.i.type === "show" ? `${plural(t.files, "file")}, about ${bytes(t.size / t.files)} each` : [t.files > 1 && `${t.files} files`, t.i.resolution && (/^\d+$/.test(t.i.resolution) ? t.i.resolution + "p" : t.i.resolution.toUpperCase()), t.i.minutes > 0 && `${bytes((t.size / t.i.minutes) * 60)} an hour`].filter(Boolean).join(", "));
  const page = h("div", { className: "scroll drive-page" },
    h("div", { className: "tiles" }, tile(bytes(d.free), "free", `of ${bytes(d.total)}`), tile(bytes(d.used), "used", `${Math.round((d.used / (d.used + d.free)) * 100)}% full${d.used / (d.used + d.free) >= 0.95 ? ", low on space" : ""}`),
      listed > 0 && tile(bytes(d.month), "added in 30 days", `${bytes(d.quarter)} in 90 days`),
      d.pace && listed > 0 && (rate > 0 ? tile(span(days), "until full", d.pace.from === "measured" ? `at the pace of the last ${d.pace.days} days` : "at the pace of what you added in 90 days") : tile("Not filling", "up", "over the last 90 days"))),
    d.reading && h("p", { className: "soft" }, "Shelfgap is still reading file sizes from Plex, so the numbers below are not complete yet. Open this page again in a few minutes."),
    h("div", { className: "cards2" }, healthPanel(d),
      listed > 0 && h("section", { className: "card" }, h("h2", {}, "What uses the space"), parts.map((p) => h("div", { className: "part" + (p.other ? " other" : ""), style: p.other ? "" : `--h:${p.hue}` }, h("span", {}, p.name), h("span", { className: "soft" }, bytes(p.size)), h("div", { className: "meter" }, h("span", { style: `width:${(p.size / big) * 100}%` })))),
        h("p", { className: "soft" }, "Everything else is files Plex doesn't list, such as extras, subtitles, downloads and other folders.")),
      monthsPanel(d)),
    all.length > 0 && h("section", { className: "biggest" }, h("h2", {}, "Largest titles"),
      h("div", { className: "bar" }, h("div", { className: "tabs" }, [["all", "All"], ["movie", "Movies"], ["show", "Shows"], ["extra", "Movies with several files"]].filter(([k]) => sets[k].length).map(([k, t]) => h("button", { "aria-pressed": String(D.tab === k), onclick: () => again(() => { D.tab = k; D.more = 100; }) }, t))),
        h("label", { className: "check" }, h("input", { type: "checkbox", checked: D.unwatched, onchange: (e) => again(() => { D.unwatched = e.target.checked; D.more = 100; }) }), " Not watched"), h("span", { className: "soft" }, `${plural(shown.length, "title")}, ${bytes(sum)}`)),
      h("ol", {}, shown.slice(0, D.more).map((t) => h("li", { "data-more": t.i.key }, poster(t.i.key, true), h("div", { className: "what" }, opener(t.i.key, t.i.title), h("div", { className: "s" }, [t.i.year, S.sections.find((s) => s.id === t.i.section)?.title, each(t)].filter(Boolean).join(" · "))), h("span", { className: "num" }, bytes(t.size))))),
      shown.length > D.more && h("button", { onclick: () => again(() => { D.more += 200; }) }, "Show more")));
  $("main").replaceChildren(h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, icon("drive"), driveName(d)), h("p", { className: "soft" }, d.path === "/" ? "Holds Ubuntu, Plex's own data and Shelfgap" : d.path)), h("button", { onclick: () => showDrive(d.path) }, "Refresh")), page);
  page.scrollTop = top;
}

// --- connection and refresh ----------------------------------------------------------
let pinTimer;
function showSetup(st) {
  const box = h("div", {}, h("button", { className: "primary", onclick: () => attempt(async () => {
    const { code } = await api("/api/signin", "POST", {});
    box.replaceChildren(h("p", {}, "Open ", h("a", { href: "https://plex.tv/link", target: "_blank", rel: "noopener" }, "plex.tv/link"), " and enter this code:"), h("div", { className: "code" }, code), h("p", {}, "This page continues by itself."));
    clearInterval(pinTimer);
    pinTimer = setInterval(async () => {
      try { if ((await api("/api/signin", "GET", undefined, false)).done) { clearInterval(pinTimer); start(); } } catch (e) { clearInterval(pinTimer); toast(e.message); showSetup(st); }
    }, 2500);
  }) }, st.signed_in ? "Sign in again" : "Sign in with Plex"), " ", h("button", { onclick: start }, "Try again"));
  $("main").replaceChildren(h("div", { className: "empty" }, h("h1", {}, st.signed_in ? "Can't connect to Plex" : "Connect Shelfgap to your Plex server"),
    h("p", {}, st.signed_in ? st.error : "Sign in once with the Plex account that owns the server. Shelfgap never sees your password."), box));
}
function showPassword() {
  const state = S.password, field = (label, auto) => h("input", { type: "password", autocomplete: auto, "aria-label": label });
  const current = field("Current password", "current-password"), next = field("New password", "new-password"), again = field("New password again", "new-password"), error = h("p", { className: "error", role: "alert" });
  const save = async (password) => {
    error.textContent = "";
    if (password !== null && !password) { error.textContent = "Type a new password."; return; }
    if (password !== null && password !== again.value) { error.textContent = "The two new passwords aren't the same."; return; }
    try { await api("/api/password", "POST", { current: current.value, password: password || "" }); closeDialog(); toast(password ? "Password saved. Other browsers have to enter it." : "Shelfgap opens without a password now."); poll(); } catch (e) { error.textContent = e.message; }
  };
  const row = (label, input) => h("label", { className: "field" }, label, input);
  if (state === "fixed") return dialog(h("h2", {}, "Password"), h("p", {}, "The password is set by APP_PASSWORD in your settings file. Change it there."),
    h("div", { className: "buttons" }, h("button", { onclick: signOut }, "Sign out"), h("button", { onclick: closeDialog }, "Close")));
  dialog(h("form", { onsubmit: (e) => { e.preventDefault(); save(next.value); } }, h("h2", {}, "Password"),
    state === "open" && h("p", {}, "Shelfgap has no password, so anyone on your network can change your lists."),
    state === "set" && row("Current password", current), row("New password, 8 characters or more", next), row("New password again", again), error,
    h("div", { className: "buttons" }, state === "set" && h("button", { type: "button", onclick: signOut }, "Sign out"), state === "set" && h("button", { type: "button", onclick: () => save(null) }, "Remove password"), h("button", { type: "button", onclick: closeDialog }, "Cancel"), h("button", { className: "primary" }, "Save"))));
}
const signOut = () => attempt(async () => { await api("/api/logout", "POST", {}); location.replace("/login"); });
let polling, lastRead = 0;
async function poll() {
  clearTimeout(polling);
  let st;
  try { st = await api("/api/status", "GET", undefined, false); } catch (e) { $("sync").textContent = e.message; polling = setTimeout(poll, S.loaded ? 10000 : 3000); return null; }
  S.password = st.password;
  const ago = Math.round((Date.now() / 1000 - st.synced) / 60);
  $("sync").textContent = st.syncing ? `Reading library: ${st.read.toLocaleString()} titles` : st.sync_error ? st.sync_error
    : st.synced ? `${st.count.toLocaleString()} titles, updated ${ago < 1 ? "just now" : ago < 90 ? ago + " min ago" : Math.round(ago / 60) + " h ago"}` : "";
  $("refresh").disabled = st.syncing || !st.server;
  if (st.server && (!S.loaded || st.synced !== lastRead)) {
    try {
      await holding(async () => { await Promise.all([loadLibrary(), loadLists()]); filterFields = null; await findMore(); });
      lastRead = st.synced; // only now, so that a load that failed is tried again
      S.loaded = true; clearInterval(pinTimer); document.body.classList.remove("starting");
      drawSide(); redraw(); loadDrives();
    } catch (e) {
      $("sync").textContent = `${e.message} Trying again…`;
      polling = setTimeout(poll, 3000); return st;
    }
  } else if (!S.loaded && !st.server && S.setup !== `${st.signed_in}${st.error}`) { S.setup = `${st.signed_in}${st.error}`; showSetup(st); }
  polling = setTimeout(poll, st.syncing ? 1500 : S.loaded ? 30000 : 5000);
  return st;
}
/** Until the library and the lists are here, there is nothing to choose from, so the page says that it is loading. */
function start() {
  document.body.classList.add("starting"); S.setup = null;
  $("main").replaceChildren(h("div", { className: "empty soft" }, h("p", {}, "Loading your library and lists…")));
  return poll();
}
$("nav-library").onclick = () => { S.target = null; if (S.person) leavePerson(); showLibrary(); };
$("nav-trash").onclick = showTrash;
setUpSettings();
$("nav-import").onclick = showImport;
$("nav-missing").onclick = () => showMissing();
$("surprise").onclick = () => surpriseMe();
$("most-listed").onclick = () => openRanking();
$("watch-next").onclick = () => openRanking(null, "next");
$("nav-wanted").onclick = () => showGaps();
$("new-list").onclick = () => newList();
$("side-find").oninput = () => { $("lists").scrollTop = 0; drawSide(); };
$("side-find").onkeydown = (e) => {
  if (e.key === "Enter") $("lists").querySelector(".open")?.click();
  if (e.key === "Escape") { e.target.value = ""; drawSide(); }
};
$("side-sort").value = kept("side-sort", "name");
$("side-sort").onchange = (e) => { localStorage.setItem("side-sort", JSON.stringify(e.target.value)); drawSide(); };
function sideWidth(w) { w = Math.round(Math.min(600, Math.max(220, w))); $("side").style.setProperty("--side", w + "px"); $("grip").setAttribute("aria-valuenow", w); localStorage.setItem("side-width", w); }
sideWidth(kept("side-width", 300));
$("grip").onpointerdown = (e) => { e.preventDefault(); $("grip").setPointerCapture(e.pointerId); $("grip").onpointermove = (m) => sideWidth(m.clientX); };
$("grip").onpointerup = $("grip").onpointercancel = () => { $("grip").onpointermove = null; };
$("grip").onkeydown = (e) => { const d = { ArrowLeft: -20, ArrowRight: 20 }[e.key]; if (d) { e.preventDefault(); sideWidth($("side").offsetWidth + d); } };
$("menu").onclick = () => document.body.classList.toggle("show-side");
$("refresh").onclick = () => attempt(async () => { await api("/api/sync", "POST", {}); poll(); });
document.addEventListener("keydown", (e) => {
  if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName) && !$("dialog").open) { e.preventDefault(); $("search") ? $("search").focus() : $("nav-library").click(); }
});
start();
$("theme").value = theme();
$("theme").onchange = (e) => { localStorage.setItem("theme", e.target.value); applyTheme(); };
