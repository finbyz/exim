from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	"""Import Shipment + Container No. on Purchase Receipt, Purchase Invoice and Quality Inspection."""
	container = {
		"fieldname": "container_no",
		"fieldtype": "Small Text",
		"label": "Container No.",
		"read_only": 1,
		"allow_on_submit": 1,
		"fetch_from": "import_shipment.container_nos",
		"module": "Exim",
	}
	create_custom_fields(
		{
			"Purchase Receipt": [
				{
					"fieldname": "import_shipment",
					"fieldtype": "Link",
					"label": "Import Shipment",
					"options": "Import Shipment",
					"insert_after": "supplier",
					"allow_on_submit": 1,
					"in_standard_filter": 1,
					"module": "Exim",
				},
				dict(container, insert_after="import_shipment"),
			],
			"Purchase Invoice": [dict(container, insert_after="import_shipment")],
			"Quality Inspection": [
				{
					"fieldname": "import_shipment",
					"fieldtype": "Link",
					"label": "Import Shipment",
					"options": "Import Shipment",
					"insert_after": "container_number",
					"read_only": 1,
					"module": "Exim",
				}
			],
		},
		update=True,
	)
