# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .cheque import CHEQUE_STATES
from .lease import months_between


class HseLeaseCharge(models.Model):
    _name = 'hse.lease.charge'
    _description = 'Tenancy Contract Charge'
    _order = 'sequence, id'

    lease_id = fields.Many2one('hse.lease', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    product_id = fields.Many2one('product.product', string='Product', required=True,
                                 domain=[('sale_ok', '=', True)])
    name = fields.Char(string='Description', required=True, compute='_compute_name', store=True, readonly=False,
                       precompute=True)
    frequency = fields.Selection([
        ('one_time', 'One-Time (move-in)'),
        ('monthly', 'Monthly (billed with rent)'),
        ('annual', 'Annual (billed with rent, prorated)'),
    ], default='one_time', required=True)
    amount = fields.Monetary(required=True)
    currency_id = fields.Many2one(related='lease_id.currency_id')
    invoiced = fields.Boolean(copy=False, readonly=True)

    @api.depends('product_id')
    def _compute_name(self):
        for charge in self:
            if charge.product_id and not charge.name:
                charge.name = charge.product_id.display_name

    def _monthly_amount(self):
        self.ensure_one()
        if self.frequency == 'monthly':
            return self.amount
        if self.frequency == 'annual':
            return self.amount / 12.0
        return 0.0


class HseLeaseInstallment(models.Model):
    _name = 'hse.lease.installment'
    _description = 'Rent Instalment'
    _inherit = ['hse.installment.mixin', 'mail.thread']
    _order = 'lease_id, due_date, sequence, id'
    _check_company_auto = True

    lease_id = fields.Many2one('hse.lease', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='lease_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(related='lease_id.currency_id')
    tenant_id = fields.Many2one(related='lease_id.tenant_id', store=True, string='Tenant', index=True)
    property_id = fields.Many2one(related='lease_id.property_id', store=True, string='Property', index=True)
    project_id = fields.Many2one(related='lease_id.project_id', store=True, string='Building / Project')
    lease_state = fields.Selection(related='lease_id.state', string='Contract Status')
    payment_method = fields.Selection(related='lease_id.payment_method')
    period_start = fields.Date(required=True)
    period_end = fields.Date(required=True)
    charges_amount = fields.Monetary(compute='_compute_charges_amount', store=True, string='Charges')
    cheque_ids = fields.One2many('hse.cheque', 'installment_id', string='Cheques')
    cheque_id = fields.Many2one('hse.cheque', compute='_compute_cheque', string='Cheque')
    cheque_state = fields.Selection(CHEQUE_STATES, compute='_compute_cheque', string='Cheque Status')
    late_fee_move_id = fields.Many2one('account.move', string='Late Fee Invoice', copy=False, readonly=True)
    last_reminder_date = fields.Date(copy=False, readonly=True)
    reminder_count = fields.Integer(copy=False, readonly=True)

    @api.depends('period_start', 'period_end', 'amount', 'lease_id.charge_ids.amount',
                 'lease_id.charge_ids.frequency', 'invoice_id.amount_untaxed', 'invoice_id.state')
    def _compute_charges_amount(self):
        for inst in self:
            if inst.invoice_id and inst.invoice_id.state != 'cancel':
                # once invoiced, the invoice is the reference (charges may have changed since)
                inst.charges_amount = inst.invoice_id.amount_untaxed - inst.amount
                continue
            months = months_between(inst.period_start, inst.period_end)
            total = sum(c._monthly_amount() * months for c in inst.lease_id.charge_ids)
            inst.charges_amount = inst.currency_id.round(total) if inst.currency_id else total

    @api.depends('amount', 'charges_amount')
    def _compute_total_amount(self):
        for inst in self:
            inst.total_amount = inst.amount + inst.charges_amount

    @api.depends('cheque_ids.state')
    def _compute_cheque(self):
        for inst in self:
            valid = inst.cheque_ids.filtered(lambda c: c.state not in ('bounced', 'replaced', 'cancel', 'returned'))
            inst.cheque_id = valid[:1] or inst.cheque_ids.sorted('id', reverse=True)[:1]
            inst.cheque_state = inst.cheque_id.state

    # ------------------------------------------------------------------
    # Invoice preparation
    # ------------------------------------------------------------------
    def _get_invoice_partner(self):
        return self.lease_id.tenant_id

    def _get_invoice_lines(self):
        self.ensure_one()
        lease = self.lease_id
        prop = lease.property_id
        period = _("%(start)s to %(end)s", start=self.period_start, end=self.period_end)
        lines = [lease._line_vals(prop._get_rent_product(),
                                  _("Rent %(prop)s - %(period)s", prop=prop.display_name, period=period),
                                  self.amount)]
        months = months_between(self.period_start, self.period_end)
        for charge in lease.charge_ids.filtered(lambda c: c.frequency != 'one_time'):
            amount = self.currency_id.round(charge._monthly_amount() * months)
            if not self.currency_id.is_zero(amount):
                lines.append(lease._line_vals(charge.product_id, f"{charge.name} - {period}", amount))
        return lines

    def _amount_with_tax(self, remaining=True):
        """Amount the tenant pays for this instalment, taxes included (estimated until invoiced).
        Used as the default cheque amount, so that VAT on commercial rent is collected."""
        self.ensure_one()
        if self.invoice_id and self.invoice_id.state != 'cancel':
            if self.invoice_id.state == 'posted' and remaining:
                return self.amount_residual
            return self.invoice_id.amount_total
        partner = self.lease_id.tenant_id
        company = self.company_id
        fpos = self.env['account.fiscal.position'].with_company(company)._get_fiscal_position(partner)
        total = 0.0
        for line in self._get_invoice_lines():
            product = self.env['product.product'].browse(line['product_id'])
            taxes = product.taxes_id.filtered(lambda t: t.company_id in company.parent_ids)
            taxes = fpos.map_tax(taxes) if fpos else taxes
            if taxes:
                total += taxes.compute_all(line['price_unit'], self.currency_id, line['quantity'], product,
                                           partner)['total_included']
            else:
                total += line['price_unit'] * line['quantity']
        return self.currency_id.round(total)

    def _get_invoice_extra_vals(self):
        return {
            'invoice_origin': self.lease_id.name,
            'ref': f"{self.lease_id.name} - {self.name}",
            're_lease_id': self.lease_id.id,
            're_property_id': self.lease_id.property_id.id,
        }

    def action_create_invoice(self):
        for inst in self:
            if inst.lease_id.state not in ('confirmed', 'active', 'expired', 'terminated', 'renewed'):
                raise UserError(_("Confirm contract %s before invoicing its rent.", inst.lease_id.name))
        return super().action_create_invoice()

    def write(self, vals):
        if any(f in vals for f in ('amount', 'due_date', 'period_start', 'period_end')):
            if self.filtered(lambda i: i.invoice_id and i.invoice_id.state != 'cancel'):
                raise UserError(_("Invoiced instalments cannot be modified."))
        return super().write(vals)

    # ------------------------------------------------------------------
    # Scheduled actions
    # ------------------------------------------------------------------
    @api.model
    def _cron_overdue_followup(self):
        """Send rent reminders every 7 days and apply late fees after the grace period."""
        today = fields.Date.context_today(self)
        template = self.env.ref('hse_real_estate.mail_template_rent_overdue', raise_if_not_found=False)
        overdue = self.search([('is_overdue', '=', True), ('lease_id.state', 'in', ('active', 'expired', 'terminated'))])
        for inst in overdue:
            company = inst.company_id
            if company.re_overdue_reminder and template and inst.invoice_id.state == 'posted' and \
                    (not inst.last_reminder_date or (today - inst.last_reminder_date).days >= 7):
                inst.message_post_with_source(template, subtype_xmlid='mail.mt_comment')
                inst.write({'last_reminder_date': today, 'reminder_count': inst.reminder_count + 1})
            if company.re_late_fee_type != 'none' and not inst.late_fee_move_id and \
                    inst.days_overdue > company.re_late_fee_grace_days:
                inst._create_late_fee()
        return True

    def _create_late_fee(self):
        for inst in self:
            company = inst.company_id
            product = company.re_late_fee_product_id
            if not product:
                continue
            base = inst.amount_residual
            fee = company.re_late_fee_amount if company.re_late_fee_type == 'fixed' \
                else inst.currency_id.round(base * company.re_late_fee_amount / 100)
            if inst.currency_id.is_zero(fee):
                continue
            lease = inst.lease_id
            vals = lease._base_invoice_vals()
            vals.update({
                'ref': _("Late fee %(lease)s - %(inst)s", lease=lease.name, inst=inst.name),
                'invoice_line_ids': [Command.create(lease._line_vals(
                    product, _("Late payment fee - %(inst)s due %(date)s", inst=inst.name, date=inst.due_date), fee))],
            })
            move = self.env['account.move'].with_company(company).create(vals)
            if company.re_auto_post_invoice:
                move.action_post()
            inst.late_fee_move_id = move
        return True
