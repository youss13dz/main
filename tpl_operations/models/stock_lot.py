from odoo import models, fields

class StockLot(models.Model):
    _inherit = 'stock.lot'

    x_tpl_client_id = fields.Many2one('res.partner', string='TPL Client',
        help="The client who owns this lot")
    x_tpl_master_lot_id = fields.Many2one('stock.lot', string='Master Lot',
        help="Parent lot for hierarchical tracking")
    x_sale_order_id = fields.Many2one('sale.order', string='Source Sales Order',
        help="Sales Order that initiated this lot")