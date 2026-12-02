# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
{
    'name': 'HSE Real Estate',
    'version': '19.0.1.0.0',
    'category': 'Real Estate',
    'summary': 'Properties, tenancy contracts, PDC cheques, property sales, maintenance and owner statements',
    'description': """
HSE Real Estate - Property & Rental Management
==============================================
* Buildings / projects and units with bulk unit generation
* Tenancy contracts with rent schedules, deposits, recurring and one-time charges
* Post-dated cheque (PDC) register: deposit, clear, bounce, replace
* Automatic rent invoicing, overdue reminders, late fees
* Renewals, terminations and deposit settlement
* Property sales with payment plans (ready, off-plan, post-handover), transfer fees, commissions
* Maintenance requests with SLA, contractors, costs and re-charging
* Move-in / move-out inspections feeding deposit deductions
* Documents with expiry reminders
* Owner statements, rent roll, collections and occupancy analysis
* Tenant / owner / buyer portal
    """,
    'author': 'High Systems Electromechanics LLC',
    'maintainer': 'YL',
    'license': 'Other proprietary',
    'depends': ['mail', 'portal', 'account', 'contacts'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/sequence_data.xml',
        'data/product_data.xml',
        'data/config_data.xml',
        'data/cron_data.xml',
        'report/report_actions.xml',
        'report/report_templates.xml',
        'data/mail_template_data.xml',
        'views/config_views.xml',
        'views/project_views.xml',
        'views/property_views.xml',
        'views/lease_views.xml',
        'views/cheque_views.xml',
        'views/sale_views.xml',
        'views/maintenance_views.xml',
        'views/partner_move_views.xml',
        'views/res_config_settings_views.xml',
        'views/portal_templates.xml',
        'wizard/wizard_views.xml',
        'views/menus.xml',
    ],
    'demo': [
        'demo/demo_data.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'hse_real_estate/static/src/dashboard/**/*',
        ],
        'web.report_assets_common': [
            'hse_real_estate/static/src/scss/report.scss',
        ],
    },
    'images': ['static/description/banner.png'],
    'application': True,
    'installable': True,
}
