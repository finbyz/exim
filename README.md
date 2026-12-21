# Exim: export and import management for ERPNext

Exim is an open-source ERPNext app by FinByz Tech for Indian exporters and importers. It keeps the work that usually sits in Excel around each shipment inside ERPNext: letter of credit terms, export fields on orders and invoices, RoDTEP and duty drawback claims, IGST refund, bank realisation (BRC), forward contracts, packing credit loans and Advance Authorisation licences. Version 16 adds export and import shipment tracking, container loading and a shipment profit report.

### Who it is for

- Manufacturers and traders in India who export against LC or open terms and claim RoDTEP, drawback or IGST refund.
- Companies that import raw material under an Advance Authorisation licence and must export against it.
- Finance teams that book forward contracts and pre-shipment or post-shipment loans with banks.
- Logistics and export teams that plan containers and track shipments from order to arrival (version 16).

### The problems it addresses

- **LC clauses forgotten at shipment.** Terms agreed at the order are missed one or two months later, and the bank charges a discrepancy fee.
- **Export details typed again and again.** Ports, weights, packages and FOB values are copied between Excel, Word and ERPNext, and errors carry over.
- **Incentives not booked.** RoDTEP, drawback and IGST refund are owed by the government but never show as receivables, so claims are late or missed.
- **Forward contracts used wrongly.** Contracts are used against the wrong payment, left open, or cancelled without booking the gain or loss.
- **Licence penalties.** Imports and exports under an Advance Authorisation licence go over the approved quantity or value.

---

## What the app adds

### 1. Export fields on orders, delivery notes and invoices

The app adds an export section to Sales Order, Delivery Note and Sales Invoice, so the same details flow from order to invoice:

- Shipping terms, port of loading, port of discharge, final destination, pre-carriage, country of origin and destination.
- BL number and date, vessel, container size and number of containers, Rex declaration, ARN number, marks and numbers.
- Per line: packing size and material, packages from and to, tare, net and gross weight, pallets, freight, insurance and FOB value, with totals on the document.
- Company fields for IEC code, MSME number and Rex number, and bank fields for intermediary bank and SWIFT code.

Purchase Invoice gets port, shipping bill and CIF or FOB value fields for imports. A Lead form helper can send product mails from an email template.

### 2. Contract terms and LC checklist

The **Contract Term** document holds the LC for a Sales Order: LC number, opening bank, documentary credit number, applicant, beneficiary, amount and tolerance, expiry, latest shipment date, partial shipment and ports. Two tables list the documents the bank wants and the checks each must pass, for example "shipment not on an Indian flag vessel".

On the Sales Invoice these come back as two checklists. The invoice cannot be submitted until every export document and every document check is ticked. The contract amount cannot be less than the linked orders' net total.

### 3. RoDTEP and duty drawback

- Set the drawback rate and RoDTEP rate on each invoice line. The app works out the benefit on FOB value and applies the per-unit cap from the Item (Max Duty Drawback Rate, Max Rodtep Rate).
- On submit of the Sales Invoice it creates journal entries that book Duty Drawback and RoDTEP as receivables, using the accounts and cost centres set on the Company. Cancelling the invoice cancels them.
- **Rodtep Claim** and **Duty Drawback Claim** fetch the open receivable entries for a date range. You enter the scrip number and amount, which must match the entries selected, and on submit the app books the scrip against the receivable. A small round-off is allowed on drawback.
- In Exim Settings you can turn on claim management, which adds accounting dimensions to the claim tables.

### 4. IGST refund on exports

For exports with payment of IGST, the app calculates IGST on Delivery Note and Sales Invoice lines and, on submit, books the IGST refund receivable to the account set on the Company. In version 16, **IGST Refund Claim** collects the open refund entries for a period and books the refund received.

### 5. Bank realisation (BRC)

When a Sales Invoice to a customer outside India is submitted, the app creates a **BRC Management** record with the shipping bill. Payments and bank charges are added against it, and the status shows what is realised and what is still open. Totals cannot exceed the invoice or shipping bill amount.

### 6. Forward contracts

- **Forward Booking** records the bank, currency, amount, booking rate, premium, margin and maturity window, with the underlying orders or invoices.
- On a Payment Entry you pick the forward contracts used. The app shows the average forward rate, adds the payment to the contract's utilisation and reduces the outstanding amount. Cancelling the payment reverses it.
- For an early or partial cancellation you enter the date, rate and amount, and the app books the exchange gain or loss as a journal entry.
- The **Hedging Details** report shows hedged and unhedged amounts of sales orders by month, with a chart. Maturity reminders can be set with a standard ERPNext Notification on the maturity date.

### 7. Packing credit and post-shipment loans

**Pre Shipment** and **Post Shipment** record packing credit and export bill loans against an order or invoice: funding bank, tenure, due date, loan and outstanding amounts in currency and INR. Repayment can be by forward contract, cash or repayment rows, and the app checks they add up to the loan. Journal entries book the loan and its repayment.

### 8. Advance Authorisation licence

- The **Advance Authorisation License** holds the licence number, export item, approved quantity and amount, item import ratio, due date and company.
- Select the licence on a Purchase Invoice line (import) or Sales Invoice line (export). On submit the app adds the row to the licence's imports or exports with quantity, CIF or FOB value, shipping bill and ports. Cancelling removes it.
- The licence stops saving if exports go over the approved amount, if total use goes over the approved licence amount, or if the remaining import quantity for an item turns negative against the import ratio.
- An option in Exim Settings picks licences by the item's CAS number.

### 9. Other masters and reports

- LUT details, port details, notify party address, packaging material, range and division, and document expiry with renewal for supplier or company documents.
- **APEDA Return** report: export invoices with port, destination, item, quantity, FOB value and container.

---

## New in version 16

- **Export Shipment**: made from a Sales Order, with buyer, notify party, ports, Incoterm, shipping line, vessel, CHA, ETD, ETA, actual departure and arrival, items, containers and charges. It stops you shipping more than the order, and you can make the Sales Invoice and Delivery Note from it.
- **Import Shipment**: made from a Purchase Order, with shipper, CHA, ETD, ETA, actual dates, port and CFS dates, free days, containers, boxes and weights. Destination port charges fill in from a charges master, and it links to the Purchase Receipt, Purchase Invoice and Quality Inspection.
- **Container Loading Sheet**: container and seal numbers, vehicle, loading times, data loggers, photos, boxes and weights, a loading checklist from a template, and a pallet plan from the Packing Master's capacity per container type.
- **Packing Master**, packing type, box type and container type masters.
- Required documents on shipments, with upload status and a print format that lists the attachments.
- **Container and Shipment Wise PNL** report: income and cost per import shipment and container in a T format.
- **Supplier Quotation Comparison (Exim)** report, with import and export charges on Supplier Quotation.

---

## Installation

```bash
cd ~/frappe-bench
bench get-app https://github.com/finbyz/exim --branch version-15   # or version-16
bench --site your-site.local install-app exim
bench --site your-site.local migrate
```

On Frappe Cloud, add Exim to your bench from the [Marketplace](https://cloud.frappe.io/marketplace/apps/exim).

## Set up and first use

1. Install the app (see Installation below) on the branch that matches your ERPNext version.
2. On the **Company**, set IEC code and the receivable, income and cost centre fields for Duty Drawback and RoDTEP, and the IGST Export Refund Receivable account.
3. Open **Exim Settings** and choose rounding, licence selection by CAS number and claim management.
4. On each export **Item**, set the maximum drawback and RoDTEP rate if a cap applies.
5. Make a Sales Order with the export fields, then a **Contract Term** for its LC with the documents and checks the bank needs.
6. Make the Sales Invoice, fill weights, packages and FOB values, tick the checklists and submit. Check the drawback, RoDTEP and IGST journal entries and the BRC record it created.
7. Record the customer payment with the forward contract used, then claim RoDTEP and drawback for the period with the claim documents.

Print formats for the commercial invoice, packing list and other customs documents differ by company and are not shipped in the app. The export fields it adds are what those formats print from, and FinByz can set them up on request.

## Versions and licence

- Version 15: branch version-15, for Frappe and ERPNext 15.
- Version 16: branch version-16, for Frappe and ERPNext 16, with the shipment features above.
- Depends on ERPNext. The IGST refund entry reads the export-with-IGST flag that India Compliance adds to the Sales Invoice.
- Licence: GNU GPL v3. Source on GitHub: [finbyz/exim](https://github.com/finbyz/exim).

---

## Documentation and support

Full guide with screenshots: [Exim for ERPNext](https://finbyz.tech/erpnext/apps/exim-management-erpnext).

Built and maintained by [FinByz Tech, an ERPNext partner](https://finbyz.tech/erpnext) founded in 2016. More open-source apps: [ERPNext apps by FinByz](https://finbyz.tech/erpnext/apps). Need help with setup or changes? [Contact us](https://finbyz.tech/contact).
