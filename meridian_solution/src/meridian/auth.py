"""Pipeline 7: authentication and authorisation.

* Credential: per-user bearer token (256-bit random). Only its SHA-256 is stored; the token is shown once, at creation.
  Tokens can be revoked, can expire and can be rotated. This is a static secret, not SSO or MFA: enterprise identity is DEP-10.
* Identity comes only from the token. A request body may not claim to be someone else.
* Every /api route needs a token except PUBLIC. A write route with no entry in POLICY is denied (fail closed).
* Users live in governance/users.json and are managed with the CLI below. There is no remote user-management endpoint,
  so no request can create or elevate a user.

CLI:  python -m meridian.auth add --id u-rao --name "Dr Rao" --roles MRM
      python -m meridian.auth list | revoke --id u-rao | rotate --id u-rao | seed-demo
"""
import argparse, hashlib, hmac, json, os, re, secrets, sys, time, datetime as dt
from dataclasses import dataclass
from pathlib import Path
from .db import ROOT

TOKEN_PREFIX = "mer_"
ROLES = {"MRM", "DEVELOPER", "UNDERWRITER", "FRAUD_ANALYST", "MERCHANT_OPS", "ATM_PLANNER", "DATA_ENG", "CFO", "OPS_LEAD", "PROGRAMME_LEAD", "SERVICE"}
ID_RE, DEP_RE = re.compile(r"^[a-z][a-z0-9._-]{2,30}$"), re.compile(r"^DEP-\d\d$")
MAX_FAILS, WINDOW_S = 10, 60

PUBLIC = {("GET", "/api/health"), ("GET", "/api/auth/status")}
ANY = ("*",)                                     # any authenticated caller
OWNER = ("PROGRAMME_LEAD", "@OWNER")             # programme lead, or the person who owns the dependency in the register
HITL = ("UNDERWRITER",)
OPS = ("OPS_LEAD", "MRM", "PROGRAMME_LEAD")      # run monitoring now, acknowledge alerts, test the channel
POLICY = {
 ("POST", "/api/scf/gate-check"): ANY, ("POST", "/api/scf/score"): ANY, ("POST", "/api/fraud/score"): ANY, ("POST", "/api/extract"): ANY,
 ("POST", "/api/scf/submit"): ("UNDERWRITER", "SERVICE"),
 ("POST", "/api/fraud/authorize"): ("FRAUD_ANALYST", "SERVICE"), ("POST", "/api/fraud/outcome"): ("FRAUD_ANALYST",),
 ("POST", "/api/merchant/contract"): ("MERCHANT_OPS", "SERVICE"), ("POST", "/api/merchant/event"): ("MERCHANT_OPS", "SERVICE"),
 ("POST", "/api/merchant/transaction"): ("MERCHANT_OPS", "SERVICE"), ("POST", "/api/merchant/cancel"): ("MERCHANT_OPS", "SERVICE"),
 ("POST", "/api/atm/balances"): ("ATM_PLANNER", "DATA_ENG", "SERVICE"), ("POST", "/api/atm/replan"): ("ATM_PLANNER",),
 ("POST", "/api/atm/execution"): ("ATM_PLANNER", "DATA_ENG", "SERVICE"), ("POST", "/api/atm/route-actual"): ("ATM_PLANNER", "DATA_ENG", "SERVICE"),
 ("POST", "/api/atm/stockout"): ("ATM_PLANNER", "DATA_ENG", "SERVICE"),
 ("POST", "/api/hitl/{case_id}/resolve"): HITL,
 ("POST", "/api/governance/models/{model_id}/decision"): ("MRM", "DEVELOPER"),     # MRM-only transitions are enforced again in mrm.decide
 ("POST", "/api/governance/models/{model_id}/rollback"): ("MRM",),
 ("POST", "/api/governance/incidents"): ("MRM", "OPS_LEAD", "FRAUD_ANALYST", "UNDERWRITER", "ATM_PLANNER"),
 ("POST", "/api/governance/incidents/{incident_id}/fallback"): ("OPS_LEAD", "MRM"),
 ("POST", "/api/governance/incidents/{incident_id}/resolve"): ("OPS_LEAD", "MRM"),
 ("POST", "/api/ops/run-now"): OPS, ("POST", "/api/ops/alerts/{alert_id}/ack"): OPS, ("POST", "/api/ops/channel-test"): OPS,
 ("POST", "/api/roadmap/dependencies/{dep_id}/due"): OWNER, ("POST", "/api/roadmap/dependencies/{dep_id}/close"): OWNER,
}

class AuthError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message); self.status, self.code, self.message = status, code, message

@dataclass(frozen=True)
class Identity:
    user_id: str; name: str; roles: tuple; owns: tuple = (); kind: str = "person"
    @property
    def label(self): return f"{self.name} ({self.user_id})"
    def public(self): return {"user_id": self.user_id, "name": self.name, "roles": list(self.roles), "owns": list(self.owns), "kind": self.kind}

# ---------------------------------------------------------------- user store
def users_path():
    return Path(os.environ.get("MERIDIAN_USERS_FILE") or ROOT / "governance" / "users.json")

_cache = {"key": None, "users": []}

def load_users():
    env = os.environ.get("MERIDIAN_USERS_JSON")
    if env:                                       # hosted: read-only, set in the deployment's environment (token hashes only, never tokens)
        if _cache["key"] != ("env", env):
            try: users = json.loads(env).get("users", [])
            except (ValueError, AttributeError): users = []      # malformed: nobody can sign in, which is the safe failure
            _cache.update(key=("env", env), users=users)
        return _cache["users"]
    p = users_path()
    try:
        key = (str(p), p.stat().st_mtime_ns)
    except FileNotFoundError:
        _cache.update(key=None, users=[]); return []
    if _cache["key"] != key:
        _cache.update(key=key, users=json.loads(p.read_text(encoding="utf-8")).get("users", []))
    return _cache["users"]

def _save(users):
    p = users_path(); p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps({"users": users}, indent=1), encoding="utf-8")
    try: os.chmod(tmp, 0o600)
    except OSError: pass
    os.replace(tmp, p); _cache["key"] = None

def _hash(token): return hashlib.sha256(token.encode("utf-8")).hexdigest()
def _new_token(): return TOKEN_PREFIX + secrets.token_urlsafe(32)

def validate_roles(roles, owns=()):
    roles = sorted(set(roles))
    bad = [r for r in roles if r not in ROLES]
    if not roles or bad:
        raise ValueError(f"roles must be a non-empty subset of {sorted(ROLES)}" + (f"; unknown: {bad}" if bad else ""))
    if {"MRM", "DEVELOPER"} <= set(roles):
        raise ValueError("MRM and DEVELOPER cannot be held by one user: the validator must be independent of the developer")
    if "SERVICE" in roles and len(roles) > 1:
        raise ValueError("a SERVICE account holds only SERVICE: machines do not make human decisions")
    if [o for o in owns if not DEP_RE.match(o)]:
        raise ValueError("owns must be dependency ids such as DEP-01")
    return roles

def add_user(user_id, name, roles, owns=(), expires_days=None):
    """Create a user and return the token. The token is not stored and cannot be shown again."""
    if not ID_RE.match(user_id or ""):
        raise ValueError("user id must be 3-31 chars: lowercase letters, digits, dot, dash, underscore, starting with a letter")
    if not (name or "").strip() or len(name) > 80:
        raise ValueError("a name of 1-80 characters is required")
    roles = validate_roles(roles, owns)
    users = list(load_users())
    if any(u["user_id"] == user_id for u in users):
        raise ValueError(f"{user_id} already exists; use rotate to replace its token")
    token = _new_token()
    now = dt.datetime.now(dt.timezone.utc)
    users.append({"user_id": user_id, "name": name.strip(), "roles": roles, "owns": sorted(set(owns)), "token_sha256": _hash(token), "created_at": now.isoformat(),
                  "expires_at": (now + dt.timedelta(days=expires_days)).isoformat() if expires_days else None, "revoked": False})
    _save(users); return token

def _mutate(user_id, fn):
    users = list(load_users()); u = next((x for x in users if x["user_id"] == user_id), None)
    if not u:
        raise ValueError(f"no such user: {user_id}")
    fn(u); _save(users)

def revoke(user_id): _mutate(user_id, lambda u: u.update(revoked=True))

def rotate(user_id, expires_days=None):
    token = _new_token()
    def f(u):
        u.update(token_sha256=_hash(token), revoked=False, rotated_at=dt.datetime.now(dt.timezone.utc).isoformat())
        if expires_days: u["expires_at"] = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=expires_days)).isoformat()
    _mutate(user_id, f); return token

# ---------------------------------------------------------------- verification and throttle
class Throttle:
    def __init__(self): self.fails = {}
    def blocked(self, key, now=None):
        now = now or time.monotonic(); xs = [t for t in self.fails.get(key, []) if now - t < WINDOW_S]; self.fails[key] = xs
        return len(xs) >= MAX_FAILS
    def fail(self, key, now=None): self.fails.setdefault(key, []).append(now or time.monotonic())
    def reset(self): self.fails.clear()
THROTTLE = Throttle()

def verify(token, now=None):
    """Return an Identity, or raise AuthError. Every failure looks the same to the caller; the reason is for the audit log."""
    h = _hash(token or "")
    found = None
    for u in load_users():                                   # compare against every user: no early exit on a match
        if hmac.compare_digest(h, u["token_sha256"]): found = u
    now = now or dt.datetime.now(dt.timezone.utc)
    reason = None
    if not found: reason = "UNKNOWN_TOKEN"
    elif found.get("revoked"): reason = "REVOKED"
    elif found.get("expires_at") and dt.datetime.fromisoformat(found["expires_at"]) <= now: reason = "EXPIRED"
    if reason:
        e = AuthError(401, "AUTH_INVALID", "Invalid, revoked or expired token"); e.reason = reason; raise e
    return Identity(found["user_id"], found["name"], tuple(found["roles"]), tuple(found.get("owns", [])), "service" if "SERVICE" in found["roles"] else "person")

def bearer(header):
    if not header or not header.lower().startswith("bearer "):
        return None
    return header[7:].strip() or None

def required_roles(method, route_path):
    """Roles allowed to call a route; None means a write route with no policy (denied)."""
    if method in ("GET", "HEAD"):
        return ANY
    return POLICY.get((method, route_path))

def check_roles(identity, allowed, path_params=None):
    """Return the role the caller acts in, or raise 403."""
    if allowed == ANY:
        return identity.roles[0]
    for r in allowed:
        if r == "@OWNER":
            if (path_params or {}).get("dep_id") in identity.owns:
                return "OWNER"
        elif r in identity.roles:
            return r
    raise AuthError(403, "ROLE_NOT_PERMITTED", "Your account is not permitted to do this")

def claim_ok(identity, claimed):
    """A body field naming the actor is optional; if present it must be the authenticated user."""
    return claimed in (None, "", identity.user_id, identity.name, identity.label)

# ---------------------------------------------------------------- CLI
def _cli(argv=None):
    ap = argparse.ArgumentParser(prog="meridian.auth", description="Manage Meridian API users. Tokens are shown once.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("--id", required=True); a.add_argument("--name", required=True); a.add_argument("--roles", required=True, help="comma separated: " + ",".join(sorted(ROLES)))
    a.add_argument("--owns", default="", help="dependency ids this person may date and close, e.g. DEP-01,DEP-04"); a.add_argument("--expires-days", type=int)
    sub.add_parser("list"); r = sub.add_parser("revoke"); r.add_argument("--id", required=True)
    t = sub.add_parser("rotate"); t.add_argument("--id", required=True); t.add_argument("--expires-days", type=int)
    sub.add_parser("seed-demo")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "add":
            tok = add_user(args.id, args.name, [x for x in args.roles.split(",") if x], [x for x in args.owns.split(",") if x], args.expires_days)
            print(f"Created {args.id}. Token (shown once, store it now):\n{tok}")
        elif args.cmd == "list":
            for u in load_users():
                print(f"{u['user_id']:<18} {','.join(u['roles']):<24} owns={','.join(u.get('owns', [])) or '-':<16} expires={u.get('expires_at') or 'never'} {'REVOKED' if u.get('revoked') else ''}")
            print(f"{len(load_users())} user(s) in {users_path()}")
        elif args.cmd == "revoke": revoke(args.id); print(f"Revoked {args.id}.")
        elif args.cmd == "rotate": print(f"Rotated {args.id}. New token (shown once):\n{rotate(args.id, args.expires_days)}")
        elif args.cmd == "seed-demo":
            if load_users():
                raise ValueError("users already exist; refusing to seed demo accounts over a real user list")
            print("LOCAL DEMO ONLY. One account per role, 7-day expiry. Tokens are shown once.\n")
            for role in sorted(ROLES - {"SERVICE"}):
                print(f"{'demo-' + role.lower().replace('_', '-'):<26} {add_user('demo-' + role.lower().replace('_', '-'), 'Demo ' + role.replace('_', ' ').title(), [role], [], 7)}")
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr); return 1
    return 0

if __name__ == "__main__":
    sys.exit(_cli())
