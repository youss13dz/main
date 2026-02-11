# tpl_service_add_wizard.py
from odoo import models, fields, api, _
from odoo.exceptions import UserError

class TPLServiceAddWizard(models.TransientModel):
    _name = 'tpl.service.add.wizard'
    _description = 'Add Services Wizard'
    
    order_id = fields.Many2one('tpl.service.order', string='Service Order', required=True)
    category_filter = fields.Selection([
        ('all', 'All Categories'),
        ('storage', 'Storage & Processing'),
        ('transport', 'Transport'),
        ('vas', 'Value Added Services'),
        ('misc', 'Miscellaneous'),
    ], string='Filter by Category', default='all')
    
    service_line_ids = fields.One2many(
        'tpl.service.add.wizard.line', 'wizard_id',
        string='Services to Add'
    )
    
    @api.onchange('category_filter')
    def _onchange_category_filter(self):
        """Filter available services by category"""
        domain = [('active', '=', True)]
        if self.category_filter != 'all':
            domain.append(('category', '=', self.category_filter))
        
        # Get all services matching the filter
        services = self.env['tpl.service.type'].search(domain)
        
        # Create wizard lines for each service
        lines = []
        for service in services:
            lines.append((0, 0, {
                'service_type_id': service.id,
                'quantity': 1,
                'unit_price': service.standard_rate,
            }))
        
        self.service_line_ids = lines
    
    def action_add_services(self):
        """Add selected services to the order"""
        if not self.service_line_ids:
            raise UserError(_("Please select at least one service to add."))
        
        # Create service order lines
        line_vals = []
        for line in self.service_line_ids.filtered(lambda l: l.selected):
            line_vals.append((0, 0, {
                'service_type_id': line.service_type_id.id,
                'quantity': line.quantity,
                'unit_price': line.unit_price,
            }))
        
        if line_vals:
            self.order_id.write({
                'service_line_ids': line_vals
            })
        
        return {'type': 'ir.actions.act_window_close'}

class TPLServiceAddWizardLine(models.TransientModel):
    _name = 'tpl.service.add.wizard.line'
    _description = 'Service Add Wizard Line'
    
    wizard_id = fields.Many2one('tpl.service.add.wizard', string='Wizard')
    selected = fields.Boolean(string='Select', default=True)
    service_type_id = fields.Many2one('tpl.service.type', string='Service Type', required=True)
    quantity = fields.Float(string='Quantity', default=1.0)
    unit_price = fields.Float(string='Unit Price', digits=(16, 2))
    
    # Display fields
    service_category = fields.Selection(related='service_type_id.category', string='Category')
    pricing_unit = fields.Selection(related='service_type_id.pricing_unit', string='Unit')
    description = fields.Text(related='service_type_id.description', string='Description')
    
    @api.onchange('service_type_id')
    def _onchange_service_type_id(self):
        if self.service_type_id:
            self.unit_price = self.service_type_id.standard_rate
            if self.quantity < self.service_type_id.min_quantity:
                self.quantity = self.service_type_id.min_quantity