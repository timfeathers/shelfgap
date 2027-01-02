"use strict";
// Playlists and collections are in Plex, or you took them out and Shelfgap keeps them: then their key is below 0.
const away = (l) => l.key < 0;
const everyList = () => [...S.lists, ...S.resting];
const awayOf = (c) => c.lists.map((x) => S.resting.find((y) => same(x, y))).filter(Boolean);
/** A list went in or out of Plex and has another key now. Everything here follows, without asking the server for all of it. */
function swapList(old, now) {
  const was = listId(old), id = listId(now), order = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  S.lists = S.lists.filter((l) => !same(l, old)); S.resting = S.resting.filter((l) => !same(l, old));
  const to = away(now) ? S.resting : S.lists; to.push(now); to.sort((a, b) => order.compare(a.title, b.title));
  if (was in MV.placed) { MV.placed[id] = MV.placed[was]; delete MV.placed[was]; }
  for (const x of [...S.charts.flatMap((c) => c.lists), ...S.saved]) if (same(x, old)) x.key = now.key;
  for (const r of Q.recipes || []) if (old.kind === "playlist" && r.list === old.key) r.list = now.key;
  for (const some of [F.picked, picks]) if (some.delete(was)) some.add(id);
  withMoves();
}
/** Puts lists in Plex, or takes them out, one after another. */
async function setInPlex(lists, on, undone) {
  lists = lists.filter((l) => !l.smart && away(l) === on);
  const done = [], failed = []; let missing = 0, plain = 0;
  await MV.queue;
  for (const [n, l] of lists.entries()) {
    const at = lists.length > 1 ? `${(n + 1).toLocaleString()} of ${lists.length.toLocaleString()}` : l.title;
    try {
      const r = on ? await api(`/api/resting/${-l.key}/back`, "POST", {}, `Putting ${at} in Plex…`) : await api(`${path(l)}/rest`, "POST", {}, `Taking ${at} out of Plex…`);
      const here = same(l, S.view); swapList(l, r.list); done.push(r.list); missing += r.missing || 0; plain += r.whole === false;
      if (here) Object.assign(S.view, { key: r.list.key });
      if (lists.length < 20 || n % 10 === 9) drawSide();
    } catch (e) { failed.push(e.message); if (failed.length > 2 && !done.length) break; }
  }
  F.picked.clear(); picks.clear(); drawSide();
  const v = S.view;
  if (v.name === "folder") showFolder(F.folder, folderRows.at);
  else if (v.name === "import" && v.tab === "sources") v.one ? openKept(v.one) : showKept(keptRows.at);
  else if (v.name === "list" && done.some((l) => same(l, v))) openList(v, true);
  const what = done.length === 1 ? done[0].title : plural(done.length, "list");
  const text = [done.length > 0 && (undone ? `${what} ${done.length === 1 ? "is" : "are"} back ${on ? "in" : "out of"} Plex.` : on ? `Put ${what} in Plex.` : `Took ${what} out of Plex. ${done.length === 1 ? "It stays" : "They stay"} here in Shelfgap.`),
    missing > 0 && `${plural(missing, "title is", "titles are")} no longer in your library.`, plain > 0 && "Plex didn't take the poster or order back.", failed.length > 0 && (failed.length === 1 ? failed[0] : `${plural(failed.length, "list")} didn't work: ${failed[0]}`)].filter(Boolean).join(" ");
  if (!text) return;
  done.length && !undone ? toast(text, "Undo", () => setInPlex(done, !on, true)) : toast(text);
}
/** Whether a list is in Plex, in a word. */
const plexMark = (l) => h("span", { className: "where" + (away(l) ? " away" : "") }, away(l) ? "Not in Plex" : "✓ In Plex");
const plexButton = (l) => !l.smart && (away(l) ? h("button", { className: "primary", onclick: () => attempt(() => setInPlex([l], true)) }, "Put in Plex")
  : h("button", { title: "Shelfgap keeps the list, so you can put it back later", onclick: () => attempt(() => setInPlex([l], false)) }, "Take out of Plex"));
