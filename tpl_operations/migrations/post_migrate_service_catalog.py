# -*- coding: utf-8 -*-
def post_init_migrate_services(cr, registry):
    from odoo import api, SUPERUSER_ID
    env = api.Environment(cr, SUPERUSER_ID, {})
    Catalog = env['tpl.service.catalog']
    # Legacy models
    MHS = env['tpl.material.handling.service'].search([])
    CFS = env['tpl.clearing.forwarding.service'].search([])
    LegacyTypes = env['tpl.service.type'].search([]) if env.models.get('tpl.service.type') else []
    StorageRates = env['tpl.storage.rate'].search([]) if env.models.get('tpl.storage.rate') else []

    # map to keep track
    mapping = {}

    for s in MHS:
        cat = Catalog.get_or_create_from_legacy(s, category='material', code_field='code')
        mapping.setdefault('material', []).append((s.id, cat.id))
    for s in CFS:
        cat = Catalog.get_or_create_from_legacy(s, category='clearing', code_field='code')
        mapping.setdefault('clearing', []).append((s.id, cat.id))
    for s in LegacyTypes:
        # best-effort mapping: try to infer category
        cat = Catalog.get_or_create_from_legacy(s, category=getattr(s,'category','custom'))
        mapping.setdefault('legacy_type', []).append((s.id, cat.id))
    for s in StorageRates:
        cat = Catalog.get_or_create_from_legacy(s, category='storage', code_field='name')
        mapping.setdefault('storage', []).append((s.id, cat.id))

    # Update existing service orders to point to catalog
    ServiceOrder = env['tpl.service.order']
    # map by legacy id to new catalog id for material and clearing
    mat_map = {old: new for old,new in mapping.get('material', [])}
    clear_map = {old: new for old,new in mapping.get('clearing', [])}
    # For each service order: if it references material_service_id or clearing_service_id, set service_catalog_id
    for so in ServiceOrder.search([]):
        new_cat = False
        if so.material_service_id and so.material_service_id.id in mat_map:
            new_cat = mat_map[so.material_service_id.id]
        elif so.clearing_service_id and so.clearing_service_id.id in clear_map:
            new_cat = clear_map[so.clearing_service_id.id]
        elif so.service_type:
            # try to find by name/code in catalog
            cat = Catalog.search([('name','ilike', so.service_type.name)], limit=1) if so.service_type else None
            if cat:
                new_cat = cat.id
        if new_cat:
            try:
                so.write({'service_catalog_id': new_cat})
            except Exception:
                # skip problematic writes
                continue

    # Logging summary
    env.cr.execute("SELECT count(*) FROM tpl_service_catalog")
    count = env.cr.fetchall()[0][0]
    env['ir.logging'].sudo().create({
        'name': 'tpl_operations: service catalog migration',
        'level': 'INFO',
        'type': 'server',
        'message': f'Created/verified {count} entries in tpl.service.catalog via migration.',
        'path': 'migrations.post_init_migrate_services',
    })
