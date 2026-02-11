from odoo import models, fields, api

class ProductProduct(models.Model):
    _inherit = 'product.product'
    
    volume = fields.Float(default=1.0)  # Valeur par défaut

class ProductTemplate(models.Model):
    _inherit = 'product.template'
    
    
    service_type_id = fields.Many2one('tpl.service.type', string='TPL Service Type')
    volume = fields.Float(default=1.0)  # Valeur par défaut