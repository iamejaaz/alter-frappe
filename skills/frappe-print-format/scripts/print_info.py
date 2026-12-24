#!/usr/bin/env python3
"""Show what a site can print for a DocType: version, PDF engines, formats, letter head. Read only."""

import argparse
import json
import sys

sys.dont_write_bytecode = True
import _site  # noqa: E402


def kind_of(row, major):
	if row.raw_printing:
		return "raw commands"
	if row.print_designer:
		return "Print Designer"
	if row.print_format_type == "JS":
		return "JS"
	if row.custom_format:
		return "Jinja (custom HTML)"
	if _site.is_editor_format(row):
		if row.format_data:
			return "editor"
		if major < 16:
			return "editor, no layout saved, has no PDF until a layout is saved"
		return "editor, no layout saved, prints the standard layout"
	try:
		if isinstance(json.loads(row.format_data or ""), list):
			return "classic builder"
	except ValueError:
		pass
	return "Jinja (file in the app)" if row.standard == "Yes" else "standard layout"


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("doctype", help='DocType to print, for example "Sales Invoice"')
	_site.add_site_arguments(parser)
	args = parser.parse_args()
	bench = _site.connect(args)

	import frappe

	if not frappe.db.exists("DocType", args.doctype):
		_site.stop(f"DocType {args.doctype!r} does not exist on {frappe.local.site}")
	meta = frappe.get_meta(args.doctype)
	major = int(frappe.__version__.split(".")[0])
	settings = frappe.get_cached_doc("Print Settings")

	print(f"Site:        {frappe.local.site}, Frappe {frappe.__version__}")
	tables = ", ".join(f"{df.fieldname} ({df.options})" for df in meta.get_table_fields())
	print(f"DocType:     {meta.name}, {'submittable' if meta.is_submittable else 'not submittable'}")
	print(f"Tables:      {tables or 'none'}")
	print(f"Records:     {'single' if meta.issingle else 'none' if not frappe.db.count(meta.name) else 'yes'}")

	print("\nPDF engines a Print Format can pick on this site:")
	for engine in _site.offered_engines():
		print(f"  {engine}: {_site.engine_state(engine, bench)[1]}")
	print(f"  Used when a format picks none: {_site.default_engine()}")
	if major < 16:
		state = _site.engine_state("WeasyPrint", bench)[1]
		print(f"  Editor formats always print with WeasyPrint on this version ({state})")

	print("\nPrint Settings:")
	print(f"  Page size: {settings.pdf_page_size}")
	for fieldname in ("with_letterhead", "repeat_header_footer", "add_draft_heading", "allow_print_for_draft"):
		print(f"  {settings.meta.get_label(fieldname)}: {'on' if settings.get(fieldname) else 'off'}")

	print(f"\nDefault letter head: {_site.find_letter_head() or 'none'}")
	default = meta.default_print_format
	missing = default and default != "Standard" and not frappe.db.exists("Print Format", default)
	print(f"Default format:      {default or 'Standard'}{' (does not exist)' if missing else ''}")

	columns = frappe.get_meta("Print Format").get_valid_columns()
	wanted = (
		"name", "standard", "custom_format", "raw_printing", "print_format_type", "disabled",
		"print_format_builder_beta", "print_designer", "pdf_generator", "format_data",
	)  # fmt: skip
	rows = frappe.get_all(
		"Print Format",
		filters={"doc_type": meta.name},
		fields=[column for column in wanted if column in columns],
		order_by="name",
	)
	print(f"\nPrint formats ({len(rows)}):")
	for row in rows:
		details = [kind_of(row, major), f"engine {row.pdf_generator or 'not set'}"]
		if row.standard == "Yes":
			details.append("ships with an app")
		if row.disabled:
			details.append("disabled")
		print(f"  {row.name}: {', '.join(details)}")

	skill = bench / "apps" / "frappe" / "skills" / "print-formats" / "SKILL.md"
	print(f"\nPrint skill in this bench: {skill if skill.exists() else 'none, use the guide in this skill'}")
	frappe.destroy()


if __name__ == "__main__":
	main()
