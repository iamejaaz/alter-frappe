---
name: frappe-print-format
description: "Make or fix a Frappe print format that works on the version the site runs (v15, v16 or develop), and prove it by rendering a real record to PDF. Use for a print format, invoice PDF, letter head, PDF layout, page break, a table header that does not repeat, a blank PDF, or when a print looks wrong."
---

# Frappe print format

The PDF engine, the editor layout and the letter head rules differ per version. Look at the site first, and never hand over a format you did not render. `<skill>` below is this folder. Run the scripts from inside the bench, or pass `--bench <folder>`. Pass `--site <site>`, or they use the bench's default site.

## 1. Look at the site

```sh
python3 <skill>/scripts/print_info.py "Sales Invoice" --site <site>
```

It prints the Frappe version, the engines this site offers, the existing formats and the default letter head.

**If its last line gives a path to a print skill, read that file and follow it for writing the format.** It matches the code on that bench. Come back only for step 4. If it says `none`, go on here.

Then read the fields. Take every fieldname from the meta, never from memory:

```python
# bench --site <site> console
[(f.fieldname, f.fieldtype, f.options) for f in frappe.get_meta("Sales Invoice").fields]
```

Pick a record with many rows and one with few. When you fix a format, render it before you change it, so you know what was wrong, and change only what was asked.

## 2. Choose the kind and the engine

| | v15 | v16 | develop |
| --- | --- | --- | --- |
| Engines | wkhtmltopdf | wkhtmltopdf, chrome, PlutoPrint, Typst, WeasyPrint | chrome, PlutoPrint, Typst |
| Jinja format prints with | wkhtmltopdf | its `pdf_generator`, else Print Settings | PlutoPrint or Chromium, Frappe decides (see below) |
| Editor format prints with | WeasyPrint, always | chrome, unless it is stored on PlutoPrint, Typst or WeasyPrint | Typst if it picks Typst, else PlutoPrint or Chromium, Frappe decides (see below) |

- Set `pdf_generator` only to a value `print_info.py` lists. On v15 leave it alone. On v16 do not start a new format on WeasyPrint, saving refuses it. An old editor format stored on WeasyPrint still prints with WeasyPrint until you change its `pdf_generator`, so check that value before you fix one.
- **On develop, picking chrome does not give you Chromium.** With chrome or PlutoPrint picked, Frappe prints with PlutoPrint whenever PlutoPrint can render the page. It uses Chromium only when the page has a script (an `onclick` counts), CSS grid or a barcode field, when the caller passes a `page-ranges` option, when Tagged PDF is on in Print Settings, or when PlutoPrint is not installed. The page around a Jinja template can have a script of its own, so a plain Jinja format can also come out of Chromium. Read the `Engine:` line of `render_check.py` to know which one made the PDF. v16 does use Chromium when chrome is picked.
- **Use an editor format by default.** Users can change it later without code. It is `print_format_builder_beta = 1` with the layout in `format_data`. One odd part goes in an HTML block inside it.
- Use Jinja (`custom_format = 1`, `print_format_type = "Jinja"`, `html`) only when the layout cannot be built from sections, columns and tables.
- Keep the kind of an existing format. Never edit one that ships with an app (`standard = Yes`): copy it under a new name.

What each engine cannot do:

- wkhtmltopdf is an old WebKit: no CSS grid, no modern flexbox, no CSS variables. Lay out with tables. It loads the site's CSS over HTTP, so a PDF without styles usually means the site is not running.
- PlutoPrint does not run scripts or draw CSS grid. Frappe uses Chromium for such a format.
- Typst prints editor formats only, without HTML blocks.

## 3. Write it

### Editor layout

This shape works on v15 and v16. Save it as a local file, `layout.json`:

```json
{
  "header": "",
  "sections": [
    {"label": "", "columns": [{"label": "", "fields": [
      {"fieldname": "title", "fieldtype": "HTML", "custom": 1, "html": "<h2>Invoice {{ doc.name }}</h2>"}
    ]}]},
    {"label": "", "columns": [
      {"label": "", "fields": [{"fieldname": "customer_name", "fieldtype": "Data", "label": "Bill to"}]},
      {"label": "", "fields": [{"fieldname": "posting_date", "fieldtype": "Date", "label": "Date"}]}
    ]},
    {"label": "", "columns": [{"label": "", "fields": [
      {"fieldname": "items", "fieldtype": "Table", "label": "Items", "options": "Sales Invoice Item", "table_columns": [
        {"fieldname": "item_name", "fieldtype": "Data", "label": "Item", "width": 55},
        {"fieldname": "qty", "fieldtype": "Float", "label": "Qty", "width": 15},
        {"fieldname": "amount", "fieldtype": "Currency", "label": "Amount", "width": 30}
      ]}
    ]}]},
    {"label": "", "columns": [
      {"label": "", "fields": []},
      {"label": "", "fields": [{"fieldname": "grand_total", "fieldtype": "Currency", "label": "Total"}]}
    ]}
  ]
}
```

- Table `width` is a percent. Values are formatted and the table header repeats by itself.
- An HTML block, like the title above, takes any Jinja with `doc`.
- Leave `header` empty. On v15 it is a Jinja string that prints only when a letter head prints too.
- `"page_break": true` on a section starts a new page **after** it on v15 and v16.
- For anything more, do not guess keys. Build it once in the site's Print Format Editor and read its `format_data`, or read `frappe/templates/print_format/` on the bench.
- Margins (mm), `font`, `font_size` (px) and `page_number` (such as `Bottom Center`) are fields of the Print Format, not of the layout.

### Jinja template

Save it as a local file, `format.html`:

```html
{%- from "templates/print_formats/standard_macros.html" import add_header -%}
{{ add_header(0, 1, doc, letter_head, no_letterhead, footer, print_settings) }}
<p>{{ doc.customer_name }}<br>{{ doc.get_formatted("posting_date") }}</p>
<table class="table table-bordered">
  <thead><tr><th>Item</th><th class="text-right">Amount</th></tr></thead>
  <tbody>
    {% for row in doc.items %}
    <tr><td>{{ row.item_name }}</td><td class="text-right">{{ row.get_formatted("amount", doc) }}</td></tr>
    {% endfor %}
  </tbody>
</table>
<p class="text-right"><b>{{ doc.get_formatted("grand_total") }}</b></p>
{% if footer and not no_letterhead %}<div class="letter-head-footer">{{ footer }}</div>{% endif %}
```

- **Title:** `add_header` prints the letter head, the DocType as title with the number under it, and the DRAFT or CANCELLED line. Do not add a second title. For your own title, leave `add_header` out and print `letter_head`, the title and the draft line yourself.
- **Values:** `doc.get_formatted("field")` for currency, dates and numbers. In a child row pass the parent, `row.get_formatted("rate", doc)`, so the currency is right. A wrong name in `get_formatted` prints nothing and raises no error. A wrong name in `{{ doc.x }}` prints the text "no such element".
- **Empty values:** wrap them, `{% if doc.due_date %}`. A bare `{{ doc.due_date }}` prints `None`.
- **Repeated table header:** the header row must be in `<thead>` and the rows in `<tbody>`. A header row inside `<tbody>` prints once.
- **Page breaks:** `<div style="page-break-before: always"></div>` starts a page. `style="page-break-inside: avoid"` keeps a totals or signature block whole. Do not put it on a long table.
- **Margins:** `.print-format { margin-top: 15mm; margin-bottom: 15mm; }` in the format's CSS works with wkhtmltopdf, chrome and PlutoPrint.
- **Header and footer on every page:** `<div id="header-html" class="hidden-pdf">` and `<div id="footer-html" class="visible-pdf">`. Page numbers there are `<span class="page"></span>` and `<span class="topage"></span>`.

### Letter head

The first one found wins:

1. The one chosen when printing.
2. `letter_head` in the layout, for editor formats on v16 and develop.
3. The document's `letter_head` field.
4. The default Letter Head.

On v15 an editor format prints only the one that is passed to it. The Print view passes the one selected there, which starts as the document's own or the default one. A Jinja format prints no letter head unless the template prints `letter_head`, as `add_header` does above. Put company details in the Letter Head, not in each format.

### Draft heading

A submittable record in draft prints DRAFT when Print Settings has "Always add Draft Heading" on. `add_header` does this for Jinja, and editor formats do it from v16. On v15 an editor format needs an HTML block: `{% if doc.docstatus == 0 %}<h4>DRAFT</h4>{% endif %}`.

## 4. Render and check

Check the local file before you save anything on the site:

```sh
python3 <skill>/scripts/render_check.py "Sales Invoice" <record> --layout layout.json --out <folder> --site <site>
python3 <skill>/scripts/render_check.py "Sales Invoice" <record> --html format.html --out <folder> --site <site>
python3 <skill>/scripts/render_check.py "Sales Invoice" <record> --format "Example Invoice" --out <folder> --site <site>
```

It writes the HTML, the PDF and one image per page to `<folder>`, and rolls back. The images need poppler (`pdftoppm`): install it first with `brew install poppler` or `apt install poppler-utils`. Without it, open the PDF itself. It fails on fieldnames that do not exist, raw currency and dates, values missing from the PDF, blank pages, and table rows without their header. Add `--expect "text"` for text that must be there, `--engine` to pick an engine, and read the `Engine:` line for the one that really made the PDF. The files hold the record's data, so keep the folder out of git.

1. Fix every `PROBLEM` and read every `NOTE`.
2. **Open the page images and look at each one.** Is something cut, overlapping, wrapped badly, or alone on the last page? The script cannot see that. When a table row is cut or sits under the repeated header, render with another engine before you change the layout, it can be the engine. On v16 pass `--engine`. On develop `--engine chrome` can repeat the PlutoPrint render, so put `<script></script>` in a copy of the local file (for a layout, in the `html` of an HTML block) and render that: the `Engine:` line must say chrome. If you cannot open images, say so.
3. Run it for the record with many rows and the one with few, submitted if the DocType can be submitted.

Then save it, and run the check once more with `--format`:

```python
# bench --site <site> console
frappe.get_doc({
    "doctype": "Print Format", "name": "Example Invoice", "doc_type": "Sales Invoice",
    "print_format_builder_beta": 1, "format_data": open("/path/to/layout.json").read(),
    "margin_top": 15, "margin_bottom": 15, "margin_left": 15, "margin_right": 15,
}).insert()
frappe.db.commit()
```

For Jinja, replace the `print_format_builder_beta` and `format_data` line with `"custom_format": 1, "print_format_type": "Jinja", "html": open("/path/to/format.html").read()`. To change a saved format, load it, set the field and `save()`. Do not make it the default format unless asked.

Report the format's name, its kind and engine, the records you rendered with their page counts, and what you did not check.

## Source

The full guide for develop is [skills/print-formats](https://github.com/frappe/frappe/tree/develop/skills/print-formats) in frappe/frappe. Its layout keys and engine advice are for develop, so do not copy them to v15 or v16.
