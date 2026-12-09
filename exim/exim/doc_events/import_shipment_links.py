# Copyright (c) 2026, FinByz Tech Pvt Ltd and contributors
# For license information, please see license.txt

"""Import Shipment link on Purchase Order / Purchase Receipt / Purchase Invoice / Quality Inspection.

Everything here only READS other documents and sets fields on the document being saved.
Nothing writes to Import Shipment or to another submitted document, so it cannot cause
cancellation blocks or lock waits.
"""

import frappe
from frappe import _

CONTAINER_NO_LENGTH = 140  # Quality Inspection.container_number is a Data field


# ---- Connections tab -------------------------------------------------------------------
def add_import_shipment_connection(data):
	"""Show the Import Shipment of this document in its Connections tab (internal link, read only)."""
	data.setdefault("internal_links", {})["Import Shipment"] = "import_shipment"
	transactions = data.setdefault("transactions", [])
	if not any("Import Shipment" in (t.get("items") or []) for t in transactions):
		transactions.append({"label": _("Import"), "items": ["Import Shipment"]})
	return data


# ---- Purchase Receipt / Purchase Invoice -----------------------------------------------
def set_import_shipment_on_receipt(doc, method=None):
	"""Purchase Receipt made against a Purchase Order that has an Import Shipment."""
	if doc.meta.has_field("import_shipment") and not doc.get("import_shipment"):
		from exim.exim.utils.purchase_invoice import get_import_shipment_for_purchase_order

		orders = dict.fromkeys(row.purchase_order for row in doc.get("items") or [] if row.get("purchase_order"))
		for order in orders:
			shipment = get_import_shipment_for_purchase_order(order)
			if shipment:
				doc.import_shipment = shipment
				break
	set_container_no(doc)


def set_container_no(doc, method=None):
	"""Container No. on Purchase Receipt / Purchase Invoice from their Import Shipment (read only copy)."""
	if not doc.meta.has_field("container_no"):
		return
	shipment = doc.get("import_shipment")
	if not shipment:
		return
	containers = frappe.db.get_value("Import Shipment", shipment, "container_nos")
	if containers and containers != doc.get("container_no"):
		doc.container_no = containers


# ---- Quality Inspection ----------------------------------------------------------------
def set_container_on_quality_inspection(doc, method=None):
	"""Container No. of the inspected Purchase Receipt / Purchase Invoice (from its Import Shipment)."""
	if doc.get("reference_type") not in ("Purchase Receipt", "Purchase Invoice") or not doc.get("reference_name"):
		return

	shipment = frappe.db.get_value(doc.reference_type, doc.reference_name, "import_shipment")
	if not shipment:
		return

	if doc.meta.has_field("import_shipment"):
		doc.import_shipment = shipment

	containers = frappe.db.get_value("Import Shipment", shipment, "container_nos")
	if not containers:
		rows = frappe.get_all(
			"Import Shipment Container Details", filters={"parent": shipment}, pluck="container", order_by="idx"
		)
		containers = ", ".join(c for c in rows if c)
	if containers:
		doc.container_number = containers.replace("\n", ", ")[:CONTAINER_NO_LENGTH]
