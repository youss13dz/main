# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models


class HsePropertyImage(models.Model):
    _name = 'hse.property.image'
    _description = 'Property Image'
    _inherit = ['image.mixin']
    _order = 'sequence, id'

    name = fields.Char(string='Caption')
    sequence = fields.Integer(default=10)
    property_id = fields.Many2one('hse.property', required=True, ondelete='cascade', index=True)
    image_1920 = fields.Image(required=True)


class HsePropertyFloorPlan(models.Model):
    _name = 'hse.property.floor.plan'
    _description = 'Property Floor Plan'
    _inherit = ['image.mixin']
    _order = 'sequence, id'

    name = fields.Char(required=True, default='Floor Plan')
    sequence = fields.Integer(default=10)
    property_id = fields.Many2one('hse.property', required=True, ondelete='cascade', index=True)
    area = fields.Float()
    area_unit = fields.Selection(related='property_id.area_unit')
    rooms = fields.Char(help="e.g. 2 bedrooms, living, kitchen")
    description = fields.Text()


class HsePropertyNearby(models.Model):
    _name = 'hse.property.nearby'
    _description = 'Nearby Place'
    _order = 'sequence, distance'

    sequence = fields.Integer(default=10)
    property_id = fields.Many2one('hse.property', required=True, ondelete='cascade', index=True)
    type_id = fields.Many2one('hse.property.nearby.type', string='Type', required=True)
    icon = fields.Char(related='type_id.icon')
    name = fields.Char(string='Place', required=True)
    distance = fields.Float()
    distance_unit = fields.Selection([('km', 'km'), ('m', 'm'), ('min_walk', 'min walk'), ('min_drive', 'min drive')],
                                     default='km', required=True)

    @api.depends('name', 'distance', 'distance_unit')
    def _compute_display_name(self):
        units = dict(self._fields['distance_unit']._description_selection(self.env))
        for rec in self:
            rec.display_name = f"{rec.name} ({rec.distance:g} {units.get(rec.distance_unit, '')})"
