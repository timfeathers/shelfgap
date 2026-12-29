"""The password for Shelfgap itself. This has nothing to do with the Plex sign-in."""
import hashlib
import hmac
import secrets
import threading
import time

from werkzeug.security import check_password_hash, generate_password_hash

SHORTEST = 8
TRIES, PERIOD = 10, 300  # wrong passwords allowed from one address in five minutes


class Auth:
    """fixed is a password from the settings file, "" for none needed, or None to let people choose in the app."""

    def __init__(self, store, fixed):
        self.store, self.fixed = store, fixed
        self.wrong, self.lock = {}, threading.Lock()
        if not store.get("session_secret"):
            store.set("session_secret", secrets.token_hex(32))
        # Copies from before there was a password page keep working without one until the owner sets one.
        if fixed is None and not store.get("password") and store.get("open") is None and store.get("token"):
            store.set("open", "1")

    @property
    def secret(self):
        return self.store.get("session_secret")

    def state(self):
        if self.fixed is not None:
            return "fixed" if self.fixed else "open"
        if self.store.get("password"):
            return "set"
        return "open" if self.store.get("open") == "1" else "new"

    def stamp(self):
        """Goes in the session cookie. It changes with the password, which signs everyone else out."""
        known = self.fixed or self.store.get("password") or ""
        return hmac.new(self.secret.encode(), known.encode(), hashlib.sha256).hexdigest()

    def allowed(self, session):
        return self.state() == "open" or hmac.compare_digest(str(session.get("stamp", "")), self.stamp()) and self.state() != "new"

    def check(self, password, who):
        now = time.time()
        with self.lock:
            recent = [t for t in self.wrong.get(who, []) if now - t < PERIOD]
            if len(recent) >= TRIES:
                raise ValueError("Too many wrong passwords. Wait five minutes and try again.")
            # Counted before the slow check, so many tries at once don't slip through.
            self.wrong[who] = [*recent, now]
        if self.fixed:
            right = hmac.compare_digest(password.encode(), self.fixed.encode())
        else:
            right = check_password_hash(self.store.get("password") or "", password)
        if not right:
            raise ValueError("That password isn't right.")
        with self.lock:
            self.wrong.pop(who, None)

    def choose(self, password):
        """Set a new password, or go without one if it is empty."""
        if password and len(password) < SHORTEST:
            raise ValueError(f"Use at least {SHORTEST} characters.")
        self.store.set("open", "" if password else "1")
        self.store.set("password", generate_password_hash(password) if password else "")
