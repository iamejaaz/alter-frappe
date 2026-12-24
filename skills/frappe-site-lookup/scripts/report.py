#!/usr/bin/env python3
"""List a report's filters, or run it the way one user sees it. Read only."""

import re

import _site

NO_FILTERS = (
    "No filters found in the report's own script or rows. They may come from a shared file of the app, "
    "or the site may need a migrate. Read the report's folder: apps/*/*/*/report/<report_name>/"
)


def mask(js):
    """The script with strings and comments blanked, same length, so brackets can be counted."""
    token = r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`"""

    def blank(m):
        text = m[0]
        return " " * len(text) if text[0] == "/" else text[0] + "_" * (len(text) - 2) + text[-1]

    return re.sub(token, blank, js, flags=re.S)


def closing(masked, start):
    depth = 0
    for i in range(start, len(masked)):
        depth += (masked[i] in "([{") - (masked[i] in ")]}")
        if depth == 0:
            return i
    return len(masked)


def split_top(js, masked, start, end):
    """The comma separated parts of a bracket, as (start, end)."""
    parts, i, begin = [], start, start
    while i < end:
        if masked[i] in "([{":
            i = closing(masked, i)
        elif masked[i] == ",":
            parts.append((begin, i))
            begin = i + 1
        i += 1
    return [*parts, (begin, end)]


def read_object(js, masked, start, end):
    """The object's own keys, each with the (start, end) of its value."""
    keys = {}
    for a, b in split_top(js, masked, start + 1, end):
        colon = masked.find(":", a, b)
        blanked = masked[a:colon].strip() if colon > 0 else ""
        if blanked and re.fullmatch(r"""["']?\w+["']?""", blanked):
            offset = a + len(masked[a:colon]) - len(masked[a:colon].lstrip())
            keys[js[offset:colon].strip().strip("\"'")] = (colon + 1, b)
    return keys


def filter_objects(js, masked, start, end, listed):
    """Outermost objects with a fieldname. Outside a filters list they also need a fieldtype or label."""
    i = start
    while (i := masked.find("{", i, end)) != -1:
        close = closing(masked, i)
        keys = read_object(js, masked, i, close)
        if "fieldname" in keys and (listed or "fieldtype" in keys or "label" in keys):
            yield keys
            i = close
        i += 1


def literal(js, masked, span):
    """(value, None) for a plain value, (None, source) for an expression."""
    text = js[span[0] : span[1]].strip()
    blanked = masked[span[0] : span[1]].strip()
    if re.fullmatch(r"""(["'`])_*\1""", blanked) and "${" not in text:
        return text[1:-1].replace("\\n", "\n").replace("\\'", "'").replace('\\"', '"'), None
    if re.fullmatch(r"-?\d+(\.\d+)?", blanked):
        return (float if "." in text else int)(text), None
    if blanked in ("true", "false", "null", "undefined"):
        return {"true": 1, "false": 0}.get(blanked), None
    if blanked.startswith("[") and closing(blanked, 0) == len(blanked) - 1:
        base = span[0] + js[span[0] : span[1]].index("[")
        items = []
        for a, b in split_top(js, masked, base + 1, base + len(blanked) - 1):
            if not masked[a:b].strip():
                continue
            brace = masked.find("{", a, b)
            if brace != -1 and not masked[a:brace].strip():
                keys = read_object(js, masked, brace, closing(masked, brace))
                if "value" not in keys:
                    return None, text
                a, b = keys["value"]
            value, code = literal(js, masked, (a, b))
            if code:
                return None, text
            items.append(value)
        return items, None
    return None, re.sub(r"\s+", " ", re.sub(r"//[^\n]*", "", text))


def script_filters(js):
    masked = mask(js)
    spans = []
    for m in re.finditer(r"""\bfilters["']?\s*:\s*\[|\bfilters\s*\.\s*(?:push|unshift|splice)\s*\(""", masked):
        spans.append((m.end() - 1, closing(masked, m.end() - 1)))
    found = [keys for span in spans for keys in filter_objects(js, masked, *span, True)]
    found = found or list(filter_objects(js, masked, 0, len(js), False))
    specs = {}
    for keys in found:
        get = lambda key: literal(js, masked, keys[key]) if key in keys else (None, None)
        name, _ = get("fieldname")
        if not name or name in specs:
            continue
        options, options_code = get("options")
        default, default_code = get("default")
        reqd, reqd_code = get("reqd")
        fieldtype = get("fieldtype")[0]
        if fieldtype in ("Select", "Autocomplete") and isinstance(options, str):
            options = options.split("\n")
        specs[name] = {
            "fieldname": name, "fieldtype": fieldtype, "options": options, "options_code": options_code,
            "default": default, "default_code": default_code, "reqd": bool(reqd), "reqd_code": reqd_code,
            "depends_on": get("depends_on")[0] or get("depends_on")[1],
        }  # fmt: skip
    return list(specs.values())


def row_filters(frappe, rows, defaults_ready):
    try:
        from frappe.core.doctype.report.report import get_filter_default
    except ImportError:
        get_filter_default = None
    specs = []
    for f in rows:
        if defaults_ready or not get_filter_default:
            default = f.get("default")
        else:
            default = get_filter_default(f, frappe.session.user)
        options = [o for o in (f.options or "").split("\n") if o] if f.fieldtype == "Select" else f.options
        specs.append({"fieldname": f.fieldname, "fieldtype": f.fieldtype, "options": options, "default": default,
                      "reqd": bool(f.mandatory), "wildcard": f.get("wildcard_filter")})
    return specs


def get_filters(frappe, name):
    from frappe.desk.query_report import get_script

    script = get_script(name)
    checked = bool(script.get("validate_filters"))
    rows = row_filters(frappe, script["filters"] or [], checked)
    return rows if checked else script_filters(script["script"]) or rows


def describe(f):
    out = f"  {f['fieldname']}  {f['fieldtype'] or 'Data'}"
    if options := f.get("options"):
        out += f" ({' | '.join(str(o) for o in options if o not in ('', None)) if isinstance(options, list) else options})"
    elif f.get("options_code"):
        out += f" (choices from code: {f['options_code'][:120]})"
    marks = ["required"] if f["reqd"] else []
    if f.get("reqd_code"):
        marks.append(f"required when: {f['reqd_code'][:80]}")
    if f.get("depends_on"):
        marks.append(f"shown when: {f['depends_on'][:80]}")
    if f.get("wildcard"):
        marks.append("the desk sends it as %value%")
    if f.get("default") not in (None, ""):
        marks.append(f"default {f['default']}")
    elif f.get("default_code"):
        marks.append(f"default worked out in the browser, pass it yourself: {f['default_code'][:120]}")
    return out + (f"  [{', '.join(marks)}]" if marks else "")


def open_report(frappe, name):
    from frappe.desk.query_report import get_report_doc

    if not frappe.db.exists("Report", name):
        near = frappe.get_all("Report", filters={"name": ["like", f"%{name}%"]}, pluck="name", limit=10)
        raise _site.Stop(f"No Report {name}." + (f" Near: {', '.join(near)}" if near else ""))
    try:
        report = get_report_doc(name)
    except frappe.PermissionError as e:
        raise _site.Stop(f"{frappe.session.user} may not open {name}. {_site.plain(e)}") from None
    if report.report_type == "Report Builder":
        raise _site.Stop(f"{name} is a Report Builder report, a saved list view. Read it with records.py \"{report.ref_doctype}\".")
    return report


def show_filters(frappe, args):
    report = open_report(frappe, args.report)
    specs = get_filters(frappe, args.report)
    print(f"{args.report}: {report.report_type} on {report.ref_doctype}")
    if saved := report.get("custom_filters"):
        print("Saved filters, used when none are passed: " + _site.as_line(dict(saved)))
    print(f"Filters: {len(specs)}")
    for f in specs:
        print(describe(f))
    if not specs:
        print(NO_FILTERS)


def run_report(frappe, args):
    from frappe.desk.query_report import run

    report = open_report(frappe, args.report)
    specs = get_filters(frappe, args.report)
    given = _site.parse_json(args.filters, "--filters") or {}
    if not isinstance(given, dict):
        raise _site.Stop('--filters must be a JSON object, such as {"company": "Example Ltd"}')
    names = {f["fieldname"] for f in specs}
    if specs and (unknown := set(given) - names):
        print(f"Note: not among the filters found: {', '.join(sorted(unknown))}")
    saved = {} if given else dict(report.get("custom_filters") or {})
    defaults = {} if saved else {f["fieldname"]: f["default"] for f in specs if f.get("default") not in (None, "")}
    filters = {**defaults, **saved, **given}

    empty = {f["fieldname"] for f in specs if f["reqd"] and filters.get(f["fieldname"]) in (None, "", [])}
    hidden = {f["fieldname"] for f in specs if f.get("depends_on")}
    missing = empty - hidden
    if report.report_type == "Query Report":
        missing |= set(re.findall(r"%\((\w+)\)s", report.query or "")) - set(filters)
    if missing:
        lines = [describe(f) for f in specs if f["fieldname"] in missing]
        raise _site.Stop("\n".join([f"Missing required filters: {', '.join(sorted(missing))}", *lines]))
    for name in sorted(empty & hidden):
        print(f"Note: {name} is required when the form shows it, and it has no value.")

    print(f"Filters used: {_site.as_line(filters)}")
    try:
        data = run(args.report, filters=filters, ignore_prepared_report=True, are_default_filters=not given)
    except frappe.PermissionError as e:
        raise _site.Stop(f"{frappe.session.user} may not run {args.report}. {_site.plain(e)}") from None
    except Exception as e:
        raise _site.Stop(
            "\n".join([f"The report failed: {type(e).__name__}: {_site.plain(e)[:600]}", "Filters found:" if specs else NO_FILTERS, *map(describe, specs)])
        ) from None

    columns = [c for c in data["columns"] if not c.get("hidden")]
    order = [c["fieldname"] for c in data["columns"]]
    rows = list(data["result"] or [])
    total = rows.pop() if data.get("add_total_row") and rows else None

    def cells(row):
        row = row if isinstance(row, dict) else dict(zip(order, row, strict=False))
        return _site.as_line({c["fieldname"]: row.get(c["fieldname"]) for c in columns}, args.full)

    print(f"Rows: {len(rows)}" + (f", showing {args.limit}. Raise --limit for more." if len(rows) > args.limit else ""))
    if total is not None:
        print("Total row: " + cells(total))
    if data.get("message"):
        print("Message: " + _site.plain(data["message"])[:500])
    print("Columns: " + ", ".join(f"{c['fieldname']} ({c.get('label')})" for c in columns))
    for row in rows[: args.limit]:
        print("  " + cells(row))


def main():
    p = _site.parser(
        __doc__,
        "examples:\n"
        "  report.py filters \"General Ledger\" --user someone@example.com\n"
        "  report.py run \"User Doctype Permissions\" --user someone@example.com --filters '{\"user\": \"someone@example.com\"}'\n"
        "find a report: records.py Report --user <user> --fields name,report_type --filters '{\"ref_doctype\": \"ToDo\"}'",
    )
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("filters", help="list the filters with choices, defaults and which are required")
    r = sub.add_parser("run", help="run it: row count and total row first, then the rows")
    for each in (f, r):
        each.add_argument("report")
        _site.add_site_options(each, "whose view to use. Administrator skips every permission check", user_required=True)
    r.add_argument("--filters", help="JSON object. A filter left out takes the report's default")
    r.add_argument("--limit", type=int, default=20)
    r.add_argument("--full", action="store_true", help="do not cut long values")
    args = p.parse_args()
    with _site.site(args) as frappe:
        (show_filters if args.command == "filters" else run_report)(frappe, args)


_site.run(main)
