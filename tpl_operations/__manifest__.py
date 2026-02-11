{
    'name': 'TPL Operations Management',
    'version': '18.0.3.0.0',
    'category': 'Inventory/Logistics',
    'summary': 'Manage Third-Party Logistics operations with full service tracking',
    'description': """
TPL Operations Management
=========================
This module extends Odoo for Third-Party Logistics providers.
Features include:
* TPL Job Order management
* Operational management (Inbound, Outbound, Services)
* Service configuration with pricing
* Advanced lot tracking linked to clients and sales orders
* Operational dashboards
* Automated warehouse operation tracking
* Configurable billing rules engine
""",
    'author': 'Youssouf LAMMARI',
    'website': 'https://www.hsedubai.com',
    'depends': ['base', 'sale_management','spreadsheet', 'stock', 'account', 'mail'],
    'data': [
        'data/sequences.xml',
        'data/tpl_config_data.xml',
        'data/tpl_service_data.xml',
        'data/tpl_operation_type_data.xml',
        'security/ir.model.access.csv',
        'security/tpl_security.xml',
        'views/tpl_config_views.xml',
        # 'views/tpl_operation_views.xml',
        'views/tpl_operation_type_views.xml',
        'views/tpl_dashboard_views.xml',
        'views/tpl_job_order_views.xml',
        'views/tpl_inbound_order_views.xml',
        'views/tpl_outbound_order_views.xml',
        'views/tpl_service_order_views.xml',
        'views/tpl_service_order_line_views.xml',
        'views/tpl_storage_report_views.xml',
        'views/menus.xml',
        # 'views/product_inh_views.xml',
        'views/sale_order_views.xml',
        'views/stock_lot_views.xml',
        'views/stock_picking_views.xml',
        'wizard/tpl_invoice_period_wizard_view.xml',
        'wizard/tpl_service_wizard_views.xml',
    ],
    # 'post_init_hook': 'post_init_migrate_services',
    'demo': [],
    'application': True,
    'installable': True,
    'license': 'LGPL-3',
}