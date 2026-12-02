# Copyright (c) 2026, FinByz Tech Pvt Ltd and contributors
# For license information, please see license.txt

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

# exim posts Journal Entries of these types (Sales Invoice drawback / RoDTEP, claim doctypes)
EXIM_VOUCHER_TYPES = ("Duty Drawback Entry", "RODTEP Entry")


def add_exim_voucher_types():
	"""Append the exim types to Journal Entry's Entry Type options, keeping the options other apps
	(ERPNext, India Compliance) set. Without them, submitting an export invoice with a drawback
	rate fails with "Entry Type cannot be Duty Drawback Entry"."""
	frappe.clear_cache(doctype="Journal Entry")
	options = (frappe.get_meta("Journal Entry").get_options("voucher_type") or "").split("\n")
	missing = [v for v in EXIM_VOUCHER_TYPES if v not in options]
	if not missing:
		return
	make_property_setter(
		"Journal Entry",
		"voucher_type",
		"options",
		"\n".join([o for o in options if o] + missing),
		"Text",
		validate_fields_for_doctype=False,
	)
	frappe.clear_cache(doctype="Journal Entry")
