import frappe
from frappe import _
from frappe.utils import flt
from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import (
    get_accounting_dimensions
)


def before_save(self, method):
	calculate_total(self)
	from exim.exim.doctype.export_shipment.export_shipment import apply_shipment_weights

	apply_shipment_weights(self)
	duty_calculation(self)
	meis_calculation(self)


def validate(self, method):
	if self._action == 'submit':
		validate_document_checks(self)


def on_submit(self, method):
	export_lic(self)
	create_jv(self)
	create_brc(self)
	create_jv_with_gst(self)


def on_cancel(self, method):
	cancel_export_lic(self)
	cancel_jv(self)


def calculate_total(self):
	total_qty = 0
	total_packages = 0
	total_gr_wt = 0
	total_tare_wt = 0
	total_freight = 0
	total_insurance = 0
	total_meis = 0
	total_drawback = 0
	total_rodtep = 0
	total_fob_value = 0
	total_pallets = 0

	if self.gst_category == "Overseas" and not self.manually_enter_fob_value and self.freight_calculated in ["By Qty", "By Amount"] and self.incoterm not in ["CIF", "CFR", "CNF", "CPT"]:
		frappe.msgprint(f"To calculate item wise freight please ensure incoterm is set either of {frappe.bold('CIF, CFR, CNF OR CPT')}.")

	for row in self.items:
		if self.freight_calculated == "By Qty":
			row.freight = (row.qty * self.freight) / self.total_qty
			row.insurance = (row.qty * self.insurance) / self.total_qty
		elif self.freight_calculated == "By Amount":
			row.freight = (row.base_amount * self.freight) / self.base_total
			row.insurance = (row.base_amount * self.insurance) / self.base_total
		else:
			total_freight += flt(row.freight)
			total_insurance += flt(row.insurance)
		
		total_qty += flt(row.qty)
		total_packages += flt(row.no_of_packages)

		row.total_tare_weight = flt(row.tare_wt * row.no_of_packages)
		
		pallet = flt(row.pallet_weight) * flt(row.total_pallets)
		row.gross_wt = flt(row.total_tare_weight) + (flt(row.qty) * (flt(row.weight_per_unit) or 1)) + flt(pallet)
		
		# if not self.manually_enter_fob_value and self.gst_category == "Overseas":
		# 	if self.shipping_terms in ["CIF", "CFR", "CNF", "CPT"]:
		# 		row.fob_value = flt(row.base_amount) - flt(row.freight * self.conversion_rate) - flt(row.insurance * self.conversion_rate)
		# 	else:
		# 		row.fob_value = flt(row.base_amount)
		if not self.manually_enter_fob_value and self.gst_category == "Overseas":

			if self.incoterm in ["CIF", "CIP"]:
				row.fob_value = (
					flt(row.base_amount)
					- flt(row.freight * self.conversion_rate)
					- flt(row.insurance * self.conversion_rate)
				)

			elif self.incoterm in ["CFR", "CPT", "DAP", "DPU", "DDP"]:
				row.fob_value = (
					flt(row.base_amount)
					- flt(row.freight * self.conversion_rate)
					- flt(row.insurance * self.conversion_rate)
				)

			elif self.incoterm in ["EXW", "FCA", "FAS", "FOB"]:
				row.fob_value = flt(row.base_amount)
    
		total_tare_wt += flt(row.total_tare_weight)
		total_gr_wt += flt(row.gross_wt)
		total_insurance += flt(row.insurance)
		total_meis += flt(row.meis_value)
		total_drawback += row.duty_drawback_amount
		row.total_duty_drawback = total_drawback
		total_rodtep += row.meis_value
		total_fob_value += flt(row.fob_value)
		total_pallets += flt(row.total_pallets)
	
	self.total_qty = total_qty
	self.total_packages = total_packages
	self.total_gr_wt = total_gr_wt
	self.total_tare_wt = total_tare_wt
	if self.freight_calculated == "Manual":
		self.freight = total_freight
		self.insurance = total_insurance
	self.total_meis = total_meis
	self.total_fob_value = total_fob_value
	self.total_pallets = total_pallets


def duty_calculation(self):
	parent_meta = frappe.get_meta(self.doctype)

	if parent_meta.has_field('total_duty_drawback') and frappe.db.get_value('Address', self.customer_address, 'country') != "India":
		total_duty_drawback = 0.0
		for row in self.items:
			child_meta = frappe.get_meta(row.doctype)
			if child_meta.has_field('duty_drawback_rate') and row.duty_drawback_rate and row.fob_value:
				duty_drawback_amount = flt(
				row.fob_value * row.duty_drawback_rate / 100.0
				)

				max_duty_drawback_amount = flt(
					(row.max_duty_drawback_rate or 0) * (row.qty or 0)
				)

					# Take lower value
				if max_duty_drawback_amount > 0:
					duty_drawback_amount = min(
						duty_drawback_amount,
						max_duty_drawback_amount
					)
				if child_meta.has_field('duty_drawback_amount'):
					if row.maximum_cap == 1:
						if row.capped_amount < duty_drawback_amount:
							row.duty_drawback_amount = row.capped_amount
							row.effective_rate = flt(row.capped_amount / row.fob_value * 100.0)
						else:
							row.duty_drawback_amount = duty_drawback_amount
							row.effective_rate = row.duty_drawback_rate
					else:
						row.duty_drawback_amount = duty_drawback_amount

			row.igst_taxable_value = flt(row.amount)
			if child_meta.has_field('duty_drawback_amount'):
				total_duty_drawback += flt(row.duty_drawback_amount) or 0.0

		self.total_duty_drawback = total_duty_drawback



def meis_calculation(self):
	if frappe.db.get_value('Address', self.customer_address, 'country') != "India":
		total_meis = 0.0

		for row in self.items:
			if row.fob_value and row.meis_rate:

				meis_value = flt(
					(row.fob_value or 0) * (row.meis_rate or 0) / 100
				)

				max_rodtep_rate = flt(
					(row.max_rodtep_rate or 0) * (row.qty or 0)
				)

				if max_rodtep_rate:
					meis_value = min(meis_value, max_rodtep_rate)

				row.meis_value = meis_value

				total_meis += flt(row.meis_value)

		self.total_meis = total_meis


def validate_document_checks(self):
	if self.get('sales_invoice_export_document_item') and not all([row.checked for row in self.get('sales_invoice_export_document_item')]):
		frappe.throw(_("Not all documents are checked for Export Documents"))

	elif self.get('sales_invoice_contract_term_check') and not all([row.checked for row in self.get('sales_invoice_contract_term_check')]):
		frappe.throw(_("Not all documents are checked for Document Checks"))


def export_lic(self):
	for row in self.items:
		if row.get('advance_authorisation_license'):
			aal = frappe.get_doc("Advance Authorisation License", row.advance_authorisation_license)
			aal.append("exports", {
				"item_code": row.item_code,
				"item_name": row.item_name,
				"quantity": row.qty,
				"uom": row.uom,
				"fob_value" : flt(row.fob_value) / self.conversion_rate,
				"currency" : self.currency,	
				"shipping_bill_no": self.shipping_bill_number,
				"shipping_bill_date": self.shipping_bill_date,
				"port_of_loading" : self.port_of_loading,
				"port_of_discharge" : self.port_of_discharge,
				"sales_invoice" : self.name,
			})

			aal.total_export_qty = sum([flt(d.quantity) for d in aal.exports])
			aal.total_export_amount = sum([flt(d.fob_value) for d in aal.exports])
			aal.save()

def create_jv_with_gst(self):
	company_abbr = frappe.db.get_value("Company", {"company_name": self.company}, "abbr")
	exim_settings = frappe.get_doc("Exim Settings")
	if not (self.get("is_export_with_gst") and self.get("taxes")):
		return

	taxes = self.get("taxes")[0]
	company_gst_payable_account = frappe.db.get_value(
		"Company", {"company_name": self.company}, "igst_export_refund_receivable"
	)
	if not company_gst_payable_account:
		frappe.throw(
			_(
				"Please set <b>IGST Export Refund Receivable</b> account in Company {0}. "
				"It is needed to book the IGST refund Journal Entry for Export / SEZ with payment of GST."
			).format(frappe.bold(self.company)),
			title=_("Missing IGST Refund Account"),
		)
	currency_precision = frappe.get_precision("Journal Entry Account", "debit_in_account_currency")
	if exim_settings.round_off_values == 1:
		tax_amount = round(taxes.base_tax_amount, 3)
		integer_part = round(tax_amount)
		decimal_part = round(tax_amount - integer_part,3) 
		jv = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"voucher_type": "Journal Entry",
				"posting_date": self.posting_date,
				"cheque_date": self.posting_date,
				"multi_currency": 1,
				"company": self.company,
				"company_gstin": self.company_gstin,
				"branch": self.branch,
				"cheque_no": self.name,
				"accounts": []
			})

		row1 = {
			"account": self.debit_to,
			"exchange_rate": flt(self.conversion_rate),
			"credit_in_account_currency": flt(taxes.tax_amount,currency_precision),
			"debit_in_account_currency": 0,
			"party_type": "Customer",
			"party": self.customer,
			"cost_center": self.cost_center,
			"reference_type": self.doctype,
			"reference_name": self.name,

		}

		apply_accounting_dimensions(self, row1)
		jv.append("accounts", row1)
	
		row2 = {
			"account": company_gst_payable_account,
			"credit_in_account_currency": 0,
			"debit_in_account_currency": flt(taxes.tax_amount,currency_precision),
			"exchange_rate": 1,
			"cost_center": self.cost_center
			
		}

		apply_accounting_dimensions(self, row2)
		jv.append("accounts", row2)

		apply_accounting_dimensions(self, row2)
		

		if decimal_part:
			rounded_off_account = f"Rounded Off - {company_abbr}"  
			row3 = {
				"account": rounded_off_account,
				"credit_in_account_currency": 0,
				"debit_in_account_currency": decimal_part,
				"exchange_rate": 1,
				"cost_center": self.cost_center,
				"party_type": "Customer",
   				"party": self.customer
			}
			apply_accounting_dimensions(self, row3)
			jv.append("accounts", row3)
	else:
		jv = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"voucher_type": "Journal Entry",
				"posting_date": self.posting_date,
				"cheque_date": self.posting_date,
				"multi_currency": 1,
				"company": self.company,
				"company_gstin": self.company_gstin,
				"branch": self.branch,
				"cheque_no": self.name,
				"accounts": []
			})
		
		row1 = {
			"account": self.debit_to,
			"exchange_rate": flt(self.conversion_rate),
			"credit_in_account_currency": flt(taxes.tax_amount,currency_precision),
			"debit_in_account_currency": 0,
			"party_type": "Customer",
			"party": self.customer,
			"cost_center":self.cost_center,
			"reference_type": self.doctype,
			"reference_name": self.name,
		}
		apply_accounting_dimensions(self, row1)
		jv.append("accounts", row1)

		row2 = {
			"account": company_gst_payable_account,
			"credit_in_account_currency": 0,
			"debit_in_account_currency": flt(taxes.tax_amount,currency_precision) * self.conversion_rate,
			"exchange_rate": 1,
			"cost_center":self.cost_center,
		
		}
		apply_accounting_dimensions(self, row2)
		jv.append("accounts", row2)
		
		jv.save(ignore_permissions=True)
		jv.submit()
		meta = frappe.get_meta(self.doctype)
		if meta.has_field("igst_refund_jv"):
			self.db_set("igst_refund_jv", jv.name)


	jv.save(ignore_permissions=True)
	jv.submit()
	meta = frappe.get_meta(self.doctype)
	if meta.has_field("igst_refund_jv"):
		self.db_set("igst_refund_jv", jv.name)
		


def create_jv(self):
	exim_settings = frappe.get_doc("Exim Settings")
	if frappe.db.get_value("Address", self.customer_address, "country") != "India":
		meta = frappe.get_meta(self.doctype)
		if meta.has_field("total_duty_drawback"):
			if self.total_duty_drawback:
				drawback_receivable_account = frappe.db.get_value(
					"Company",
					{"company_name": self.company},
					"duty_drawback_receivable_account",
				)
				drawback_income_account = frappe.db.get_value(
					"Company",
					{"company_name": self.company},
					"duty_drawback_income_account",
				)
				drawback_cost_center = frappe.db.get_value(
					"Company",
					{"company_name": self.company},
					"duty_drawback_cost_center",
				)
				if not drawback_receivable_account:
					frappe.throw(_("Set Duty Drawback Receivable Account in Company"))
				elif not drawback_income_account:
					frappe.throw(_("Set Duty Drawback Income Account in Company"))
				elif not drawback_cost_center:
					frappe.throw(_("Set Duty Drawback Cost Center in Company"))
				else:
					jv = frappe.new_doc("Journal Entry")
					jv.voucher_type = "Duty Drawback Entry"
					jv.posting_date = self.posting_date
					jv.company = self.company
					jv.cheque_no = self.name
					jv.cheque_date = self.posting_date
					jv.user_remark = (
						"Duty draw back against " + self.name + " for " + self.customer
					)
					if exim_settings.round_off_values == 1:
						row1 = {
							"account": drawback_receivable_account,
							"cost_center": drawback_cost_center,
							"debit_in_account_currency": round(self.total_duty_drawback),
							# "cost_center": self.cost_center
						}
						apply_accounting_dimensions(self, row1)
						jv.append("accounts", row1)
						row2 = {
							"account": drawback_income_account,
							"cost_center": drawback_cost_center,
							"credit_in_account_currency": round(self.total_duty_drawback),
							# "cost_center": self.cost_center
						}
						apply_accounting_dimensions(self, row2)
						jv.append("accounts", row2)

					else:
						row1 = {
							"account": drawback_receivable_account,
							"cost_center": drawback_cost_center,
							"debit_in_account_currency": self.total_duty_drawback,
							# "cost_center": self.cost_center
						}
						apply_accounting_dimensions(self, row1)
						jv.append("accounts", row1)
						row2 = {
							"account": drawback_income_account,
							"cost_center": drawback_cost_center,
							"credit_in_account_currency":self.total_duty_drawback,
							# "cost_center": self.cost_center
						}
						apply_accounting_dimensions(self, row2)
						jv.append("accounts", row2)
						
				
					jv.save(ignore_permissions=True)
					jv.submit()
					meta = frappe.get_meta(self.doctype)
					if meta.has_field("duty_drawback_jv"):
						self.db_set("duty_drawback_jv", jv.name)
		if self.get("total_meis"):
			meis_receivable_account = frappe.db.get_value(
				"Company", {"company_name": self.company}, "meis_receivable_account"
			)
			meis_income_account = frappe.db.get_value(
				"Company", {"company_name": self.company}, "meis_income_account"
			)
			meis_cost_center = frappe.db.get_value(
				"Company", {"company_name": self.company}, "meis_cost_center"
			)
			if not meis_receivable_account:
				frappe.throw(_("Set RODTEP Receivable Account in Company"))
			elif not meis_income_account:
				frappe.throw(_("Set RODTEP Income Account in Company"))
			elif not meis_cost_center:
				frappe.throw(_("Set RODTEP Cost Center in Company"))
			else:
				meis_jv = frappe.new_doc("Journal Entry")
				meis_jv.voucher_type = "RODTEP Entry"
				meis_jv.posting_date = self.posting_date
				meis_jv.company = self.company
				meis_jv.cheque_no = self.name
				meis_jv.cheque_date = self.posting_date
				meis_jv.user_remark = (
					"RODTEP against " + self.name + " for " + self.customer
				)
				if exim_settings.round_off_values == 1:
					row1 = {
							"account": meis_receivable_account,
							"cost_center": meis_cost_center,
							"debit_in_account_currency": round(self.total_meis),
							# "cost_center": self.cost_center
						}
					apply_accounting_dimensions(self, row1)
					meis_jv.append("accounts", row1)
				
					row2 = {
							"account": meis_income_account,
							"cost_center": meis_cost_center,
							"credit_in_account_currency": round(self.total_meis),
							# "cost_center": self.cost_center
						}
					apply_accounting_dimensions(self, row2)
					meis_jv.append("accounts", row2)
				else:
					row1 = {
							"account": meis_receivable_account,
							"cost_center": meis_cost_center,
							"debit_in_account_currency": self.total_meis,
							# "cost_center": self.cost_center
						}
					apply_accounting_dimensions(self, row1)
					meis_jv.append("accounts", row1)
					
					row2 = {
							"account": meis_income_account,
							"cost_center": meis_cost_center,
							"credit_in_account_currency": self.total_meis,
							# "cost_center": self.cost_center
						}
					apply_accounting_dimensions(self, row2)
					meis_jv.append("accounts", row2)
				
			try:
				meis_jv.save(ignore_permissions=True)
				meis_jv.submit()
			except Exception as e:
				frappe.throw(str(e))
			else:
				self.db_set("meis_jv", meis_jv.name)

def create_brc(self):
	if frappe.db.get_value('Address', self.customer_address, 'country') != "India" and frappe.db.exists("DocType", "BRC Management"):
		brc = frappe.new_doc("BRC Management")
		brc.invoice_no = self.name
		if not self.is_return and self.shipping_bill_number and self.shipping_bill_date and self.rounded_total:
			brc.append("shipping_bill_details", {
				"shipping_bill": self.shipping_bill_number,
				"shipping_date": self.shipping_bill_date,
				"shipping_bill_amount": self.rounded_total
			})
		brc.save(ignore_permissions=True)


def cancel_export_lic(self):
	doc_list = list(set([row.advance_authorisation_license for row in self.items if row.advance_authorisation_license]))

	for doc_name in doc_list:
		doc = frappe.get_doc("Advance Authorisation License", doc_name)
		to_remove = []

		for row in doc.exports:
			if row.parent == doc_name and row.sales_invoice == self.name:
				to_remove.append(row)

		[doc.remove(row) for row in to_remove]
		doc.total_export_qty = sum([flt(d.quantity) for d in doc.exports])
		doc.total_export_amount = sum([flt(d.fob_value) for d in doc.exports])
		doc.save()


def cancel_jv(self):
	meta = frappe.get_meta(self.doctype)
	if meta.has_field('duty_drawback_jv'):
		if self.duty_drawback_jv:
			jv = frappe.get_doc("Journal Entry", self.duty_drawback_jv)
			jv.cancel()
			self.db_set('duty_drawback_jv','')
	if meta.has_field('meis_jv'):
		if self.get('meis_jv'):
			jv = frappe.get_doc("Journal Entry", self.meis_jv)
			jv.cancel()
			self.db_set('meis_jv','')
	if meta.has_field('igst_refund_jv'):
		if self.get('igst_refund_jv'):
			jv = frappe.get_doc("Journal Entry", self.igst_refund_jv)
			jv.cancel()
			self.db_set('igst_refund_jv','')


def apply_accounting_dimensions(source_doc, target_row):
    for dim in get_accounting_dimensions():
        if source_doc.get(dim):
            target_row[dim] = source_doc.get(dim)# Sales Invoice — "Update Taxes" (RoDTEP / Duty Drawback)



# Map each supported tax type to the fields on Sales Invoice that hold
# (a) the amount currently used for that tax, and (b) the linked Journal Entry.
# Rename these to match fields that already exist in your system.
TAX_TYPE_FIELD_MAP = {
    "RoDTEP": {
        "amount_field": "total_meis",
        "jv_link_field": "meis_jv",
    },
    "Duty Drawback": {
        "amount_field": "total_duty_drawback",
        "jv_link_field": "duty_drawback_jv",
    },
}


def _validate_tax_type(tax_type):
    if tax_type not in TAX_TYPE_FIELD_MAP:
        frappe.throw(_("Invalid Tax Type: {0}").format(tax_type))


def _get_allowed_role():
    """Role permitted to update tax Journal Vouchers, configured in Selling Settings."""
    return frappe.db.get_single_value("Selling Settings", "si_taxes_update_permission_role")


def _check_permission():
    if frappe.session.user == "Administrator":
        return

    allowed_role = _get_allowed_role()
    if not allowed_role:
        frappe.throw(_("No role configured for tax updates. Set it in Selling Settings."))

    if allowed_role not in frappe.get_roles(frappe.session.user):
        frappe.throw(_("You are not permitted to update tax Journal Vouchers."), frappe.PermissionError)


@frappe.whitelist()
def get_default_amount(sales_invoice, tax_type):
    """Return the current amount and linked JV for the given tax type on a Sales Invoice."""
    _validate_tax_type(tax_type)
    _check_permission()

    field_map = TAX_TYPE_FIELD_MAP[tax_type]
    si = frappe.get_doc("Sales Invoice", sales_invoice)

    if si.docstatus != 1:
        frappe.throw(_("Sales Invoice must be submitted to update taxes."))

    return {
        "amount": si.get(field_map["amount_field"]) or 0,
        "jv": si.get(field_map["jv_link_field"]),
    }


@frappe.whitelist()
def update_tax_jv(sales_invoice, tax_type, new_amount=None):
    """
    Cancel the existing RoDTEP/Duty Drawback Journal Voucher linked to a Sales Invoice
    and create a new (amended) Journal Voucher with the updated amount.

    Audit trail is preserved via Frappe's native amendment mechanism (amended_from)
    plus explanatory comments on both documents.
    """
    _validate_tax_type(tax_type)
    _check_permission()

    if new_amount in (None, ""):
        frappe.throw(_("Amount is required. This usually means the client did not pass 'new_amount' — check the Update Taxes dialog's submit handler."))

    new_amount = flt(new_amount)
    if new_amount <= 0:
        frappe.throw(_("Amount must be greater than zero."))

    field_map = TAX_TYPE_FIELD_MAP[tax_type]
    si = frappe.get_doc("Sales Invoice", sales_invoice)

    if si.docstatus != 1:
        frappe.throw(_("Sales Invoice must be submitted to update taxes."))

    old_jv_name = si.get(field_map["jv_link_field"])
    if not old_jv_name:
        frappe.throw(_("No existing {0} Journal Voucher is linked to this Sales Invoice.").format(tax_type))

    old_jv = frappe.get_doc("Journal Entry", old_jv_name)
    if old_jv.docstatus != 1:
        frappe.throw(_("Linked Journal Voucher {0} is not in a submitted state.").format(old_jv_name))

    old_total = flt(old_jv.total_debit) or flt(old_jv.total_credit)
    if not old_total:
        frappe.throw(_("Could not determine the current amount on Journal Voucher {0}.").format(old_jv_name))

    ratio = new_amount / old_total

    # Temporarily clear the Sales Invoice's link to the old JV so Frappe's
    # "linked document" check doesn't block cancellation. No explicit commit
    # needed — the check runs in the same DB transaction, which always sees
    # its own uncommitted writes. If anything below raises, Frappe rolls back
    # the entire request transaction automatically, so this clear is undone
    # along with everything else — no manual restore logic required.
    si.db_set(field_map["jv_link_field"], None)

    # Cancel the existing Journal Voucher
    old_jv.cancel()
    old_jv.add_comment(
        "Info",
        _("Cancelled via Sales Invoice {0} — Update Taxes ({1}). Requested new amount: {2}").format(
            sales_invoice, tax_type, new_amount
        ),
    )

    # Create the amended Journal Voucher, scaling every row so debit = credit is preserved
    new_jv = frappe.copy_doc(old_jv)
    new_jv.amended_from = old_jv.name
    new_jv.docstatus = 0

    for row in new_jv.accounts:
        row.debit_in_account_currency = flt(row.debit_in_account_currency) * ratio
        row.debit = flt(row.debit) * ratio
        row.credit_in_account_currency = flt(row.credit_in_account_currency) * ratio
        row.credit = flt(row.credit) * ratio

    new_jv.insert()
    new_jv.submit()

    # Point the Sales Invoice at the new Journal Voucher and updated amount
    si.db_set(field_map["jv_link_field"], new_jv.name)
    si.db_set(field_map["amount_field"], new_amount)

    si.add_comment(
        "Info",
        _("{0} Journal Voucher updated by {1}. Old: {2} (cancelled), New: {3}, Amount: {4}").format(
            tax_type, frappe.session.user, old_jv_name, new_jv.name, new_amount
        ),
    )

    return {"old_jv": old_jv_name, "new_jv": new_jv.name, "amount": new_amount}