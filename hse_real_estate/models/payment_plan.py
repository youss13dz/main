# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_compare


class HsePaymentPlan(models.Model):
    _name = 'hse.payment.plan'
    _description = 'Property Sale Payment Plan'
    _order = 'sequence, name'
    _check_company_auto = True

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, index=True)
    description = fields.Text(translate=True)
    line_ids = fields.One2many('hse.payment.plan.line', 'plan_id', string='Milestones', copy=True)
    total_percent = fields.Float(compute='_compute_total_percent', string='Total (%)')

    @api.depends('line_ids.percent')
    def _compute_total_percent(self):
        for plan in self:
            plan.total_percent = sum(plan.line_ids.mapped('percent'))

    @api.constrains('line_ids')
    def _check_total(self):
        for plan in self:
            if plan.line_ids and float_compare(plan.total_percent, 100.0, precision_digits=2) != 0:
                raise ValidationError(_("The milestones of payment plan '%s' must total 100%%.", plan.name))


class HsePaymentPlanLine(models.Model):
    _name = 'hse.payment.plan.line'
    _description = 'Payment Plan Milestone'
    _order = 'sequence, id'

    plan_id = fields.Many2one('hse.payment.plan', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(required=True, translate=True)
    percent = fields.Float(string='Percentage', required=True)
    due_type = fields.Selection([
        ('booking', 'On Booking'),
        ('months', 'Months After Booking'),
        ('handover', 'On Handover'),
        ('milestone', 'Construction Milestone (manual date)'),
    ], default='months', required=True)
    months = fields.Integer(string='Months After Booking')
    repeat = fields.Integer(string='Number of Instalments', default=1,
                            help="Split this milestone into N equal monthly instalments (post-handover plans).")
