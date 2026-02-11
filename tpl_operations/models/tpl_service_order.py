# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import UserError
import logging
_logger = logging.getLogger(__name__)

class TPLServiceOrder(models.Model):
    _name = 'tpl.service.order'
    _description = 'TPL Service Order'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'priority desc, date_deadline'

    name = fields.Char(string='Service Reference', required=True, copy=False, 
                      readonly=True, default=lambda self: 'New')
    
    # Job Information
    job_id = fields.Many2one('tpl.job.order', string='TPL Job Order', required=True, 
                           default=lambda self: self._default_job_id(), ondelete='cascade')
    
    # Service Lines (REPLACES service_type field)
    service_line_ids = fields.One2many(
        'tpl.service.order.line', 'order_id',
        string='Service Lines'
    )
    
    # Primary service type for backward compatibility
    service_type = fields.Many2one(
        'tpl.service.type', 
        string='Primary Service Type',
        compute='_compute_primary_service_type',
        store=True
    )
    
    # Service Categories for filtering
    has_storage_services = fields.Boolean(
        compute='_compute_service_categories',
        store=True,
        string='Includes Storage Services'
    )
    has_transport_services = fields.Boolean(
        compute='_compute_service_categories',
        store=True,
        string='Includes Transport Services'
    )
    has_vas_services = fields.Boolean(
        compute='_compute_service_categories',
        store=True,
        string='Includes VAS Services'
    )
    
    # Cost Information
    # estimated_cost = fields.Float(string='Estimated Cost', compute='_compute_estimated_cost', store=True)
    total_estimated_cost = fields.Float(
        string='Total Estimated Cost (AED)',
        compute='_compute_total_costs',
        store=True,
        digits=(16, 2)
    )
    cost_breakdown = fields.Text(
        string='Cost Breakdown',
        compute='_compute_cost_breakdown',
        store=False
    )
    
    # Operation Type Configuration (from primary service)
    operation_type_id = fields.Many2one(
        'tpl.operation.type',
        string='Operation Type Configuration',
        compute='_compute_operation_type',
        store=True
    )
    
    create_backorder = fields.Boolean(
        related='operation_type_id.create_backorder',
        string='Create Backorder'
    )
    show_report_at_validation = fields.Boolean(
        related='operation_type_id.show_report_at_validation',
        string='Show Report at Validation'
    )
    
    # Location Information
    source_location_id = fields.Many2one(
        'stock.location', 'Source Location',
        default=lambda self: self._default_source_location())
    dest_location_id = fields.Many2one(
        'stock.location', 'Destination Location',
        default=lambda self: self._default_dest_location())
    
    # Lot/Serial Number Handling
    lot_create_new = fields.Boolean(
        related='operation_type_id.create_new_lots',
        string='Create New Lots'
    )
    lot_use_existing = fields.Boolean(
        related='operation_type_id.use_existing_lots',
        string='Use Existing Lots'
    )
    move_entire_packages = fields.Boolean(
        related='operation_type_id.move_entire_packages',
        string='Move Entire Packages'
    )
    
    # Barcode
    barcode = fields.Char(
        related='operation_type_id.barcode',
        string='Barcode'
    )
    
    # Source Information
    sale_order_id = fields.Many2one(related='job_id.sale_order_id', string='Source Sales Order', store=True, readonly=True)
    sale_line_id = fields.Many2one('sale.order.line', string='Source Sale Line', readonly=True, index=True)
    client_id = fields.Many2one(related='job_id.client_id', string='Client', store=True, readonly=True)
    port_id = fields.Many2one('tpl.port', string='Port')
    
    # Operational Status
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('assigned', 'Assigned'),
        ('in_progress', 'In Progress'),
        ('done', 'Done'),
        ('cancel', 'Cancelled'),
    ], string='Status', default='draft', tracking=True)
    
    priority = fields.Selection([
        ('0', 'Very Low'),
        ('1', 'Low'),
        ('2', 'Normal'),
        ('3', 'High'),
        ('4', 'Urgent')
    ], string='Priority', default='2', tracking=True)
    
    date_deadline = fields.Date(string='Deadline', tracking=True)

    # Assignment & Tracking
    responsible_id = fields.Many2one('res.users', string='Assigned To', tracking=True, index=True)
    assigned_date = fields.Datetime(string='Assigned On', readonly=True)
    date_start = fields.Datetime(string='Start Date', readonly=True)
    date_done = fields.Datetime(string='End Date', readonly=True)

    # Instructions
    instructions = fields.Html(string='Work Instructions', sanitize_attributes=False)
    activity_summary = fields.Char(string='Next Activity Summary')
    activity_date_deadline = fields.Date(string='Next Activity Deadline')

    # Service-Specific Details
    transport_info = fields.Char(string='Route/Vehicle')
    packing_type = fields.Selection([
        ('standard', 'Standard'),
        ('fragile', 'Fragile'),
        ('bulk', 'Bulk'),
        ('custom', 'Custom'),
    ], string='Packing Type')
    quality_notes = fields.Text(string='Quality Notes')
    
    # Completion Tracking
    completion_rate = fields.Float(
        string='Completion Rate (%)',
        compute='_compute_completion_rate',
        store=True,
        digits=(16, 2)
    )
    
    # Dashboard Stats
    total_orders = fields.Integer(string="Total Orders", compute="_compute_dashboard_stats", store=False)
    total_cost = fields.Float(string="Total Cost", compute="_compute_dashboard_stats", store=False)
    draft_count = fields.Integer(string="Draft Orders", compute="_compute_dashboard_stats", store=False)
    in_progress_count = fields.Integer(string="In Progress Orders", compute="_compute_dashboard_stats", store=False)
    done_count = fields.Integer(string="Completed Orders", compute="_compute_dashboard_stats", store=False)
    cancel_count = fields.Integer(string="Cancelled Orders", compute="_compute_dashboard_stats", store=False)
    
    # Operation Counts
    material_ops_count = fields.Integer(
        string="Material Operations",
        compute='_compute_operation_counts',
        store=False
    )

    clearing_ops_count = fields.Integer(
        string="Clearing Operations",
        compute='_compute_operation_counts',
        store=False
    )

    def _compute_operation_counts(self):
        for order in self:
            order.material_ops_count = self.env['tpl.material.handling.operation'].search_count([
                ('service_order_id', '=', order.id)
            ])
            order.clearing_ops_count = self.env['tpl.clearing.forwarding.operation'].search_count([
                ('service_order_id', '=', order.id)
            ])
    
    # Default Methods
    def _default_job_id(self):
        return self.env['tpl.job.order'].search([], limit=1).id
        
    def _default_source_location(self):
        if self.operation_type_id:
            return self.operation_type_id.default_source_location_id.id
        return False
    
    def _default_dest_location(self):
        if self.operation_type_id:
            return self.operation_type_id.default_dest_location_id.id
        return False
    
    # Computed Methods
    @api.depends('service_line_ids.service_type_id')
    def _compute_primary_service_type(self):
        """Set the first service line's type as primary for backward compatibility"""
        for order in self:
            if order.service_line_ids:
                order.service_type = order.service_line_ids[0].service_type_id
            else:
                order.service_type = False
    
    @api.depends('service_line_ids.service_category')
    def _compute_service_categories(self):
        for order in self:
            categories = order.service_line_ids.mapped('service_category')
            order.has_storage_services = 'storage' in categories
            order.has_transport_services = 'transport' in categories
            order.has_vas_services = 'vas' in categories
    
    # @api.depends('material_service_id', 'clearing_service_id')
    # def _compute_estimated_cost(self):
        # for service in self:
            # if service.material_service_id:
                # service.estimated_cost = service.material_service_id.standard_rate
            # elif service.clearing_service_id:
                # service.estimated_cost = service.clearing_service_id.standard_rate
            # else:
                # service.estimated_cost = 0.0
                
    @api.depends('service_line_ids.total_price')
    def _compute_total_costs(self):
        for order in self:
            order.total_estimated_cost = sum(
                line.total_price for line in order.service_line_ids
            )
    
    @api.depends('service_line_ids')
    def _compute_cost_breakdown(self):
        for order in self:
            breakdown_lines = []
            for line in order.service_line_ids:
                breakdown_lines.append(
                    f"- {line.service_type_id.name}: {line.quantity} {line.pricing_unit} × {line.unit_price} AED = {line.total_price} AED"
                )
            order.cost_breakdown = "\n".join(breakdown_lines) if breakdown_lines else "No services added"
    
    @api.depends('operation_type_id')
    def _compute_operation_type(self):
        for order in self:
            if order.service_type and order.service_type.operation_type_id:
                order.operation_type_id = order.service_type.operation_type_id
            else:
                order.operation_type_id = False
    
    @api.depends('service_line_ids.is_completed')
    def _compute_completion_rate(self):
        for order in self:
            if not order.service_line_ids:
                order.completion_rate = 0.0
            else:
                completed = sum(1 for line in order.service_line_ids if line.is_completed)
                order.completion_rate = (completed / len(order.service_line_ids)) * 100
    
    @api.depends('state', 'total_estimated_cost')
    def _compute_dashboard_stats(self):
        stats = self.env['tpl.service.order'].read_group(
            [('id', '!=', False)],  # All records
            fields=['state', 'total_estimated_cost:sum'],
            groupby=['state']
        )
        mapping = {group['state']: group for group in stats}
        
        for record in self:
            record.total_orders = sum(group['state_count'] for group in stats)
            record.total_cost = sum(group['total_estimated_cost'] for group in stats)
            record.draft_count = mapping.get('draft', {'state_count': 0})['state_count']
            record.in_progress_count = mapping.get('in_progress', {'state_count': 0})['state_count']
            record.done_count = mapping.get('done', {'state_count': 0})['state_count']
            record.cancel_count = mapping.get('cancel', {'state_count': 0})['state_count']
    
    # Sequence Generation
    @api.model
    def create(self, vals):
        if vals.get('name', 'New') == 'New':
            # Get operation type from first service line if specified
            service_line_vals = vals.get('service_line_ids', [])
            operation_type = None
            
            if service_line_vals and service_line_vals[0]:
                # Handle One2many creation format
                line_data = service_line_vals[0][2] if isinstance(service_line_vals[0], tuple) and len(service_line_vals[0]) > 2 else service_line_vals[0]
                if isinstance(line_data, dict) and line_data.get('service_type_id'):
                    service_type = self.env['tpl.service.type'].browse(line_data['service_type_id'])
                    if service_type.operation_type_id and service_type.operation_type_id.sequence_id:
                        operation_type = service_type.operation_type_id
            
            if operation_type and operation_type.sequence_id:
                vals['name'] = operation_type.sequence_id.next_by_id()
            else:
                vals['name'] = self.env['ir.sequence'].next_by_code('tpl.service.order') or 'New'
        
        return super(TPLServiceOrder, self).create(vals)
    
    # Action Methods
    def action_confirm(self):
        if not self.service_line_ids:
            raise UserError(_("Cannot confirm service order without any services."))
        self.write({'state': 'confirmed'})
    
    def action_assign(self, responsible_id):
        self.write({'state': 'assigned', 'responsible_id': responsible_id, 'assigned_date': fields.Datetime.now()})
    
    def action_start(self):
        self.write({'state': 'in_progress', 'date_start': fields.Datetime.now()})
    
    def action_done(self):
        # Mark all service lines as completed
        self.service_line_ids.action_mark_completed()
        self.write({'state': 'done', 'date_done': fields.Datetime.now()})
    
    def action_cancel(self):
        self.write({'state': 'cancel'})
    
    def action_reset(self):
        self.write({
            'state': 'draft', 
            'responsible_id': False, 
            'assigned_date': False, 
            'date_start': False, 
            'date_done': False
        })
        # Reset service line completion status
        self.service_line_ids.write({
            'is_completed': False,
            'date_completed': False
        })
    
    # Service Management
    def action_add_service(self):
        """Open wizard to add services"""
        return {
            'type': 'ir.actions.act_window',
            'name': _('Add Service'),
            'res_model': 'tpl.service.add.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': self.id},
        }
    
    # In tpl_service_order.py
    def action_generate_operations(self):
        """Generate operations from service lines"""
        for order in self:
            for line in order.service_line_ids:
                if line.service_category == 'storage':
                    # Create material handling operation
                    self.env['tpl.material.handling.operation'].create({
                        'service_order_id': order.id,
                        'service_line_id': line.id,
                        'job_id': order.job_id.id,
                        'service_id': line.service_type_id.product_id.id if line.service_type_id.product_id else False,
                        'quantity': line.quantity,
                        'volume_cbm': line.volume_cbm,
                        'date_planned': order.date_deadline,
                    })
                elif line.service_category == 'transport':
                    # Create clearing operation
                    self.env['tpl.clearing.forwarding.operation'].create({
                        'service_order_id': order.id,
                        'service_line_id': line.id,
                        'job_id': order.job_id.id,
                        'service_id': line.service_type_id.product_id.id if line.service_type_id.product_id else False,
                        'port_id': order.port_id.id if order.port_id else False,
                        'date_planned': order.date_deadline,
                    })
                    
    def action_view_service_lines(self):
        """View service lines in a separate window"""
        return {
            'type': 'ir.actions.act_window',
            'name': _('Service Lines'),
            'res_model': 'tpl.service.order.line',
            'view_mode': 'list,form',
            'domain': [('order_id', '=', self.id)],
            'context': {'default_order_id': self.id},
        }
    
    def action_view_material_operations(self):
        """View material handling operations for this order"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Material Handling Operations',
            'res_model': 'tpl.material.handling.operation',
            'view_mode': 'list,form',
            'domain': [('service_order_id', '=', self.id)],
            'context': {'default_service_order_id': self.id},
        }

    def action_view_clearing_operations(self):
        """View clearing operations for this order"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Clearing Operations',
            'res_model': 'tpl.clearing.forwarding.operation',
            'view_mode': 'list,form',
            'domain': [('service_order_id', '=', self.id)],
            'context': {'default_service_order_id': self.id},
        }
        
    # Helper Methods
    def get_services_by_category(self, category):
        """Get service lines filtered by category"""
        return self.service_line_ids.filtered(
            lambda line: line.service_category == category
        )
    
    def has_service_type(self, service_type_code):
        """Check if order has a specific service type"""
        return any(
            line.service_type_id.code == service_type_code 
            for line in self.service_line_ids
        )