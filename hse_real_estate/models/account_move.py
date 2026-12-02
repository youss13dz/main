# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    re_lease_id = fields.Many2one('hse.lease', string='Tenancy Contract', index='btree_not_null', copy=False,
                                  readonly=True)
    re_sale_id = fields.Many2one('hse.property.sale', string='Property Sale', index='btree_not_null', copy=False,
                                 readonly=True)
    re_property_id = fields.Many2one('hse.property', string='Property', index='btree_not_null', copy=False)
    re_maintenance_id = fields.Many2one('hse.maintenance.request', string='Maintenance Request',
                                        index='btree_not_null', copy=False, readonly=True)
