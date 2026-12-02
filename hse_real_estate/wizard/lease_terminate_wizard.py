# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from ..models.lease import months_between


class HseLeaseTerminateWizard(models.TransientModel):
    _name = 'hse.lease.terminate.wizard'
    _description = 'Terminate / Settle Tenancy Contract'

    lease_id = fields.Many2one('hse.lease', required=True, readonly=True)
    currency_id = fields.Many2one(related='lease_id.currency_id')
    termination_date = fields.Date(required=True, default=fields.Date.context_today,
                                   help="Last day of occupation.")
    reason = fields.Selection([
        ('tenant', 'Tenant Request'), ('non_payment', 'Non-Payment'), ('breach', 'Breach of Contract'),
        ('mutual', 'Mutual Agreement'), ('sale', 'Property Sold'), ('other', 'Other')],
        required=True, default='tenant')
    note = fields.Text()
    is_settlement_only = fields.Boolean(compute='_compute_is_settlement_only')

    deposit_amount = fields.Monetary(related='lease_id.deposit_amount', string='Deposit')
    deposit_state = fields.Selection(related='lease_id.deposit_state')
    refund_deposit = fields.Boolean(string='Settle Deposit', compute='_compute_refund_deposit', store=True,
                                    readonly=False, precompute=True)
    refund_unused_rent = fields.Boolean(string='Credit Unused Invoiced Rent', default=True)
    unused_rent_amount = fields.Monetary(compute='_compute_unused_rent', string='Unused Rent')
    penalty_months = fields.Float(string='Penalty (months of rent)')
    penalty_amount = fields.Monetary(compute='_compute_penalty', store=True, readonly=False, string='Penalty',
                                     precompute=True)
    deduction_ids = fields.One2many('hse.lease.terminate.deduction', 'wizard_id', string='Deductions',
                                    compute='_compute_deductions', store=True, readonly=False, precompute=True)
    total_deductions = fields.Monetary(compute='_compute_totals')
    net_amount = fields.Monetary(compute='_compute_totals', string='Net Settlement',
                                 help="Positive: refund due to the tenant. Negative: amount due by the tenant.")
    cancel_future = fields.Boolean(string='Cancel Future Instalments', default=True)
    return_cheques = fields.Boolean(string='Return Undeposited Cheques', default=True)

    @api.depends('lease_id.state')
    def _compute_is_settlement_only(self):
        for wiz in self:
            wiz.is_settlement_only = wiz.lease_id.state == 'expired'

    @api.depends('lease_id')
    def _compute_refund_deposit(self):
        for wiz in self:
            wiz.refund_deposit = wiz.lease_id.deposit_state == 'held'

    @api.depends('penalty_months', 'lease_id.monthly_rent')
    def _compute_penalty(self):
        for wiz in self:
            wiz.penalty_amount = wiz.currency_id.round(wiz.penalty_months * (wiz.lease_id._raw_monthly_rent() if wiz.lease_id else 0.0))

    @api.depends('lease_id')
    def _compute_deductions(self):
        for wiz in self:
            inspection = wiz.lease_id.inspection_ids.filtered(
                lambda i: i.inspection_type == 'move_out').sorted('date', reverse=True)[:1]
            commands = [Command.clear()]
            for line in inspection.line_ids.filtered(lambda l: l.deduction_amount):
                commands.append(Command.create({'name': f"{line.area}: {line.item}",
                                                'amount': line.deduction_amount}))
            wiz.deduction_ids = commands

    @api.depends('termination_date', 'refund_unused_rent', 'lease_id')
    def _compute_unused_rent(self):
        for wiz in self:
            total = 0.0
            if wiz.refund_unused_rent and wiz.termination_date:
                for inst in wiz.lease_id.installment_ids.filtered(
                        lambda i: i.invoice_id.state == 'posted' and i.period_end > wiz.termination_date):
                    start = max(inst.period_start, wiz.termination_date + timedelta(days=1))
                    total += wiz.lease_id._raw_monthly_rent() * months_between(start, inst.period_end)
            wiz.unused_rent_amount = wiz.currency_id.round(total) if wiz.currency_id else total

    @api.depends('deduction_ids.amount', 'penalty_amount', 'unused_rent_amount', 'refund_deposit')
    def _compute_totals(self):
        for wiz in self:
            wiz.total_deductions = sum(wiz.deduction_ids.mapped('amount')) + wiz.penalty_amount
            credit = (wiz.deposit_amount if wiz.refund_deposit else 0.0) + wiz.unused_rent_amount
            wiz.net_amount = credit - wiz.total_deductions

    def _settlement_lines(self, sign):
        """Lines for the settlement document. sign=1 for a credit note, -1 for an invoice."""
        lease = self.lease_id
        company = lease.company_id
        lines = []
        if self.refund_deposit and not self.currency_id.is_zero(self.deposit_amount):
            if not company.re_deposit_product_id:
                raise UserError(_("Configure the Security Deposit product in Real Estate settings."))
            lines.append(lease._line_vals(company.re_deposit_product_id,
                                          _("Security deposit refund - %s", lease.name), sign * self.deposit_amount))
        if not self.currency_id.is_zero(self.unused_rent_amount):
            lines.append(lease._line_vals(lease.property_id._get_rent_product(),
                                          _("Unused rent after %s", self.termination_date),
                                          sign * self.unused_rent_amount))
        damage = company.re_damage_product_id
        for ded in self.deduction_ids.filtered('amount'):
            lines.append(lease._line_vals(damage, ded.name, -sign * ded.amount))
        if not self.currency_id.is_zero(self.penalty_amount):
            lines.append(lease._line_vals(company.re_termination_fee_product_id or damage,
                                          _("Early termination penalty"), -sign * self.penalty_amount))
        return lines

    def _create_settlement(self):
        lease = self.lease_id
        net = self.net_amount
        if self.currency_id.is_zero(net) and not self.deduction_ids and not self.refund_deposit:
            return self.env['account.move']
        move_type = 'out_refund' if self.currency_id.compare_amounts(net, 0) >= 0 else 'out_invoice'
        sign = 1 if move_type == 'out_refund' else -1
        lines = self._settlement_lines(sign)
        if not lines:
            return self.env['account.move']
        vals = lease._base_invoice_vals(move_type)
        vals['ref'] = _("Final settlement %s", lease.name)
        vals['invoice_line_ids'] = [Command.create(line) for line in lines]
        return self.env['account.move'].with_company(lease.company_id).create(vals)

    def action_terminate(self):
        self.ensure_one()
        lease = self.lease_id
        if lease.settlement_move_id:
            raise UserError(_("A settlement already exists for this contract."))
        if self.termination_date < lease.date_start and lease.state == 'active':
            raise UserError(_("The termination date is before the contract start."))
        settlement = self._create_settlement()
        if self.cancel_future:
            future = lease.installment_ids.filtered(
                lambda i: i.period_start > self.termination_date and
                (not i.invoice_id or i.invoice_id.state in ('draft', 'cancel')))
            future.invoice_id.filtered(lambda m: m.state == 'draft').button_cancel()
            future.write({'cancelled': True})
            if self.return_cheques:
                future.cheque_ids.filtered(lambda c: c.state == 'received').write({'state': 'returned'})
        vals = {'settlement_move_id': settlement.id}
        if lease.state != 'expired':
            vals.update({'state': 'terminated', 'termination_date': self.termination_date,
                         'termination_reason': self.reason, 'termination_note': self.note})
        lease.write(vals)
        body = _("Contract settled on %(date)s. Net settlement: %(net)s.", date=self.termination_date,
                 net=lease.currency_id.format(self.net_amount))
        lease.message_post(body=body)
        lease.property_id._update_occupancy_state()
        if settlement:
            return lease._action_open_move(settlement)
        return True


class HseLeaseTerminateDeduction(models.TransientModel):
    _name = 'hse.lease.terminate.deduction'
    _description = 'Settlement Deduction'

    wizard_id = fields.Many2one('hse.lease.terminate.wizard', required=True, ondelete='cascade')
    name = fields.Char(required=True)
    amount = fields.Monetary(required=True)
    currency_id = fields.Many2one(related='wizard_id.currency_id')
