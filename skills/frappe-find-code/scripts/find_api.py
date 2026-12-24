#!/usr/bin/env python3
"""Find whitelisted methods in the code of a Frappe bench, and describe one of them.

  find_api.py search <words>    every word must be in the path or the docstring
  find_api.py show <path>       arguments, HTTP methods, guest access, override, file:line

<path> is a dotted path (frappe.client.get_list), a class method with its module, or
"<DocType>.<method>" ("Sales Order.submit"). Run it inside a bench, or pass --bench.
It reads source files only: no site is needed and no app code is imported. With --site it
keeps to the apps active on that site and names the function that runs there.
"""

import argparse
import ast
import difflib
import json
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bench

SKIP_FOLDERS = {"node_modules", "__pycache__", ".git"}
OVERRIDE_HOOKS = ("override_whitelisted_methods", "override_doctype_class", "extend_doctype_class")
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
BLOCKS = (ast.If, ast.Try, ast.With)
# reachable without a whitelist decorator: these check the document method they are asked to run
DOC_METHOD_RUNNERS = {
	"frappe.handler.run_doc_method": "/api/method/run_doc_method",
	"frappe.api.v2.run_doc_method": "/api/v2/method/run_doc_method",
}


def parse_args():
	common = argparse.ArgumentParser(add_help=False)
	common.add_argument("--bench", help="bench folder (default: the one around the current folder)")
	common.add_argument("--site", help="read overrides, active apps and Server Script APIs from this site")
	parser = argparse.ArgumentParser(
		description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
	)
	commands = parser.add_subparsers(dest="command", required=True)
	search = commands.add_parser("search", parents=[common], help="find methods by words")
	search.add_argument("words", nargs="+")
	search.add_argument("--app", help="search one app only")
	search.add_argument("--limit", type=int, default=20, help="results to print (default 20)")
	search.add_argument("--paths", action="store_true", help="print every matching path and nothing else")
	show = commands.add_parser("show", parents=[common], help="describe one method")
	show.add_argument("path", nargs="+", help="dotted path, or '<DocType>.<method>'")
	return parser.parse_args()


class Code:
	"""The Python source of the bench's apps, parsed only when needed."""

	def __init__(self, bench, apps):
		self.bench = bench
		self.apps = apps
		self.trees = {}
		self.unread = []
		self.default_methods = ["GET", "POST", "PUT", "DELETE"]
		if "frappe" in apps and '"QUERY"' in self.read(os.path.join(apps["frappe"], "__init__.py")):
			self.default_methods.append("QUERY")

	def read(self, path, only_with=b""):
		"""The text of a file, or "" if it does not hold the bytes `only_with`."""
		try:
			with open(path, "rb") as f:
				data = f.read()
		except OSError:
			return ""
		return data.decode("utf-8", errors="replace") if only_with in data else ""

	def tree(self, path):
		if path not in self.trees:
			try:
				self.trees[path] = ast.parse(self.read(path))
			except (SyntaxError, ValueError):
				self.unread.append(self.relative(path))
				self.trees[path] = ast.Module(body=[], type_ignores=[])
		return self.trees[path]

	def relative(self, path):
		return os.path.relpath(path, self.bench)

	def files(self, app):
		for folder, folders, names in os.walk(self.apps[app]):
			folders[:] = sorted(f for f in folders if f not in SKIP_FOLDERS)
			for name in sorted(names):
				if name.endswith(".py") and not name.startswith("test_"):
					yield os.path.join(folder, name)

	def module_name(self, app, path):
		parts = os.path.relpath(path, self.apps[app])[:-3].split(os.sep)
		if parts[-1] == "__init__":
			parts.pop()
		return ".".join([app, *parts])

	def module_file(self, module):
		app, *rest = module.split(".")
		if app not in self.apps:
			return None
		base = os.path.join(self.apps[app], *rest)
		for path in (base + ".py", os.path.join(base, "__init__.py")):
			if os.path.isfile(path) and path != self.apps[app] + ".py":
				return path
		return None

	def find(self, module, name, seen=None):
		"""(module, file, node) of a name in a module, following its imports."""
		seen = seen or set()
		path = self.module_file(module)
		if not path or (module, name) in seen:
			return None
		seen.add((module, name))
		body = list(statements(self.tree(path).body))
		for node in reversed(body):
			if isinstance(node, (*FUNCTION, ast.ClassDef)) and node.name == name:
				return module, path, node
		package = module if path.endswith("__init__.py") else module.rpartition(".")[0]
		for node in reversed(body):
			if not isinstance(node, ast.ImportFrom):
				continue
			source = node.module or ""
			if node.level:
				parts = package.split(".")
				parts = parts[: len(parts) - node.level + 1]
				source = ".".join([*parts, source] if source else parts)
			for alias in node.names:
				if alias.name == "*" or (alias.asname or alias.name) == name:
					found = self.find(source, name if alias.name == "*" else alias.name, seen)
					if found:
						return found
		return None

	def find_method(self, module, class_name, method, seen=None):
		"""Like find, for a method of a class or of its base classes."""
		seen = seen or set()
		found = self.find(module, class_name)
		if not found or not isinstance(found[2], ast.ClassDef) or found[0::2] in seen:
			return None
		seen.add(found[0::2])
		module, path, node = found
		for child in statements(node.body):
			if isinstance(child, FUNCTION) and child.name == method:
				return module, path, child, node.name
		for base in node.bases:
			base_module, base_name = module, base.id if isinstance(base, ast.Name) else None
			if isinstance(base, ast.Attribute):
				base_module, base_name = ast.unparse(base.value), base.attr
			inherited = base_name and self.find_method(base_module, base_name, method, seen)
			if inherited:
				return inherited
		return None


def statements(body):
	"""Statements of a module or class, with those inside if, try and with blocks."""
	for node in body:
		yield node
		if isinstance(node, BLOCKS):
			for part in ("body", "orelse", "finalbody"):
				yield from statements(getattr(node, part, []))
			for handler in getattr(node, "handlers", []):
				yield from statements(handler.body)


def whitelist_decorator(node):
	for decorator in node.decorator_list:
		call = decorator if isinstance(decorator, ast.Call) else None
		target = call.func if call else decorator
		name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", "")
		if name in ("whitelist", "whitelist_for_tests") or name.endswith("_whitelist"):
			return name, call
	return None


def signature(node, in_class):
	"""[(name, type, default)] with default None for a required argument."""
	args = node.args
	plain = [*args.posonlyargs, *args.args]
	defaults = [None] * (len(plain) - len(args.defaults)) + list(args.defaults)
	pairs = list(zip(plain, defaults))
	is_static = any(getattr(d, "id", "") == "staticmethod" for d in node.decorator_list)
	if in_class and not is_static:
		pairs = pairs[1:]
	out = [("", a, d) for a, d in pairs]
	if args.vararg:
		out.append(("*", args.vararg, None))
	out += [("", a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults)]
	if args.kwarg:
		out.append(("**", args.kwarg, None))
	return [
		(
			star + arg.arg,
			ast.unparse(arg.annotation) if arg.annotation else None,
			ast.unparse(default) if default is not None else None,
		)
		for star, arg, default in out
	]


def one_line(params):
	return ", ".join(
		name + (f": {type_}" if type_ else "") + (f" = {default}" if default is not None else "")
		for name, type_, default in params
	)


def doctype_of(path, class_name):
	"""The DocType whose controller file this is, if the class is its controller."""
	folder, name = os.path.split(path)
	stem = name[:-3]
	if os.path.basename(folder) != stem or os.path.basename(os.path.dirname(folder)) != "doctype":
		return None
	try:
		with open(os.path.join(folder, stem + ".json"), encoding="utf-8") as f:
			doctype = json.load(f).get("name")
	except (OSError, ValueError):
		return None
	return doctype if doctype and re.sub(r"[ -]", "", doctype) == class_name else None


def scan(code, apps, words=()):
	"""Every whitelisted function and class method. A file that cannot match `words` is not parsed."""
	for app in apps:
		for path in code.files(app):
			text = code.read(path, only_with=b"whitelist")
			if not text:
				continue
			module = code.module_name(app, path)
			if words:
				haystack = f"{module}\n{text}".lower()
				if not all(word in haystack for word in words):
					continue
			body = list(statements(code.tree(path).body))
			replaced = {
				node.targets[0].value.id: ast.unparse(node.value).strip("'\"")
				for node in body
				if isinstance(node, ast.Assign)
				and isinstance(node.targets[0], ast.Attribute)
				and node.targets[0].attr == "replaced_by"
				and isinstance(node.targets[0].value, ast.Name)
			}
			for node in body:
				if isinstance(node, FUNCTION) and (
					whitelist_decorator(node) or f"{module}.{node.name}" == "frappe.handler.run_doc_method"
				):
					yield entry(app, module, path, node, None, None, replaced.get(node.name))
				elif isinstance(node, ast.ClassDef):
					doctype = doctype_of(path, node.name)
					for child in statements(node.body):
						if isinstance(child, FUNCTION) and whitelist_decorator(child):
							yield entry(app, module, path, child, node.name, doctype, None)


def entry(app, module, path, node, class_name, doctype, replaced_by):
	doc = ast.get_docstring(node) or ""
	dotted = ".".join(filter(None, (module, class_name, node.name)))
	return {
		"app": app,
		"path": dotted,
		"doctype": doctype,
		"in_class": bool(class_name),
		"name": node.name,
		"node": node,
		"file": path,
		"doc": doc,
		"replaced_by": replaced_by,
		"where": f"{dotted} {doctype or ''}".lower(),
	}


def declared_hooks(code):
	"""The override hooks written as plain dicts in each app's hooks.py: {hook: {key: [(value, app)]}}."""
	out = {hook: {} for hook in OVERRIDE_HOOKS}
	for app, folder in code.apps.items():
		for node in statements(code.tree(os.path.join(folder, "hooks.py")).body):
			if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Dict):
				continue
			name = getattr(node.targets[0], "id", None)
			if name not in out:
				continue
			for key, value in zip(node.value.keys, node.value.values):
				try:
					key, value = ast.literal_eval(key), ast.literal_eval(value)
				except (ValueError, TypeError):
					continue
				for item in value if isinstance(value, list) else [value]:
					out[name].setdefault(key, []).append((item, app))
	return out


def override_of(path, facts):
	found = facts["hooks"]["override_whitelisted_methods"].get(path)
	return found[-1] if found else None


def search(code, facts, args):
	words = " ".join(args.words).lower().split()
	if not words:
		_bench.fail("give at least one word")
	apps = list(facts["apps"])
	if args.app:
		if args.app not in apps:
			_bench.fail(f"no app {args.app!r} here. Apps: {', '.join(apps)}")
		apps = [args.app]
	matches = []
	for item in scan(code, apps, words):
		in_path = all(word in item["where"] for word in words)
		if in_path or all(word in f"{item['where']} {item['doc'].lower()}" for word in words):
			matches.append((not in_path, item["path"], item))
	matches.sort(key=lambda match: match[:2])
	known = {match[1] for match in matches}
	overrides = facts["hooks"]["override_whitelisted_methods"]
	old = [
		path
		for path in overrides
		if path not in known and all(word in path.lower() for word in words)
		if override_of(path, facts)[1] in apps
	]
	scripts = [p for p in facts["server_scripts"] if p and all(word in p.lower() for word in words)]

	if args.paths:
		print("\n".join(match[1] for match in matches))
		return
	print(f"{len(matches)} whitelisted methods match in {', '.join(apps)}", end="")
	print(f", showing {args.limit}. Add a word or --app to narrow." if len(matches) > args.limit else "")
	for from_doc, path, item in matches[: args.limit]:
		print(f"\n{path}({one_line(signature(item['node'], item['in_class']))})")
		notes = [f"{code.relative(item['file'])}:{item['node'].lineno}"]
		if item["doctype"]:
			notes.append(f"called on a document of DocType {item['doctype']}")
		if from_doc:
			notes.append("matched in the docstring")
		print("  " + ", ".join(notes))
		if item["doc"]:
			print("  " + item["doc"].strip().splitlines()[0])
		if item["replaced_by"]:
			print(f"  OLD: replaced by {item['replaced_by']}")
		override = override_of(path, facts)
		if override:
			print(f"  OVERRIDDEN: a request runs {override[0]} ({override[1]})")
	for path in old:
		runs, app = override_of(path, facts)
		print(f"\n{path}\n  OVERRIDDEN: a request runs {runs} ({app})")
	for path in scripts:
		print(f"\n{path}\n  Server Script API {facts['server_scripts'][path]!r} on this site")
	if not matches and not scripts and not old:
		counts = {word: 0 for word in words}
		for item in scan(code, apps):
			for word in counts:
				counts[word] += word in f"{item['where']} {item['doc'].lower()}"
		print("Methods per word: " + ", ".join(f"{word} {count}" for word, count in counts.items()))
		print("Drop the rarest word or use another name for it. Do not guess a path.")
		sys.exit(1)


def split_target(code, target):
	"""Where a path points: ("function", module, name), ("method", module, class, name) or None."""
	parts = target.split(".")
	if len(parts) == 1:
		return ("function", "frappe.handler", target)
	if code.module_file(".".join(parts[:-1])):
		return ("function", ".".join(parts[:-1]), parts[-1])
	if len(parts) > 2 and code.module_file(".".join(parts[:-2])):
		return ("method", ".".join(parts[:-2]), parts[-2], parts[-1])
	return None


def locate(code, target):
	"""(module, file, node, class name) of the function a dotted path points to."""
	where = split_target(code, target)
	if where and where[0] == "function":
		hit = code.find(where[1], where[2])
		return (*hit, None) if hit and isinstance(hit[2], FUNCTION) else None
	return code.find_method(*where[1:]) if where else None


def find_doctype(code, apps, name):
	folder = re.sub(r"[ -]", "_", name).lower()
	for app in apps:
		for root, folders, _ in os.walk(code.apps[app]):
			folders[:] = sorted(f for f in folders if f not in SKIP_FOLDERS)
			path = os.path.join(root, folder, f"{folder}.json")
			if os.path.basename(root) == "doctype" and os.path.isfile(path):
				with open(path, encoding="utf-8") as f:
					real_name = json.load(f).get("name", "")
				if real_name.lower() == name.lower():
					return real_name, code.module_name(app, os.path.join(root, folder, f"{folder}.py"))
	return None


def show_doctype_method(code, facts, doctype, module, method):
	extends = facts["hooks"]["extend_doctype_class"].get(doctype, [])
	overrides = facts["hooks"]["override_doctype_class"].get(doctype, [])
	classes = [*reversed(extends), *overrides[-1:]]
	classes.append((f"{module}.{re.sub(r'[ -]', '', doctype)}", module.split(".")[0]))
	show_class_method(code, doctype, method, classes)


def show_class_method(code, doctype, method, classes):
	for class_path, app in classes:
		class_module, _, class_name = class_path.rpartition(".")
		found = code.find_method(class_module, class_name, method)
		if found:
			print(f"{doctype}.{method}, called on a document of this DocType")
			if len(classes) > 1:
				order = ", ".join(f"{path} ({owner})" for path, owner in classes)
				print(f"classes      looked up in this order: {order}")
			owner_module, path, node, owner_class = found
			url = f"/api/v2/document/{doctype}/<name>/method/{method}, or "
			reachable = describe(code, f"{owner_module}.{owner_class}.{method}", path, node, in_class=True)
			print(f"call         {url if reachable else ''}doc.{method}(...) in Python")
			return
	_bench.fail(f"no class of {doctype} has a method {method!r}. Try: search {doctype} {method}")


def show(code, facts, args, exact_site):
	target = " ".join(args.path).strip().strip("/")
	if re.search(r"(^|/)api/v2/method/run_doc_method($|\?)", target):
		target = "frappe.api.v2.run_doc_method"
	target = re.sub(r"^(https?://[^/]+)?/?api/(v\d/)?method/", "", target).split("?")[0]
	head, _, method = target.rpartition(".")
	if head and "." not in head:
		doctype = find_doctype(code, facts["apps"], head)
		if doctype:
			show_doctype_method(code, facts, *doctype, method)
			return
		for name, class_path in facts["custom_doctypes"].items():
			if name.lower() == head.lower():
				print(f"{name} is a custom DocType: it has no controller file, only the methods of {class_path}")
				show_class_method(code, name, method, [(class_path, "frappe")])
				return

	print(target)
	runs = target
	chain = facts["hooks"]["override_whitelisted_methods"].get(target, [])
	if chain:
		runs, app = chain[-1]
		print(f"OVERRIDDEN   a request to this path runs {runs}, set by {app} (override_whitelisted_methods)")
		for path, other in chain[:-1]:
			print(f"             {path}, set by {other}, loses: the last app wins")
		if not exact_site and len(chain) > 1:
			print("             the app order can differ per site: pass --site <site>")
		if locate(code, target):
			print("             Python code that calls the original directly still gets the original")
		else:
			print("             the original function is gone, only the override answers this path")

	if runs in facts["server_scripts"]:
		state = "" if facts["server_scripts_on"] else ". Server scripts are off on this bench, so it fails"
		print(f"runs         Server Script {facts['server_scripts'][runs]!r}{state}")
		print("arguments    read the script for its frappe.form_dict keys")
		return

	found = locate(code, runs)
	if not found:
		not_found(code, facts, runs, exact_site)
	module, path, node, class_name = found
	dotted = ".".join(filter(None, (module, class_name, node.name)))
	if not describe(code, dotted, path, node, bool(class_name)):
		print("call         in Python only, no URL reaches it")
	elif dotted in DOC_METHOD_RUNNERS:
		print(f"call         {DOC_METHOD_RUNNERS[dotted]}")
	elif class_name:
		print("call         on a document, not by this dotted path: show '<DocType>.<method>' gives the URL")
	else:
		print(f"call         /api/method/{target}")


def not_found(code, facts, target, exact_site):
	name = target.rpartition(".")[2]
	names = {}
	for item in scan(code, facts["apps"]):
		names.setdefault(item["name"], []).append(item["path"])
	close = names.get(name) or [
		path for near in difflib.get_close_matches(name, names, n=5, cutoff=0.75) for path in names[near]
	]
	message = f"{target} does not exist in: {', '.join(facts['apps'])}"
	head = target.rpartition(".")[0]
	if head and "." not in head and head not in facts["apps"]:
		if exact_site:
			message += f"\n{head} is not a DocType on this site either."
		else:
			message += f"\nIf {head} is a custom DocType, pass --site <site>: it lives in the database only."
	if close:
		message += "\nWhitelisted methods with that name or a close one:\n  " + "\n  ".join(close[:10])
	else:
		message += "\nUse: search <words>"
	_bench.fail(message)


def describe(code, dotted, path, node, in_class):
	"""Print what the function takes. Returns whether a request may call it."""
	print(f"function     {dotted}")
	print(f"file         {code.relative(path)}:{node.lineno}")
	found = whitelist_decorator(node)
	runner = dotted in DOC_METHOD_RUNNERS
	if runner:
		print("access       not whitelisted itself: the document method it runs must be whitelisted")
		print("http, guest  as set on that document method")
	elif not found:
		print("NOT WHITELISTED: Python code can call it, a request cannot")
	else:
		name, call = found
		options = {k.arg: k.value for k in call.keywords if k.arg} if call else {}
		if call and call.args:
			options.setdefault("allow_guest", call.args[0])
		methods = options.get("methods")
		if methods is None:
			methods = ", ".join(code.default_methods) + " (default)"
		else:
			methods = ast.unparse(methods).strip("[]()").replace("'", "").rstrip(",")
			if "GET" in methods and "QUERY" in code.default_methods and "QUERY" not in methods:
				methods += ", QUERY (added to every GET method)"
		print(f"http         {methods}")
		guest = options.get("allow_guest")
		print(f"guest        {'no' if guest is None or ast.unparse(guest) == 'False' else 'yes'}")
		if name == "whitelist_for_tests":
			print("note         works only while tests run")
		elif name != "whitelist":
			print(f"note         whitelisted through its own decorator @{name}: read that too")
	others = [ast.unparse(d) for d in node.decorator_list if not found or not is_whitelist(d)]
	if others:
		print("decorators   " + ", ".join("@" + other for other in others))
	for call in deprecations(node):
		print(f"DEPRECATED   {call}")
	params = signature(node, in_class)
	print("arguments" + ("" if params else "    none"))
	for name, type_, default in params:
		need = "optional" if name.startswith("*") else "required" if default is None else f"default {default}"
		print(f"  {name}: {type_ or 'no type'}, {need}")
	if node.returns:
		print(f"returns      {ast.unparse(node.returns)}")
	doc = ast.get_docstring(node)
	if doc:
		print("docstring")
		print("\n".join("  " + line for line in doc.splitlines()))
	return bool(found) or runner


def deprecations(node):
	"""Calls to a deprecation helper directly in the function body, or in a deprecation decorator."""
	parts = [*node.decorator_list, *(s.value for s in node.body if isinstance(s, ast.Expr))]
	for part in parts:
		call = part.func if isinstance(part, ast.Call) else part
		name = call.attr if isinstance(call, ast.Attribute) else getattr(call, "id", "")
		if name.startswith("deprecat"):
			yield " ".join(ast.unparse(part).split())[:300]


def is_whitelist(decorator):
	target = decorator.func if isinstance(decorator, ast.Call) else decorator
	name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", "")
	return name in ("whitelist", "whitelist_for_tests") or name.endswith("_whitelist")


def main():
	args = parse_args()
	bench = _bench.find_bench(args.bench)
	if os.path.exists(os.path.join(bench, "env", "bin", "python")):
		_bench.run_in_bench_python(bench, __file__, [*sys.argv[1:], "--bench", bench])
	apps = _bench.bench_apps(bench)
	code = Code(bench, apps)
	if args.site:
		site = _bench.find_site(bench, args.site)
		facts = _bench.site_facts(bench, site)
		facts["apps"] = [app for app in facts["apps"] if app in apps]
		print(f"site {site}: {', '.join(facts['apps'])}", file=sys.stderr)
	else:
		facts = {"apps": list(apps), "server_scripts": {}, "server_scripts_on": True, "custom_doctypes": {}}
		facts["hooks"] = declared_hooks(code)
		print("no --site: all apps on the bench, overrides as written in hooks.py", file=sys.stderr)
	try:
		if args.command == "search":
			search(code, facts, args)
		else:
			show(code, facts, args, bool(args.site))
	finally:
		if code.unread:
			version = ".".join(map(str, sys.version_info[:2]))
			print(
				f"warning: Python {version} could not parse {len(code.unread)} files, so methods can be "
				f"missing. Run this with a newer python3. Files: {', '.join(code.unread[:5])}",
				file=sys.stderr,
			)


if __name__ == "__main__":
	try:
		main()
	except BrokenPipeError:
		sys.stderr.close()
