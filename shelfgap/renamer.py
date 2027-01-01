"""The optional renaming add-on: a second container that gives media files and folders another name.

It is the only part of Shelfgap that can change the media drives, so it is kept small, has no network, and imports nothing
else from the app. All it can do is rename within one drive, make a folder, remove a folder that is empty, and write a new
text file called "Old names". It never puts a file over another, and the only file it ever removes is such a text file of its
own, when a batch is put back and nobody changed the text. Each step is written down before it is taken, so everything can be put
back, also after the power went out halfway.

    python -I renamer.py FOLDER      FOLDER holds the socket that the app talks to, and the notes.
"""
import ctypes
import errno
import json
import os
import re
import socketserver
import stat
import sys
import threading
import time

ROOT = os.environ.get("DRIVES_DIR", "/drives")
MOST = 16 * 1024 * 1024
NOREPLACE = 1
NOTE = re.compile(r"Old names(?: \d{1,4})?\.txt")
ID = re.compile(r"\d{1,12}")


class No(Exception):
    """A reason not to do something, to show as it is."""


def place(path):
    """Where a path of the server is in here. Only plain paths on the drives will do."""
    if not isinstance(path, str) or not path.startswith("/") or os.path.normpath(path) != path or path.startswith("//") or re.search(r"[\x00-\x1f]", path):
        raise No("That isn't a path Shelfgap can use.")
    if any(len(os.fsencode(p)) > 255 for p in path.split("/")):
        raise No("The new name is too long.")
    here = ROOT + path
    if os.path.realpath(os.path.dirname(here)) != os.path.realpath(ROOT) + os.path.dirname(path).rstrip("/"):
        raise No("Part of the path is a link to another place.")
    return here


def move(a, b):
    """Rename, but never over something that is there."""
    a, b = place(a), place(b)
    if not os.path.lexists(a):
        raise No("The file or folder isn't there any more.")
    if os.path.ismount(a):
        raise No("That is a whole drive.")
    if not os.path.isdir(a) and os.path.splitext(a)[1].lower() != os.path.splitext(b)[1].lower():
        raise No("That would change the type of a file.")
    if os.path.lexists(b):
        if a.lower() != b.lower() or not os.path.samefile(a, b):  # some drives don't tell capitals apart
            raise No("There already is a file or folder with the new name.")
        return os.rename(a, b)
    libc = ctypes.CDLL(None, use_errno=True)
    if hasattr(libc, "renameat2"):
        if libc.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), NOREPLACE) == 0:
            return None
        e = ctypes.get_errno()
        if e == errno.EEXIST:
            raise No("There already is a file or folder with the new name.")
        if e not in (errno.EINVAL, errno.ENOSYS):  # these say that this drive doesn't know the safe way
            raise OSError(e, os.strerror(e))
    os.rename(a, b)


def make(path, like=None):
    here = place(path)
    if os.path.isdir(here):
        return
    s = os.stat(os.path.dirname(here))
    mode, uid, gid = like or (stat.S_IMODE(s.st_mode), s.st_uid, s.st_gid)
    os.mkdir(here)
    try:  # the same owner as the folder it is in, so Plex and others can still use it
        os.chown(here, uid, gid)
        os.chmod(here, mode)
    except OSError:  # some drives have no owners
        pass


def write(path, text):
    """A new text file with the old names."""
    here = place(path)
    if not isinstance(text, str) or not NOTE.fullmatch(os.path.basename(path)):
        raise No("Shelfgap can't do that.")
    s = os.stat(os.path.dirname(here))
    try:
        f = os.open(here, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        raise No("There already is a text file with the old names.")
    try:
        with open(f, "wb") as out:
            out.write(text.encode())
            out.flush()
            os.fsync(out.fileno())
    except OSError:
        os.unlink(here)
        raise
    try:
        os.chown(here, s.st_uid, s.st_gid)
        os.chmod(here, stat.S_IMODE(s.st_mode) & 0o666)
    except OSError:  # some drives have no owners
        pass


def unwrite(path, text):
    """Take that text file away again, unless someone changed it."""
    here = place(path)
    if not NOTE.fullmatch(os.path.basename(path)) or not os.path.lexists(here) or not stat.S_ISREG(os.lstat(here).st_mode):
        return
    with open(here, "rb") as f:
        is_ours = text.encode().startswith(f.read(MOST))  # half of it, if the power went out
    if is_ours:
        os.unlink(here)


class Notes:
    """What was done, one file for each batch, one line for each step."""
    def __init__(self, folder):
        self.folder, self.lock = folder, threading.Lock()

    def path(self, batch):
        if not ID.fullmatch(str(batch)):
            raise No("There is no such batch.")
        return os.path.join(self.folder, f"batch-{batch}.jsonl")

    def write(self, batch, **line):
        with open(self.path(batch), "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def read(self, batch, new=False):
        """The titles of a batch that aren't undone, as {key: [steps]}."""
        titles = {}
        try:
            with open(self.path(batch), encoding="utf-8") as f:
                for line in f:
                    try:
                        x = json.loads(line)
                    except ValueError:  # the power went out while this was written, so the step wasn't taken
                        continue
                    if "step" in x:
                        titles.setdefault(x["key"], []).append(x["step"])
                    elif x.get("refused"):  # the last step wasn't taken
                        titles[x["key"]].pop()
                    elif x.get("undone"):
                        titles.pop(x["key"], None)
        except FileNotFoundError:
            if not new:
                raise No("There are no notes of that batch.")
        return titles


def back(steps):
    """Undo steps, the last one first. It works out from the drive how far things got, so it can be run again."""
    for kind, *step in reversed(steps):
        if kind == "move":
            a, b = step
            here, there = os.path.lexists(place(b)), os.path.lexists(place(a))
            if here and there and not (a.lower() == b.lower() and os.path.samefile(place(a), place(b))):
                raise No("The old name is in use again: " + a)
            if here:
                move(b, a)
            elif not there:
                raise No("This isn't there any more: " + b)
        elif kind == "make":
            try:
                os.rmdir(place(step[0]))
            except OSError:  # something else is in it now, or it's gone
                pass
        elif kind == "note":
            if os.path.isdir(os.path.dirname(ROOT + step[0])):
                unwrite(*step)
        elif kind == "drop" and not os.path.isdir(place(step[0])):
            make(step[0], step[1:])


def run(notes, batch, key, steps):
    """Take the steps for one title, or none of them."""
    if key in notes.read(batch, new=True):
        raise No("That was done already.")
    taken, busy = [], False
    try:
        for kind, *step in steps:
            busy = False
            if kind == "move" and len(step) == 2:
                place(step[0]), place(step[1])
                note = ["move", *step]
            elif kind == "make" and len(step) == 1:
                if os.path.isdir(place(step[0])):
                    continue
                note = ["make", step[0]]
            elif kind == "drop" and len(step) == 1:
                here = place(step[0])
                if os.path.ismount(here) or not os.path.isdir(here) or os.listdir(here):
                    continue
                s = os.stat(here)
                note = ["drop", step[0], stat.S_IMODE(s.st_mode), s.st_uid, s.st_gid]
            elif kind == "note" and len(step) == 2:
                if os.path.lexists(place(step[0])):
                    raise No("There already is a text file with the old names.")
                note = ["note", *step]
            else:
                raise No("Shelfgap can't do that.")
            notes.write(batch, key=key, step=note, at=int(time.time()))
            taken.append(note)
            busy = True
            if kind == "move":
                move(*step)
            elif kind == "make":
                make(step[0])
            elif kind == "note":
                write(*step)
            else:
                os.rmdir(place(step[0]))
    except (No, OSError) as e:
        why = _words(e)
        try:
            if busy:  # the last one was written down, but not taken
                notes.write(batch, key=key, refused=True)
                taken.pop()
            back(taken)
        except (No, OSError) as e2:
            return {"ok": False, "error": why, "stuck": _words(e2)}
        notes.write(batch, key=key, undone=True)
        return {"ok": False, "error": why}
    return {"ok": True}


def undo(notes, batch, key):
    steps = notes.read(batch, new=True).get(key)
    if not steps:
        return {"ok": True, "nothing": True}
    try:
        back(steps)
    except (No, OSError) as e:
        return {"ok": False, "error": _words(e)}
    notes.write(batch, key=key, undone=True)
    return {"ok": True}


def _words(e):
    if isinstance(e, No):
        return str(e)
    return {errno.EACCES: "The drive doesn't allow it.", errno.EPERM: "The drive doesn't allow it.", errno.EROFS: "The drive can only be read.",
            errno.ENOSPC: "The drive is full.", errno.EXDEV: "The new place is on another drive.", errno.ENAMETOOLONG: "The new name is too long.",
            errno.EIO: "The drive gave an error."}.get(e.errno, f"The drive answered: {e.strerror}.")


def answer(notes, ask):
    op = ask.get("op")
    if op == "hello":
        can = {}
        for p in ask.get("paths", []):
            try:
                here = place(p)
                can[p] = os.path.isdir(here) and not os.statvfs(here).f_flag & os.ST_RDONLY and os.access(here, os.W_OK)
            except (No, OSError):
                can[p] = False
        return {"ok": True, "can": can}
    key = ask.get("key")
    if type(key) is not int:
        raise No("Shelfgap can't do that.")
    notes.path(ask.get("batch"))
    if op == "run":
        return run(notes, ask["batch"], key, ask.get("steps") or [])
    if op == "undo":
        return undo(notes, ask["batch"], key)
    raise No("Shelfgap can't do that.")


def serve(folder):
    notes = Notes(folder)

    class Handler(socketserver.StreamRequestHandler):
        timeout = 30

        def handle(self):
            try:
                line = self.rfile.readline(MOST + 1)
                if len(line) > MOST or not line.endswith(b"\n"):
                    raise No("That is too much at once.")
                with notes.lock:
                    out = answer(notes, json.loads(line))
            except No as e:
                out = {"ok": False, "error": str(e)}
            except Exception as e:
                print(f"{type(e).__name__}: {e}", file=sys.stderr, flush=True)
                out = {"ok": False, "error": f"The add-on for renaming failed ({type(e).__name__})."}
            self.wfile.write(json.dumps(out).encode() + b"\n")

    path = os.path.join(folder, "socket")
    if os.path.lexists(path):
        os.unlink(path)

    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True
    server = Server(path, Handler)
    os.chmod(path, 0o666)  # only containers that share the folder can reach it
    return server


if __name__ == "__main__":
    os.umask(0o077)
    serve(sys.argv[1]).serve_forever()
