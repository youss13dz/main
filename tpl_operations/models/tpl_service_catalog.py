# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
import logging

_logger = logging.getLogger(__name__)

class TPLServiceCatalog(models.Model):
    _name = 'tpl.service.catalog'
    _description = 'TPL Service Catalog'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'sequence, name'

    name = fields.Char(string='Service Name', required=True, tracking=True)
    code = fields.Char(string='Service Code', required=True, index=True)
    category = fields.Selection([
        ('material', 'Material Handling'),
        ('clearing', 'Clearing & Forwarding'),
        ('storage', 'Storage'),
        ('vas', 'Value Added Service'),
        ('inbound', 'Inbound'),
        ('outbound', 'Outbound'),
        ('custom', 'Custom'),
    ], string='Category', default='custom', required=True, index=True)
    sequence = fields.Integer(string='Sequence', default=10)
    standard_rate = fields.Float(string='Standard Rate')
    uom_id = fields.Many2one('uom.uom', string='Unit of Measure')
    currency_id = fields.Many2one('res.currency', string='Currency', default=lambda s: s.env.company.currency_id)
    port_ids = fields.Many2many('tpl.port', string='Applicable Ports')
    product_id = fields.Many2one('product.product', string='Linked Product', help='Optional product for invoicing')
    description = fields.Text(string='Description')
    active = fields.Boolean(string='Active', default=True)
    color = fields.Integer(string='Color Index', default=0)

    _sql_constraints = [
        ('tpl_service_catalog_code_uniq', 'unique(code)', 'Service code must be unique.'),
    ]

    @api.model
    def get_or_create_from_legacy(self, legacy_obj, category=None, code_field='code'):
        """
        Helper to create/get catalog entry from a legacy service record.
        legacy_obj: a browse_record (old service)
        Returns the catalog record.
        """
        code = getattr(legacy_obj, code_field, False) or False
        name = getattr(legacy_obj, 'name', legacy_obj.display_name)
        domain = [('code', '=', code)] if code else [('name', '=', name)]
        service = self.search(domain, limit=1)
        if service:
            return service
        vals = {
            'name': name,
            'code': code or self.env['ir.sequence'].next_by_code('tpl.service.catalog') or False,
            'category': category or 'custom',
            'standard_rate': getattr(legacy_obj, 'standard_rate', 0.0),
            'uom_id': getattr(legacy_obj, 'uom_id', False) and legacy_obj.uom_id.id or False,
            'currency_id': getattr(legacy_obj, 'currency_id', False) and legacy_obj.currency_id.id or False,
            'description': getattr(legacy_obj, 'description', '') or '',
        }
        return self.create(vals)
