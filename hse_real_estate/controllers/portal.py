# Part of HSE Real Estate. See LICENSE file for full copyright and licensing details.
import base64

from odoo import _, fields, http
from odoo.exceptions import AccessError, MissingError
from odoo.http import request
from odoo.tools import html_escape

from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager

PAGE_SIZE = 20
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB per attachment


class RealEstatePortal(CustomerPortal):

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _re_partner(self):
        return request.env.user.partner_id.commercial_partner_id

    def _re_lease_domain(self):
        return [('tenant_id', 'child_of', self._re_partner().id), ('state', '!=', 'draft')]

    def _re_property_domain(self):
        return [('owner_id', 'child_of', self._re_partner().id)]

    def _re_maintenance_domain(self):
        partner = self._re_partner()
        return ['|', ('tenant_id', 'child_of', partner.id), ('owner_id', 'child_of', partner.id)]

    def _re_purchase_domain(self):
        return [('buyer_id', 'child_of', self._re_partner().id), ('state', '!=', 'draft')]

    def _re_count(self, model, domain):
        Model = request.env[model]
        return Model.search_count(domain) if Model.has_access('read') else 0

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if 're_lease_count' in counters:
            values['re_lease_count'] = self._re_count('hse.lease', self._re_lease_domain())
        if 're_maintenance_count' in counters:
            values['re_maintenance_count'] = self._re_count('hse.maintenance.request', self._re_maintenance_domain())
        if 're_property_count' in counters:
            values['re_property_count'] = self._re_count('hse.property', self._re_property_domain())
        if 're_purchase_count' in counters:
            values['re_purchase_count'] = self._re_count('hse.property.sale', self._re_purchase_domain())
        return values

    def _re_list(self, model, domain, url, page, sortby, searchbar_sortings, page_name, values_key, filters=None,
                 filterby=None):
        Model = request.env[model]
        if filters and filterby in filters:
            domain = domain + filters[filterby]['domain']
        order = searchbar_sortings[sortby]['order']
        total = Model.search_count(domain)
        pager = portal_pager(url=url, url_args={'sortby': sortby, 'filterby': filterby}, total=total,
                             page=page, step=PAGE_SIZE)
        records = Model.search(domain, order=order, limit=PAGE_SIZE, offset=pager['offset'])
        request.session[f'my_{values_key}_history'] = records.ids[:100]
        values = self._prepare_portal_layout_values()
        values.update({
            values_key: records,
            'page_name': page_name,
            'pager': pager,
            'default_url': url,
            'searchbar_sortings': searchbar_sortings,
            'sortby': sortby,
            'searchbar_filters': filters or {},
            'filterby': filterby,
        })
        return values

    # ------------------------------------------------------------------
    # Tenancy contracts
    # ------------------------------------------------------------------
    @http.route(['/my/leases', '/my/leases/page/<int:page>'], type='http', auth='user', website=True)
    def portal_my_leases(self, page=1, sortby='date', filterby='running', **kw):
        sortings = {
            'date': {'label': _('Newest'), 'order': 'date_start desc, id desc'},
            'end': {'label': _('End Date'), 'order': 'date_end asc'},
            'name': {'label': _('Reference'), 'order': 'name'},
        }
        filters = {
            'all': {'label': _('All'), 'domain': []},
            'running': {'label': _('Running'), 'domain': [('state', 'in', ('confirmed', 'active'))]},
            'ended': {'label': _('Ended'), 'domain': [('state', 'in', ('expired', 'renewed', 'terminated'))]},
        }
        sortby = sortby if sortby in sortings else 'date'
        filterby = filterby if filterby in filters else 'running'
        values = self._re_list('hse.lease', self._re_lease_domain(), '/my/leases', page, sortby, sortings,
                               're_lease', 'leases', filters, filterby)
        return request.render('hse_real_estate.portal_my_leases', values)

    @http.route(['/my/leases/<int:lease_id>'], type='http', auth='public', website=True)
    def portal_my_lease(self, lease_id, access_token=None, report_type=None, download=False, **kw):
        try:
            lease_sudo = self._document_check_access('hse.lease', lease_id, access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        if report_type in ('html', 'pdf', 'text'):
            report = 'hse_real_estate.action_report_lease_statement' if kw.get('doc') == 'statement' \
                else 'hse_real_estate.action_report_lease_contract'
            return self._show_report(model=lease_sudo, report_type=report_type, report_ref=report, download=download)
        values = self._get_page_view_values(lease_sudo, access_token, {
            'lease': lease_sudo,
            'page_name': 're_lease',
            'documents': lease_sudo.document_ids.filtered('portal_visible'),
            'today': fields.Date.context_today(lease_sudo),
        }, 'my_leases_history', False, **kw)
        return request.render('hse_real_estate.portal_lease_page', values)

    # ------------------------------------------------------------------
    # Maintenance
    # ------------------------------------------------------------------
    @http.route(['/my/maintenance', '/my/maintenance/page/<int:page>'], type='http', auth='user', website=True)
    def portal_my_maintenance(self, page=1, sortby='date', filterby='open', **kw):
        sortings = {
            'date': {'label': _('Newest'), 'order': 'request_date desc, id desc'},
            'priority': {'label': _('Priority'), 'order': 'priority desc, request_date desc'},
        }
        filters = {
            'all': {'label': _('All'), 'domain': []},
            'open': {'label': _('Open'), 'domain': [('state', 'not in', ('done', 'cancel'))]},
            'done': {'label': _('Done'), 'domain': [('state', '=', 'done')]},
        }
        sortby = sortby if sortby in sortings else 'date'
        filterby = filterby if filterby in filters else 'open'
        values = self._re_list('hse.maintenance.request', self._re_maintenance_domain(), '/my/maintenance', page,
                               sortby, sortings, 're_maintenance', 'requests', filters, filterby)
        values['can_create'] = bool(self._re_portal_properties())
        return request.render('hse_real_estate.portal_my_maintenance', values)

    def _re_portal_properties(self):
        """Properties a portal user may raise requests for: units under a running lease, or owned units."""
        partner = self._re_partner()
        leases = request.env['hse.lease'].sudo().search([
            ('tenant_id', 'child_of', partner.id), ('state', 'in', ('confirmed', 'active'))])
        owned = request.env['hse.property'].sudo().search([('owner_id', 'child_of', partner.id)])
        return leases.property_id | owned

    @http.route(['/my/maintenance/<int:request_id>'], type='http', auth='public', website=True)
    def portal_my_maintenance_request(self, request_id, access_token=None, **kw):
        try:
            req_sudo = self._document_check_access('hse.maintenance.request', request_id, access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        if kw.get('rating') and req_sudo.state == 'done' and kw['rating'] in ('1', '2', '3', '4', '5'):
            req_sudo.tenant_rating = kw['rating']
        values = self._get_page_view_values(req_sudo, access_token, {
            'req': req_sudo,
            'page_name': 're_maintenance_request',
        }, 'my_requests_history', False, **kw)
        return request.render('hse_real_estate.portal_maintenance_page', values)

    @http.route(['/my/maintenance/new'], type='http', auth='user', website=True, methods=['GET', 'POST'])
    def portal_maintenance_new(self, **post):
        properties = self._re_portal_properties()
        if not properties:
            return request.redirect('/my/maintenance')
        categories = request.env['hse.maintenance.category'].sudo().search([])
        error = {}
        if request.httprequest.method == 'POST':
            try:
                prop_id = int(post.get('property_id') or 0)
            except ValueError:
                prop_id = 0
            prop = properties.filtered(lambda p: p.id == prop_id)
            title = (post.get('title') or '').strip()
            if not prop:
                error['property_id'] = _("Select a property.")
            if not title:
                error['title'] = _("Describe the issue in a few words.")
            if not error:
                category = categories.filtered(lambda c: str(c.id) == post.get('category_id'))[:1]
                priority = post.get('priority') if post.get('priority') in ('1', '2', '3') else '1'
                preferred = False
                if post.get('preferred_date'):
                    try:
                        preferred = fields.Datetime.to_datetime(post['preferred_date'].replace('T', ' ') + ':00')
                    except (ValueError, TypeError):
                        preferred = False
                description = html_escape(post.get('description') or '').replace('\n', '<br/>')
                partner = request.env.user.partner_id
                req = request.env['hse.maintenance.request'].sudo().with_company(prop.company_id).create({
                    'title': title[:200],
                    'property_id': prop.id,
                    'company_id': prop.company_id.id,
                    'tenant_id': partner.id,
                    'category_id': category.id,
                    'priority': priority,
                    'location_detail': (post.get('location_detail') or '')[:200],
                    'description': f"<p>{description}</p>" if description else False,
                    'preferred_date': preferred,
                    'access_permission': bool(post.get('access_permission')),
                    'source': 'portal',
                })
                self._re_attach_files(req)
                return request.redirect(req.get_portal_url())
        values = self._prepare_portal_layout_values()
        values.update({
            'page_name': 're_maintenance_new',
            'properties': properties,
            'categories': categories,
            'error': error,
            'post': post,
        })
        return request.render('hse_real_estate.portal_maintenance_new', values)

    def _re_attach_files(self, record):
        files = request.httprequest.files.getlist('attachments')
        Attachment = request.env['ir.attachment'].sudo()
        for upload in files[:5]:
            if not upload or not upload.filename:
                continue
            data = upload.read()
            if not data or len(data) > MAX_UPLOAD_SIZE:
                continue
            attachment = Attachment.create({
                'name': upload.filename,
                'datas': base64.b64encode(data),
                'res_model': record._name,
                'res_id': record.id,
            })
            record.message_post(body=_("Photo / file added from the portal."), attachment_ids=attachment.ids,
                                author_id=request.env.user.partner_id.id, message_type='comment',
                                subtype_xmlid='mail.mt_note')

    # ------------------------------------------------------------------
    # Owner: properties
    # ------------------------------------------------------------------
    @http.route(['/my/properties', '/my/properties/page/<int:page>'], type='http', auth='user', website=True)
    def portal_my_properties(self, page=1, sortby='name', **kw):
        sortings = {
            'name': {'label': _('Name'), 'order': 'name'},
            'state': {'label': _('Status'), 'order': 'state, name'},
        }
        sortby = sortby if sortby in sortings else 'name'
        values = self._re_list('hse.property', self._re_property_domain(), '/my/properties', page, sortby, sortings,
                               're_property', 'properties')
        return request.render('hse_real_estate.portal_my_properties', values)

    @http.route(['/my/properties/<int:property_id>'], type='http', auth='user', website=True)
    def portal_my_property(self, property_id, **kw):
        prop = request.env['hse.property'].search(self._re_property_domain() + [('id', '=', property_id)], limit=1)
        if not prop:
            return request.redirect('/my/properties')
        prop_sudo = prop.sudo()
        values = self._prepare_portal_layout_values()
        values.update({
            'prop': prop_sudo,
            'page_name': 're_property',
            'leases': prop_sudo.lease_ids.filtered(lambda l: l.state not in ('draft', 'cancel')),
            'requests': prop_sudo.maintenance_ids.sorted('request_date', reverse=True)[:10],
            'documents': prop_sudo.document_ids.filtered('portal_visible'),
        })
        return request.render('hse_real_estate.portal_property_page', values)

    # ------------------------------------------------------------------
    # Buyer: purchases
    # ------------------------------------------------------------------
    @http.route(['/my/purchases', '/my/purchases/page/<int:page>'], type='http', auth='user', website=True)
    def portal_my_purchases(self, page=1, sortby='date', **kw):
        sortings = {'date': {'label': _('Newest'), 'order': 'booking_date desc, id desc'}}
        values = self._re_list('hse.property.sale', self._re_purchase_domain(), '/my/purchases', page, 'date',
                               sortings, 're_purchase', 'purchases')
        return request.render('hse_real_estate.portal_my_purchases', values)

    @http.route(['/my/purchases/<int:sale_id>'], type='http', auth='public', website=True)
    def portal_my_purchase(self, sale_id, access_token=None, report_type=None, download=False, **kw):
        try:
            sale_sudo = self._document_check_access('hse.property.sale', sale_id, access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        if report_type in ('html', 'pdf', 'text'):
            return self._show_report(model=sale_sudo, report_type=report_type,
                                     report_ref='hse_real_estate.action_report_property_sale', download=download)
        values = self._get_page_view_values(sale_sudo, access_token, {
            'sale': sale_sudo,
            'page_name': 're_purchase',
        }, 'my_purchases_history', False, **kw)
        return request.render('hse_real_estate.portal_purchase_page', values)

    # ------------------------------------------------------------------
    # Documents
    # ------------------------------------------------------------------
    @http.route(['/my/re/document/<int:document_id>'], type='http', auth='user', website=True)
    def portal_re_document(self, document_id, **kw):
        doc = request.env['hse.property.document'].browse(document_id)
        try:
            doc.check_access('read')
        except (AccessError, MissingError):
            return request.not_found()
        doc_sudo = doc.sudo()
        if not doc_sudo.exists() or not doc_sudo.portal_visible or not doc_sudo.attachment:
            return request.not_found()
        return request.env['ir.binary']._get_stream_from(doc_sudo, 'attachment', filename=doc_sudo.attachment_name) \
            .get_response(as_attachment=True)
