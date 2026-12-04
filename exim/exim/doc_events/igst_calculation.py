import frappe

def cal_igst(self, method):
	# for Overseas or SEZ
	if self.gst_category == "Overseas" or self.gst_category == "SEZ":
		igst_acc = frappe.db.get_value('GST Account', {'parent': 'GST Settings', 'company': self.company, 'account_type': "Output"}, ['igst_account'])
		if igst_acc:
			zero_igst(self)
			if not self.taxes:
				return

			igst_rows = {tax.name for tax in self.taxes if tax.account_head == igst_acc}
			if not igst_rows:
				return

			for item_row, tax_row, rate, amount in get_item_wise_tax_details(self):
				if tax_row in igst_rows:
					update_sales_invoice_item(self, item_row, rate, amount)


def get_item_wise_tax_details(self):
	"""Yield (item row name, tax row name, rate, amount in company currency) per item and tax.

	ERPNext v16 keeps the breakup in the `item_wise_tax_details` child table, but that table is
	only rebuilt in on_update. During validate, after taxes are calculated, the current breakup
	is in `_item_wise_tax_details`, which holds the item and tax rows themselves.
	"""
	pending = self.get("_item_wise_tax_details")
	if pending is not None:
		for row in pending:
			yield row.item.name, row.tax.name, row.rate, row.amount
		return

	# taxes were not recalculated in this save: use the saved breakup
	for row in self.get("item_wise_tax_details") or []:
		yield row.item_row, row.tax_row, row.rate, row.amount


def update_sales_invoice_item(self, item_row, igst_rate, igst_amount):
	# Find the item by its row name (an item code can be on more than one row)
	for item in self.items:
		if item.name == item_row:
			item.igst_rate = igst_rate
			item.igst_amount = igst_amount
			break

def zero_igst(self):
	for item in self.items:
		item.igst_rate = 0
		item.igst_amount = 0
