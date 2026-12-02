# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.fields import Domain


class HsePropertyDocument(models.Model):
    _name = 'hse.property.document'
    _description = 'Real Estate Document'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'expiry_date asc, id desc'
    _check_company_auto = True

    name = fields.Char(required=True, tracking=True)
    document_type_id = fields.Many2one('hse.document.type', string='Type', required=True, tracking=True)
    number = fields.Char(string='Document No.', tracking=True)
    issue_date = fields.Date()
    expiry_date = fields.Date(tracking=True, index=True)
    has_expiry = fields.Boolean(related='document_type_id.has_expiry')
    attachment = fields.Binary(attachment=True, string='File')
    attachment_name = fields.Char(string='File Name')
    note = fields.Text()
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    property_id = fields.Many2one('hse.property', string='Property', check_company=True, index=True,
                                  ondelete='cascade')
    project_id = fields.Many2one('hse.property.project', string='Building / Project', check_company=True,
                                 index=True, ondelete='cascade')
    lease_id = fields.Many2one('hse.lease', string='Tenancy Contract', check_company=True, index=True,
                               ondelete='cascade')
    partner_id = fields.Many2one('res.partner', string='Contact', index=True)
    portal_visible = fields.Boolean(string='Visible on Portal',
                                    help="Tenants and owners can download this document from their portal.")
    state = fields.Selection([('valid', 'Valid'), ('expiring', 'Expiring Soon'), ('expired', 'Expired'),
                              ('na', 'No Expiry')], compute='_compute_state', search='_search_state')
    reminder_sent = fields.Boolean(copy=False)

    @api.depends('expiry_date', 'document_type_id.reminder_days')
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for doc in self:
            if not doc.expiry_date:
                doc.state = 'na'
            elif doc.expiry_date < today:
                doc.state = 'expired'
            elif (doc.expiry_date - today).days <= (doc.document_type_id.reminder_days or 30):
                doc.state = 'expiring'
            else:
                doc.state = 'valid'

    def _search_state(self, operator, value):
        if operator not in ('=', 'in'):
            return NotImplemented
        values = [value] if isinstance(value, str) else list(value)
        today = fields.Date.context_today(self)
        soon = fields.Date.add(today, days=30)
        domains = {
            'na': [('expiry_date', '=', False)],
            'expired': [('expiry_date', '<', today)],
            'expiring': [('expiry_date', '>=', today), ('expiry_date', '<=', soon)],
            'valid': [('expiry_date', '>', soon)],
        }
        selected = [Domain(domains[val]) for val in values if val in domains]
        return Domain.OR(selected) if selected else Domain.FALSE

    @api.model
    def _cron_document_expiry(self):
        """Schedule a renewal activity for documents about to expire."""
        today = fields.Date.context_today(self)
        docs = self.search([('expiry_date', '!=', False), ('reminder_sent', '=', False),
                            ('expiry_date', '<=', fields.Date.add(today, days=90))])
        activity_type = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        for doc in docs:
            days = doc.document_type_id.reminder_days or 30
            if (doc.expiry_date - today).days > days:
                continue
            user = doc.property_id.manager_id or doc.project_id.manager_id or doc.lease_id.user_id or \
                self.env.ref('base.user_admin', raise_if_not_found=False) or self.env.user
            doc.activity_schedule(
                activity_type_id=activity_type.id if activity_type else False,
                summary=_("Renew document: %s", doc.name),
                note=_("This document expires on %s.", doc.expiry_date),
                date_deadline=min(doc.expiry_date, fields.Date.add(today, days=7)),
                user_id=user.id,
            )
            doc.reminder_sent = True
