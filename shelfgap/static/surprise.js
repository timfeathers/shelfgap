"use strict";
// Surprise me: fills a playlist with movies and episodes you own. It only uses what Plex knows about your titles.
// Each mood is [name, genres it wants, genres it avoids], matched against part of Plex's genre names.
const MOODS = { laugh: ["Make me laugh", ["comedy"], ["horror", "war"]], good: ["Feel good", ["comedy", "family", "romance", "music", "animation"], ["horror", "war", "thriller", "crime", "suspense"]],
  tense: ["Edge of my seat", ["thriller", "suspense", "action", "crime"], ["family", "comedy", "documentary"]], scary: ["Scare me", ["horror"], ["family", "comedy"]],
  far: ["Far away", ["adventure", "fantasy", "science fiction", "sci fi"], ["documentary"]], think: ["Something to think about", ["drama", "history", "biography", "mystery"], ["horror", "action", "comedy"]],
  love: ["Romantic", ["romance"], ["horror", "war"]], real: ["True stories", ["documentary", "biography", "history"], []], kids: ["With the kids", ["family", "animation", "children", "kids"], ["horror", "thriller", "crime", "war", "adult"]] };
const LEANS = { "": "Purely by chance", rated: "Lean to the best rated", fresh: "Lean to what's new here", shelf: "Lean to what's waited longest", old: "Lean to older releases" };
const plainMix = () => ({ what: "movie", moods: [], want: [], avoid: [], decade: "", section: "", floor: 6.5, unwatched: true, by: "hours", hours: 6, count: 10, length: "", lean: "", run: 1, more: [] });
const Q = { mix: plainMix(), found: null, picked: [], recipe: null, recipes: null, busy: false };
let rollRun, mixRows, mixParts;

// --- what fits ---------------------------------------------------------------
function mixPool(type) {
  const m = Q.mix, moods = m.moods.map((k) => MOODS[k]).filter(Boolean), free = !moods.length && !m.want.length;
  const fits = (i) => {
    if (i.type !== type || (m.section && i.section !== +m.section) || (m.decade && Math.floor(i.year / 10) * 10 !== +m.decade) || (m.unwatched && i.watched) || (m.floor > 0 && !(i.rating >= m.floor))) return false;
    if (type === "movie" && (!(i.minutes > 0) || (m.length === "short" && i.minutes > 95) || (m.length === "mid" && i.minutes > 125) || (m.length === "long" && i.minutes < 125))) return false;
    if (Q.found && ((Q.found.keys && !Q.found.keys.has(i.key)) || Q.found.without.has(i.key))) return false;
    if (i.genres.some((g) => m.avoid.includes(g))) return false;
    if (free || i.genres.some((g) => m.want.includes(g))) return true;
    const has = i.genres.map(fold), any = (list) => list.some((g) => has.some((x) => x.includes(g)));
    return moods.some(([, want, avoid]) => any(want) && !any(avoid));
  };
  return S.items.filter(fits);
}
/** Everything in a random order, where a title that the lean favors tends to come sooner. One copy of each title. */
function mixOrder(pool, fresh) {
  const lean = Q.mix.lean, n = pool.length, place = new Map();
  if (lean === "fresh" || lean === "shelf" || lean === "old") {
    const by = lean === "old" ? (a, b) => (a.year || 9999) - (b.year || 9999) : lean === "fresh" ? (a, b) => b.added - a.added : (a, b) => a.added - b.added;
    [...pool].sort(by).forEach((i, at) => place.set(i, at));
  }
  const weight = (i) => (lean === "rated" ? Math.max(0.2, (i.rating || 5) - 5) ** 3 : place.size ? 1 / (0.05 + place.get(i) / n) ** 1.5 : 1), seen = new Set(Q.picked.filter((x) => x.keep || fresh).map((x) => x.id));
  return pool.map((i) => [Math.log(Math.random() || 1e-9) / weight(i), i]).sort((a, b) => b[0] - a[0]).map(([, i]) => i).filter((i) => { const id = titleId(i); return !seen.has(id) && seen.add(id); });
}
const titleId = (i) => `${i.type} ${fold(i.title)} ${i.year}`;
const movieEntry = (i) => ({ id: titleId(i), key: i.key, art: i.key, title: i.title + (i.year ? ` (${i.year})` : ""), minutes: i.minutes, about: [time(i.minutes), i.rating && `★ ${i.rating.toFixed(1)}`, i.genres.slice(0, 3).join(", ")].filter(Boolean).join(" · ") });
const episodeEntry = (i, e) => ({ id: titleId(i), key: e.key, art: i.key, show: i, title: i.title, minutes: e.minutes || i.minutes || 0, about: [code(e), e.title, e.minutes > 0 && time(e.minutes)].filter(Boolean).join(" · ") });
/** Movies until the time or number is used up. Tries a few orders and keeps the one that comes closest. */
function pickMovies(room) {
  const pool = mixPool("movie");
  if (room.count != null) return mixOrder(pool).slice(0, Math.max(0, room.count)).map(movieEntry);
  let best = [], off = Infinity;
  for (let n = 0; n < 8 && off > 5; n++) {
    const out = []; let left = room.minutes;
    for (const i of mixOrder(pool)) { if (left < 20) break; if (i.minutes <= left + 10) { out.push(i); left -= i.minutes; } }
    if (Math.abs(left) < off) { best = out; off = Math.abs(left); }
  }
  return best.map(movieEntry);
}
/** Blocks of episodes: one, a few in a row, or all from one show. */
async function pickEpisodes(room, limit = Infinity) {
  const m = Q.mix, order = mixOrder(mixPool("show"), limit === 1);
  if (!order.length) return [];
  const long = (i) => i.minutes || 40, usual = order.slice(0, 20).reduce((n, i) => n + long(i), 0) / Math.min(20, order.length);
  const need = Math.max(1, Math.ceil(room.count != null ? room.count : room.minutes / usual * 1.3)), one = +m.run === 0;
  // A few spare shows, because some turn out to have nothing left to watch.
  const shows = order.slice(0, one ? 5 : Math.min(40, Math.ceil(need / m.run) + 4)), rounds = one ? 1 : Math.max(1, Math.ceil(need / m.run / Math.max(1, shows.length - 4)));
  const { episodes } = await api("/api/surprise/episodes", "POST", { shows: shows.map((i) => i.key), unwatched: m.unwatched, count: Math.min(200, one ? need : m.run * rounds) });
  const blocks = [], full = shows.filter((i) => episodes[i.key]?.length);
  for (let r = 0; r < rounds; r++) for (const i of one ? full.slice(0, 1) : full) { const part = one ? episodes[i.key] : episodes[i.key].slice(r * m.run, (r + 1) * m.run); if (part.length) blocks.push(part.map((e) => episodeEntry(i, e))); }
  const out = []; let left = room.count ?? room.minutes;
  for (const block of blocks.slice(0, limit)) {
    const fits = []; for (const e of block) { const cost = room.count != null ? 1 : e.minutes; if (cost > left + (room.count != null ? 0 : 10)) break; fits.push(e); left -= cost; }
    if (fits.length) out.push(fits);
    if (left <= 0) break;
  }
  return out;
}
async function roll() {
  const m = Q.mix, run = rollRun = {}, kept = Q.picked.filter((x) => x.keep), used = kept.reduce((n, x) => n + x.minutes, 0);
  const room = m.by === "count" ? { count: Math.max(0, m.count - kept.length) } : { minutes: Math.max(0, m.hours * 60 - used) }, half = (r) => (r.count != null ? { count: Math.ceil(r.count / 2) } : { minutes: r.minutes / 2 });
  Q.busy = true; drawMix();
  await attempt(async () => {
    try {
      const blocks = m.what === "movie" ? [] : await pickEpisodes(m.what === "both" ? half(room) : room);
      if (rollRun !== run) return;
      const taken = blocks.flat(), rest = room.count != null ? { count: room.count - taken.length } : { minutes: room.minutes - taken.reduce((n, x) => n + x.minutes, 0) };
      const all = [...blocks, ...(m.what === "show" ? [] : pickMovies(rest).map((x) => [x]))];
      if (m.what === "both") for (let n = all.length - 1; n > 0; n--) { const k = Math.floor(Math.random() * (n + 1)); [all[n], all[k]] = [all[k], all[n]]; }
      Q.picked = [...kept, ...all.flat()];
    } finally { if (rollRun === run) { Q.busy = false; if (S.view.name === "surprise") drawMix(true); } }
  });
}
async function swapPick(old) {
  await attempt(async () => {
    let next;
    if (old.show) next = (await pickEpisodes({ count: 1 }, 1)).flat().find((x) => !Q.picked.some((y) => y.key === x.key));
    else {
      const have = new Set(Q.picked.map((x) => x.id)), near = mixPool("movie").filter((i) => !have.has(titleId(i))).sort((a, b) => Math.abs(a.minutes - old.minutes) - Math.abs(b.minutes - old.minutes)).slice(0, 40);
      next = near.length && movieEntry(mixOrder(near)[0]);
    }
    if (!next) return toast("There is nothing else that fits.");
    Q.picked = Q.picked.map((x) => (x === old ? next : x)); drawMix();
  });
}

// --- Plex's other filters, shared with the library ---------------------------
const mixFilters = { more: () => Q.mix.more, set: async (more) => { Q.mix.more = more; await findMix(); surprisePage(); roll(); } };
async function findMix() {
  const list = Q.mix.more;
  if (!list.length) { Q.found = null; return; }
  await attempt(async () => {
    const r = await api("/api/filter", "POST", { conditions: list.map((c) => ({ field: c.field, ids: c.values.flatMap((v) => v.ids), not: c.not })) });
    if (Q.mix.more === list) Q.found = { keys: r.keys && new Set(r.keys), without: new Set(r.without) };
  });
}

// --- recipes -----------------------------------------------------------------
const recipeCall = (url, method, data) => attempt(async () => { Q.recipes = (await api(url, method, data)).recipes; });
async function useRecipe(r) {
  Q.recipe = r.id; Q.mix = { ...plainMix(), ...structuredClone(r.mix) }; Q.picked = [];
  await findMix(); surprisePage(); await roll();
}
async function saveRecipe() {
  const name = mixParts.name.value.trim();
  if (!name) return toast("Give it a name first.");
  const same = Q.recipes.find((r) => r.name === name), linked = same?.list ?? (Q.recipes.find((r) => r.id === Q.recipe)?.name === name ? Q.recipes.find((r) => r.id === Q.recipe).list : null);
  await recipeCall("/api/recipes", "POST", { id: same?.id, name, mix: Q.mix, list: linked });
  Q.recipe = Q.recipes.find((r) => r.name === name)?.id ?? null; surprisePage(); toast(`Saved ${name}. Click it to roll it again.`);
}

const WEEKDAYS = [...Array(7).keys()].map((n) => new Date(2024, 0, 1 + n).toLocaleDateString(undefined, { weekday: "long" })); // 1 January 2024 was a Monday
const hourText = (n) => new Date(2024, 0, 1, n).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
const planText = (p) => `every ${p.each === "week" ? WEEKDAYS[p.day] : p.each === "month" ? `month on ${p.day > 30 ? "the last day" : `day ${p.day}`}` : "day"} at ${hourText(p.hour)}`;
const planOf = (l) => l.kind === "playlist" && (Q.recipes || []).find((r) => r.list === l.key && (r.plan || (r.last && !r.last.ok)));
/** One line for the playlist's own page. */
function planLine(l) {
  const r = planOf(l);
  return r && h("p", { className: r.last && !r.last.ok ? "error" : "" }, r.plan ? `Refreshes ${planText(r.plan)} from the recipe ${r.name}.` : "", r.last && !r.last.ok ? ` ${r.last.said}` : "", " ", h("button", { className: "link", onclick: () => planRecipe(r) }, "Change"));
}
/** Choose when a recipe refills its playlist. For something not saved yet, make gives the recipe with its playlist first. */
function planRecipe(r, make) {
  const plan = { each: "", day: 4, hour: 17, ...(r?.plan || {}) }, error = h("p", { className: "error", role: "alert" }), days = h("span", {}), said = h("p", { className: "soft" });
  const pick = (label, options, value, then) => h("select", { "aria-label": label, onchange: (e) => { then(e.target.value); draw(); } }, options.map(([v, t]) => h("option", { value: v, selected: String(v) === String(value) }, t)));
  const go = h("button", { className: "primary" }), time = pick("Time", [...Array(24).keys()].map((n) => [n, hourText(n)]), plan.hour, (v) => { plan.hour = +v; });
  const draw = () => {
    time.hidden = !plan.each; go.textContent = plan.each && !r?.list ? "Make playlist and save" : "Save";
    said.textContent = !plan.each ? "Off. The playlist only changes when you change it." : !r?.list ? "It saves your choices as a recipe and makes the playlist from what you see now." : r.next && r.plan ? `Next on ${new Date(r.next * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}, unless you change the time.` : "";
    days.replaceChildren(...(plan.each === "week" ? [pick("Day", WEEKDAYS.map((t, n) => [n, t]), plan.day, (v) => { plan.day = +v; })] : plan.each === "month" ? [pick("Day", [...Array(31).keys()].map((n) => [n + 1, n === 30 ? "Last day" : `Day ${n + 1}`]), plan.day, (v) => { plan.day = +v; })] : []));
  };
  const each = pick("How often", [["", "Off"], ["day", "Every day"], ["week", "Every week"], ["month", "Every month"]], plan.each, (v) => { plan.each = v; plan.day = v === "week" ? 4 : 1; });
  const save = async () => {
    const on = !!plan.each;
    if (!on && !r?.plan) return closeDialog();
    error.textContent = "";
    try {
      const it = r?.list ? r : await make();
      if (!it) return;
      Q.recipes = (await api(`/api/recipes/${it.id}/plan`, "POST", { plan: on ? { ...plan, zone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC" } : null })).recipes;
      closeDialog(); if (S.view.name === "surprise") drawMix(); else if (S.view.name === "list") await openList(S.open || S.view);
      toast(on ? `${it.name} now refreshes ${planText(plan)}.` : `${it.name} no longer refreshes by itself.`);
    } catch (e) { error.textContent = e.message; }
  };
  dialog(h("form", { onsubmit: (e) => { e.preventDefault(); holding(save); } }, h("h2", {}, "Refresh by itself"),
    h("p", {}, "This is off unless you choose a time here. When it is on, Shelfgap rolls this recipe again at that time and replaces everything in its playlist. The version before is kept in Recently deleted."),
    h("div", { className: "line" }, each, days, time), said, error,
    h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), go)));
  draw();
}

// --- the page ----------------------------------------------------------------
async function surpriseMe() {
  S.view = { name: "surprise" }; S.target = null; document.body.classList.remove("show-side"); drawSide();
  if (!Q.recipes) { $("main").replaceChildren(h("div", { className: "empty soft" }, "Loading…")); await recipeCall("/api/recipes"); if (S.view.name !== "surprise") return; Q.recipes ||= []; }
  surprisePage();
  if (!Q.picked.length) roll();
}
function surprisePage() {
  if (S.view.name !== "surprise") return;
  const m = Q.mix, set = (change) => { Object.assign(m, change); surprisePage(); roll(); };
  const pick = (key, label, options) => h("select", { "aria-label": label, onchange: (e) => set({ [key]: e.target.value }) }, ...options.map(([v, t]) => h("option", { value: v, selected: String(m[key]) === String(v) }, t)));
  const seg = (key, options) => h("div", { className: "tabs" }, options.map(([v, t]) => h("button", { "aria-pressed": String(m[key] === v), onclick: () => set({ [key]: v }) }, t)));
  const slide = (key, label, min, max, step, say) => { const out = h("output", {}, say(m[key])); return h("label", { className: "line" }, h("input", { type: "range", min, max, step, value: m[key], "aria-label": label, oninput: (e) => { m[key] = +e.target.value; out.textContent = say(m[key]); }, onchange: roll }), out); };
  const toggle = (list, x) => (list.includes(x) ? list.filter((y) => y !== x) : [...list, x]);
  const group = (name, ...kids) => h("section", {}, h("h3", {}, name), ...kids);
  const type = (i) => m.what === "both" || i.type === m.what, genres = [...new Set(S.items.filter(type).flatMap((i) => i.genres))].sort(), decades = [...new Set(S.items.filter((i) => i.year && type(i)).map((i) => Math.floor(i.year / 10) * 10))].sort((a, b) => b - a), sections = S.sections.filter((s) => m.what === "both" || s.type === m.what);
  // One click wants a genre, a second leaves it out, a third clears it.
  const cycle = (g) => set(m.want.includes(g) ? { want: toggle(m.want, g), avoid: [...m.avoid, g] } : m.avoid.includes(g) ? { avoid: toggle(m.avoid, g) } : { want: [...m.want, g] });
  const own = m.want.length + m.avoid.length;
  const mine = h("details", { className: "genres", open: !!mixParts?.genresOpen, ontoggle: (e) => { mixParts.genresOpen = e.target.open; } }, h("summary", {}, "Genres", h("span", { className: "soft" }, own ? ` ${[...m.want, ...m.avoid.map((g) => "no " + g)].join(", ")}` : " any")),
    h("p", { className: "soft" }, "Click once to want a genre, again to leave it out."), h("div", { className: "tabs" }, genres.map((g) => h("button", { className: m.avoid.includes(g) ? "avoid" : "", "aria-pressed": String(m.want.includes(g)), "aria-label": m.avoid.includes(g) ? `${g}, left out` : g, onclick: () => cycle(g) }, m.avoid.includes(g) ? `✕ ${g}` : g))));
  const recipe = Q.recipes.find((r) => r.id === Q.recipe), top = mixParts?.panel?.scrollTop || 0, folded = mixParts?.panel ? mixParts.panel.open : matchMedia("(min-width: 761px)").matches;
  const panel = h("details", { className: "mix", open: folded }, h("summary", {}, "What to pick from"),
    group("Pick", seg("what", [["movie", "Movies"], ["show", "TV episodes"], ["both", "Both"]])),
    group("Mood", h("div", { className: "tabs" }, Object.entries(MOODS).map(([k, [t]]) => h("button", { "aria-pressed": String(m.moods.includes(k)), onclick: () => set({ moods: toggle(m.moods, k) }) }, t))), h("p", { className: "soft" }, m.moods.length > 1 ? "Titles that fit any of these moods." : "Choose as many as you like, or none."), mine),
    group("How much", seg("by", [["hours", "By time"], ["count", "By number"]]), m.by === "hours" ? slide("hours", "Total length in hours", 1, 72, 1, (v) => plural(v, "hour")) : slide("count", "Number of titles", 1, 100, 1, (v) => plural(v, "title")),
      m.what !== "show" && pick("length", "Movie length", [["", "Movies of any length"], ["short", "Movies up to 1h 35m"], ["mid", "Movies up to 2h 5m"], ["long", "Movies over 2h 5m"]]),
      m.what !== "movie" && h("select", { "aria-label": "Episodes per show", onchange: (e) => set({ run: +e.target.value }) }, ...[[1, "One episode from each show"], [2, "Two in a row from each show"], [3, "Three in a row from each show"], [5, "Five in a row from each show"], [0, "All from one show"]].map(([v, t]) => h("option", { value: v, selected: m.run === v }, t)))),
    group("Rating", slide("floor", "Lowest rating", 0, 9, 0.5, (v) => (v ? `${v} and up` : "Any rating"))),
    group("Which ones", pick("lean", "How to choose", Object.entries(LEANS)), pick("decade", "Decade", [["", "Any decade"], ...decades.map((x) => [x, `${x}s`])]), sections.length > 1 && pick("section", "Library", [["", "All libraries"], ...sections.map((s) => [s.id, s.title])]),
      h("label", { className: "check" }, h("input", { type: "checkbox", checked: m.unwatched, onchange: (e) => set({ unwatched: e.target.checked }) }), m.what === "movie" ? "Only what I haven't watched" : "Only unwatched, continuing where I left off")),
    group("People, studio, age rating and more", chipList(m.more, mixFilters.set), h("button", { onclick: chooseFilter }, "Add a filter")),
    h("button", { className: "quiet", onclick: () => { Q.mix = plainMix(); Q.found = null; Q.recipe = null; surprisePage(); roll(); } }, "Start over"));
  const name = h("input", { maxLength: 100, "aria-label": "Name", placeholder: "Name", value: mixParts?.typed ? mixParts.name.value : recipe?.name || [m.moods.map((k) => MOODS[k][0]).slice(0, 2).join(" or ") || "Surprise", m.decade && `${m.decade}s`].filter(Boolean).join(", "), oninput: () => { mixParts.typed = true; } });
  const said = h("div", { className: "grow", role: "status" }), act = h("div", { className: "bar picked" });
  mixRows = new Rows((x) => h("div", { className: "row" + (x.keep ? " on" : ""), "data-more": x.key }, poster(x.art), h("div", { className: "what" }, opener(x.key, x.title), h("div", { className: "s", title: x.about }, x.about)),
    h("button", { "aria-pressed": String(!!x.keep), title: "Stays when you roll again", onclick: () => { x.keep = !x.keep; drawMix(); } }, x.keep ? "Kept" : "Keep"), h("button", { onclick: () => swapPick(x) }, "Swap"),
    h("button", { className: "icon", "aria-label": `Remove ${x.title}`, title: "Remove", onclick: () => { Q.picked = Q.picked.filter((y) => y !== x); drawMix(); } }, "✕")), { foot: 78 });
  const none = h("div", { className: "empty", hidden: true }, h("h1", {}, "Nothing fits"), h("p", {}, "Loosen something on the left: another mood, a lower rating, or titles you have already watched."));
  mixParts = { panel, name, said, act, none, typed: false, genresOpen: mine.open };
  $("main").replaceChildren(h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, "Surprise me"), h("p", { className: "soft" }, "Picked by chance from your own library, using the genres, ratings, lengths and watch history that Plex keeps. Nothing is looked up online.")),
    Q.recipes.length > 0 && h("div", { className: "chips" }, Q.recipes.map((r) => h("span", { className: "chip" }, h("button", { title: "Load and roll", "aria-pressed": String(r.id === Q.recipe), onclick: () => useRecipe(r) }, r.plan ? `↻ ${r.name}` : r.name), h("button", { className: "off", "aria-label": `Delete the recipe ${r.name}`, onclick: async () => { if (r.plan && !(await ask(`Delete the recipe ${r.name}?`, "Its playlist stays, but it no longer refreshes by itself.", "Delete", true))) return; await recipeCall(`/api/recipes/${r.id}`, "DELETE"); if (Q.recipe === r.id) Q.recipe = null; surprisePage(); } }, "✕"))))),
  h("div", { className: "surprise" }, panel, h("div", { className: "mixed" }, h("div", { className: "bar tools" }, said, h("button", { className: "primary", onclick: roll }, "Roll again"), viewBar(() => mixRows)), mixRows.el, none, act)));
  panel.scrollTop = top;
  drawMix(true);
}
function drawMix(start) {
  if (S.view.name !== "surprise" || !mixParts?.said.isConnected) return;
  const n = Q.picked.length, m = Q.mix, pool = m.what === "both" ? mixPool("movie").length + mixPool("show").length : mixPool(m.what).length, { said, act, none, name } = mixParts;
  said.replaceChildren(h("strong", {}, Q.busy ? "Rolling…" : `${plural(n, "title")}, ${time(Q.picked.reduce((t, x) => t + x.minutes, 0))}`), h("span", { className: "soft" }, ` from ${plural(pool, m.what === "movie" ? "movie" : m.what === "show" ? "show" : "title")} that fit`));
  mixRows.el.hidden = !n; none.hidden = n > 0 || Q.busy; mixRows.set(Q.picked, start ? 0 : undefined);
  const recipe = Q.recipes.find((r) => r.id === Q.recipe), linked = recipe?.list && S.lists.find((l) => l.kind === "playlist" && l.key === recipe.list), keys = () => Q.picked.map((x) => x.key), off = !n || Q.busy;
  const done = async (key, text) => { await loadLists(); await openList({ kind: "playlist", key }); toast(text); };
  act.replaceChildren(name, h("button", { onclick: saveRecipe }, recipe && recipe.name === name.value.trim() ? "Update recipe" : "Save as recipe"), h("span", { className: "grow" }),
    h("button", { disabled: !recipe?.plan && off, title: "Rolls again every day, week or month", onclick: () => planRecipe(linked ? recipe : null, async () => {
      const title = name.value.trim();
      if (!title) { closeDialog(); toast("Give the playlist a name first."); return null; }
      const r = await api("/api/lists", "POST", { kind: "playlist", title, items: keys(), keep_order: true }, `Creating ${title}…`);
      await loadLists();
      const same = Q.recipes.find((x) => x.name === title);
      Q.recipes = (await api("/api/recipes", "POST", { id: same?.id, name: title, mix: Q.mix, list: r.key })).recipes;
      const made = Q.recipes.find((x) => x.name === title); Q.recipe = made.id; return made;
    }) }, linked && recipe.plan ? `Refresh by itself: ${planText(recipe.plan)}` : "Refresh by itself: off"),
    linked ? h("button", { disabled: off, title: "Replaces everything in that playlist. The old one goes to Recently deleted.", onclick: () => attempt(async () => { await api(`/api/lists/playlist/${linked.key}/refill`, "POST", { items: keys() }, `Refilling ${linked.title}…`); await done(linked.key, `Refilled ${linked.title}. The old version is in Recently deleted.`); }) }, `Refill ${linked.title}`) : "",
    h("button", { className: "primary", disabled: off, onclick: () => attempt(async () => {
      const title = name.value.trim();
      if (!title) return toast("Give the playlist a name first.");
      const r = await api("/api/lists", "POST", { kind: "playlist", title, items: keys(), keep_order: true }, `Creating ${title}…`);
      if (recipe) await recipeCall("/api/recipes", "POST", { ...recipe, list: r.key });
      await done(r.key, `Created ${title}.`);
    }) }, "Make playlist"));
}
