from odoo import models, fields, api, _
from datetime import date, datetime, timedelta
from dateutil.relativedelta import relativedelta
from odoo.tools import float_round
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)

class TPLJobOrder(models.Model):
    _name = 'tpl.job.order'
    _description = 'TPL Job Order'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(string='Job Reference', required=True, copy=False, readonly=True, default=lambda self: 'New')
    client_id = fields.Many2one('res.partner', string='Client', required=True, tracking=True)
    sale_order_id = fields.Many2one('sale.order', string='Source Sales Order', ondelete='set null')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('in_progress', 'In Progress'),
        ('done', 'Done'),
        ('cancel', 'Cancelled')
    ], string='Status', default='draft', tracking=True)
    
    service_order_ids = fields.One2many('tpl.service.order', 'job_id', string='Service Orders')
    inbound_order_ids = fields.One2many('tpl.inbound.order', 'job_id', string='Inbound Orders')
    outbound_order_ids = fields.One2many('tpl.outbound.order', 'job_id', string='Outbound Orders')
    
    inbound_transfer_ids = fields.One2many('stock.picking', 'tpl_job_id',
        string='Inbound Transfers',
        domain=[('picking_type_code', '=', 'incoming')]
    )
    outbound_transfer_ids = fields.One2many('stock.picking', 'tpl_job_id',
        string='Outbound Transfers',
        domain=[('picking_type_code', '=', 'outgoing')]
    )
    
    wh_in_count = fields.Integer(string='# of WH/In Transactions', compute='_compute_wh_movements', store=True)
    wh_out_count = fields.Integer(string='# of WH/Out Transactions', compute='_compute_wh_movements', store=True)
    total_wh_operations = fields.Integer(string='Total WH Operations', compute='_compute_wh_movements', store=True)
    invoice_line_ids = fields.One2many('account.move.line', 'tpl_job_id', string='Related Invoice Lines')
    last_storage_invoice_date = fields.Date(string='Last Storage Billing Date')
    inbound_transfer_count = fields.Integer(string='Inbound Transfers Count', compute='_compute_inbound_transfer_count')
    inbound_order_count = fields.Integer(string='Inbound Orders Count', compute='_compute_order_counts')
    outbound_order_count = fields.Integer(string='Outbound Orders Count', compute='_compute_order_counts')
    
    # New fields for storage calculation
    storage_rate_id = fields.Many2one('tpl.storage.rate', string='Storage Rate')
    estimated_storage_days = fields.Float(string='Estimated Storage Days', compute='_compute_estimated_storage_days', store=True)
    estimated_storage_cost = fields.Float(string='Estimated Storage Cost', compute='_compute_estimated_storage_cost', store=True)
    # In models/tpl_models.py, in the TPLJobOrder class
    draft_service_count = fields.Integer(compute='_compute_operation_counts', store=True)
    draft_inbound_count = fields.Integer(compute='_compute_operation_counts', store=True)
    draft_outbound_count = fields.Integer(compute='_compute_operation_counts', store=True)
    # Add more fields for other states as needed

    @api.depends('service_order_ids.state', 'inbound_order_ids.state', 'outbound_order_ids.state')
    def _compute_operation_counts(self):
        for job in self:
            try:
                # Use with_prefetch to avoid flush issues
                service_orders = job.service_order_ids.with_prefetch(self.ids)
                inbound_orders = job.inbound_order_ids.with_prefetch(self.ids)
                outbound_orders = job.outbound_order_ids.with_prefetch(self.ids)
                
                job.draft_service_count = len(service_orders.filtered(lambda s: s.state == 'draft'))
                job.draft_inbound_count = len(inbound_orders.filtered(lambda o: o.state == 'draft'))
                job.draft_outbound_count = len(outbound_orders.filtered(lambda o: o.state == 'draft'))
            except Exception as e:
                _logger.error("Error computing operation counts for job %s: %s", job.id, str(e))
                # Set safe defaults in case of error
                job.draft_service_count = 0
                job.draft_inbound_count = 0
                job.draft_outbound_count = 0

    @api.depends('inbound_transfer_ids')
    def _compute_inbound_transfer_count(self):
        for job in self:
            job.inbound_transfer_count = len(job.inbound_transfer_ids)

    @api.depends('inbound_order_ids', 'outbound_order_ids')
    def _compute_order_counts(self):
        for job in self:
            job.inbound_order_count = len(job.inbound_order_ids)
            job.outbound_order_count = len(job.outbound_order_ids)

    @api.depends('inbound_transfer_ids', 'inbound_transfer_ids.state',
        'outbound_transfer_ids', 'outbound_transfer_ids.state')
    def _compute_wh_movements(self):
        """Count validated transfers instead of complex move filtering"""
        for job in self:
            job.wh_in_count = len(job.inbound_transfer_ids.filtered(lambda p: p.state == 'done'))
            job.wh_out_count = len(job.outbound_transfer_ids.filtered(lambda p: p.state == 'done'))
            job.total_wh_operations = job.wh_in_count + job.wh_out_count

    

    @api.depends('inbound_transfer_ids.state', 'inbound_transfer_ids.date_done',
             'outbound_transfer_ids.state', 'outbound_transfer_ids.date_done')
    def _compute_estimated_storage_days(self):
        for job in self:
            inbound_dates = job.inbound_transfer_ids.filtered(lambda p: p.state == 'done').mapped('date_done')
            outbound_dates = job.outbound_transfer_ids.filtered(lambda p: p.state == 'done').mapped('date_done')

            _logger.info("[STORAGE] Job %s inbound=%s | outbound=%s", job.name, inbound_dates, outbound_dates)

            if inbound_dates:
                min_in = min(inbound_dates).date()
                if outbound_dates:
                    max_out = max(outbound_dates).date()
                else:
                    max_out = fields.Date.today()  # fallback si pas encore outbound

                duration = (max_out - min_in).days or 0

                # ✅ Calcul des quantités restantes en stock (entrées - sorties)
                qty_in = sum(m.quantity for m in job.inbound_transfer_ids.mapped('move_ids_without_package') if m.state == 'done')
                qty_out = sum(m.quantity for m in job.outbound_transfer_ids.mapped('move_ids_without_package') if m.state == 'done')
                qty_remaining = max(qty_in - qty_out, 0)

                # ✅ Surface occupée = quantité restante × volume produit
                surface_area = 0
                for move in job.inbound_transfer_ids.mapped('move_ids_without_package'):
                    if move.state == 'done' and move.product_id.volume:
                        product_qty_in = move.quantity
                        product_qty_out = sum(mo.quantity for mo in job.outbound_transfer_ids.mapped('move_ids_without_package') if mo.product_id == move.product_id and mo.state == 'done')
                        remaining = max(product_qty_in - product_qty_out, 0)
                        subtotal = remaining * move.product_id.volume
                        surface_area += subtotal
                        _logger.info(
                            "[STORAGE] Job %s → product=%s | in=%s | out=%s | remaining=%s | vol=%s | subtotal=%s",
                            job.name, move.product_id.display_name, product_qty_in, product_qty_out, remaining, move.product_id.volume, subtotal
                        )

                storage_value = duration * surface_area
                job.estimated_storage_days = storage_value

                _logger.info(
                    "[STORAGE] Job %s → min_in=%s | max_out=%s | days=%s | remaining_qty=%s | surface_area=%s | total=%s",
                    job.name, min_in, max_out, duration, qty_remaining, surface_area, storage_value
                )
            else:
                job.estimated_storage_days = 0
                _logger.warning("[STORAGE] Job %s → pas d'inbound, storage=0", job.name)



    @api.depends('estimated_storage_days', 'storage_rate_id')
    def _compute_estimated_storage_cost(self):
        for job in self:
            if job.storage_rate_id and job.estimated_storage_days > 0:
                job.estimated_storage_cost = job.estimated_storage_days * job.storage_rate_id.rate
            else:
                job.estimated_storage_cost = 0.0

    @api.model
    def create(self, vals):
        if vals.get('name', 'New') == 'New':
            vals['name'] = self.env['ir.sequence'].next_by_code('tpl.job.order') or 'New'
        
        # Create the job order first
        job = super(TPLJobOrder, self).create(vals)
        
        # Create initial inbound order if we have a sale order
        if job.sale_order_id:
            job._create_initial_inbound_order()
        
        return job

    def _create_initial_inbound_order(self):
        """Create initial inbound order for the job order"""
        # Get products from the sale order that are not services
        product_lines = self.sale_order_id.order_line.filtered(
            lambda l: l.product_id.type != 'service' and l.product_uom_qty > 0
        )
        
        if not product_lines:
            _logger.info("No products found in sale order for inbound order")
            return False
        
        # Create order lines
        order_lines = []
        for line in product_lines:
            order_lines.append((0, 0, {
                'product_id': line.product_id.id,
                'product_uom_id': line.product_uom.id,
                'quantity': line.product_uom_qty,
                'description': line.name,
            }))
        
        # Create the inbound order
        inbound_order_vals = {
            'job_id': self.id,
            'order_line_ids': order_lines,
        }
        
        inbound_order = self.env['tpl.inbound.order'].create(inbound_order_vals)
        _logger.info("Created inbound order %s for job order %s", inbound_order.name, self.name)
        
        return inbound_order

    def action_create_inbound_order(self):
        """Action to manually create an inbound order"""
        self.ensure_one()
        
        inbound_order = self._create_initial_inbound_order()
        
        if inbound_order:
            # Return action to view the created order
            return {
                'name': 'Inbound Order',
                'type': 'ir.actions.act_window',
                'res_model': 'tpl.inbound.order',
                'view_mode': 'form',
                'res_id': inbound_order.id,
                'target': 'current',
            }
        else:
            raise UserError("No products found to create inbound order.")

    def action_view_inbound_orders(self):
        """Action to view inbound orders linked to this job"""
        self.ensure_one()
        
        action = self.env['ir.actions.actions']._for_xml_id('tpl_operations.action_tpl_inbound_order')
        
        action['domain'] = [('job_id', '=', self.id)]
        action['context'] = {
            'default_job_id': self.id,
            'search_default_job_id': self.id,
        }
        
        return action

    def action_view_outbound_orders(self):
        """Action to view inbound transfers linked to this job"""
        self.ensure_one()
        
        action = self.env['ir.actions.actions']._for_xml_id('stock.action_picking_tree_all')
        
        action['domain'] = [
            ('id', 'in', self.outbound_transfer_ids.ids),
            ('picking_type_code', '=', 'outgoing')
        ]
        action['context'] = {
            'default_tpl_job_id': self.id,
            'default_picking_type_code': 'outgoing',
            'create': False
        }
        
        return action

    def action_view_inbound_transfers(self):
        """Action to view inbound transfers linked to this job"""
        self.ensure_one()
        
        action = self.env['ir.actions.actions']._for_xml_id('stock.action_picking_tree_all')
        
        action['domain'] = [
            ('id', 'in', self.inbound_transfer_ids.ids),
            ('picking_type_code', '=', 'incoming')
        ]
        action['context'] = {
            'default_tpl_job_id': self.id,
            'default_picking_type_code': 'incoming',
            'create': False
        }
        
        return action
        
    def action_view_outbound_transfers(self):
        """Action to view inbound transfers linked to this job"""
        self.ensure_one()
        
        action = self.env['ir.actions.actions']._for_xml_id('stock.action_picking_tree_all')
        
        action['domain'] = [
            ('id', 'in', self.outbound_transfer_ids.ids),
            ('picking_type_code', '=', 'outgoing')
        ]
        action['context'] = {
            'default_tpl_job_id': self.id,
            'default_picking_type_code': 'outgoing',
            'create': False
        }
        
        return action    

    def action_confirm(self):
        """Start Job: create an empty inbound order automatically"""
        for job in self:
            if job.state != "draft":
                raise UserError(_("You can only start a job from Draft state."))
            
            # Create empty inbound order linked to job
            inbound = self.env["tpl.inbound.order"].create({
                "partner_id": job.client_id.id,
                "job_id": job.id,
            })
            
            job.state = "in_progress"

    def action_done(self):
        self.write({'state': 'done'})

    def _get_unbilled_periods(self, service_order_id, start_date, end_date):
        """Calculate unbilled periods for a service order"""
        billed_periods = self.env['tpl.billing.tracker'].search([
            ('service_order_id', '=', service_order_id),
            ('job_id', '=', self.id)
        ])
         
        unbilled_periods = []
        # start_date normalization
        if isinstance(start_date, date):
            current_start = start_date
        elif isinstance(start_date, str):
            current_start = datetime.strptime(start_date, '%Y-%m-%d').date()
        else:
            raise ValueError("Unsupported type for start_date: %s" % type(start_date))
       # end_date normalization
        if isinstance(end_date, date):
            current_end = end_date
        elif isinstance(end_date, str):
            current_end = datetime.strptime(end_date, '%Y-%m-%d').date()
        else:
            raise ValueError("Unsupported type for end_date: %s" % type(end_date))
        
        # If no billed periods, the entire period is unbilled
        if not billed_periods:
            return [(current_start, current_end)]
        
        # Sort billed periods by start date
        billed_periods = billed_periods.sorted(key=lambda r: r.start_date)
        
        # Find gaps between billed periods
        for billed in billed_periods:
            if billed.start_date > current_start:
                # There's a gap before this billed period
                gap_end = billed.start_date - relativedelta(days=1)
                if gap_end >= current_start:
                    unbilled_periods.append((current_start, gap_end))
            
            # Update current_start to after this billed period
            current_start = billed.end_date + relativedelta(days=1)
            if current_start > current_end:
                break
        
        # Check if there's an unbilled period after the last billed period
        if current_start <= current_end:
            unbilled_periods.append((current_start, current_end))
        
        return unbilled_periods

    def action_create_invoice(self, start_date, end_date, service_order_ids=None, bill_unbilled_only=True):
        """Create invoice for a given billing period with service selection"""
        self.ensure_one()
        
        _logger.info("[INVOICE] Starting invoice creation for Job %s, Period: %s → %s, Services: %s",
            self.name, start_date, end_date, service_order_ids)
        
        if not self.sale_order_id:
            raise UserError("No sales order linked to this job.")
        
        # Convert string dates to date objects if needed
        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        if isinstance(end_date, str):
            end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        
        # Filter service lines based on selection
        service_lines = self.sale_order_id.order_line.filtered(
            lambda l: l.product_id.type == 'service'
        )
        
        if service_order_ids:
            selected_services = self.env['tpl.service.order'].browse(service_order_ids)
            service_lines = service_lines.filtered(
                lambda l: l.id in selected_services.mapped('sale_line_id').ids
            )
        
        invoice_lines = []
        for line in service_lines:
            _logger.info("[INVOICE] Checking service line: %s (Product: %s)", 
                         line.name, line.product_id.display_name)
            
            if bill_unbilled_only:
                # Find the service order for this line
                service_order = self.env['tpl.service.order'].search([
                    ('sale_line_id', '=', line.id),
                    ('job_id', '=', self.id)
                ], limit=1)
                
                if service_order:
                    unbilled_periods = self._get_unbilled_periods(service_order.id, start_date, end_date)
                    
                    for period_start, period_end in unbilled_periods:
                        qty, uom_id = self._get_quantity_and_uom_for_product(
                            line.product_id, line, period_start, period_end
                        )
                        
                        if qty > 0:
                            invoice_lines.append((0, 0, {
                                'product_id': line.product_id.id,
                                'name': f"{line.product_id.name} - Job {self.name} ({period_start} → {period_end})",
                                'quantity': qty,
                                'product_uom_id': uom_id,
                                'price_unit': line.price_unit,
                                'tpl_job_id': self.id,
                                'account_id': line.product_id.property_account_income_id.id or
                                             line.product_id.categ_id.property_account_income_categ_id.id,
                                'tax_ids': [(6, 0, line.tax_id.ids)],
                            }))
            else:
                # Bill the entire period without checking for previous billing
                qty, uom_id = self._get_quantity_and_uom_for_product(
                    line.product_id, line, start_date, end_date
                )
                
                if qty > 0:
                    invoice_lines.append((0, 0, {
                        'product_id': line.product_id.id,
                        'name': f"{line.product_id.name} - Job {self.name} ({start_date} → {end_date})",
                        'quantity': qty,
                        'product_uom_id': uom_id,
                        'price_unit': line.price_unit,
                        'tpl_job_id': self.id,
                        'account_id': line.product_id.property_account_income_id.id or
                                     line.product_id.categ_id.property_account_income_categ_id.id,
                        'tax_ids': [(6, 0, line.tax_id.ids)],
                    }))
        
        if not invoice_lines:
            _logger.error("[INVOICE] No billable operations found for Job %s in period %s → %s", 
                         self.name, start_date, end_date)
            raise UserError("No billable operations found for this period.")
        
        invoice_vals = {
            'move_type': 'out_invoice',
            'partner_id': self.client_id.id,
            'tpl_job_id': self.id,
            'billing_start': start_date,
            'billing_end': end_date,
            'invoice_origin': f"{self.sale_order_id.name} - {self.name}",
            'invoice_line_ids': invoice_lines,
        }
        
        invoice = self.env['account.move'].create(invoice_vals)
        
        # Create billing tracker records
        for line in invoice.invoice_line_ids:
            if line.tpl_job_id and line.quantity > 0:
                # Find the service order for this line
                service_order = self.env['tpl.service.order'].search([
                    ('sale_line_id', 'in', service_lines.ids),
                    ('job_id', '=', self.id)
                ], limit=1)
                
                if service_order:
                    self.env['tpl.billing.tracker'].create({
                        'job_id': self.id,
                        'service_order_id': service_order.id,
                        'service_type_id': service_order.service_type.id,
                        'start_date': start_date,
                        'end_date': end_date,
                        'invoice_line_id': line.id,
                        'quantity_billed': line.quantity,
                        'amount_billed': line.price_subtotal,
                    })
        
        _logger.info("[INVOICE] Invoice %s created successfully with %s lines", 
                     invoice.name, len(invoice.invoice_line_ids))
        
        # Return action to view the created invoice
        return {
            'name': 'Customer Invoice',
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'view_mode': 'form',
            'res_id': invoice.id,
            'target': 'current',
        }


    def _get_quantity_and_uom_for_product(self, product, sale_line, start_date, end_date):
        """Get quantity and UOM for product based on actual operations"""
        product_name = (product.name or '').lower()
        product_code = (product.default_code or '').lower()

        _logger.info("[QTY] Evaluating product %s (%s)", product_name, product_code)

        # INBOUND services
        if any(k in product_name or k in product_code for k in ['inbound', 'receiving', 'unloading']):
            total_qty = 0
            uom_id = sale_line.product_uom.id
            for picking in self.inbound_transfer_ids.filtered(
                lambda p: p.state == 'done' and start_date <= p.date_done.date() <= end_date
            ):
                for move in picking.move_ids_without_package.filtered(lambda m: m.state == 'done'):
                    total_qty += move.quantity
                    uom_id = move.product_uom.id
            _logger.info("[QTY] Inbound service %s → qty=%s", product_name, total_qty)
            return total_qty, uom_id

        # OUTBOUND services
        if any(k in product_name or k in product_code for k in ['outbound', 'shipping', 'delivery']):
            total_qty = 0
            uom_id = sale_line.product_uom.id
            for picking in self.outbound_transfer_ids.filtered(
                lambda p: p.state == 'done' and start_date <= p.date_done.date() <= end_date
            ):
                for move in picking.move_ids_without_package.filtered(lambda m: m.state == 'done'):
                    total_qty += move.quantity
                    uom_id = move.product_uom.id
            _logger.info("[QTY] Outbound service %s → qty=%s", product_name, total_qty)
            return total_qty, uom_id

        # STORAGE services
        if any(k in product_name or k in product_code for k in ['storage', 'holding', 'warehouse', 'indoor', 'outdoor']):
            inbound_dates = self.inbound_transfer_ids.filtered(lambda p: p.state == 'done').mapped('date_done')
            outbound_dates = self.outbound_transfer_ids.filtered(lambda p: p.state == 'done').mapped('date_done')

            if inbound_dates:
                min_in = min(inbound_dates).date()
                max_out = max(outbound_dates).date() if outbound_dates else fields.Date.today()
                duration = (max_out - min_in).days or 0

                # ✅ Agrégation par produit
                surface_area = 0
                products = self.inbound_transfer_ids.mapped('move_ids_without_package.product_id')
                for prod in products:
                    if not prod.volume:
                        continue
                    qty_in = sum(m.quantity for m in self.inbound_transfer_ids.mapped('move_ids_without_package')
                                 if m.state == 'done' and m.product_id == prod)
                    qty_out = sum(mo.quantity for mo in self.outbound_transfer_ids.mapped('move_ids_without_package')
                                  if mo.state == 'done' and mo.product_id == prod)
                    remaining = max(qty_in - qty_out, 0)
                    subtotal = remaining * prod.volume
                    surface_area += subtotal

                    _logger.info(
                        "[QTY][STORAGE] Product=%s | qty_in=%s | qty_out=%s | remaining=%s | vol=%s | subtotal=%s",
                        prod.display_name, qty_in, qty_out, remaining, prod.volume, subtotal
                    )

                total_storage = duration * surface_area
                _logger.info(
                    "[QTY][STORAGE] Service=%s | days=%s | surface_area=%s | total=%s",
                    product_name, duration, surface_area, total_storage
                )
                return total_storage, sale_line.product_uom.id

            else:
                _logger.warning("[QTY][STORAGE] Pas d'inbound → storage=0")
                return 0, sale_line.product_uom.id

        # Default
        _logger.info("[QTY] Default qty for %s = %s", product_name, sale_line.product_uom_qty)
        return sale_line.product_uom_qty, sale_line.product_uom.id



    def _calculate_storage_days_for_product(self, inbound_move):
        """Calculate storage days for a specific product from an inbound move"""
        # Get the inbound date
        inbound_date = inbound_move.date.date()
        current_date = fields.Date.today()
        
        # Find when this product was shipped out (if any)
        outbound_moves = self.env['stock.move'].search([
            ('product_id', '=', inbound_move.product_id.id),
            ('picking_id', 'in', self.outbound_transfer_ids.ids),
            ('state', '=', 'done'),
            ('date', '>', inbound_move.date)
        ], order='date asc', limit=1)
        
        if outbound_moves:
            # Product was shipped out, calculate days until shipment
            outbound_date = outbound_moves[0].date.date()
            storage_days = (outbound_date - inbound_date).days
            _logger.debug("Product %s stored from %s to %s: %s days",
                         inbound_move.product_id.name, inbound_date, outbound_date, storage_days)
        else:
            # Product is still in storage, calculate days until today
            storage_days = (current_date - inbound_date).days
            _logger.debug("Product %s stored from %s to today (%s): %s days",
                         inbound_move.product_id.name, inbound_date, current_date, storage_days)
        
        return max(storage_days, 1)  # Minimum 1 day storage

    def get_actual_inbound_quantity(self):
        """Get the total actual quantity from inbound transfers"""
        total_qty = 0
        for picking in self.inbound_transfer_ids.filtered(lambda p: p.state == 'done'):
            for move in picking.move_ids_without_package:
                total_qty += move.product_uom_qty
        return total_qty

    def get_actual_outbound_quantity(self):
        """Get the total actual quantity from outbound transfers"""
        total_qty = 0
        for picking in self.outbound_transfer_ids.filtered(lambda p: p.state == 'done'):
            for move in picking.move_ids_without_package:
                total_qty += move.product_uom_qty
        return total_qty

    def get_storage_calculation_details(self):
        """Return detailed storage calculation for debugging"""
        details = []
        inbound_moves = self.env['stock.move'].search([
            ('picking_id', 'in', self.inbound_transfer_ids.ids),
            ('state', '=', 'done'),
            ('date', '!=', False)
        ])
        
        for move in inbound_moves:
            if move.product_uom_qty > 0 and move.product_id.volume > 0:
                storage_days = self._calculate_storage_days_for_product(move)
                move_volume = move.product_uom_qty * move.product_id.volume
                total_volume_days = move_volume * storage_days
                
                details.append({
                    'product': move.product_id.name,
                    'quantity': move.product_uom_qty,
                    'volume_per_unit': move.product_id.volume,
                    'total_volume': move_volume,
                    'storage_days': storage_days,
                    'total_volume_days': total_volume_days
                })
        
        return details
    
    def action_open_invoice_wizard(self):
        """Open the wizard to select invoice period"""
        return {
            'name': 'Select Invoice Period',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.invoice.period.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_start_date': fields.Date.today().replace(day=1),
                'default_end_date': fields.Date.today(),
                'active_id': self.id,
            },
        }
        
    # Dans la classe TPLJobOrder
    def action_view_invoices(self):
        """Action to view invoices linked to this job"""
        self.ensure_one()
        
        # Récupérer les factures à partir des lignes de facture
        invoice_ids = self.invoice_line_ids.mapped('move_id').ids
        
        return {
            'name': _('Invoices'),
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', invoice_ids)],
            'context': {
                'create': False,
            },
        }    


# Add this to your models
class TPLServiceType(models.Model):
    _name = 'tpl.service.type'
    _description = 'TPL Service Type'
    
    name = fields.Char(string='Service Type Name', required=True)
    code = fields.Char(string='Service Code')
    description = fields.Text(string='Description')
    category = fields.Selection([
        ('storage', 'Storage'),
        ('inbound', 'Inbound Processing'),
        ('outbound', 'Outbound Processing'),
        ('transport', 'Transport'),
        ('vas', 'Value Added Services'),
        ('misc', 'Miscellaneous'),
        ('clearing', 'Clearing & Forwarding'),
    ], string='Category', required=True, default='vas')
    
    # Link to Operation Type
    operation_type_id = fields.Many2one(
        'tpl.operation.type',
        string='Operation Type Configuration'
    )
    
    # New fields for product creation (keep existing)
    uom_id = fields.Many2one(
        'uom.uom', 
        string='Unit of Measure',
        required=True,
        default=lambda self: self.env.ref('uom.product_uom_hour').id
    )
    product_id = fields.Many2one(
        'product.product', 
        string='Linked Product',
        readonly=True
    )
    standard_rate = fields.Float(
        string='Standard Rate',
        help='Default rate for this service type'
    )
    category_id = fields.Many2one(
        'product.category',
        string='Product Category',
        default=lambda self: self._default_product_category()
    )
    
    def _default_product_category(self):
        return self.env.ref('product.product_category_all').id
    
    # Add to tpl.service.type
    @api.constrains('operation_type_id', 'category')
    def _check_category_compatibility(self):
        for rec in self:
            if rec.operation_type_id and rec.category != rec.operation_type_id.service_type_id:
                raise UserError(_("Service category must match operation category."))

    

    @api.model
    def create(self, vals):
        service_type = super(TPLServiceType, self).create(vals)
        
        # Create product and link it to the service type
        product_vals = {
            'name': service_type.name,
            'type': 'service',
            'categ_id': service_type.category_id.id,
            'uom_id': service_type.uom_id.id,
            'uom_po_id': service_type.uom_id.id,
            'description': service_type.description or service_type.name,
            'standard_price': service_type.standard_rate or 0.0,
            'list_price': service_type.standard_rate or 0.0,
            'service_type': 'manual',
            'invoice_policy': 'order',
            'service_type_id': service_type.id,
        }
        product = self.env['product.product'].create(product_vals)
        service_type.write({'product_id': product.id})
        return service_type
    
    def write(self, vals):
        result = super(TPLServiceType, self).write(vals)
        
        # Update linked product if name, description, or rate changes
        if any(field in vals for field in ['name', 'description', 'standard_rate', 'uom_id']):
            for service_type in self:
                if service_type.product_id:
                    update_vals = {}
                    if 'name' in vals:
                        update_vals['name'] = vals['name']
                    if 'description' in vals:
                        update_vals['description'] = vals['description'] or service_type.name
                    if 'standard_rate' in vals:
                        update_vals['standard_price'] = vals['standard_rate']
                        update_vals['list_price'] = vals['standard_rate']
                    if 'uom_id' in vals:
                        update_vals['uom_id'] = vals['uom_id']
                        update_vals['uom_po_id'] = vals['uom_id']
                    
                    if update_vals:
                        service_type.product_id.write(update_vals)
        
        return result
    
    def unlink(self):
        # Delete linked products when service types are deleted
        product_ids = self.mapped('product_id').ids
        result = super(TPLServiceType, self).unlink()
        
        if product_ids:
            self.env['product.product'].browse(product_ids).unlink()
        
        return result
    
