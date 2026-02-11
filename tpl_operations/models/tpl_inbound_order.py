from odoo import models, fields, api
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)

class TPLInboundOrder(models.Model):
    _name = 'tpl.inbound.order'
    _description = 'TPL Inbound Order'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(
        string='Inbound Reference',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: 'New'
    )
    job_id = fields.Many2one(
        'tpl.job.order',
        string='TPL Job Order',
        required=True,
        ondelete='cascade'
    )
    partner_id = fields.Many2one(
        'res.partner',
        string='Partner',
        related='job_id.client_id',
        store=True
    )
    sale_order_id = fields.Many2one(
        'sale.order',
        string='Source Sales Order',
        related='job_id.sale_order_id',
        store=True
    )
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('done', 'Done'),
        ('cancel', 'Cancelled')
    ], string='Status', default='draft', tracking=True)

    transfer_ids = fields.One2many(
        'stock.picking',
        'tpl_inbound_order_id',
        string='Inbound Transfers',
        compute='_compute_transfer_ids',
        readonly=True
    )

    order_line_ids = fields.One2many(
        'tpl.inbound.order.line',
        'inbound_order_id',
        string='Order Lines'
    )

    @api.depends('job_id')
    def _compute_transfer_ids(self):
        for order in self:
            order.transfer_ids = self.env['stock.picking'].search([
                ('tpl_job_id', '=', order.job_id.id),
                ('picking_type_code', '=', 'incoming')
            ])

    @api.model
    def create(self, vals):
        if vals.get('name', 'New') == 'New':
            vals['name'] = self.env['ir.sequence'].next_by_code('tpl.inbound.order') or 'New'
        return super().create(vals)

    def action_confirm(self):
        """Confirm inbound order and create draft stock picking (Receipts) with stock moves from order lines."""
        PickingType = self.env["stock.picking.type"]
        incoming_type = PickingType.search([("code", "=", "incoming")], limit=1)

        if not incoming_type:
            raise UserError(_("No incoming picking type found (code 'incoming')."))

        for inbound in self:
            # Create picking header
            picking_vals = {
                "partner_id": inbound.partner_id.id if inbound.partner_id else False,
                "owner_id": inbound.partner_id.id if inbound.partner_id else False,
                "picking_type_id": incoming_type.id,
                "origin": inbound.sale_order_id.name if inbound.sale_order_id else inbound.name,
                "tpl_job_id": inbound.job_id.id if inbound.job_id else False,
                "tpl_inbound_order_id": inbound.id,
                "scheduled_date": fields.Datetime.now(),
            }
            picking = self.env["stock.picking"].create(picking_vals)

            # Create stock moves from inbound order lines
            move_vals_list = []
            for line in inbound.order_line_ids:
                move_vals_list.append({
                    "name": line.product_id.display_name or line.description or "",
                    "product_id": line.product_id.id,
                    "product_uom": line.product_uom_id.id,
                    "product_uom_qty": line.quantity,
                    "picking_id": picking.id,
                    "location_id": incoming_type.default_location_src_id.id,
                    "location_dest_id": incoming_type.default_location_dest_id.id,
                })

            if move_vals_list:
                self.env["stock.move"].create(move_vals_list)

            # Update state of inbound order
            inbound.state = "confirmed"

        return True

    def action_view_transfers(self):
        """Open all related transfers"""
        self.ensure_one()
        if not self.transfer_ids:
            raise UserError("No transfer linked to this order.")
        return {
            'name': 'Inbound Transfers',
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.transfer_ids.ids)],
            'target': 'current',
        }

class TPLInboundOrderLine(models.Model):
    _name = 'tpl.inbound.order.line'
    _description = 'TPL Inbound Order Line'

    inbound_order_id = fields.Many2one(
        'tpl.inbound.order',
        string='Inbound Order',
        required=True,
        ondelete='cascade'
    )
    product_id = fields.Many2one(
        'product.product',
        string='Product',
        required=True
    )
    product_uom_id = fields.Many2one(
        'uom.uom',
        string='Unit of Measure',
        required=True,
        default=lambda self: self.env.ref('uom.product_uom_unit')
    )
    quantity = fields.Float(
        string='Quantity',
        required=True,
        default=1.0
    )
    description = fields.Text(string='Description')

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.product_uom_id = self.product_id.uom_id.id