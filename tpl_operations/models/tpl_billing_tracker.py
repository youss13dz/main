from odoo import models, fields, api

class TPLBillingTracker(models.Model):
    _name = 'tpl.billing.tracker'
    _description = 'TPL Billing Tracker'
    
    job_id = fields.Many2one('tpl.job.order', string='Job Order', required=True)
    service_order_id = fields.Many2one('tpl.service.order', string='Service Order')
    service_type_id = fields.Many2one('tpl.service.type', string='Service Type')
    start_date = fields.Date(string='Billing Start Date', required=True)
    end_date = fields.Date(string='Billing End Date', required=True)
    invoice_line_id = fields.Many2one('account.move.line', string='Invoice Line')
    quantity_billed = fields.Float(string='Quantity Billed')
    amount_billed = fields.Float(string='Amount Billed')