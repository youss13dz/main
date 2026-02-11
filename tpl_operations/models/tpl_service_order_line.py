# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
import logging

_logger = logging.getLogger(__name__)

class TPLServiceOrderLine(models.Model):
    _name = 'tpl.service.order.line'
    _description = 'TPL Service Order Line'
    _order = 'order_id, sequence, id'
    
    order_id = fields.Many2one('tpl.service.order', string='Service Order', 
                              required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(string='Sequence', default=10)
    
    # Service Type Information - Full hierarchy accessible
    service_type_id = fields.Many2one('tpl.service.type', string='Service Type', 
                                     required=True, domain="[('active', '=', True)]")
    
    # Hierarchical fields (all related for easy access)
    service_category_id = fields.Many2one(
        'tpl.service.category',
        string='Service Category',
        related='service_type_id.service_category_id',
        store=True,
        readonly=True
    )
    
    operation_type_id = fields.Many2one(
        'tpl.operation.type',
        string='Operation Type',
        related='service_type_id.operation_type_id',
        store=True,
        readonly=True
    )
    
    service_class = fields.Selection(
        related='service_type_id.service_class',
        string='Service Class',
        store=True,
        readonly=True
    )
    
    # Product Information (for invoicing)
    product_id = fields.Many2one(
        'product.product',
        string='Product',
        related='service_type_id.product_id',
        store=True,
        readonly=True
    )
    
    product_category_id = fields.Many2one(
        'product.category',
        string='Product Category',
        related='service_type_id.product_category_id',
        store=True,
        readonly=True
    )
    
    # Quantity & Pricing
    quantity = fields.Float(string='Quantity', default=1.0, required=True)
    pricing_unit = fields.Selection(
        related='service_type_id.pricing_unit', 
        string='Billing Unit', 
        readonly=True,
        store=True
    )
    unit_price = fields.Float(string='Unit Price (AED)', digits=(16, 2), required=True)
    total_price = fields.Float(string='Total Price (AED)', digits=(16, 2), 
                              compute='_compute_total_price', store=True)
    
    # Service-specific Details
    volume_cbm = fields.Float(string='Volume (CBM)', digits=(16, 3), 
                             help='Volume in cubic meters')
    weight_kg = fields.Float(string='Weight (KG)', digits=(16, 2),
                           help='Weight in kilograms')
    duration_days = fields.Float(string='Duration (Days)', digits=(16, 2))
    duration_hours = fields.Float(string='Duration (Hours)', digits=(16, 2))
    
    # Container Information
    container_size = fields.Selection([
        ('20ft', '20FT'),
        ('40ft', '40FT'),
    ], string='Container Size')
    container_number = fields.Char(string='Container Number')
    
    # Storage Information
    storage_condition = fields.Selection(
        related='service_type_id.storage_condition',
        string='Storage Condition',
        readonly=True
    )
    
    # Status
    state = fields.Selection(related='order_id.state', string='Status', store=True, readonly=True)
    is_completed = fields.Boolean(string='Completed', default=False)
    date_completed = fields.Datetime(string='Completion Date')
    
    # Additional Details
    notes = fields.Text(string='Line Notes')
    
    # Display Name
    display_name = fields.Char(
        string='Description', 
        compute='_compute_display_name',
        store=True
    )
    
    @api.depends('quantity', 'unit_price')
    def _compute_total_price(self):
        for line in self:
            line.total_price = line.quantity * line.unit_price
    
    @api.depends('service_type_id', 'quantity', 'pricing_unit')
    def _compute_display_name(self):
        for line in self:
            if line.service_type_id:
                name = f"{line.service_type_id.name}"
                if line.quantity != 1:
                    qty_str = f"{line.quantity:g}" if line.quantity == int(line.quantity) else f"{line.quantity}"
                    name += f" ({qty_str} {line.pricing_unit})"
                line.display_name = name
            else:
                line.display_name = "Service Line"
    
    @api.onchange('service_type_id')
    def _onchange_service_type(self):
        """Set default values when service type changes"""
        if self.service_type_id:
            self.unit_price = self.service_type_id.standard_rate
            
            # Set container size if applicable
            if self.service_type_id.container_size != 'na':
                self.container_size = self.service_type_id.container_size
            
            # Apply minimum quantity
            if self.quantity < self.service_type_id.min_quantity:
                self.quantity = self.service_type_id.min_quantity
    
    @api.constrains('quantity')
    def _check_minimum_quantity(self):
        """Validate minimum quantity on save"""
        for line in self:
            if line.service_type_id and line.quantity < line.service_type_id.min_quantity:
                raise ValidationError(_(
                    "Quantity for %(service)s must be at least %(min_qty)s %(unit)s",
                    service=line.service_type_id.name,
                    min_qty=line.service_type_id.min_quantity,
                    unit=line.service_type_id.pricing_unit
                ))
            
            # Check maximum quantity if set
            if line.service_type_id.max_quantity > 0 and \
               line.quantity > line.service_type_id.max_quantity:
                raise ValidationError(_(
                    "Quantity for %(service)s cannot exceed %(max_qty)s %(unit)s",
                    service=line.service_type_id.name,
                    max_qty=line.service_type_id.max_quantity,
                    unit=line.service_type_id.pricing_unit
                ))
    
    @api.constrains('volume_cbm')
    def _check_volume_required(self):
        """Validate volume is provided when required"""
        for line in self:
            if line.service_type_id.requires_volume and not line.volume_cbm:
                raise ValidationError(_(
                    "Volume (CBM) is required for service: %s",
                    line.service_type_id.name
                ))
    
    @api.constrains('weight_kg')
    def _check_weight_required(self):
        """Validate weight is provided when required"""
        for line in self:
            if line.service_type_id.requires_weight and not line.weight_kg:
                raise ValidationError(_(
                    "Weight (KG) is required for service: %s",
                    line.service_type_id.name
                ))
    
    def action_mark_completed(self):
        """Mark this service line as completed"""
        self.write({
            'is_completed': True,
            'date_completed': fields.Datetime.now()
        })
    
    def action_open_product(self):
        """Open linked product form"""
        self.ensure_one()
        if self.product_id:
            return {
                'type': 'ir.actions.act_window',
                'name': _('Service Product'),
                'res_model': 'product.product',
                'res_id': self.product_id.id,
                'view_mode': 'form',
            }