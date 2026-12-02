# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class HseOwnerStatementWizard(models.TransientModel):
    _name = 'hse.owner.statement.wizard'
    _description = 'Owner Statement'

    owner_id = fields.Many2one('res.partner', string='Owner', required=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    date_from = fields.Date(required=True, default=lambda self: fields.Date.context_today(self).replace(day=1))
    date_to = fields.Date(required=True,
                          default=lambda self: fields.Date.context_today(self).replace(day=1)
                          + relativedelta(months=1, days=-1))
    property_ids = fields.Many2many('hse.property', string='Properties',
                                    domain="[('owner_id', '=', owner_id)]",
                                    help="Leave empty to include every property of the owner.")
    line_ids = fields.One2many('hse.owner.statement.line', 'wizard_id', string='Lines')
    total_invoiced = fields.Monetary(compute='_compute_totals')
    total_collected = fields.Monetary(compute='_compute_totals')
    total_expenses = fields.Monetary(compute='_compute_totals')
    total_fees = fields.Monetary(compute='_compute_totals')
    total_net = fields.Monetary(compute='_compute_totals')

    @api.depends('line_ids')
    def _compute_totals(self):
        for wiz in self:
            wiz.total_invoiced = sum(wiz.line_ids.mapped('rent_invoiced'))
            wiz.total_collected = sum(wiz.line_ids.mapped('rent_collected'))
            wiz.total_expenses = sum(wiz.line_ids.mapped('expenses'))
            wiz.total_fees = sum(wiz.line_ids.mapped('management_fee'))
            wiz.total_net = sum(wiz.line_ids.mapped('net_amount'))

    def _compute_lines(self):
        self.ensure_one()
        if self.date_to < self.date_from:
            raise UserError(_("The end date must be after the start date."))
        props = self.property_ids or self.env['hse.property'].search([
            ('owner_id', '=', self.owner_id.id), ('company_id', '=', self.company_id.id)])
        Move = self.env['account.move']
        commands = [Command.clear()]
        for prop in props:
            # rent instalment invoices only (deposits, fees and settlements are not owner income)
            rent_moves = self.env['hse.lease.installment'].search([
                ('property_id', '=', prop.id), ('invoice_id.state', '=', 'posted'),
                ('invoice_id.invoice_date', '>=', self.date_from), ('invoice_id.invoice_date', '<=', self.date_to),
            ]).invoice_id
            invoiced = sum(rent_moves.mapped('amount_untaxed'))
            # collected = untaxed share of what has been paid
            collected = 0.0
            for move in rent_moves:
                if move.amount_total:
                    collected += move.amount_untaxed * (move.amount_total - move.amount_residual) / move.amount_total
            expense_moves = Move.search([
                ('re_property_id', '=', prop.id), ('state', '=', 'posted'),
                ('re_maintenance_id.charge_to', '=', 'owner'), ('move_type', '=', 'out_invoice'),
                ('partner_id', '=', self.owner_id.id), ('invoice_date', '>=', self.date_from),
                ('invoice_date', '<=', self.date_to),
            ])
            expenses = sum(expense_moves.mapped('amount_total'))
            fee = self.currency_id.round(collected * prop.management_fee_percent / 100)
            if not (invoiced or collected or expenses):
                continue
            commands.append(Command.create({
                'property_id': prop.id,
                'tenant_id': prop.current_tenant_id.id,
                'rent_invoiced': invoiced,
                'rent_collected': self.currency_id.round(collected),
                'expenses': expenses,
                'management_fee_percent': prop.management_fee_percent,
                'management_fee': fee,
                'net_amount': self.currency_id.round(collected) - expenses - fee,
            }))
        self.line_ids = commands

    def action_compute(self):
        self._compute_lines()
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new', 'name': _('Owner Statement')}

    def action_print(self):
        self._compute_lines()
        return self.env.ref('hse_real_estate.action_report_owner_statement').report_action(self)


class HseOwnerStatementLine(models.TransientModel):
    _name = 'hse.owner.statement.line'
    _description = 'Owner Statement Line'

    wizard_id = fields.Many2one('hse.owner.statement.wizard', required=True, ondelete='cascade')
    currency_id = fields.Many2one(related='wizard_id.currency_id')
    property_id = fields.Many2one('hse.property', required=True)
    tenant_id = fields.Many2one('res.partner')
    rent_invoiced = fields.Monetary()
    rent_collected = fields.Monetary()
    expenses = fields.Monetary(string='Owner Expenses')
    management_fee_percent = fields.Float(string='Fee %')
    management_fee = fields.Monetary()
    net_amount = fields.Monetary(string='Net Payable')
