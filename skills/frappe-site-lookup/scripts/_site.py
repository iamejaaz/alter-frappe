"""Shared by the scripts beside it: find the bench and site, start Frappe read only, act as one user."""

import argparse
import contextlib
import json
import os
import re
import sys
import warnings


# values never printed
TEXT_FIELDS = {"Data", "Small Text", "Text", "Long Text", "Code"}
SECRET_NAMES = {
    "access_token", "refresh_token", "client_secret", "api_secret", "reset_password_key",
    "authorization_code", "indexing_refresh_token", "indexing_authorization_code",
}  # fmt: skip
SECRET_FIELDS = {
    ("Document Share Key", "key"),
    ("User Invitation", "key"),
    ("Flow Session", "guest_token"),
    ("Flow Session", "chat_token"),
    ("Web Form Request", "key"),
    ("Google Settings", "api_key"),
    ("Notification Webhook URL", "webhook_url"),
    ("Slack Webhook URL", "webhook_url"),
    ("Webhook Header", "value"),
    ("Webhook Request Log", "headers"),
}


class Stop(Exception):
    """An error the reader can act on. Printed without a traceback."""


def parser(description, epilog=None):
    p = argparse.ArgumentParser(
        description=description, epilog=epilog, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    return p


def add_site_options(p, user_help=None, user_required=False):
    p.add_argument("--bench", help="bench folder, the one with apps/ and sites/ (default: found from the current folder)")
    p.add_argument("--site", help="site name (default: the current folder's site, else the bench's default site)")
    if user_help:
        p.add_argument("--user", required=user_required, help=user_help)


def find_bench(given):
    start = os.path.realpath(os.path.expanduser(given or os.getcwd()))
    folder = start
    while True:
        if os.path.isdir(os.path.join(folder, "apps", "frappe")) and os.path.isdir(os.path.join(folder, "sites")):
            return folder
        parent = os.path.dirname(folder)
        if given or parent == folder:
            raise Stop(f"{start} is not {'' if given else 'inside '}a bench (no apps/frappe and sites/). Pass --bench.")
        folder = parent


def find_site(bench, given, start):
    sites = os.path.join(bench, "sites")
    names = sorted(d for d in os.listdir(sites) if os.path.isfile(os.path.join(sites, d, "site_config.json")))
    if given:
        if given not in names:
            raise Stop(f"No site {given} on this bench. Sites: {', '.join(names) or 'none'}")
        return given
    inside = os.path.relpath(start, sites).split(os.sep)[0]
    if inside in names:
        return inside
    with contextlib.suppress(OSError):
        with open(os.path.join(sites, "currentsite.txt")) as f:
            if (name := f.read().strip()) in names:
                return name
    with contextlib.suppress(OSError, ValueError):
        with open(os.path.join(sites, "common_site_config.json")) as f:
            if (name := json.load(f).get("default_site")) in names:
                return name
    if len(names) == 1:
        return names[0]
    raise Stop(f"Which site? Pass --site, one of: {', '.join(names) or 'none found'}")


def use_bench_python(bench):
    env = os.path.join(bench, "env")
    python = os.path.join(env, "bin", "python")
    if os.path.realpath(sys.prefix) == os.path.realpath(env):
        return
    if not os.path.exists(python):
        raise Stop(f"No Python at {python}. Is the bench set up?")
    os.execv(python, [python, os.path.realpath(sys.argv[0]), *sys.argv[1:]])


@contextlib.contextmanager
def site(args):
    """Yields frappe, connected as --user in a read only transaction. Nothing is ever committed."""
    start = os.path.realpath(os.getcwd())
    bench = find_bench(args.bench)
    name = find_site(bench, args.site, start)
    use_bench_python(bench)

    here = os.path.dirname(os.path.realpath(__file__))
    sys.path[:] = [p for p in sys.path if os.path.realpath(p or ".") != here]
    os.chdir(os.path.join(bench, "sites"))
    warnings.simplefilter("ignore")

    import frappe

    frappe.init(site=name, sites_path=".")
    try:
        try:
            frappe.connect()
            frappe.db.sql("select 1")
        except Exception as e:
            raise Stop(f"Cannot open the database of {name} ({type(e).__name__}). Is the database server running?") from None
        frappe.local.lang = "en"
        frappe.log_error = lambda *a, **k: None
        with read_only(frappe):
            set_user(frappe, getattr(args, "user", None) or "Administrator")
            print(f"Site {name}, Frappe {frappe.__version__}, as {label(frappe, frappe.session.user)}")
            yield frappe
    finally:
        frappe.destroy()


@contextlib.contextmanager
def read_only(frappe):
    def no_jobs(*args, **kwargs):
        raise Stop("This would start a background job. These scripts only read.")

    frappe.enqueue = no_jobs
    # a script report slower than 15 seconds flips itself to a prepared report from a second connection
    from frappe.core.doctype.report import report

    if hasattr(report, "enable_prepared_report"):
        report.enable_prepared_report = lambda *a, **k: None
    if hasattr(frappe.db, "read_only"):
        with frappe.db.read_only():
            yield
        return
    db = frappe.db
    scope = "SESSION TRANSACTION" if db.db_type == "mariadb" else "SESSION CHARACTERISTICS AS TRANSACTION"
    db.sql(f"SET {scope} READ ONLY")
    frappe.flags.read_only = True
    db.commit = lambda *a, **k: db.rollback()
    db.rollback()
    try:
        yield
    finally:
        db.rollback()


def set_user(frappe, user):
    # newer develop sites name users by an id, so the email is a second way to find one
    want = ["name", "enabled"]
    row = frappe.db.get_value("User", user, want, as_dict=True) or frappe.db.get_value(
        "User", {"email": user}, want, as_dict=True
    )
    if not row:
        raise Stop(f"No user {user} on this site.")
    if not row.enabled:
        print(f"Note: {row.name} is disabled and cannot log in.")
    frappe.set_user(row.name)
    frappe.local.lang = "en"


def label(frappe, user):
    email = frappe.db.get_value("User", user, "email")
    return user if user == "Administrator" or not email or email == user else f"{user} ({email})"


def get_meta(frappe, doctype):
    name = frappe.db.get_value("DocType", {"name": doctype}, "name")
    if not name:
        near = frappe.get_all("DocType", filters={"name": ["like", f"%{doctype}%"]}, pluck="name", limit=5)
        raise Stop(f"No DocType {doctype} on this site." + (f" Near: {', '.join(near)}" if near else " Try doctype.py find."))
    return frappe.get_meta(name)


def table_parents(frappe, child):
    """Every (DocType, table field) that holds rows of this child table, custom fields included."""
    where = {"fieldtype": ["in", ["Table", "Table MultiSelect"]], "options": child}
    rows = [(r.parent, r.fieldname) for r in frappe.get_all("DocField", filters=where, fields=["parent", "fieldname"])]
    rows += [(r.dt, r.fieldname) for r in frappe.get_all("Custom Field", filters=where, fields=["dt", "fieldname"])]
    return sorted(set(rows))


def is_secret(meta, fieldname):
    """Whether the field holds a credential. True for `name` too when the DocType is named by one."""
    if fieldname == "name":
        kind, _, source = (meta.autoname or "").partition(":")
        return kind == "field" and is_secret(meta, source)
    df = meta.get_field(fieldname)
    if not df or df.fieldtype not in TEXT_FIELDS:
        return bool(df) and df.fieldtype == "Password"
    return fieldname in SECRET_NAMES or (meta.name, fieldname) in SECRET_FIELDS


def parse_json(text, option):
    try:
        return json.loads(text) if text else None
    except ValueError as e:
        raise Stop(f"{option} is not valid JSON ({e}). Example: '{{\"status\": \"Open\"}}'") from None


def plain(text):
    return re.sub(r"<[^>]+>", "", str(text)).strip()


def as_line(values, full=False):
    def short(value):
        if isinstance(value, str) and len(value) > 300 and not full:
            return f"{value[:300]}... ({len(value)} characters, --full shows all)"
        return value

    return json.dumps({k: short(v) for k, v in values.items()}, default=str, ensure_ascii=False)


def run(main):
    try:
        main()
        sys.stdout.flush()
    except Stop as e:
        sys.exit(f"Error: {e}")
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:
        sys.exit(f"Error: {type(e).__name__}: {plain(e) or 'no message'}")
