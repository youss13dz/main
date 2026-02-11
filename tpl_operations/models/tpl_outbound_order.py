from odoo import models, fields, api, _
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)

class TPLOutboundOrder(models.Model):
    _name = 'tpl.outbound.order'
    _description = 'TPL Outbound Order'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(
        string='Outbound Reference',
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
        required=False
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
        'tpl_outbound_order_id',
        string='Outbound Transfers',
        compute='_compute_transfer_ids',
        readonly=True
    )

    order_line_ids = fields.One2many(
        'tpl.outbound.order.line',
        'outbound_order_id',
        string='Order Lines'
    )

    @api.depends('job_id')
    def _compute_transfer_ids(self):
        for order in self:
            order.transfer_ids = self.env['stock.picking'].search([
                ('tpl_job_id', '=', order.job_id.id),
                ('picking_type_code', '=', 'outgoing')
            ])

    @api.model
    def create(self, vals):
        if vals.get('name', 'New') == 'New':
            vals['name'] = self.env['ir.sequence'].next_by_code('tpl.outbound.order') or 'New'
        return super().create(vals)

    def action_confirm(self):
        """Confirm outbound order and create draft delivery order (stock picking)."""
        PickingType = self.env["stock.picking.type"]
        outgoing_type = PickingType.search([("code", "=", "outgoing")], limit=1)

        if not outgoing_type:
            raise UserError(_("No outgoing picking type found (code 'outgoing')."))

        for outbound in self:
            picking_vals = {
                "partner_id": outbound.partner_id.id if outbound.partner_id else False,
                "owner_id": outbound.partner_id.id if outbound.partner_id else False,
                "picking_type_id": outgoing_type.id,
                "origin": outbound.sale_order_id.name if outbound.sale_order_id else outbound.name,
                "tpl_job_id": outbound.job_id.id if outbound.job_id else False,
                "tpl_outbound_order_id": outbound.id,
                "scheduled_date": fields.Datetime.now(),
            }
            picking = self.env["stock.picking"].create(picking_vals)

            # Create stock moves from outbound order lines
            move_vals_list = []
            for line in outbound.order_line_ids:
                move_vals_list.append({
                    "name": line.product_id.display_name or line.description or "",
                    "product_id": line.product_id.id,
                    "product_uom": line.product_uom_id.id,
                    "product_uom_qty": line.quantity,
                    "picking_id": picking.id,
                    "location_id": outgoing_type.default_location_src_id.id,
                    "location_dest_id": outgoing_type.default_location_dest_id.id,
                })

            if move_vals_list:
                self.env["stock.move"].create(move_vals_list)

            outbound.state = "confirmed"

        return True

    def action_view_transfers(self):
        """Open all related outbound transfers"""
        self.ensure_one()
        if not self.transfer_ids:
            raise UserError(_("No transfer linked to this order."))
        return {
            'name': 'Outbound Transfers',
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.transfer_ids.ids)],
            'target': 'current',
        }

class TPLOutboundOrderLine(models.Model):
    _name = 'tpl.outbound.order.line'
    _description = 'TPL Outbound Order Line'

    outbound_order_id = fields.Many2one(
        'tpl.outbound.order',
        string='Outbound Order',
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