# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command, Domain

INSTALLMENT_STATES = [
    ('pending', 'Not Invoiced'),
    ('invoiced', 'Invoiced'),
    ('partial', 'Partially Paid'),
    ('paid', 'Paid'),
    ('cancel', 'Cancelled'),
]


class HseInstallmentMixin(models.AbstractModel):
    """Shared behaviour for scheduled amounts that become customer invoices
    (rent instalments, sale instalments)."""
    _name = 'hse.installment.mixin'
    _description = 'Real Estate Instalment Mixin'
    _order = 'due_date, sequence, id'

    sequence = fields.Integer(default=10)
    company_id = fields.Many2one('res.company')
    currency_id = fields.Many2one('res.currency')
    name = fields.Char(string='Description', required=True)
    due_date = fields.Date(required=True, index=True)
    amount = fields.Monetary(required=True)
    total_amount = fields.Monetary(compute='_compute_total_amount', store=True, string='Total')
    invoice_id = fields.Many2one('account.move', string='Invoice', copy=False, index='btree_not_null',
                                 readonly=True)
    invoice_state = fields.Selection(related='invoice_id.state', string='Invoice Status')
    payment_state = fields.Selection(related='invoice_id.payment_state', string='Payment Status')
    amount_residual = fields.Monetary(compute='_compute_amounts', store=True, string='Balance Due')
    amount_paid = fields.Monetary(compute='_compute_amounts', store=True, string='Paid')
    cancelled = fields.Boolean(copy=False)
    state = fields.Selection(INSTALLMENT_STATES, compute='_compute_state', store=True, index=True,
                             string='Status')
    is_overdue = fields.Boolean(compute='_compute_is_overdue', search='_search_is_overdue', string='Overdue')
    days_overdue = fields.Integer(compute='_compute_is_overdue')

    @api.depends('amount')
    def _compute_total_amount(self):
        for rec in self:
            rec.total_amount = rec.amount

    @api.depends('total_amount', 'invoice_id.amount_residual', 'invoice_id.amount_total', 'invoice_id.state')
    def _compute_amounts(self):
        for rec in self:
            inv = rec.invoice_id
            if inv and inv.state == 'posted':
                rec.amount_residual = inv.amount_residual
                rec.amount_paid = inv.amount_total - inv.amount_residual
            else:
                rec.amount_residual = 0.0 if rec.cancelled else rec.total_amount
                rec.amount_paid = 0.0

    @api.depends('cancelled', 'invoice_id', 'invoice_id.state', 'invoice_id.payment_state')
    def _compute_state(self):
        for rec in self:
            inv = rec.invoice_id
            if rec.cancelled and (not inv or inv.state == 'cancel'):
                rec.state = 'cancel'
            elif not inv or inv.state == 'cancel':
                rec.state = 'pending'
            elif inv.payment_state in ('paid', 'in_payment', 'reversed'):
                rec.state = 'paid'
            elif inv.payment_state == 'partial':
                rec.state = 'partial'
            else:
                rec.state = 'invoiced'

    @api.depends('due_date', 'state')
    def _compute_is_overdue(self):
        today = fields.Date.context_today(self)
        for rec in self:
            overdue = rec.due_date and rec.due_date < today and rec.state in ('pending', 'invoiced', 'partial')
            rec.is_overdue = bool(overdue)
            rec.days_overdue = (today - rec.due_date).days if overdue else 0

    def _search_is_overdue(self, operator, value):
        if operator != 'in':
            return NotImplemented
        today = fields.Date.context_today(self)
        domain = Domain([('due_date', '<', today), ('state', 'in', ('pending', 'invoiced', 'partial'))])
        return domain if True in value else ~domain

    # ------------------------------------------------------------------
    # Invoicing
    # ------------------------------------------------------------------
    def _get_invoice_partner(self):
        raise NotImplementedError()

    def _get_invoice_lines(self):
        """Return a list of dicts for account.move.line creation."""
        raise NotImplementedError()

    def _get_invoice_extra_vals(self):
        return {}

    def _prepare_invoice_vals(self):
        self.ensure_one()
        company = self.company_id
        partner = self._get_invoice_partner()
        today = fields.Date.context_today(self)
        vals = {
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'company_id': company.id,
            'currency_id': self.currency_id.id,
            # issued today (or back-dated to the due date when catching up), payable on the due date
            'invoice_date': min(today, self.due_date),
            'invoice_date_due': self.due_date,
            'invoice_line_ids': [Command.create(line) for line in self._get_invoice_lines()],
        }
        if company.re_invoice_journal_id:
            vals['journal_id'] = company.re_invoice_journal_id.id
        vals.update(self._get_invoice_extra_vals())
        return vals

    def action_create_invoice(self):
        moves = self.env['account.move']
        for rec in self:
            if rec.invoice_id and rec.invoice_id.state != 'cancel':
                continue
            if rec.cancelled:
                raise UserError(_("Cancelled instalments cannot be invoiced."))
            move = self.env['account.move'].with_company(rec.company_id).create(rec._prepare_invoice_vals())
            rec.invoice_id = move
            if rec.company_id.re_auto_post_invoice:
                move.action_post()
            moves |= move
        return moves

    def action_create_invoice_button(self):
        moves = self.action_create_invoice()
        if len(moves) == 1:
            return self.action_view_invoice()
        return True

    def action_view_invoice(self):
        self.ensure_one()
        if not self.invoice_id:
            return False
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': self.invoice_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

    def action_register_payment(self):
        invoices = self.invoice_id.filtered(lambda m: m.state == 'posted' and m.payment_state not in ('paid', 'in_payment'))
        if not invoices:
            raise UserError(_("There is no posted, unpaid invoice to register a payment for."))
        return invoices.action_register_payment()
