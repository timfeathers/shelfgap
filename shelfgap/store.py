"""Local SQLite store: settings, a searchable copy of the library, and deleted lists."""
import json
import os
import sqlite3
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS items (
    key INTEGER PRIMARY KEY, type TEXT, title TEXT, sort_title TEXT, year INTEGER,
    section INTEGER, minutes INTEGER, rating REAL, added INTEGER, genres TEXT,
    watched INTEGER, episodes INTEGER, resolution TEXT, imdb TEXT, tmdb TEXT, tvdb TEXT, original TEXT, trouble TEXT
);
CREATE INDEX IF NOT EXISTS items_imdb ON items(imdb);
CREATE INDEX IF NOT EXISTS items_tmdb ON items(tmdb);
CREATE TABLE IF NOT EXISTS sections (id INTEGER PRIMARY KEY, title TEXT, type TEXT);
CREATE TABLE IF NOT EXISTS trash (id INTEGER PRIMARY KEY AUTOINCREMENT, deleted INTEGER, data TEXT);
CREATE TABLE IF NOT EXISTS owned (show INTEGER, season INTEGER, number INTEGER, title TEXT, aired TEXT);
CREATE TABLE IF NOT EXISTS episodes (key INTEGER PRIMARY KEY, show INTEGER, section INTEGER, season INTEGER, number INTEGER, title TEXT, aired TEXT);
CREATE TABLE IF NOT EXISTS named (key INTEGER PRIMARY KEY, section INTEGER, old TEXT, new TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS guides (key INTEGER PRIMARY KEY, tvmaze INTEGER, status TEXT, url TEXT,
    updated INTEGER, checked INTEGER, episodes TEXT);
CREATE TABLE IF NOT EXISTS saved (kind TEXT, key INTEGER, name TEXT, section INTEGER, data TEXT,
    PRIMARY KEY (kind, key));
CREATE TABLE IF NOT EXISTS files (type TEXT, item INTEGER, section INTEGER, path TEXT, size INTEGER, added INTEGER,
    entry INTEGER, version INTEGER, resolution TEXT);
CREATE TABLE IF NOT EXISTS drive_log (day TEXT, path TEXT, at INTEGER, used INTEGER, total INTEGER,
    temperature INTEGER, bad INTEGER, wear INTEGER, PRIMARY KEY (path, day));
CREATE TABLE IF NOT EXISTS covers (title TEXT PRIMARY KEY, path TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS movie_series (movie TEXT PRIMARY KEY, tmdb INTEGER, series INTEGER, at INTEGER);
CREATE TABLE IF NOT EXISTS series (id INTEGER PRIMARY KEY, name TEXT, poster TEXT, parts TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS followed (id INTEGER PRIMARY KEY, name TEXT, films TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS unwanted (mark TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS sources (kind TEXT, key INTEGER, tmdb INTEGER, at INTEGER, news TEXT, PRIMARY KEY (kind, key));
CREATE TABLE IF NOT EXISTS charts (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, link TEXT, at INTEGER, ranked INTEGER, tmdb INTEGER, data TEXT, folder TEXT DEFAULT '', person TEXT);
CREATE TABLE IF NOT EXISTS placed (kind TEXT, key INTEGER, folder TEXT, PRIMARY KEY (kind, key));
CREATE TABLE IF NOT EXISTS chart_use (kind TEXT, key INTEGER, chart INTEGER, PRIMARY KEY (kind, key, chart));
CREATE TABLE IF NOT EXISTS resting (id INTEGER PRIMARY KEY AUTOINCREMENT, info TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS offers (mark TEXT, country TEXT, at INTEGER, data TEXT, PRIMARY KEY (mark, country));
CREATE TABLE IF NOT EXISTS renames (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, state TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS fine (key INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS ignored (key INTEGER PRIMARY KEY);
"""
COLUMNS = ("key", "type", "title", "sort_title", "year", "section", "minutes", "rating", "added",
           "genres", "watched", "episodes", "resolution", "imdb", "tmdb", "tvdb", "original", "trouble")


class Store:
    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        self.path = os.path.join(folder, "shelfgap.db")
        # The Plex token lives in this file, so only the app's user may read it.
        os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))
        os.chmod(self.path, 0o600)
        with self.db() as db:
            columns = [r["name"] for r in db.execute("PRAGMA table_info(files)")]
            if columns and "version" not in columns:
                db.execute("DROP TABLE files")  # only a copy of what Plex says, so read it again
                db.execute("DELETE FROM settings WHERE key IN ('files_read','episode_files_read')")
            fresh = not db.execute("SELECT 1 FROM sqlite_master WHERE name='charts'").fetchone()
            if columns and not db.execute("SELECT 1 FROM sqlite_master WHERE name='episodes'").fetchone():
                db.execute("DELETE FROM settings WHERE key='synced'")  # read the library again, for the names of the episodes
            db.executescript(SCHEMA)
            if "folder" not in [r["name"] for r in db.execute("PRAGMA table_info(charts)")]:
                db.execute("ALTER TABLE charts ADD COLUMN folder TEXT DEFAULT ''")
            if "person" not in [r["name"] for r in db.execute("PRAGMA table_info(charts)")]:
                db.execute("ALTER TABLE charts ADD COLUMN person TEXT")  # "director 240": a filmography, with TMDB's number
            if fresh:  # lists imported before sources were kept apart become one source each, without an order
                for r in db.execute("SELECT kind,key,name,data FROM saved ORDER BY name COLLATE NOCASE").fetchall():
                    rows = [{**{f: x.get(f) for f in ("title", "year", "imdb", "tmdb", "kind", "original")}, "key": x.get("got"), "no": x.get("no") or [], "rank": None}
                            for x in json.loads(r["data"]) if not x.get("left")]
                    n = db.execute("INSERT INTO charts (name,link,at,ranked,tmdb,data) VALUES (?,'',0,0,NULL,?)", (r["name"], json.dumps(rows))).lastrowid
                    db.execute("INSERT INTO chart_use VALUES (?,?,?)", (r["kind"], r["key"], n))
            columns = [r["name"] for r in db.execute("PRAGMA table_info(items)")]
            for name in ("original", "trouble"):
                if name in columns:
                    continue
                db.execute(f"ALTER TABLE items ADD COLUMN {name} TEXT")
                db.execute("DELETE FROM settings WHERE key='synced'")  # read the library again

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def get(self, key, default=None):
        with self.db() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set(self, key, value):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, str(value)))

    def replace_library(self, sections, items):
        """Swap in a new copy of the library in one step, so readers never see half of it."""
        with self.db() as db:
            db.execute("DELETE FROM sections")
            db.execute("DELETE FROM items")
            db.executemany("INSERT INTO sections VALUES (:id,:title,:type)", sections)
            marks = ",".join(":" + c for c in COLUMNS)
            db.executemany(f"INSERT INTO items ({','.join(COLUMNS)}) VALUES ({marks})", [{"trouble": None, **i} for i in items])
            db.execute("INSERT OR REPLACE INTO settings VALUES ('synced',?)", (str(int(time.time())),))

    def library(self):
        with self.db() as db:
            sections = [dict(r) for r in db.execute("SELECT * FROM sections ORDER BY id")]
            items = [dict(r) for r in db.execute(
                "SELECT key,type,title,sort_title,year,section,minutes,rating,added,genres,"
                "watched,episodes,resolution FROM items")]
        for item in items:
            item["genres"] = json.loads(item["genres"])
        return {"sections": sections, "items": items}

    def episode_counts(self):
        with self.db() as db:
            return {r["key"]: r["episodes"] or 0 for r in db.execute("SELECT key,episodes FROM items WHERE type='show'")}

    def for_matching(self):
        with self.db() as db:
            return [dict(r) for r in db.execute(
                "SELECT key,type,title,original,year,section,imdb,tmdb,rating,trouble FROM items ORDER BY section,key")]

    def count(self):
        with self.db() as db:
            return db.execute("SELECT COUNT(*) FROM items").fetchone()[0]

    # --- imported lists ---

    def _saved(self, row):
        return {"kind": row["kind"], "key": row["key"], "name": row["name"], "section": row["section"],
                "rows": json.loads(row["data"])}

    def saved_all(self):
        with self.db() as db:
            return [self._saved(r) for r in db.execute("SELECT * FROM saved ORDER BY name COLLATE NOCASE")]

    def saved_get(self, kind, key):
        with self.db() as db:
            row = db.execute("SELECT * FROM saved WHERE kind=? AND key=?", (kind, key)).fetchone()
        return self._saved(row) if row else None

    def saved_put(self, kind, key, name, section, rows):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO saved VALUES (?,?,?,?,?)", (kind, key, name, section, json.dumps(rows)))

    def saved_drop(self, kind, key):
        with self.db() as db:
            db.execute("DELETE FROM saved WHERE kind=? AND key=?", (kind, key))
            db.execute("DELETE FROM sources WHERE kind=? AND key=?", (kind, key))
            db.execute("DELETE FROM chart_use WHERE kind=? AND key=?", (kind, key))
            db.execute("DELETE FROM placed WHERE kind=? AND key=?", (kind, key))

    # --- the lists that were imported, as they were published ---

    def charts(self, rows=False):
        with self.db() as db:
            uses = {}
            for u in db.execute("SELECT * FROM chart_use"):
                uses.setdefault(u["chart"], []).append({"kind": u["kind"], "key": u["key"]})
            out = []
            for r in db.execute("SELECT * FROM charts ORDER BY name COLLATE NOCASE, id"):
                data = json.loads(r["data"])
                out.append({"id": r["id"], "name": r["name"], "link": r["link"], "at": r["at"], "ranked": bool(r["ranked"]), "tmdb": r["tmdb"], "folder": r["folder"] or "", "person": r["person"],
                            "count": len(data), "lists": uses.get(r["id"], []), **({"rows": data} if rows else {})})
            return out

    def chart_put(self, number, name, link, at, ranked, tmdb, rows, folder=""):
        with self.db() as db:
            if number:
                db.execute("UPDATE charts SET name=?,link=?,at=?,ranked=?,tmdb=?,data=?,folder=? WHERE id=?", (name, link, at, int(ranked), tmdb, json.dumps(rows), folder, number))
                return number
            return db.execute("INSERT INTO charts (name,link,at,ranked,tmdb,data,folder) VALUES (?,?,?,?,?,?,?)", (name, link, at, int(ranked), tmdb, json.dumps(rows), folder)).lastrowid

    def chart_edit(self, number, **fields):
        with self.db() as db:
            for f in ("name", "link", "ranked", "folder", "data", "at", "person"):
                if f in fields:
                    db.execute(f"UPDATE charts SET {f}=? WHERE id=?", (fields[f], number))

    def chart_use(self, number, kind, key, on=True):
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO chart_use VALUES (?,?,?)" if on else "DELETE FROM chart_use WHERE kind=? AND key=? AND chart=?", (kind, key, number))

    def charts_move(self, numbers, folder):
        with self.db() as db:
            db.executemany("UPDATE charts SET folder=? WHERE id=?", [(folder, n) for n in numbers])

    def chart_folders(self):
        with self.db() as db:
            return {r[0] for r in db.execute("SELECT DISTINCT folder FROM charts WHERE folder<>''")}

    def placed(self):
        """The folders you chose for playlists and collections: {(kind, key): folder}, where "" is no folder."""
        with self.db() as db:
            return {(r["kind"], r["key"]): r["folder"] for r in db.execute("SELECT * FROM placed")}

    def place(self, kind, key, folder):
        """Put a list in a folder. None makes it follow the kept list it was made from."""
        with self.db() as db:
            if folder is None:
                db.execute("DELETE FROM placed WHERE kind=? AND key=?", (kind, key))
            else:
                db.execute("INSERT OR REPLACE INTO placed VALUES (?,?,?)", (kind, key, folder))

    def charts_drop(self, numbers):
        with self.db() as db:
            db.executemany("DELETE FROM charts WHERE id=?", [(n,) for n in numbers])
            db.executemany("DELETE FROM chart_use WHERE chart=?", [(n,) for n in numbers])

    def sources(self):
        """The TMDB lists that saved lists follow: {(kind, key): {tmdb, at, news}}"""
        with self.db() as db:
            return {(r["kind"], r["key"]): {"tmdb": r["tmdb"], "at": r["at"], "news": json.loads(r["news"])} for r in db.execute("SELECT * FROM sources")}

    def set_source(self, kind, key, tmdb, at, news):
        with self.db() as db:
            db.execute("DELETE FROM sources WHERE kind=? AND key=?", (kind, key))
            if tmdb:
                db.execute("INSERT INTO sources VALUES (?,?,?,?,?)", (kind, key, tmdb, at, json.dumps(news)))

    # --- drives ---

    def replace_files(self, kind, rows):
        with self.db() as db:
            db.execute("DELETE FROM files WHERE type=?", (kind,))
            db.executemany(f"INSERT INTO files VALUES ('{'show' if kind == 'show' else 'movie'}',"
                           ":item,:section,:path,:size,:added,:entry,:version,:resolution)", rows)

    def replace_episodes(self, files):
        """files has a row for each file, with what Plex calls the episode in it."""
        with self.db() as db:
            db.execute("DELETE FROM episodes")
            db.executemany("INSERT OR IGNORE INTO episodes VALUES (:entry,:item,:section,:season,:number,:title,:aired)", files)

    def episodes(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM episodes")]

    def name_episode(self, key, section, old, new, now):
        """Remember a name that was filled in, or with new None that the old one is back."""
        with self.db() as db:
            e = db.execute("SELECT * FROM episodes WHERE key=?", (key,)).fetchone()
            if new is None:
                db.execute("DELETE FROM named WHERE key=?", (key,))
            else:
                db.execute("INSERT OR REPLACE INTO named VALUES (?,?,COALESCE((SELECT old FROM named WHERE key=?),?),?,?)", (key, section, key, old, new, now))
            db.execute("UPDATE episodes SET title=? WHERE key=?", (old if new is None else new, key))
            if e:
                db.execute("UPDATE owned SET title=? WHERE show=? AND season=? AND number=?", (old if new is None else new, e["show"], e["season"], e["number"]))

    def forget_name(self, key):
        with self.db() as db:
            db.execute("DELETE FROM named WHERE key=?", (key,))

    def named(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM named ORDER BY at DESC, key")]

    def files(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT item,section,path,size,added,entry,version,resolution FROM files")]

    def log_drive(self, day, path, at, used, total, temperature, bad, wear):
        """One row per drive and day: the latest numbers, and the day's highest temperature."""
        with self.db() as db:
            db.execute("""INSERT INTO drive_log VALUES (?,?,?,?,?,?,?,?) ON CONFLICT (path, day) DO UPDATE SET
                at=excluded.at, used=excluded.used, total=excluded.total,
                temperature=MAX(COALESCE(temperature, excluded.temperature), COALESCE(excluded.temperature, temperature)),
                bad=COALESCE(excluded.bad, bad), wear=COALESCE(excluded.wear, wear)""",
                       (day, path, at, used, total, temperature, bad, wear))

    def drive_log(self, path):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM drive_log WHERE path=? ORDER BY day", (path,))]

    # --- episodes ---

    def shows(self):
        with self.db() as db:
            return [dict(r) for r in db.execute(
                "SELECT key,title,year,imdb,tvdb FROM items WHERE type='show' ORDER BY sort_title")]

    def replace_owned(self, rows):
        with self.db() as db:
            db.execute("DELETE FROM owned")
            db.executemany("INSERT INTO owned VALUES (?,?,?,?,?)", rows)

    def owned(self):
        out = {}
        with self.db() as db:
            for r in db.execute("SELECT * FROM owned"):
                out.setdefault(r["show"], []).append((r["season"], r["number"], r["title"], r["aired"]))
        return out

    def guides(self, episodes=False):
        columns = "*" if episodes else "key,tvmaze,updated,checked"
        with self.db() as db:
            return {r["key"]: dict(r) for r in db.execute(f"SELECT {columns} FROM guides")}

    def save_guide(self, key, guide, now):
        g = guide or {"id": None, "status": "", "url": "", "updated": 0, "episodes": []}
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO guides VALUES (?,?,?,?,?,?,?)", (
                key, g["id"], g["status"], g["url"], g["updated"], now, json.dumps(g["episodes"])))

    def covers(self, titles, since, since_none):
        with self.db() as db:
            return {r["title"]: r["path"] for r in db.execute(
                f"SELECT * FROM covers WHERE title IN ({','.join('?' * len(titles))}) AND at > CASE path WHEN '' THEN ? ELSE ? END",
                [*titles, since_none, since])}

    def save_cover(self, title, path, now):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO covers VALUES (?,?,?)", (title, path, now))

    # --- what is missing ---

    def movie_series(self):
        with self.db() as db:
            return {r["movie"]: dict(r) for r in db.execute("SELECT * FROM movie_series")}

    def save_movie_series(self, movie, tmdb, series, now):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO movie_series VALUES (?,?,?,?)", (movie, tmdb, series, now))

    def series(self):
        with self.db() as db:
            return {r["id"]: {**dict(r), "parts": json.loads(r["parts"])} for r in db.execute("SELECT * FROM series ORDER BY name COLLATE NOCASE")}

    def save_series(self, number, name, poster, parts, now):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO series VALUES (?,?,?,?,?)", (number, name, poster, json.dumps(parts), now))

    def followed(self):
        with self.db() as db:
            return [{**dict(r), "films": json.loads(r["films"])} for r in db.execute("SELECT * FROM followed ORDER BY name COLLATE NOCASE")]

    def follow(self, number, name, films, now):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO followed VALUES (?,?,?,?)", (number, name, json.dumps(films), now))

    def unfollow(self, number):
        with self.db() as db:
            db.execute("DELETE FROM followed WHERE id=?", (number,))

    def unwanted(self):
        with self.db() as db:
            return {r[0] for r in db.execute("SELECT mark FROM unwanted")}

    def set_unwanted(self, marks, on):
        with self.db() as db:
            db.executemany("INSERT OR IGNORE INTO unwanted VALUES (?)" if on else "DELETE FROM unwanted WHERE mark=?", [(m,) for m in marks])

    def offers(self, country):
        """{title: {at, data}}, where data says who streams, rents or sells it in that country."""
        with self.db() as db:
            return {r["mark"]: {"at": r["at"], "data": json.loads(r["data"])} for r in db.execute("SELECT * FROM offers WHERE country=?", (country,))}

    def save_offers(self, mark, country, data, now):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO offers VALUES (?,?,?,?)", (mark, country, now, json.dumps(data)))

    def drop_offers(self, before):
        with self.db() as db:
            db.execute("DELETE FROM offers WHERE at<?", (before,))

    # --- files that got another name ---

    def rename_add(self, at, data):
        with self.db() as db:
            return db.execute("INSERT INTO renames (at,state,data) VALUES (?,'running',?)", (at, json.dumps(data))).lastrowid

    def rename_put(self, number, state, data):
        with self.db() as db:
            db.execute("UPDATE renames SET state=?, data=? WHERE id=?", (state, json.dumps(data), number))

    def renames(self):
        with self.db() as db:
            return [{**dict(r), "data": json.loads(r["data"])} for r in db.execute("SELECT * FROM renames ORDER BY id DESC")]

    def moved(self, files, items, entries):
        """Follow a rename. files is [(old path, new path)], items and entries are {old key: new key} in Plex."""
        with self.db() as db:
            db.executemany("UPDATE files SET path=? WHERE path=?", [(new, old) for old, new in files])
            changed = [(new, old) for old, new in entries.items() if new != old]
            db.executemany("UPDATE files SET entry=? WHERE entry=?", changed)
            for table in ("episodes", "named"):
                db.executemany(f"UPDATE OR REPLACE {table} SET key=? WHERE key=?", changed)
            changed = [(new, old) for old, new in items.items() if new != old]
            db.executemany("UPDATE files SET item=? WHERE item=?", changed)
            for table, column in (("items", "key"), ("guides", "key"), ("fine", "key"), ("ignored", "key"), ("owned", "show"), ("episodes", "show")):
                db.executemany(f"UPDATE OR REPLACE {table} SET {column}=? WHERE {column}=?", changed)
            new = {**items, **entries}
            for table, ids, column in (("saved", "kind,key", "got"), ("charts", "id", "key")):
                for r in db.execute(f"SELECT {ids},data FROM {table}").fetchall():
                    rows, hit = json.loads(r["data"]), False
                    for x in rows:
                        if new.get(x.get(column), x.get(column)) != x.get(column):
                            x[column], hit = new[x[column]], True
                    if hit:
                        names = ids.split(",")
                        db.execute(f"UPDATE {table} SET data=? WHERE {' AND '.join(n + '=?' for n in names)}", (json.dumps(rows), *(r[n] for n in names)))
            for r in db.execute("SELECT id,data FROM resting").fetchall():
                data = json.loads(r["data"])
                if any(x["key"] in new for x in data["rows"]):
                    rows = [{**x, "key": new.get(x["key"], x["key"])} for x in data["rows"]]
                    db.execute("UPDATE resting SET data=? WHERE id=?", (json.dumps({**data, "rows": rows}), r["id"]))
        self.set("renamed", time.time())

    def fine(self):
        with self.db() as db:
            return {r[0] for r in db.execute("SELECT key FROM fine")}

    def set_fine(self, key, on):
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO fine VALUES (?)" if on else "DELETE FROM fine WHERE key=?", (key,))

    def ignored(self):
        with self.db() as db:
            return {r[0] for r in db.execute("SELECT key FROM ignored")}

    def set_ignored(self, key, on):
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO ignored VALUES (?)" if on else "DELETE FROM ignored WHERE key=?", (key,))

    # --- playlists and collections you took out of Plex ---
    # Everywhere else their key is their id with a minus, so the folder, kept lists and missing titles stay with them.

    def rest_add(self, info, data):
        with self.db() as db:
            return db.execute("INSERT INTO resting (info,data) VALUES (?,?)", (json.dumps(info), json.dumps(data))).lastrowid

    def rest_all(self):
        with self.db() as db:
            return [{**json.loads(r["info"]), "key": -r["id"]} for r in db.execute("SELECT id,info FROM resting ORDER BY id")]

    def rest_get(self, number):
        """(info, data) of one, or None"""
        with self.db() as db:
            r = db.execute("SELECT * FROM resting WHERE id=?", (number,)).fetchone()
        return ({**json.loads(r["info"]), "key": -r["id"]}, json.loads(r["data"])) if r else None

    def rest_edit(self, number, info):
        with self.db() as db:
            db.execute("UPDATE resting SET info=? WHERE id=?", (json.dumps(info), number))

    def rest_drop(self, number):
        with self.db() as db:
            db.execute("DELETE FROM resting WHERE id=?", (number,))

    def rekey(self, kind, old, new):
        """A list got another key, so everything that belongs to it follows."""
        with self.db() as db:
            for table in ("saved", "sources", "chart_use", "placed"):
                db.execute(f"UPDATE OR REPLACE {table} SET key=? WHERE kind=? AND key=?", (new, kind, old))

    def trash_add(self, data):
        with self.db() as db:
            cur = db.execute("INSERT INTO trash (deleted,data) VALUES (?,?)",
                             (int(time.time()), json.dumps(data)))
            return cur.lastrowid

    def trash_all(self):
        with self.db() as db:
            rows = db.execute("SELECT * FROM trash ORDER BY id DESC LIMIT 2000").fetchall()
        return [{"id": r["id"], "deleted": r["deleted"], **json.loads(r["data"])} for r in rows]

    def trash_get(self, trash_id):
        with self.db() as db:
            row = db.execute("SELECT data FROM trash WHERE id=?", (trash_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def trash_drop_auto(self, recipe):
        """A playlist that refreshes by itself keeps only its latest old version, or it would fill the list of deleted ones."""
        with self.db() as db:
            for r in db.execute("SELECT id,data FROM trash WHERE data LIKE '%\"auto\"%'").fetchall():
                if json.loads(r["data"]).get("auto") == recipe:
                    db.execute("DELETE FROM trash WHERE id=?", (r["id"],))

    def trash_drop(self, trash_id):
        with self.db() as db:
            db.execute("DELETE FROM trash WHERE id=?", (trash_id,))
