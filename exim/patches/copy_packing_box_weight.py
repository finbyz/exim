import frappe


def execute():
	if not frappe.db.table_exists("Packing Master"):
        return
    if not frappe.db.has_column("Packing Master", "box_weight"):
        return
	"""Packing Master loses box_weight; net_weight_per_box is the one weight now (mandatory)."""
	if not frappe.db.has_column("Packing Master", "box_weight"):
		return
	frappe.db.sql(
		"update `tabPacking Master` set net_weight_per_box = box_weight where ifnull(net_weight_per_box, 0) = 0"
	)
	missing = frappe.db.sql_list("select name from `tabPacking Master` where ifnull(net_weight_per_box, 0) = 0")
	if missing:
		# Net Weight per Box is mandatory now; these cannot be saved until it is entered
		print("Packing Master without a weight, enter Net Weight per Box: " + ", ".join(missing))
