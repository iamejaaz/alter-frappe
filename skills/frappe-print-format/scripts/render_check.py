#!/usr/bin/env python3
"""Render a print format for a real record and check the result.

Writes the HTML, the PDF and, when pdftoppm is installed, one image per page to
the folder you name. Then it reports fieldnames that do not exist, values that
are missing from the PDF, and table headers that do not repeat. Nothing is saved
on the site: commits are blocked and the transaction is rolled back at the end.

Exit code: 0 no problem found, 1 problems found or the render failed, 2 cannot run.
"""

import argparse
import contextlib
import html as html_lib
import io
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True
import _site  # noqa: E402

DOC_FIELDS = {
	"name", "owner", "creation", "modified", "modified_by", "docstatus", "idx", "doctype",
	"parent", "parentfield", "parenttype", "amended_from",
}  # fmt: skip
PRINT_ATTRIBUTES = {
	"print_heading", "sub_heading", "select_print_heading", "print_section_headings",
	"print_line_breaks", "align_labels_right", "absolute_value", "format_data_map",
}  # fmt: skip
NOT_TEXT = {
	"Attach", "Attach Image", "Barcode", "Button", "Check", "Code", "Color", "Duration", "Fold",
	"Geolocation", "HTML", "Icon", "Image", "JSON", "Password", "Rating", "Signature", "Table",
	"Table MultiSelect", "Section Break", "Column Break", "Tab Break", "Heading",
}  # fmt: skip
NEEDS_FORMAT = {"Currency", "Date", "Datetime", "Float", "Percent", "Time"}
PDF_MAKERS = {
	"skia": "chrome",
	"plutobook": "PlutoPrint",
	"plutoprint": "PlutoPrint",
	"typst": "Typst",
	"weasyprint": "WeasyPrint",
	"wkhtmltopdf": "wkhtmltopdf",
	"qt": "wkhtmltopdf",
}
GETTERS = {"get", "get_formatted"}
PAPER = {"A3": (297, 420), "A4": (210, 297), "A5": (148, 210), "Letter": (216, 279), "Legal": (216, 356)}


def field_meta(doctype, fieldname):
	"""The DocField, also for standard fields such as creation, which the meta does not list."""
	import frappe
	from frappe.model.meta import get_default_df

	return frappe.get_meta(doctype).get_field(fieldname) or get_default_df(fieldname)


class TemplateReader:
	"""Finds which DocType fields a Jinja template reads, and which of them it prints."""

	def __init__(self, doctype):
		self.doctype = doctype
		self.wrong = {}
		self.printed = {}
		self.raw = {}
		self.mentioned = set()

	def read(self, source, label="line"):
		import frappe
		from jinja2 import nodes

		self.nodes = nodes
		self.label = label
		tree = frappe.get_jenv().parse(source)
		self.walk(tree, {"doc": ("doc", self.doctype)}, False)

	def field(self, doctype, fieldname, node, known=()):
		import frappe

		self.mentioned.add((doctype, fieldname))
		meta = frappe.get_meta(doctype)
		if meta.has_field(fieldname) or fieldname in DOC_FIELDS:
			return meta.get_field(fieldname)
		if fieldname not in known:
			self.wrong.setdefault((doctype, fieldname), f"{self.label} {node.lineno}")
		return None

	def attribute(self, doctype, name, node):
		from frappe.model.document import get_controller

		known = PRINT_ATTRIBUTES if doctype == self.doctype else ()
		if hasattr(get_controller(doctype), name) and not self.is_field(doctype, name):
			return None
		return self.field(doctype, name, node, known)

	@staticmethod
	def is_field(doctype, name):
		import frappe

		return frappe.get_meta(doctype).has_field(name)

	def access(self, node, scope):
		"""(doctype, fieldname, formatted) when the expression reads one field of a document."""
		n = self.nodes
		if isinstance(node, n.Getattr):
			kind = self.kind(node.node, scope)
			if kind and kind[0] == "doc":
				return kind[1], node.attr, False
		if isinstance(node, n.Getitem) and isinstance(node.arg, n.Const):
			kind = self.kind(node.node, scope)
			if kind and kind[0] == "doc" and isinstance(node.arg.value, str):
				return kind[1], node.arg.value, False
		if isinstance(node, n.Call) and isinstance(node.node, n.Getattr) and node.node.attr in GETTERS:
			kind = self.kind(node.node.node, scope)
			if kind and kind[0] == "doc" and node.args and isinstance(node.args[0], n.Const):
				return kind[1], node.args[0].value, node.node.attr == "get_formatted"
		return None

	def kind(self, node, scope):
		"""("doc" or "rows", doctype) when the expression is a document or a child table."""
		import frappe

		n = self.nodes
		if isinstance(node, n.Name):
			return scope.get(node.name)
		if isinstance(node, n.Filter) and node.node is not None:
			kind = self.kind(node.node, scope)
			if kind and kind[0] == "rows" and node.name in ("first", "last"):
				return "doc", kind[1]
			return kind
		if isinstance(node, n.Or):
			return self.kind(node.left, scope)
		if isinstance(node, n.Getitem):
			kind = self.kind(node.node, scope)
			if kind and kind[0] == "rows":
				return kind if isinstance(node.arg, n.Slice) else ("doc", kind[1])
		if isinstance(node, n.Call) and isinstance(node.node, n.Getattr):
			called = node.node
			if (
				called.attr in ("get_doc", "get_cached_doc")
				and isinstance(called.node, n.Name)
				and called.node.name == "frappe"
				and len(node.args) > 1
				and isinstance(node.args[0], n.Const)
				and frappe.db.exists("DocType", node.args[0].value)
			):
				return "doc", node.args[0].value
		if read := self.access(node, scope):
			df = frappe.get_meta(read[0]).get_field(read[1])
			if df and df.fieldtype in ("Table", "Table MultiSelect"):
				return "rows", df.options
		return None

	def walk(self, node, scope, conditional):
		n = self.nodes
		if isinstance(node, n.For):
			self.walk(node.iter, scope, conditional)
			inner = dict(scope)
			for name in node.target.find_all(n.Name) if not isinstance(node.target, n.Name) else [node.target]:
				inner.pop(name.name, None)
			rows = self.kind(node.iter, scope)
			if rows and rows[0] == "rows" and isinstance(node.target, n.Name):
				inner[node.target.name] = ("doc", rows[1])
			filtered = node.test is not None or not self.is_whole_table(node.iter)
			if node.test is not None:
				self.walk(node.test, inner, conditional)
			for child in node.body:
				self.walk(child, inner, conditional or filtered)
			for child in node.else_:
				self.walk(child, dict(scope), True)
			return
		if isinstance(node, n.Assign) and isinstance(node.target, n.Name):
			self.walk(node.node, scope, conditional)
			kind = self.kind(node.node, scope)
			if kind:
				scope[node.target.name] = kind
			else:
				scope.pop(node.target.name, None)
			return
		if isinstance(node, n.If):
			self.walk(node.test, scope, conditional)
			for child in (*node.body, *node.elif_, *node.else_):
				self.walk(child, scope, True)
			return
		if isinstance(node, n.Macro):
			inner = {key: value for key, value in scope.items() if key not in {arg.name for arg in node.args}}
			for child in node.body:
				self.walk(child, inner, True)
			return
		if isinstance(node, n.Output):
			for child in node.nodes:
				self.output(child, scope, conditional)
		if read := self.access(node, scope):
			doctype, fieldname, _ = read
			if isinstance(node, n.Call):
				if isinstance(fieldname, str):
					self.field(doctype, fieldname, node, PRINT_ATTRIBUTES if doctype == self.doctype else ())
			elif isinstance(node, n.Getitem):
				self.field(doctype, fieldname, node)
			else:
				self.attribute(doctype, fieldname, node)
		for child in node.iter_child_nodes():
			self.walk(child, scope, conditional)

	def is_whole_table(self, node):
		n = self.nodes
		if isinstance(node, n.Or):
			node = node.left
		return isinstance(node, (n.Getattr, n.Name, n.Call)) or (
			isinstance(node, n.Getitem) and isinstance(node.arg, n.Const)
		)

	def output(self, node, scope, conditional):
		read = self.access(node, scope)
		if not read or not isinstance(read[1], str):
			return
		doctype, fieldname, formatted = read
		self.add_printed(doctype, fieldname, conditional)
		self.field(doctype, fieldname, node, (fieldname,))
		df = field_meta(doctype, fieldname)
		if df and df.fieldtype in NEEDS_FORMAT and not formatted:
			self.raw.setdefault((doctype, fieldname), (df.fieldtype, f"{self.label} {node.lineno}"))

	def add_printed(self, doctype, fieldname, conditional):
		key = (doctype, fieldname)
		self.printed[key] = self.printed.get(key, True) and conditional


def read_layout(reader, layout):
	"""Read the fields of a Print Format Editor layout, or of a classic builder layout."""
	import frappe

	class Place:
		lineno = ""

	def check(doctype, fieldname, label, conditional, printed=True):
		reader.label = f'layout field "{label or fieldname}"'
		known = fieldname in ("__blank", "print_heading_template")
		if not known and not reader.field(doctype, fieldname, Place) and fieldname not in DOC_FIELDS:
			return
		if printed and not known:
			reader.add_printed(doctype, fieldname, conditional)

	def child_doctype(fieldname):
		df = frappe.get_meta(reader.doctype).get_field(fieldname)
		return df.options if df else None

	def read_field(field, conditional):
		conditional = bool(conditional or field.get("visible_if"))
		fieldtype, fieldname = field.get("fieldtype"), field.get("fieldname")
		source = field.get("html") or (field.get("options") if fieldtype == "Custom HTML" else None)
		if fieldtype in ("HTML", "Custom HTML") and source:
			reader.read(source, f'HTML block "{field.get("label") or fieldname}" line')
		elif fieldtype == "Repeater":
			check(reader.doctype, field.get("source"), None, True, False)
			child = child_doctype(field.get("source"))
			for column in field.get("repeater_columns") or []:
				for part in column.get("template") or []:
					if child and part.get("t") == "f":
						check(child, part.get("v"), None, conditional)
		elif fieldtype == "Linked Field":
			check(reader.doctype, (field.get("link_path") or "").split(".")[0], None, True, False)
		elif fieldtype == "Barcode":
			if field.get("barcode_field"):
				check(reader.doctype, field["barcode_field"], None, True, False)
		elif field.get("custom") or fieldtype in ("Field Template", "Section Break", "Column Break"):
			return
		elif fieldname and fieldname != "print_heading_template":
			check(reader.doctype, fieldname, field.get("label"), conditional)
			child = child_doctype(fieldname) if fieldtype in ("Table", None) or field.get("visible_columns") else None
			conditional = conditional or bool(field.get("row_condition"))
			for column in (field.get("table_columns") or field.get("visible_columns") or []) if child else []:
				hidden = conditional or bool(column.get("column_condition"))
				check(child, column.get("fieldname"), column.get("label"), hidden)
				for merged in column.get("merged_fields") or []:
					check(child, merged.get("fieldname"), merged.get("label"), hidden)

	if isinstance(layout, list):
		for field in layout:
			if field.get("fieldname") == "print_heading_template" and field.get("options"):
				reader.read(field["options"], "heading template line")
			elif not field.get("print_hide"):
				read_field(field, False)
		return
	if layout.get("global_variables"):
		reader.read(layout["global_variables"], "global_variables line")
	for zone in ("header", "footer"):
		value = layout.get(zone)
		if isinstance(value, str):
			reader.read(value, f"{zone} line")
		for column in (value.get("columns") or []) if isinstance(value, dict) else []:
			for field in column.get("fields") or []:
				read_field(field, bool(value.get("show_on")))
	for section in layout.get("sections") or []:
		for column in section.get("columns") or []:
			for field in column.get("fields") or []:
				read_field(field, section.get("visible_if"))


def plain(value):
	text = html_lib.unescape(re.sub(r"<[^>]*>", " ", str(value)))
	return unicodedata.normalize("NFKC", text).strip()


def squash(value):
	return re.sub(r"[\s\u00ad\u200b-\u200f\u202a-\u202e]+", "", unicodedata.normalize("NFKC", str(value))).casefold()


def in_text(value, text, squashed):
	"""A value counts as printed when it is there in one piece, or wrapped between other columns."""
	if squash(value) in squashed:
		return True
	words = [squash(word) for word in value.split()]
	return len(words) > 1 and all(word in text for word in words)


def missing_values(doc, printed, page_texts):
	import frappe
	from frappe.utils import cstr

	text = "\n".join(page_texts)
	squashed = squash(text)
	words = {squash(word) for word in text.split()}
	missing = []
	for (doctype, fieldname), conditional in printed.items():
		rows = [doc] if doctype == doc.doctype else [
			row
			for df in doc.meta.get_table_fields()
			if df.options == doctype
			for row in doc.get(df.fieldname) or []
		]
		df = field_meta(doctype, fieldname)
		if df and df.fieldtype in NOT_TEXT:
			continue
		for row in rows:
			value = row.get(fieldname)
			if not value:
				continue
			candidates = [row.get_formatted(fieldname, doc) if df else value, value]
			if df and df.fieldtype in ("Link", "Dynamic Link"):
				target = df.options if df.fieldtype == "Link" else row.get(df.options)
				title = target and frappe.get_meta(target).title_field
				if title:
					candidates.append(frappe.db.get_value(target, value, title))
			elif df and df.fieldtype == "Select":
				candidates.append(frappe._(value))
			candidates = [plain(cstr(candidate)) for candidate in candidates if candidate]
			if not any(in_text(candidate, words, squashed) for candidate in candidates if candidate):
				where = "" if row is doc else f" row {row.idx}"
				shown = candidates[0] if len(candidates[0]) < 60 else candidates[0][:57] + "..."
				missing.append((conditional, f"{doctype}.{fieldname}{where}: {shown!r}"))
	return missing


def headers_not_repeated(html, page_texts):
	from bs4 import BeautifulSoup

	pages = [squash(text) for text in page_texts]
	found = []
	for table in BeautifulSoup(html, "html.parser").find_all("table"):
		rows = [row for row in table.find_all("tr") if row.find_parent("table") is table]
		if not rows or rows[0].find("td") or not rows[0].find("th"):
			continue
		labels = [squash(th.get_text()) for th in rows[0].find_all("th")]
		labels = [label for label in labels if label]
		body = [[squash(td.get_text()) for td in row.find_all("td")] for row in rows[1:]]
		body = [cells for cells in body if len("".join(cells)) >= 8]
		if len(labels) < 2 or not body:
			continue
		for number, page in enumerate(pages, 1):
			has_row = any(all(cell in page for cell in cells) for cells in body)
			if has_row and not all(label in page for label in labels):
				title = " | ".join(th.get_text(" ", strip=True) for th in rows[0].find_all("th"))
				found.append((number, title))
	return found


def read_pages(pdf, pdf_path):
	from pypdf import PdfReader

	reader = PdfReader(io.BytesIO(pdf))
	sizes, blank = [], []
	for page in reader.pages:
		width, height = float(page.mediabox.width), float(page.mediabox.height)
		if (page.get("/Rotate") or 0) % 180:
			width, height = height, width
		sizes.append((round(width / 72 * 25.4), round(height / 72 * 25.4)))
	texts = [page.extract_text() or "" for page in reader.pages]
	if shutil.which("pdftotext"):
		result = subprocess.run(["pdftotext", "-layout", str(pdf_path), "-"], capture_output=True)
		better = result.stdout.decode("utf-8", "replace").split("\f")[: len(texts)]
		if result.returncode == 0 and len(better) == len(texts):
			texts = better
	for number, (page, text) in enumerate(zip(reader.pages, texts, strict=True), 1):
		resources = page.get("/Resources")
		images = resources.get_object().get("/XObject") if resources else None
		if not text.strip() and not images:
			blank.append(number)
	return texts, sizes, blank


def made_by(pdf):
	"""The engine that really made the PDF, from its metadata, or None when it does not say."""
	from pypdf import PdfReader

	metadata = PdfReader(io.BytesIO(pdf)).metadata or {}
	text = f"{metadata.get('/Producer')} {metadata.get('/Creator')}".casefold()
	return next((engine for word, engine in PDF_MAKERS.items() if word in text), None)


def size_name(size):
	for name, (width, height) in PAPER.items():
		for wide, high, turned in ((width, height, ""), (height, width, " landscape")):
			if abs(size[0] - wide) <= 1 and abs(size[1] - high) <= 1:
				return f"{name}{turned} ({size[0]} x {size[1]} mm)"
	return f"{size[0]} x {size[1]} mm"


def block_side_effects():
	import frappe
	import frappe.www.printview
	from frappe.core.doctype.access_log import access_log

	frappe.db.commit = lambda *args, **kwargs: None
	access_log.make_access_log = lambda *args, **kwargs: None
	frappe.www.printview.make_access_log = access_log.make_access_log

	def no_download():
		raise RuntimeError(
			"This format needs Chromium and this bench does not have it. "
			"Printing it on the site downloads Chromium. Pick another engine or install it first."
		)

	import importlib

	for path in ("frappe.utils.chromium.download", "frappe.utils.print_utils"):
		with contextlib.suppress(ImportError):
			module = importlib.import_module(path)
			if hasattr(module, "download_chromium"):
				module.download_chromium = no_download


def used_engine(print_format, wanted, major):
	if _site.is_editor_format(print_format) and major < 16:
		return "WeasyPrint"
	try:
		from frappe.utils.print_utils import resolve_pdf_generator
	except ImportError:
		return wanted or print_format.get("pdf_generator") or "wkhtmltopdf"
	return resolve_pdf_generator(print_format, wanted)


def render(args, print_format, letterhead, major):
	import frappe

	options = dict(print_format=print_format.name, letterhead=letterhead, no_letterhead=0 if letterhead else 1)
	html = frappe.get_print(args.doctype, args.name, pdf_generator=args.engine, **options)
	if _site.is_editor_format(print_format) and major < 16:
		from frappe.utils.weasyprint import PrintFormatGenerator

		doc = frappe.get_doc(args.doctype, args.name)
		return html, PrintFormatGenerator(print_format.name, doc, letterhead).render_pdf()
	pdf = frappe.get_print(args.doctype, args.name, as_pdf=True, pdf_generator=args.engine, **options)
	return html, pdf


def load_format(args, draft):
	"""Return the Print Format to render. A local file becomes a row that is rolled back later."""
	import frappe

	if args.format:
		if not frappe.db.exists("Print Format", args.format):
			_site.stop(f"Print Format {args.format!r} does not exist on {frappe.local.site}")
		print_format = frappe.get_doc("Print Format", args.format)
		if print_format.doc_type != args.doctype:
			_site.stop(f"{args.format!r} is a format of {print_format.doc_type}, not of {args.doctype}")
		if print_format.raw_printing or print_format.print_format_type == "JS":
			_site.stop(f"{args.format!r} is a raw or JS format, it has no PDF to check")
		return print_format
	values = {"doctype": "Print Format", "name": draft, "doc_type": args.doctype, "standard": "No"}
	if args.html:
		values.update(custom_format=1, print_format_type="Jinja", html=args.html.read_text())
	else:
		values.update(print_format_builder_beta=1, format_data=args.layout.read_text())
	if args.css:
		values["css"] = args.css.read_text()
	if args.engine:
		values["pdf_generator"] = args.engine
	return frappe.get_doc(values).insert(ignore_permissions=True)


def read_template(reader, print_format):
	"""Return the template source, and None when it cannot be checked."""
	import frappe

	if print_format.get("print_designer"):
		return None
	if print_format.custom_format or print_format.standard == "Yes" and not _site.is_editor_format(print_format):
		from frappe.www.printview import get_print_format

		source = get_print_format(reader.doctype, print_format)
		reader.read(source)
		return source
	if print_format.format_data:
		read_layout(reader, frappe.parse_json(print_format.format_data))
		return print_format.format_data
	return None


def main():
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("doctype", help="DocType of the record")
	parser.add_argument("name", help="record to print, best the one with the most rows")
	source = parser.add_mutually_exclusive_group(required=True)
	source.add_argument("--format", help="name of a saved Print Format")
	source.add_argument("--html", type=Path, help="local Jinja template that is not saved on the site")
	source.add_argument("--layout", type=Path, help="local editor layout (format_data JSON) that is not saved")
	parser.add_argument("--css", type=Path, help="CSS file to use with --html or --layout")
	parser.add_argument("--out", type=Path, required=True, help="folder for the HTML, PDF and page images")
	parser.add_argument("--engine", help="PDF engine, one that print_info.py lists")
	parser.add_argument("--letterhead", help="Letter Head to use (default: what the document would use)")
	parser.add_argument("--no-letterhead", action="store_true", help="print without a letter head")
	parser.add_argument("--expect", action="append", default=[], help="text the PDF must have, repeatable")
	_site.add_site_arguments(parser)
	args = parser.parse_args()
	for path in (args.html, args.layout, args.css):
		if path and not path.is_file():
			_site.stop(f"{path} is not a file")
	if args.css and args.format:
		_site.stop("--css works with --html or --layout, not with a saved format")
	for key in ("html", "layout", "css", "out"):
		if getattr(args, key):
			setattr(args, key, getattr(args, key).expanduser().absolute())
	bench = _site.connect(args)

	import frappe

	draft = f"render-check-{frappe.generate_hash(length=10)}"
	try:
		code = check(args, bench, draft)
	finally:
		frappe.db.rollback()
		frappe.clear_document_cache("Print Format", draft)
		frappe.destroy()
	sys.exit(code)


def check(args, bench, draft):
	import frappe
	from frappe.utils import cint

	major = int(frappe.__version__.split(".")[0])
	if not frappe.db.exists("DocType", args.doctype):
		_site.stop(f"DocType {args.doctype!r} does not exist on {frappe.local.site}")
	if not frappe.db.exists(args.doctype, args.name):
		_site.stop(f"{args.doctype} {args.name!r} does not exist on {frappe.local.site}")
	engines = _site.offered_engines()
	if args.engine and args.engine not in engines:
		_site.stop(f"this site does not offer {args.engine!r}. It offers: {', '.join(engines)}")

	block_side_effects()
	problems, notes = [], []
	doc = frappe.get_doc(args.doctype, args.name)
	reader = TemplateReader(args.doctype)
	try:
		print_format = load_format(args, draft)
		template = read_template(reader, print_format)
	except Exception as e:
		print(f"PROBLEM: the format cannot be read: {type(e).__name__}: {plain(e)}")
		return 1

	stored = print_format.get("pdf_generator")
	if args.format and stored and stored not in engines:
		problems.append(f"the format picks engine {stored!r}, this site offers: {', '.join(engines)}")

	settings = frappe.get_cached_doc("Print Settings")
	letterhead = args.letterhead
	if letterhead and not frappe.db.exists("Letter Head", letterhead):
		_site.stop(f"Letter Head {letterhead!r} does not exist on {frappe.local.site}")
	if not letterhead and not args.no_letterhead and cint(settings.with_letterhead):
		letterhead = _site.find_letter_head(doc)
		if template and _site.is_editor_format(print_format) and major >= 16:
			layout = frappe.parse_json(print_format.format_data)
			if isinstance(layout, dict) and "letter_head" in layout:
				letterhead = layout["letter_head"] or None

	for (doctype, fieldname), place in reader.wrong.items():
		problems.append(f"{doctype} has no field {fieldname!r} ({place.strip()})")
	for (doctype, fieldname), (fieldtype, place) in reader.raw.items():
		call = f'get_formatted("{fieldname}"{"" if doctype == args.doctype else ", doc"})'
		problems.append(f"{doctype}.{fieldname} is a {fieldtype} printed raw ({place}), use {call}")

	engine = used_engine(print_format, args.engine, major)
	ready, detail = _site.engine_state(engine, bench)
	if ready is False:
		_site.stop(f"cannot render with {engine}: {detail}")
	try:
		with contextlib.redirect_stdout(sys.stderr):
			html, pdf = render(args, print_format, letterhead, major)
	except Exception as e:
		for problem in problems:
			print(f"PROBLEM: {problem}")
		print(f"PROBLEM: the render failed: {type(e).__name__}: {plain(e)}")
		return 1

	args.out.mkdir(parents=True, exist_ok=True)
	base = re.sub(r"[^\w.-]+", "-", f"{args.format or (args.html or args.layout).stem}-{args.name}").strip("-")
	html_path, pdf_path = args.out / f"{base}.html", args.out / f"{base}.pdf"
	html_path.write_text(html, encoding="utf-8")
	pdf_path.write_bytes(pdf)
	texts, sizes, blank = read_pages(pdf, pdf_path)
	maker = made_by(pdf)
	if maker and maker != engine:
		note = f"{engine} was picked but {maker} made this PDF, Frappe used another engine for this page"
		if (engine, maker) == ("chrome", "PlutoPrint"):
			note += ". Picking chrome does not force Chromium on this version, see the engine list in SKILL.md"
		notes.append(note)

	for old in args.out.glob("*.png"):
		if re.fullmatch(re.escape(base) + r"-page-\d+\.png", old.name):
			old.unlink()
	if shutil.which("pdftoppm"):
		subprocess.run(["pdftoppm", "-r", "80", "-png", str(pdf_path), str(args.out / f"{base}-page")], check=False)
	images = sorted(p for p in args.out.glob("*.png") if p.name.startswith(f"{base}-page-"))

	for number in blank:
		problems.append(f"page {number} is blank")
	if not any(text.strip() for text in texts):
		notes.append("the PDF has no text, so values were not checked")
	else:
		groups = {}
		for conditional, line in missing_values(doc, reader.printed, texts):
			groups.setdefault((conditional, line.split(":")[0].split(" row ")[0]), []).append(line)
		for (conditional, _), lines in groups.items():
			more = f" and {len(lines) - 1} more rows" if len(lines) > 1 else ""
			if conditional:
				notes.append(f"not in the PDF, it sits behind a condition: {lines[0]}{more}")
			else:
				problems.append(f"value missing from the PDF: {lines[0]}{more}")
		for page, title in headers_not_repeated(html, texts):
			problems.append(f"page {page} has table rows without their header: {title}")
	squashed = squash("".join(texts))
	for expected in args.expect:
		if squash(expected) not in squashed:
			problems.append(f"expected text is not in the PDF: {expected!r}")
	if "no such element" in html or "nosuchelement" in squashed:
		problems.append("the output has 'no such element', a template variable does not exist")
	if any(re.search(r"(?<![\w-])None(?![\w-])", text) for text in texts):
		notes.append("the PDF prints the word None, most likely an empty value")

	if template is None:
		notes.append("the fieldnames of this kind of format cannot be checked here")
	elif print_format.custom_format:
		if letterhead and "letter_head" not in template:
			notes.append(f"the template never prints letter_head, so {letterhead!r} is left out")
		if re.search(r"{%-?\s*(include|import|from|extends)\b", template):
			notes.append("fieldnames inside included templates are not checked")
	if doc.meta.is_submittable and doc.docstatus == 0 and cint(settings.add_draft_heading):
		if 'document-status="draft"' not in html:
			notes.append("this record is a draft and the format prints no DRAFT heading")
		else:
			notes.append("this record is a draft, use a submitted one for the final look")
	unused = [
		df.fieldname
		for df in doc.meta.fields
		if template and not df.print_hide and not df.hidden and doc.get(df.fieldname)
		and df.fieldtype not in NOT_TEXT - {"Table"}
		and df.fieldname != "letter_head"
		and (args.doctype, df.fieldname) not in reader.mentioned
	]  # fmt: skip
	if unused:
		notes.append(f"the record has values this format never uses: {', '.join(unused)}")

	print(f"Format:      {args.format or f'{args.html or args.layout} (not saved)'}")
	print(f"Record:      {args.doctype} {args.name} on {frappe.local.site}, Frappe {frappe.__version__}")
	print(f"Engine:      {maker or engine}")
	print(f"Letter head: {letterhead or 'none'}")
	print(f"Pages:       {len(texts)}, {', '.join(dict.fromkeys(size_name(size) for size in sizes))}")
	print(f"HTML:        {html_path}\nPDF:         {pdf_path}")
	if images:
		print(f"Images:      {images[0]}" + (f" to {images[-1].name}" if len(images) > 1 else ""))
	else:
		print("Images:      none, install poppler (pdftoppm) or open the PDF")
	for note in notes:
		print(f"NOTE: {note}")
	for problem in problems:
		print(f"PROBLEM: {problem}")
	print(f"\n{len(problems)} problem(s). Now look at every page: the script cannot see a cut or ugly layout.")
	return 1 if problems else 0


if __name__ == "__main__":
	main()
