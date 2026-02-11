# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
import logging

_logger = logging.getLogger(__name__)

class TPLServiceType(models.Model):
    _name = 'tpl.service.type'
    _description = 'TPL Service Type Catalog'
    _order = 'service_category_id, sequence, name'
    _rec_name = 'display_name'
    
    name = fields.Char(string='Service Name', required=True, translate=True)
    code = fields.Char(string='Service Code', required=True)
    sequence = fields.Integer(string='Sequence', default=10)
    
    # Hierarchical links
    service_category_id = fields.Many2one(
        'tpl.service.category',
        string='Service Category',
        required=True,
        ondelete='cascade',
        index=True
    )
    
    operation_type_id = fields.Many2one(
        'tpl.operation.type',
        string='Operation Type',
        related='service_category_id.operation_type_id',
        store=True,
        readonly=True,
        index=True
    )
    
    # Product Integration - Created automatically as Service Product
    product_id = fields.Many2one(
        'product.product',
        string='Linked Product',
        readonly=True,
        copy=False,
        help="Automatically created service product"
    )
    
    # Product Category (inherited through hierarchy)
    product_category_id = fields.Many2one(
        'product.category',
        string='Product Category',
        related='service_category_id.product_category_id',
        store=True,
        readonly=True
    )
    
    # Service Classification (Detailed categorization)
    service_class = fields.Selection([
        ('storage_indoor', 'Storage - Indoor'),
        ('storage_outdoor', 'Storage - Outdoor'),
        ('inbound_processing', 'Inbound Processing'),
        ('outbound_processing', 'Outbound Processing'),
        ('handling', 'Material Handling'),
        ('packaging', 'Packaging Services'),
        ('labeling', 'Labeling'),
        ('wrapping', 'Wrapping'),
        ('strapping', 'Strapping'),
        ('inspection', 'Inspections'),
        ('clearance', 'Customs Clearance'),
        ('freight', 'Freight Forwarding'),
        ('management', 'Management Fee'),
        ('other', 'Other Services'),
    ], string='Service Class', required=True, default='other')
    
    # Pricing Configuration
    pricing_unit = fields.Selection([
        ('cbm_day', 'CBM per Day'),
        ('cbm', 'CBM (One-time)'),
        ('ctn', 'Container'),
        ('pallet', 'Pallet'),
        ('piece', 'Piece'),
        ('kg', 'Kilogram'),
        ('trip', 'Trip'),
        ('hour', 'Hour'),
        ('day', 'Day'),
        ('month', 'Month'),
        ('quote', 'Quote Based'),
        ('fixed', 'Fixed Price'),
    ], string='Billing Unit', required=True, default='cbm')
    
    standard_rate = fields.Float(string='Standard Rate (AED)', digits=(16, 2), default=0.0)
    min_quantity = fields.Float(string='Minimum Quantity', default=1.0)
    max_quantity = fields.Float(string='Maximum Quantity', default=0.0, help="0 = No limit")
    
    # Service Specifications
    container_size = fields.Selection([
        ('20ft', '20FT Container'),
        ('40ft', '40FT Container'),
        ('any', 'Any Size'),
        ('na', 'Not Applicable'),
    ], string='Container Size', default='na')
    
    storage_condition = fields.Selection([
        ('ambient', 'Ambient'),
        ('climate_controlled', 'Climate Controlled'),
        ('refrigerated', 'Refrigerated'),
        ('frozen', 'Frozen'),
        ('hazardous', 'Hazardous'),
        ('na', 'Not Applicable'),
    ], string='Storage Condition', default='na')
    
    is_hazardous = fields.Boolean(string='Hazardous Goods Service', 
                                 compute='_compute_hazardous', store=True)
    
    # Operational Requirements
    requires_volume = fields.Boolean(string='Requires Volume (CBM)', default=False)
    requires_weight = fields.Boolean(string='Requires Weight', default=False)
    requires_duration = fields.Boolean(string='Requires Duration', default=False)
    requires_container_info = fields.Boolean(string='Requires Container Information', default=False)
    requires_lot_serial = fields.Boolean(string='Requires Lot/Serial Numbers', default=False)
    
    # Display
    display_name = fields.Char(
        string='Display Name',
        compute='_compute_display_name',
        store=True
    )
    
    # Status
    active = fields.Boolean(string='Active', default=True)
    
    # Statistics
    service_order_count = fields.Integer(
        string='Service Orders',
        compute='_compute_service_order_count',
        store=False
    )
    
    _sql_constraints = [
        ('code_uniq', 'unique(code, company_id)', 'Service code must be unique per company!'),
    ]
    
    # Company (inherited)
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        related='service_category_id.company_id',
        store=True,
        readonly=True
    )
    
    @api.depends('service_category_id', 'name')
    def _compute_display_name(self):
        for service in self:
            if service.service_category_id:
                service.display_name = f"{service.service_category_id.display_name} - {service.name}"
            else:
                service.display_name = service.name
    
    @api.depends('storage_condition')
    def _compute_hazardous(self):
        for service in self:
            service.is_hazardous = (service.storage_condition == 'hazardous')
    
    def _compute_service_order_count(self):
        for service in self:
            service.service_order_count = self.env['tpl.service.order.line'].search_count([
                ('service_type_id', '=', service.id)
            ])
    
    @api.model
    def create(self, vals):
        """Create service type with associated product"""
        # Auto-generate code if not provided
        if not vals.get('code'):
            name = vals.get('name', 'Service')
            code = name.lower().replace(' ', '_').replace('-', '_')[:20]
            vals['code'] = code
        
        service = super(TPLServiceType, self).create(vals)
        
        # Create product for this service
        if not service.product_id:
            product = service._create_service_product()
            service.write({'product_id': product.id})
        
        return service
    
    def _create_service_product(self):
        """Create service product for this service type"""
        self.ensure_one()
        
        # Get or create product category
        product_category = self.service_category_id.product_category_id
        if not product_category:
            raise UserError(_(
                "Service Category '%s' does not have a linked product category. "
                "Please save the service category first." % self.service_category_id.name
            ))
        
        # Get UOM for service
        uom = self._get_service_uom()
        
        # Create product as Service type
        return self.env['product.product'].create({
            'name': f"{self.display_name}",
            'default_code': self.code,
            'barcode': self.code,
            'categ_id': product_category.id,
            'type': 'service',  # Service product type
            'uom_id': uom.id,
            'uom_po_id': uom.id,
            'list_price': self.standard_rate,
            'standard_price': 0.0,  # No cost for services typically
            'description': self.description or self.name,
            'service_tracking': 'no',  # No tracking needed
            'sale_ok': True,
            'purchase_ok': False,
            'company_id': self.company_id.id,
        })
    
    def _get_service_uom(self):
        """Get appropriate UOM based on pricing unit"""
        self.ensure_one()
        uom_map = {
            'cbm_day': self.env.ref('uom.product_uom_cubic_meter', raise_if_not_found=False),
            'cbm': self.env.ref('uom.product_uom_cubic_meter', raise_if_not_found=False),
            'ctn': self.env.ref('uom.product_uom_unit', raise_if_not_found=False),
            'pallet': self.env.ref('uom.product_uom_unit', raise_if_not_found=False),
            'piece': self.env.ref('uom.product_uom_unit', raise_if_not_found=False),
            'kg': self.env.ref('uom.product_uom_kgm', raise_if_not_found=False),
            'trip': self.env.ref('uom.product_uom_unit', raise_if_not_found=False),
            'hour': self.env.ref('uom.product_uom_hour', raise_if_not_found=False),
            'day': self.env.ref('uom.product_uom_day', raise_if_not_found=False),
            'month': self.env.ref('uom.product_uom_month', raise_if_not_found=False),
        }
        
        uom = uom_map.get(self.pricing_unit)
        if not uom:
            # Default to Unit
            uom = self.env.ref('uom.product_uom_unit')
        
        return uom
    
    def write(self, vals):
        """Update associated product if needed"""
        result = super(TPLServiceType, self).write(vals)
        
        # Update product if relevant fields change
        product_vals = {}
        if 'name' in vals:
            product_vals['name'] = self.display_name
        if 'code' in vals:
            product_vals['default_code'] = vals['code']
            product_vals['barcode'] = vals['code']
        if 'standard_rate' in vals:
            product_vals['list_price'] = vals['standard_rate']
        
        if product_vals and self.product_id:
            self.product_id.write(product_vals)
        
        return result
    
    def unlink(self):
        """Prevent deletion if used in service orders"""
        for service in self:
            if service.service_order_count > 0:
                raise UserError(_(
                    "Cannot delete service type '%s' because it has been used in %d service orders. "
                    "Archive it instead." % (service.name, service.service_order_count)
                ))
        
        # Store products for cleanup
        products = self.mapped('product_id')
        
        result = super(TPLServiceType, self).unlink()
        
        # Option: Uncomment to auto-delete products
        # if products:
        #     products.unlink()
        
        return result
    
    def action_view_products(self):
        """View linked product"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Service Product'),
            'res_model': 'product.product',
            'res_id': self.product_id.id,
            'view_mode': 'form',
        }
    
    def action_archive(self):
        """Archive and also archive product"""
        result = super(TPLServiceType, self).action_archive()
        if self.product_id:
            self.product_id.action_archive()
        return result
    
    def action_unarchive(self):
        """Unarchive and also unarchive product"""
        result = super(TPLServiceType, self).action_unarchive()
        if self.product_id:
            self.product_id.action_unarchive()
        return result