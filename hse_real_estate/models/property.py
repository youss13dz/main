# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .res_company import AREA_UNITS

PROPERTY_STATES = [
    ('draft', 'Draft'),
    ('available', 'Available'),
    ('reserved', 'Reserved'),
    ('rented', 'Rented'),
    ('sold', 'Sold'),
    ('unavailable', 'Unavailable'),
]

RENT_UNITS = [('month', 'per Month'), ('year', 'per Year')]

ADDRESS_FIELDS = ('street', 'street2', 'zip', 'city', 'area_name', 'state_id', 'country_id',
                  'latitude', 'longitude')


class HseProperty(models.Model):
    _name = 'hse.property'
    _description = 'Property / Unit'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'image.mixin']
    _order = 'project_id, floor, unit_number, name'
    _check_company_auto = True
    _rec_names_search = ['name', 'reference', 'unit_number']

    name = fields.Char(required=True, tracking=True, index='trigram')
    reference = fields.Char(string='Reference', copy=False, readonly=True, default=lambda self: _('New'), index=True)
    active = fields.Boolean(default=True)
    color = fields.Integer()
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    state = fields.Selection(PROPERTY_STATES, default='draft', required=True, tracking=True, index=True,
                             group_expand=True)

    # Classification
    project_id = fields.Many2one('hse.property.project', string='Building / Project', check_company=True,
                                 tracking=True, index=True)
    type_id = fields.Many2one('hse.property.type', string='Property Type', required=True, tracking=True)
    category = fields.Selection(related='type_id.category', store=True)
    purpose = fields.Selection([('rent', 'For Rent'), ('sale', 'For Sale'), ('both', 'Rent or Sale')],
                               default='rent', required=True, tracking=True)
    tag_ids = fields.Many2many('hse.property.tag', string='Tags')
    unit_number = fields.Char(string='Unit No.')
    floor = fields.Integer()
    owner_id = fields.Many2one('res.partner', string='Owner / Landlord', tracking=True, index=True,
                               compute='_compute_owner_id', store=True, readonly=False, precompute=True)
    manager_id = fields.Many2one('res.users', string='Property Manager', domain=[('share', '=', False)],
                                 compute='_compute_manager_id', store=True, readonly=False, precompute=True,
                                 tracking=True)
    management_fee_percent = fields.Float(
        string='Management Fee (%)', compute='_compute_management_fee', store=True, readonly=False,
        help="Fee retained on rent collected for the owner. Used on the owner statement.")

    # Address
    street = fields.Char(compute='_compute_address', store=True, readonly=False)
    street2 = fields.Char(compute='_compute_address', store=True, readonly=False)
    zip = fields.Char(compute='_compute_address', store=True, readonly=False)
    city = fields.Char(compute='_compute_address', store=True, readonly=False, index=True)
    area_name = fields.Char(string='District / Area', compute='_compute_address', store=True, readonly=False)
    state_id = fields.Many2one('res.country.state', string='State / Emirate', compute='_compute_address',
                               store=True, readonly=False, domain="[('country_id', '=?', country_id)]")
    country_id = fields.Many2one('res.country', compute='_compute_address', store=True, readonly=False)
    latitude = fields.Float(digits=(10, 7), compute='_compute_address', store=True, readonly=False)
    longitude = fields.Float(digits=(10, 7), compute='_compute_address', store=True, readonly=False)
    full_address = fields.Char(compute='_compute_full_address')

    # Registration / utility identifiers (Gulf)
    title_deed_number = fields.Char(string='Title Deed No.')
    plot_number = fields.Char(string='Plot No.')
    municipality_number = fields.Char(string='Municipality No.')
    premise_number = fields.Char(string='Utility Premise No.', help="Electricity & water premise number (e.g. DEWA / ADDC / SEWA).")
    makani_number = fields.Char(string='Makani / Geo Code')

    # Specifications
    area_unit = fields.Selection(AREA_UNITS, default=lambda self: self.env.company.re_area_unit or 'sqft', required=True)
    built_up_area = fields.Float(string='Built-up Area')
    plot_area = fields.Float(string='Plot Area')
    usable_area = fields.Float(string='Usable / Carpet Area')
    balcony_area = fields.Float(string='Balcony / Terrace Area')
    bedrooms = fields.Integer()
    is_studio = fields.Boolean(string='Studio')
    bathrooms = fields.Integer()
    parking_spaces = fields.Integer(string='Parking Spaces')
    furnishing = fields.Selection([
        ('unfurnished', 'Unfurnished'), ('semi', 'Semi-Furnished'), ('furnished', 'Fully Furnished')],
        default='unfurnished')
    view_type = fields.Char(string='View', help="e.g. Sea view, Park view, Community view")
    facing = fields.Selection([
        ('n', 'North'), ('s', 'South'), ('e', 'East'), ('w', 'West'),
        ('ne', 'North-East'), ('nw', 'North-West'), ('se', 'South-East'), ('sw', 'South-West')])
    year_built = fields.Integer()
    ready_date = fields.Date(string='Available From')
    amenity_ids = fields.Many2many('hse.property.amenity', string='Amenities')
    description = fields.Html()
    internal_note = fields.Text()

    # Pricing
    rent_amount = fields.Monetary(string='Rent', tracking=True)
    rent_unit = fields.Selection(RENT_UNITS, default='year', required=True)
    annual_rent_expected = fields.Monetary(compute='_compute_annual_rent_expected', string='Expected Annual Rent',
                                           store=True)
    rent_per_area = fields.Monetary(compute='_compute_rent_figures', string='Annual Rent / Area')
    service_charge_per_area = fields.Monetary(string='Service Charge / Area / Year')
    service_charge_annual = fields.Monetary(compute='_compute_rent_figures', string='Annual Service Charge')
    security_deposit_percent = fields.Float(string='Default Deposit (%)', default=5.0,
                                            help="Security deposit as a percentage of the annual rent.")
    sale_price = fields.Monetary(tracking=True)
    sale_price_per_area = fields.Monetary(compute='_compute_rent_figures', string='Price / Area')
    payment_plan_id = fields.Many2one('hse.payment.plan', string='Default Payment Plan', check_company=True)

    # Media & extra info
    image_ids = fields.One2many('hse.property.image', 'property_id', string='Gallery')
    floor_plan_ids = fields.One2many('hse.property.floor.plan', 'property_id', string='Floor Plans')
    nearby_ids = fields.One2many('hse.property.nearby', 'property_id', string='Nearby Places')
    document_ids = fields.One2many('hse.property.document', 'property_id', string='Documents')
    analytic_account_id = fields.Many2one('account.analytic.account', string='Analytic Account',
                                          compute='_compute_analytic_account', store=True, readonly=False,
                                          check_company=True, copy=False)

    # Relations & computed occupancy
    lease_ids = fields.One2many('hse.lease', 'property_id', string='Tenancy Contracts')
    sale_ids = fields.One2many('hse.property.sale', 'property_id', string='Sales')
    maintenance_ids = fields.One2many('hse.maintenance.request', 'property_id', string='Maintenance')
    current_lease_id = fields.Many2one('hse.lease', compute='_compute_current_lease', string='Current Lease')
    current_tenant_id = fields.Many2one('res.partner', compute='_compute_current_lease', string='Current Tenant')
    lease_end_date = fields.Date(compute='_compute_current_lease', string='Lease Ends')
    lease_count = fields.Integer(compute='_compute_counts')
    sale_count = fields.Integer(compute='_compute_counts')
    maintenance_count = fields.Integer(compute='_compute_counts')
    document_count = fields.Integer(compute='_compute_counts')
    invoice_count = fields.Integer(compute='_compute_counts')

    _reference_company_uniq = models.Constraint(
        'UNIQUE(reference, company_id)', 'The property reference must be unique per company.')

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------
    @api.depends('project_id')
    def _compute_owner_id(self):
        for prop in self:
            if prop.project_id.owner_id and not prop.owner_id:
                prop.owner_id = prop.project_id.owner_id

    @api.depends('project_id')
    def _compute_manager_id(self):
        for prop in self:
            if prop.project_id.manager_id:
                prop.manager_id = prop.project_id.manager_id
            elif not prop.manager_id:
                prop.manager_id = self.env.user

    @api.depends('owner_id')
    def _compute_management_fee(self):
        for prop in self:
            if prop.owner_id:
                prop.management_fee_percent = prop.owner_id.re_management_fee_percent

    @api.depends('project_id')
    def _compute_address(self):
        for prop in self:
            project = prop.project_id
            if not project:
                continue
            for fname in ADDRESS_FIELDS:
                prop[fname] = project[fname]

    @api.depends('project_id')
    def _compute_analytic_account(self):
        for prop in self:
            if not prop.analytic_account_id and prop.project_id.analytic_account_id:
                prop.analytic_account_id = prop.project_id.analytic_account_id

    @api.depends('street', 'street2', 'area_name', 'city', 'state_id', 'country_id')
    def _compute_full_address(self):
        for prop in self:
            parts = [prop.street, prop.street2, prop.area_name, prop.city, prop.state_id.name, prop.country_id.name]
            prop.full_address = ', '.join(p for p in parts if p)

    @api.depends('rent_amount', 'rent_unit')
    def _compute_annual_rent_expected(self):
        for prop in self:
            prop.annual_rent_expected = prop.rent_amount * 12 if prop.rent_unit == 'month' else prop.rent_amount

    @api.depends('rent_amount', 'rent_unit', 'built_up_area', 'service_charge_per_area', 'sale_price')
    def _compute_rent_figures(self):
        for prop in self:
            annual = prop.rent_amount * 12 if prop.rent_unit == 'month' else prop.rent_amount
            area = prop.built_up_area or prop.usable_area
            prop.rent_per_area = annual / area if area else 0.0
            prop.service_charge_annual = prop.service_charge_per_area * area
            prop.sale_price_per_area = prop.sale_price / area if area else 0.0

    def _compute_current_lease(self):
        today = fields.Date.context_today(self)
        leases = self.env['hse.lease'].search([
            ('property_id', 'in', self.ids), ('state', 'in', ('confirmed', 'active')),
        ], order='date_start desc')
        for prop in self:
            prop_leases = leases.filtered(lambda l: l.property_id == prop)
            current = prop_leases.filtered(lambda l: l.state == 'active')[:1] or \
                prop_leases.filtered(lambda l: l.date_start <= today)[:1] or prop_leases[:1]
            prop.current_lease_id = current
            prop.current_tenant_id = current.tenant_id
            prop.lease_end_date = current.date_end

    def _compute_counts(self):
        def _count(model, field, domain=None):
            return dict(self.env[model]._read_group(
                [(field, 'in', self.ids)] + (domain or []), [field], ['__count']))
        leases = _count('hse.lease', 'property_id')
        sales = _count('hse.property.sale', 'property_id')
        maint = _count('hse.maintenance.request', 'property_id')
        docs = _count('hse.property.document', 'property_id')
        invoices = _count('account.move', 're_property_id')
        for prop in self:
            prop.lease_count = leases.get(prop, 0)
            prop.sale_count = sales.get(prop, 0)
            prop.maintenance_count = maint.get(prop, 0)
            prop.document_count = docs.get(prop, 0)
            prop.invoice_count = invoices.get(prop, 0)

    @api.depends('name', 'reference')
    @api.depends_context('re_short_name', 'website_id')
    def _compute_display_name(self):
        # public website pages (and their slugs) show the plain name
        short = self.env.context.get('re_short_name') or self.env.context.get('website_id')
        for prop in self:
            if prop.reference and prop.reference != _('New') and not short:
                prop.display_name = f"[{prop.reference}] {prop.name or ''}"
            else:
                prop.display_name = prop.name or ''

    # ------------------------------------------------------------------
    # Constraints & CRUD
    # ------------------------------------------------------------------
    @api.constrains('rent_amount', 'sale_price', 'built_up_area', 'bedrooms', 'bathrooms')
    def _check_positive_values(self):
        for prop in self:
            if min(prop.rent_amount, prop.sale_price, prop.built_up_area, prop.bedrooms, prop.bathrooms) < 0:
                raise ValidationError(_("Prices, areas and room counts cannot be negative."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('reference', _('New')) == _('New'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['reference'] = self.env['ir.sequence'].with_company(company).next_by_code('hse.property') or _('New')
        props = super().create(vals_list)
        props.owner_id.filtered(lambda p: not p.re_is_owner).write({'re_is_owner': True})
        return props

    def write(self, vals):
        res = super().write(vals)
        if vals.get('owner_id'):
            self.owner_id.filtered(lambda p: not p.re_is_owner).write({'re_is_owner': True})
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_used(self):
        if self.lease_ids.filtered(lambda l: l.state not in ('draft', 'cancel')) or \
                self.sale_ids.filtered(lambda s: s.state not in ('draft', 'cancel')):
            raise UserError(_("You cannot delete a property that has tenancy contracts or sales. Archive it instead."))

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        for prop, vals in zip(self, vals_list):
            vals.setdefault('name', _("%s (copy)", prop.name))
            vals['state'] = 'draft'
        return vals_list

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------
    def _update_occupancy_state(self):
        """Recompute the commercial state from leases and sales.
        Manual states (draft / unavailable) are only overridden by an actual occupation."""
        today = fields.Date.context_today(self)
        for prop in self:
            sales = prop.sale_ids
            leases = prop.lease_ids
            if sales.filtered(lambda s: s.state == 'done'):
                new_state = 'sold'
            elif leases.filtered(lambda l: l.state == 'active'):
                new_state = 'rented'
            elif sales.filtered(lambda s: s.state in ('booked', 'confirmed')) or \
                    leases.filtered(lambda l: l.state == 'confirmed' and l.date_start > today):
                new_state = 'reserved'
            elif prop.state in ('rented', 'sold', 'reserved'):
                new_state = 'available'
            else:
                new_state = prop.state
            if new_state != prop.state:
                prop.state = new_state

    def action_set_available(self):
        for prop in self:
            if prop.state in ('rented', 'sold'):
                raise UserError(_("%s is occupied. Close its lease or sale first.", prop.display_name))
        self.write({'state': 'available'})

    def action_set_unavailable(self):
        self.write({'state': 'unavailable'})

    def action_set_draft(self):
        self.write({'state': 'draft'})

    def action_create_analytic_account(self):
        for prop in self.filtered(lambda p: not p.analytic_account_id):
            plan = prop.company_id.re_analytic_plan_id
            if not plan:
                raise UserError(_("Set a Property Analytic Plan in Real Estate settings first."))
            prop.analytic_account_id = self.env['account.analytic.account'].create({
                'name': prop.display_name,
                'code': prop.reference,
                'plan_id': plan.id,
                'company_id': prop.company_id.id,
            })
        return True

    def _get_rent_product(self):
        self.ensure_one()
        company = self.company_id
        if self.category in ('commercial', 'industrial'):
            product = company.re_rent_commercial_product_id or company.re_rent_residential_product_id
        else:
            product = company.re_rent_residential_product_id or company.re_rent_commercial_product_id
        if not product:
            raise UserError(_("Configure the rent products in Real Estate > Configuration > Settings."))
        return product

    def _get_analytic_distribution(self):
        self.ensure_one()
        account = self.analytic_account_id or self.project_id.analytic_account_id
        return {str(account.id): 100} if account else False

    # ------------------------------------------------------------------
    # Smart buttons / actions
    # ------------------------------------------------------------------
    def _action_related(self, xmlid, domain, context=None):
        action = self.env['ir.actions.act_window']._for_xml_id(xmlid)
        action['domain'] = domain
        action['context'] = context or {}
        return action

    def action_view_leases(self):
        self.ensure_one()
        return self._action_related('hse_real_estate.action_hse_lease', [('property_id', '=', self.id)],
                                    {'default_property_id': self.id})

    def action_view_sales(self):
        self.ensure_one()
        return self._action_related('hse_real_estate.action_hse_property_sale', [('property_id', '=', self.id)],
                                    {'default_property_id': self.id})

    def action_view_maintenance(self):
        self.ensure_one()
        return self._action_related('hse_real_estate.action_hse_maintenance_request',
                                    [('property_id', '=', self.id)], {'default_property_id': self.id})

    def action_view_documents(self):
        self.ensure_one()
        return self._action_related('hse_real_estate.action_hse_property_document',
                                    [('property_id', '=', self.id)], {'default_property_id': self.id})

    def action_view_invoices(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_out_invoice_type')
        action['domain'] = [('re_property_id', '=', self.id)]
        action['context'] = {'create': False}
        return action

    def action_new_lease(self):
        self.ensure_one()
        if self.state in ('rented', 'sold'):
            raise UserError(_("This property is not available for a new lease."))
        return {
            'type': 'ir.actions.act_window',
            'name': _('New Tenancy Contract'),
            'res_model': 'hse.lease',
            'view_mode': 'form',
            'context': {'default_property_id': self.id},
        }

    def action_new_sale(self):
        self.ensure_one()
        if self.state == 'sold':
            raise UserError(_("This property is already sold."))
        return {
            'type': 'ir.actions.act_window',
            'name': _('New Sale'),
            'res_model': 'hse.property.sale',
            'view_mode': 'form',
            'context': {'default_property_id': self.id},
        }

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    @api.model
    def get_dashboard_data(self):
        """Aggregated figures for the Real Estate dashboard (current companies)."""
        company_ids = self.env.companies.ids
        today = fields.Date.context_today(self)
        currency = self.env.company.currency_id
        Lease = self.env['hse.lease']
        Inst = self.env['hse.lease.installment']
        Cheque = self.env['hse.cheque']
        Maint = self.env['hse.maintenance.request']
        Sale = self.env['hse.property.sale']
        cdomain = [('company_id', 'in', company_ids)]

        props = dict(self._read_group(cdomain, ['state'], ['__count']))
        total = sum(props.values())
        leasable = total - props.get('draft', 0) - props.get('sold', 0)
        rented = props.get('rented', 0)

        month_start = today.replace(day=1)
        next_month = fields.Date.add(month_start, months=1)
        due_month = Inst.search(cdomain + [('due_date', '>=', month_start), ('due_date', '<', next_month),
                                           ('state', '!=', 'cancel')])
        overdue = Inst.search(cdomain + [('is_overdue', '=', True)])
        expiring = Lease.search(cdomain + [('state', '=', 'active'),
                                           ('date_end', '<=', fields.Date.add(today, days=90))],
                                order='date_end asc')
        cheques_week = Cheque.search(cdomain + [('state', '=', 'received'),
                                                ('cheque_date', '<=', fields.Date.add(today, days=7))],
                                     order='cheque_date asc')
        open_maint = Maint.search(cdomain + [('state', 'not in', ('done', 'cancel'))])
        active_leases = Lease.search(cdomain + [('state', '=', 'active')])
        sales_open = Sale.search(cdomain + [('state', 'in', ('booked', 'confirmed'))])

        def _fmt_date(d):
            return fields.Date.to_string(d) if d else ''

        return {
            'currency_id': currency.id,
            'kpi': {
                'properties': total,
                'available': props.get('available', 0),
                'rented': rented,
                'reserved': props.get('reserved', 0),
                'sold': props.get('sold', 0),
                'unavailable': props.get('unavailable', 0),
                'occupancy': round(rented / leasable * 100, 1) if leasable else 0.0,
                'active_leases': len(active_leases),
                'rent_roll': sum(active_leases.mapped('annual_rent')),
                'due_month': sum(due_month.mapped('total_amount')),
                'collected_month': sum(due_month.mapped('amount_paid')),
                'overdue_amount': sum(overdue.mapped('amount_residual')),
                'overdue_count': len(overdue),
                'expiring_count': len(expiring),
                'cheques_count': len(cheques_week),
                'cheques_amount': sum(cheques_week.mapped('amount')),
                'maintenance_open': len(open_maint),
                'maintenance_urgent': len(open_maint.filtered(lambda m: m.priority in ('2', '3'))),
                'sales_open': len(sales_open),
                'sales_value': sum(sales_open.mapped('net_price')),
            },
            'expiring': [{
                'id': l.id, 'name': l.name, 'property': l.property_id.display_name,
                'tenant': l.tenant_id.display_name, 'date_end': _fmt_date(l.date_end),
                'days': (l.date_end - today).days, 'rent': l.annual_rent,
            } for l in expiring[:8]],
            'overdue': [{
                'id': i.id, 'lease': i.lease_id.name, 'tenant': i.lease_id.tenant_id.display_name,
                'property': i.lease_id.property_id.display_name, 'due_date': _fmt_date(i.due_date),
                'days': (today - i.due_date).days, 'amount': i.amount_residual,
            } for i in overdue.sorted('due_date')[:8]],
            'cheques': [{
                'id': c.id, 'name': c.name, 'bank': c.bank_id.name or '', 'partner': c.partner_id.display_name,
                'date': _fmt_date(c.cheque_date), 'amount': c.amount,
                'late': c.cheque_date < today,
            } for c in cheques_week[:8]],
            'occupancy_by_project': [{
                'id': p.id, 'name': p.name, 'units': p.unit_count, 'rented': p.rented_count,
                'available': p.available_count, 'rate': round(p.occupancy_rate, 1),
            } for p in self.env['hse.property.project'].search(cdomain, limit=8)
                .sorted(lambda p: -p.unit_count)],
        }
