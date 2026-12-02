# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.property import RENT_UNITS


class HseUnitGenerateWizard(models.TransientModel):
    _name = 'hse.unit.generate.wizard'
    _description = 'Generate Units for a Building'

    project_id = fields.Many2one('hse.property.project', required=True, readonly=True)
    currency_id = fields.Many2one(related='project_id.currency_id')
    type_id = fields.Many2one('hse.property.type', string='Unit Type', required=True)
    purpose = fields.Selection([('rent', 'For Rent'), ('sale', 'For Sale'), ('both', 'Rent or Sale')],
                               default='rent', required=True)
    floor_from = fields.Integer(default=1, required=True)
    floor_to = fields.Integer(default=1, required=True)
    units_per_floor = fields.Integer(default=4, required=True)
    number_pattern = fields.Char(default='{floor}{unit:02d}', required=True,
                                 help="Python format using {floor} and {unit}. Example: {floor}{unit:02d} gives 101, 102...")
    bedrooms = fields.Integer()
    bathrooms = fields.Integer()
    built_up_area = fields.Float()
    rent_amount = fields.Monetary()
    rent_unit = fields.Selection(RENT_UNITS, default='year', required=True)
    sale_price = fields.Monetary()
    unit_count = fields.Integer(compute='_compute_unit_count')

    @api.depends('floor_from', 'floor_to', 'units_per_floor')
    def _compute_unit_count(self):
        for wiz in self:
            floors = max(wiz.floor_to - wiz.floor_from + 1, 0)
            wiz.unit_count = floors * max(wiz.units_per_floor, 0)

    def action_generate(self):
        self.ensure_one()
        if self.unit_count <= 0 or self.unit_count > 2000:
            raise UserError(_("Check the floor range and units per floor (max 2000 units at once)."))
        existing = set(self.project_id.property_ids.mapped('unit_number'))
        vals_list = []
        for floor in range(self.floor_from, self.floor_to + 1):
            for unit in range(1, self.units_per_floor + 1):
                try:
                    number = self.number_pattern.format(floor=floor, unit=unit)
                except (KeyError, ValueError, IndexError) as e:
                    raise UserError(_("Invalid number pattern: %s", e)) from e
                if number in existing:
                    continue
                vals_list.append({
                    'name': f"{self.project_id.name} - {number}",
                    'project_id': self.project_id.id,
                    'company_id': self.project_id.company_id.id,
                    'unit_number': number,
                    'floor': floor,
                    'type_id': self.type_id.id,
                    'purpose': self.purpose,
                    'bedrooms': self.bedrooms,
                    'bathrooms': self.bathrooms,
                    'built_up_area': self.built_up_area,
                    'rent_amount': self.rent_amount,
                    'rent_unit': self.rent_unit,
                    'sale_price': self.sale_price,
                    'state': 'available',
                })
        self.env['hse.property'].create(vals_list)
        return self.project_id.action_view_units()
