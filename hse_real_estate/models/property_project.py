# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class HsePropertyProject(models.Model):
    _name = 'hse.property.project'
    _description = 'Building / Project'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'image.mixin']
    _order = 'name'
    _check_company_auto = True

    name = fields.Char(required=True, tracking=True, index='trigram')
    code = fields.Char(string='Code', help="Short code used as prefix on unit references.")
    active = fields.Boolean(default=True)
    color = fields.Integer()
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    project_type = fields.Selection([
        ('building', 'Residential Building'),
        ('tower', 'Tower'),
        ('commercial', 'Commercial Building'),
        ('compound', 'Compound / Villa Community'),
        ('mall', 'Mall / Retail Centre'),
        ('warehouse', 'Warehouse Complex'),
        ('land', 'Land Plot'),
        ('other', 'Other'),
    ], string='Type', default='building', required=True, tracking=True)
    construction_status = fields.Selection([
        ('ready', 'Ready'),
        ('under_construction', 'Under Construction'),
        ('off_plan', 'Off-Plan'),
    ], default='ready', required=True, tracking=True)
    completion_date = fields.Date(string='Completion / Handover Date')
    year_built = fields.Integer()
    total_floors = fields.Integer()
    developer_id = fields.Many2one('res.partner', string='Developer')
    owner_id = fields.Many2one('res.partner', string='Default Owner', tracking=True,
                               help="Default landlord for new units of this project.")
    manager_id = fields.Many2one('res.users', string='Property Manager', default=lambda self: self.env.user,
                                 domain=[('share', '=', False)], tracking=True)
    description = fields.Html()

    street = fields.Char()
    street2 = fields.Char()
    zip = fields.Char()
    city = fields.Char()
    area_name = fields.Char(string='District / Area')
    state_id = fields.Many2one('res.country.state', string='State / Emirate', domain="[('country_id', '=?', country_id)]")
    country_id = fields.Many2one('res.country', default=lambda self: self.env.company.country_id)
    latitude = fields.Float(digits=(10, 7))
    longitude = fields.Float(digits=(10, 7))
    plot_number = fields.Char()
    makani_number = fields.Char(string='Makani / Geo Code')

    amenity_ids = fields.Many2many('hse.property.amenity', string='Building Amenities')
    property_ids = fields.One2many('hse.property', 'project_id', string='Units')
    document_ids = fields.One2many('hse.property.document', 'project_id', string='Documents')
    analytic_account_id = fields.Many2one('account.analytic.account', string='Analytic Account', copy=False,
                                          check_company=True)

    unit_count = fields.Integer(compute='_compute_stats', string='Unit Count')
    available_count = fields.Integer(compute='_compute_stats', string='Vacant')
    rented_count = fields.Integer(compute='_compute_stats', string='Rented')
    sold_count = fields.Integer(compute='_compute_stats', string='Sold')
    occupancy_rate = fields.Float(compute='_compute_stats', string='Occupancy (%)')
    annual_rent_roll = fields.Monetary(compute='_compute_stats', string='Annual Rent Roll')
    lease_count = fields.Integer(compute='_compute_stats', string='Active Leases')
    maintenance_count = fields.Integer(compute='_compute_stats', string='Open Requests')

    @api.depends('property_ids.state')
    def _compute_stats(self):
        Lease = self.env['hse.lease']
        Maint = self.env['hse.maintenance.request']
        lease_data = {
            project.id: (count, rent)
            for project, count, rent in Lease._read_group(
                [('project_id', 'in', self.ids), ('state', '=', 'active')],
                ['project_id'], ['__count', 'annual_rent:sum'])
        }
        maint_data = {
            project.id: count
            for project, count in Maint._read_group(
                [('project_id', 'in', self.ids), ('state', 'not in', ('done', 'cancel'))],
                ['project_id'], ['__count'])
        }
        for project in self:
            units = project.property_ids
            project.unit_count = len(units)
            project.available_count = len(units.filtered(lambda p: p.state == 'available'))
            project.rented_count = len(units.filtered(lambda p: p.state == 'rented'))
            project.sold_count = len(units.filtered(lambda p: p.state == 'sold'))
            leasable = units.filtered(lambda p: p.state not in ('draft', 'sold'))
            project.occupancy_rate = (project.rented_count / len(leasable) * 100.0) if leasable else 0.0
            count, rent = lease_data.get(project.id, (0, 0.0))
            project.lease_count = count
            project.annual_rent_roll = rent
            project.maintenance_count = maint_data.get(project.id, 0)

    def action_view_units(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hse_real_estate.action_hse_property')
        action['domain'] = [('project_id', '=', self.id)]
        action['context'] = {'default_project_id': self.id, 'search_default_group_by_floor': 1}
        return action

    def action_view_leases(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hse_real_estate.action_hse_lease')
        action['domain'] = [('project_id', '=', self.id)]
        return action

    def action_view_maintenance(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hse_real_estate.action_hse_maintenance_request')
        action['domain'] = [('project_id', '=', self.id)]
        return action

    def action_create_analytic_account(self):
        for project in self.filtered(lambda p: not p.analytic_account_id):
            plan = project.company_id.re_analytic_plan_id
            if not plan:
                raise UserError(_("Set a Property Analytic Plan in Real Estate settings first."))
            project.analytic_account_id = self.env['account.analytic.account'].create({
                'name': project.name,
                'code': project.code,
                'plan_id': plan.id,
                'company_id': project.company_id.id,
            })
        return True

    def action_open_units_wizard(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Generate Units'),
            'res_model': 'hse.unit.generate.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_project_id': self.id},
        }
