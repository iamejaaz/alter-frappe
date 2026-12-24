#!/usr/bin/env python3
"""Read records the way one user sees them (get_list with that user's permissions). Read only."""

import re

import _site

STANDARD = {"name", "owner", "creation", "modified", "modified_by", "docstatus", "idx"}
CHILD = {"parent", "parenttype", "parentfield"}
OPTIONAL = {"_user_tags", "_comments", "_assign", "_liked_by", "_seen"}
TABLES = ("Table", "Table MultiSelect")


def is_secret(frappe, meta, path):
    field, _, linked = path.partition(".")
    return is_secret(frappe, frappe.get_meta(meta.get_field(field).options), linked) if linked else _site.is_secret(meta, field)


def field_of(frappe, meta, path):
    """The DocField of `field` or `link_field.field`. Stops when the DocType does not have it."""
    field, _, linked = path.partition(".")
    df = meta.get_field(field)
    if linked:
        if not df or df.fieldtype != "Link":
            raise _site.Stop(f"{path}: {field} is not a Link field of {meta.name}.")
        return field_of(frappe, frappe.get_meta(df.options), linked)
    known = STANDARD | OPTIONAL | (CHILD if meta.istable else set())
    if field in known:
        return None
    if not df or df.fieldtype in ("Section Break", "Column Break", "Tab Break", "HTML", "Button", "Fold", "Heading"):
        raise _site.Stop(f"Unknown field on {meta.name}: {path}. See doctype.py show \"{meta.name}\".")
    return df


def operators(frappe):
    """The filter operators get_list takes on this version, with those that apps add."""
    from frappe.boot import get_additional_filters_from_hooks
    from frappe.database.operator_map import OPERATOR_MAP
    from frappe.database.utils import NestedSetHierarchy

    known = [op for op in OPERATOR_MAP if op not in ("+", "-", "*", "/", "nested_set")]
    if int(frappe.__version__.split(".")[0]) < 16:
        known += ["previous", "next"]
    return [*known, *NestedSetHierarchy, *(op.lower() for op in get_additional_filters_from_hooks())]


def check_filters(frappe, meta, filters):
    if not filters:
        return []
    if isinstance(filters, dict):
        rows = [[k, *(v if isinstance(v, list) else ["=", v])] for k, v in filters.items()]
    elif isinstance(filters, list):
        rows = [filters] if isinstance(filters[0], str) else filters
    else:
        raise _site.Stop('--filters must be a JSON object, such as {"status": "Open"}')
    checked = []
    known = operators(frappe)
    for row in rows:
        if not isinstance(row, list) or len(row) not in (3, 4):
            raise _site.Stop(f"Filter {row} is not [field, operator, value].")
        if len(row) == 4:
            if row[0] != meta.name:
                raise _site.Stop(f"Filter on {row[0]}: only fields of {meta.name} are supported.")
            row = row[1:]
        df = field_of(frappe, meta, row[0])
        if "." in row[0] or (df and df.fieldtype in TABLES) or _site.is_secret(meta, row[0]):
            raise _site.Stop(f"Cannot filter on {row[0]}.")
        if not isinstance(row[1], str) or row[1].lower() not in known:
            raise _site.Stop(f"Filter on {row[0]}: {row[1]!r} is not an operator. Use one of: {', '.join(known)}")
        checked.append([meta.name, *row])
    return checked


def visible(frappe, doc):
    """A document as plain values, without credentials and without internal keys."""
    out = {}
    for key, value in doc.as_dict(no_nulls=True, convert_dates_to_str=True).items():
        df = doc.meta.get_field(key)
        if isinstance(value, list) and df and df.fieldtype in TABLES:
            out[key] = [visible(frappe, row) for row in doc.get(key)]
        elif key != "doctype" and not key.startswith("__"):
            out[key] = "(hidden)" if value and _site.is_secret(doc.meta, key) else value
    return out


def one(frappe, meta, name, fields, full):
    """One whole record, or a Single, as its form shows it to this user."""
    if not frappe.db.exists(meta.name, name):
        raise _site.Stop(f"No {meta.name} named {name}.")
    doc = frappe.get_doc(meta.name, name)
    if not doc.has_permission("read"):
        raise _site.Stop(f"{frappe.session.user} may not read this {meta.name}. access.py says why.")
    doc.apply_fieldlevel_read_permissions()
    values = visible(frappe, doc)
    print("Total: 1")
    for key in fields or values:
        value = values.get(key)
        if isinstance(value, list) and value and isinstance(value[0], dict):
            print(f"  {key}: {len(value)} row(s)")
            for row in value:
                print("    " + _site.as_line({k: v for k, v in row.items() if k not in CHILD | STANDARD - {"name"}}, full))
        else:
            print("  " + _site.as_line({key: value}, full)[1:-1])


def count(frappe, doctype, query):
    rows = frappe.get_list(doctype, **{**query, "fields": ["name"]}, order_by=None, run=False)
    if isinstance(rows, str):
        return frappe.db.sql(f"select count(*) from ({rows}) t")[0][0]
    from frappe.query_builder.functions import Count

    return frappe.qb.from_(rows).select(Count("*")).run()[0][0]


def read(frappe, args):
    meta = _site.get_meta(frappe, args.doctype)
    fields = [f.strip() for f in (args.fields or "").split(",") if f.strip()]
    found = {f: field_of(frappe, meta, f) for f in fields}
    leaves = [f.rpartition(".")[2] for f in fields]
    if twice := sorted({leaf for leaf in leaves if leaves.count(leaf) > 1}):
        raise _site.Stop(f"Two fields are both called {', '.join(twice)}. Read them in separate calls.")
    if meta.issingle or args.name:
        if args.filters or args.parent:
            raise _site.Stop("--filters and --parent do not go with one record.")
        if meta.issingle:
            print(f"{meta.name} is a Single: one record, no rows.")
        if meta.istable:
            raise _site.Stop("A child row is read through its parent: records.py <parent DocType> --name <parent>")
        return one(frappe, meta, args.name or meta.name, fields, args.full)

    if tables := [f for f, df in found.items() if df and df.fieldtype in TABLES]:
        df = found[tables[0]]
        raise _site.Stop(
            f"{tables[0]} is a table. Read one record with --name, or its rows: "
            f"records.py \"{df.options}\" --parent \"{meta.name}\""
        )
    filters = check_filters(frappe, meta, _site.parse_json(args.filters, "--filters"))
    parent = None
    if meta.istable:
        parents = sorted({p for p, _ in _site.table_parents(frappe, meta.name)})
        if args.parent and args.parent not in parents:
            raise _site.Stop(f"{args.parent} has no table of {meta.name}. Parents: {', '.join(parents) or 'none'}")
        if not args.parent and len(parents) != 1:
            raise _site.Stop(f"{meta.name} is a child table of {len(parents)} DocTypes. Pass --parent, one of: {', '.join(parents)}")
        parent = args.parent or parents[0]
        filters.append([meta.name, "parenttype", "=", parent])
        print(f"Rows of {meta.name} in {parent}")
    elif args.parent:
        raise _site.Stop(f"{meta.name} is not a child table, --parent does not apply.")

    order = args.order_by or "creation desc"
    if not (match := re.fullmatch(r"(\w+)(\s+(asc|desc))?", order, re.I)):
        raise _site.Stop("--order-by takes one field, then asc or desc.")
    df = field_of(frappe, meta, match[1])
    if (df and df.fieldtype in TABLES) or _site.is_secret(meta, match[1]):
        raise _site.Stop(f"Cannot sort on {match[1]}.")
    order = f"`tab{meta.name}`.`{match[1]}` {match[3] or 'asc'}"

    fields = fields or (["name", "parent"] if parent else ["name"])
    query = {"filters": filters, "fields": fields, "parent_doctype": parent}
    limit = max(args.limit, 1)
    try:
        rows = frappe.get_list(meta.name, **query, limit_page_length=limit, order_by=order)
    except frappe.PermissionError:
        raise _site.Stop(f"{frappe.session.user} may not read {meta.name}. access.py says why.") from None
    if meta.get("is_virtual"):
        print(f"Virtual DocType, total not known. Got {len(rows)} row(s).")
    else:
        total = count(frappe, meta.name, query)
        print(f"Total: {total}" + (f", showing {len(rows)}. Raise --limit or narrow --filters." if total > len(rows) else ""))
    keys = {f: f.rpartition(".")[2] for f in fields}
    if rows and (missing := [f for f, key in keys.items() if key not in rows[0] and f not in rows[0]]):
        print(f"Not shown to this user (field permission level): {', '.join(missing)}")
    secret = {keys[f] for f in fields if is_secret(frappe, meta, f)}
    for row in rows:
        print("  " + _site.as_line({k: "(hidden)" if k in secret and v else v for k, v in row.items()}, args.full))


def main():
    p = _site.parser(
        __doc__,
        "examples:\n"
        "  records.py ToDo --user someone@example.com --fields name,status --filters '{\"status\": \"Open\"}'\n"
        "  records.py ToDo --user someone@example.com --filters '{\"date\": [\">\", \"2026-01-01\"]}' --order-by \"date desc\"\n"
        "  records.py \"Has Role\" --parent User --user Administrator --fields parent,role\n"
        "  records.py \"System Settings\" --user Administrator --fields time_zone,language",
    )
    p.add_argument("doctype")
    p.add_argument("--name", help="read this one record in full, with its table rows")
    p.add_argument("--fields", help="comma separated: field, or link_field.field (default: name)")
    p.add_argument("--filters", help="JSON object or list of [field, operator, value]")
    p.add_argument("--parent", help="for a child table: the DocType whose rows you want")
    p.add_argument("--order-by", help='one field, such as "modified desc" (default: creation desc)')
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--full", action="store_true", help="do not cut long values")
    _site.add_site_options(p, "whose view to read. Administrator skips every permission check", user_required=True)
    args = p.parse_args()
    with _site.site(args) as frappe:
        read(frappe, args)


_site.run(main)
