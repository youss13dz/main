from odoo import models, fields, api
from odoo.exceptions import UserError

class TPLOperationType(models.Model):
    _name = 'tpl.operation.type'
    _description = 'TPL Operation Type Configuration'
    
    name = fields.Char(string='Operation Type Name', required=True)
    code = fields.Char(string='Operation Code', required=True)
    
    # Service Types (One2many remains)
    service_type_ids = fields.One2many(
        'tpl.service.type', 'operation_type_id',
        string='Linked Service Types'
    )
    
    # Sequence Configuration
    sequence_id = fields.Many2one(
        'ir.sequence', 'Reference Sequence',
        check_company=True, copy=False)
    sequence_prefix = fields.Char(string='Sequence Prefix')
    
    # Operation Behavior
    create_backorder = fields.Boolean(string='Create Backorder', default=False)
    show_report_at_validation = fields.Boolean(string='Show Report at Validation', default=True)
    
    # Lot/Serial Number Handling
    create_new_lots = fields.Boolean(string='Create New Lots/Serial Numbers', default=False)
    use_existing_lots = fields.Boolean(string='Use Existing Lots/Serial Numbers', default=True)
    move_entire_packages = fields.Boolean(string='Move Entire Packages', default=False)
    
    # Location Configuration
    default_source_location_id = fields.Many2one(
        'stock.location', 'Default Source Location',
        check_company=True)
    default_dest_location_id = fields.Many2one(
        'stock.location', 'Default Destination Location',
        check_company=True)
    
    # Barcode
    barcode = fields.Char(string='Barcode', copy=False)
    
    # Company
    company_id = fields.Many2one(
        'res.company', 'Company', required=True,
        default=lambda self: self.env.company)
    
    # Service Categories this operation type supports
    supported_categories = fields.Selection([
        ('storage', 'Storage Services'),
        ('transport', 'Transport Services'),
        ('handling', 'Material Handling'),
        ('clearance', 'Clearing & Forwarding'),
        ('all', 'All Services'),
    ], string='Supported Categories', default='all')
    
    service_type_ids_count = fields.Integer(
        string='Service Types Count',
        compute='_compute_service_type_count',
        store=False
    )
    
    def _compute_service_type_count(self):
        for operation_type in self:
            operation_type.service_type_ids_count = len(operation_type.service_type_ids)
    
    _sql_constraints = [
        ('code_uniq', 'unique(code, company_id)', 'Operation Type code must be unique per company!'),
    ]
    
    # Updated generate_service_orders method
    def generate_service_orders(self, job_id, context_data=None):
        self.ensure_one()
        if not self.service_type_ids:
            raise UserError(_("No service types linked to this operation type."))
        
        created_orders = self.env['tpl.service.order']
        
        # Create one order with multiple service lines
        order_vals = {
            'job_id': job_id,
            'priority': context_data.get('priority', '2') if context_data else '2',
            'date_deadline': context_data.get('deadline') if context_data else False,
            'service_line_ids': []
        }
        
        # Add service lines for each service type
        for service_type in self.service_type_ids:
            order_vals['service_line_ids'].append((0, 0, {
                'service_type_id': service_type.id,
                'quantity': 1,
                'unit_price': service_type.standard_rate,
            }))
        
        # Create the order with all service lines
        order = self.env['tpl.service.order'].create(order_vals)
        created_orders |= order
        
        # Return action to view the order
        return {
            'type': 'ir.actions.act_window',
            'name': _('Generated Service Order'),
            'res_model': 'tpl.service.order',
            'res_id': order.id,
            'view_mode': 'form,list',
        }
    
    @api.model
    def create(self, vals):
        operation_type = super(TPLOperationType, self).create(vals)
        
        # Create sequence if not provided
        if not operation_type.sequence_id:
            prefix = operation_type.sequence_prefix or operation_type.code
            sequence = self.env['ir.sequence'].create({
                'name': f"{operation_type.name} Sequence",
                'code': f"tpl.operation.{operation_type.code}",
                'prefix': prefix,
                'padding': 5,
                'company_id': operation_type.company_id.id,
            })
            operation_type.sequence_id = sequence.id
        
        return operation_type
    
    def write(self, vals):
        result = super(TPLOperationType, self).write(vals)
        
        # Update sequence if prefix changes
        if 'sequence_prefix' in vals and self.sequence_id:
            for operation_type in self:
                operation_type.sequence_id.prefix = vals['sequence_prefix']
        
        return result
    
    def unlink(self):
        # Delete linked sequences when operation types are deleted
        sequence_ids = self.mapped('sequence_id').ids
        result = super(TPLOperationType, self).unlink()
        
        if sequence_ids:
            self.env['ir.sequence'].browse(sequence_ids).unlink()
        
        return result