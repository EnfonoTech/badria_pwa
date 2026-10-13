# Copyright (c) 2026, Enfono and contributors
# For license information, please see license.txt
#
# Weight analysis of submitted Production Stock Entries (the daily production
# sheet), per entry or totalled by day / template / month. Percentages are of
# the dough weight and are recomputed from the totals, so a grouped row is a
# weighted figure, not an average of averages.

import frappe
from frappe import _
from frappe.utils import flt, getdate

from badria_pwa.manufacturing import PRODUCTION_STOCK_ENTRY_TYPE
from badria_pwa.manufacturing.production_data import WASTAGE_ITEM_GROUP

SUM_FIELDS = (
	"entries",
	"batches",
	"balls",
	"gas",
	"raw_kg",
	"dough_kg",
	"water_kg",
	"final_kg",
	"wastage_kg",
	"loss_kg",
	"flour_bags",
	"final_value",
	"wastage_value",
	# kg of entries that have a ball count, so % of dough stay consistent
	"raw_kg_d",
	"final_kg_d",
	"wastage_kg_d",
	# final kg of entries that record flour, for kg per bag
	"final_kg_b",
)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = get_data(filters)
	return get_columns(filters), data, None, get_chart(data)


def get_chart(data):
	"""Where the dough went, per row: final product, wastage and frying loss
	as % of dough. Rows without a ball count have no dough and are skipped."""
	rows = [r for r in data if not r.get("is_total") and flt(r.dough_kg)]
	if not rows:
		return None
	return {
		"data": {
			"labels": [str(r.group) for r in rows],
			"datasets": [
				{"name": _("Final %"), "values": [flt(r.final_pct, 1) for r in rows]},
				{"name": _("Wastage %"), "values": [flt(r.wastage_pct, 1) for r in rows]},
				{"name": _("Frying Loss %"), "values": [flt(r.frying_loss_pct, 1) for r in rows]},
			],
		},
		"type": "line",
		"fieldtype": "Percent",
	}


def get_columns(filters):
	group_by = filters.get("group_by") or "Entry"
	first = {
		"Entry": {"label": _("Stock Entry"), "fieldname": "group", "fieldtype": "Link", "options": "Stock Entry", "width": 160},
		"Day": {"label": _("Date"), "fieldname": "group", "fieldtype": "Date", "width": 100},
		"Production Template": {"label": _("Production Template"), "fieldname": "group", "fieldtype": "Link", "options": "Production Template", "width": 160},
		"Month": {"label": _("Month"), "fieldname": "group", "fieldtype": "Data", "width": 90},
	}[group_by]

	columns = [first]
	if group_by == "Entry":
		columns += [
			{"label": _("Date"), "fieldname": "posting_date", "fieldtype": "Date", "width": 95},
			{"label": _("Template"), "fieldname": "template", "fieldtype": "Link", "options": "Production Template", "width": 130},
			{"label": _("Shift"), "fieldname": "shift_type", "fieldtype": "Link", "options": "Shift Type", "width": 100},
		]
	else:
		columns.append({"label": _("Entries"), "fieldname": "entries", "fieldtype": "Int", "width": 70})

	def col(label, fieldname, fieldtype="Float", width=105):
		return {"label": label, "fieldname": fieldname, "fieldtype": fieldtype, "width": width}

	return columns + [
		col(_("Batches"), "batches", "Int", 75),
		col(_("Balls"), "balls", "Int", 75),
		col(_("Gas Cyl."), "gas", "Float", 75),
		col(_("Raw Material Kg"), "raw_kg"),
		col(_("Dough Kg"), "dough_kg"),
		col(_("Water %"), "water_pct", "Percent", 85),
		col(_("Final Product Kg"), "final_kg"),
		col(_("Final %"), "final_pct", "Percent", 85),
		col(_("Wastage Kg"), "wastage_kg"),
		col(_("Wastage %"), "wastage_pct", "Percent", 85),
		col(_("Frying Loss Kg"), "loss_kg"),
		col(_("Frying Loss %"), "frying_loss_pct", "Percent", 95),
		col(_("Flour Bags"), "flour_bags", "Float", 85),
		col(_("Kg per Bag"), "kg_per_bag", "Float", 90),
		col(_("Final Product Value"), "final_value", "Currency", 130),
		col(_("Cost per Kg"), "cost_per_kg", "Currency", 100),
		col(_("Wastage Value"), "wastage_value", "Currency", 110),
	]


def get_data(filters):
	entries = get_entries(filters)
	if not entries:
		return []

	values = get_output_values([e.name for e in entries])
	group_by = filters.get("group_by") or "Entry"

	groups = {}
	for e in entries:
		key = {
			"Entry": e.name,
			"Day": e.posting_date,
			"Production Template": e.template or _("(No Template)"),
			"Month": getdate(e.posting_date).strftime("%Y-%m"),
		}[group_by]
		row = groups.get(key)
		if not row:
			row = groups[key] = frappe._dict({f: 0.0 for f in SUM_FIELDS}, group=key)
			if group_by == "Entry":
				row.update(posting_date=e.posting_date, template=e.template, shift_type=e.shift_type)
		value = values.get(e.name) or {}
		e.final_kg = flt(value.get("final_kg"))
		e.wastage_kg = flt(value.get("wastage_kg"))
		add_entry(row, e, value)

	data = [finish(row) for row in groups.values()]
	if len(data) > 1:
		total = frappe._dict({f: sum(flt(r[f]) for r in data) for f in SUM_FIELDS}, group=_("Total"), is_total=1)
		data.append(finish(total))
	return data


def get_entries(filters):
	conditions = {
		"docstatus": 1,
		"stock_entry_type": PRODUCTION_STOCK_ENTRY_TYPE,
		"company": filters.company,
		"posting_date": ["between", [filters.from_date, filters.to_date]],
	}
	if filters.get("production_template"):
		conditions["custom_production_template"] = filters.production_template
	if filters.get("shift_type"):
		conditions["custom_shift_type"] = filters.shift_type

	return frappe.get_all(
		"Stock Entry",
		filters=conditions,
		fields=[
			"name",
			"posting_date",
			"custom_production_template as template",
			"custom_shift_type as shift_type",
			"custom_no_of_batches as batches",
			"custom_no_of_balls as balls",
			"custom_gas_cylinders as gas",
			"custom_raw_material_weight as raw_kg",
			"custom_dough_weight as dough_kg",
			"custom_water_weight as water_kg",
			"custom_frying_loss as loss_kg",
			"custom_flour_bags as flour_bags",
		],
		order_by="posting_date, posting_time, name",
	)


def get_output_values(names):
	"""{entry: {final, wastage, final_kg, wastage_kg}} from the produced rows,
	so entries saved before the Production Data fields existed still count."""
	rows = frappe.db.sql(
		"""
		select parent,
			sum(case when is_scrap_item = 1 or item_group = %(wastage)s then 0 else amount end) as final,
			sum(case when is_scrap_item = 1 or item_group = %(wastage)s then amount else 0 end) as wastage,
			sum(case when is_scrap_item = 1 or item_group = %(wastage)s then 0 else custom_weight_kg end) as final_kg,
			sum(case when is_scrap_item = 1 or item_group = %(wastage)s then custom_weight_kg else 0 end) as wastage_kg
		from `tabStock Entry Detail`
		where parent in %(names)s
			and ifnull(t_warehouse, '') != '' and ifnull(s_warehouse, '') = ''
		group by parent
		""",
		{"names": names, "wastage": WASTAGE_ITEM_GROUP},
		as_dict=True,
	)
	return {r.parent: r for r in rows}


def add_entry(row, e, value):
	row.entries += 1
	for field in ("batches", "balls", "gas", "raw_kg", "dough_kg", "water_kg", "final_kg", "wastage_kg", "loss_kg", "flour_bags"):
		row[field] += flt(e.get(field))
	if flt(e.dough_kg):
		row.raw_kg_d += flt(e.raw_kg)
		row.final_kg_d += flt(e.final_kg)
		row.wastage_kg_d += flt(e.wastage_kg)
	if flt(e.flour_bags):
		row.final_kg_b += flt(e.final_kg)
	row.final_value += flt(value.get("final"))
	row.wastage_value += flt(value.get("wastage"))


def finish(row):
	dough = flt(row.dough_kg)

	def pct(kg):
		return flt(kg) / dough * 100 if dough else 0

	row.water_pct = pct(row.water_kg)
	row.final_pct = pct(row.final_kg_d)
	row.wastage_pct = pct(row.wastage_kg_d)
	row.frying_loss_pct = pct(row.loss_kg)
	row.kg_per_bag = flt(row.final_kg_b) / flt(row.flour_bags) if flt(row.flour_bags) else 0
	row.cost_per_kg = flt(row.final_value) / flt(row.final_kg) if flt(row.final_kg) else 0
	return row
