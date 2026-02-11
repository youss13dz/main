# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from datetime import datetime, timedelta

class TPLStorageDetail(models.Model):
    _name = 'tpl.storage.detail'
    _description = 'TPL Storage Detail (Daily Tracking)'
    _order = 'date, client_id, product_id'

    # Existing fields
    client_id = fields.Many2one('res.partner', 'Client', readonly=True, index=True)
    product_id = fields.Many2one('product.product', 'Product', readonly=True, index=True)
    product_code = fields.Char('Reference', related='product_id.default_code', readonly=True)
    location_id = fields.Many2one('stock.location', 'Location', readonly=True)
    inbound_qty = fields.Float('Inbound Qty', readonly=True)
    outbound_qty = fields.Float('Outbound Qty', readonly=True)
    balance_qty = fields.Float('Balance', compute='_compute_balance', store=True)
    job_id = fields.Many2one('tpl.job.order', 'Job', readonly=True)
    last_move_date = fields.Datetime('Last Movement Date', readonly=True)
    
    # New fields for daily storage tracking
    date = fields.Date('Date', required=True, index=True)
    product_uom = fields.Many2one('uom.uom', 'Product UoM', readonly=True)
    net_qty = fields.Float('Net Qty', compute='_compute_net_qty', store=True)
    cumulative_qty = fields.Float('Cumulated Qty Prod UoM', compute='_compute_cumulative', store=True)
    storage_uom = fields.Many2one('uom.uom', 'Storage UoM', default=lambda self: self._get_default_storage_uom())
    net_stored_qty = fields.Float('Net Stored Qty /Storage UoM', compute='_compute_stored_qty', store=True)
    cumulative_stored_qty = fields.Float('Cummulated Qty/ Storage UoM', compute='_compute_cumulative_stored', store=True)
    storage_charges_uom = fields.Float('Stroage Charges/UoM', default=1.0)
    storage_charges_day = fields.Float('Stroage Charges/Day', compute='_compute_storage_charges_day', store=True)
    storage_charges = fields.Float('Storage Charges', compute='_compute_storage_charges', store=True)
    invoice_status = fields.Selection([
        ('invoiced', 'Invoiced'),
        ('to_invoice', 'To Invoice')
    ], string='Invoice Status', default='to_invoice')
    
    # Conversion factor field (could be on product or here)
    product_to_storage_factor = fields.Float('Product to Storage Factor', default=2.0)
    
    @api.depends('inbound_qty', 'outbound_qty')
    def _compute_net_qty(self):
        for rec in self:
            rec.net_qty = rec.inbound_qty - rec.outbound_qty
    
    @api.depends('net_qty')
    def _compute_cumulative(self):
        # Calculate cumulative quantity by product and client
        for rec in self:
            domain = [
                ('product_id', '=', rec.product_id.id),
                ('client_id', '=', rec.client_id.id),
                ('date', '<=', rec.date)
            ]
            previous_records = self.search(domain, order='date')
            rec.cumulative_qty = sum(previous_records.mapped('net_qty'))
    
    @api.depends('net_qty', 'product_to_storage_factor')
    def _compute_stored_qty(self):
        for rec in self:
            rec.net_stored_qty = rec.net_qty / rec.product_to_storage_factor
    
    @api.depends('net_stored_qty')
    def _compute_cumulative_stored(self):
        # Calculate cumulative stored quantity by product and client
        for rec in self:
            domain = [
                ('product_id', '=', rec.product_id.id),
                ('client_id', '=', rec.client_id.id),
                ('date', '<=', rec.date)
            ]
            previous_records = self.search(domain, order='date')
            rec.cumulative_stored_qty = sum(previous_records.mapped('net_stored_qty'))
    
    @api.depends('cumulative_stored_qty', 'storage_charges_uom')
    def _compute_storage_charges_day(self):
        for rec in self:
            rec.storage_charges_day = rec.cumulative_stored_qty * rec.storage_charges_uom
    
    @api.depends('storage_charges_day')
    def _compute_storage_charges(self):
        for rec in self:
            # Find the next record to calculate days between movements
            next_rec = self.search([
                ('product_id', '=', rec.product_id.id),
                ('client_id', '=', rec.client_id.id),
                ('date', '>', rec.date)
            ], order='date', limit=1)
            
            if next_rec:
                days = (next_rec.date - rec.date).days
            else:
                # For the last record, assume 1 day (as in Excel formula)
                days = 1
                
            rec.storage_charges = rec.storage_charges_day * days
    
    def _get_default_storage_uom(self):
        # Get CBM unit of measure
        return self.env.ref('uom.product_uom_cbm', False)
    
    @api.depends('inbound_qty', 'outbound_qty')
    def _compute_balance(self):
        for rec in self:
            rec.balance_qty = (rec.inbound_qty or 0.0) - (rec.outbound_qty or 0.0)

    @api.model
    def compute_storage_details(self, from_date=None, to_date=None):
        """Compute daily storage details from stock moves"""
        # First, clear existing data
        self.search([]).unlink()
        
        domain = [('state', '=', 'done'), ('picking_id.tpl_job_id', '!=', False)]
        if from_date:
            domain.append(('date', '>=', from_date))
        if to_date:
            domain.append(('date', '<=', to_date))

        moves = self.env['stock.move'].search(domain)
        
        # Group moves by date, client, product, and location
        move_data = {}
        for move in moves:
            date = move.date.date()  # Extract date part only
            picking = move.picking_id
            job = picking.tpl_job_id
            client = job.client_id if job else None
            product = move.product_id
            location = move.location_dest_id or move.location_id
            
            key = (date, client.id if client else False, product.id if product else False, 
                  location.id if location else False, job.id if job else False)
            
            if key not in move_data:
                move_data[key] = {
                    'inbound': 0.0,
                    'outbound': 0.0,
                    'last_move_date': move.date
                }
            
            qty = move.product_uom_qty
            ptype = picking.picking_type_id.code if picking and picking.picking_type_id else ''
            
            if ptype == 'incoming':
                move_data[key]['inbound'] += qty
            elif ptype == 'outgoing':
                move_data[key]['outbound'] += qty
            
            # Update last move date if this move is newer
            if move.date > move_data[key]['last_move_date']:
                move_data[key]['last_move_date'] = move.date
        
        # Create records
        vals_list = []
        for key, data in move_data.items():
            date, client_id, product_id, location_id, job_id = key
            
            vals_list.append({
                'date': date,
                'client_id': client_id,
                'product_id': product_id,
                'location_id': location_id,
                'job_id': job_id,
                'inbound_qty': data['inbound'],
                'outbound_qty': data['outbound'],
                'last_move_date': data['last_move_date'],
                'product_uom': self.env['product.product'].browse(product_id).uom_id.id,
            })
        
        if vals_list:
            self.create(vals_list)
        
        return True

    @api.model
    def compute_and_open_action(self):
        """Compute the report rows and return the window action to open the list view."""
        self.compute_storage_details()
        action = self.env.ref('tpl_operations.action_tpl_storage_details').read()[0]
        return action