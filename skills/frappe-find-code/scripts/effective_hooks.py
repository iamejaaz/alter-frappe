#!/usr/bin/env python3
"""Show what really runs for a DocType on one site, or the merged value of a hook.

  effective_hooks.py "Sales Order"                   everything, in run order
  effective_hooks.py "Sales Order" --action save     only what one action runs
  effective_hooks.py override_whitelisted_methods    a hook, app by app, then the winner
  effective_hooks.py doc_events --key "Sales Order"  one key of a hook that is a dict

For a DocType it prints the controller class in use, doc_events (with those under "*"),
permission hooks, and enabled notifications, webhooks, Server Scripts, automations and Client
Scripts, each with its app and file. It opens the site in a read only transaction and saves nothing.
"""

import argparse
import difflib
import inspect
import json
import linecache
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bench

ACTIONS = {
	"insert": (
		"before_insert before_naming autoname before_validate validate before_save "
		"after_insert on_update on_change"
	),
	"save": "before_validate validate before_save on_update on_change",
	"submit": "before_validate validate before_submit on_update on_submit on_change",
	"cancel": "before_cancel on_cancel on_change",
	"update-after-submit": "before_update_after_submit on_update_after_submit on_change",
	"discard": "before_discard before_change on_change on_discard",
	"delete": "on_trash on_change after_delete",
	"rename": "before_rename after_rename",
	"db_set": "before_change on_change",
}
ACTIONS = {action: events.split() for action, events in ACTIONS.items()}
SUBMIT_ONLY = {"submit", "cancel", "update-after-submit", "discard"}
EVENT_ORDER = (
	"onload before_insert before_naming autoname before_validate validate before_save before_submit "
	"before_cancel before_update_after_submit before_discard after_insert on_update on_submit on_cancel "
	"on_update_after_submit on_discard before_change on_change on_trash after_delete before_rename "
	"after_rename before_print"
).split()
NOTIFICATION_EVENTS = {
	"Save": "on_update",
	"New": "after_insert",
	"Submit": "on_submit",
	"Cancel": "on_cancel",
	"Value Change": "on_change",
}
AUTOMATION_EVENTS = {
	"Doc Created": "after_insert",
	"Doc Updated": "on_update",
	"Field Value Changed": "on_change",
	"Doc Submitted": "on_submit",
	"Doc Cancelled": "on_cancel",
	"Doc Deleted": "on_trash",
}
# steps that frappe leaves out of an action although their event runs in it
NOT_ON = {
	"Value Change": ("insert", "delete"),
	"Field Value Changed": ("insert", "delete"),
	"Doc Updated": ("insert",),
	"Webhook on_change": ("insert",),
}
SCRIPT_HOOKS = ("doctype_js", "doctype_list_js", "doctype_tree_js", "doctype_calendar_js")
SHOWN_HOOKS = {
	"doc_events",
	"has_permission",
	"permission_query_conditions",
	"has_website_permission",
	"override_doctype_class",
	"extend_doctype_class",
	*SCRIPT_HOOKS,
}


def parse_args():
	parser = argparse.ArgumentParser(
		description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
	)
	parser.add_argument("name", nargs="+", help="a DocType, or the name of a hook")
	parser.add_argument("--bench", help="bench folder (default: the one around the current folder)")
	parser.add_argument("--site", help="site (default: the current site, or the only one)")
	parser.add_argument("--action", choices=ACTIONS, help="only the events of this action")
	parser.add_argument("--key", help="for a hook that is a dict: only this key")
	return parser.parse_args()


class Site:
	def __init__(self, frappe, bench):
		self.frappe = frappe
		self.bench = bench
		self.apps = _bench.active_apps(frappe)
		self.per_app = {app: frappe.get_hooks(app_name=app) for app in self.apps}

	def where(self, obj):
		"""file:line of a function or class."""
		try:
			obj = inspect.unwrap(obj)
			path = inspect.getsourcefile(obj)
			if inspect.isclass(obj):
				line = inspect.getsourcelines(obj)[1]
			else:
				line = obj.__code__.co_firstlineno
				while line and not re.match(r"\s*(async\s+)?def\s", linecache.getline(path, line) or "def "):
					line += 1
		except (TypeError, OSError, AttributeError):
			return "file unknown"
		return f"{os.path.relpath(os.path.realpath(path), os.path.realpath(self.bench))}:{line}"

	def where_path(self, dotted):
		try:
			return self.where(self.frappe.get_attr(dotted))
		except Exception as error:
			return f"BROKEN, cannot be imported: {error}"

	def owners(self, hook, key, event=None):
		"""[(value, app)] as each app declares it."""
		out = []
		for app, hooks in self.per_app.items():
			for declared, value in (hooks.get(hook) or {}).items():
				if key != declared and not (isinstance(declared, tuple) and key in declared):
					continue
				if event:
					value = value.get(event, []) if isinstance(value, dict) else []
				out += [(item, app) for item in (value if isinstance(value, list) else [value])]
		return out

	def label(self, values, owners):
		"""Pair the merged values with the app that declares each one."""
		left = list(owners)
		out = []
		for value in values:
			match = next((pair for pair in left if pair[0] == value), None)
			if match:
				left.remove(match)
			out.append((value, match[1] if match else "?"))
		return out


def class_path(cls):
	return f"{cls.__module__}.{cls.__qualname__}"


def app_of(cls):
	return cls.__module__.split(".")[0]


def print_controller(site, doctype, meta):
	from frappe.model.base_document import BaseDocument
	from frappe.model.document import Document, get_controller

	try:
		controller = get_controller(doctype)
	except Exception as error:
		print(f"\nController: BROKEN, cannot be loaded: {error}")
		return None, []
	own = [c for c in controller.__mro__ if issubclass(c, BaseDocument) or c.__module__ != "builtins"]
	base = Document.__mro__
	own = [c for c in own if c not in base]
	print("\nController classes, first one wins a method")
	if not own:
		print("  frappe.model.document.Document" + (" (custom DocType, no code)" if meta.custom else ""))
	overrides = site.label(
		(site.frappe.get_hooks("override_doctype_class", {}) or {}).get(doctype, []),
		site.owners("override_doctype_class", doctype),
	)
	extends = [
		value
		for value in (site.frappe.get_hooks("extend_doctype_class", {}) or {}).get(doctype, [])
		if hasattr(site.frappe.model.document, "_get_extended_class")
	]
	for cls in own:
		if "__reduce__" in cls.__dict__ and cls.__name__.startswith("Extended") and extends:
			print(f"  {class_path(cls)}  built by frappe at run time from the classes below")
			continue
		path = class_path(cls)
		why = ""
		if path in extends:
			why = ", extend_doctype_class"
		elif overrides and path == overrides[-1][0]:
			why = ", override_doctype_class"
		print(f"  {path}  [{app_of(cls)}{why}] {site.where(cls)}")
	for path, app in overrides[:-1]:
		print(f"  NOT USED: {path}  [{app}], another app overrides it later")
	return controller, own


def controller_step(site, own, event):
	owners = [cls for cls in own if callable(cls.__dict__.get(event))]
	if not owners:
		return None
	first = owners[0]
	text = f"controller  {first.__name__}.{event}  [{app_of(first)}] {site.where(first.__dict__[event])}"
	if owners[1:]:
		text += "\n       parents, only through super(): " + ", ".join(class_path(c) for c in owners[1:])
	return text


def rows(frappe, doctype, fields, filters):
	try:
		return frappe.get_all(doctype, fields=fields, filters=filters)
	except Exception as error:
		print(f"warning: could not read {doctype}: {error}", file=sys.stderr)
		return []


def disabled_modules(frappe):
	try:
		from frappe.app_state import get_disabled_modules
	except ImportError:
		return set()
	return set(get_disabled_modules() or ())


def not_on(kind, action):
	"""(whether the action skips this kind of trigger, a note for the view of all actions)."""
	skipped = NOT_ON.get(kind, ())
	return action in skipped, f"  not on {' or '.join(skipped)}" if skipped and not action else ""


def site_steps(site, doctype, action=None):
	"""({event: [text]}, [kinds looked up], [text of steps the action skips]) for records on the site.

	The steps are in the order run_method calls them."""
	frappe = site.frappe
	kinds = ["Notification", "Webhook", "Server Script"]
	from frappe.core.doctype.server_script.server_script_utils import EVENT_MAP, get_server_script_map

	steps = {}
	skipped = []
	off = disabled_modules(frappe)
	fields = ["name", "event", "method", "module"]
	for row in rows(frappe, "Notification", fields, {"enabled": 1, "document_type": doctype}):
		event = row.method if row.event == "Method" else NOTIFICATION_EVENTS.get(row.event)
		if event and row.module not in off:
			skip, note = not_on(row.event, action)
			text = f"Notification  {row.name!r}"
			skipped.append(text) if skip else steps.setdefault(event, []).append(text + note)
	for row in rows(
		frappe, "Webhook", ["name", "webhook_docevent"], {"enabled": 1, "webhook_doctype": doctype}
	):
		skip, note = not_on(f"Webhook {row.webhook_docevent}", action)
		text = f"Webhook  {row.name!r}"
		skipped.append(text) if skip else steps.setdefault(row.webhook_docevent, []).append(text + note)
	state = "" if _bench.server_scripts_on(frappe) else "  RAISES: server scripts are off on this bench"
	scripts = get_server_script_map().get(doctype, {})
	for event, label in EVENT_MAP.items():
		for name in scripts.get(label, []):
			steps.setdefault(event, []).append(f"Server Script  {name!r} ({label}){state}")
	try:
		from frappe.automation_engine import settings
		from frappe.automation_engine.registry import get_automations_for
	except ImportError:
		return steps, kinds, skipped
	kinds.append("Automation Flow")
	if settings.is_enabled():
		for rule in get_automations_for(doctype):
			event = AUTOMATION_EVENTS.get(rule.trigger_type)
			skip, note = not_on(rule.trigger_type, action)
			text = f"Automation Flow  {rule.name!r} (queued)"
			skipped.append(text) if skip else steps.setdefault(event, []).append(text + note)
	return steps, kinds, skipped


def print_events(site, doctype, meta, own, action):
	hooks = site.frappe.get_doc_hooks()
	records, kinds, skipped = site_steps(site, doctype, action)
	from frappe.model.document import Document

	actions = {
		name: events
		for name, events in ACTIONS.items()
		if (meta.is_submittable or name not in SUBMIT_ONLY)
		and (name != "discard" or hasattr(Document, "discard"))
	}
	if action and action not in actions:
		_bench.fail(f"{action} never runs for {doctype}: it is not submittable, or this version has no {action}")
	known = {*hooks.get(doctype, {}), *hooks.get("*", {}), *records}
	known |= {event for event in EVENT_ORDER if any(event in cls.__dict__ for cls in own)}
	events = [event for event in EVENT_ORDER if event in known] + sorted(known - set(EVENT_ORDER) - {None})
	if action:
		events = [event for event in actions[action] if event in known]
	elif not meta.is_submittable:
		never = {event for name in SUBMIT_ONLY for event in ACTIONS[name]}
		never -= {event for events_ in actions.values() for event in events_}
		events = [event for event in events if event not in never]

	print("\nEvents of each action, in order")
	for name, sequence in actions.items():
		if not action or name == action:
			print(f"  {name}: {' > '.join(sequence)}")
	print("\nWhat runs per event, in order (events not listed run nothing)")
	for event in events:
		steps = [controller_step(site, own, event)]
		for key in (doctype, "*"):
			handlers = hooks.get(key, {}).get(event, [])
			for path, app in site.label(handlers, site.owners("doc_events", key, event)):
				star = " *" if key == "*" else ""
				steps.append(f"doc_events{star}  {path}  [{app}] {site.where_path(path)}")
		steps += records.get(event, [])
		steps = [step for step in steps if step]
		if steps:
			print(f"  {event}")
			seen = {}
			for number, step in enumerate(steps, 1):
				handler = step.split("  ")[1]
				again = f"  AGAIN: also step {seen[handler]}, it runs twice" if handler in seen else ""
				seen.setdefault(handler, number)
				print(f"    {number}. {step}{again}")
	if skipped:
		print(f"  Enabled, but frappe skips them on {action}: {', '.join(skipped)}")
	found = {step.split("  ")[0] for steps in [*records.values(), skipped] for step in steps}
	none = [kind for kind in kinds if kind not in found]
	if none:
		print(f"  Also looked up on the site, none enabled for {doctype}: {', '.join(none)}")


def print_permissions(site, doctype):
	frappe = site.frappe
	from frappe.core.doctype.server_script.server_script_utils import get_server_script_map
	from frappe.permissions import has_controller_permissions

	print("\nPermission hooks, in run order")
	lines = []
	for hook in ("has_permission", "permission_query_conditions", "has_website_permission"):
		merged = frappe.get_hooks(hook, {}) or {}
		keys = (doctype,) if hook == "has_website_permission" else (doctype, "*")
		found = []
		for key in keys:
			for path, app in site.label(merged.get(key, []), site.owners(hook, key)):
				star = " *" if key == "*" else ""
				found.append(f"  {hook}{star}  {path}  [{app}] {site.where_path(path)}")
		lines += reversed(found) if hook == "has_permission" else found
	script = get_server_script_map().get("permission_query", {}).get(doctype)
	if script:
		state = "" if _bench.server_scripts_on(frappe) else "  RAISES: server scripts are off on this bench"
		lines.append(f"  permission query  Server Script {script!r}{state}")
	print("\n".join(lines) if lines else "  none")
	if any(line.startswith("  has_permission") for line in lines):
		if "is not None" in inspect.getsource(has_controller_permissions):
			print("  has_permission here: the first True or False decides, None passes to the next")
		else:
			print("  has_permission here: any empty answer denies, None too, so each must return True")


def print_client(site, doctype, meta):
	print("\nForm and list scripts, in load order")
	lines = []
	for hook in SCRIPT_HOOKS:
		values = (site.frappe.get_hooks(hook, {}) or {}).get(doctype, [])
		for path, app in site.label(values, site.owners(hook, doctype)):
			lines.append(f"  {hook}  {path}  [{app}]")
	off = disabled_modules(site.frappe)
	for row in rows(
		site.frappe, "Client Script", ["name", "view", "module"], {"enabled": 1, "dt": doctype}
	):
		if row.module not in off:
			lines.append(f"  Client Script  {row.name!r} ({row.view or 'Form'})")
	if not meta.custom:
		print("  the DocType's own .js files")
	print("\n".join(lines) if lines else "  nothing added by hooks or Client Scripts")


def print_other(site, doctype):
	found = []
	for hook, value in site.frappe.get_hooks().items():
		if hook in SHOWN_HOOKS:
			continue
		if isinstance(value, dict) and doctype in value:
			found.append(f"{hook}: {json.dumps(value[doctype], default=str)}")
		elif isinstance(value, list) and doctype in value:
			found.append(hook)
	if found:
		print("\nOther hooks that name this DocType")
		for line in found:
			print("  " + (line if len(line) < 200 else line[:200] + "..."))


def show_doctype(site, doctype, action):
	frappe = site.frappe
	meta = frappe.get_meta(doctype)
	app = "custom" if meta.custom else (frappe.local.module_app or {}).get(frappe.scrub(meta.module or ""), "?")
	print(f"{doctype}: module {meta.module}, app {app}, frappe {frappe.__version__}")
	print(f"site {frappe.local.site}, hooks load in this app order: {', '.join(site.apps)}")
	_, own = print_controller(site, doctype, meta)
	print_events(site, doctype, meta, own, action)
	if not action:
		print_permissions(site, doctype)
		print_client(site, doctype, meta)
		print_other(site, doctype)


def show_hook(site, hook, key):
	merged = site.frappe.get_hooks(hook, None)
	if merged is None:
		return False
	if key and not isinstance(merged, dict):
		_bench.fail(f"{hook} is not a dict, so --key does not apply")
	print(f"{hook} on {site.frappe.local.site}, apps in hook order: {', '.join(site.apps)}")

	def pick(value):
		if not key or not isinstance(value, dict):
			return value
		return {k: v for k, v in value.items() if k == key or (isinstance(k, tuple) and key in k)}

	def text(value):
		if isinstance(value, dict):
			value = {str(k): v for k, v in value.items()}
		return "  " + json.dumps(value, indent=2, default=str).replace("\n", "\n  ")

	for app, hooks in site.per_app.items():
		if hook in hooks and (pick(hooks[hook]) or not key):
			print(f"\n{app}  (apps/{app}/{app}/hooks.py)\n{text(pick(hooks[hook]))}")
	print(f"\nmerged\n{text(pick(merged))}")
	if hook in ("override_whitelisted_methods", "override_doctype_class"):
		print("\nThe last value of each list is the one that runs.")
	return True


def main():
	args = parse_args()
	bench = _bench.find_bench(args.bench)
	site_name = _bench.find_site(bench, args.site)
	_bench.run_in_bench_python(bench, __file__, [*sys.argv[1:], "--bench", bench, "--site", site_name])

	try:
		frappe = _bench.connect(bench, site_name)
	except Exception as error:
		_bench.fail(f"could not open site {site_name}: {error}\nIs the database running?")
	try:
		site = Site(frappe, bench)
		name = " ".join(args.name)
		doctype = frappe.db.get_value("DocType", {"name": name}, "name")
		if doctype:
			show_doctype(site, doctype, args.action)
		elif not show_hook(site, name, args.key):
			names = [*frappe.get_all("DocType", pluck="name"), *frappe.get_hooks()]
			close = difflib.get_close_matches(name, names, n=5)
			_bench.fail(
				f"{name!r} is neither a DocType nor a hook that an app sets on {site_name}."
				+ (f" Close names: {', '.join(close)}" if close else "")
			)
	finally:
		frappe.db.rollback()
		frappe.destroy()


if __name__ == "__main__":
	try:
		main()
	except BrokenPipeError:
		sys.stderr.close()
