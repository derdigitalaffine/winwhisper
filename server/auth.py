"""Host-managed individual credentials. No plaintext user tokens stored by gateway."""
import argparse
import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

SCOPES = frozenset(("models:read", "jobs:submit", "jobs:read", "jobs:cancel", "jobs:delete"))
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{1,256}")
OWNER_RE = re.compile(r"[a-f0-9]{32}")
LABEL_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")
MAX_KEYS = 256


@dataclass(frozen=True)
class Principal:
    owner: str
    scopes: frozenset


def read_registry(path):
    if path is None:
        return []
    path = Path(path)
    # A configured registry must exist; corruption fails closed.
    with path.open(encoding="utf-8") as file:
        raw = file.read(512 * 1024 + 1)
    if len(raw) > 512 * 1024:
        raise ValueError("registry too large")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("keys"), list):
        raise ValueError("invalid registry")
    keys = data["keys"]
    if len(keys) > MAX_KEYS:
        raise ValueError("too many keys")
    ids, digests = set(), set()
    for row in keys:
        if (not isinstance(row, dict) or not OWNER_RE.fullmatch(row["id"])
                or not OWNER_RE.fullmatch(row["owner"]) or not LABEL_RE.fullmatch(row["label"])
                or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])
                or type(row["expires_at"]) is not int or type(row["revoked"]) is not bool
                or not isinstance(row["scopes"], list) or not row["scopes"]
                or not set(row["scopes"]) <= SCOPES or row["id"] in ids or row["sha256"] in digests):
            raise ValueError("invalid credential")
        ids.add(row["id"])
        digests.add(row["sha256"])
    return keys


class Auth:
    def __init__(self, local_hash, registry=None, clock=time.time):
        self.local_hash = local_hash
        self.registry = registry
        self.clock = clock

    def authenticate(self, token):
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
            return None
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        # The existing bootstrap credential owns legacy jobs. No global access.
        # Also validate registry for the local credential if one is configured.
        keys = read_registry(self.registry)
        if hmac.compare_digest(digest, self.local_hash):
            return Principal("local", SCOPES)
        for key in keys:
            if (hmac.compare_digest(digest, key["sha256"]) and not key["revoked"]
                    and key["expires_at"] > self.clock()):
                return Principal(key["owner"], frozenset(key["scopes"]))
        return None


def write_registry(path, rows):
    path = Path(path)
    fd, temp = tempfile.mkstemp(prefix=".keys-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump({"version": 1, "keys": rows}, file)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
        fd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        Path(temp).unlink(missing_ok=True)


def manage(path, action, label=None, scopes=None, days=30, key_id=None):
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("registry may not be a symlink")
    with (path.parent / "registry.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = read_registry(path)
        if action == "list":
            return [{k: v for k, v in row.items() if k != "sha256"} for row in rows]
        old = next((row for row in rows if row["id"] == key_id), None)
        if action == "revoke":
            if old is None:
                raise ValueError("unknown key")
            old["revoked"] = True
            write_registry(path, rows)
            return {"revoked": key_id}
        if action == "rotate":
            if old is None or old["revoked"]:
                raise ValueError("unknown or revoked key")
            label, scopes = old["label"], old["scopes"]
        if action not in ("issue", "rotate") or not LABEL_RE.fullmatch(label or ""):
            raise ValueError("invalid action or label")
        if not scopes or not set(scopes) <= SCOPES or not 1 <= days <= 365:
            raise ValueError("invalid scopes or validity (1–365 days)")
        if len(rows) >= MAX_KEYS:
            # Remove only already revoked/expired credential records; owner IDs
            # remain on jobs, never reassigned to a new principal.
            rows = [row for row in rows if not row["revoked"] and row["expires_at"] > time.time()]
        if len(rows) >= MAX_KEYS:
            raise ValueError("key limit reached")
        token = secrets.token_urlsafe(32)
        row = {"id": uuid.uuid4().hex, "owner": old["owner"] if action == "rotate" else uuid.uuid4().hex,
               "label": label, "sha256": hashlib.sha256(token.encode()).hexdigest(),
               "scopes": sorted(set(scopes)), "expires_at": int(time.time()) + days * 86400, "revoked": False}
        if action == "rotate":
            old["revoked"] = True
        rows.append(row)
        write_registry(path, rows)
        return {"id": row["id"], "owner": row["owner"], "label": label, "token": token,
                "expires_at": row["expires_at"], "scopes": row["scopes"]}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="WinWhisper token administration (host only)")
    sub = parser.add_subparsers(dest="action", required=True)
    issue = sub.add_parser("issue")
    issue.add_argument("label")
    issue.add_argument("--scopes", default=",".join(sorted(SCOPES)))
    issue.add_argument("--days", type=int, default=30)
    rotate = sub.add_parser("rotate")
    rotate.add_argument("key_id")
    rotate.add_argument("--days", type=int, default=30)
    revoke = sub.add_parser("revoke")
    revoke.add_argument("key_id")
    sub.add_parser("list")
    args = parser.parse_args()
    path = Path(".state/auth/keys.json")
    try:
        result = manage(path, args.action, getattr(args, "label", None),
                        getattr(args, "scopes", "").split(","), getattr(args, "days", 30),
                        getattr(args, "key_id", None))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, "Token-Verwaltung fehlgeschlagen: " + type(exc).__name__ + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
