from odoo import models, fields, api

class TPLStorageRate(models.Model):
    _name = 'tpl.storage.rate'
    _description = 'TPL Storage Rate'
    
    name = fields.Char(string='Description', required=True)
    rate = fields.Float(string='Daily Rate', required=True)
    currency_id = fields.Many2one('res.currency', string='Currency', default=lambda self: self.env.company.currency_id)
    min_chargeable_days = fields.Float(string='Minimum Chargeable Days', default=1.0)
    active = fields.Boolean(string='Active', default=True)

class TPLMaterialHandlingService(models.Model):
    _name = 'tpl.material.handling.service'
    _description = 'TPL Material Handling Service'
    
    name = fields.Char(string='Service Name', required=True)
    code = fields.Char(string='Code', required=True)
    service_type = fields.Selection([
        ('offloading', 'Offloading'),
        ('loading', 'Loading'),
        ('packing', 'Packing'),
        ('unpacking', 'Unpacking'),
        ('sorting', 'Sorting'),
        ('inspection', 'Inspection'),
    ], string='Service Type', required=True)
    standard_rate = fields.Float(string='Standard Rate')
    currency_id = fields.Many2one('res.currency', string='Currency', default=lambda self: self.env.company.currency_id)
    uom_id = fields.Many2one('uom.uom', string='Unit of Measure')
    active = fields.Boolean(string='Active', default=True)

class TPLPort(models.Model):
    _name = 'tpl.port'
    _description = 'TPL Port'
    
    name = fields.Char(string='Port Name', required=True)
    code = fields.Char(string='Port Code', required=True)
    port_type = fields.Selection([
        ('sea', 'Sea Port'),
        ('air', 'Air Port'),
        ('road', 'Road Terminal'),
        ('rail', 'Rail Terminal'),
        ('multimodal', 'Multimodal Terminal'),
    ], string='Port Type', required=True)
    country_id = fields.Many2one('res.country', string='Country', required=True)
    city = fields.Char(string='City')
    active = fields.Boolean(string='Active', default=True)

class TPLClearingForwardingService(models.Model):
    _name = 'tpl.clearing.forwarding.service'
    _description = 'TPL Clearing and Forwarding Service'
    
    name = fields.Char(string='Service Name', required=True)
    code = fields.Char(string='Code', required=True)
    service_type = fields.Selection([
        ('customs_clearance', 'Customs Clearance'),
        ('documentation', 'Documentation'),
        ('freight_forwarding', 'Freight Forwarding'),
        ('insurance', 'Insurance'),
        ('other', 'Other'),
    ], string='Service Type', required=True)
    standard_rate = fields.Float(string='Standard Rate')
    currency_id = fields.Many2one('res.currency', string='Currency', default=lambda self: self.env.company.currency_id)
    port_ids = fields.Many2many('tpl.port', string='Applicable Ports')
    active = fields.Boolean(string='Active', default=True)