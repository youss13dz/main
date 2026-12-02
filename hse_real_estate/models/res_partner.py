# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import _, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    re_is_tenant = fields.Boolean(string='Tenant')
    re_is_owner = fields.Boolean(string='Property Owner')
    re_is_broker = fields.Boolean(string='Broker / Agent')
    re_is_contractor = fields.Boolean(string='Maintenance Contractor')

    re_id_number = fields.Char(string='ID / Emirates ID No.')
    re_id_expiry = fields.Date(string='ID Expiry')
    re_passport_number = fields.Char(string='Passport No.')
    re_nationality_id = fields.Many2one('res.country', string='Nationality')
    re_trade_license = fields.Char(string='Trade License No.')
    re_trade_license_expiry = fields.Date(string='Trade License Expiry')
    re_broker_license = fields.Char(string='Broker License / RERA No.')
    re_commission_percent = fields.Float(string='Default Commission (%)')
    re_management_fee_percent = fields.Float(
        string='Management Fee (%)', help="Fee deducted on owner statements, as a percentage of rent collected.")

    re_lease_ids = fields.One2many('hse.lease', 'tenant_id', string='Tenancy Contracts')
    re_owned_property_ids = fields.One2many('hse.property', 'owner_id', string='Owned Properties')
    re_lease_count = fields.Integer(compute='_compute_re_counts', string='Leases')
    re_property_count = fields.Integer(compute='_compute_re_counts', string='Property Count')
    re_sale_count = fields.Integer(compute='_compute_re_counts', string='Purchases')

    def _compute_re_counts(self):
        Lease = self.env['hse.lease']
        Property = self.env['hse.property']
        Sale = self.env['hse.property.sale']
        lease_data = dict(Lease._read_group([('tenant_id', 'in', self.ids)], ['tenant_id'], ['__count']))
        prop_data = dict(Property._read_group([('owner_id', 'in', self.ids)], ['owner_id'], ['__count']))
        sale_data = dict(Sale._read_group([('buyer_id', 'in', self.ids)], ['buyer_id'], ['__count']))
        for partner in self:
            partner.re_lease_count = lease_data.get(partner, 0)
            partner.re_property_count = prop_data.get(partner, 0)
            partner.re_sale_count = sale_data.get(partner, 0)

    def action_view_re_leases(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hse_real_estate.action_hse_lease')
        action['domain'] = [('tenant_id', '=', self.id)]
        action['context'] = {'default_tenant_id': self.id}
        return action

    def action_view_re_properties(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hse_real_estate.action_hse_property')
        action['domain'] = [('owner_id', '=', self.id)]
        action['context'] = {'default_owner_id': self.id}
        return action

    def action_view_re_sales(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hse_real_estate.action_hse_property_sale')
        action['domain'] = [('buyer_id', '=', self.id)]
        action['context'] = {'default_buyer_id': self.id}
        return action

    def action_view_re_statement(self):
        """Open the owner statement wizard pre-filled for this owner."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Owner Statement'),
            'res_model': 'hse.owner.statement.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_owner_id': self.id},
        }
