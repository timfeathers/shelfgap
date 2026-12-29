"use strict";
// Where to stream, rent or buy what you don't have, and which new episodes are on their way.
const W = { country: null, services: [], countries: null };
const guessCountry = () => { try { return new Intl.Locale(navigator.language).maximize().region || "US"; } catch { return "US"; } };
const countryName = (code) => { try { return new Intl.DisplayNames(undefined, { type: "region" }).of(code); } catch { return code; } };
const countryPick = (codes, chosen, then) => h("select", { "aria-label": "Country", onchange: (e) => then(e.target.value) }, [...new Set([chosen, ...codes])].map((c) => [c, countryName(c)]).sort((a, b) => a[1].localeCompare(b[1])).map(([c, t]) => h("option", { value: c, selected: c === chosen }, t)));
const creditJustWatch = () => h("p", { className: "soft small-print" }, "Where to watch is data from ", h("a", { href: "https://www.justwatch.com", target: "_blank", rel: "noopener" }, "JustWatch"), ", by way of TMDB.");

/** For the window about one title. places: {country: {stream, free, rent, buy, link}} */
function whereBox(d) {
  const box = h("section", {}), places = d.places || {};
  const draw = (country) => {
    const o = places[country], line = (name, list) => list?.length > 0 && [h("dt", {}, name), h("dd", {}, list.flatMap((s, n) => [n > 0 && ", ", W.services.includes(s) ? h("strong", { title: "One of your services" }, s) : s]))];
    const lines = o ? [line("Stream", o.stream), line("Free", o.free), line("Rent", o.rent), line("Buy", o.buy)].filter(Boolean) : [];
    box.replaceChildren(h("div", { className: "line where-head" }, h("h3", {}, "Where to watch"), countryPick(Object.keys(places), country, (c) => { draw(c); if (!W.country) attempt(async () => { Object.assign(W, await api("/api/where", "POST", { country: c }, false)); }); })),
      lines.length ? h("dl", {}, lines.flat(3)) : h("p", { className: "soft" }, `Not on any service in ${countryName(country)} that JustWatch knows of.`),
      /^https:\/\//.test(o?.link || "") && h("p", {}, h("a", { href: o.link, target: "_blank", rel: "noopener" }, "See the offers on TMDB")) || "", creditJustWatch());
  };
  draw(W.country || d.country || guessCountry());
  return box;
}

// --- on the Wanted page --------------------------------------------------------
const mineOf = (o) => (o ? [...(o.stream || []), ...(o.free || [])].filter((s) => W.services.includes(s)) : []);
function offerText(o) {
  if (!o) return "";
  const mine = mineOf(o), rest = (o.stream || []).filter((s) => !mine.includes(s)), stream = [...mine, ...rest];
  return stream.length ? `Stream on ${names(stream, 2)}` : o.free?.length ? `Free on ${names(o.free, 2)}` : o.rent?.length && o.buy?.length ? "Rent or buy" : o.rent?.length ? "Rent" : o.buy?.length ? "Buy" : "";
}
const OFFERS = { "": ["Anywhere", () => true], mine: ["On my services", (o) => mineOf(o).length > 0], stream: ["Streaming or free", (o) => o?.stream?.length > 0 || o?.free?.length > 0], pay: ["To rent or buy", (o) => o?.rent?.length > 0 || o?.buy?.length > 0],
  none: ["Not offered anywhere", (o) => o && !["stream", "free", "rent", "buy"].some((k) => o[k]?.length)] };
let whereTimer;
/** What the lookup is doing, or an offer to start it. */
function whereState() {
  const box = h("div", { className: "bar", hidden: true }), start = () => whereSettings();
  const draw = (w) => {
    box.hidden = !w.running && !w.error && w.checked > 0;
    if (w.running) box.replaceChildren(h("span", {}, w.total ? `Looking up where to watch: ${w.done.toLocaleString()} of ${plural(w.total, "title")}.` : "Looking up where to watch."), w.total > 0 && h("progress", { max: w.total, value: w.done, "aria-label": "Progress", style: "flex:1;min-width:120px" }) || "");
    else if (w.error) box.replaceChildren(h("span", { className: "error grow" }, w.error), h("button", { onclick: () => startWhere({}) }, "Try again"));
    else if (!w.checked) box.replaceChildren(h("span", { className: "grow" }, "Shelfgap can show which services stream, rent or sell each of these titles. It asks TMDB about every title here, and again once a week."), h("button", { className: "primary", onclick: start }, "Show where to watch"));
    clearTimeout(whereTimer);
    if (w.running) whereTimer = setTimeout(async () => {
      if (!box.isConnected) return;
      let now;
      try { now = await api("/api/where", "GET", undefined, false); } catch { now = w; }
      if (box.isConnected) now.running || $("dialog").open ? draw({ ...now, running: true }) : showGaps(null, true);
    }, 3000);
  };
  draw(G.data.where);
  return box;
}
async function startWhere(data, key) {
  await attempt(async () => {
    const r = await api("/api/where", "POST", { check: true, ...data, ...(key ? { tmdb_key: key } : {}) });
    if (r.need_key) { const box = dialog(keyForm(r.refused, "where titles can be watched", (k) => startWhere(data, k))); box.className = ""; return; }
    Object.assign(W, { country: r.country, services: r.services }); closeDialog();
    if (S.view.name === "wanted") await showGaps(null, true);
  });
}
async function whereSettings(key) {
  await attempt(async () => {
    if (key) { const r = await api("/api/where", "POST", { tmdb_key: key }); if (r.need_key) return void dialog(keyForm(r.refused, "where titles can be watched", whereSettings)); }
    if (!W.countries) { const r = await api("/api/where/countries"); if (r.need_key) return void dialog(keyForm(r.refused, "where titles can be watched", whereSettings)); W.countries = r.countries; }
    let country = W.country || guessCountry();
    const counts = new Map(W.services.map((s) => [s, 0])), picked = new Set(W.services);
    for (const t of G.data.titles || []) if (!t.skip && t.offers) for (const s of new Set([...(t.offers.stream || []), ...(t.offers.free || [])])) counts.set(s, (counts.get(s) || 0) + 1);
    const list = [...counts].sort((a, b) => picked.has(b[0]) - picked.has(a[0]) || b[1] - a[1] || a[0].localeCompare(b[0]));
    dialog(h("form", { onsubmit: (e) => { e.preventDefault(); startWhere({ country, services: [...picked] }); } }, h("h2", {}, "Where to watch"),
      h("label", { className: "field" }, "Your country", countryPick(W.countries, country, (c) => { country = c; })),
      list.length > 0 ? h("fieldset", { className: "choices plain" }, h("legend", {}, "Services you have. They come first, and you can filter by them."), list.map(([s, n]) => h("label", { className: "check kept" }, h("input", { type: "checkbox", checked: picked.has(s), onchange: (e) => { e.target.checked ? picked.add(s) : picked.delete(s); } }), h("span", { className: "grow" }, s), h("span", { className: "soft" }, plural(n, "title")))))
        : h("p", { className: "soft" }, "Once the titles are looked up, you can choose the services you have here."),
      creditJustWatch(), h("div", { className: "buttons" }, h("button", { type: "button", onclick: closeDialog }, "Cancel"), h("button", { className: "primary" }, G.data.where?.checked ? "Save" : "Look them up"))));
  });
}

// --- episodes to come ------------------------------------------------------------
const U = { days: "", q: "", data: null };
const episodeTabs = (here) => h("div", { className: "bar" }, h("div", { className: "tabs" }, h("button", { "aria-pressed": String(here === "missing"), onclick: () => showMissing() }, "Missing episodes"), h("button", { "aria-pressed": String(here === "soon"), onclick: showSoon }, "Coming up")));
const localDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
async function showSoon() {
  const view = { name: "missing", tab: "soon" };
  clearTimeout(missingTimer); S.view = view; S.target = null; document.body.classList.remove("show-side"); drawSide();
  $("main").replaceChildren(episodeTabs("soon"), h("div", { className: "empty soft" }, "Loading…"));
  await attempt(async () => {
    const d = await api("/api/upcoming");
    if (S.view !== view) return;
    // Episodes of one show on one day belong together, such as a whole season at once.
    const by = new Map();
    for (const e of d.episodes) {
      e.on = e.stamp ? localDay(new Date(e.stamp)) : e.aired;
      const id = `${e.key} ${e.on}`;
      by.has(id) ? by.get(id).list.push(e) : by.set(id, { key: e.key, show: e.show, on: e.on, list: [e] });
    }
    U.data = { ...d, days: [...by.values()].sort((a, b) => a.on.localeCompare(b.on)) }; drawSoon();
  });
}
function drawSoon() {
  const d = U.data, today = new Date(localDay(new Date()) + "T12:00:00"), away = (on) => Math.round((new Date(on + "T12:00:00") - today) / 864e5);
  const when = (on) => { const n = away(on), t = new Date(on + "T12:00:00"); return n <= 0 ? "Today" : n === 1 ? "Tomorrow" : n < 7 ? t.toLocaleDateString(undefined, { weekday: "long" }) : t.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", ...(n > 300 ? { year: "numeric" } : {}) }); };
  const rows = new Rows((x) => {
    const about = x.list.length === 1 ? `${code(x.list[0])} · ${x.list[0].title}` : `${ranges(x.list)} · ${plural(x.list.length, "episode")}`, n = away(x.on);
    return h("div", { className: "row", "data-more": x.key }, h("span", { className: "num day" + (n <= 1 ? " near" : "") }, when(x.on)), poster(x.key), h("div", { className: "what" }, opener(x.key, x.show), h("div", { className: "s", title: about }, asCards() ? `${when(x.on)} · ${about}` : about)),
      h("span", { className: "num" }, n > 1 ? `in ${plural(n, "day")}` : ""));
  }, { foot: 0 });
  const count = h("span", { className: "soft" }), none = h("div", { className: "empty", hidden: true }, h("h1", {}, "Nothing coming up"), h("p", {}, d.checked ? "None of your shows has a new episode with a date in this time." : "Shelfgap needs the episode guide for this. Open Missing episodes and choose Check now."));
  const redraw = () => {
    const q = fold(U.q), data = d.days.filter((x) => (!U.days || away(x.on) <= +U.days) && fold(x.show).includes(q));
    count.textContent = data.length ? `${plural(data.reduce((n, x) => n + x.list.length, 0), "episode")} of ${plural(new Set(data.map((x) => x.key)).size, "show")}` : "";
    none.hidden = data.length > 0; rows.el.hidden = !data.length; rows.set(data, 0);
  };
  $("main").replaceChildren(episodeTabs("soon"), h("div", { className: "bar" }, h("div", { className: "info" }, h("h1", {}, "Coming up"), h("p", { className: "soft" }, "New episodes of shows you own, except the ones you ignore. Guide by ", h("a", { href: "https://www.tvmaze.com", target: "_blank", rel: "noopener" }, "TVmaze"), d.running ? ". It is being updated right now." : "."))),
    h("div", { className: "bar" }, count, h("select", { "aria-label": "Time", onchange: (e) => { U.days = e.target.value; redraw(); } }, [["", "Everything with a date"], ["7", "The next 7 days"], ["31", "The next month"]].map(([v, t]) => h("option", { value: v, selected: U.days === v }, t))),
      h("input", { type: "search", value: U.q, placeholder: "Find a show", "aria-label": "Find a show", oninput: (e) => { U.q = e.target.value; redraw(); } }), viewBar(() => rows)), rows.el, none);
  redraw();
}
