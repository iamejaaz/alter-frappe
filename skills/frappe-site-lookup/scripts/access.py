#!/usr/bin/env python3
"""Say what one user may do with a DocType or one record, and which check decides. Read only."""

import inspect
import re

import _site

RIGHTS = ("read", "write", "create", "delete", "submit", "cancel", "amend", "print", "email", "export", "report", "share")
SHAREABLE = ("read", "write", "share", "submit", "email", "print")
NO_RECORD = ("create", "import")
DOCSTATUS = {0: "Draft", 1: "Submitted", 2: "Cancelled"}


def allowed(frappe, meta, doc, user, right):
    frappe.flags.pop("has_permission_check_logs", None)
    return bool(frappe.has_permission(meta.name, right, doc=None if right in NO_RECORD else doc, user=user))


def check_rights(meta, rights):
    """Stops on a word that is no right of this DocType: Frappe answers no to any unknown word."""
    from frappe.permissions import rights as known

    try:
        from frappe.core.doctype.permission_type.permission_type import get_doctype_ptype_map
    except ImportError:
        custom = []
    else:
        custom = get_doctype_ptype_map().get(meta.name, [])
    known = [*known, *custom]
    if unknown := [r for r in rights if r not in known]:
        raise _site.Stop(f"No right called {', '.join(unknown)} on {meta.name}. Rights: {', '.join(known)}")


def module_disabled(meta):
    try:
        from frappe.app_state import is_module_disabled
    except ImportError:
        return False
    return is_module_disabled(meta.module)


def role_check(frappe, meta, doc, user, right):
    """(granted, why) from the role permission rules at level 0."""
    rules = [p for p in meta.permissions if not p.permlevel and p.get(right)]
    mine = [p for p in rules if p.role in frappe.get_roles(user)]
    names = lambda rows: ", ".join(sorted({p.role for p in rows})) or "none"
    if always := [p for p in mine if not p.get("if_owner") or right == "create"]:
        return True, f"role {names(always)}"
    if mine:
        rule = f"role {names(mine)}, only for the creator"
        if not doc:
            return right in ("read", "select"), rule
        is_owner = (doc.owner or "").lower() == user.lower()
        return is_owner, rule + ("" if is_owner else f" (created by {_site.label(frappe, doc.owner)})")
    return False, f"no role of this user has it. Roles that do: {names(rules)}"


def blocking_hooks(frappe, doc, user, right):
    from frappe.permissions import has_controller_permissions

    if has_controller_permissions(doc, right, user=user):
        return []
    # v15: None means no opinion and the next hook decides. From v16 any empty answer denies.
    none_passes = "is not None" in inspect.getsource(has_controller_permissions)
    hooks = frappe.get_hooks("has_permission")
    methods = [*hooks.get(doc.doctype, []), *hooks.get("*", [])]
    for method in reversed(methods):
        answer = frappe.call(method, doc=doc, ptype=right, user=user, debug=False)
        if not answer and not (none_passes and answer is None):
            return [method]
    return []


def user_permission_block(frappe, doc, user, right):
    """The framework's own sentence for the User Permission that blocks this record, or None."""
    from frappe.permissions import has_user_permission

    frappe.flags["has_permission_check_logs"] = []
    try:
        if has_user_permission(doc, user, ptype=right):
            return None
        return " ".join(_site.plain(m) for m in frappe.flags["has_permission_check_logs"]) or "blocked"
    finally:
        frappe.flags.pop("has_permission_check_logs", None)


def explain(frappe, meta, doc, user, right):
    ok = allowed(frappe, meta, doc, user, right)
    if user == "Administrator":
        return ok, "Administrator skips every check"
    if right in ("submit", "cancel", "amend") and not meta.is_submittable:
        return ok, "the DocType is not submittable"
    if right == "import" and not meta.allow_import:
        return ok, "the DocType does not allow import"
    if right == "share" and frappe.get_system_settings("disable_document_sharing"):
        return ok, "sharing is turned off in System Settings"
    if module_disabled(meta):
        return ok, f"module {meta.module} belongs to a disabled app"
    record = None if right in NO_RECORD else doc
    granted, role = role_check(frappe, meta, record, user, right)
    hooks = blocking_hooks(frappe, record, user, right) if record else []
    blocked = user_permission_block(frappe, record, user, right) if record else None
    shared = right in SHAREABLE and bool(
        frappe.share.get_shared(
            meta.name, user, rights=["read" if right in ("email", "print") else right], limit=1,
            filters=[["share_name", "=", record.name]] if record else None,
        )
    )  # fmt: skip
    problems = []
    if hooks:
        problems.append(f"controller hook {hooks[0]} says no")
    if not granted:
        problems.append(role)
    if blocked:
        problems.append(f"User Permission: {blocked}")
    if ok:
        if granted and not problems:
            return ok, role
        if shared:
            return ok, "shared with this user" + ("" if record else " (some records)")
        if granted and blocked and "creator" not in role:
            return ok, "creator rule, which User Permissions do not block"
        return ok, role
    if problems:
        return ok, "; ".join(problems) + ("; not shared with this user" if record and right in SHAREABLE else "")
    return ok, "these checks do not explain it. Use the Permission Inspector on the site"


def list_check(frappe, meta, doc, user):
    """Whether the record is in the list for this user: a query condition can hide a readable record."""
    if meta.issingle or meta.get("is_virtual"):
        return
    try:
        seen = bool(frappe.get_list(meta.name, filters={"name": doc.name}, limit_page_length=1))
    except frappe.PermissionError:
        seen = False
    hooks = frappe.get_hooks("permission_query_conditions")
    causes = [*hooks.get(meta.name, []), *hooks.get("*", [])]
    causes += [
        f"Server Script {n}"
        for n in frappe.get_all(
            "Server Script",
            filters={"script_type": "Permission Query", "reference_doctype": meta.name, "disabled": 0},
            pluck="name",
        )
    ]
    print(f"Shown in this user's list view: {'yes' if seen else 'no'}")
    if not seen and allowed(frappe, meta, doc, user, "read"):
        print("  The record can be opened by link, but a list condition hides it: " + (", ".join(causes) or "cause not found"))


def field_levels(frappe, meta, user):
    if user == "Administrator":
        return
    can = {right: set(meta.get_permlevel_access(right, user=user)) for right in ("read", "write")}
    levels = {}
    for df in meta.fields:
        if df.permlevel:
            levels.setdefault(df.permlevel, []).append(df.fieldname)
    for level, fields in sorted(levels.items()):
        blocked = [right for right in ("read", "write") if level not in can[right]]
        if blocked:
            roles = {right: sorted({p.role for p in meta.permissions if p.permlevel == level and p.get(right)}) for right in blocked}
            needs = "; ".join(f"{right} needs {', '.join(r) or 'a rule, none exists'}" for right, r in roles.items())
            print(f"Fields at permlevel {level}, no {' or '.join(blocked)}: {', '.join(fields)} ({needs})")


def find_workflow(frappe, doc):
    from frappe.model import workflow as wf

    if hasattr(wf, "get_workflow_names"):
        names = wf.get_workflow_names(doc.doctype)
        name = wf.get_workflow_name(doc.doctype, doc)
        if names and not name:
            print(f"Workflow: none applies to this record, its conditions do not match. Active: {', '.join(names)}")
    else:
        name = wf.get_workflow_name(doc.doctype)
    return frappe.get_cached_doc("Workflow", name) if name else None


def transition_blocks(frappe, meta, doc, user, workflow, row, roles):
    from frappe.model import workflow as wf

    blocks = []
    if row.allowed not in roles:
        blocks.append(f"role: needs {row.allowed}")
    try:
        if not wf.is_transition_condition_satisfied(row, doc):
            values = {
                f: "(hidden)" if _site.is_secret(meta, f) else doc.get(f)
                for f in dict.fromkeys(re.findall(r"\bdoc\.(\w+)", row.condition))
            }
            blocks.append(f"condition is false: {row.condition.strip()}   now {_site.as_line(values)}")
    except Exception as e:
        blocks.append(f"condition fails with {type(e).__name__}: {_site.plain(e)}   ({row.condition.strip()})")
    if not wf.has_approval_access(user, doc, row):
        blocks.append("self approval is off for this transition and this user created the record")
    state = next((s for s in workflow.states if s.state == row.next_state), None)
    if not state:
        blocks.append(f"next state {row.next_state} is missing from the workflow's states")
        return blocks
    before, after = int(doc.docstatus), int(state.doc_status or 0)
    step = {(0, 0): None, (0, 1): "submit", (1, 1): "submit", (1, 2): "cancel"}
    if (before, after) not in step:
        blocks.append(f"it would go from {DOCSTATUS[before]} to {DOCSTATUS[after]}, which Frappe refuses")
        return blocks
    for right in filter(None, ("read", "write", step[(before, after)])):
        ok, why = explain(frappe, meta, doc, user, right)
        if not ok:
            blocks.append(f"no {right} right: {why}")
    return blocks


def show_workflow(frappe, meta, doc, user):
    workflow = find_workflow(frappe, doc)
    if not workflow:
        return
    state = doc.get(workflow.workflow_state_field)
    print(f"\nWorkflow {workflow.name}, state: {state or 'not set'}")
    print("  The form shows workflow actions in place of the Submit and Cancel buttons.")
    roles = frappe.get_roles(user)
    editors = sorted({s.allow_edit for s in workflow.states if s.state == state and s.allow_edit})
    if editors and user != "Administrator" and not set(editors) & set(roles):
        print(f"  The form is read only for this user in this state. Edit needs role {', '.join(editors)}.")
    rows = [t for t in workflow.transitions if t.state == state]
    if not state:
        print("  No transition is possible until the state field has a value.")
    elif not rows:
        print("  No transition leaves this state.")
    for row in rows:
        blocks = transition_blocks(frappe, meta, doc, user, workflow, row, roles)
        print(f"  {row.action} -> {row.next_state}: {'no' if blocks else 'yes'}")
        for block in blocks:
            print(f"      {block}")
    if rows:
        print("  A yes covers these checks only. Validation in the DocType can still refuse the save.")


def who(frappe, meta, doc, right, limit):
    users = frappe.get_all("User", filters={"enabled": 1, "name": ["!=", "Guest"]}, pluck="name", order_by="name")
    can = [u for u in users if allowed(frappe, meta, doc, u, right)]
    print(f"Enabled users who may {right}: {len(can)} of {len(users)}" + (f", showing {limit}" if len(can) > limit else ""))
    for user in can[:limit]:
        print(f"  {_site.label(frappe, user)}: {explain(frappe, meta, doc, user, right)[1]}")


def check(frappe, args):
    meta = _site.get_meta(frappe, args.doctype)
    name = args.name or (meta.name if meta.issingle else None)
    if name and not frappe.db.exists(meta.name, name):
        raise _site.Stop(f"No {meta.name} named {name}.")
    if meta.istable:
        if not name:
            parents = sorted({p for p, _ in _site.table_parents(frappe, meta.name)})
            raise _site.Stop(f"{meta.name} is a child table, its parent decides. Parents: {', '.join(parents) or 'none'}")
        row = frappe.db.get_value(meta.name, name, ["parenttype", "parent"], as_dict=True)
        print(f"A child row: the parent {row.parenttype} {row.parent} decides.")
        meta, name = _site.get_meta(frappe, row.parenttype), row.parent
    check_rights(meta, [args.who] if args.who else args.right or [])
    doc = frappe.get_doc(meta.name, name) if name else None
    if args.who:
        return who(frappe, meta, doc, args.who, args.limit)

    user = frappe.session.user
    if not doc:
        print(f"{meta.name}, no record given")
    elif meta.issingle:
        print(f"{meta.name}, a Single")
    else:
        status = f", {DOCSTATUS[int(doc.docstatus)]}" if meta.is_submittable else ""
        print(f"{meta.name} {doc.name}{status}, created by {_site.label(frappe, doc.owner)}")
    if frappe.db.exists("Custom DocPerm", {"parent": meta.name}):
        print("Role permissions were changed on this site (Role Permissions Manager), so the DocType JSON is not what applies.")
    same = {}
    for right in args.right or RIGHTS:
        if right in ("submit", "cancel", "amend") and not meta.is_submittable and not args.right:
            continue
        same.setdefault(explain(frappe, meta, doc, user, right), []).append(right)
    for (ok, why), rights in same.items():
        print(f"  {', '.join(rights)}: {'yes' if ok else 'no'}  ({why})")
    if doc and meta.is_submittable:
        now = {0: "submit", 1: "cancel", 2: "amend"}[int(doc.docstatus)]
        print(f"  A {DOCSTATUS[int(doc.docstatus)]} record can only take the step {now}, whatever the rights above say.")
    field_levels(frappe, meta, user)
    if doc:
        list_check(frappe, meta, doc, user)
        show_workflow(frappe, meta, doc, user)


def main():
    p = _site.parser(
        __doc__,
        "examples:\n"
        "  access.py ToDo 4f2k9d1c --user someone@example.com\n"
        "  access.py ToDo --user someone@example.com --right create\n"
        "  access.py ToDo 4f2k9d1c --who read",
    )
    p.add_argument("doctype")
    p.add_argument("name", nargs="?", help="record name. Without it, only DocType level rights are checked")
    p.add_argument("--right", action="append", help="check only this right, can be repeated (default: all)")
    p.add_argument("--who", metavar="RIGHT", help="instead of one user, list every enabled user who has this right")
    p.add_argument("--limit", type=int, default=50, help="users shown with --who")
    _site.add_site_options(p, "the user to check")
    args = p.parse_args()
    if bool(args.user) == bool(args.who):
        p.error("pass --user for one user, or --who <right> to list users")
    with _site.site(args) as frappe:
        check(frappe, args)


_site.run(main)
