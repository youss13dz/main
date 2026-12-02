# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged


class RealEstateCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.re_auto_post_invoice = False
        cls.bank_journal = cls.env['account.journal'].search(
            [('type', '=', 'bank'), ('company_id', '=', cls.company.id)], limit=1)
        cls.company.re_cheque_journal_id = cls.bank_journal
        cls.owner = cls.env['res.partner'].create({'name': 'Owner Test', 're_management_fee_percent': 5})
        cls.tenant = cls.env['res.partner'].create({'name': 'Tenant Test', 'email': 'tenant@example.com'})
        cls.buyer = cls.env['res.partner'].create({'name': 'Buyer Test'})
        cls.broker = cls.env['res.partner'].create({'name': 'Broker Test', 're_commission_percent': 2})
        cls.vendor = cls.env['res.partner'].create({'name': 'Contractor Test'})
        cls.type_apartment = cls.env.ref('hse_real_estate.type_apartment')
        cls.type_office = cls.env.ref('hse_real_estate.type_office')
        cls.project = cls.env['hse.property.project'].create({'name': 'Test Tower', 'owner_id': cls.owner.id,
                                                              'city': 'Dubai'})
        cls.unit = cls.env['hse.property'].create({
            'name': 'Test Tower - 101', 'project_id': cls.project.id, 'type_id': cls.type_apartment.id,
            'rent_amount': 120000, 'rent_unit': 'year', 'state': 'available', 'built_up_area': 1000,
            'purpose': 'both', 'sale_price': 1500000,
        })
        # residential rent without taxes keeps amounts easy to assert
        cls.env.ref('hse_real_estate.product_rent_residential').taxes_id = False
        cls.env.ref('hse_real_estate.product_security_deposit').taxes_id = False
        cls.env.ref('hse_real_estate.product_property_sale').taxes_id = False
        cls.env.ref('hse_real_estate.product_damage').taxes_id = False
        cls.env.ref('hse_real_estate.product_termination_fee').taxes_id = False

    def _new_lease(self, **vals):
        values = {
            'property_id': self.unit.id,
            'tenant_id': self.tenant.id,
            'date_start': date(2026, 1, 1),
            'date_end': date(2026, 12, 31),
            'payment_frequency': '3',
            'deposit_amount': 6000,
        }
        values.update(vals)
        return self.env['hse.lease'].create(values)


@tagged('post_install', '-at_install')
class TestLease(RealEstateCommon):

    def test_01_schedule_and_confirm(self):
        lease = self._new_lease()
        self.assertTrue(lease.name.startswith('TC/'))
        self.assertEqual(lease.annual_rent, 120000)
        self.assertEqual(lease.contract_value, 120000)
        lease.action_confirm()
        self.assertEqual(lease.state, 'active')
        self.assertEqual(len(lease.installment_ids), 4)
        self.assertEqual(lease.installment_ids.mapped('amount'), [30000.0] * 4)
        self.assertEqual(lease.installment_ids[1].due_date, date(2026, 4, 1))
        self.assertEqual(lease.installment_ids[-1].period_end, date(2026, 12, 31))
        self.assertEqual(self.unit.state, 'rented')
        self.assertEqual(lease.move_in_invoice_id.amount_total, 6000)
        self.assertEqual(lease.deposit_state, 'pending')
        self.assertTrue(self.tenant.re_is_tenant)

    def test_02_prorated_last_period_and_monthly_rent(self):
        lease = self._new_lease(date_start=date(2026, 1, 1), date_end=date(2026, 8, 15), payment_frequency='6',
                                rent_amount=10000, rent_unit='month', deposit_amount=0)
        lease.action_generate_schedule()
        amounts = lease.installment_ids.mapped('amount')
        self.assertEqual(len(amounts), 2)
        self.assertEqual(amounts[0], 60000)
        # 1 Jul - 15 Aug = 1 month + 15/31
        self.assertAlmostEqual(amounts[1], round(10000 * (1 + 15 / 31), 2), places=2)
        self.assertAlmostEqual(sum(amounts), lease.contract_value, places=2)

    def test_03_overlap_is_refused(self):
        self._new_lease().action_confirm()
        other = self._new_lease(date_start=date(2026, 6, 1), date_end=date(2027, 5, 31))
        with self.assertRaises(ValidationError):
            other.action_confirm()

    def test_04_recurring_charges_on_invoices(self):
        chiller = self.env.ref('hse_real_estate.product_chiller')
        chiller.taxes_id = False
        lease = self._new_lease(charge_ids=[
            (0, 0, {'product_id': chiller.id, 'name': 'Chiller', 'frequency': 'monthly', 'amount': 300}),
            (0, 0, {'product_id': self.env.ref('hse_real_estate.product_registration_fee').id, 'name': 'Ejari',
                    'frequency': 'one_time', 'amount': 220}),
        ])
        lease.action_confirm()
        inst = lease.installment_ids[0]
        self.assertEqual(inst.charges_amount, 900)
        self.assertEqual(inst.total_amount, 30900)
        inst.action_create_invoice()
        self.assertEqual(len(inst.invoice_id.invoice_line_ids), 2)
        self.assertEqual(inst.invoice_id.amount_untaxed, 30900)
        self.assertEqual(inst.invoice_id.re_lease_id, lease)
        self.assertEqual(inst.invoice_id.invoice_date_due, inst.due_date)
        move_in_lines = lease.move_in_invoice_id.invoice_line_ids
        self.assertEqual(len(move_in_lines), 2)
        self.assertEqual(inst.state, 'invoiced')

    def test_05_cheque_clear_bounce_replace(self):
        lease = self._new_lease()
        lease.action_confirm()
        wizard = self.env['hse.lease.cheque.wizard'].with_context(default_lease_id=lease.id).create({
            'first_number': '000101'})
        self.assertEqual(len(wizard.line_ids), 4)
        wizard.action_register()
        cheques = lease.cheque_ids.sorted('cheque_date')
        self.assertEqual(cheques.mapped('name'), ['000101', '000102', '000103', '000104'])
        first = cheques[0]
        self.assertEqual(first.installment_id, lease.installment_ids[0])
        first.action_deposit()
        first.action_clear()
        inst = lease.installment_ids[0]
        self.assertEqual(first.state, 'cleared')
        self.assertTrue(first.payment_id)
        self.assertEqual(inst.invoice_id.state, 'posted')
        self.assertIn(inst.state, ('paid',))
        # bounce after clearing cancels the payment and reopens the invoice
        bounce = self.env['hse.cheque.bounce.wizard'].with_context(default_cheque_id=first.id).create({
            'reason': 'funds', 'fee_amount': 500})
        bounce.action_confirm()
        self.assertEqual(first.state, 'bounced')
        self.assertEqual(first.payment_id.state, 'canceled')
        self.assertEqual(inst.state, 'invoiced')
        self.assertTrue(first.bounce_fee_move_id)
        self.assertEqual(first.bounce_fee_move_id.partner_id, self.tenant)
        # replacement
        action = first.action_replace()
        replacement = self.env['hse.cheque'].with_context(**action['context']).create({'name': '000999'})
        self.assertEqual(first.state, 'replaced')
        self.assertEqual(replacement.installment_id, inst)
        self.assertEqual(inst.cheque_id, replacement)

    def test_06_renewal_carries_deposit(self):
        lease = self._new_lease()
        lease.action_confirm()
        lease.move_in_invoice_id.action_post()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=lease.move_in_invoice_id.ids).create({})._create_payments()
        self.assertEqual(lease.deposit_state, 'held')
        wiz = self.env['hse.lease.renew.wizard'].with_context(default_lease_id=lease.id).create({
            'increase_type': 'percent', 'increase_value': 5, 'deposit_amount': 6300})
        self.assertEqual(wiz.date_start, date(2027, 1, 1))
        self.assertEqual(wiz.new_rent, 126000)
        action = wiz.action_renew()
        new_lease = self.env['hse.lease'].browse(action['res_id'])
        self.assertEqual(new_lease.previous_lease_id, lease)
        self.assertEqual(lease.renewal_lease_id, new_lease)
        self.assertEqual(new_lease.state, 'confirmed')
        self.assertEqual(new_lease.deposit_carried_amount, 6000)
        self.assertEqual(new_lease.move_in_invoice_id.amount_total, 300)
        self.assertEqual(new_lease.annual_rent, 126000)
        self.assertEqual(self.unit.state, 'rented')

    def test_07_termination_settlement(self):
        lease = self._new_lease()
        lease.action_confirm()
        lease.move_in_invoice_id.action_post()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=lease.move_in_invoice_id.ids).create({})._create_payments()
        first = lease.installment_ids[0]
        first.action_create_invoice()
        first.invoice_id.action_post()
        inspection = self.env['hse.inspection'].create({
            'property_id': self.unit.id, 'lease_id': lease.id, 'inspection_type': 'move_out'})
        self.assertTrue(inspection.line_ids)
        inspection.line_ids[0].write({'condition': 'damaged', 'deduction_amount': 800})
        wiz = self.env['hse.lease.terminate.wizard'].with_context(default_lease_id=lease.id).create({
            'termination_date': date(2026, 2, 28), 'reason': 'tenant', 'penalty_months': 1})
        self.assertEqual(wiz.penalty_amount, 10000)
        self.assertEqual(sum(wiz.deduction_ids.mapped('amount')), 800)
        # unused rent: March of the first (invoiced) quarter
        self.assertAlmostEqual(wiz.unused_rent_amount, 10000, places=2)
        self.assertAlmostEqual(wiz.net_amount, 6000 + 10000 - 800 - 10000, places=2)
        wiz.action_terminate()
        self.assertEqual(lease.state, 'terminated')
        settlement = lease.settlement_move_id
        self.assertEqual(settlement.move_type, 'out_refund')
        self.assertAlmostEqual(settlement.amount_total, 5200, places=2)
        settlement.action_post()
        self.assertEqual(lease.deposit_state, 'refunded')
        cancelled = lease.installment_ids.filtered(lambda i: i.state == 'cancel')
        self.assertEqual(len(cancelled), 3)
        self.assertEqual(self.unit.state, 'available')

    def test_08_cancel_and_cron_lifecycle(self):
        lease = self._new_lease(date_start=fields.Date.today() + relativedelta(days=5),
                                date_end=fields.Date.today() + relativedelta(years=1, days=4))
        lease.action_confirm()
        self.assertEqual(lease.state, 'confirmed')
        self.assertEqual(self.unit.state, 'reserved')
        lease.action_cancel()
        self.assertEqual(lease.state, 'cancel')
        self.assertEqual(self.unit.state, 'available')
        # an ended lease expires through the cron
        old = self._new_lease(date_start=date(2024, 1, 1), date_end=date(2024, 12, 31))
        old.action_confirm()
        self.assertEqual(old.state, 'active')
        self.env['hse.lease']._cron_lease_lifecycle()
        self.assertEqual(old.state, 'expired')

    def test_09_auto_invoice_cron(self):
        self.company.re_auto_invoice = True
        self.company.re_invoice_days_before = 10
        today = fields.Date.today()
        lease = self._new_lease(date_start=today, date_end=today + relativedelta(years=1, days=-1))
        lease.action_confirm()
        self.env['hse.lease']._cron_rent_invoicing()
        self.assertTrue(lease.installment_ids[0].invoice_id)
        self.assertFalse(lease.installment_ids[1].invoice_id)


@tagged('post_install', '-at_install')
class TestSaleMaintenance(RealEstateCommon):

    def test_10_property_sale_flow(self):
        plan = self.env.ref('hse_real_estate.payment_plan_ready')
        sale = self.env['hse.property.sale'].create({
            'property_id': self.unit.id, 'buyer_id': self.buyer.id, 'discount_amount': 100000,
            'payment_plan_id': plan.id, 'broker_id': self.broker.id,
        })
        self.assertEqual(sale.sale_price, 1500000)
        self.assertEqual(sale.net_price, 1400000)
        self.assertEqual(sale.commission_amount, 28000)
        self.assertEqual(sale.seller_id, self.owner)
        sale.action_book()
        self.assertEqual(sale.state, 'booked')
        self.assertEqual(self.unit.state, 'reserved')
        self.assertEqual(sale.installment_ids.mapped('amount'), [140000, 1260000])
        booking = sale.installment_ids[0]
        self.assertTrue(booking.invoice_id)
        sale.action_confirm()
        self.assertEqual(sale.state, 'confirmed')
        with self.assertRaises(UserError):
            sale.action_done()
        for inst in sale.installment_ids:
            inst.action_create_invoice()
            inst.invoice_id.action_post()
            self.env['account.payment.register'].with_context(
                active_model='account.move', active_ids=inst.invoice_id.ids).create({})._create_payments()
        self.assertEqual(round(sale.paid_percent), 100)
        sale.action_create_transfer_fee_invoice()
        self.assertEqual(sale.transfer_fee_move_id.amount_untaxed, 56000)
        sale.action_create_commission_bill()
        self.assertEqual(sale.commission_bill_id.move_type, 'in_invoice')
        sale.title_deed_number = 'TD-1'
        sale.action_done()
        self.assertEqual(sale.state, 'done')
        self.assertEqual(self.unit.state, 'sold')
        self.assertEqual(self.unit.owner_id, self.buyer)
        self.assertEqual(self.unit.title_deed_number, 'TD-1')

    def test_11_payment_plan_must_total_100(self):
        with self.assertRaises(ValidationError):
            self.env['hse.payment.plan'].create({'name': 'Bad', 'line_ids': [
                (0, 0, {'name': 'A', 'percent': 40, 'due_type': 'booking'}),
                (0, 0, {'name': 'B', 'percent': 40, 'due_type': 'handover'})]})

    def test_12_maintenance_costs_and_recharge(self):
        lease = self._new_lease()
        lease.action_confirm()
        req = self.env['hse.maintenance.request'].create({
            'title': 'Leak', 'property_id': self.unit.id, 'vendor_id': self.vendor.id,
            'category_id': self.env.ref('hse_real_estate.maint_cat_plumbing').id, 'charge_to': 'tenant',
            'block_property': True,
            'line_ids': [(0, 0, {'name': 'Pipe', 'quantity': 2, 'unit_cost': 100, 'markup_percent': 20})],
        })
        self.assertEqual(req.lease_id, lease)
        self.assertEqual(req.tenant_id, self.tenant)
        self.assertTrue(req.name.startswith('MR/'))
        self.assertEqual(req.total_cost, 200)
        self.assertEqual(req.total_charge, 240)
        self.assertTrue(req.deadline)
        req.action_assign()
        req.action_start()
        req.action_create_vendor_bill()
        self.assertEqual(req.vendor_bill_id.amount_untaxed, 200)
        req.action_done()
        req.action_create_charge_invoice()
        self.assertEqual(req.charge_invoice_id.partner_id, self.tenant)
        self.assertEqual(req.charge_invoice_id.amount_untaxed, 240)

    def test_13_unit_generation_and_dashboard(self):
        wiz = self.env['hse.unit.generate.wizard'].create({
            'project_id': self.project.id, 'type_id': self.type_apartment.id, 'floor_from': 2, 'floor_to': 4,
            'units_per_floor': 3, 'rent_amount': 90000})
        self.assertEqual(wiz.unit_count, 9)
        wiz.action_generate()
        units = self.project.property_ids.filtered(lambda p: p.floor >= 2)
        self.assertEqual(len(units), 9)
        self.assertIn('302', units.mapped('unit_number'))
        wiz2 = self.env['hse.unit.generate.wizard'].create({
            'project_id': self.project.id, 'type_id': self.type_apartment.id, 'floor_from': 2, 'floor_to': 2,
            'units_per_floor': 3})
        wiz2.action_generate()
        self.assertEqual(len(self.project.property_ids.filtered(lambda p: p.floor == 2)), 3, "no duplicates")
        data = self.env['hse.property'].get_dashboard_data()
        self.assertIn('kpi', data)
        self.assertGreaterEqual(data['kpi']['properties'], 10)

    def test_14_owner_statement(self):
        lease = self._new_lease()
        lease.action_confirm()
        inst = lease.installment_ids[0]
        inst.action_create_invoice()
        inst.invoice_id.write({'invoice_date': date(2026, 1, 1)})
        inst.invoice_id.action_post()
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=inst.invoice_id.ids).create({})._create_payments()
        wiz = self.env['hse.owner.statement.wizard'].create({
            'owner_id': self.owner.id, 'date_from': date(2026, 1, 1), 'date_to': date(2026, 3, 31)})
        wiz.action_compute()
        self.assertEqual(len(wiz.line_ids), 1)
        self.assertEqual(wiz.total_collected, 30000)
        self.assertEqual(wiz.total_fees, 1500)
        self.assertEqual(wiz.total_net, 28500)

    def test_15_document_expiry(self):
        doc = self.env['hse.property.document'].create({
            'name': 'Insurance', 'document_type_id': self.env.ref('hse_real_estate.doctype_building_insurance').id,
            'property_id': self.unit.id, 'expiry_date': fields.Date.today() + relativedelta(days=10)})
        self.assertEqual(doc.state, 'expiring')
        self.assertIn(doc, self.env['hse.property.document'].search([('state', '=', 'expiring')]))
        self.env['hse.property.document']._cron_document_expiry()
        self.assertTrue(doc.reminder_sent)
        self.assertTrue(doc.activity_ids)


@tagged('post_install', '-at_install')
class TestPortal(HttpCase):

    def test_20_portal_pages(self):
        portal_user = self.env['res.users'].create({
            'name': 'Portal Tenant', 'login': 'portal_tenant_re', 'password': 'portal_tenant_re',
            'email': 'pt@example.com', 'group_ids': [(6, 0, [self.env.ref('base.group_portal').id])],
        })
        unit = self.env['hse.property'].create({
            'name': 'Portal Unit', 'type_id': self.env.ref('hse_real_estate.type_apartment').id,
            'rent_amount': 50000, 'state': 'available'})
        lease = self.env['hse.lease'].create({
            'property_id': unit.id, 'tenant_id': portal_user.partner_id.id,
            'date_start': fields.Date.today(), 'payment_frequency': '6'})
        lease.action_confirm()
        self.authenticate('portal_tenant_re', 'portal_tenant_re')
        for url in ('/my', '/my/leases', f'/my/leases/{lease.id}', '/my/maintenance', '/my/maintenance/new',
                    '/my/properties', '/my/purchases'):
            res = self.url_open(url)
            self.assertEqual(res.status_code, 200, url)
        self.assertIn(lease.name, self.url_open('/my/leases').text)
        res = self.url_open('/my/maintenance/new', data={
            'csrf_token': http_csrf(self), 'property_id': unit.id, 'title': 'Broken window', 'priority': '2',
            'description': 'Glass cracked'})
        self.assertEqual(res.status_code, 200)
        req = self.env['hse.maintenance.request'].search([('title', '=', 'Broken window')])
        self.assertTrue(req)
        self.assertEqual(req.source, 'portal')
        self.assertEqual(req.lease_id, lease)
        self.assertEqual(self.url_open(f'/my/maintenance/{req.id}').status_code, 200)
        # another tenant's lease is not reachable
        other = self.env['res.partner'].create({'name': 'Someone else'})
        unit2 = self.env['hse.property'].create({
            'name': 'Other Unit', 'type_id': self.env.ref('hse_real_estate.type_apartment').id,
            'rent_amount': 1000, 'state': 'available'})
        other_lease = self.env['hse.lease'].create({'property_id': unit2.id, 'tenant_id': other.id,
                                                    'date_start': fields.Date.today()})
        other_lease.action_confirm()
        res = self.url_open(f'/my/leases/{other_lease.id}')
        self.assertNotIn(other_lease.name, res.text)


def http_csrf(case):
    """Fetch a CSRF token for the current HttpCase session."""
    res = case.url_open('/my/maintenance/new')
    import re
    match = re.search(r'name="csrf_token" value="([^"]+)"', res.text)
    return match.group(1) if match else ''
