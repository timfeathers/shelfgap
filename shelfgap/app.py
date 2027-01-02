"""Shelfgap: a quick way to manage Plex playlists and collections."""
import datetime
import gzip
import json
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import Flask, Response, jsonify, redirect, render_template, request, send_file, session

from . import episodes as eps
from . import drives as disks
from . import __version__
from . import charts, cleanup, fronts, importer, listing, mistakes, moving, naming, offers, people, records, saved, several, surprise, titles, toplist, twins, wanted, webpage
from .auth import Auth
from .filters import Filters
from .plex import PinSignIn, Plex, PlexError, SignInNeeded
from .store import Store

KINDS = ("playlist", "collection")


def create_app(data=None, url=None, token=None, password=None, sync_hours=None):
    app = Flask(__name__)
    app.tvmaze = eps.TVmaze()
    app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # hundreds of pages in one document
    data_dir = data or os.environ.get("DATA_DIR", "/data")
    store = Store(data_dir)
    url = (url or os.environ.get("PLEX_URL") or "http://localhost:32400").rstrip("/")
    env_token = token if token is not None else os.environ.get("PLEX_TOKEN", "")
    auth = Auth(store, password if password is not None else os.environ.get("APP_PASSWORD") or None)
    app.secret_key = auth.secret
    app.config.update(SESSION_COOKIE_NAME="shelfgap", SESSION_COOKIE_SAMESITE="Lax",
                      PERMANENT_SESSION_LIFETIME=datetime.timedelta(days=90))
    hours = float(sync_hours if sync_hours is not None else os.environ.get("SYNC_HOURS", 6))
    client_id = store.get("client_id")
    if not client_id:
        client_id = str(uuid.uuid4())
        store.set("client_id", client_id)
    pin = PinSignIn(client_id)
    state = {"plex": None, "running": False, "read": 0, "error": None}
    connect_lock, sync_lock, write_lock, filters_lock = (threading.Lock() for _ in range(4))
    asked = {"stamp": None, "filters": None}

    def plex():
        with connect_lock:
            if state["plex"] is None:
                state["plex"] = Plex(url, env_token or store.get("token"), client_id)
            return state["plex"]

    mover = moving.Mover(store, plex, app.logger.exception)
    app.mover = mover

    # --- keeping the local copy fresh -------------------------------------

    def sync():
        if not sync_lock.acquire(blocking=False):
            return
        state.update(running=True, read=0, error=None)
        mover.wait()  # what Plex says is half old while files get other names
        try:
            sections, items, files = plex().read_library(lambda n: state.update(read=n))
            store.replace_library(sections, items)
            store.replace_files("movie", files)
            recheck_lists()
            store.set("files_read", int(time.time()))
            if hours > 0:
                start_check()
                if store.get("series_checked"):  # only once someone has asked for it
                    start_series()
                if store.get("offers_checked"):
                    start_offers()
        except PlexError as e:
            state["error"] = str(e)
        except Exception as e:  # keep the background thread alive, and show the reason
            app.logger.exception("Library refresh failed")
            state["error"] = f"Refresh failed: {type(e).__name__}"
        finally:
            state["running"] = False
            sync_lock.release()

    def recheck_lists(only=None):
        """Read followed TMDB lists again, at most once a day unless asked. This changes what is missing, never a list in Plex."""
        now = int(time.time())
        for (kind, key), s in store.sources().items():
            if only != (kind, key) and (only or now - s["at"] < 86400):
                continue
            try:
                entries = importer.tmdb_list(s["tmdb"], store.get("tmdb_key"))[1]
            except (importer.NeedKey, ValueError, PlexError) as e:
                if only:
                    raise ValueError(str(e) or "TMDB didn't accept the saved key.")
                continue
            with write_lock:
                old = store.saved_get(kind, key)
                if not old or not entries:  # an empty answer is more likely a hiccup than an empty list
                    continue
                rows, added, left = saved.follow(old["rows"], entries, s["tmdb"])
                store.saved_put(kind, key, old["name"], old["section"], rows)
                for c in store.charts():
                    if c["tmdb"] == s["tmdb"] and {"kind": kind, "key": key} in c["lists"]:
                        store.chart_put(c["id"], c["name"], c["link"], now, c["ranked"], c["tmdb"], charts.clean([{**e, "got": None} for e in entries]))
                names = lambda rs: [f"{r['title']} ({r['year']})" if r["year"] else r["title"] for r in rs][:200]  # noqa: E731
                store.set_source(kind, key, s["tmdb"], now, ([{"at": now, "added": names(added), "left": names(left)}] if added or left else []) + s["news"][:19])

    # --- missing episodes, which run after each refresh of the library -----

    guide_state = {"running": False, "done": 0, "total": 0, "error": None, "report": None}
    guide_lock = threading.Lock()

    def check_episodes():
        if not guide_lock.acquire(blocking=False):
            return
        guide_state.update(running=True, done=0, total=0, error=None)
        mover.wait()
        try:
            owned, files = plex().read_episodes()
            store.replace_owned(owned)
            store.replace_files("show", files)
            store.replace_episodes(files)
            store.set("episode_files_read", int(time.time()))
            store.set("episode_names_read", int(time.time()))
            guide_state["report"] = None
            if hours > 0 and time.time() - next((r["made"] for r in records.listing(records_dir)), 0) > records.EVERY:
                try:
                    make_record()
                except Exception:  # the episode check doesn't depend on it
                    app.logger.exception("Saving the library record failed")
            eps.refresh(store, app.tvmaze, lambda done, total: guide_state.update(done=done, total=total))
        except (PlexError, eps.GuideError) as e:
            guide_state["error"] = str(e)
        except Exception as e:
            app.logger.exception("Episode check failed")
            guide_state["error"] = f"The check failed: {type(e).__name__}"
        finally:
            guide_state.update(running=False, report=None)
            guide_lock.release()

    # --- the library record, made once a week ------------------------------

    records_dir = os.path.join(data_dir, "records")
    record_lock = threading.Lock()

    def make_record():
        with record_lock:
            p = plex()
            return records.make(store, [{"title": x["title"], "kind": x["kind"], "items": [{**r, "title": f"{r['sub']} · {r['title']}" if r["sub"] else r["title"]} for r in p.rows(x["kind"], x["key"])]} for x in p.lists()], records_dir)

    def start_check():
        if not guide_state["running"]:
            guide_state["running"] = True
            threading.Thread(target=check_episodes, daemon=True).start()

    # --- movies missing from a series, and followed people -----------------

    series_state = {"running": False, "done": 0, "total": 0, "error": None}

    def check_series():
        try:
            wanted.refresh(store, store.get("tmdb_key"), lambda done, total: series_state.update(done=done, total=total))
        except importer.NeedKey:
            series_state["error"] = "TMDB didn't accept the saved key."
        except PlexError as e:
            series_state["error"] = str(e)
        except Exception as e:
            app.logger.exception("Series check failed")
            series_state["error"] = f"The check failed: {type(e).__name__}"
        finally:
            series_state["running"] = False

    def start_series():
        with connect_lock:
            if series_state["running"]:
                return
            series_state.update(running=True, done=0, total=0, error=None)
        threading.Thread(target=check_series, daemon=True).start()

    # --- where to stream, rent or buy what is missing ----------------------

    offers_state = {"running": False, "done": 0, "total": 0, "error": None}

    def check_offers():
        try:
            while True:
                country = store.get("country")
                offers.refresh(store, store.get("tmdb_key"), country, lambda done, total: offers_state.update(done=done, total=total))
                if country == store.get("country"):  # it can change in the meantime
                    break
        except importer.NeedKey:
            offers_state["error"] = "TMDB didn't accept the saved key."
        except PlexError as e:
            offers_state["error"] = str(e)
        except Exception as e:
            app.logger.exception("Checking where to watch failed")
            offers_state["error"] = f"The check failed: {type(e).__name__}"
        finally:
            offers_state["running"] = False

    def start_offers():
        with connect_lock:
            if offers_state["running"] or not store.get("country"):
                return
            offers_state.update(running=True, done=0, total=0, error=None)
        threading.Thread(target=check_offers, daemon=True).start()

    def start_sync():
        if not state["running"]:
            state["running"] = True
            threading.Thread(target=sync, daemon=True).start()

    # --- drives ------------------------------------------------------------

    health_dir = os.environ.get("HEALTH_DIR", "/health")

    def look_at_drives(log=False):
        """Every drive with its hardware and health. Reads a few small files, so it is cheap."""
        try:
            folders = plex().folders()
        except PlexError:
            folders = []
        rows, now = disks.drives(data_dir, folders), int(time.time())
        for r in rows:
            hw = disks.hardware(r.pop("dev"))
            past = [x for x in store.drive_log(r["path"]) if x["bad"] is not None and now - x["at"] < 92 * 86400]
            r["hardware"] = hw
            r["health"] = disks.health(hw, disks.health_file(health_dir, hw.get("disk")), past[0] if past else None)
            if log:
                store.log_drive(time.strftime("%Y-%m-%d"), r["path"], now, r["used"], r["total"],
                                r["health"]["temperature"], r["health"]["bad"], r["health"]["wear"])
        return rows

    def keep_fresh():
        while True:
            try:
                look_at_drives(log=True)
            except Exception:
                app.logger.exception("Looking at the drives failed")
            if time.time() - int(store.get("synced", 0)) > hours * 3600 or not store.get("files_read"):
                sync()
            if store.count():
                warm_filters()  # costs nothing while the answers are still there
            time.sleep(300)

    def keep_time():
        while True:
            time.sleep(60)
            try:
                run_recipes()
            except Exception:
                app.logger.exception("Refreshing playlists failed")

    if hours > 0:
        threading.Thread(target=keep_fresh, daemon=True).start()
        threading.Thread(target=keep_time, daemon=True).start()

    # --- guards and errors ------------------------------------------------

    @app.before_request
    def guard():
        if request.path == "/healthz":
            return None
        if request.endpoint not in ("static", "login_page", "login") and not auth.allowed(session) \
                and not (request.endpoint == "set_password" and auth.state() == "new"):
            if request.path.startswith("/api/") or request.method != "GET":
                return jsonify(error="Enter your Shelfgap password again.", login=True), 401
            return redirect("/login")
        # Other websites can't set this header, so they can't make changes through your browser.
        if request.method not in ("GET", "HEAD"):
            page = request.headers.get("X-Shelfgap")
            if not page:
                return jsonify(error="Missing X-Shelfgap header"), 403
            # A page that was open during an update doesn't understand the answers of the new version.
            if page not in ("1", str(version())):
                return jsonify(error="Shelfgap was updated while this page was open. Reload the page, then try again."), 409
        return None

    @app.errorhandler(PlexError)
    def plex_error(e):
        if isinstance(e, SignInNeeded):
            state["plex"] = None
        return jsonify(error=str(e)), 502

    @app.errorhandler(ValueError)
    def bad_value(e):
        return jsonify(error=str(e)), 400

    @app.errorhandler(500)
    def crashed(e):
        return jsonify(error="Something went wrong in Shelfgap. The container log has the details."), 500

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("Expected JSON")
        return data

    def ints(values):
        if not isinstance(values, list) or not all(type(v) is int for v in values):
            raise ValueError("Expected a list of ids")
        return list(dict.fromkeys(values))

    def title_of(data):
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValueError("Give it a name first.")
        return title

    def check_kind(kind):
        if kind not in KINDS:
            raise ValueError("Unknown kind")

    def known(keys):
        """key -> (type, section) for titles in the local copy."""
        wanted, out = set(keys), {}
        with store.db() as db:
            for r in db.execute("SELECT key,type,section FROM items"):
                if r["key"] in wanted:
                    out[r["key"]] = (r["type"], r["section"])
        return out

    def usable(kind, keys, section=None, subtype=None):
        """Drop what doesn't fit the list, and turn shows into episodes for playlists."""
        info = known(keys)
        if kind == "playlist":
            return plex().expand([(k, info.get(k, ("episode",))[0]) for k in keys]), 0
        fits = [k for k in keys if info.get(k) == (subtype, section)]
        return fits, len(keys) - len(fits)

    # --- pages and status --------------------------------------------------

    def version():
        return int(max(os.path.getmtime(os.path.join(app.static_folder, f)) for f in os.listdir(app.static_folder)))

    @app.get("/")
    def index():
        return Response(render_template("index.html", version=version(), release=__version__), headers={"Cache-Control": "no-cache"})

    @app.get("/login")
    def login_page():
        if auth.allowed(session):
            return redirect("/")
        return render_template("login.html", version=version(), new=auth.state() == "new")

    def remember():
        session.clear()
        session.permanent = True
        session["stamp"] = auth.stamp()

    @app.post("/api/login")
    def login():
        if auth.state() not in ("fixed", "set"):
            raise ValueError("Reload this page.")
        auth.check(str(body().get("password") or ""), request.remote_addr)
        remember()
        return jsonify(ok=True)

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.post("/api/password")
    def set_password():
        """The first password, or a new one. Changing it asks for the current one."""
        data = body()
        with write_lock:
            if auth.state() == "fixed":
                raise ValueError("The password is set by APP_PASSWORD in your settings file. Change it there.")
            if auth.state() == "set":
                auth.check(str(data.get("current") or ""), request.remote_addr)
            auth.choose(str(data.get("password") or ""))
        remember()
        return jsonify(ok=True)

    @app.get("/healthz")
    def healthz():
        return "ok"

    @app.get("/api/status")
    def status():
        error = None
        try:
            name = plex().name
        except PlexError as e:
            name, error = None, str(e)
        return jsonify(server=name, error=error, signed_in=bool(env_token or store.get("token")),
                       syncing=state["running"], read=state["read"], sync_error=state["error"],
                       synced=int(store.get("synced", 0)), count=store.count(), password=auth.state())

    @app.post("/api/sync")
    def sync_now():
        start_sync()
        return jsonify(ok=True)

    def need_setup():
        try:
            plex()
        except PlexError:
            return
        raise ValueError("Shelfgap is already connected to Plex.")

    @app.post("/api/signin")
    def signin():
        need_setup()
        return jsonify(code=pin.start())

    @app.get("/api/signin")
    def signin_check():
        need_setup()
        found = pin.token()
        if not found:
            return jsonify(done=False)
        connected = Plex(url, found, client_id)  # raises if this account doesn't own the server
        store.set("token", found)
        with connect_lock:
            state["plex"] = connected
        start_sync()
        return jsonify(done=True)

    # --- library -----------------------------------------------------------

    @app.get("/api/library")
    def library():
        tag = f'{store.get("synced", "0")}-{store.get("renamed", "0")}'
        if tag in request.if_none_match:
            return Response(status=304, headers={"ETag": f'"{tag}"'})
        raw = gzip.compress(json.dumps(store.library(), separators=(",", ":")).encode(), 5)
        return Response(raw, mimetype="application/json", headers={
            "Content-Encoding": "gzip", "ETag": f'"{tag}"', "Cache-Control": "private, no-cache"})

    @app.get("/api/shows/<int:key>/episodes")
    def episodes(key):
        return jsonify(seasons=plex().seasons(key))

    # --- filters and people --------------------------------------------------

    def warm_filters():
        try:
            filters().warm()
        except PlexError:
            pass  # it is only a head start

    def filters():
        # Answers are kept until the library is read again, or for ten minutes if they can change in between.
        stamp = (id(plex()), store.get("synced"), store.get("renamed"))
        with filters_lock:
            if asked["stamp"] != stamp:
                asked.update(filters=Filters(plex()), stamp=stamp)
            return asked["filters"]

    @app.after_request
    def tell_version(response):
        if request.path.startswith("/api/"):
            response.headers["X-Shelfgap-Version"] = str(version())
        return response

    @app.after_request
    def forget(response):
        if request.method != "GET" and request.path.startswith(("/api/lists", "/api/trash")):
            if asked["filters"]:
                asked["filters"].forget("collection")  # collections are a filter too
        return response

    @app.get("/api/filters")
    def filter_fields():
        return jsonify(fields=filters().fields())

    @app.get("/api/filters/<name>")
    def filter_values(name):
        return jsonify(filters().suggest(name, request.args.get("q", "").strip()[:100]))

    @app.post("/api/filter")
    def filter_titles():
        conditions = body().get("conditions")
        if not isinstance(conditions, list) or len(conditions) > 30 or not all(isinstance(c, dict) for c in conditions):
            raise ValueError("Expected a list of filters")
        wanted, unwanted = filters().find(conditions)
        return jsonify(keys=None if wanted is None else sorted(wanted), without=sorted(unwanted))

    @app.post("/api/person")
    def person():
        data = body()
        known = [(str(k[0]), str(k[1])) for k in data.get("known") or [] if isinstance(k, list) and len(k) == 2]
        return jsonify(roles=filters().person(str(data.get("name") or "")[:200], known))

    @app.post("/api/person/missing")
    def person_missing():
        data = body()
        if data.get("tmdb_key"):
            store.set("tmdb_key", str(data["tmdb_key"]).strip())
        keys, items = set(ints(data.get("keys"))), store.for_matching()
        try:
            found = people.filmography(str(data.get("name") or "")[:200], [i for i in items if i["key"] in keys], items, store.get("tmdb_key"))
            return jsonify(**found, followed=any(p["id"] == found.get("person") for p in store.followed()))
        except importer.NeedKey:
            return jsonify(need_key=True, refused=bool(store.get("tmdb_key")))

    def wanted_ref(data):
        text = lambda name: str(data.get(name) or "")[:300]
        imdb, tmdb, year = importer.IMDB_ID.fullmatch(text("imdb")), text("tmdb"), text("year")
        return importer._entry(text("title"), int(year) if re.fullmatch(r"\d{4}", year) else None, imdb and imdb[0],
                               tmdb if re.fullmatch(r"\d{1,12}", tmdb) else None, text("kind") or None, text("original"))

    @app.post("/api/covers")
    def wanted_covers():
        refs = body().get("titles")
        if not isinstance(refs, list) or len(refs) > 12 or not all(isinstance(r, dict) for r in refs):
            raise ValueError("Expected up to 12 titles")
        try:
            found, stopped = titles.covers([wanted_ref(r) for r in refs], store, store.get("tmdb_key"))
        except importer.NeedKey:
            found, stopped = [None] * len(refs), True
        return jsonify(covers=found, stopped=stopped)

    @app.post("/api/title")
    def wanted_title():
        data = body()
        if data.get("tmdb_key"):
            store.set("tmdb_key", str(data["tmdb_key"]).strip())
        try:
            return jsonify(**titles.look_up(wanted_ref(data), store.for_matching(), store.get("tmdb_key")), country=store.get("country"))
        except importer.NeedKey:
            return jsonify(need_key=True, refused=bool(store.get("tmdb_key")))

    @app.get("/api/details/<int:key>")
    def details(key):
        out = plex().details(key)
        if out["type"] == "movie":
            out["series"] = next(iter(wanted.series(store, of=key)), None)
        if out["type"] == "show" and not guide_state["running"]:
            report = guide_state["report"]
            if report is None:
                report = guide_state["report"] = eps.report(store)
            out["missing"] = next((s for s in report["shows"] if s["key"] == key), None)
        return jsonify(out)

    @app.get("/api/seasons/<int:key>")
    def season(key):
        return jsonify(episodes=plex().season(key))

    @app.get("/thumb/<int:key>")
    def thumb(key):
        shapes = {"large": (400, 600, "thumb"), "wide": (640, 360, "thumb"), "art": (960, 540, "art")}
        r = plex().thumb(key, *shapes.get(request.args.get("size"), (120, 180, "thumb")))
        if not r.ok or not r.headers.get("Content-Type", "").startswith("image/"):
            return Response(status=404, headers={"Cache-Control": "private, max-age=3600"})
        return Response(r.content, mimetype=r.headers["Content-Type"],
                        headers={"Cache-Control": "private, max-age=604800"})

    @app.get("/api/drives")
    def show_drives():
        return jsonify(drives=look_at_drives())

    @app.get("/api/drive")
    def show_drive():
        rows = look_at_drives()
        drive = next((r for r in rows if r["path"] == request.args.get("path")), None)
        if not drive:
            return jsonify(error="That drive isn't connected any more."), 404
        found, log = disks.contents(rows, drive["path"], store.files()), store.drive_log(drive["path"])
        return jsonify({**drive, **found, "pace": disks.pace(log, found), "log": log[-400:],
                        "reading": not store.get("episode_files_read")})

    @app.get("/api/cleanup")
    def show_cleanup():
        return jsonify(**cleanup.report(store.for_matching(), store.files()), reading=not store.get("episode_files_read"))

    @app.get("/api/mistakes")
    def show_mistakes():
        return jsonify(titles=mistakes.report(store.for_matching(), store.files(), store.fine()), reading=not store.get("files_read"), episodes=bool(store.get("episode_files_read")))

    @app.post("/api/mistakes/fine")
    def set_fine():
        data = body()
        if type(data.get("key")) is not int:
            raise ValueError("Expected a title")
        store.set_fine(data["key"], bool(data.get("on")))
        return jsonify(ok=True)

    # --- names of files and episodes ----------------------------------------

    names_state = {"stamp": None, "rows": {}}
    names_lock = threading.Lock()

    def name_report():
        """The report on file names. It is kept until something is read again, because a large library takes a few seconds."""
        with names_lock:
            fine = store.fine()
            stamp = (store.get("files_read"), store.get("episode_files_read"), store.get("guide_checked"), len(store.named()), store.get("renamed"), tuple(sorted(fine)))
            if names_state["stamp"] != stamp:
                roots = [f for _, folders in plex().folders() for f in folders if f]
                guides = {k: {(e[0], e[1]): e[2] for e in json.loads(g["episodes"] or "[]")} for k, g in store.guides(True).items()}
                rows = naming.report(store.for_matching(), store.files(), store.episodes(), roots, fine, guides)
                names_state.update(stamp=stamp, rows={r["key"]: r for r in rows}, roots=roots)
            return names_state

    def steps_for(keys, keep_quality=False, note=False):
        """[{key, title, steps, files, left, error}]: what renaming these would do.

        keep_quality: new names end with [1080p BluRay] if the old ones say so. note: leave a text file with the old names."""
        rows, files, items, out = name_report()["rows"], store.files(), {i["key"]: i for i in store.for_matching()}, []
        library, by = sorted({f["path"] for f in files}), {k: [] for k in keys}
        for f in files:
            if f["item"] in by:
                by[f["item"]].append(f["path"])
        if keep_quality:
            guides = {k: {(e[0], e[1]): e[2] for e in json.loads(g["episodes"] or "[]")} for k, g in store.guides(True).items()}
            rows = {r["key"]: r for r in naming.report([items[k] for k in keys if k in items], files, store.episodes(), names_state["roots"], store.fine(), guides, True)}
        day = datetime.date.today().isoformat() if note else ""
        for k in keys:
            if k not in items or k not in rows:
                continue
            i, r = items[k], rows[k]
            t = {"key": k, "type": i["type"], "section": i["section"], "title": naming.titled(i["title"], i["year"]), "steps": [], "files": [], "left": [], "error": ""}
            mine = {p: None for p in by[k]} | {x["path"]: x["want"] for x in r["rows"]} | {p: p for p in r.get("fine", ())}
            try:
                t.update(moving.plan(r["rows"], mine, library, names_state["roots"], state=r["state"], note=day))
            except moving.Problem as e:
                t["error"] = str(e)
            out.append(t)
        return out

    @app.get("/api/rename")
    def show_renames():
        return jsonify(now=mover.now, batches=[{"id": b["id"], "at": b["at"], "state": b["state"], "titles": [
            {**{k: t[k] for k in ("title", "state", "error")}, "key": t["now"], "files": len(t["files"])} for t in b["data"]["titles"]]} for b in store.renames()[:200]])

    @app.post("/api/rename/plan")
    def plan_renames():
        d = body()
        keys = ints(d.get("keys", []))[:max(moving.MOST.values())]
        return jsonify(titles=[{**{k: t[k] for k in ("key", "title", "error")}, "left": [shorter(p) for p in t["left"]],
                                "files": [[shorter(a), shorter(b)] for a, b in t["files"]]} for t in steps_for(keys, bool(d.get("quality")), bool(d.get("note")))])

    @app.post("/api/rename")
    def rename():
        d = body()
        keys = ints(d.get("keys", []))
        most = moving.MOST["style" if all(name_report()["rows"].get(k, {}).get("state") == "style" for k in keys) else "worth"]
        if not 0 < len(keys) <= most:
            raise ValueError(f"Choose up to {most} titles at a time.")
        if state["running"] or guide_state["running"]:
            raise ValueError("Shelfgap is reading your library. Try again when that is done.")
        if moving.ready(name_report()["roots"])[0] != "on":
            raise ValueError("Renaming is turned off.")
        todo = [t for t in steps_for(keys, bool(d.get("quality")), bool(d.get("note"))) if not t["error"]]
        if not todo:
            raise ValueError("None of these can be renamed.")
        mover.start(mover.rename, todo)
        return jsonify(ok=True)

    @app.post("/api/rename/<int:number>/<what>")
    def settle_renames(number, what):
        if what not in ("undo", "finish"):
            raise ValueError("Unknown request")
        if state["running"] or guide_state["running"]:
            raise ValueError("Shelfgap is reading your library. Try again when that is done.")
        mover.start(mover.undo if what == "undo" else mover.finish, number)
        return jsonify(ok=True)

    def shorter(path):
        """A path without the folder of its library, which is the same for all."""
        root = max((r.rstrip("/\\") for r in names_state["roots"] if path.startswith(r.rstrip("/\\"))), key=len, default="")
        return path[len(root):].lstrip("/\\")

    @app.get("/api/naming")
    def show_naming():
        if not store.get("files_read") or not store.get("episode_names_read"):
            return jsonify(reading=True, titles=[], episodes=[], named=[])
        rows = name_report()["rows"].values()
        renaming = moving.ready(names_state["roots"])[0]
        guides = {k: json.loads(g["episodes"] or "[]") for k, g in store.guides(True).items()}
        return jsonify(reading=False, named=len(store.named()), guide=bool(store.get("guide_checked")), renaming=renaming, most=moving.MOST, renames=len(store.renames()),
                       titles=[{**{k: v for k, v in r.items() if k not in ("rows", "fine")}, "now": shorter(r["rows"][0]["path"]) if r["rows"] else "", "want": shorter(r["rows"][0]["want"]) if r["rows"] else "", "can": len(moving.rows_to_move(r["rows"], r["state"]))} for r in rows],
                       episodes=naming.nameless(store.shows(), store.episodes(), guides))

    @app.get("/api/naming/<int:key>")
    def show_names(key):
        r = name_report()["rows"].get(key)
        return jsonify(rows=[{"now": shorter(x["path"]), "want": shorter(x["want"]), "why": x["why"], "level": x["level"]} for x in r["rows"]] if r else [])

    @app.post("/api/naming/episodes")
    def name_episodes():
        """Gives episodes in Plex the names from the episode guide. Only for the ones that were asked for, and only while they have none."""
        wanted = set(ints(body().get("keys", [])))
        guides = {k: json.loads(g["episodes"] or "[]") for k, g in store.guides(True).items()}
        info, done = {e["key"]: e for e in store.episodes()}, 0
        with write_lock:
            for s in naming.nameless(store.shows(), list(info.values()), guides):
                mine = [e for e in s["episodes"] if e["key"] in wanted]
                now = {e["key"]: e["title"] for x in plex().seasons(s["show"]) for e in x["episodes"]} if mine else {}
                for e in mine:
                    if naming.plain(now.get(e["key"], "x")):  # it can have a name by now
                        plex().name_episode(info[e["key"]]["section"], e["key"], e["new"])
                        store.name_episode(e["key"], info[e["key"]]["section"], e["old"], e["new"], int(time.time()))
                        done += 1
        return jsonify(done=done)

    @app.post("/api/naming/undo")
    def unname_episodes():
        """Puts back what Plex called them, and lets Plex change the name again."""
        done, info, now = 0, {e["key"]: e["show"] for e in store.episodes()}, {}
        with write_lock:
            for e in store.named():
                show = info.get(e["key"])
                if show and show not in now:
                    now[show] = {x["key"]: x["title"] for s in plex().seasons(show) for x in s["episodes"]}
                if show and now[show].get(e["key"]) == e["new"]:  # not one that was changed or deleted since
                    plex().name_episode(e["section"], e["key"], e["old"], lock=False)
                    done += 1
                    store.name_episode(e["key"], e["section"], e["old"], None, 0)
                else:
                    store.forget_name(e["key"])
        return jsonify(done=done)

    @app.get("/api/records")
    def show_records():
        return jsonify(records=records.listing(records_dir), reading=not store.get("episode_files_read"))

    @app.post("/api/records")
    def record_now():
        if not store.get("episode_files_read"):
            raise ValueError("Shelfgap is still reading your files from Plex. Try again in a few minutes.")
        return jsonify(name=make_record())

    def record(name):
        path = records.path_of(records_dir, name)
        if not path:
            raise ValueError("That record isn't there any more.")
        return path

    @app.get("/api/records/<name>/download")
    def download_record(name):
        return send_file(os.path.abspath(record(name)), "application/zip", as_attachment=True, download_name=f"shelfgap-{name}.zip")

    @app.get("/api/records/<name>/gone")
    def record_gone(name):
        return jsonify(records.gone(store, record(name)))

    @app.get("/api/missing")
    def missing():
        if guide_state["running"]:
            return jsonify(running=True, done=guide_state["done"], total=guide_state["total"])
        found = guide_state["report"]
        if found is None:
            found = guide_state["report"] = eps.report(store)
        return jsonify(running=False, error=guide_state["error"], checked=int(store.get("guide_checked", 0)), **found)

    @app.get("/api/upcoming")
    def upcoming():
        return jsonify(running=guide_state["running"], checked=int(store.get("guide_checked", 0)), episodes=eps.upcoming(store))

    @app.post("/api/missing/check")
    def check_now():
        start_check()
        return jsonify(ok=True)

    @app.post("/api/missing/ignore")
    def ignore():
        data = body()
        if type(data.get("key")) is not int:
            raise ValueError("Expected a show")
        store.set_ignored(data["key"], bool(data.get("ignored")))
        guide_state["report"] = None
        return jsonify(ok=True)

    def wanted_state():
        return {**series_state, "checked": int(store.get("series_checked", 0)), "need_key": not store.get("tmdb_key")}

    @app.get("/api/series")
    def show_series():
        return jsonify(**wanted_state(), series=wanted.series(store))

    @app.get("/api/series/state")
    def show_series_state():
        return jsonify(wanted_state())

    @app.get("/api/wanted")
    def show_wanted():
        found, country = wanted.everything(store), store.get("country")
        known = store.offers(country) if country else {}
        for t in found:
            t["offers"] = known.get(t["marks"][0], {}).get("data")
        return jsonify(**wanted_state(), titles=found, where=where_state())

    def where_state():
        return {**offers_state, "checked": int(store.get("offers_checked", 0)), "country": store.get("country"), "services": json.loads(store.get("services", "[]"))}

    @app.get("/api/where")
    def show_where():
        return jsonify(where_state())

    @app.get("/api/where/countries")
    def show_countries():
        try:
            found = importer.tmdb_get("watch/providers/regions", store.get("tmdb_key")).get("results") or []
        except importer.NeedKey:
            return jsonify(need_key=True, refused=bool(store.get("tmdb_key")))
        return jsonify(countries=sorted(c["iso_3166_1"] for c in found if re.fullmatch(r"[A-Z]{2}", c.get("iso_3166_1") or "")))

    @app.post("/api/where")
    def set_where():
        """Choose the country and your own services, and look up what isn't known yet."""
        data = body()
        if "country" in data:
            if not re.fullmatch(r"[A-Z]{2}", str(data["country"])):
                raise ValueError("Expected a country")
            store.set("country", data["country"])
        if "services" in data:
            if not isinstance(data["services"], list) or len(data["services"]) > 300 or not all(isinstance(s, str) and len(s) <= 100 for s in data["services"]):
                raise ValueError("Expected a list of services")
            store.set("services", json.dumps(sorted(set(data["services"]))))
        if data.get("tmdb_key"):
            try:
                importer.tmdb_get("configuration", str(data["tmdb_key"]).strip())
            except importer.NeedKey:
                return jsonify(need_key=True, refused=True)
            store.set("tmdb_key", str(data["tmdb_key"]).strip())
        if data.get("check") or store.get("offers_checked"):
            if not store.get("tmdb_key"):
                return jsonify(need_key=True, refused=False)
            start_offers()
        return jsonify(where_state())

    @app.post("/api/series/check")
    def check_series_now():
        data = body()
        if data.get("tmdb_key"):
            try:  # say at once if the key is wrong, and only keep a good one
                importer.tmdb_get("configuration", str(data["tmdb_key"]).strip())
            except importer.NeedKey:
                return jsonify(need_key=True, refused=True)
            store.set("tmdb_key", str(data["tmdb_key"]).strip())
        if not store.get("tmdb_key"):
            return jsonify(need_key=True, refused=False)
        start_series()
        return jsonify(ok=True)

    @app.post("/api/unwanted")
    def set_unwanted():
        data = body()
        marks = data.get("marks")
        if not isinstance(marks, list) or not 0 < len(marks) <= 5 or not all(isinstance(m, str) and 0 < len(m) <= 600 for m in marks):
            raise ValueError("Expected a title")
        store.set_unwanted(marks, bool(data.get("on")))
        return jsonify(ok=True)

    @app.post("/api/person/follow")
    def follow():
        data = body()
        if type(data.get("id")) is not int:
            raise ValueError("Expected a person")
        if data.get("on"):
            try:
                films = people.credits(data["id"], store.get("tmdb_key"))
            except importer.NeedKey:
                return jsonify(need_key=True, refused=bool(store.get("tmdb_key")))
            store.follow(data["id"], str(data.get("name") or "")[:200], [f for f in films if f["main"]], int(time.time()))
        else:
            store.unfollow(data["id"])
        return jsonify(ok=True)

    # --- lists of what someone directed or acted in ---

    def role_in(data):
        if data.get("role") not in people.ROLES:
            raise ValueError("Expected directors or actors")
        return data["role"]

    def owned_with(name, role, items):
        """The movies you own by someone, which tell namesakes apart."""
        keys = next((k for n, k in filters().credited(role).items() if importer.key(n) == importer.key(name)), ())
        return [i for i in items if i["key"] in keys]

    @app.get("/api/people")
    def show_people():
        """Everyone who directed or acted in your movies, and how often those are on the lists you keep."""
        role, listed = role_in(request.args), {}
        for t in charts.combine([c for c in store.charts(rows=True) if not c["person"]], store.for_matching(), "count"):
            if t["key"]:
                listed[t["key"]] = len(t["places"])
        return jsonify(people=[[name, len(keys), sum(listed.get(k, 0) for k in keys)] for name, keys in filters().credited(role).items()])

    @app.post("/api/people/search")
    def search_people():
        """Anyone on TMDB, also if you own nothing by them."""
        data = body()
        role, text = role_in(data), str(data.get("text") or "").strip()[:200]
        if data.get("tmdb_key"):
            store.set("tmdb_key", str(data["tmdb_key"]).strip())
        try:
            return jsonify(people=people.search(text, role, store.get("tmdb_key")) if text else [])
        except importer.NeedKey:
            return jsonify(need_key=True, refused=bool(store.get("tmdb_key")))

    @app.post("/api/people/names")
    def read_names():
        found, sure = people.names(str(body().get("text") or ""))
        if not found:
            raise ValueError("No names found in that. Paste one name on each line, or a page with a list of people.")
        return jsonify(names=found, sure=sure)

    @app.post("/api/people/find")
    def find_people():
        data = body()
        role, some, strict = role_in(data), data.get("names"), not data.get("sure")
        if not isinstance(some, list) or len(some) > 10 or not all(isinstance(n, dict) and isinstance(n.get("name"), str) for n in some):
            raise ValueError("Expected up to 10 names")
        if data.get("tmdb_key"):
            store.set("tmdb_key", str(data["tmdb_key"]).strip())
        items, key = store.for_matching(), store.get("tmdb_key")
        owned = [owned_with(n["name"], role, items) for n in some]

        def find(n, mine):
            imdb = n.get("imdb") if re.fullmatch(r"nm\d+", str(n.get("imdb") or "")) else None
            return people.identify(n["name"][:200], role, mine, key, imdb, strict)
        try:
            with ThreadPoolExecutor(5) as pool:
                found = list(pool.map(find, some, owned))
        except importer.NeedKey:
            return jsonify(need_key=True, refused=bool(key))
        return jsonify(people=[f and {**f, "owned": len(o)} for f, o in zip(found, owned)])

    @app.post("/api/people/list")
    def list_person():
        """Keep a list of someone's movies. Made again, it takes the place of the one from before."""
        data = body()
        role, name, number, items = role_in(data), str(data.get("name") or "").strip()[:200], data.get("person"), store.for_matching()
        if data.get("tmdb_key"):
            store.set("tmdb_key", str(data["tmdb_key"]).strip())
        try:
            if type(number) is not int:
                found = people.identify(name, role, owned_with(name, role, items), store.get("tmdb_key"))
                if not found:
                    raise ValueError(f"TMDB doesn't know anyone called {name}.")
                number, name = found["person"], found["name"]
            rows = charts.clean(people.works(number, role, items, store.get("tmdb_key")))
        except importer.NeedKey:
            return jsonify(need_key=True, refused=bool(store.get("tmdb_key")))
        if not rows:
            raise ValueError(f"TMDB has no known movies {'with' if role == 'actor' else 'directed by'} {name}.")
        with write_lock:
            who = f"{role} {number}"
            old = next((c for c in store.charts(rows=True) if c["person"] == who), None)
            if old:  # what you settled by hand stays
                before = {r["tmdb"]: r for r in old["rows"]}
                for r in rows:
                    r.update({f: before[r["tmdb"]][f] for f in ("key", "no")} if r["tmdb"] in before else {})
                store.chart_edit(old["id"], data=json.dumps(rows), at=int(time.time()))
                chart = old["id"]
            else:
                folder = folder_of({"folder": people.ROLES[role][0]})
                chart = store.chart_put(None, name, f"https://www.themoviedb.org/person/{number}", int(time.time()), False, None, rows, folder)
                store.chart_edit(chart, person=who)
                keep_folder(folder)
            have = len({x["key"] for x in charts.check([{"id": chart, "rows": rows}], items)[chart] if x["key"]})
        return jsonify(id=chart, name=old["name"] if old else name, updated=bool(old), count=len(rows), have=have)

    # --- importing lists ---------------------------------------------------

    def ordered(entries):
        return sum(bool(e.get("rank")) for e in entries) >= 0.8 * len(entries)

    @app.post("/api/import")
    def import_list():
        data = body()
        text, name, left, items = str(data.get("text") or ""), "", [], store.for_matching()
        if data.get("tmdb_key"):
            store.set("tmdb_key", str(data["tmdb_key"]).strip())
        where = importer.link(text)
        kind = data.get("kind") if data.get("kind") in ("movie", "show") else None
        page = {}
        if where and where[0] == "page":
            text, name, entries, left, page = importer.page(where[1], items, kind)
        elif where:
            try:
                name, entries = importer.tmdb_list(where[1], store.get("tmdb_key"))
            except importer.NeedKey:
                return jsonify(need_key=True, refused=bool(store.get("tmdb_key")))
        else:
            lists = [] if data.get("plain") or data.get("one") else importer.read_several(text, items, kind)
            if lists:
                # Matched in one go, because each time it has to learn the whole library first.
                found = iter(importer.match([e for x in lists for e in x["entries"]], items))
                for x in lists:
                    x["ranked"] = ordered(x["entries"])
                    x["entries"] = [next(found) for _ in x["entries"]]
                return jsonify(lists=lists, folder=several.folder(text, lists))
            entries, left = importer.read(text, items, bool(data.get("plain")), kind)
            name = listing.heading(left, min((e.get("line") or 0 for e in entries), default=0))
        if not entries:
            raise ValueError("Shelfgap found no titles on that page. Some pages only show their list in a browser: open it, copy the list and paste it here." if page
                             else "No titles found in that. Paste the list itself, or choose a CSV file.")
        return jsonify(name=name, source=where[1] if where and where[0] == "tmdb" else None, text=text, **page, ranked=ordered(entries), entries=importer.match(entries, items), left=left)

    @app.post("/api/import/episodes")
    def import_episodes():
        """A list of episodes. It looks in the chosen shows. Without any, the list has to name them."""
        data = body()
        text, link, name = str(data.get("text") or ""), "", ""
        where = importer.link(text)
        if where and where[0] == "tmdb":
            raise ValueError("TMDB lists hold movies and whole shows, not episodes.")
        if where:
            link, html, is_html = webpage.fetch(where[1])
            page = webpage.Page(html) if is_html else None
            text, name = (page.text(), next(iter(page.names()), "")) if page else (html, "")
        if not text.strip():
            raise ValueError("Paste the list first, or the address of its page.")
        shows = [i for i in store.for_matching() if i["type"] == "show"]
        guides, known_series = store.guides(True), {}

        def load(s):
            if s["key"] not in known_series:
                owned = [{**e, "season": x["season"]} for x in plex().seasons(s["key"]) for e in x["episodes"]]
                known_series[s["key"]] = toplist.Series(owned, json.loads((guides.get(s["key"]) or {}).get("episodes") or "[]"))
            return known_series[s["key"]]

        def spot(series, season, number, **more):
            mine = series.at.get((season, number))
            return {"season": season, "number": number, "title": series.label.get((season, number), ""), "key": mine and mine["key"], **more}
        by = {s["key"]: s for s in shows}

        def answer(chosen, rows, left, title=name):
            """Every pick holds (show, season, number)."""
            return jsonify(shows=[{"key": s["key"], "title": s["title"], "year": s["year"]} for s in chosen], text=text, link=link, name=title, left=left,
                           rows=[{**r, "picks": [[spot(known_series[k], season, number, show=by[k]["title"]) for k, season, number in pick] for pick in r["picks"]]} for r in rows])

        def one(s):
            rows, left = toplist.read(text, load(s), names[s["key"]])
            return [{**r, "picks": [[(s["key"], *p) for p in pick] for pick in r["picks"]]} for r in rows], left
        names = toplist.called(shows, shows)
        owned = lambda rows: sum(r["status"] == "owned" for r in rows)  # noqa: E731
        picked = [by[k] for k in dict.fromkeys(data.get("shows") or []) if k in by]
        if len(picked) > 1:
            several = toplist.Several({s["key"]: load(s) for s in picked})
            rest = toplist.Shows([s for s in shows if s not in picked], shows)
            rows, left = toplist.read(text, several, [t for s in picked for t in names[s["key"]]], toplist.Shows(picked, shows), rest)
        elif picked:
            rows, left = one(picked[0])
        if picked:
            if not any(r["picks"] for r in rows):
                what = f"episodes of {picked[0]['title']}" if len(picked) == 1 else "episodes of these series"
                raise ValueError(f"Shelfgap found no {what} in that. Some pages only show their list in a browser: open it, copy the list and paste it here.")
            return answer(picked, rows, left, name if len(picked) > 1 else "")
        # Without a choice, the list has to say it: at its top, or next to each episode.
        head = [x.strip() for x in text.split("\n") if x.strip()][:15]
        found = []
        for s in toplist.named(shows, name, link, *head)[:6]:  # shows can share a name, and then the episodes tell which one it is
            rows, left = one(s)
            found.append((owned(rows), sum(r["status"] == "check" for r in rows), -len(found), s, rows, left))
        best = max(found, key=lambda f: f[:3]) if found else None
        if not best or best[0] < len(best[4]) / 2 or not best[4]:
            rows, left = toplist.mixed(text, shows, load)
            if any(r["picks"] for r in rows) and (not best or not best[4] or owned(rows) > best[0]):
                return answer([], rows, left, name or listing.heading(left, rows[0]["line"]))
        if not best or not best[4]:
            return jsonify(need_show=True, text=text, link=link, name=name)
        return answer([best[3]], best[4], best[5], "")

    # --- what imported lists still need -------------------------------------

    def settle(kind, key, keys):
        """Tick off saved titles that were just added to the list some other way."""
        old = store.saved_get(kind, key)
        if not old:
            return
        changed = False
        for m in saved.check(old["rows"], store.for_matching(), old["section"])[1]:
            hit = [k for k in m["keys"] if k in keys] if m["sure"] else []
            if hit:
                old["rows"][m["n"]]["got"] = hit[0]
                changed = True
        if changed:
            store.saved_put(kind, key, old["name"], old["section"], old["rows"])

    def saved_list(kind, key):
        check_kind(kind)
        old = store.saved_get(kind, key)
        if not old:
            raise ValueError("Shelfgap has no imported list saved for this.")
        return old

    @app.get("/api/saved")
    def saved_lists():
        items, out = store.for_matching(), []
        for s in store.saved_all():
            have, todo = saved.check(s["rows"], items, s["section"])
            todo = [t for t in todo if not t["skip"]]
            out.append({"kind": s["kind"], "key": s["key"], "name": s["name"], "have": have,
                        "total": have + len(todo), "ready": sum(t["sure"] for t in todo)})
        return jsonify(saved=out)

    @app.get("/api/saved/<kind>/<int:key>")
    def saved_show(kind, key):
        old = saved_list(kind, key)
        have, todo = saved.check(old["rows"], store.for_matching(), old["section"])
        return jsonify(have=have, todo=todo, source=store.sources().get((kind, key)))

    @app.post("/api/saved/<kind>/<int:key>")
    def saved_save(kind, key):
        check_kind(kind)
        rows, source = saved.clean(body().get("rows")), body().get("source")
        if type(source) is int:
            for r in rows:
                r["src"] = source
        with write_lock:
            meta = plex().meta(kind, key)
            old = store.saved_get(kind, key)
            store.saved_put(kind, key, meta["title"], meta.get("section"), saved.merge(old["rows"] if old else [], rows))
            if type(source) is int:
                store.set_source(kind, key, source, int(time.time()), [])
        return jsonify(ok=True)

    @app.delete("/api/saved/<kind>/<int:key>")
    def saved_forget(kind, key):
        check_kind(kind)
        store.saved_drop(kind, key)
        return jsonify(ok=True)

    @app.post("/api/saved/<kind>/<int:key>/recheck")
    def saved_recheck(kind, key):
        check_kind(kind)
        recheck_lists((kind, key))
        return jsonify(ok=True)

    @app.post("/api/saved/<kind>/<int:key>/unfollow")
    def saved_unfollow(kind, key):
        check_kind(kind)
        store.set_source(kind, key, None, 0, [])
        return jsonify(ok=True)

    @app.post("/api/saved/<kind>/<int:key>/skip")
    def saved_skip(kind, key):
        data = body()
        with write_lock:
            old = saved_list(kind, key)
            n = data.get("n")
            if type(n) is not int or not 0 <= n < len(old["rows"]):
                raise ValueError("Expected a title")
            old["rows"][n]["skip"] = bool(data.get("skip"))
            store.saved_put(kind, key, old["name"], old["section"], old["rows"])
        return jsonify(ok=True)

    @app.post("/api/saved/<kind>/<int:key>/add")
    def saved_add(kind, key):
        """Add titles that turned up in Plex, each at its place in the original list."""
        picks = body().get("picks")
        if not isinstance(picks, list) or not all(
                isinstance(p, dict) and type(p.get("n")) is int and type(p.get("key")) is int for p in picks):
            raise ValueError("Expected titles")
        with write_lock:
            old, api = saved_list(kind, key), plex()
            rows, info = old["rows"], known([p["key"] for p in picks])
            picks = sorted((p for p in picks if 0 <= p["n"] < len(rows) and p["key"] in info), key=lambda p: p["n"])
            meta = api.meta(kind, key)
            fits, skipped = usable(kind, [p["key"] for p in picks], meta.get("section"), meta.get("subtype"))
            added = api.add(kind, key, fits)
            for p in picks:
                if kind == "playlist" or info[p["key"]] == (meta.get("subtype"), meta.get("section")):
                    rows[p["n"]].update(got=p["key"], skip=False)
            store.saved_put(kind, key, old["name"], old["section"], rows)
            if kind == "playlist" or meta.get("sort") == 2:
                place(kind, key, rows, [p for p in picks if info[p["key"]][0] == "movie" or kind == "collection"])
        return jsonify(added=added, already=len(fits) - added, skipped=skipped)

    def place(kind, key, rows, picks):
        order = [(r["key"], r["entry"]) for r in plex().rows(kind, key)]
        entry = dict(order)
        for p in picks:
            above = [k for k in saved.before(rows, p["n"]) if k in entry and k != p["key"]]
            if p["key"] not in entry:
                continue
            if above:
                plex().move(kind, key, entry[p["key"]], entry[above[0]])
            elif any(r["got"] in entry for r in rows[p["n"] + 1:] if r["got"]):
                plex().move(kind, key, entry[p["key"]])

    # --- the lists behind your lists, and one ranking from all of them ------

    @app.get("/api/charts")
    def show_charts():
        items, kept, out = store.for_matching(), store.charts(rows=True), []
        found, episodes = charts.check(kept, items), store.episode_counts()
        for c in kept:
            mine = {x["key"] for x in found[c["id"]] if x["key"]}
            del c["rows"]
            out.append({**c, "have": len(mine), "unsure": sum(bool(x["keys"]) for x in found[c["id"]]), "episodes": sum(episodes.get(k, 0) for k in mine)})
        named = folder_codes()
        about = {f: named.get(f, {}) for f in all_folders()}
        return jsonify(charts=out, folders={f: {"code": x.get("code"), "old": x.get("old", []), "undo": len((x.get("undo") or {}).get("names", []))} for f, x in about.items()},
                       placed={f"{kind}/{key}": f for (kind, key), f in store.placed().items()})

    # Folders hold playlists, collections and kept lists. They are only in Shelfgap: Plex has none. What is known of each,
    # besides what is in it: {folder: {made, code, old, undo}}. made: it stays when it is empty. code: its short name.

    def folder_codes():
        return json.loads(store.get("folders", "{}"))

    def all_folders():
        return store.chart_folders() | {f for f in store.placed().values() if f} | {f for f, x in folder_codes().items() if x.get("made")}

    def folder_of(data, field="folder"):
        """The folder that is meant, whatever its capitals. An unknown name is that of a new one."""
        name = " ".join(str(data.get(field) or "").split())[:100]
        return next((f for f in all_folders() if f.casefold() == name.casefold()), name)

    def there_folder(data):
        folder = folder_of(data)
        if folder not in all_folders():
            raise ValueError("That folder isn't there any more. Reload the page.")
        return folder

    def keep_folder(folder):
        if folder and not folder_codes().get(folder, {}).get("made"):
            set_code(folder, made=True)

    def from_lists():
        """The folder of the kept list that each playlist or collection was made from."""
        out = {}
        for c in store.charts():
            for x in c["lists"]:
                out.setdefault((x["kind"], x["key"]), []).append(c["folder"])
        # One made from many lists, such as a top 100 of a folder, isn't in any. Two are fine: the same list may be imported twice.
        return {key: f[0] if len(f) < 3 and len(set(f)) == 1 else "" for key, f in out.items()}

    def put_in(lists, folder):
        follows = from_lists()
        for kind, key in lists:
            store.place(kind, key, None if follows.get((kind, key), "") == folder else folder)

    @app.post("/api/folders")
    def make_folder():
        folder = folder_of(body())
        if not folder:
            raise ValueError("Give the folder a name.")
        if folder in all_folders():
            raise ValueError(f"You have a folder called {folder} already.")
        with write_lock:
            keep_folder(folder)
        return jsonify(folder=folder), 201

    @app.post("/api/folders/place")
    def place_lists():
        """Move playlists and collections into a folder, or out of any with an empty name. Plex doesn't notice."""
        folder, lists = folder_of(body()), body().get("lists")
        if not isinstance(lists, list) or not all(isinstance(x, dict) and x.get("kind") in KINDS and type(x.get("key")) is int for x in lists):
            raise ValueError("Expected playlists or collections")
        with write_lock:
            keep_folder(folder)
            put_in([(x["kind"], x["key"]) for x in lists], folder)
        return jsonify(folder=folder)

    @app.post("/api/folders/name")
    def name_folder():
        data = body()
        with write_lock:
            old, name = there_folder(data), " ".join(str(data.get("to") or "").split())[:100]
            if not name:
                raise ValueError("Give the folder a name.")
            if folder_of({"folder": name}) not in (old, name) or name != old and name in all_folders():
                raise ValueError(f"You have a folder called {name} already. Move the lists there instead.")
            if name != old:
                store.charts_move([c["id"] for c in store.charts() if c["folder"] == old], name)
                for (kind, key), f in store.placed().items():
                    if f == old:
                        store.place(kind, key, name)
                named = folder_codes()
                was, rest = named.pop(old, {}), named.get(name, {})
                named[name] = {**rest, **was, "made": True, "old": [*was.get("old", []), old][-20:]}
                store.set("folders", json.dumps(named))
        return jsonify(folder=name)

    @app.post("/api/folders/drop")
    def drop_folder():
        """Take a folder away. What was in it stays, without a folder."""
        with write_lock:
            folder, named = there_folder(body()), folder_codes()
            gone = {"folder": folder, "about": {**named.pop(folder, {}), "made": True}, "charts": [c["id"] for c in store.charts() if c["folder"] == folder],
                    "placed": [[kind, key] for (kind, key), f in store.placed().items() if f == folder]}
            store.set("folder_gone", json.dumps(gone))
            store.set("folders", json.dumps(named))
            store.charts_move(gone["charts"], "")
            put_in([(kind, key) for kind, key in gone["placed"]], "")
        return jsonify(ok=True)

    @app.post("/api/folders/restore")
    def restore_folder():
        """Bring back the folder that was deleted last, with what was in it."""
        with write_lock:
            gone = json.loads(store.get("folder_gone", "null"))
            if not gone:
                raise ValueError("That folder is back already.")
            store.set("folder_gone", "null")
            folder = folder_of(gone)
            set_code(folder, **{**gone["about"], **folder_codes().get(folder, {})})
            store.charts_move(gone["charts"], folder)
            put_in([(kind, key) for kind, key in gone["placed"]], folder)
        return jsonify(folder=folder)

    def known_fronts():
        return fronts.known(folder_codes(), all_folders())

    def code_of(data):
        folder, code = there_folder(data), fronts.tidy(data.get("code"))
        if len(code) > fronts.LONGEST:
            raise ValueError(f"Keep the short name to {fronts.LONGEST} characters, or it hides the names again.")
        used = all_folders()
        other = next((f for f, x in folder_codes().items() if code and f != folder and f in used and fronts.tidy(x.get("code")).casefold() == code.casefold()), None)
        if other:
            raise ValueError(f"{other} has the short name {code} already. Choose another one.")
        return folder, code

    def set_code(folder, **change):
        named = folder_codes()
        named[folder] = {**named.get(folder, {}), **change}
        store.set("folders", json.dumps(named))

    @app.post("/api/folders/plan")
    def plan_names():
        """What a short name would change in Plex. Changes nothing."""
        kept = store.charts()
        folder, code = code_of(body())
        rows, left, _ = fronts.plan(kept, folder, plex().playlists(), code, known_fronts(), store.placed())
        return jsonify(names=rows, left=left)

    @app.post("/api/folders/code")
    def choose_code():
        folder, code = code_of(body())
        with write_lock:
            set_code(folder, code=code)
        return jsonify(ok=True)

    @app.post("/api/folders/rename")
    def rename_playlists():
        """Set the short name and give some of the folder's playlists their new name. The browser asks again until none are left."""
        with write_lock:
            kept = store.charts()
            folder, code = code_of(body())
            rows, _, seen = fronts.plan(kept, folder, plex().playlists(), code, known_fronts(), store.placed())
            was = folder_codes().get(folder, {})
            undo = was.get("undo") if (was.get("undo") or {}).get("code") == code else None
            undo = undo or {"code": code, "was": was.get("code"), "names": []}
            old = list(dict.fromkeys([*was.get("old", []), *([was["code"]] if was.get("code") else []), *seen]))
            set_code(folder, code=code, old=[x for x in old if x != code][-20:])
            try:
                for r in rows[:20]:
                    plex().edit("playlist", r["key"], title=r["want"])
                    undo["names"].append([r["key"], r["now"], r["want"]])
                    store.chart_use(r["chart"], "playlist", r["key"])
            finally:
                if undo["names"]:
                    set_code(folder, undo=undo)
        return jsonify(done=len(rows[:20]), left=len(rows[20:]))

    @app.post("/api/folders/undo")
    def undo_names():
        """Put some of the old names back, except where you changed the name since."""
        folder = folder_of(body())
        with write_lock:
            was = folder_codes().get(folder, {})
            undo = was.get("undo")
            if not undo:
                raise ValueError("The old names are back already.")
            there = {p["key"]: p["title"] for p in plex().playlists()}
            some = undo["names"][-20:]
            for key, old, new in some:
                if there.get(key) == new:
                    plex().edit("playlist", key, title=old)
            undo["names"] = undo["names"][:-20]
            done = not undo["names"]
            old = was.get("old", []) + ([was["code"]] if was.get("code") else [])
            set_code(folder, **({"undo": None, "code": undo["was"], "old": old} if done else {"undo": undo}))
        return jsonify(done=len(some), left=len(undo["names"]))

    def one_chart(number):
        found = next((c for c in store.charts(rows=True) if c["id"] == number), None)
        if not found:
            raise ValueError("That list isn't kept any more. Reload the page.")
        return found

    @app.get("/api/charts/<int:number>")
    def show_chart(number):
        c = one_chart(number)
        c["rows"] = [{**{f: r[f] for f in charts.FIELDS}, "rank": r["rank"], **m} for r, m in zip(c["rows"], charts.check([c], store.for_matching())[number])]
        return jsonify(c)

    @app.post("/api/charts/<int:number>/settle")
    def settle_chart(number):
        """You said which title of the library this is, or that it is none of them."""
        data = body()
        n, key, no = data.get("n"), data.get("key"), ints(data.get("no") or [])
        with write_lock:
            rows = one_chart(number)["rows"]
            if type(n) is not int or not 0 <= n < len(rows) or not (key is None or type(key) is int):
                raise ValueError("Expected a title")
            rows[n].update(key=key, no=no)
            store.chart_edit(number, data=json.dumps(rows))
        return jsonify(ok=True)

    @app.post("/api/charts/<int:number>/playlist")
    def chart_playlist(number):
        """Make a playlist in Plex from a list that is kept here. What is missing is remembered with it."""
        title = title_of(body())
        with write_lock:
            c = one_chart(number)
            found = [x["key"] for x in charts.check([c], store.for_matching())[number]]
            keys = list(dict.fromkeys(k for k in found if k))
            if not keys:
                raise ValueError(f"You have none of the titles on {c['name']} yet.")
            there = {x["key"]: x for x in plex().playlists()}
            linked = next((x["key"] for x in c["lists"] if x["kind"] == "playlist" and x["key"] in there), None)
            if not linked and any(x["kind"] == "playlist" and x["key"] < 0 for x in c["lists"]):
                raise ValueError(f"The list made from {c['name']} is out of Plex. Put that one back instead.")
            if linked:  # made from another window meanwhile
                return jsonify(key=linked, titles=there[linked]["count"], already=True)
            fits, _ = usable("playlist", keys)
            key = same_playlist(title, fits, there.values(), known_fronts())
            already = key is not None
            if already:  # an earlier import made it, so it only needs what it lacks
                plex().add("playlist", key, fits)
            else:
                key = plex().create("playlist", title, fits)
            store.saved_put("playlist", key, title, None, [{**{f: r[f] for f in charts.FIELDS}, "got": k, "skip": False, "no": r["no"], **({"src": c["tmdb"]} if c["tmdb"] else {})} for r, k in zip(c["rows"], found)])
            if c["tmdb"]:
                store.set_source("playlist", key, c["tmdb"], int(time.time()), [])
            store.chart_use(number, "playlist", key)
        return jsonify(key=key, titles=len(keys), already=already), 200 if already else 201

    def same_playlist(title, keys, lists, known=None, exact=False):
        """The newest playlist that has this name and these titles already, or most of them."""
        for x in sorted(lists, key=lambda x: -x["key"]):
            if not x["smart"] and fronts.plain(x["title"], known or {}) == fronts.plain(title, known or {}):
                have = [r["key"] for r in plex().rows("playlist", x["key"])]
                if have == keys if exact else twins.very_alike(have, keys):
                    return x["key"]
        return None

    @app.post("/api/charts/move")
    def move_charts():
        with write_lock:
            folder = folder_of(body())
            store.charts_move(ints(body().get("charts")), folder)
            keep_folder(folder)
        return jsonify(ok=True)

    def drop_kept(numbers):
        """Delete kept lists. What was made from them stays in its folder."""
        with write_lock:
            before, chosen = from_lists(), store.placed()
            store.charts_drop(numbers)
            for (kind, key), folder in before.items():
                if folder and (kind, key) not in chosen:
                    put_in([(kind, key)], folder)

    @app.post("/api/charts/drop")
    def drop_charts():
        drop_kept(ints(body().get("charts")))
        return jsonify(ok=True)

    @app.post("/api/charts")
    def save_chart():
        data, name = body(), ""
        rows, name = charts.clean(data.get("rows")), str(data.get("name") or "").strip()[:200]
        if not rows:
            raise ValueError("There are no titles to keep.")
        if not name:
            raise ValueError("Give the source a name.")
        tmdb, use = data.get("source") if type(data.get("source")) is int else None, data.get("list")
        folder = folder_of(data)
        link = charts.link(data.get("link")) or (f"https://www.themoviedb.org/list/{tmdb}" if tmdb else "")
        with write_lock:
            everything = [c for c in store.charts(rows=True) if not c["person"]]
            old = next((c for c in everything if tmdb and c["tmdb"] == tmdb or c["link"] == link and importer.fold(c["name"]) == importer.fold(name) and c["at"] and (link or c["folder"] == folder)), None)
            if not old:  # the same list, imported before into another folder or without its address
                marks = [saved._mark(r) for r in rows]
                old = next((c for c in everything if c["at"] and not (link and c["link"] and link != c["link"]) and importer.fold(c["name"]) == importer.fold(name)
                            and twins.very_alike([saved._mark(r) for r in c["rows"]], marks)), None)
                link = link or (old["link"] if old else "")
            if old:
                rows = rows if tmdb or data.get("whole") else charts.join(old["rows"], rows)
            number = store.chart_put(old and old["id"], name, link, int(time.time()), bool(data.get("ranked")), tmdb, rows, folder or (old["folder"] if old else ""))
            keep_folder(folder)
            if isinstance(use, dict) and type(use.get("key")) is int:
                check_kind(use.get("kind"))
                store.chart_use(number, use["kind"], use["key"])
        return jsonify(id=number, updated=bool(old), count=len(rows))

    @app.patch("/api/charts/<int:number>")
    def edit_chart(number):
        data, change = body(), {}
        if "name" in data:
            change["name"] = str(data["name"]).strip()[:200]
            if not change["name"]:
                raise ValueError("Give the source a name.")
        if "link" in data:
            change["link"] = charts.link(data["link"])
            if str(data["link"] or "").strip() and not change["link"]:
                raise ValueError("That doesn't look like a web address.")
        if "folder" in data:
            change["folder"] = folder_of(data)
            keep_folder(change["folder"])
        if "ranked" in data:
            change["ranked"] = int(bool(data["ranked"]))
        store.chart_edit(number, **change)
        return jsonify(ok=True)

    @app.delete("/api/charts/<int:number>")
    def drop_chart(number):
        drop_kept([number])
        return jsonify(ok=True)

    @app.post("/api/charts/use")
    def use_charts():
        data = body()
        check_kind(data.get("kind"))
        if type(data.get("key")) is not int:
            raise ValueError("Expected a list")
        for number in ints(data.get("charts")):
            store.chart_use(number, data["kind"], data["key"], bool(data.get("on")))
        return jsonify(ok=True)

    @app.post("/api/ranking")
    def ranking():
        data, chosen = body(), None
        if data.get("charts") is not None:
            chosen = set(ints(data["charts"]))
        lean = data.get("lean") if data.get("lean") in charts.LEANS else "even"
        used = [c for c in store.charts(rows=True) if (not c["person"] if chosen is None else c["id"] in chosen)]
        return jsonify(charts=[{k: v for k, v in c.items() if k != "rows"} for c in used], titles=charts.combine(used, store.for_matching(), lean))

    # --- playlists and collections -----------------------------------------

    @app.get("/api/lists")
    def lists():
        pins = read_pins()
        return jsonify(lists=[{**x, "pinned": [x["kind"], x["key"]] in pins} for x in plex().lists()], resting=[{**x, "pinned": False} for x in store.rest_all()])

    def read_pins():
        return json.loads(store.get("pins", "[]"))

    def set_pin(kind, key, on):
        pins = [p for p in read_pins() if p != [kind, key]]
        store.set("pins", json.dumps(pins + [[kind, key]] if on else pins))

    @app.post("/api/lists/<kind>/<int:key>/pin")
    def pin_list(kind, key):
        check_kind(kind)
        with write_lock:
            set_pin(kind, key, bool(body().get("pinned")))
        return jsonify(ok=True)

    just_made = {"what": None, "at": 0, "answer": None}

    @app.post("/api/lists")
    def create():
        data = body()
        kind, title, keys = data.get("kind"), title_of(data), ints(data.get("items", []))
        check_kind(kind)
        section, subtype = None, None
        same = (kind, title, keys, data.get("section"))
        if kind == "collection":
            section = data.get("section")
            with store.db() as db:
                row = db.execute("SELECT type FROM sections WHERE id=?", (section,)).fetchone()
            if not row:
                raise ValueError("Choose which library the collection belongs to.")
            subtype = row["type"]
        with write_lock:
            # A second press while the first was still being worked on gets the first one's answer.
            if just_made["what"] == same and time.time() - just_made["at"] < 5:
                return jsonify(just_made["answer"]), 201
            keys, skipped = usable(kind, keys, section, subtype)
            key = same_playlist(title, keys, plex().playlists(), exact=True) if kind == "playlist" and keys else None
            key = key or plex().create(kind, title, keys, section, subtype)
            if kind == "collection" and data.get("keep_order") and keys:
                plex().keep_order(key, keys)
            if data.get("summary"):
                plex().edit(kind, key, summary=str(data["summary"]))
            answer = {"key": key, "added": len(plex().rows(kind, key)), "skipped": skipped}
            just_made.update(what=same, at=time.time(), answer=answer)
            return jsonify(answer), 201

    @app.get("/api/lists/<kind>/<int:key>")
    def show(kind, key):
        check_kind(kind)
        rows = plex().rows(kind, key)
        return jsonify(**{**plex().meta(kind, key), "count": len(rows)}, items=rows)

    @app.patch("/api/lists/<kind>/<int:key>")
    def edit(kind, key):
        check_kind(kind)
        data = body()
        title = title_of(data) if "title" in data else None
        summary = str(data["summary"]) if "summary" in data else None
        with write_lock:
            if title is not None or summary is not None:
                plex().edit(kind, key, title, summary)
            if kind == "collection" and data.get("sort") in (0, 1, 2):
                plex().set_sort(key, data["sort"])
        return jsonify(ok=True)

    @app.delete("/api/lists/<kind>/<int:key>")
    def delete(kind, key):
        check_kind(kind)
        with write_lock:
            undo = take_out(kind, key)
        return jsonify(undo=undo)

    def take_out(kind, key):
        """Delete a list in Plex. Returns its number in Recently deleted, or None for a smart list."""
        just_made["what"] = None
        meta = plex().meta(kind, key)
        undo = None
        if not meta["smart"]:
            meta["items"] = [r["key"] for r in plex().rows(kind, key)]
            old = store.saved_get(kind, key)
            if old:
                meta["saved"] = {"name": old["name"], "rows": old["rows"], "source": store.sources().get((kind, key))}
            meta["charts"] = [c["id"] for c in store.charts() if {"kind": kind, "key": key} in c["lists"]]
            meta["pinned"] = [kind, key] in read_pins()
            meta["folder"] = store.placed().get((kind, key))
            undo = store.trash_add(meta)
        try:
            plex().delete(kind, key)
        except PlexError:
            if undo:
                store.trash_drop(undo)
            raise
        store.saved_drop(kind, key)
        set_pin(kind, key, False)
        return undo

    # --- lists that you take out of Plex and put back ----------------------

    @app.post("/api/lists/<kind>/<int:key>/rest")
    def rest(kind, key):
        """Take a list out of Plex. Shelfgap keeps it, with its titles, folder and looks."""
        check_kind(kind)
        with write_lock:
            just_made["what"] = None
            meta = plex().meta(kind, key)
            if meta["smart"]:
                raise ValueError(f"Plex fills “{meta['title']}” from a filter that Shelfgap can't bring back, so it has to stay in Plex.")
            rows = plex().rows(kind, key)
            try:
                looks = plex().looks(kind, key)
            except (PlexError, requests.RequestException):
                raise PlexError("Plex didn't give the poster of this list, so it stays where it is. Try again.")
            info = {**{k: v for k, v in meta.items() if k != "key"}, "count": len(rows), "changed": int(time.time())}
            number = store.rest_add(info, {"rows": rows, "looks": looks, "pinned": [kind, key] in read_pins(), "recipes": [r["id"] for r in recipes() if r.get("list") == key and kind == "playlist"]})
            try:
                plex().delete(kind, key)
            except PlexError as e:
                try:
                    plex().meta(kind, key)
                    store.rest_drop(number)
                    raise e
                except PlexError as now:
                    if now is e or "no longer exists" not in str(now):  # if nobody can tell whether it is gone, the copy here stays
                        raise e
            follow_list(kind, key, -number)
            set_pin(kind, key, False)
        return jsonify(list={**info, "key": -number, "pinned": False})

    def follow_list(kind, old, new):
        store.rekey(kind, old, new)
        if kind == "playlist" and any(r.get("list") == old for r in recipes()):
            store.set("recipes", json.dumps([{**r, "list": new} if r.get("list") == old else r for r in recipes()]))

    def resting(number):
        found = store.rest_get(number)
        if not found:
            raise ValueError("That list isn't here any more. Reload the page.")
        return found

    @app.get("/api/resting/<int:number>")
    def show_resting(number):
        info, data = resting(number)
        return jsonify(**info, items=[{**r, "entry": n} for n, r in enumerate(data["rows"])])

    @app.patch("/api/resting/<int:number>")
    def edit_resting(number):
        with write_lock:
            info, data = resting(number)[0], body()
            store.rest_edit(number, {**info, "title": title_of(data) if "title" in data else info["title"], "summary": str(data.get("summary", info["summary"]))})
        return jsonify(ok=True)

    @app.delete("/api/resting/<int:number>")
    def delete_resting(number):
        with write_lock:
            info, data = resting(number)
            kind, key = info["kind"], -number
            old = store.saved_get(kind, key)
            undo = store.trash_add({**info, "items": [r["key"] for r in data["rows"]], "resting": [info, data], "folder": store.placed().get((kind, key)),
                                    "charts": [c["id"] for c in store.charts() if {"kind": kind, "key": key} in c["lists"]],
                                    "saved": old and {"name": old["name"], "rows": old["rows"], "source": store.sources().get((kind, key))}})
            store.saved_drop(kind, key)
            store.rest_drop(number)
        return jsonify(undo=undo)

    @app.post("/api/resting/<int:number>/back")
    def put_back(number):
        """Put a list in Plex again, as it was."""
        with write_lock:
            info, data = resting(number)
            kind, section, title = info["kind"], info.get("section"), info["title"]
            if kind == "collection" and plex().name_taken(section, title) or kind == "playlist" and any(fronts.fold(x["title"]) == fronts.fold(title) for x in plex().playlists()):
                raise ValueError(f"Plex has a {kind} called {title} already. Give this one another name with Edit first.")
            there = set(plex().existing([r["key"] for r in data["rows"]]))
            # Plex may have read a library anew since, and then a movie or show has another key.
            now = {}
            for i in store.for_matching():
                now.setdefault((i["type"], fronts.fold(i["title"]), i["year"], i["section"] if kind == "collection" else None), []).append(i["key"])
            keys = []
            for r in data["rows"]:
                same = now.get((r["type"], fronts.fold(r["title"]), r["year"], section), [])
                keys.append(r["key"] if r["key"] in there else same[0] if len(same) == 1 else None)
            missing, keys = keys.count(None), list(dict.fromkeys(k for k in keys if k))
            if data["rows"] and not keys:
                raise ValueError("None of its titles are in your library any more.")
            key = plex().create(kind, title, keys, section, info.get("subtype"))
            follow_list(kind, -number, key)
            store.rest_drop(number)
            if data["pinned"]:
                set_pin(kind, key, True)
            whole = True
            try:
                if info["summary"]:
                    plex().edit(kind, key, summary=info["summary"])
                plex().looks_back(kind, key, data["looks"])
                if info.get("sort") == 2:
                    plex().keep_order(key, keys)
                elif info.get("sort"):
                    plex().set_sort(key, info["sort"])
            except (PlexError, requests.RequestException):
                app.logger.exception("A list came back to Plex without all of its looks")
                whole = False
            return jsonify(list={**plex().meta(kind, key), "pinned": data["pinned"]}, missing=missing, whole=whole)

    # --- lists that you have twice -----------------------------------------

    @app.get("/api/twins")
    def show_twins():
        kept, refreshed = store.charts(rows=True), {r["list"] for r in recipes()}
        known = known_fronts()
        found = twins.maybe([{**x, "name": fronts.plain(x["title"], known)} for x in plex().playlists() if not x["smart"]])
        inside = plex().contents([x["key"] for x in found])
        slim = lambda groups: [[{k: v for k, v in x.items() if k not in ("items", "name")} | {"count": len(x["items"])} for x in g] for g in groups]  # noqa: E731
        return jsonify(playlists=slim(twins.playlists([{"key": x["key"], "title": x["title"], "name": x["name"], "at": x["changed"], "items": inside[x["key"]], "fixed": x["key"] in refreshed} for x in found],
                                                      {c["folder"] for c in kept})), kept=slim(twins.kept(kept)))

    @app.post("/api/twins/drop")
    def drop_twins():
        """Take the extra copies away. The one that stays takes over what belonged to them, such as the missing titles."""
        data, undo = body(), []
        keep, drop = data.get("keep"), ints(data.get("drop") or [])
        if type(keep) is not int or keep in drop:
            raise ValueError("One copy has to stay.")
        with write_lock:
            if data.get("what") == "kept":
                known = {c["id"]: c for c in store.charts(rows=True)}
                if keep not in known:
                    raise ValueError("That list isn't kept any more. Reload the page.")
                for number in drop:
                    if c := known.get(number):
                        undo.append(store.trash_add({"kind": "kept", "title": c["name"], "items": c["rows"], **{f: c[f] for f in ("link", "at", "ranked", "tmdb", "folder")}}))
                        for use in c["lists"]:
                            store.chart_use(keep, use["kind"], use["key"])
                        store.charts_drop([number])
                return jsonify(undo=undo)
            there = {x["key"] for x in plex().playlists() if not x["smart"]}
            if keep not in there:
                raise ValueError("That playlist isn't in Plex any more. Reload the page.")
            for key in drop:
                if key not in there:
                    continue
                if any(r["list"] == key for r in recipes()):
                    raise ValueError("A playlist that refreshes by itself has to stay.")
                old, pinned, chosen = store.saved_get("playlist", key), ["playlist", key] in read_pins(), store.placed()
                uses, source = [c["id"] for c in store.charts() if {"kind": "playlist", "key": key} in c["lists"]], store.sources().get(("playlist", key))
                undo.append(take_out("playlist", key))
                for number in uses:
                    store.chart_use(number, "playlist", keep)
                if chosen.get(("playlist", key)) and ("playlist", keep) not in chosen:
                    put_in([("playlist", keep)], chosen["playlist", key])
                if old and not store.saved_get("playlist", keep):
                    store.saved_put("playlist", keep, old["name"], old["section"], old["rows"])
                    if source:
                        store.set_source("playlist", keep, source["tmdb"], source["at"], source["news"])
                if pinned:
                    set_pin("playlist", keep, True)
        return jsonify(undo=undo)

    @app.post("/api/lists/<kind>/<int:key>/items")
    def add(kind, key):
        check_kind(kind)
        keys = ints(body().get("items"))
        with write_lock:
            meta = plex().meta(kind, key)
            fits, skipped = usable(kind, keys, meta.get("section"), meta.get("subtype"))
            added = plex().add(kind, key, fits)
            settle(kind, key, keys)
        return jsonify(added=added, already=len(fits) - added, skipped=skipped)

    @app.delete("/api/lists/<kind>/<int:key>/items")
    def remove(kind, key):
        check_kind(kind)
        with write_lock:
            plex().remove(kind, key, ints(body().get("entries")))
        return jsonify(ok=True)

    @app.post("/api/lists/<kind>/<int:key>/move")
    def move(kind, key):
        check_kind(kind)
        data = body()
        entry, after = data.get("entry"), data.get("after")
        if type(entry) is not int or not (after is None or type(after) is int) or entry == after:
            raise ValueError("Expected ids")
        with write_lock:
            plex().move(kind, key, entry, after)
        return jsonify(ok=True)

    # --- surprise me -------------------------------------------------------

    @app.post("/api/surprise/episodes")
    def surprise_episodes():
        data = body()
        shows, count = ints(data.get("shows")), data.get("count")
        if len(shows) > 45 or type(count) is not int or not 0 < count <= 200:
            raise ValueError("Expected up to 45 shows")
        return jsonify(episodes={key: plex().pick_episodes(key, count, bool(data.get("unwatched"))) for key in shows})

    @app.post("/api/lists/playlist/<int:key>/refill")
    def refill(key):
        with write_lock:
            meta = plex().meta("playlist", key)
            if meta["smart"]:
                raise ValueError("Plex fills this playlist by itself.")
            replace(key, meta, ints(body().get("items")))
        return jsonify(ok=True)

    def replace(key, meta, keys, recipe=None):
        keys = list(dict.fromkeys(usable("playlist", keys, None, None)[0]))
        if not keys:
            raise ValueError("There is nothing to put in it.")
        meta["items"] = [r["key"] for r in plex().rows("playlist", key)]
        if recipe:
            store.trash_drop_auto(recipe)
        if meta["items"]:
            store.trash_add({**meta, "title": f"{meta['title']} (before refill)", **({"auto": recipe} if recipe else {})})
        plex().refill(key, keys)
        return len(keys)

    def run_recipe(r, now):
        """Roll a recipe and put the result in its playlist. Returns what changes in the recipe."""
        said = lambda ok, text, **more: {"last": {"at": now, "ok": ok, "said": text}, **more}  # noqa: E731
        again = surprise.next_time(r["plan"], now)
        try:
            if not any(x["kind"] == "playlist" and x["key"] == r["list"] for x in plex().lists()):
                return said(False, "Its playlist was deleted, so it stopped refreshing.", plan=None, next=None)
            mix, found = {**surprise.PLAIN, **r["mix"]}, None
            if mix["more"]:
                found = filters().find([{"field": c.get("field"), "ids": [i for v in c.get("values") or [] for i in v.get("ids") or []], "not": bool(c.get("not"))} for c in mix["more"]])
            keys = surprise.roll(mix, store.library()["items"], plex().pick_episodes, found)
            if not keys:
                return said(False, "Nothing fits the recipe any more, so the playlist stayed as it was.", next=again)
            with write_lock:
                n = replace(r["list"], plex().meta("playlist", r["list"]), keys, r["id"])
            return said(True, f"Filled with {n} titles.", next=again)
        except PlexError as e:
            if isinstance(e, SignInNeeded):
                state["plex"] = None
            return said(False, str(e), next=min(again, now + 1800))
        except (ValueError, KeyError, TypeError) as e:
            app.logger.exception("Refreshing a playlist failed")
            return said(False, f"This recipe can't be used ({type(e).__name__}).", next=again)

    def run_recipes(now=None):
        """Refresh the playlists whose time has come. One that was missed while Shelfgap was off is done once, afterwards."""
        now = now or int(time.time())
        if not store.count():
            return
        for r in recipes():
            if r.get("plan") and (r.get("list") or 0) > 0 and r.get("next", 0) <= now:  # below 0 it is out of Plex for now
                change = run_recipe(r, now)
                with write_lock:
                    store.set("recipes", json.dumps([{**x, **change} if x["id"] == r["id"] and x.get("plan") == r["plan"] else x for x in recipes()]))

    def recipes():
        return json.loads(store.get("recipes", "[]"))

    @app.get("/api/recipes")
    def show_recipes():
        return jsonify(recipes=recipes())

    @app.post("/api/recipes")
    def save_recipe():
        data = body()
        name, mix = str(data.get("name") or "").strip()[:100], data.get("mix")
        if not name or not isinstance(mix, dict) or len(json.dumps(mix)) > 50000:
            raise ValueError("Expected a recipe with a name")
        with write_lock:
            rows = recipes()
            old = next((r for r in rows if r["id"] == data.get("id")), {})
            new = {**old, "id": data["id"] if type(data.get("id")) is int else max((r["id"] for r in rows), default=0) + 1, "name": name, "mix": mix,
                   "list": data["list"] if type(data.get("list")) is int else None}
            rows = [new if r["id"] == new["id"] else r for r in rows] if any(r["id"] == new["id"] for r in rows) else [*rows, new]
            if len(rows) > 50:
                raise ValueError("That is a lot of recipes. Delete one first.")
            store.set("recipes", json.dumps(rows))
        return jsonify(recipes=rows)

    @app.post("/api/recipes/<int:number>/plan")
    def plan_recipe(number):
        """Refresh a recipe's playlist every day, week or month, or stop doing that."""
        plan = surprise.check_plan(body().get("plan"))
        with write_lock:
            rows = recipes()
            r = next((r for r in rows if r["id"] == number), None)
            if not r or plan and not r["list"]:
                raise ValueError("Make a playlist from this recipe first.")
            r.update(plan=plan, next=surprise.next_time(plan, int(time.time())) if plan else None, last=None)
            store.set("recipes", json.dumps(rows))
        return jsonify(recipes=rows)

    @app.delete("/api/recipes/<int:number>")
    def delete_recipe(number):
        with write_lock:
            rows = [r for r in recipes() if r["id"] != number]
            store.set("recipes", json.dumps(rows))
        return jsonify(recipes=rows)

    # --- recently deleted --------------------------------------------------

    @app.get("/api/trash")
    def trash():
        return jsonify(trash=[{"id": t["id"], "deleted": t["deleted"], "kind": t["kind"],
                               "title": t["title"], "count": len(t["items"])} for t in store.trash_all()])

    def belongs(kind, key, old):
        """Give a list that came back its missing titles, its kept lists and its folder."""
        if old.get("saved"):
            store.saved_put(kind, key, old["saved"]["name"], old.get("section"), old["saved"]["rows"])
            if old["saved"].get("source"):
                store.set_source(kind, key, *(old["saved"]["source"][f] for f in ("tmdb", "at", "news")))
        for number in {c["id"] for c in store.charts()} & set(old.get("charts") or []):
            store.chart_use(number, kind, key)
        if old.get("folder") is not None:
            store.place(kind, key, folder_of(old))

    @app.post("/api/trash/<int:trash_id>/restore")
    def restore(trash_id):
        with write_lock:
            old = store.trash_get(trash_id)
            if not old:
                raise ValueError("That has already been restored.")
            if old["kind"] == "kept":
                key = store.chart_put(None, old["title"], old["link"], old["at"], old["ranked"], old["tmdb"], old["items"], old["folder"])
                store.trash_drop(trash_id)
                return jsonify(kind="kept", key=key, missing=0)
            kind = old["kind"]
            if old.get("resting"):
                key = -store.rest_add(*old["resting"])
                store.trash_drop(trash_id)
                belongs(kind, key, old)
                return jsonify(kind=kind, key=key, missing=0)
            keys = plex().existing(old["items"])
            title = old["title"]
            while kind == "collection" and plex().name_taken(old["section"], title):
                title += " (restored)"
            key = plex().create(kind, title, keys, old.get("section"), old.get("subtype"))
            store.trash_drop(trash_id)
            if old.get("pinned"):
                set_pin(kind, key, True)
            belongs(kind, key, old)
            if old["summary"]:
                plex().edit(kind, key, summary=old["summary"])
            if old.get("sort") == 2:
                plex().keep_order(key, keys)
            elif old.get("sort"):
                plex().set_sort(key, old["sort"])
        return jsonify(kind=kind, key=key, missing=len(old["items"]) - len(keys))

    app.sync, app.check_episodes, app.check_offers, app.run_recipes = sync, check_episodes, check_offers, run_recipes
    return app
