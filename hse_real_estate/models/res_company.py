# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models

PAYMENT_FREQUENCIES = [
    ('1', 'Monthly'),
    ('2', 'Every 2 Months'),
    ('3', 'Quarterly'),
    ('4', 'Every 4 Months'),
    ('6', 'Semi-Annual'),
    ('12', 'Annual'),
]

AREA_UNITS = [('sqft', 'sq ft'), ('sqm', 'm²')]

LATE_FEE_TYPES = [('none', 'No Late Fee'), ('fixed', 'Fixed Amount'), ('percent', 'Percentage of Due Amount')]


class ResCompany(models.Model):
    _inherit = 'res.company'

    # Products used on generated invoices
    re_rent_residential_product_id = fields.Many2one('product.product', string='Residential Rent Product')
    re_rent_commercial_product_id = fields.Many2one('product.product', string='Commercial Rent Product')
    re_deposit_product_id = fields.Many2one('product.product', string='Security Deposit Product')
    re_late_fee_product_id = fields.Many2one('product.product', string='Late Fee Product')
    re_bounce_fee_product_id = fields.Many2one('product.product', string='Cheque Bounce Fee Product')
    re_damage_product_id = fields.Many2one('product.product', string='Damage Deduction Product')
    re_sale_product_id = fields.Many2one('product.product', string='Property Sale Product')
    re_transfer_fee_product_id = fields.Many2one('product.product', string='Transfer Fee Product')
    re_commission_product_id = fields.Many2one('product.product', string='Broker Commission Product')
    re_maintenance_product_id = fields.Many2one('product.product', string='Maintenance Product')
    re_management_fee_product_id = fields.Many2one('product.product', string='Management Fee Product')
    re_termination_fee_product_id = fields.Many2one('product.product', string='Early Termination Penalty Product')

    # Journals
    re_invoice_journal_id = fields.Many2one(
        'account.journal', string='Rent Invoice Journal', domain="[('type', '=', 'sale'), ('company_id', '=', id)]")
    re_cheque_journal_id = fields.Many2one(
        'account.journal', string='Cheque Clearing Journal', domain="[('type', '=', 'bank'), ('company_id', '=', id)]")

    # Lease automation
    re_auto_invoice = fields.Boolean(string='Automatic Rent Invoicing', default=True)
    re_invoice_days_before = fields.Integer(string='Invoice Days Before Due', default=7)
    re_auto_post_invoice = fields.Boolean(string='Post Generated Invoices', default=False)
    re_renewal_notice_days = fields.Integer(string='Renewal Notice (days)', default=60)
    re_default_payment_frequency = fields.Selection(PAYMENT_FREQUENCIES, string='Default Payment Frequency', default='3')
    re_default_notice_period = fields.Integer(string='Default Notice Period (days)', default=60)
    re_late_fee_type = fields.Selection(LATE_FEE_TYPES, string='Late Fee', default='none')
    re_late_fee_amount = fields.Float(string='Late Fee Value')
    re_late_fee_grace_days = fields.Integer(string='Late Fee Grace Period (days)', default=5)
    re_bounce_fee_amount = fields.Monetary(string='Cheque Bounce Fee', currency_field='currency_id', default=500.0)
    re_overdue_reminder = fields.Boolean(string='Send Overdue Reminders', default=True)

    # Sales
    re_transfer_fee_percent = fields.Float(string='Transfer Fee (%)', default=4.0,
                                           help="Land department / registration transfer fee charged on property sales.")

    # Misc
    re_area_unit = fields.Selection(AREA_UNITS, string='Area Unit', default='sqft')
    re_analytic_plan_id = fields.Many2one('account.analytic.plan', string='Property Analytic Plan')
    re_lease_terms = fields.Html(string='Default Tenancy Terms & Conditions', translate=True)
    re_sale_terms = fields.Html(string='Default Sale Terms & Conditions', translate=True)

    _RE_DEFAULT_PRODUCTS = {
        're_rent_residential_product_id': 'product_rent_residential',
        're_rent_commercial_product_id': 'product_rent_commercial',
        're_deposit_product_id': 'product_security_deposit',
        're_late_fee_product_id': 'product_late_fee',
        're_bounce_fee_product_id': 'product_bounce_fee',
        're_damage_product_id': 'product_damage',
        're_sale_product_id': 'product_property_sale',
        're_transfer_fee_product_id': 'product_transfer_fee',
        're_commission_product_id': 'product_commission',
        're_maintenance_product_id': 'product_maintenance',
        're_management_fee_product_id': 'product_management_fee',
        're_termination_fee_product_id': 'product_termination_fee',
    }

    @api.model
    def _re_set_default_products(self):
        """Assign the default real estate products to companies that have none configured."""
        for company in self.sudo().search([]):
            vals = {}
            for fname, xmlid in self._RE_DEFAULT_PRODUCTS.items():
                if not company[fname]:
                    product = self.env.ref(f'hse_real_estate.{xmlid}', raise_if_not_found=False)
                    if product:
                        vals[fname] = product.id
            if not company.re_lease_terms:
                vals['re_lease_terms'] = self._re_default_lease_terms()
            if vals:
                company.write(vals)

    @api.model
    def _re_default_lease_terms(self):
        return """
<ol>
<li>The tenant shall pay the rent on the due dates set in the payment schedule. Post-dated cheques returned unpaid are subject to the returned cheque fee and must be replaced within 7 days.</li>
<li>The security deposit is refundable at the end of the tenancy after deduction of any unpaid amounts and the cost of repairing damage beyond normal wear and tear.</li>
<li>The tenant shall use the premises only for the agreed purpose and shall not sublet without the landlord's written consent.</li>
<li>Minor maintenance below the agreed threshold is borne by the tenant; major and structural maintenance is borne by the landlord.</li>
<li>Either party wishing not to renew must give written notice at least the notice period stated in this contract before the end date.</li>
<li>Utilities connection, consumption and related deposits are the tenant's responsibility unless stated otherwise.</li>
<li>On vacating, the premises shall be returned in the condition recorded at move-in inspection.</li>
</ol>"""

    @api.model_create_multi
    def create(self, vals_list):
        companies = super().create(vals_list)
        if self.env.ref('hse_real_estate.product_rent_residential', raise_if_not_found=False):
            companies._re_set_default_products_for_self()
        return companies

    def _re_set_default_products_for_self(self):
        for company in self:
            vals = {}
            for fname, xmlid in self._RE_DEFAULT_PRODUCTS.items():
                product = self.env.ref(f'hse_real_estate.{xmlid}', raise_if_not_found=False)
                if product and not company[fname]:
                    vals[fname] = product.id
            if vals:
                company.sudo().write(vals)
