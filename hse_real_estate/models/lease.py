# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
import calendar
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command, Domain

from .property import RENT_UNITS
from .res_company import PAYMENT_FREQUENCIES

LEASE_STATES = [
    ('draft', 'Draft'),
    ('confirmed', 'Confirmed'),
    ('active', 'Active'),
    ('expired', 'Expired'),
    ('renewed', 'Renewed'),
    ('terminated', 'Terminated'),
    ('cancel', 'Cancelled'),
]

PAYMENT_METHODS = [
    ('cheque', 'Post-Dated Cheques'),
    ('transfer', 'Bank Transfer'),
    ('direct_debit', 'Direct Debit'),
    ('card', 'Card'),
    ('cash', 'Cash'),
]


def months_between(start, end):
    """Fractional number of months covered by the inclusive period [start, end]."""
    if not start or not end or end < start:
        return 0.0
    delta = relativedelta(end + timedelta(days=1), start)
    months = delta.years * 12 + delta.months
    if delta.days:
        anchor = start + relativedelta(months=months)
        months += delta.days / calendar.monthrange(anchor.year, anchor.month)[1]
    return months


class HseLease(models.Model):
    _name = 'hse.lease'
    _description = 'Tenancy Contract'
    _inherit = ['portal.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'
    _check_company_auto = True
    _rec_names_search = ['name', 'registration_number', 'tenant_id', 'property_id']

    name = fields.Char(string='Contract No.', required=True, copy=False, readonly=True, index='trigram',
                       default=lambda self: _('New'))
    state = fields.Selection(LEASE_STATES, default='draft', required=True, tracking=True, index=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    user_id = fields.Many2one('res.users', string='Responsible', default=lambda self: self.env.user,
                              domain=[('share', '=', False)], tracking=True)

    # Parties & property
    property_id = fields.Many2one(
        'hse.property', required=True, tracking=True, check_company=True, index=True,
        domain="[('purpose', 'in', ('rent', 'both')), ('state', 'not in', ('sold',))]")
    project_id = fields.Many2one(related='property_id.project_id', store=True, index=True)
    owner_id = fields.Many2one(related='property_id.owner_id', store=True, string='Landlord')
    property_category = fields.Selection(related='property_id.category', store=True, string='Category')
    tenant_id = fields.Many2one('res.partner', required=True, tracking=True, index=True)
    occupant_count = fields.Integer(string='Occupants')
    business_activity = fields.Char(help="Permitted use / trade activity for commercial leases.")
    lease_type = fields.Selection([('residential', 'Residential'), ('commercial', 'Commercial')],
                                  compute='_compute_lease_type', store=True, readonly=False, required=True,
                                  precompute=True)

    # Term
    date_signed = fields.Date(string='Signature Date', default=fields.Date.context_today, tracking=True)
    date_start = fields.Date(string='Start Date', required=True, tracking=True,
                             default=fields.Date.context_today)
    date_end = fields.Date(string='End Date', required=True, tracking=True,
                           compute='_compute_date_end', store=True, readonly=False, precompute=True)
    duration_months = fields.Float(compute='_compute_duration', string='Duration (months)', digits=(16, 1))
    days_to_expiry = fields.Integer(compute='_compute_duration')
    is_expiring = fields.Boolean(compute='_compute_duration', search='_search_is_expiring',
                                 string='Expiring Soon')
    notice_period_days = fields.Integer(default=lambda self: self.env.company.re_default_notice_period,
                                        string='Notice Period (days)')

    # Rent
    rent_amount = fields.Monetary(string='Rent', required=True, tracking=True,
                                  compute='_compute_rent_amount', store=True, readonly=False, precompute=True)
    rent_unit = fields.Selection(RENT_UNITS, required=True, default='year',
                                 compute='_compute_rent_amount', store=True, readonly=False, precompute=True)
    monthly_rent = fields.Monetary(compute='_compute_rent_totals', store=True)
    annual_rent = fields.Monetary(compute='_compute_rent_totals', store=True, aggregator='sum')
    contract_value = fields.Monetary(compute='_compute_rent_totals', store=True, string='Total Rent (term)',
                                     aggregator='sum')
    payment_frequency = fields.Selection(PAYMENT_FREQUENCIES, required=True, tracking=True,
                                         default=lambda self: self.env.company.re_default_payment_frequency or '3')
    payment_method = fields.Selection(PAYMENT_METHODS, default='cheque', required=True, tracking=True)
    installment_count = fields.Integer(compute='_compute_installment_stats', string='Instalments')
    installment_ids = fields.One2many('hse.lease.installment', 'lease_id', string='Payment Schedule', copy=False)
    charge_ids = fields.One2many('hse.lease.charge', 'lease_id', string='Additional Charges', copy=True)

    # Deposit
    deposit_amount = fields.Monetary(string='Security Deposit', tracking=True,
                                     compute='_compute_deposit_amount', store=True, readonly=False, precompute=True)
    deposit_carried_amount = fields.Monetary(
        string='Deposit Carried Over', copy=False,
        help="Part of the deposit already held from the previous contract (renewals).")
    move_in_invoice_id = fields.Many2one('account.move', string='Move-in Invoice', copy=False, readonly=True)
    settlement_move_id = fields.Many2one('account.move', string='Settlement', copy=False, readonly=True)
    deposit_state = fields.Selection([
        ('none', 'No Deposit'), ('pending', 'Awaiting Payment'), ('held', 'Held'),
        ('refunded', 'Settled / Refunded')], compute='_compute_deposit_state', store=True, string='Deposit Status')

    # Registration
    registration_system = fields.Selection([
        ('ejari', 'Ejari (Dubai)'), ('tawtheeq', 'Tawtheeq (Abu Dhabi)'), ('sharjah', 'Sharjah Municipality'),
        ('ejar', 'Ejar (KSA)'), ('other', 'Other')], string='Registration System')
    registration_number = fields.Char(string='Registration No.', tracking=True, copy=False)
    registration_date = fields.Date(copy=False)

    # Broker
    broker_id = fields.Many2one('res.partner', string='Broker / Agent')
    commission_type = fields.Selection([('percent', 'Percentage of Annual Rent'), ('fixed', 'Fixed Amount')],
                                       default='percent')
    commission_value = fields.Float(compute='_compute_commission_value', store=True, readonly=False)
    commission_amount = fields.Monetary(compute='_compute_commission_amount', store=True)
    commission_bill_id = fields.Many2one('account.move', string='Commission Bill', copy=False, readonly=True)

    # Lifecycle links
    previous_lease_id = fields.Many2one('hse.lease', string='Previous Contract', copy=False, readonly=True)
    renewal_lease_id = fields.Many2one('hse.lease', string='Renewal Contract', copy=False, readonly=True)
    renewal_reminder_sent = fields.Boolean(copy=False)
    termination_date = fields.Date(copy=False, readonly=True, tracking=True)
    termination_reason = fields.Selection([
        ('tenant', 'Tenant Request'), ('non_payment', 'Non-Payment'), ('breach', 'Breach of Contract'),
        ('mutual', 'Mutual Agreement'), ('sale', 'Property Sold'), ('other', 'Other')], copy=False, readonly=True)
    termination_note = fields.Text(copy=False, readonly=True)

    terms = fields.Html(string='Terms & Conditions', default=lambda self: self.env.company.re_lease_terms)
    note = fields.Text(string='Internal Notes')

    cheque_ids = fields.One2many('hse.cheque', 'lease_id', string='Cheques')
    document_ids = fields.One2many('hse.property.document', 'lease_id', string='Documents')
    inspection_ids = fields.One2many('hse.inspection', 'lease_id', string='Inspections')
    maintenance_ids = fields.One2many('hse.maintenance.request', 'lease_id', string='Maintenance Requests')
    invoice_ids = fields.One2many('account.move', 're_lease_id', string='Invoices')

    invoice_count = fields.Integer(compute='_compute_financials')
    cheque_count = fields.Integer(compute='_compute_financials')
    amount_invoiced = fields.Monetary(compute='_compute_financials')
    amount_paid = fields.Monetary(compute='_compute_financials')
    amount_due = fields.Monetary(compute='_compute_financials', string='Balance Due')
    amount_overdue = fields.Monetary(compute='_compute_financials')
    next_due_date = fields.Date(compute='_compute_installment_stats')

    _date_check = models.Constraint('CHECK(date_end >= date_start)', 'The end date must be after the start date.')
    _name_company_uniq = models.Constraint('UNIQUE(name, company_id)', 'The contract number must be unique.')

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------
    @api.depends('property_id.category')
    def _compute_lease_type(self):
        for lease in self:
            lease.lease_type = 'commercial' if lease.property_id.category in ('commercial', 'industrial') \
                else 'residential'

    @api.depends('date_start')
    def _compute_date_end(self):
        for lease in self:
            if lease.date_start and (not lease.date_end or lease.date_end < lease.date_start):
                lease.date_end = lease.date_start + relativedelta(years=1) - timedelta(days=1)

    @api.depends('property_id')
    def _compute_rent_amount(self):
        for lease in self:
            if lease.property_id and not lease.rent_amount:
                lease.rent_amount = lease.property_id.rent_amount
                lease.rent_unit = lease.property_id.rent_unit
            elif not lease.rent_unit:
                lease.rent_unit = 'year'

    @api.depends('property_id', 'rent_amount', 'rent_unit')
    def _compute_deposit_amount(self):
        for lease in self:
            if lease.state != 'draft' or lease.deposit_amount:
                continue
            annual = lease.rent_amount * 12 if lease.rent_unit == 'month' else lease.rent_amount
            lease.deposit_amount = lease.currency_id.round(annual * (lease.property_id.security_deposit_percent or 0) / 100)

    def _raw_monthly_rent(self):
        """Unrounded monthly rent, used for schedules and prorations."""
        self.ensure_one()
        return self.rent_amount if self.rent_unit == 'month' else self.rent_amount / 12.0

    @api.depends('rent_amount', 'rent_unit', 'date_start', 'date_end')
    def _compute_rent_totals(self):
        for lease in self:
            monthly = lease.rent_amount if lease.rent_unit == 'month' else lease.rent_amount / 12.0
            lease.monthly_rent = monthly
            lease.annual_rent = monthly * 12
            lease.contract_value = lease.currency_id.round(monthly * months_between(lease.date_start, lease.date_end))

    @api.depends('date_start', 'date_end', 'state')
    def _compute_duration(self):
        today = fields.Date.context_today(self)
        for lease in self:
            lease.duration_months = months_between(lease.date_start, lease.date_end)
            lease.days_to_expiry = (lease.date_end - today).days if lease.date_end else 0
            notice = max(lease.notice_period_days, lease.company_id.re_renewal_notice_days or 0)
            lease.is_expiring = lease.state == 'active' and 0 <= lease.days_to_expiry <= notice

    def _search_is_expiring(self, operator, value):
        if operator != 'in':
            return NotImplemented
        today = fields.Date.context_today(self)
        notice = self.env.company.re_renewal_notice_days or 60
        domain = Domain([('state', '=', 'active'), ('date_end', '>=', today),
                         ('date_end', '<=', fields.Date.add(today, days=notice))])
        return domain if True in value else ~domain

    @api.depends('broker_id')
    def _compute_commission_value(self):
        for lease in self:
            if lease.broker_id and not lease.commission_value:
                lease.commission_value = lease.broker_id.re_commission_percent

    @api.depends('commission_type', 'commission_value', 'annual_rent', 'broker_id')
    def _compute_commission_amount(self):
        for lease in self:
            if not lease.broker_id:
                lease.commission_amount = 0.0
            elif lease.commission_type == 'percent':
                lease.commission_amount = lease.currency_id.round(lease.annual_rent * lease.commission_value / 100)
            else:
                lease.commission_amount = lease.commission_value

    @api.depends('deposit_amount', 'deposit_carried_amount', 'move_in_invoice_id.payment_state',
                 'settlement_move_id.state')
    def _compute_deposit_state(self):
        for lease in self:
            if lease.currency_id.is_zero(lease.deposit_amount):
                lease.deposit_state = 'none'
            elif lease.settlement_move_id and lease.settlement_move_id.state == 'posted':
                lease.deposit_state = 'refunded'
            elif lease.deposit_carried_amount >= lease.deposit_amount or \
                    lease.move_in_invoice_id.payment_state in ('paid', 'in_payment'):
                lease.deposit_state = 'held'
            else:
                lease.deposit_state = 'pending'

    @api.depends('installment_ids.state', 'installment_ids.due_date')
    def _compute_installment_stats(self):
        for lease in self:
            insts = lease.installment_ids.filtered(lambda i: i.state != 'cancel')
            lease.installment_count = len(insts)
            upcoming = insts.filtered(lambda i: i.state in ('pending', 'invoiced', 'partial')).sorted('due_date')
            lease.next_due_date = upcoming[:1].due_date

    def _compute_financials(self):
        for lease in self:
            invoices = lease.invoice_ids.filtered(lambda m: m.state == 'posted' and m.move_type == 'out_invoice')
            refunds = lease.invoice_ids.filtered(lambda m: m.state == 'posted' and m.move_type == 'out_refund')
            lease.invoice_count = len(lease.invoice_ids)
            lease.cheque_count = len(lease.cheque_ids)
            lease.amount_invoiced = sum(invoices.mapped('amount_total')) - sum(refunds.mapped('amount_total'))
            lease.amount_due = sum(invoices.mapped('amount_residual'))
            lease.amount_paid = sum(invoices.mapped('amount_total')) - lease.amount_due
            lease.amount_overdue = sum(lease.installment_ids.filtered('is_overdue').mapped('amount_residual'))

    def _compute_access_url(self):
        super()._compute_access_url()
        for lease in self:
            lease.access_url = f'/my/leases/{lease.id}'

    # ------------------------------------------------------------------
    # Constraints / CRUD
    # ------------------------------------------------------------------
    @api.constrains('property_id', 'date_start', 'date_end', 'state')
    def _check_overlap(self):
        for lease in self.filtered(lambda l: l.state in ('confirmed', 'active')):
            overlap = self.search([
                ('id', '!=', lease.id), ('property_id', '=', lease.property_id.id),
                ('state', 'in', ('confirmed', 'active')),
                ('date_start', '<=', lease.date_end), ('date_end', '>=', lease.date_start),
            ], limit=1)
            if overlap:
                raise ValidationError(_("%(prop)s is already leased under %(lease)s for an overlapping period.",
                                        prop=lease.property_id.display_name, lease=overlap.name))

    @api.constrains('rent_amount', 'deposit_amount')
    def _check_amounts(self):
        for lease in self:
            if lease.rent_amount < 0 or lease.deposit_amount < 0:
                raise ValidationError(_("Rent and deposit cannot be negative."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['name'] = self.env['ir.sequence'].with_company(company).next_by_code('hse.lease') or _('New')
        leases = super().create(vals_list)
        leases.tenant_id.filtered(lambda p: not p.re_is_tenant).write({'re_is_tenant': True})
        return leases

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if self.filtered(lambda l: l.state not in ('draft', 'cancel')):
            raise UserError(_("Only draft or cancelled contracts can be deleted."))

    # ------------------------------------------------------------------
    # Schedule
    # ------------------------------------------------------------------
    def _prepare_schedule(self):
        """Split the lease term into payment periods according to the frequency.
        Rent is payable in advance, on the first day of each period."""
        self.ensure_one()
        freq = int(self.payment_frequency)
        lines = []
        p_start = self.date_start
        seq = 1
        while p_start <= self.date_end:
            period_end = min(p_start + relativedelta(months=freq) - timedelta(days=1), self.date_end)
            amount = self.currency_id.round(self._raw_monthly_rent() * months_between(p_start, period_end))
            lines.append({'sequence': seq, 'period_start': p_start, 'period_end': period_end,
                          'due_date': p_start, 'amount': amount})
            p_start = period_end + timedelta(days=1)
            seq += 1
        if lines:
            diff = self.contract_value - sum(line['amount'] for line in lines)
            lines[-1]['amount'] = self.currency_id.round(lines[-1]['amount'] + diff)
        total = len(lines)
        for line in lines:
            line['name'] = _("Rent %(seq)s/%(total)s", seq=line['sequence'], total=total)
        return lines

    def action_generate_schedule(self):
        for lease in self:
            if lease.installment_ids.filtered(lambda i: i.invoice_id and i.invoice_id.state != 'cancel'):
                raise UserError(_("The schedule of %s already has invoices and cannot be regenerated.", lease.name))
            if not lease.rent_amount:
                raise UserError(_("Set the rent amount before generating the schedule."))
            lease.installment_ids.unlink()
            lease.installment_ids = [Command.create(vals) for vals in lease._prepare_schedule()]
        return True

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_confirm(self):
        today = fields.Date.context_today(self)
        for lease in self:
            if lease.state != 'draft':
                continue
            if lease.property_id.state == 'sold':
                raise UserError(_("%s is sold and cannot be leased.", lease.property_id.display_name))
            if not lease.installment_ids:
                lease.action_generate_schedule()
            lease.state = 'active' if lease.date_start <= today else 'confirmed'
            lease._create_move_in_invoice()
            lease._portal_ensure_token()
            lease.message_post(body=_("Tenancy contract confirmed."))
        self.property_id._update_occupancy_state()
        return True

    def action_activate(self):
        self.filtered(lambda l: l.state == 'confirmed').write({'state': 'active'})
        self.property_id._update_occupancy_state()
        return True

    def action_cancel(self):
        for lease in self:
            if lease.state not in ('draft', 'confirmed'):
                raise UserError(_("Only draft or confirmed contracts can be cancelled. Use Terminate instead."))
            paid = lease.invoice_ids.filtered(lambda m: m.state == 'posted' and m.payment_state != 'not_paid')
            if paid:
                raise UserError(_("%s has paid invoices. Terminate the contract instead.", lease.name))
            lease.invoice_ids.filtered(lambda m: m.state == 'draft').button_cancel()
            lease.installment_ids.write({'cancelled': True})
            lease.cheque_ids.filtered(lambda c: c.state == 'received').write({'state': 'returned'})
        self.write({'state': 'cancel'})
        self.property_id._update_occupancy_state()
        return True

    def action_draft(self):
        for lease in self:
            if lease.state != 'cancel':
                raise UserError(_("Only cancelled contracts can be reset to draft."))
            lease.installment_ids.filtered(lambda i: not i.invoice_id or i.invoice_id.state == 'cancel').unlink()
        self.write({'state': 'draft', 'move_in_invoice_id': False})
        return True

    def action_open_renew_wizard(self):
        self.ensure_one()
        if self.state not in ('active', 'expired', 'confirmed'):
            raise UserError(_("Only active or expired contracts can be renewed."))
        if self.renewal_lease_id and self.renewal_lease_id.state != 'cancel':
            raise UserError(_("This contract has already been renewed by %s.", self.renewal_lease_id.name))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Renew Contract'),
            'res_model': 'hse.lease.renew.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lease_id': self.id},
        }

    def action_open_terminate_wizard(self):
        self.ensure_one()
        if self.state not in ('active', 'confirmed', 'expired'):
            raise UserError(_("Only active, confirmed or expired contracts can be terminated."))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Terminate / Settle Contract'),
            'res_model': 'hse.lease.terminate.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lease_id': self.id},
        }

    def action_open_cheque_wizard(self):
        self.ensure_one()
        if not self.installment_ids:
            raise UserError(_("Generate the payment schedule first."))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Register Cheques'),
            'res_model': 'hse.lease.cheque.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lease_id': self.id},
        }

    # ------------------------------------------------------------------
    # Invoicing
    # ------------------------------------------------------------------
    def _base_invoice_vals(self, move_type='out_invoice', partner=None):
        self.ensure_one()
        vals = {
            'move_type': move_type,
            'partner_id': (partner or self.tenant_id).id,
            'company_id': self.company_id.id,
            'currency_id': self.currency_id.id,
            'invoice_date': fields.Date.context_today(self),
            'invoice_origin': self.name,
            're_lease_id': self.id,
            're_property_id': self.property_id.id,
        }
        if move_type in ('out_invoice', 'out_refund') and self.company_id.re_invoice_journal_id:
            vals['journal_id'] = self.company_id.re_invoice_journal_id.id
        return vals

    def _line_vals(self, product, name, amount, quantity=1.0):
        self.ensure_one()
        vals = {
            'product_id': product.id if product else False,
            'name': name,
            'quantity': quantity,
            'price_unit': amount,
        }
        distribution = self.property_id._get_analytic_distribution()
        if distribution:
            vals['analytic_distribution'] = distribution
        return vals

    def _create_move_in_invoice(self):
        """Invoice the security deposit (net of any carried-over amount) and one-time charges."""
        self.ensure_one()
        if self.move_in_invoice_id:
            return self.move_in_invoice_id
        lines = []
        deposit_due = self.deposit_amount - self.deposit_carried_amount
        if self.currency_id.compare_amounts(deposit_due, 0) > 0:
            product = self.company_id.re_deposit_product_id
            if not product:
                raise UserError(_("Configure the Security Deposit product in Real Estate settings."))
            lines.append(self._line_vals(product, _("Security deposit - %s", self.property_id.display_name),
                                         deposit_due))
        for charge in self.charge_ids.filtered(lambda c: c.frequency == 'one_time' and not c.invoiced):
            lines.append(self._line_vals(charge.product_id, charge.name, charge.amount))
            charge.invoiced = True
        if not lines:
            return self.env['account.move']
        vals = self._base_invoice_vals()
        vals['ref'] = _("%s - Move-in", self.name)
        vals['invoice_line_ids'] = [Command.create(line) for line in lines]
        move = self.env['account.move'].with_company(self.company_id).create(vals)
        if self.company_id.re_auto_post_invoice:
            move.action_post()
        self.move_in_invoice_id = move
        return move

    def action_create_due_invoices(self):
        """Invoice every pending instalment due within the configured horizon."""
        for lease in self:
            horizon = fields.Date.add(fields.Date.context_today(self), days=lease.company_id.re_invoice_days_before)
            lease.installment_ids.filtered(
                lambda i: i.state == 'pending' and not i.cancelled and i.due_date <= horizon
            ).action_create_invoice()
        return True

    def action_create_commission_bill(self):
        for lease in self:
            if lease.commission_bill_id:
                continue
            if not lease.broker_id or lease.currency_id.is_zero(lease.commission_amount):
                raise UserError(_("Set a broker and a commission first."))
            product = lease.company_id.re_commission_product_id
            vals = lease._base_invoice_vals('in_invoice', lease.broker_id)
            vals['ref'] = _("Commission %s", lease.name)
            vals['invoice_line_ids'] = [Command.create(lease._line_vals(
                product, _("Leasing commission - %(lease)s (%(prop)s)", lease=lease.name,
                           prop=lease.property_id.display_name), lease.commission_amount))]
            lease.commission_bill_id = self.env['account.move'].with_company(lease.company_id).create(vals)
            lease.broker_id.filtered(lambda p: not p.re_is_broker).write({'re_is_broker': True})
        return self[:1]._action_open_move(self[:1].commission_bill_id)

    def _action_open_move(self, move):
        if not move:
            return True
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': move.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

    def action_view_invoices(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_out_invoice_type')
        action['domain'] = [('re_lease_id', '=', self.id)]
        action['context'] = {'create': False}
        return action

    def action_view_cheques(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hse_real_estate.action_hse_cheque')
        action['domain'] = [('lease_id', '=', self.id)]
        action['context'] = {'default_lease_id': self.id, 'default_partner_id': self.tenant_id.id}
        return action

    def _get_report_base_filename(self):
        self.ensure_one()
        return self.name

    def _re_demo_post_history(self):
        """Demo helper: invoice past rent, register cheques and payments so the demo database looks lived-in."""
        today = fields.Date.context_today(self)
        for lease in self.filtered(lambda l: l.state == 'active'):
            if lease.move_in_invoice_id.state == 'draft':
                lease.move_in_invoice_id.action_post()
            due = lease.installment_ids.filtered(lambda i: i.due_date <= today and i.state == 'pending')
            due.action_create_invoice()
            due.invoice_id.filtered(lambda m: m.state == 'draft').action_post()
            to_pay = lease.move_in_invoice_id | due[:-1].invoice_id if len(due) > 1 else lease.move_in_invoice_id
            for move in to_pay.filtered(lambda m: m.state == 'posted' and m.payment_state == 'not_paid'):
                self.env['account.payment.register'].with_context(
                    active_model='account.move', active_ids=move.ids).create({})._create_payments()
            if lease.payment_method == 'cheque':
                bank = self.env['res.bank'].search([], limit=1)
                for idx, inst in enumerate(lease.installment_ids, start=1):
                    state = 'cleared' if inst.state == 'paid' else 'received'
                    self.env['hse.cheque'].create({
                        'name': f"{100200 + lease.id * 10 + idx:06d}",
                        'partner_id': lease.tenant_id.id,
                        'bank_id': bank.id,
                        'amount': inst._amount_with_tax(remaining=False),
                        'cheque_date': inst.due_date,
                        'lease_id': lease.id,
                        'installment_id': inst.id,
                        'company_id': lease.company_id.id,
                        'state': state,
                        'clear_date': inst.due_date if state == 'cleared' else False,
                    })
        return True

    def action_preview(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'target': 'self', 'url': self.get_portal_url()}

    def action_send_contract(self):
        self.ensure_one()
        template = self.env.ref('hse_real_estate.mail_template_lease_confirmation', raise_if_not_found=False)
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_model': 'hse.lease',
                'default_res_ids': self.ids,
                'default_template_id': template.id if template else False,
                'default_composition_mode': 'comment',
                'force_email': True,
            },
        }

    # ------------------------------------------------------------------
    # Scheduled actions
    # ------------------------------------------------------------------
    @api.model
    def _cron_lease_lifecycle(self):
        today = fields.Date.context_today(self)
        # start confirmed contracts
        self.search([('state', '=', 'confirmed'), ('date_start', '<=', today)]).action_activate()
        # close ended contracts
        ended = self.search([('state', '=', 'active'), ('date_end', '<', today)])
        for lease in ended:
            renewed = lease.renewal_lease_id and lease.renewal_lease_id.state in ('confirmed', 'active')
            lease.state = 'renewed' if renewed else 'expired'
            if not renewed:
                lease.message_post(body=_("Contract expired on %s.", lease.date_end))
        ended.property_id._update_occupancy_state()
        # renewal reminders
        template = self.env.ref('hse_real_estate.mail_template_lease_renewal', raise_if_not_found=False)
        todo = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        for lease in self.search([('is_expiring', '=', True), ('renewal_reminder_sent', '=', False),
                                  ('renewal_lease_id', '=', False)]):
            lease.activity_schedule(
                activity_type_id=todo.id if todo else False,
                summary=_("Contract renewal"),
                note=_("Contract %(name)s ends on %(date)s. Contact the tenant about renewal.",
                       name=lease.name, date=lease.date_end),
                date_deadline=fields.Date.add(today, days=7),
                user_id=lease.user_id.id or self.env.user.id,
            )
            if template and lease.tenant_id.email:
                lease.message_post_with_source(template, subtype_xmlid='mail.mt_comment')
            lease.renewal_reminder_sent = True
        return True

    @api.model
    def _cron_rent_invoicing(self):
        today = fields.Date.context_today(self)
        Inst = self.env['hse.lease.installment']
        for company in self.env['res.company'].search([('re_auto_invoice', '=', True)]):
            horizon = fields.Date.add(today, days=company.re_invoice_days_before)
            installments = Inst.search([
                ('company_id', '=', company.id), ('state', '=', 'pending'), ('cancelled', '=', False),
                ('due_date', '<=', horizon), ('lease_id.state', 'in', ('confirmed', 'active')),
            ])
            for inst in installments:
                try:
                    with self.env.cr.savepoint():
                        inst.action_create_invoice()
                except UserError as e:
                    inst.lease_id.message_post(body=_("Automatic invoicing failed: %s", e))
        return True
