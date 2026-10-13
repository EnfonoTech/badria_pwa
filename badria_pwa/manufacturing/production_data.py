# badria_pwa.manufacturing.production_data - The "Production Data" tab of a
# Production Stock Entry: the weight analysis of the daily production sheet.
#
#   Dough weight        = No. of Balls x Ball Weight          (the 100% base)
#   Raw material weight = kg of every consumed row (Bag, Tray, Gram ... via
#                         the Item's UOM conversions / Weight Per Unit);
#                         auto packing rows are not raw material
#   Water & mixing      = Dough - Raw material (water is not a stock item)
#   Final product       = kg of the produced rows that are not wastage
#   Wastage             = kg of rows in Item Group "Wastage" (or ticked scrap)
#   Frying weight loss  = Dough - Final product - Wastage
#   Flour bags          = kg of "Count as Flour" items / Flour Bag Weight
#   Weight per bag      = Final product / Flour bags
#   Extra balls         = Balls - Batches x Balls per Batch
#
# Ball weight, balls per batch and flour bag weight default from the linked
# Production Template (then 0.94 / 120 / 45) and can be changed per entry.
# Odd figures only warn: the entry is still saved.

import frappe
from frappe import _
from frappe.utils import cint, flt

from badria_pwa.manufacturing.production_costing import get_kg_per_stock_unit

WASTAGE_ITEM_GROUP = "Wastage"

# entry field -> (Production Template field, fallback)
DEFAULTS = {
	"custom_ball_weight": ("ball_weight", 0.94),
	"custom_balls_per_batch": ("balls_per_batch", 120),
	"custom_flour_bag_weight": ("flour_bag_weight", 45),
}
DEFAULT_MAX_FRYING_LOSS_PCT = 10


def set_production_data(doc):
	template = _get_template(doc)
	for field, (template_field, fallback) in DEFAULTS.items():
		if not flt(doc.get(field)):
			value = flt(template.get(template_field)) if template else 0
			doc.set(field, value or fallback)

	raw_kg, flour_kg, unweighed = 0.0, 0.0, set()
	for d in doc.items:
		if not (d.s_warehouse and not d.t_warehouse):
			continue
		if d.get("custom_is_auto_packing"):
			d.custom_weight_kg = 0
			continue
		kg_per_unit = get_kg_per_stock_unit(d.item_code, d.stock_uom)
		d.custom_weight_kg = flt(d.transfer_qty) * kg_per_unit
		if not kg_per_unit and flt(d.transfer_qty):
			unweighed.add(d.item_code)
		raw_kg += d.custom_weight_kg
		if frappe.get_cached_value("Item", d.item_code, "custom_count_as_flour"):
			flour_kg += d.custom_weight_kg

	final_kg, wastage_kg = 0.0, 0.0
	for d in doc.items:
		if not (d.t_warehouse and not d.s_warehouse):
			continue
		if not flt(d.get("custom_weight_kg")):
			# Manually priced rows are not weighed by the cost allocation.
			d.custom_weight_kg = flt(d.transfer_qty) * get_kg_per_stock_unit(d.item_code, d.stock_uom)
		if is_wastage_row(d):
			wastage_kg += flt(d.custom_weight_kg)
		else:
			final_kg += flt(d.custom_weight_kg)

	balls = cint(doc.custom_no_of_balls)
	batches = cint(doc.custom_no_of_batches)
	dough_kg = balls * flt(doc.custom_ball_weight)

	doc.custom_raw_material_weight = raw_kg
	doc.custom_final_product_weight = final_kg
	doc.custom_wastage_weight = wastage_kg
	doc.custom_dough_weight = dough_kg
	doc.custom_water_weight = dough_kg - raw_kg if dough_kg else 0
	doc.custom_frying_loss = dough_kg - final_kg - wastage_kg if dough_kg else 0
	for field, kg in (
		("custom_raw_material_pct", raw_kg),
		("custom_water_pct", doc.custom_water_weight),
		("custom_final_product_pct", final_kg),
		("custom_wastage_pct", wastage_kg),
		("custom_frying_loss_pct", doc.custom_frying_loss),
	):
		doc.set(field, kg / dough_kg * 100 if dough_kg else 0)

	bag_weight = flt(doc.custom_flour_bag_weight)
	doc.custom_flour_bags = flour_kg / bag_weight if bag_weight else 0
	doc.custom_weight_per_bag = final_kg / doc.custom_flour_bags if doc.custom_flour_bags else 0
	doc.custom_extra_balls = balls - batches * cint(doc.custom_balls_per_batch) if balls and batches else 0

	max_loss_pct = (
		flt(template.get("max_frying_loss_pct")) if template else 0
	) or DEFAULT_MAX_FRYING_LOSS_PCT
	_warn(doc, raw_kg, unweighed, max_loss_pct)


def is_wastage_row(d):
	item_group = d.get("item_group") or frappe.get_cached_value("Item", d.item_code, "item_group")
	return bool(d.is_scrap_item or item_group == WASTAGE_ITEM_GROUP)


def _get_template(doc):
	name = doc.get("custom_production_template")
	if name and frappe.db.exists("Production Template", name):
		return frappe.get_cached_doc("Production Template", name)


def _warn(doc, raw_kg, unweighed, max_loss_pct):
	messages = []
	if unweighed:
		messages.append(
			_("These raw materials have no weight and are left out of Raw Material Weight: {0}").format(
				", ".join(frappe.bold(i) for i in sorted(unweighed))
			)
		)
	if raw_kg and not doc.custom_dough_weight:
		messages.append(_("Enter No. of Balls to work out the dough weight, water and frying loss."))
	if doc.custom_dough_weight:
		if doc.custom_water_weight < 0:
			messages.append(
				_("Raw material ({0} kg) weighs more than the dough ({1} kg). Check No. of Balls and Ball Weight.").format(
					flt(doc.custom_raw_material_weight, 2), flt(doc.custom_dough_weight, 2)
				)
			)
		if doc.custom_frying_loss < 0:
			messages.append(
				_(
					"Frying weight loss is negative ({0} kg): products and wastage weigh more than the dough."
					" Check No. of Balls, Ball Weight and the wastage quantities."
				).format(flt(doc.custom_frying_loss, 2))
			)
		elif doc.custom_frying_loss_pct > max_loss_pct:
			messages.append(
				_("Frying weight loss is {0}%, above the limit of {1}%.").format(
					flt(doc.custom_frying_loss_pct, 1), flt(max_loss_pct, 1)
				)
			)

	if messages:
		frappe.msgprint(
			"<br><br>".join(messages), title=_("Check Production Data"), indicator="orange"
		)
