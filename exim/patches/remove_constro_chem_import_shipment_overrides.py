import frappe


def execute():
	"""ATD, ATA, the optional Item Code of Container Details and the Batch No label are now part of
	the Import Shipment doctype. Remove the custom fields and property setters that a customer app
	(Constro Chem) added for them, before the doctype is synced."""
	for fieldname in ("atd", "ata"):
		name = frappe.db.get_value("Custom Field", {"dt": "Import Shipment", "fieldname": fieldname})
		if name:
			frappe.delete_doc("Custom Field", name, force=1, ignore_permissions=True)

	frappe.db.delete(
		"Property Setter",
		{
			"doc_type": "Import Shipment Container Details",
			"field_name": ("in", ("container", "item_code")),
			"property": ("in", ("reqd", "read_only")),
		},
	)
	frappe.db.delete(
		"Property Setter", {"doc_type": "Import Shipment", "field_name": "lot_no", "property": "label"}
	)
	frappe.clear_cache()
