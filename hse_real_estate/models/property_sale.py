# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command

SALE_STATES = [
    ('draft', 'Draft'),
    ('booked', 'Booked'),
    ('confirmed', 'Contract Signed'),
    ('done', 'Completed'),
    ('cancel', 'Cancelled'),
]


class HsePropertySale(models.Model):
    _name = 'hse.property.sale'
    _description = 'Property Sale Contract'
    _inherit = ['portal.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'booking_date desc, id desc'
    _check_company_auto = True
    _rec_names_search = ['name', 'buyer_id', 'property_id']

    name = fields.Char(string='Sale No.', required=True, copy=False, readonly=True, index='trigram',
                       default=lambda self: _('New'))
    state = fields.Selection(SALE_STATES, default='draft', required=True, tracking=True, index=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    user_id = fields.Many2one('res.users', string='Sales Agent', default=lambda self: self.env.user,
                              domain=[('share', '=', False)], tracking=True)

    property_id = fields.Many2one('hse.property', required=True, tracking=True, check_company=True, index=True,
                                  domain="[('purpose', 'in', ('sale', 'both')), ('state', 'not in', ('sold',))]")
    project_id = fields.Many2one(related='property_id.project_id', store=True)
    seller_id = fields.Many2one('res.partner', string='Seller', compute='_compute_seller', store=True,
                                readonly=False, precompute=True)
    buyer_id = fields.Many2one('res.partner', string='Buyer', required=True, tracking=True, index=True)
    co_buyer_ids = fields.Many2many('res.partner', string='Co-Buyers')

    booking_date = fields.Date(default=fields.Date.context_today, required=True, tracking=True)
    contract_date = fields.Date(string='SPA Signature Date', tracking=True, copy=False)
    handover_date = fields.Date(string='Handover Date', tracking=True, copy=False)
    title_deed_number = fields.Char(string='New Title Deed No.', copy=False)
    oqood_number = fields.Char(string='Off-Plan Registration No.', copy=False,
                               help="Interim registration number for off-plan sales (e.g. Oqood).")

    list_price = fields.Monetary(related='property_id.sale_price', string='List Price')
    sale_price = fields.Monetary(required=True, tracking=True, compute='_compute_sale_price', store=True,
                                 readonly=False, precompute=True)
    discount_amount = fields.Monetary(string='Discount')
    net_price = fields.Monetary(compute='_compute_net_price', store=True, string='Net Price', aggregator='sum')

    payment_plan_id = fields.Many2one('hse.payment.plan', string='Payment Plan', check_company=True,
                                      compute='_compute_payment_plan', store=True, readonly=False, precompute=True)
    installment_ids = fields.One2many('hse.property.sale.installment', 'sale_id', string='Payment Schedule',
                                      copy=False)

    transfer_fee_percent = fields.Float(string='Transfer Fee (%)',
                                        default=lambda self: self.env.company.re_transfer_fee_percent)
    transfer_fee_amount = fields.Monetary(compute='_compute_transfer_fee', store=True, readonly=False,
                                          string='Transfer Fee')
    transfer_fee_paid_by = fields.Selection([('buyer', 'Buyer'), ('seller', 'Seller'), ('split', '50/50')],
                                            default='buyer')
    transfer_fee_move_id = fields.Many2one('account.move', string='Transfer Fee Invoice', copy=False, readonly=True)

    broker_id = fields.Many2one('res.partner', string='Broker / Agent')
    commission_type = fields.Selection([('percent', 'Percentage of Net Price'), ('fixed', 'Fixed Amount')],
                                       default='percent')
    commission_value = fields.Float(compute='_compute_commission_value', store=True, readonly=False)
    commission_amount = fields.Monetary(compute='_compute_commission_amount', store=True)
    commission_bill_id = fields.Many2one('account.move', string='Commission Bill', copy=False, readonly=True)

    terms = fields.Html(string='Terms & Conditions', default=lambda self: self.env.company.re_sale_terms)
    note = fields.Text(string='Internal Notes')
    cancel_reason = fields.Text(copy=False, readonly=True)

    invoice_ids = fields.One2many('account.move', 're_sale_id', string='Invoices')
    invoice_count = fields.Integer(compute='_compute_financials')
    amount_invoiced = fields.Monetary(compute='_compute_financials')
    amount_paid = fields.Monetary(compute='_compute_financials')
    amount_due = fields.Monetary(compute='_compute_financials', string='Balance')
    paid_percent = fields.Float(compute='_compute_financials', string='Paid (%)')

    _name_company_uniq = models.Constraint('UNIQUE(name, company_id)', 'The sale number must be unique.')

    @api.depends('property_id')
    def _compute_seller(self):
        for sale in self:
            sale.seller_id = sale.property_id.owner_id

    @api.depends('property_id')
    def _compute_sale_price(self):
        for sale in self:
            if sale.property_id and not sale.sale_price:
                sale.sale_price = sale.property_id.sale_price

    @api.depends('property_id')
    def _compute_payment_plan(self):
        for sale in self:
            if sale.property_id.payment_plan_id and not sale.payment_plan_id:
                sale.payment_plan_id = sale.property_id.payment_plan_id

    @api.depends('sale_price', 'discount_amount')
    def _compute_net_price(self):
        for sale in self:
            sale.net_price = sale.sale_price - sale.discount_amount

    @api.depends('net_price', 'transfer_fee_percent')
    def _compute_transfer_fee(self):
        for sale in self:
            sale.transfer_fee_amount = sale.currency_id.round(sale.net_price * sale.transfer_fee_percent / 100)

    @api.depends('broker_id')
    def _compute_commission_value(self):
        for sale in self:
            if sale.broker_id and not sale.commission_value:
                sale.commission_value = sale.broker_id.re_commission_percent

    @api.depends('commission_type', 'commission_value', 'net_price', 'broker_id')
    def _compute_commission_amount(self):
        for sale in self:
            if not sale.broker_id:
                sale.commission_amount = 0.0
            elif sale.commission_type == 'percent':
                sale.commission_amount = sale.currency_id.round(sale.net_price * sale.commission_value / 100)
            else:
                sale.commission_amount = sale.commission_value

    def _compute_financials(self):
        for sale in self:
            invoices = sale.invoice_ids.filtered(lambda m: m.state == 'posted' and m.move_type == 'out_invoice')
            sale.invoice_count = len(sale.invoice_ids)
            sale.amount_invoiced = sum(invoices.mapped('amount_total'))
            sched = sale.installment_ids.filtered(lambda i: i.state != 'cancel')
            sale.amount_paid = sum(sched.mapped('amount_paid'))
            sale.amount_due = sum(sched.mapped('amount_residual'))
            sale.paid_percent = (sale.amount_paid / sale.net_price * 100) if sale.net_price else 0.0

    def _compute_access_url(self):
        super()._compute_access_url()
        for sale in self:
            sale.access_url = f'/my/purchases/{sale.id}'

    @api.constrains('sale_price', 'discount_amount')
    def _check_prices(self):
        for sale in self:
            if sale.sale_price <= 0 or sale.discount_amount < 0 or sale.discount_amount > sale.sale_price:
                raise ValidationError(_("Check the sale price and discount."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['name'] = self.env['ir.sequence'].with_company(company).next_by_code('hse.property.sale') or _('New')
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if self.filtered(lambda s: s.state not in ('draft', 'cancel')):
            raise UserError(_("Only draft or cancelled sales can be deleted."))

    # ------------------------------------------------------------------
    # Schedule
    # ------------------------------------------------------------------
    def _prepare_schedule(self):
        self.ensure_one()
        lines = []
        if not self.payment_plan_id:
            lines.append({'name': _("Full payment"), 'due_type': 'booking', 'percent': 100.0,
                          'due_date': self.booking_date, 'amount': self.net_price})
        else:
            for pline in self.payment_plan_id.line_ids:
                count = max(pline.repeat, 1)
                part_percent = pline.percent / count
                for idx in range(count):
                    if pline.due_type == 'booking':
                        due = self.booking_date
                    elif pline.due_type == 'months':
                        due = self.booking_date + relativedelta(months=pline.months + idx)
                    elif pline.due_type == 'handover':
                        base = self.handover_date or self.project_id.completion_date or self.booking_date
                        due = base + relativedelta(months=idx)
                    else:
                        due = self.project_id.completion_date or self.booking_date
                    label = pline.name if count == 1 else f"{pline.name} ({idx + 1}/{count})"
                    lines.append({'name': label, 'due_type': pline.due_type, 'percent': part_percent,
                                  'due_date': due,
                                  'amount': self.currency_id.round(self.net_price * part_percent / 100)})
        if lines:
            diff = self.net_price - sum(line['amount'] for line in lines)
            lines[-1]['amount'] = self.currency_id.round(lines[-1]['amount'] + diff)
        for seq, line in enumerate(lines, start=1):
            line['sequence'] = seq
        return lines

    def action_generate_schedule(self):
        for sale in self:
            if sale.installment_ids.filtered(lambda i: i.invoice_id and i.invoice_id.state != 'cancel'):
                raise UserError(_("The schedule of %s already has invoices.", sale.name))
            sale.installment_ids.unlink()
            sale.installment_ids = [Command.create(vals) for vals in sale._prepare_schedule()]
        return True

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_book(self):
        for sale in self:
            if sale.state != 'draft':
                continue
            other = self.search([('id', '!=', sale.id), ('property_id', '=', sale.property_id.id),
                                 ('state', 'in', ('booked', 'confirmed', 'done'))], limit=1)
            if other:
                raise UserError(_("%(prop)s is already reserved by sale %(sale)s.",
                                  prop=sale.property_id.display_name, sale=other.name))
            if not sale.installment_ids:
                sale.action_generate_schedule()
            first = sale.installment_ids.filtered(lambda i: i.due_type == 'booking')
            first.action_create_invoice()
            sale.state = 'booked'
            sale._portal_ensure_token()
        self.property_id._update_occupancy_state()
        return True

    def action_confirm(self):
        for sale in self:
            if sale.state == 'draft':
                sale.action_book()
            if sale.state != 'booked':
                continue
            sale.write({'state': 'confirmed', 'contract_date': sale.contract_date or fields.Date.context_today(self)})
        self.property_id._update_occupancy_state()
        return True

    def action_done(self):
        for sale in self:
            if sale.state != 'confirmed':
                raise UserError(_("Only signed contracts can be completed."))
            if sale.currency_id.compare_amounts(sale.amount_due, 0) > 0 and \
                    not self.env.context.get('force_complete'):
                raise UserError(_("%s still has an outstanding balance. Collect all instalments first.", sale.name))
            sale.write({'state': 'done', 'handover_date': sale.handover_date or fields.Date.context_today(self)})
            prop = sale.property_id
            prop_vals = {'owner_id': sale.buyer_id.id}
            if sale.title_deed_number:
                prop_vals['title_deed_number'] = sale.title_deed_number
            prop.write(prop_vals)
            active_leases = prop.lease_ids.filtered(lambda l: l.state in ('confirmed', 'active'))
            if active_leases:
                sale.message_post(body=_("Note: the property still has running tenancy contracts: %s",
                                         ', '.join(active_leases.mapped('name'))))
        self.property_id._update_occupancy_state()
        return True

    def action_cancel(self):
        for sale in self:
            if sale.state == 'done':
                raise UserError(_("Completed sales cannot be cancelled."))
            sale.invoice_ids.filtered(lambda m: m.state == 'draft').button_cancel()
            sale.installment_ids.filtered(lambda i: not i.invoice_id or i.invoice_id.state != 'posted') \
                .write({'cancelled': True})
        self.write({'state': 'cancel'})
        self.property_id._update_occupancy_state()
        return True

    def action_draft(self):
        self.filtered(lambda s: s.state == 'cancel').write({'state': 'draft'})
        return True

    def action_create_due_invoices(self):
        today = fields.Date.context_today(self)
        for sale in self:
            sale.installment_ids.filtered(lambda i: i.state == 'pending' and not i.cancelled
                                          and i.due_date <= today).action_create_invoice()
        return True

    def _base_invoice_vals(self, move_type='out_invoice', partner=None):
        self.ensure_one()
        vals = {
            'move_type': move_type,
            'partner_id': (partner or self.buyer_id).id,
            'company_id': self.company_id.id,
            'currency_id': self.currency_id.id,
            'invoice_date': fields.Date.context_today(self),
            'invoice_origin': self.name,
            're_sale_id': self.id,
            're_property_id': self.property_id.id,
        }
        if move_type == 'out_invoice' and self.company_id.re_invoice_journal_id:
            vals['journal_id'] = self.company_id.re_invoice_journal_id.id
        return vals

    def _line_vals(self, product, name, amount):
        vals = {'product_id': product.id if product else False, 'name': name, 'quantity': 1.0, 'price_unit': amount}
        distribution = self.property_id._get_analytic_distribution()
        if distribution:
            vals['analytic_distribution'] = distribution
        return vals

    def action_create_transfer_fee_invoice(self):
        for sale in self:
            if sale.transfer_fee_move_id or sale.currency_id.is_zero(sale.transfer_fee_amount):
                continue
            product = sale.company_id.re_transfer_fee_product_id
            if not product:
                raise UserError(_("Configure the Transfer Fee product in Real Estate settings."))
            amount = sale.transfer_fee_amount
            if sale.transfer_fee_paid_by == 'seller':
                partner = sale.seller_id
            else:
                partner = sale.buyer_id
                if sale.transfer_fee_paid_by == 'split':
                    amount = sale.currency_id.round(amount / 2)
            vals = sale._base_invoice_vals(partner=partner)
            vals['ref'] = _("Transfer fee %s", sale.name)
            vals['invoice_line_ids'] = [Command.create(sale._line_vals(
                product, _("Transfer fee %(pct)s%% - %(prop)s", pct=sale.transfer_fee_percent,
                           prop=sale.property_id.display_name), amount))]
            sale.transfer_fee_move_id = self.env['account.move'].with_company(sale.company_id).create(vals)
        return True

    def action_create_commission_bill(self):
        for sale in self:
            if sale.commission_bill_id:
                continue
            if not sale.broker_id or sale.currency_id.is_zero(sale.commission_amount):
                raise UserError(_("Set a broker and a commission first."))
            vals = sale._base_invoice_vals('in_invoice', sale.broker_id)
            vals['ref'] = _("Commission %s", sale.name)
            vals['invoice_line_ids'] = [Command.create(sale._line_vals(
                sale.company_id.re_commission_product_id,
                _("Sales commission - %(sale)s (%(prop)s)", sale=sale.name, prop=sale.property_id.display_name),
                sale.commission_amount))]
            sale.commission_bill_id = self.env['account.move'].with_company(sale.company_id).create(vals)
            sale.broker_id.filtered(lambda p: not p.re_is_broker).write({'re_is_broker': True})
        return True

    def _get_report_base_filename(self):
        self.ensure_one()
        return self.name

    def action_view_invoices(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_out_invoice_type')
        action['domain'] = [('re_sale_id', '=', self.id)]
        action['context'] = {'create': False}
        return action


class HsePropertySaleInstallment(models.Model):
    _name = 'hse.property.sale.installment'
    _description = 'Sale Instalment'
    _inherit = ['hse.installment.mixin']
    _order = 'sale_id, due_date, sequence, id'
    _check_company_auto = True

    sale_id = fields.Many2one('hse.property.sale', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='sale_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(related='sale_id.currency_id')
    buyer_id = fields.Many2one(related='sale_id.buyer_id', store=True, string='Buyer')
    property_id = fields.Many2one(related='sale_id.property_id', store=True, string='Property')
    percent = fields.Float(string='%')
    due_type = fields.Selection([
        ('booking', 'On Booking'), ('months', 'Scheduled'), ('handover', 'On Handover'),
        ('milestone', 'Construction Milestone')], default='months')
    cheque_ids = fields.One2many('hse.cheque', 'sale_installment_id', string='Cheques')

    def _get_invoice_partner(self):
        return self.sale_id.buyer_id

    def _get_invoice_lines(self):
        self.ensure_one()
        sale = self.sale_id
        product = sale.company_id.re_sale_product_id
        if not product:
            raise UserError(_("Configure the Property Sale product in Real Estate settings."))
        return [sale._line_vals(product, _("%(name)s - %(prop)s (%(pct)s%% of %(price)s)",
                                           name=self.name, prop=sale.property_id.display_name,
                                           pct=round(self.percent, 2), price=sale.net_price), self.amount)]

    def _get_invoice_extra_vals(self):
        return {
            'invoice_origin': self.sale_id.name,
            'ref': f"{self.sale_id.name} - {self.name}",
            're_sale_id': self.sale_id.id,
            're_property_id': self.sale_id.property_id.id,
        }

    def action_create_invoice(self):
        for inst in self:
            if inst.sale_id.state not in ('draft', 'booked', 'confirmed', 'done'):
                raise UserError(_("The sale %s is cancelled.", inst.sale_id.name))
        return super().action_create_invoice()

    @api.model
    def _cron_sale_invoicing(self):
        today = fields.Date.context_today(self)
        for company in self.env['res.company'].search([('re_auto_invoice', '=', True)]):
            horizon = fields.Date.add(today, days=company.re_invoice_days_before)
            todo = self.search([('company_id', '=', company.id), ('state', '=', 'pending'),
                                ('cancelled', '=', False), ('due_date', '<=', horizon),
                                ('sale_id.state', 'in', ('booked', 'confirmed'))])
            for inst in todo:
                try:
                    with self.env.cr.savepoint():
                        inst.action_create_invoice()
                except UserError as e:
                    inst.sale_id.message_post(body=_("Automatic invoicing failed: %s", e))
        return True
