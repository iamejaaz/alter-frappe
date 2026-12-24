"""Shared helpers: find the bench, its apps and its site. Not a command."""

import json
import os
import re
import subprocess
import sys

MARK = "@@find-code@@"


def fail(message):
	sys.exit(f"error: {message}")


def find_bench(path=None):
	start = os.path.abspath(os.path.expanduser(path or os.getcwd()))
	folder = start
	while True:
		if os.path.isdir(os.path.join(folder, "apps")) and os.path.isdir(os.path.join(folder, "sites")):
			return folder
		parent = os.path.dirname(folder)
		if parent == folder:
			fail(f"no bench (a folder with apps/ and sites/) at or above {start}. Pass --bench <folder>.")
		folder = parent


def bench_apps(bench):
	"""{app: package folder} for the apps on the bench, in the order of sites/apps.txt."""
	names = []
	listing = os.path.join(bench, "sites", "apps.txt")
	if os.path.exists(listing):
		with open(listing, encoding="utf-8") as f:
			names = [line.strip() for line in f if line.strip()]
	root = os.path.join(bench, "apps")
	names = names or sorted(os.listdir(root))
	apps = {}
	for name in names:
		for repo in [name, *sorted(os.listdir(root))]:
			package = os.path.join(root, repo, name)
			if os.path.isfile(os.path.join(package, "hooks.py")):
				apps[name] = package
				break
	if not apps:
		fail(f"no app with a hooks.py under {root}")
	return apps


def site_names(bench):
	root = os.path.join(bench, "sites")
	return sorted(d for d in os.listdir(root) if os.path.isfile(os.path.join(root, d, "site_config.json")))


def default_sites(bench):
	"""The site `bench use` chose: older benches write a text file, newer ones a config key."""
	try:
		with open(os.path.join(bench, "sites", "common_site_config.json"), encoding="utf-8") as f:
			yield json.load(f).get("default_site")
	except (OSError, ValueError):
		pass
	try:
		with open(os.path.join(bench, "sites", "currentsite.txt"), encoding="utf-8") as f:
			yield f.read().strip()
	except OSError:
		pass


def find_site(bench, site=None):
	sites = site_names(bench)
	if site:
		if site not in sites:
			fail(f"no site {site!r} on this bench. Sites: {', '.join(sites) or 'none'}")
		return site
	inside = os.path.relpath(os.getcwd(), os.path.join(bench, "sites")).split(os.sep)[0]
	if inside in sites:
		return inside
	for name in default_sites(bench):
		if name in sites:
			return name
	if len(sites) == 1:
		return sites[0]
	fail(f"say which site with --site. Sites: {', '.join(sites) or 'none'}")


def bench_python(bench):
	python = os.path.join(bench, "env", "bin", "python")
	if not os.path.exists(python):
		fail(f"{python} does not exist, so the site cannot be read")
	return python


def run_in_bench_python(bench, script, args):
	"""Start the script again under the bench's Python, which can import frappe and parse its syntax."""
	python = bench_python(bench)
	if os.environ.get("FIND_CODE_PYTHON") != python:
		os.environ["FIND_CODE_PYTHON"] = python
		sys.stdout.flush()
		os.execv(python, [python, os.path.abspath(script), *args])


def connect(bench, site):
	"""Connect to the site in a read only transaction. Runs under the bench's own Python."""
	os.chdir(os.path.join(bench, "sites"))
	import frappe

	frappe.init(site, sites_path=".")
	frappe.connect()
	frappe.db.rollback()
	frappe.db.begin(read_only=True)
	return frappe


def active_apps(frappe):
	"""The apps whose hooks this site loads, in hook order."""
	try:
		from frappe.apps import get_active_apps
	except ImportError:
		return frappe.get_installed_apps(_ensure_on_bench=True)
	return get_active_apps(_ensure_on_bench=True)


def server_scripts_on(frappe):
	try:
		from frappe.utils.safe_exec import is_safe_exec_enabled
	except ImportError:
		return True
	return is_safe_exec_enabled()


def site_facts(bench, site):
	"""What find_api.py needs from a site, read by a child process in the bench's Python."""
	run = subprocess.run(
		[bench_python(bench), os.path.abspath(__file__), bench, site], capture_output=True, text=True
	)
	found = re.search(re.escape(MARK) + r"(.*)", run.stdout)
	if run.returncode or not found:
		reason = (run.stderr.strip().splitlines() or ["no output"])[-1]
		fail(f"could not read site {site}: {reason}\nIs the database running?")
	return json.loads(found.group(1))


def _dump_site_facts(bench, site):
	frappe = connect(bench, site)
	from frappe.core.doctype.server_script.server_script_utils import get_server_script_map

	apps = active_apps(frappe)
	hooks = ("override_whitelisted_methods", "override_doctype_class", "extend_doctype_class")
	facts = {
		"apps": apps,
		"server_scripts": get_server_script_map().get("_api", {}),
		"server_scripts_on": server_scripts_on(frappe),
		"custom_doctypes": {
			row.name: "frappe.utils.nestedset.NestedSet" if row.is_tree else "frappe.model.document.Document"
			for row in frappe.get_all("DocType", filters={"custom": 1}, fields=["name", "is_tree"])
		},
		"hooks": {
			hook: {
				key: _with_apps(frappe, apps, hook, key, values)
				for key, values in (frappe.get_hooks(hook, {}) or {}).items()
			}
			for hook in hooks
		},
	}
	print(MARK + json.dumps(facts))
	frappe.destroy()


def _with_apps(frappe, apps, hook, key, values):
	left = []
	for app in apps:
		own = (frappe.get_hooks(hook, {}, app_name=app) or {}).get(key, [])
		left += [(value, app) for value in own]
	out = []
	for value in values:
		match = next((pair for pair in left if pair[0] == value), (value, "?"))
		if match in left:
			left.remove(match)
		out.append(match)
	return out


if __name__ == "__main__":
	if len(sys.argv) != 3:
		fail("this file only helps find_api.py and effective_hooks.py. Run one of those with --help.")
	_dump_site_facts(sys.argv[1], sys.argv[2])
