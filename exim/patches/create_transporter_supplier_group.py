import frappe


def execute():
	"""Transporter on the Export Shipment is picked from the "Transporter" Supplier Group."""
	if not frappe.db.exists("Supplier Group", "Transporter"):
		frappe.get_doc(
			{"doctype": "Supplier Group", "supplier_group_name": "Transporter", "parent_supplier_group": "All Supplier Groups"}
		).insert(ignore_permissions=True)
