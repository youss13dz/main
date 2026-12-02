# HSE Real Estate (Odoo 19 Community)

Property, leasing and sales management for property management companies, landlords and developers.
Gulf-ready: post-dated cheques, Ejari/Tawtheeq registration, security deposits, VAT-aware rent products.

## Install

1. Copy `hse_real_estate` (and optionally `hse_real_estate_website`) into your addons path.
2. Apps > Update Apps List > install **HSE Real Estate**.
3. Dependencies: `mail`, `portal`, `account`, `contacts` (website add-on: `website`, `crm`).

## First configuration (Real Estate > Configuration > Settings)

| Setting | Why |
|---|---|
| Rent invoice journal / Cheque deposit journal | Journals used for rent invoices and cheque clearing |
| Invoice products | Accounts and taxes come from these products. Map **Security Deposit** income account to a *deposit liability* account. Residential rent ships without tax, commercial rent with the company default tax. |
| Automatic rent invoicing | Invoices are created N days before each due date (daily scheduled action) |
| Late fee / overdue reminders | Optional fixed or % late fee after a grace period; reminder emails every 7 days |
| Renewal notice | Contracts are flagged "Expiring" and tenants are emailed this many days before the end |
| Terms & conditions | Printed on tenancy contracts and sale agreements |

Users: give staff the **Real Estate / User** or **Administrator** access right (User implies Invoicing access).

## Main flows

* **Buildings & units** - create a building, then *Generate Units* (floors x units per floor, numbering pattern).
* **Tenancy contract** - pick a unit and tenant, set rent (per month or per year), payment frequency (1-12 months),
  deposit and charges (one-time on the move-in invoice; monthly/annual charges prorated on each rent invoice).
  *Confirm* builds the schedule, the move-in invoice and marks the unit Rented (or Reserved for a future start).
* **PDC cheques** - *Register Cheques* creates one cheque per instalment (auto-numbered, VAT included).
  Deposit > Cleared registers the payment on the rent invoice (creating/posting it if needed).
  Bounced cancels the payment, reopens the invoice, invoices the bounce fee and schedules a follow-up; then *Register Replacement*.
* **Renew** - new contract from the day after the end, % / fixed / new rent, deposit carried over (only the difference is invoiced).
* **Terminate / settle** - unused rent credit, penalty in months of rent, deductions pre-filled from the move-out inspection;
  one settlement document (credit note when money is due to the tenant, invoice otherwise). Future instalments are
  cancelled and undeposited cheques returned.
* **Sales** - payment plans (booking, months after booking, handover, construction milestones, post-handover splits),
  booking reserves the unit, transfer fee invoice, broker commission bill, *Complete & Handover* transfers ownership.
* **Maintenance** - SLA deadline by category/priority, contractor bill, re-charge to owner or tenant with markup,
  optional "unit unavailable during works". Tenants can submit requests with photos from the portal.
* **Inspections** - move-in / move-out / routine checklists with photos, meter readings, signatures; raise maintenance for damages.
* **Documents** - title deeds, Ejari, IDs, trade licences with expiry reminders; optionally visible on the portal.
* **Reporting** - dashboard, rent roll, collections forecast, occupancy, sales analysis, owner statement (PDF).

## Portal

Tenants: contracts, payment schedule with cheque status, invoices, contract / statement PDFs, documents, maintenance requests.
Owners: their properties, tenancy history, maintenance. Buyers: purchases and payment plan.

## Scheduled actions

Contract lifecycle (activate / expire / renewal reminders), rent invoicing, sale instalment invoicing,
overdue reminders & late fees, cheques to deposit today, document expiry.

## Licence

Proprietary - High Systems Electromechanics LLC. See `LICENSE`.
