import frappe

def cal_igst(self, method):
	# for Overseas or SEZ
	if self.gst_category == "Overseas" or self.gst_category == "SEZ":
		igst_acc = frappe.db.get_value('GST Account', {'parent': 'GST Settings', 'company': self.company, 'account_type': "Output"}, ['igst_account'])
		if igst_acc:
			if not self.taxes:
				zero_igst(self)
				return

			# v16: item wise tax details live in the parent's `item_wise_tax_details`
			# child table (item_row, tax_row, rate, amount), not on the tax row.
			igst_rows = {tax.name for tax in self.taxes if tax.account_head == igst_acc}
			zero_igst(self)
			if not igst_rows:
				return

			for detail in self.get("item_wise_tax_details") or []:
				if detail.tax_row in igst_rows:
					update_sales_invoice_item(self, detail.item_row, detail.rate, detail.amount)

def update_sales_invoice_item(self, item_row, igst_rate, igst_amount):
	# Find the Sales Invoice Item by its row name
	for item in self.items:
		if item.name == item_row:
			item.igst_rate = igst_rate
			item.igst_amount = igst_amount
			break

def zero_igst(self):
	for item in self.items:
		item.igst_rate = 0
		item.igst_amount = 0
