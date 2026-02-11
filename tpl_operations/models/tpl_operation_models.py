from odoo import models, fields, api
from odoo.exceptions import UserError

class TPLMaterialHandlingOperation(models.Model):
    _name = 'tpl.material.handling.operation'
    _description = 'TPL Material Handling Operation'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    
    name = fields.Char(string='Reference', required=True, readonly=True, default=lambda self: 'New')
    
    # Links to Service Order
    service_order_id = fields.Many2one('tpl.service.order', string='Service Order')
    service_line_id = fields.Many2one('tpl.service.order.line', string='Service Line')
    
    # Job Information
    job_id = fields.Many2one('tpl.job.order', string='Job Order', required=True)
    client_id = fields.Many2one(related='job_id.client_id', string='Client', store=True)
    
    # Service Information
    service_id = fields.Many2one('tpl.material.handling.service', string='Service', required=True)
    service_type_id = fields.Many2one('tpl.service.type', string='Service Type', 
                                    related='service_line_id.service_type_id', store=True)
    
    # Product Information
    product_id = fields.Many2one('product.product', string='Product')
    quantity = fields.Float(string='Quantity', default=1.0)
    uom_id = fields.Many2one('uom.uom', string='Unit of Measure')
    
    # Volume & Container Info
    volume_cbm = fields.Float(string='Volume (CBM)', digits=(16, 3))
    container_size = fields.Selection([
        ('20ft', '20FT'),
        ('40ft', '40FT'),
    ], string='Container Size')
    container_number = fields.Char(string='Container Number')
    
    # Time Tracking
    date_planned = fields.Datetime(string='Planned Date', default=fields.Datetime.now)
    date_completed = fields.Datetime(string='Completed Date')
    start_time = fields.Datetime(string='Actual Start Time')
    end_time = fields.Datetime(string='Actual End Time')
    duration_hours = fields.Float(string='Duration (Hours)', compute='_compute_duration', store=True)
    
    # Status
    state = fields.Selection([
        ('draft', 'Draft'),
        ('planned', 'Planned'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='draft', tracking=True)
    
    notes = fields.Text(string='Notes')
    
    @api.depends('start_time', 'end_time')
    def _compute_duration(self):
        for op in self:
            if op.start_time and op.end_time:
                delta = op.end_time - op.start_time
                op.duration_hours = delta.total_seconds() / 3600.0
            else:
                op.duration_hours = 0.0
    
    @api.model
    def create(self, vals):
        if vals.get('name', 'New') == 'New':
            vals['name'] = self.env['ir.sequence'].next_by_code('tpl.material.handling.operation') or 'New'
        
        # Auto-link to service order if service_line_id is provided
        if vals.get('service_line_id') and not vals.get('service_order_id'):
            service_line = self.env['tpl.service.order.line'].browse(vals['service_line_id'])
            vals['service_order_id'] = service_line.order_id.id
        
        return super(TPLMaterialHandlingOperation, self).create(vals)

class TPLClearingForwardingOperation(models.Model):
    _name = 'tpl.clearing.forwarding.operation'
    _description = 'TPL Clearing and Forwarding Operation'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    
    name = fields.Char(string='Reference', required=True, readonly=True, default=lambda self: 'New')
    
    # Links to Service Order
    service_order_id = fields.Many2one('tpl.service.order', string='Service Order')
    service_line_id = fields.Many2one('tpl.service.order.line', string='Service Line')
    
    # Job Information
    job_id = fields.Many2one('tpl.job.order', string='Job Order', required=True)
    client_id = fields.Many2one(related='job_id.client_id', string='Client', store=True)
    
    # Service Information
    service_id = fields.Many2one('tpl.clearing.forwarding.service', string='Service', required=True)
    service_type_id = fields.Many2one('tpl.service.type', string='Service Type', 
                                    related='service_line_id.service_type_id', store=True)
    
    port_id = fields.Many2one('tpl.port', string='Port')
    
    # Time Tracking
    date_planned = fields.Datetime(string='Planned Date', default=fields.Datetime.now)
    date_completed = fields.Datetime(string='Completed Date')
    
    # Status
    state = fields.Selection([
        ('draft', 'Draft'),
        ('planned', 'Planned'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='draft', tracking=True)
    
    notes = fields.Text(string='Notes')
    
    @api.model
    def create(self, vals):
        if vals.get('name', 'New') == 'New':
            vals['name'] = self.env['ir.sequence'].next_by_code('tpl.clearing.forwarding.operation') or 'New'
        
        # Auto-link to service order if service_line_id is provided
        if vals.get('service_line_id') and not vals.get('service_order_id'):
            service_line = self.env['tpl.service.order.line'].browse(vals['service_line_id'])
            vals['service_order_id'] = service_line.order_id.id
        
        return super(TPLClearingForwardingOperation, self).create(vals)