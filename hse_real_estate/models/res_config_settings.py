# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    re_rent_residential_product_id = fields.Many2one(related='company_id.re_rent_residential_product_id', readonly=False)
    re_rent_commercial_product_id = fields.Many2one(related='company_id.re_rent_commercial_product_id', readonly=False)
    re_deposit_product_id = fields.Many2one(related='company_id.re_deposit_product_id', readonly=False)
    re_late_fee_product_id = fields.Many2one(related='company_id.re_late_fee_product_id', readonly=False)
    re_bounce_fee_product_id = fields.Many2one(related='company_id.re_bounce_fee_product_id', readonly=False)
    re_damage_product_id = fields.Many2one(related='company_id.re_damage_product_id', readonly=False)
    re_sale_product_id = fields.Many2one(related='company_id.re_sale_product_id', readonly=False)
    re_transfer_fee_product_id = fields.Many2one(related='company_id.re_transfer_fee_product_id', readonly=False)
    re_commission_product_id = fields.Many2one(related='company_id.re_commission_product_id', readonly=False)
    re_maintenance_product_id = fields.Many2one(related='company_id.re_maintenance_product_id', readonly=False)
    re_management_fee_product_id = fields.Many2one(related='company_id.re_management_fee_product_id', readonly=False)
    re_termination_fee_product_id = fields.Many2one(related='company_id.re_termination_fee_product_id', readonly=False)

    re_invoice_journal_id = fields.Many2one(related='company_id.re_invoice_journal_id', readonly=False)
    re_cheque_journal_id = fields.Many2one(related='company_id.re_cheque_journal_id', readonly=False)

    re_auto_invoice = fields.Boolean(related='company_id.re_auto_invoice', readonly=False)
    re_invoice_days_before = fields.Integer(related='company_id.re_invoice_days_before', readonly=False)
    re_auto_post_invoice = fields.Boolean(related='company_id.re_auto_post_invoice', readonly=False)
    re_renewal_notice_days = fields.Integer(related='company_id.re_renewal_notice_days', readonly=False)
    re_default_payment_frequency = fields.Selection(related='company_id.re_default_payment_frequency', readonly=False)
    re_default_notice_period = fields.Integer(related='company_id.re_default_notice_period', readonly=False)
    re_late_fee_type = fields.Selection(related='company_id.re_late_fee_type', readonly=False)
    re_late_fee_amount = fields.Float(related='company_id.re_late_fee_amount', readonly=False)
    re_late_fee_grace_days = fields.Integer(related='company_id.re_late_fee_grace_days', readonly=False)
    re_bounce_fee_amount = fields.Monetary(related='company_id.re_bounce_fee_amount', readonly=False)
    re_overdue_reminder = fields.Boolean(related='company_id.re_overdue_reminder', readonly=False)
    re_transfer_fee_percent = fields.Float(related='company_id.re_transfer_fee_percent', readonly=False)
    re_area_unit = fields.Selection(related='company_id.re_area_unit', readonly=False)
    re_analytic_plan_id = fields.Many2one(related='company_id.re_analytic_plan_id', readonly=False)
    re_lease_terms = fields.Html(related='company_id.re_lease_terms', readonly=False)
    re_sale_terms = fields.Html(related='company_id.re_sale_terms', readonly=False)
