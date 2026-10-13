# badria_pwa.manufacturing.wastage - "Combine Wastage" on a submitted
# Production entry: the wastage it produced (frying stone, cutting, packing,
# ...) is sold as one item, so this drafts a standard Repack entry that
# consumes those rows and produces their total kg as the combined item.
# Core Repack gives the one finished item the full cost of what it consumes.
# The draft links back through custom_wastage_source, so one production
# entry is combined only once.

import frappe
from frappe import _
from frappe.utils import flt

from badria_pwa.manufacturing import is_production_entry
from badria_pwa.manufacturing.production_costing import get_kg_per_stock_unit
from badria_pwa.manufacturing.production_data import is_wastage_row

REPACK_STOCK_ENTRY_TYPE = "Repack"


@frappe.whitelist()
def get_wastage_repack(source_name):
	"""The existing (not cancelled) combine entry for this production entry."""
	frappe.has_permission("Stock Entry", "read", throw=True)
	return frappe.db.get_value(
		"Stock Entry", {"custom_wastage_source": source_name, "docstatus": ["<", 2]}, "name"
	)


@frappe.whitelist()
def make_wastage_repack(source_name, target_item, warehouse=None):
	"""Create the draft Repack and return its name (or the existing one)."""
	frappe.has_permission("Stock Entry", "create", throw=True)
	source = frappe.get_doc("Stock Entry", source_name)
	source.check_permission("read")

	if source.docstatus != 1 or not is_production_entry(source):
		frappe.throw(_("Wastage can only be combined from a submitted Production entry."))

	existing = get_wastage_repack(source_name)
	if existing:
		return existing

	rows = [
		d
		for d in source.items
		if d.t_warehouse and not d.s_warehouse and is_wastage_row(d) and flt(d.transfer_qty) > 0
	]
	if not rows:
		frappe.throw(_("{0} has no wastage rows.").format(source_name))
	if any(d.item_code == target_item for d in rows):
		frappe.throw(_("{0} is one of the wastage items being combined.").format(frappe.bold(target_item)))

	target_stock_uom = frappe.get_cached_value("Item", target_item, "stock_uom")
	kg_per_unit = get_kg_per_stock_unit(target_item, target_stock_uom)
	if not kg_per_unit:
		frappe.throw(
			_("Give {0} a weight first: stock UOM Kg, or Weight Per Unit on the Item.").format(
				frappe.bold(target_item)
			)
		)
	total_kg = sum(
		flt(d.custom_weight_kg) or flt(d.transfer_qty) * get_kg_per_stock_unit(d.item_code, d.stock_uom)
		for d in rows
	)

	se = frappe.new_doc("Stock Entry")
	se.stock_entry_type = REPACK_STOCK_ENTRY_TYPE
	se.company = source.company
	se.custom_wastage_source = source.name
	se.remarks = _("Wastage of {0} combined into {1}").format(source.name, target_item)
	for d in rows:
		se.append(
			"items",
			{
				"item_code": d.item_code,
				"qty": flt(d.transfer_qty),
				"uom": d.stock_uom,
				"stock_uom": d.stock_uom,
				"conversion_factor": 1,
				"s_warehouse": d.t_warehouse,
			},
		)
	se.append(
		"items",
		{
			"item_code": target_item,
			"qty": total_kg / kg_per_unit,
			"uom": target_stock_uom,
			"stock_uom": target_stock_uom,
			"conversion_factor": 1,
			"t_warehouse": warehouse or rows[0].t_warehouse,
			"is_finished_item": 1,
		},
	)
	se.insert()
	return se.name
