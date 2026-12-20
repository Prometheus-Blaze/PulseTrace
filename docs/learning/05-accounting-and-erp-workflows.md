# Learning Guide 05 — Enterprise ERP Workflows & Accounting Consistency

## Three-Way Match (Procure-to-Pay)
Before Accounts Payable pays a supplier invoice, `finance-service` checks three documents:
1. **Purchase Order (`PO`):** what was ordered and at what agreed unit price.
2. **Goods Receipt (`GRN`):** what actually arrived at the warehouse dock (only actual received units enter `inventory-service`!).
3. **Supplier Invoice:** what the vendor billed.
Any discrepancy triggers `409 THREE_WAY_MATCH_VARIANCE` (`BLOCKED_VARIANCE`) until explicitly resolved/approved.

## Double-Entry Ledger & Period Close (Record-to-Report)
- Every `SimJournalHeader` enforces `total_debit_cents == total_credit_cents > 0` before saving lines.
- `posting_reference` is `UNIQUE`, preventing accidental double-posting on retries.
- `reconcile_period` inspects every journal and payable; if any `UNPOSTED` journal or `BLOCKED_VARIANCE` payable remains, `close_period` blocks with `409 PERIOD_CLOSE_BLOCKED`. Once `CLOSED`, late postings to that period are rejected.

## BOM Costing & Material Conservation (Plan-to-Produce)
- Active `SimBOM` defines exact component quantities per finished unit.
- Raw materials are atomically reserved before production starts.
- Partial yield credits **only** `good_qty` finished goods to inventory, and WIP absorption (`1400-FINISHED-GOODS-INVENTORY` debit / `1350-WORK-IN-PROGRESS` credit) capitalizes exact consumed raw-material + labor/overhead cost.
