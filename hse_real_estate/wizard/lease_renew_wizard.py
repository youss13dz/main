# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from ..models.res_company import PAYMENT_FREQUENCIES


class HseLeaseRenewWizard(models.TransientModel):
    _name = 'hse.lease.renew.wizard'
    _description = 'Renew Tenancy Contract'

    lease_id = fields.Many2one('hse.lease', required=True, readonly=True)
    currency_id = fields.Many2one(related='lease_id.currency_id')
    current_rent = fields.Monetary(related='lease_id.rent_amount', string='Current Rent')
    current_rent_unit = fields.Selection(related='lease_id.rent_unit')
    date_start = fields.Date(string='New Start Date', required=True, compute='_compute_dates', store=True,
                             readonly=False, precompute=True)
    duration_months = fields.Integer(string='Duration (months)', default=12, required=True)
    date_end = fields.Date(string='New End Date', required=True, compute='_compute_dates', store=True,
                           readonly=False, precompute=True)
    increase_type = fields.Selection([('percent', 'Percentage'), ('amount', 'Fixed Increase'),
                                      ('new', 'New Rent')], default='percent', required=True)
    increase_value = fields.Float(string='Increase')
    new_rent = fields.Monetary(compute='_compute_new_rent', store=True, readonly=False, required=True,
                               precompute=True)
    payment_frequency = fields.Selection(PAYMENT_FREQUENCIES, required=True,
                                         compute='_compute_defaults', store=True, readonly=False, precompute=True)
    deposit_amount = fields.Monetary(string='New Deposit', compute='_compute_defaults', store=True, readonly=False,
                                     precompute=True)
    carry_deposit = fields.Boolean(string='Carry Over Current Deposit', default=True,
                                   help="The deposit already held is transferred; only the difference is invoiced.")
    copy_charges = fields.Boolean(string='Copy Recurring Charges', default=True)
    confirm = fields.Boolean(string='Confirm New Contract', default=True)

    @api.depends('lease_id', 'duration_months')
    def _compute_dates(self):
        for wiz in self:
            start = wiz.lease_id.date_end + timedelta(days=1) if wiz.lease_id.date_end else fields.Date.today()
            wiz.date_start = start
            wiz.date_end = start + relativedelta(months=wiz.duration_months or 12) - timedelta(days=1)

    @api.depends('lease_id')
    def _compute_defaults(self):
        for wiz in self:
            wiz.payment_frequency = wiz.lease_id.payment_frequency
            wiz.deposit_amount = wiz.lease_id.deposit_amount

    @api.depends('increase_type', 'increase_value', 'current_rent')
    def _compute_new_rent(self):
        for wiz in self:
            if wiz.increase_type == 'percent':
                wiz.new_rent = wiz.currency_id.round(wiz.current_rent * (1 + wiz.increase_value / 100))
            elif wiz.increase_type == 'amount':
                wiz.new_rent = wiz.current_rent + wiz.increase_value
            elif not wiz.new_rent:
                wiz.new_rent = wiz.current_rent

    def action_renew(self):
        self.ensure_one()
        lease = self.lease_id
        if self.date_end < self.date_start:
            raise UserError(_("The end date must be after the start date."))
        carried = 0.0
        if self.carry_deposit and lease.deposit_state == 'held':
            carried = min(lease.deposit_amount, self.deposit_amount)
        charges = lease.charge_ids.filtered(lambda c: c.frequency != 'one_time') if self.copy_charges else \
            self.env['hse.lease.charge']
        new_lease = lease.copy({
            'date_start': self.date_start,
            'date_end': self.date_end,
            'date_signed': fields.Date.context_today(self),
            'rent_amount': self.new_rent,
            'rent_unit': lease.rent_unit,
            'payment_frequency': self.payment_frequency,
            'deposit_amount': self.deposit_amount,
            'deposit_carried_amount': carried,
            'previous_lease_id': lease.id,
            'charge_ids': [Command.clear()] + [Command.create({
                'product_id': c.product_id.id, 'name': c.name, 'frequency': c.frequency, 'amount': c.amount,
            }) for c in charges],
            'registration_number': False,
        })
        lease.renewal_lease_id = new_lease
        lease.message_post(body=_("Renewed by %s.", new_lease._get_html_link()))
        new_lease.message_post(body=_("Renewal of %s.", lease._get_html_link()))
        if self.confirm:
            new_lease.action_confirm()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'hse.lease',
            'res_id': new_lease.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }
