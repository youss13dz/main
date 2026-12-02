# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

MAINTENANCE_STATES = [
    ('new', 'New'),
    ('assigned', 'Assigned'),
    ('in_progress', 'In Progress'),
    ('done', 'Done'),
    ('cancel', 'Cancelled'),
]


class HseMaintenanceRequest(models.Model):
    _name = 'hse.maintenance.request'
    _description = 'Maintenance Request'
    _inherit = ['portal.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'priority desc, request_date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default=lambda self: _('New'),
                       index='trigram')
    title = fields.Char(string='Subject', required=True, tracking=True)
    state = fields.Selection(MAINTENANCE_STATES, default='new', required=True, tracking=True, index=True,
                             group_expand=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    property_id = fields.Many2one('hse.property', required=True, check_company=True, tracking=True, index=True)
    project_id = fields.Many2one(related='property_id.project_id', store=True, index=True)
    owner_id = fields.Many2one(related='property_id.owner_id', store=True, string='Owner')
    lease_id = fields.Many2one('hse.lease', string='Tenancy Contract', check_company=True,
                               compute='_compute_lease', store=True, readonly=False, precompute=True,
                               domain="[('property_id', '=', property_id)]")
    tenant_id = fields.Many2one('res.partner', string='Reported By', compute='_compute_tenant', store=True,
                                readonly=False, precompute=True, index=True)
    category_id = fields.Many2one('hse.maintenance.category', string='Category', tracking=True)
    priority = fields.Selection([('0', 'Low'), ('1', 'Normal'), ('2', 'High'), ('3', 'Urgent')], default='1',
                                tracking=True)
    source = fields.Selection([('backend', 'Back Office'), ('portal', 'Tenant Portal'), ('inspection', 'Inspection'),
                               ('preventive', 'Preventive')], default='backend', required=True)
    description = fields.Html()
    location_detail = fields.Char(string='Location in Unit', help="e.g. Master bedroom AC, kitchen sink")
    access_permission = fields.Boolean(string='Access Without Tenant', help="Tenant allows entry when absent.")
    preferred_date = fields.Datetime(string='Preferred Visit')

    request_date = fields.Datetime(default=fields.Datetime.now, required=True, readonly=True)
    deadline = fields.Datetime(string='SLA Deadline', compute='_compute_deadline', store=True, readonly=False)
    scheduled_date = fields.Datetime(tracking=True)
    done_date = fields.Datetime(readonly=True, copy=False)
    is_late = fields.Boolean(compute='_compute_is_late')
    user_id = fields.Many2one('res.users', string='Assigned To', tracking=True, domain=[('share', '=', False)],
                              compute='_compute_assignment', store=True, readonly=False)
    vendor_id = fields.Many2one('res.partner', string='Contractor', tracking=True,
                                compute='_compute_assignment', store=True, readonly=False)
    block_property = fields.Boolean(string='Unit Unavailable During Works')
    resolution = fields.Html(string='Resolution Notes')
    tenant_rating = fields.Selection([('1', 'Poor'), ('2', 'Fair'), ('3', 'Good'), ('4', 'Very Good'),
                                      ('5', 'Excellent')], copy=False)

    line_ids = fields.One2many('hse.maintenance.line', 'request_id', string='Costs', copy=True)
    total_cost = fields.Monetary(compute='_compute_totals', store=True)
    total_charge = fields.Monetary(compute='_compute_totals', store=True, string='Amount to Re-charge')
    charge_to = fields.Selection([('company', 'Company'), ('owner', 'Owner'), ('tenant', 'Tenant')],
                                 default='owner', required=True, tracking=True,
                                 help="Who bears the cost. Owner/Tenant charges are re-invoiced.")
    vendor_bill_id = fields.Many2one('account.move', string='Contractor Bill', copy=False, readonly=True)
    charge_invoice_id = fields.Many2one('account.move', string='Re-charge Invoice', copy=False, readonly=True)
    color = fields.Integer(compute='_compute_color')

    @api.depends('property_id')
    def _compute_lease(self):
        for req in self:
            if not req.lease_id or req.lease_id.property_id != req.property_id:
                req.lease_id = req.property_id.current_lease_id

    @api.depends('lease_id')
    def _compute_tenant(self):
        for req in self:
            if req.lease_id and not req.tenant_id:
                req.tenant_id = req.lease_id.tenant_id

    @api.depends('category_id', 'property_id')
    def _compute_assignment(self):
        for req in self:
            if req.category_id.user_id and not req.user_id:
                req.user_id = req.category_id.user_id
            elif not req.user_id:
                req.user_id = req.property_id.manager_id
            if req.category_id.vendor_id and not req.vendor_id:
                req.vendor_id = req.category_id.vendor_id

    @api.depends('category_id', 'priority', 'request_date')
    def _compute_deadline(self):
        for req in self:
            hours = req.category_id.sla_hours or 48
            if req.priority == '3':
                hours = min(hours, 4)
            elif req.priority == '2':
                hours = min(hours, 24)
            req.deadline = (req.request_date or fields.Datetime.now()) + timedelta(hours=hours)

    def _compute_is_late(self):
        now = fields.Datetime.now()
        for req in self:
            req.is_late = req.state not in ('done', 'cancel') and req.deadline and req.deadline < now

    @api.depends('line_ids.cost_subtotal', 'line_ids.charge_subtotal')
    def _compute_totals(self):
        for req in self:
            req.total_cost = sum(req.line_ids.mapped('cost_subtotal'))
            req.total_charge = sum(req.line_ids.mapped('charge_subtotal'))

    def _compute_color(self):
        colors = {'3': 1, '2': 2}
        for req in self:
            req.color = colors.get(req.priority, 0)

    def _compute_access_url(self):
        super()._compute_access_url()
        for req in self:
            req.access_url = f'/my/maintenance/{req.id}'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['name'] = self.env['ir.sequence'].with_company(company).next_by_code(
                    'hse.maintenance.request') or _('New')
        requests = super().create(vals_list)
        for req in requests:
            if req.tenant_id:
                req.message_subscribe(partner_ids=req.tenant_id.ids)
            req._portal_ensure_token()
        template = self.env.ref('hse_real_estate.mail_template_maintenance_received', raise_if_not_found=False)
        if template:
            for req in requests.filtered(lambda r: r.tenant_id.email):
                req.message_post_with_source(template, subtype_xmlid='mail.mt_comment')
        return requests

    def write(self, vals):
        res = super().write(vals)
        if 'state' in vals or 'block_property' in vals:
            self._sync_property_block()
        return res

    def _sync_property_block(self):
        for req in self:
            prop = req.property_id
            if req.block_property and req.state in ('assigned', 'in_progress') and prop.state == 'available':
                prop.state = 'unavailable'
            elif req.state in ('done', 'cancel') and prop.state == 'unavailable':
                others = prop.maintenance_ids.filtered(
                    lambda r: r != req and r.block_property and r.state in ('assigned', 'in_progress'))
                if not others:
                    prop.state = 'available'

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_assign(self):
        for req in self:
            if not req.user_id and not req.vendor_id:
                raise UserError(_("Assign a technician or a contractor first."))
        self.write({'state': 'assigned'})
        return True

    def action_start(self):
        self.write({'state': 'in_progress'})
        return True

    def action_done(self):
        self.write({'state': 'done', 'done_date': fields.Datetime.now()})
        template = self.env.ref('hse_real_estate.mail_template_maintenance_done', raise_if_not_found=False)
        if template:
            for req in self.filtered(lambda r: r.tenant_id.email):
                req.message_post_with_source(template, subtype_xmlid='mail.mt_comment')
        return True

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def action_reset(self):
        self.write({'state': 'new', 'done_date': False})
        return True

    def action_create_vendor_bill(self):
        for req in self:
            if req.vendor_bill_id:
                continue
            if not req.vendor_id:
                raise UserError(_("Set the contractor first."))
            if not req.line_ids:
                raise UserError(_("Add the cost lines first."))
            distribution = req.property_id._get_analytic_distribution()
            lines = []
            for line in req.line_ids:
                vals = {'product_id': line.product_id.id, 'name': line.name, 'quantity': line.quantity,
                        'price_unit': line.unit_cost}
                if distribution:
                    vals['analytic_distribution'] = distribution
                lines.append(Command.create(vals))
            req.vendor_bill_id = self.env['account.move'].with_company(req.company_id).create({
                'move_type': 'in_invoice',
                'partner_id': req.vendor_id.id,
                'company_id': req.company_id.id,
                'invoice_date': fields.Date.context_today(self),
                'invoice_origin': req.name,
                'ref': req.name,
                're_property_id': req.property_id.id,
                're_maintenance_id': req.id,
                'invoice_line_ids': lines,
            })
            req.vendor_id.filtered(lambda p: not p.re_is_contractor).write({'re_is_contractor': True})
        return self[:1]._open_move(self[:1].vendor_bill_id)

    def action_create_charge_invoice(self):
        for req in self:
            if req.charge_invoice_id:
                continue
            if req.charge_to == 'company':
                raise UserError(_("This request is borne by the company; nothing to re-charge."))
            partner = req.owner_id if req.charge_to == 'owner' else req.tenant_id
            if not partner:
                raise UserError(_("No %s found for this request.", dict(self._fields['charge_to'].selection)[req.charge_to]))
            if req.currency_id.is_zero(req.total_charge):
                raise UserError(_("There is no amount to re-charge."))
            distribution = req.property_id._get_analytic_distribution()
            lines = []
            for line in req.line_ids.filtered(lambda l: not req.currency_id.is_zero(l.charge_subtotal)):
                vals = {'product_id': (line.product_id or req.company_id.re_maintenance_product_id).id,
                        'name': f"{req.name}: {line.name}", 'quantity': line.quantity, 'price_unit': line.charge_price}
                if distribution:
                    vals['analytic_distribution'] = distribution
                lines.append(Command.create(vals))
            vals = {
                'move_type': 'out_invoice',
                'partner_id': partner.id,
                'company_id': req.company_id.id,
                'invoice_date': fields.Date.context_today(self),
                'invoice_origin': req.name,
                'ref': _("Maintenance %s", req.name),
                're_property_id': req.property_id.id,
                're_lease_id': req.lease_id.id if req.charge_to == 'tenant' else False,
                're_maintenance_id': req.id,
                'invoice_line_ids': lines,
            }
            if req.company_id.re_invoice_journal_id:
                vals['journal_id'] = req.company_id.re_invoice_journal_id.id
            req.charge_invoice_id = self.env['account.move'].with_company(req.company_id).create(vals)
        return self[:1]._open_move(self[:1].charge_invoice_id)

    def _open_move(self, move):
        if not move:
            return True
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': move.id,
                'view_mode': 'form', 'views': [(False, 'form')]}


class HseMaintenanceLine(models.Model):
    _name = 'hse.maintenance.line'
    _description = 'Maintenance Cost Line'
    _order = 'sequence, id'

    request_id = fields.Many2one('hse.maintenance.request', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    product_id = fields.Many2one('product.product', string='Product / Service')
    name = fields.Char(string='Description', required=True, compute='_compute_name', store=True,
                       readonly=False, precompute=True)
    quantity = fields.Float(default=1.0, digits='Product Unit')
    unit_cost = fields.Monetary(string='Unit Cost', compute='_compute_prices', store=True, readonly=False,
                                precompute=True)
    markup_percent = fields.Float(string='Markup (%)')
    charge_price = fields.Monetary(string='Charge Price', compute='_compute_charge_price', store=True,
                                   readonly=False)
    cost_subtotal = fields.Monetary(compute='_compute_subtotals', store=True, string='Cost')
    charge_subtotal = fields.Monetary(compute='_compute_subtotals', store=True, string='Charge')
    currency_id = fields.Many2one(related='request_id.currency_id')

    @api.depends('product_id')
    def _compute_name(self):
        for line in self:
            if line.product_id and not line.name:
                line.name = line.product_id.display_name

    @api.depends('product_id')
    def _compute_prices(self):
        for line in self:
            if line.product_id and not line.unit_cost:
                line.unit_cost = line.product_id.standard_price

    @api.depends('unit_cost', 'markup_percent')
    def _compute_charge_price(self):
        for line in self:
            line.charge_price = line.unit_cost * (1 + line.markup_percent / 100)

    @api.depends('quantity', 'unit_cost', 'charge_price')
    def _compute_subtotals(self):
        for line in self:
            line.cost_subtotal = line.quantity * line.unit_cost
            line.charge_subtotal = line.quantity * line.charge_price
