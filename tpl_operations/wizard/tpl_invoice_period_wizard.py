from odoo import models, fields, api
from odoo.exceptions import UserError

class TPLInvoicePeriodWizard(models.TransientModel):
    _name = 'tpl.invoice.period.wizard'
    _description = 'Invoice Period Wizard'

    start_date = fields.Date(string="Start Date", required=True)
    end_date = fields.Date(string="End Date", required=True)
    service_order_ids = fields.Many2many(
        'tpl.service.order', 
        string="Service Orders to Bill",
        help="Select specific service orders to bill. Leave empty to bill all unbilled services."
    )
    bill_unbilled_only = fields.Boolean(
        string="Bill Unbilled Periods Only", 
        default=True,
        help="If checked, will only bill periods that haven't been billed yet"
    )
    
    @api.model
    def default_get(self, fields):
        res = super(TPLInvoicePeriodWizard, self).default_get(fields)
        # Get TPL Job ID from context when opening wizard from a TPL Job
        tpl_job_id = self._context.get('active_id')
        if self._context.get('active_model') == 'tpl.job.order' and tpl_job_id:
            # Set default services to those linked to the TPL Job
            res['service_order_ids'] = [(6, 0, self.env['tpl.service.order'].search([('job_id', '=', tpl_job_id)]).ids)]
        return res
        
    def action_confirm(self):
        """Generate invoice for the selected period and services"""
        job = self.env['tpl.job.order'].browse(self._context.get('active_id'))
        if job:
            return job.action_create_invoice(
                self.start_date, 
                self.end_date,
                self.service_order_ids.ids,
                self.bill_unbilled_only
            )
        return {'type': 'ir.actions.act_window_close'}