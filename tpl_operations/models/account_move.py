from odoo import models, fields, api

class AccountMove(models.Model):
    _inherit = 'account.move'

    # direct link, used when creating invoice from a Job
    tpl_job_id = fields.Many2one(
        'tpl.job.order',
        string='TPL Job Order',
        ondelete='set null'
    )

    # computed link: all jobs from invoice lines
    tpl_job_ids = fields.Many2many(
        'tpl.job.order',
        string='TPL Job Orders',
        compute='_compute_tpl_job_ids',
        store=True
    )

    billing_start = fields.Date(string="Billing Start")
    billing_end = fields.Date(string="Billing End")

    @api.depends('invoice_line_ids.tpl_job_id')
    def _compute_tpl_job_ids(self):
        for move in self:
            job_ids = move.invoice_line_ids.mapped('tpl_job_id').ids
            move.tpl_job_ids = [(6, 0, job_ids)]

class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    tpl_job_id = fields.Many2one(
        'tpl.job.order',
        string='TPL Job Order',
        help="The TPL Job this invoice line is associated with.",
        ondelete='set null'
    )