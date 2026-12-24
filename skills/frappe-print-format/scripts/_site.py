"""Find the bench and the site, then run the script with the bench's own Python."""

import json
import os
import sys
from pathlib import Path


def stop(message):
	print(f"Error: {message}", file=sys.stderr)
	sys.exit(2)


def is_bench(path):
	return (path / "apps" / "frappe").is_dir() and (path / "sites").is_dir()


def find_bench(bench=None):
	start = Path(bench).expanduser().resolve() if bench else Path.cwd()
	for path in (start,) if bench else (start, *start.parents):
		if is_bench(path):
			return path
	stop(f"{start} is not {'' if bench else 'inside '}a bench (no apps/frappe and sites). Pass --bench.")


def find_site(bench, site=None):
	sites = bench / "sites"
	found = sorted(p.parent.name for p in sites.glob("*/site_config.json"))
	if not site:
		cwd = Path.cwd()
		if sites in cwd.parents:
			site = cwd.relative_to(sites).parts[0]
	if not site and (sites / "currentsite.txt").exists():
		site = (sites / "currentsite.txt").read_text().strip()
	if not site and (sites / "common_site_config.json").exists():
		site = json.loads((sites / "common_site_config.json").read_text()).get("default_site")
	if not site and len(found) == 1:
		site = found[0]
	if site in found:
		return site
	problem = f"site {site!r} does not exist" if site else "no default site"
	stop(f"{problem} in {sites}. Pass --site, one of: {', '.join(found) or 'none found'}")


def add_site_arguments(parser):
	parser.add_argument("--bench", help="bench folder (default: the one the current folder is in)")
	parser.add_argument("--site", help="site name (default: the bench's default site)")


def connect(args):
	"""Return the bench folder with frappe connected to the site as Administrator."""
	bench = find_bench(args.bench)
	site = find_site(bench, args.site)
	env = bench / "env"
	if Path(sys.prefix).resolve() != env.resolve():
		python = env / "bin" / "python"
		if not python.exists():
			stop(f"{python} does not exist")
		os.execv(python, [str(python), *sys.argv])

	os.chdir(bench / "sites")
	import frappe

	frappe.init(site=site, sites_path=".")
	try:
		frappe.connect()
	except Exception as e:
		stop(f"cannot connect to the database of {site}: {e}")
	return bench


def is_editor_format(print_format):
	if print_format.get("custom_format") or print_format.get("raw_printing"):
		return False
	if print_format.get("print_designer") or not print_format.get("print_format_builder_beta"):
		return False
	return print_format.get("standard") != "Yes" or bool(print_format.get("format_data"))


def find_letter_head(doc=None):
	"""The letter head a print of this document uses when none is named."""
	import frappe

	if doc and doc.get("letter_head"):
		return doc.letter_head
	filters = {"is_default": 1}
	if frappe.get_meta("Letter Head").has_field("letter_head_for"):
		filters["letter_head_for"] = "DocType"
	return frappe.db.get_value("Letter Head", filters, "name")


def default_engine():
	import frappe

	if frappe.get_meta("Print Settings").has_field("pdf_generator"):
		if engine := frappe.db.get_single_value("Print Settings", "pdf_generator"):
			return engine
	return frappe.get_meta("Print Format").get_field("pdf_generator").default or "wkhtmltopdf"


def offered_engines():
	import frappe

	field = frappe.get_meta("Print Format").get_field("pdf_generator")
	if not field:
		return ["wkhtmltopdf"]
	return [option for option in (field.options or "").split("\n") if option]


def chromium_path(bench):
	import platform
	import shutil

	import frappe

	if path := shutil.which(frappe.conf.get("chromium_path") or ""):
		return path
	try:
		from frappe.utils.chromium import EXECUTABLE_PATHS
	except ImportError:
		try:
			from frappe.utils.print_utils import EXECUTABLE_PATHS
		except ImportError:
			return None
	parts = EXECUTABLE_PATHS.get(platform.system().lower())
	path = bench.joinpath("chromium", *parts) if parts else None
	return str(path) if path and path.exists() else None


def engine_state(engine, bench):
	"""Whether the engine can run on this machine: (True, False or None for unknown, detail)."""
	import importlib.util
	import shutil

	if engine == "wkhtmltopdf":
		path = shutil.which("wkhtmltopdf")
		return bool(path), "ready" if path else "wkhtmltopdf is not on the PATH"
	if engine == "chrome":
		path = chromium_path(bench)
		return bool(path), "ready" if path else "Chromium is not on this bench"
	if engine in ("PlutoPrint", "Typst", "WeasyPrint"):
		ready = importlib.util.find_spec(engine.lower()) is not None
		return ready, "ready" if ready else f"the {engine.lower()} package is not installed"
	return None, "added by an app"
