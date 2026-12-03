import frappe


def execute():
	"""Packing Master loses box_weight; net_weight_per_box is the one weight now (mandatory)."""
	if not frappe.db.has_column("Packing Master", "box_weight"):
		return
	frappe.db.sql(
		"update `tabPacking Master` set net_weight_per_box = box_weight where ifnull(net_weight_per_box, 0) = 0"
	)
