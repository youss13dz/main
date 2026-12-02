# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

DEFAULT_CHECKLIST = [
    ('Entrance', 'Main door & locks'),
    ('Living Room', 'Walls & paint'),
    ('Living Room', 'Flooring'),
    ('Kitchen', 'Cabinets & countertop'),
    ('Kitchen', 'Appliances'),
    ('Kitchen', 'Sink & plumbing'),
    ('Bedrooms', 'Walls, floors & wardrobes'),
    ('Bathrooms', 'Sanitary fittings'),
    ('Bathrooms', 'Water heater'),
    ('General', 'Air conditioning'),
    ('General', 'Electrical points & lights'),
    ('General', 'Windows & balcony'),
    ('General', 'Keys & access cards'),
]


class HseInspection(models.Model):
    _name = 'hse.inspection'
    _description = 'Property Inspection'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default=lambda self: _('New'))
    inspection_type = fields.Selection([('move_in', 'Move-in'), ('move_out', 'Move-out'), ('routine', 'Routine')],
                                       default='move_in', required=True, tracking=True)
    state = fields.Selection([('draft', 'Draft'), ('done', 'Done')], default='draft', required=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    date = fields.Date(default=fields.Date.context_today, required=True)
    property_id = fields.Many2one('hse.property', required=True, check_company=True, index=True)
    lease_id = fields.Many2one('hse.lease', string='Tenancy Contract', check_company=True, index=True,
                               domain="[('property_id', '=', property_id)]")
    tenant_id = fields.Many2one(related='lease_id.tenant_id', string='Tenant')
    inspector_id = fields.Many2one('res.users', string='Inspector', default=lambda self: self.env.user,
                                   domain=[('share', '=', False)])
    line_ids = fields.One2many('hse.inspection.line', 'inspection_id', string='Checklist', copy=True)
    meter_electricity = fields.Char(string='Electricity Meter')
    meter_water = fields.Char(string='Water Meter')
    meter_gas = fields.Char(string='Gas Meter')
    keys_handed = fields.Integer(string='Keys / Cards')
    total_deduction = fields.Monetary(compute='_compute_total_deduction', store=True)
    note = fields.Html()
    tenant_signature = fields.Binary(copy=False)
    inspector_signature = fields.Binary(copy=False)

    @api.depends('line_ids.deduction_amount')
    def _compute_total_deduction(self):
        for insp in self:
            insp.total_deduction = sum(insp.line_ids.mapped('deduction_amount'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('hse.inspection') or _('New')
            if not vals.get('line_ids'):
                vals['line_ids'] = [Command.create({'area': area, 'item': item, 'sequence': idx})
                                    for idx, (area, item) in enumerate(DEFAULT_CHECKLIST)]
        return super().create(vals_list)

    def action_done(self):
        self.write({'state': 'done'})
        return True

    def action_draft(self):
        self.write({'state': 'draft'})
        return True

    def action_create_maintenance(self):
        """Raise maintenance requests for every damaged item."""
        self.ensure_one()
        damaged = self.line_ids.filtered(lambda l: l.condition in ('poor', 'damaged', 'missing') and not l.maintenance_id)
        if not damaged:
            raise UserError(_("No damaged or missing item without a maintenance request."))
        for line in damaged:
            line.maintenance_id = self.env['hse.maintenance.request'].create({
                'title': f"{line.area}: {line.item}",
                'property_id': self.property_id.id,
                'lease_id': self.lease_id.id,
                'source': 'inspection',
                'description': line.notes or '',
                'charge_to': 'tenant' if self.inspection_type == 'move_out' else 'owner',
                'company_id': self.company_id.id,
            })
        return True


class HseInspectionLine(models.Model):
    _name = 'hse.inspection.line'
    _description = 'Inspection Checklist Item'
    _order = 'sequence, id'

    inspection_id = fields.Many2one('hse.inspection', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    area = fields.Char(required=True)
    item = fields.Char(required=True)
    condition = fields.Selection([('good', 'Good'), ('fair', 'Fair'), ('poor', 'Poor'), ('damaged', 'Damaged'),
                                  ('missing', 'Missing'), ('na', 'N/A')], default='good', required=True)
    notes = fields.Char()
    photo = fields.Image(max_width=1024, max_height=1024)
    deduction_amount = fields.Monetary(string='Deduction')
    currency_id = fields.Many2one(related='inspection_id.currency_id')
    maintenance_id = fields.Many2one('hse.maintenance.request', readonly=True)
