# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import UserError

CHEQUE_STATES = [
    ('received', 'In Hand'),
    ('deposited', 'Deposited'),
    ('cleared', 'Cleared'),
    ('bounced', 'Bounced'),
    ('replaced', 'Replaced'),
    ('returned', 'Returned to Drawer'),
    ('cancel', 'Cancelled'),
]


class HseCheque(models.Model):
    _name = 'hse.cheque'
    _description = 'Post-Dated Cheque'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'cheque_date asc, id'
    _check_company_auto = True
    _rec_names_search = ['name', 'partner_id', 'lease_id']

    name = fields.Char(string='Cheque No.', required=True, tracking=True, index='trigram')
    state = fields.Selection(CHEQUE_STATES, default='received', required=True, tracking=True, index=True,
                             group_expand=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    partner_id = fields.Many2one('res.partner', string='Received From', required=True, tracking=True, index=True)
    drawer_name = fields.Char(string='Drawer / Account Holder',
                              help="Name printed on the cheque when different from the contact.")
    bank_id = fields.Many2one('res.bank', string='Drawee Bank', tracking=True)
    amount = fields.Monetary(required=True, tracking=True)
    cheque_date = fields.Date(string='Cheque Date', required=True, tracking=True, index=True)
    received_date = fields.Date(default=fields.Date.context_today)
    deposit_date = fields.Date(tracking=True, copy=False)
    clear_date = fields.Date(tracking=True, copy=False)
    bounce_date = fields.Date(tracking=True, copy=False)
    bounce_reason = fields.Char(tracking=True, copy=False)
    bounce_fee_move_id = fields.Many2one('account.move', string='Bounce Fee Invoice', copy=False, readonly=True)
    journal_id = fields.Many2one('account.journal', string='Deposit Journal', check_company=True,
                                 domain="[('type', '=', 'bank')]",
                                 default=lambda self: self.env.company.re_cheque_journal_id)
    payment_id = fields.Many2one('account.payment', string='Payment', copy=False, readonly=True)

    lease_id = fields.Many2one('hse.lease', string='Tenancy Contract', check_company=True, index=True)
    installment_id = fields.Many2one('hse.lease.installment', string='Rent Instalment', index=True,
                                     domain="[('lease_id', '=', lease_id)]")
    sale_installment_id = fields.Many2one('hse.property.sale.installment', string='Sale Instalment', index=True)
    property_id = fields.Many2one('hse.property', compute='_compute_property', store=True, string='Property')
    invoice_id = fields.Many2one('account.move', compute='_compute_invoice', string='Invoice')
    replaced_cheque_id = fields.Many2one('hse.cheque', string='Replaces Cheque', copy=False, readonly=True)
    replacement_cheque_id = fields.Many2one('hse.cheque', string='Replaced By', copy=False, readonly=True)
    note = fields.Text()
    is_due = fields.Boolean(compute='_compute_is_due', search='_search_is_due', string='Due for Deposit')

    _amount_positive = models.Constraint('CHECK(amount > 0)', 'The cheque amount must be positive.')

    @api.depends('lease_id.property_id', 'sale_installment_id.sale_id.property_id')
    def _compute_property(self):
        for chq in self:
            chq.property_id = chq.lease_id.property_id or chq.sale_installment_id.sale_id.property_id

    @api.depends('installment_id.invoice_id', 'sale_installment_id.invoice_id')
    def _compute_invoice(self):
        for chq in self:
            chq.invoice_id = chq.installment_id.invoice_id or chq.sale_installment_id.invoice_id

    @api.depends('state', 'cheque_date')
    def _compute_is_due(self):
        today = fields.Date.context_today(self)
        for chq in self:
            chq.is_due = chq.state == 'received' and chq.cheque_date <= today

    def _search_is_due(self, operator, value):
        if operator != 'in':
            return NotImplemented
        domain = [('state', '=', 'received'), ('cheque_date', '<=', fields.Date.context_today(self))]
        return domain if True in value else ['!', '&'] + domain

    @api.depends('name', 'bank_id', 'amount')
    def _compute_display_name(self):
        for chq in self:
            bank = f" - {chq.bank_id.name}" if chq.bank_id else ''
            chq.display_name = f"{chq.name}{bank}"

    @api.onchange('installment_id')
    def _onchange_installment(self):
        if self.installment_id:
            self.amount = self.installment_id._amount_with_tax()
            self.cheque_date = self.installment_id.due_date
            self.lease_id = self.installment_id.lease_id
            self.partner_id = self.installment_id.tenant_id

    @api.onchange('lease_id')
    def _onchange_lease(self):
        if self.lease_id and not self.partner_id:
            self.partner_id = self.lease_id.tenant_id

    @api.model_create_multi
    def create(self, vals_list):
        cheques = super().create(vals_list)
        for chq in cheques.filtered('replaced_cheque_id'):
            chq.replaced_cheque_id.write({'state': 'replaced', 'replacement_cheque_id': chq.id})
        return cheques

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_deposit(self):
        for chq in self:
            if chq.state != 'received':
                raise UserError(_("Only cheques in hand can be deposited."))
            if not chq.journal_id:
                raise UserError(_("Select the bank journal the cheque is deposited to."))
        self.write({'state': 'deposited', 'deposit_date': fields.Date.context_today(self)})
        return True

    def action_clear(self):
        for chq in self:
            if chq.state not in ('received', 'deposited'):
                raise UserError(_("Only deposited cheques can be marked as cleared."))
            if not chq.journal_id:
                raise UserError(_("Select the bank journal the cheque is deposited to."))
            chq._register_payment()
            chq.write({'state': 'cleared', 'clear_date': fields.Date.context_today(self),
                       'deposit_date': chq.deposit_date or fields.Date.context_today(self)})
        return True

    def _get_or_create_invoice(self):
        self.ensure_one()
        inst = self.installment_id or self.sale_installment_id
        if not inst:
            return self.env['account.move']
        if not inst.invoice_id or inst.invoice_id.state == 'cancel':
            inst.action_create_invoice()
        invoice = inst.invoice_id
        if invoice.state == 'draft':
            invoice.action_post()
        return invoice

    def _register_payment(self):
        self.ensure_one()
        invoice = self._get_or_create_invoice()
        date = fields.Date.context_today(self)
        memo = _("Cheque %(no)s%(bank)s", no=self.name, bank=f" ({self.bank_id.name})" if self.bank_id else '')
        if invoice and invoice.payment_state not in ('paid', 'in_payment'):
            amount = min(self.amount, invoice.amount_residual)
            wizard = self.env['account.payment.register'].with_context(
                active_model='account.move', active_ids=invoice.ids).create({
                    'payment_date': date,
                    'journal_id': self.journal_id.id,
                    'amount': amount,
                    'communication': memo,
                })
            payments = wizard._create_payments()
            self.payment_id = payments[:1]
        elif not invoice:
            payment = self.env['account.payment'].create({
                'payment_type': 'inbound',
                'partner_type': 'customer',
                'partner_id': self.partner_id.commercial_partner_id.id,
                'amount': self.amount,
                'date': date,
                'journal_id': self.journal_id.id,
                'memo': memo,
            })
            payment.action_post()
            self.payment_id = payment

    def action_open_bounce_wizard(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Cheque Bounced'),
            'res_model': 'hse.cheque.bounce.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_cheque_id': self.id},
        }

    def _do_bounce(self, date, reason, fee=0.0):
        self.ensure_one()
        if self.state not in ('received', 'deposited', 'cleared'):
            raise UserError(_("This cheque cannot be marked as bounced."))
        if self.payment_id and self.payment_id.state != 'canceled':
            self.payment_id.action_draft()
            self.payment_id.action_cancel()
        self.write({'state': 'bounced', 'bounce_date': date, 'bounce_reason': reason})
        if fee and self.company_id.re_bounce_fee_product_id:
            lease = self.lease_id
            if lease:
                vals = lease._base_invoice_vals(partner=self.partner_id)
                vals['ref'] = _("Bounced cheque %s", self.name)
                vals['invoice_line_ids'] = [(0, 0, lease._line_vals(
                    self.company_id.re_bounce_fee_product_id,
                    _("Returned cheque fee - cheque %(no)s dated %(date)s", no=self.name, date=self.cheque_date),
                    fee))]
                self.bounce_fee_move_id = self.env['account.move'].with_company(self.company_id).create(vals)
        template = self.env.ref('hse_real_estate.mail_template_cheque_bounced', raise_if_not_found=False)
        if template and self.partner_id.email:
            self.message_post_with_source(template, subtype_xmlid='mail.mt_comment')
        todo = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        self.activity_schedule(
            activity_type_id=todo.id if todo else False,
            summary=_("Collect replacement for bounced cheque %s", self.name),
            user_id=(self.lease_id.user_id or self.env.user).id,
        )

    def action_replace(self):
        self.ensure_one()
        if self.state != 'bounced':
            raise UserError(_("Only bounced cheques can be replaced."))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Replacement Cheque'),
            'res_model': 'hse.cheque',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_replaced_cheque_id': self.id,
                'default_partner_id': self.partner_id.id,
                'default_lease_id': self.lease_id.id,
                'default_installment_id': self.installment_id.id,
                'default_sale_installment_id': self.sale_installment_id.id,
                'default_amount': self.amount,
                'default_cheque_date': fields.Date.context_today(self),
                'default_journal_id': self.journal_id.id,
            },
        }

    def action_return(self):
        for chq in self:
            if chq.state not in ('received', 'bounced'):
                raise UserError(_("Only cheques in hand or bounced cheques can be returned."))
        self.write({'state': 'returned'})
        return True

    def action_cancel(self):
        for chq in self:
            if chq.state == 'cleared':
                raise UserError(_("A cleared cheque cannot be cancelled. Mark it as bounced instead."))
        self.write({'state': 'cancel'})
        return True

    def action_reset(self):
        for chq in self:
            if chq.state not in ('cancel', 'returned'):
                raise UserError(_("Only cancelled or returned cheques can be reset."))
        self.write({'state': 'received'})
        return True

    @api.model
    def _cron_cheque_reminders(self):
        """Remind the responsible to deposit cheques reaching their date."""
        today = fields.Date.context_today(self)
        todo = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        for chq in self.search([('state', '=', 'received'), ('cheque_date', '=', today)]):
            chq.activity_schedule(
                activity_type_id=todo.id if todo else False,
                summary=_("Deposit cheque %s today", chq.name),
                user_id=(chq.lease_id.user_id or chq.sale_installment_id.sale_id.user_id or self.env.user).id,
            )
        return True
