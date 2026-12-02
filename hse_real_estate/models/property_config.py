# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import fields, models

PROPERTY_CATEGORIES = [
    ('residential', 'Residential'),
    ('commercial', 'Commercial'),
    ('industrial', 'Industrial'),
    ('land', 'Land'),
]


class HsePropertyType(models.Model):
    _name = 'hse.property.type'
    _description = 'Property Type'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    category = fields.Selection(PROPERTY_CATEGORIES, required=True, default='residential')
    icon = fields.Char(help="Font Awesome class, e.g. fa-building")
    active = fields.Boolean(default=True)
    property_count = fields.Integer(compute='_compute_property_count')

    _name_category_uniq = models.Constraint(
        'UNIQUE(name, category)', 'This property type already exists for this category.')

    def _compute_property_count(self):
        data = self.env['hse.property']._read_group([('type_id', 'in', self.ids)], ['type_id'], ['__count'])
        counts = {type_.id: count for type_, count in data}
        for rec in self:
            rec.property_count = counts.get(rec.id, 0)


class HsePropertyAmenity(models.Model):
    _name = 'hse.property.amenity'
    _description = 'Property Amenity'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    icon = fields.Char(default='fa-check', help="Font Awesome class used on reports, portal and website, e.g. fa-wifi")
    group = fields.Selection([
        ('indoor', 'Indoor'),
        ('outdoor', 'Outdoor'),
        ('building', 'Building & Services'),
        ('security', 'Safety & Security'),
    ], default='indoor', required=True)
    active = fields.Boolean(default=True)

    _name_uniq = models.Constraint('UNIQUE(name)', 'An amenity with this name already exists.')


class HsePropertyTag(models.Model):
    _name = 'hse.property.tag'
    _description = 'Property Tag'
    _order = 'name'

    name = fields.Char(required=True, translate=True)
    color = fields.Integer()

    _name_uniq = models.Constraint('UNIQUE(name)', 'Tag name already exists.')


class HsePropertyNearbyType(models.Model):
    _name = 'hse.property.nearby.type'
    _description = 'Nearby Place Type'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    icon = fields.Char(default='fa-map-marker')


class HseDocumentType(models.Model):
    _name = 'hse.document.type'
    _description = 'Real Estate Document Type'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    applies_to = fields.Selection([
        ('property', 'Property / Project'),
        ('lease', 'Tenancy Contract'),
        ('partner', 'Tenant / Owner'),
        ('any', 'Any'),
    ], default='any', required=True)
    has_expiry = fields.Boolean(default=True, help="Documents of this type carry an expiry date and trigger renewal reminders.")
    reminder_days = fields.Integer(default=30, help="Create a reminder activity this many days before expiry.")
    active = fields.Boolean(default=True)


class HseMaintenanceCategory(models.Model):
    _name = 'hse.maintenance.category'
    _description = 'Maintenance Category'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    icon = fields.Char(default='fa-wrench')
    user_id = fields.Many2one('res.users', string='Default Assignee', domain=[('share', '=', False)])
    vendor_id = fields.Many2one('res.partner', string='Default Contractor')
    sla_hours = fields.Integer(string='Response SLA (hours)', default=48)
    active = fields.Boolean(default=True)
