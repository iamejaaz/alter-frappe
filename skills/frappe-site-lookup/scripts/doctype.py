#!/usr/bin/env python3
"""Find a DocType and describe it as this site has it, with Custom Fields and Property Setters."""

import _site

LAYOUT = {"Section Break", "Column Break", "Tab Break", "HTML", "Button", "Image", "Fold", "Heading"}
RULES = ("depends_on", "mandatory_depends_on", "read_only_depends_on")


def find(frappe, args):
    rows = frappe.get_all("DocType", fields=["name", "module", "istable", "issingle", "custom"], order_by="name")
    words = [w.lower() for w in args.words]
    hits = [r for r in rows if all(w in r.name.lower() for w in words)]
    if not hits and len(words) > 1:
        hits = [r for r in rows if any(w in r.name.lower() for w in words)]
        print("No name has all the words. These have at least one:")
    phrase = " ".join(words)
    hits.sort(key=lambda r: (r.name.lower() != phrase, not r.name.lower().startswith(phrase), r.istable, r.name))
    print(f"Total: {len(hits)}" + (f", showing {args.limit}. Raise --limit or add a word." if len(hits) > args.limit else ""))
    for r in hits[: args.limit]:
        kind = [k for k, on in (("child table", r.istable), ("single", r.issingle), ("custom", r.custom)) if on]
        print(f"  {r.name}  [{r.module}]" + (f"  ({', '.join(kind)})" if kind else ""))


def show(frappe, args):
    meta = _site.get_meta(frappe, args.doctype)
    setters = {}
    for p in frappe.get_all(
        "Property Setter", filters={"doc_type": meta.name}, fields=["field_name", "property", "value"], order_by="creation"
    ):
        setters.setdefault(p.field_name or "", {})[p.property] = " | ".join((p.value or "").split("\n"))

    print(f"\n{meta.name}  [{meta.module}]" + ("  custom DocType" if meta.custom else ""))
    print(
        f"is_submittable: {yes(meta.is_submittable)}, is_single: {yes(meta.issingle)}, is_child_table: {yes(meta.istable)}, "
        f"is_virtual: {yes(meta.get('is_virtual'))}, title_field: {meta.title_field or 'none'}, naming: {meta.autoname or 'hash'}"
    )
    if meta.istable:
        parents = _site.table_parents(frappe, meta.name)
        print(f"Used by {len(parents)} table field(s): " + (", ".join(f"{p}.{f}" for p, f in parents) or "none"))
    if setters.get(""):
        print("DocType changed on this site: " + ", ".join(f"{k}={v}" for k, v in setters[""].items()))
    extras = [
        f"{n} {dt}"
        for dt, key in (
            ("Workflow", {"document_type": meta.name, "is_active": 1}),
            ("Client Script", {"dt": meta.name, "enabled": 1}),
            ("Server Script", {"reference_doctype": meta.name, "disabled": 0}),
        )
        if (n := frappe.db.count(dt, key))
    ]
    if extras:
        print("Also active on this site: " + ", ".join(extras))

    fields = [df for df in meta.fields if df.fieldtype not in LAYOUT]
    required = [df.fieldname for df in fields if df.reqd]
    on_condition = [df.fieldname for df in fields if df.get("mandatory_depends_on")]
    print(f"Required: {', '.join(required) or 'none'}")
    if on_condition:
        print(f"Required on a condition: {', '.join(on_condition)}")
    keep = {
        "required": lambda df: df.reqd or df.get("mandatory_depends_on"),
        "changed": lambda df: df.get("is_custom_field") or df.fieldname in setters,
        "all": lambda df: True,
    }[args.only]
    shown = [df for df in fields if keep(df)]
    print(f"Fields: {len(shown)} of {len(fields)}" + ("" if args.only == "all" else f" ({args.only} only)"))
    for df in shown:
        marks = [
            mark
            for mark, on in (
                ("required", df.reqd),
                ("read only", df.read_only),
                ("hidden", df.hidden),
                ("unique", df.unique),
                ("virtual, not stored", df.get("is_virtual")),
                (f"permlevel {df.permlevel}", df.permlevel),
                ("editable after submit", meta.is_submittable and df.allow_on_submit),
                ("CUSTOM FIELD", df.get("is_custom_field")),
            )
            if on
        ]
        options = " | ".join(o for o in (df.options or "").split("\n") if o) if df.fieldtype == "Select" else df.options
        print(f"  {df.fieldname}  {df.fieldtype}" + (f" ({options})" if options else "") + f'  "{df.label or ""}"'
              + (f"  [{', '.join(marks)}]" if marks else ""))
        for rule in RULES:
            if df.get(rule):
                print(f"      {rule}: {df.get(rule)}")
        if changed := setters.get(df.fieldname):
            print("      changed by Property Setter: " + ", ".join(f"{k}={v}" for k, v in changed.items()))
    if any(df.get(rule) for df in fields for rule in RULES):
        print("The browser applies the depends_on rules, the server does not. Check them yourself before a write.")


def yes(value):
    return "yes" if value else "no"


def main():
    p = _site.parser(__doc__, "examples:\n  doctype.py find sales inv\n  doctype.py show ToDo --only required")
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("find", help="list DocTypes whose name has these words")
    f.add_argument("words", nargs="+")
    f.add_argument("--limit", type=int, default=30)
    s = sub.add_parser("show", help="print the fields and settings of one DocType")
    s.add_argument("doctype")
    s.add_argument("--only", choices=["all", "required", "changed"], default="all",
                   help="changed: only Custom Fields and fields a Property Setter touched")
    for each in (f, s):
        _site.add_site_options(each)
    args = p.parse_args()
    with _site.site(args) as frappe:
        (find if args.command == "find" else show)(frappe, args)


_site.run(main)
