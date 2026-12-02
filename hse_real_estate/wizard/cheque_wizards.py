# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class HseLeaseChequeWizard(models.TransientModel):
    _name = 'hse.lease.cheque.wizard'
    _description = 'Register Post-Dated Cheques'

    lease_id = fields.Many2one('hse.lease', required=True, readonly=True)
    currency_id = fields.Many2one(related='lease_id.currency_id')
    partner_id = fields.Many2one('res.partner', string='Received From', compute='_compute_partner', store=True,
                                 readonly=False, required=True, precompute=True)
    bank_id = fields.Many2one('res.bank', string='Drawee Bank')
    first_number = fields.Char(string='First Cheque No.',
                               help="Cheque numbers are incremented from this number for empty lines.")
    journal_id = fields.Many2one('account.journal', string='Deposit Journal', domain="[('type', '=', 'bank')]",
                                 default=lambda self: self.env.company.re_cheque_journal_id)
    received_date = fields.Date(default=fields.Date.context_today)
    line_ids = fields.One2many('hse.lease.cheque.wizard.line', 'wizard_id', compute='_compute_lines', store=True,
                               readonly=False, precompute=True)

    @api.depends('lease_id')
    def _compute_partner(self):
        for wiz in self:
            wiz.partner_id = wiz.lease_id.tenant_id

    @api.depends('lease_id')
    def _compute_lines(self):
        for wiz in self:
            insts = wiz.lease_id.installment_ids.filtered(
                lambda i: i.state not in ('paid', 'cancel') and not i.cheque_ids.filtered(
                    lambda c: c.state not in ('bounced', 'replaced', 'returned', 'cancel')))
            wiz.line_ids = [Command.clear()] + [Command.create({
                'installment_id': inst.id, 'cheque_date': inst.due_date, 'amount': inst._amount_with_tax(),
            }) for inst in insts]

    def action_fill_numbers(self):
        self.ensure_one()
        self._fill_numbers()
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new'}

    def _fill_numbers(self):
        if not self.first_number:
            return
        match = re.match(r'^(.*?)(\d+)$', self.first_number.strip())
        if not match:
            raise UserError(_("The first cheque number must end with digits."))
        prefix, digits = match.groups()
        number = int(digits)
        for line in self.line_ids:
            if not line.cheque_number:
                line.cheque_number = f"{prefix}{str(number).zfill(len(digits))}"
            number += 1

    def action_register(self):
        self.ensure_one()
        self._fill_numbers()
        if not self.line_ids:
            raise UserError(_("There is no instalment left to cover with a cheque."))
        missing = self.line_ids.filtered(lambda l: not l.cheque_number)
        if missing:
            raise UserError(_("Fill in all cheque numbers (or a first cheque number)."))
        vals_list = [{
            'name': line.cheque_number,
            'partner_id': self.partner_id.id,
            'bank_id': (line.bank_id or self.bank_id).id,
            'amount': line.amount,
            'cheque_date': line.cheque_date,
            'received_date': self.received_date,
            'journal_id': self.journal_id.id,
            'lease_id': self.lease_id.id,
            'installment_id': line.installment_id.id,
            'company_id': self.lease_id.company_id.id,
        } for line in self.line_ids]
        cheques = self.env['hse.cheque'].create(vals_list)
        self.lease_id.message_post(body=_("%(count)s cheques registered (%(total)s).", count=len(cheques),
                                          total=self.currency_id.format(sum(cheques.mapped('amount')))))
        return self.lease_id.action_view_cheques()


class HseLeaseChequeWizardLine(models.TransientModel):
    _name = 'hse.lease.cheque.wizard.line'
    _description = 'Register Cheques Line'

    wizard_id = fields.Many2one('hse.lease.cheque.wizard', required=True, ondelete='cascade')
    installment_id = fields.Many2one('hse.lease.installment', required=True)
    cheque_number = fields.Char()
    bank_id = fields.Many2one('res.bank')
    cheque_date = fields.Date(required=True)
    amount = fields.Monetary(required=True)
    currency_id = fields.Many2one(related='wizard_id.currency_id')


class HseChequeBounceWizard(models.TransientModel):
    _name = 'hse.cheque.bounce.wizard'
    _description = 'Cheque Bounced'

    cheque_id = fields.Many2one('hse.cheque', required=True, readonly=True)
    currency_id = fields.Many2one(related='cheque_id.currency_id')
    bounce_date = fields.Date(required=True, default=fields.Date.context_today)
    reason = fields.Selection([
        ('funds', 'Insufficient Funds'), ('signature', 'Signature Mismatch'), ('stopped', 'Payment Stopped'),
        ('account', 'Account Closed'), ('date', 'Post-dated / Stale'), ('other', 'Other')],
        required=True, default='funds')
    reason_note = fields.Char()
    charge_fee = fields.Boolean(string='Charge Bounce Fee', default=True)
    fee_amount = fields.Monetary(default=lambda self: self.env.company.re_bounce_fee_amount)

    def action_confirm(self):
        self.ensure_one()
        label = dict(self._fields['reason'].selection)[self.reason]
        reason = f"{label}: {self.reason_note}" if self.reason_note else label
        self.cheque_id._do_bounce(self.bounce_date, reason, self.fee_amount if self.charge_fee else 0.0)
        return True
