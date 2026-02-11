from odoo import models, fields, api
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)

class SaleOrder(models.Model):
    _inherit = 'sale.order'

    tpl_job_ids = fields.One2many('tpl.job.order', 'sale_order_id', string='TPL Jobs')
    tpl_job_count = fields.Integer(string='TPL Jobs Count', compute='_compute_tpl_job_count')
    has_tpl_services = fields.Boolean(string='Has TPL Services', compute='_compute_has_tpl_services')
    physical_products_count = fields.Integer(
        string='Physical Products Count',
        compute='_compute_physical_products_count'
    )
    
    tpl_service_product_ids = fields.Many2many(
        'product.product',
        string='TPL Service Products',
        compute='_compute_tpl_service_products'
    )
    has_physical_products = fields.Boolean(
        string='Has Physical Products',
        compute='_compute_has_physical_products'
    )

    @api.depends('order_line.product_id')
    def _compute_has_tpl_services(self):
        """Check if order has TPL services"""
        for order in self:
            tpl_service_lines = order.order_line.filtered(
                lambda l: l.product_id.type == 'service' and
                self._is_tpl_service_product(l.product_id)
            )
            order.has_tpl_services = bool(tpl_service_lines)

    @api.depends('tpl_job_ids')
    def _compute_tpl_job_count(self):
        for order in self:
            order.tpl_job_count = len(order.tpl_job_ids)

    @api.depends('order_line.product_id')
    def _compute_physical_products_count(self):
        for order in self:
            physical_products = order.order_line.filtered(
                lambda l: l.product_id.type != 'service' and l.product_uom_qty > 0
            )
            order.physical_products_count = len(physical_products)

    @api.depends('order_line.product_id')
    def _compute_has_physical_products(self):
        for order in self:
            physical_products = order.order_line.filtered(
                lambda l: l.product_id.type != 'service' and l.product_uom_qty > 0
            )
            order.has_physical_products = bool(physical_products)

    @api.depends('order_line.product_id')
    def _compute_tpl_service_products(self):
        for order in self:
            tpl_services = order.order_line.filtered(
                lambda l: l.product_id.type == 'service' and
                self._is_tpl_service_product(l.product_id)
            ).mapped('product_id')
            order.tpl_service_product_ids = [(6, 0, tpl_services.ids)]

    def _is_tpl_service_product(self, product):
        """Check if product is a TPL service"""
        # Check product name, code, and categories for TPL indicators
        name = (product.name or '').lower()
        code = (product.default_code or '').lower()
        categories = ' '.join([cat.name.lower() for cat in product.categ_id])
        
        tpl_keywords = [
            'tpl', '3pl', 'logistic', 'warehouse', 'storage',
            'fulfillment', 'shipping', 'receiving', 'inbound',
            'outbound', 'delivery', 'handling', 'crossdock',
            'distribution', 'freight', 'transport',
            # Expanded keywords from the provided list
            'indoor', 'outdoor', 'open yard', 'cbm', 'sqm',
            'container destuffing', 'container stuffing', '20ft', '40ft',
            'vehicle', 'trip', 'piece picking', 'wrapping', 'strapping',
            'labeling', 'pallet', 'manual stencil', 'management fee',
            'physical count', 'inspections', 'freight forwarding',
            'customs clearance', 'vas', 'value added', 'yard'
        ]
        
        return any(keyword in name or keyword in code or keyword in categories
            for keyword in tpl_keywords)

    def action_view_tpl_jobs(self):
        """Action to view TPL Jobs linked to this Sale Order"""
        self.ensure_one()
        
        # Refresh the record to get the latest data
        self.env.cr.execute("SELECT 1 FROM tpl_job_order WHERE sale_order_id = %s", (self.id,))
        has_jobs = self.env.cr.fetchone()
        
        if not has_jobs:
            # Try to create the job if it doesn't exist but should
            if self.has_tpl_services:
                job = self._create_tpl_job_order()
                if isinstance(job, dict) and 'warning' in job:
                    raise UserError(job['warning']['message'])
                # Return action to view the created job
                return {
                    'name': 'TPL Job Order',
                    'type': 'ir.actions.act_window',
                    'res_model': 'tpl.job.order',
                    'view_mode': 'form',
                    'res_id': job.id,
                    'target': 'current',
                }
            else:
                raise UserError("No TPL Jobs found for this sale order.")
        
        action = self.env['ir.actions.actions']._for_xml_id('tpl_operations.action_tpl_job_order')
        
        action['domain'] = [('sale_order_id', '=', self.id)]
        action['context'] = {
            'default_sale_order_id': self.id,
            'search_default_sale_order_id': self.id,
            'create': False
        }
        
        if self.tpl_job_count == 1:
            action['views'] = [(self.env.ref('tpl_operations.view_tpl_job_order_form').id, 'form')]
            action['res_id'] = self.tpl_job_ids[0].id
        
        return action

    def action_fix_missing_tpl_job(self):
        """Manual action to fix missing TPL Job"""
        self.ensure_one()
        
        if self.tpl_job_ids:
            raise UserError("This sale order already has TPL Job(s).")
        
        if not self.has_tpl_services:
            raise UserError("This sale order doesn't contain TPL services.")
        
        job = self._create_tpl_job_order()
        
        if isinstance(job, dict) and 'warning' in job:
            raise UserError(job['warning']['message'])
        
        # Return action to view the created job
        return {
            'name': 'TPL Job Order',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.job.order',
            'view_mode': 'form',
            'res_id': job.id,
            'target': 'current',
        }
        
    def action_confirm(self):
        """Override confirm to schedule TPL Job Order creation after confirmation"""
        result = super(SaleOrder, self).action_confirm()
        
        # Schedule TPL job creation for after the transaction completes
        for order in self:
            if order.has_tpl_services and not order.tpl_job_ids:
                # Use post-commit to avoid transaction issues
                self._post_commit_create_tpl_job(order)
        
        return result

    def _post_commit_create_tpl_job(self, order):
        """Create TPL job after transaction commit"""
        @self.env.cr.postcommit.add
        def create_tpl_job():
            # Re-browse the record to ensure we have latest data
            fresh_order = self.env['sale.order'].browse(order.id)
            if fresh_order.exists() and fresh_order.has_tpl_services and not fresh_order.tpl_job_ids:
                try:
                    fresh_order._create_tpl_job_order()
                except Exception as e:
                    _logger.error("Failed to create TPL Job Order for Sale Order %s: %s", fresh_order.name, str(e))

    
    def _create_tpl_job_order(self):
        """Create TPL Job Order from sale order"""
        self.ensure_one()
        
        try:
            job_vals = {
                'client_id': self.partner_id.id,
                'sale_order_id': self.id,
            }
            
            tpl_job = self.env['tpl.job.order'].create(job_vals)
            _logger.info("Created TPL Job Order %s for Sale Order %s", tpl_job.name, self.name)
            
            # Create service orders for ALL TPL service lines
            tpl_service_lines = self.order_line.filtered(
                lambda l: l.product_id.type == 'service' and
                self._is_tpl_service_product(l.product_id)
            )
            
            if not tpl_service_lines:
                _logger.warning("No TPL service lines found for sale order %s", self.name)
                return tpl_job
            
            ServiceOrder = self.env['tpl.service.order']
            
            # Get or create a default service type
            default_service_type = self.env['tpl.service.type'].search([], limit=1)
            if not default_service_type:
                # Create a default service type if none exists
                default_service_type = self.env['tpl.service.type'].create({
                    'name': 'General Service',
                    'code': 'GEN'
                })
                _logger.info("Created default service type: %s", default_service_type.name)
            
            created_services = []
            for line in tpl_service_lines:
                _logger.info("Processing TPL service line: %s", line.product_id.name)
                
                # Find the service type from the product
                service_type = self.env['tpl.service.type'].search([
                    '|', ('product_id', '=', line.product_id.id),
                    ('name', 'ilike', line.product_id.name)
                ], limit=1)
                
                # Use default if no specific type found
                if not service_type:
                    service_type = default_service_type
                    _logger.info("Using default service type for product: %s", line.product_id.name)
                
                service_vals = {
                    'job_id': tpl_job.id,
                    'sale_line_id': line.id,
                    'instructions': line.name or f"Service for {line.product_id.name}",
                    'priority': '2',
                    'state': 'draft',
                    'service_type': service_type.id,  # This is the required field
                }
                
                # Set service-specific details based on type
                if service_type.category == 'material_handling':
                    # Try to find matching material handling service
                    material_service = self.env['tpl.material.handling.service'].search([
                        ('name', 'ilike', service_type.name)
                    ], limit=1)
                    if material_service:
                        service_vals['material_service_id'] = material_service.id
                
                elif service_type.category == 'clearing_forwarding':
                    # Try to find matching clearing service
                    clearing_service = self.env['tpl.clearing.forwarding.service'].search([
                        ('name', 'ilike', service_type.name)
                    ], limit=1)
                    if clearing_service:
                        service_vals['clearing_service_id'] = clearing_service.id
                
                # Create the service order
                service_order = ServiceOrder.create(service_vals)
                created_services.append(service_order.id)
                _logger.info("Created service order: %s", service_order.name)
            
            _logger.info("Created %d service orders for TPL Job %s", len(created_services), tpl_job.name)
            return tpl_job
            
        except Exception as e:
            _logger.error("Failed to create TPL Job Order for Sale Order %s: %s", self.name, str(e))
            # Don't block the sale order confirmation, just log the error
            message = f"Warning: Could not create TPL Job Order automatically. Error: {str(e)}"
            return {
                'warning': {
                    'title': 'TPL Job Creation Failed',
                    'message': message
                }
            }        
    def _get_service_type_from_product(self, product):
        """Map product to service type with improved logic"""
        service_mapping = {
            # Inbound services
            'unload': 'unloading', 'receive': 'unloading', 'inbound': 'unloading',
            'receiving': 'unloading', 'unloading': 'unloading',
            # Outbound services
            'ship': 'loading', 'deliver': 'loading', 'outbound': 'loading',
            'shipping': 'loading', 'delivery': 'loading', 'dispatch': 'loading',
            # Storage services
            'storage': 'storage', 'warehouse': 'storage', 'holding': 'storage',
            'stock': 'storage', 'inventory': 'storage',
            # Value-added services
            'label': 'packing', 'relabel': 'packing', 'repack': 'packing',
            'upcode': 'packing', 'packaging': 'packing',
            # Quality services
            'inspect': 'inspection', 'quality': 'inspection',
            'qc': 'inspection', 'check': 'inspection',
            # Customs services
            'custom': 'customs_clearance', 'clearance': 'customs_clearance',
            'duty': 'customs_clearance', 'import': 'customs_clearance',
            'export': 'customs_clearance',
            # Documentation services
            'document': 'documentation', 'doc': 'documentation',
            # Freight services
            'freight': 'freight_forwarding', 'forward': 'freight_forwarding',
            # Insurance services
            'insurance': 'insurance', 'insure': 'insurance'
        }
        
        # Check all relevant fields
        search_text = ' '.join([
            product.default_code or '',
            product.name or '',
            product.categ_id.name or ''
        ]).lower()
        
        for keyword, service_type in service_mapping.items():
            if keyword in search_text:
                return service_type
        
        # Default based on common patterns
        if any(word in search_text for word in ['store', 'stock', 'hold']):
            return 'storage'
        elif any(word in search_text for word in ['ship', 'deliver', 'send']):
            return 'loading'
        elif any(word in search_text for word in ['receive', 'unload', 'inbound']):
            return 'unloading'
        else:
            return 'other'

    def action_create_tpl_job(self):
        """Manual action to create TPL Job Order"""
        self.ensure_one()
        
        if self.tpl_job_ids:
            raise UserError("This sale order already has TPL Job(s) created.")
        
        if not self.has_tpl_services:
            raise UserError("This sale order doesn't contain TPL services. Only orders with TPL service products can have TPL Jobs.")
        
        job = self._create_tpl_job_order()
        
        if isinstance(job, dict) and 'warning' in job:
            # If creation failed with warning, show it to user
            raise UserError(job['warning']['message'])
        
        # Return action to view the created job
        return {
            'name': 'TPL Job Order',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.job.order',
            'view_mode': 'form',
            'res_id': job.id,
            'target': 'current',
            'context': {'form_view_initial_mode': 'edit'}
        }

    # @api.onchange('order_line')
    # def _onchange_order_line_detect_tpl(self):
        
        # for order in self:
            # if order.has_tpl_services and not order.tpl_job_ids:
                # return {
                    # 'warning': {
                        # 'title': 'TPL Services Detected',
                        # 'message': 'This order contains TPL services. A TPL Job Order will be automatically created when you confirm the sale order.'
                    # }
                # }

    def write(self, vals):
        """Handle TPL job updates when sale order changes"""
        result = super(SaleOrder, self).write(vals)
        
        # If sale order is cancelled, cancel related TPL jobs
        if 'state' in vals and vals['state'] == 'cancel':
            for order in self:
                if order.tpl_job_ids:
                    order.tpl_job_ids.write({'state': 'cancel'})
        
        return result

    def unlink(self):
        """Prevent deletion if TPL jobs exist"""
        for order in self:
            if order.tpl_job_ids:
                raise UserError("You cannot delete a sale order that has TPL Jobs. Please cancel the TPL Jobs first.")
        return super(SaleOrder, self).unlink()

    def _get_physical_products(self):
        """Get physical products from sale order (non-services)"""
        return self.order_line.filtered(
            lambda l: l.product_id.type != 'service' and l.product_uom_qty > 0
        )

    def has_physical_products(self):
        """Check if sale order has physical products for inbound/outbound operations"""
        return bool(self._get_physical_products())

    def get_physical_products_summary(self):
        """Get summary of physical products for reporting"""
        products = self._get_physical_products()
        return {
            'total_lines': len(products),
            'total_quantity': sum(products.mapped('product_uom_qty')),
            'products': [{
                'name': line.product_id.name,
                'quantity': line.product_uom_qty,
                'uom': line.product_uom.name
            } for line in products]
        }