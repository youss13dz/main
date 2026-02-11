from odoo import models, fields, api

class TPLDashboard(models.TransientModel):
    _name = 'tpl.dashboard'
    _description = 'TPL Operations Dashboard'

    # Job Order counts
    count_job_draft = fields.Integer(compute='_compute_counts')
    count_job_in_progress = fields.Integer(compute='_compute_counts')
    count_job_done = fields.Integer(compute='_compute_counts')
    count_job_cancel = fields.Integer(compute='_compute_counts')

    # Inbound Order counts
    count_inbound_draft = fields.Integer(compute='_compute_counts')
    count_inbound_confirmed = fields.Integer(compute='_compute_counts')
    count_inbound_done = fields.Integer(compute='_compute_counts')
    count_inbound_cancel = fields.Integer(compute='_compute_counts')

    # Outbound Order counts
    count_outbound_draft = fields.Integer(compute='_compute_counts')
    count_outbound_confirmed = fields.Integer(compute='_compute_counts')
    count_outbound_done = fields.Integer(compute   ='_compute_counts')
    count_outbound_cancel = fields.Integer(compute='_compute_counts')

    # Service Order counts
    count_service_draft = fields.Integer(compute='_compute_counts')
    count_service_confirmed = fields.Integer(compute='_compute_counts')
    count_service_in_progress = fields.Integer(compute='_compute_counts')
    count_service_done = fields.Integer(compute='_compute_counts')
    count_service_cancel = fields.Integer(compute='_compute_counts')

    @api.model
    def _compute_counts(self):
        # Job Orders
        self.count_job_draft = self.env['tpl.job.order'].search_count([('state', '=', 'draft')])
        self.count_job_in_progress = self.env['tpl.job.order'].search_count([('state', '=', 'in_progress')])
        self.count_job_done = self.env['tpl.job.order'].search_count([('state', '=', 'done')])
        self.count_job_cancel = self.env['tpl.job.order'].search_count([('state', '=', 'cancel')])

        # Inbound Orders
        self.count_inbound_draft = self.env['tpl.inbound.order'].search_count([('state', '=', 'draft')])
        self.count_inbound_confirmed = self.env['tpl.inbound.order'].search_count([('state', '=', 'assigned')])
        self.count_inbound_done = self.env['tpl.inbound.order'].search_count([('state', '=', 'done')])
        self.count_inbound_cancel = self.env['tpl.inbound.order'].search_count([('state', '=', 'cancel')])

        # Outbound Orders
        self.count_outbound_draft = self.env['tpl.outbound.order'].search_count([('state', '=', 'draft')])
        self.count_outbound_confirmed = self.env['tpl.outbound.order'].search_count([('state', '=', 'assigned')])
        self.count_outbound_done = self.env['tpl.outbound.order'].search_count([('state', '=', 'done')])
        self.count_outbound_cancel = self.env['tpl.outbound.order'].search_count([('state', '=', 'cancel')])

        # Service Orders
        self.count_service_draft = self.env['tpl.service.order'].search_count([('state', '=', 'draft')])
        self.count_service_confirmed = self.env['tpl.service.order'].search_count([('state', '=', 'confirmed')])
        self.count_service_in_progress = self.env['tpl.service.order'].search_count([('state', '=', 'in_progress')])
        self.count_service_done = self.env['tpl.service.order'].search_count([('state', '=', 'done')])
        self.count_service_cancel = self.env['tpl.service.order'].search_count([('state', '=', 'cancel')])

    # Job Order Actions
    def action_view_job_draft(self):
        return {
            'name': 'Draft Job Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.job.order',
            'view_mode': 'list,form',
            'domain': [('state', '=', 'draft')],
            'target': 'current',
        }

    def action_view_job_in_progress(self):
        return {
            'name': 'In Progress Job Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.job.order',
            'view_mode': 'list,form',
            'domain': [('state', '=', 'in_progress')],
            'target': 'current',
        }

    def action_view_job_done(self):
        return {
            'name': 'Completed Job Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.job.order',
            'view_mode': 'list,form',
            'domain': [('state', '=', 'done')],
            'target': 'current',
        }

    def action_view_all_jobs(self):
        return {
            'name': 'All Job Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.job.order',
            'view_mode': 'list,form',
            'target': 'current',
        }

    # Inbound Order Actions
    def action_view_inbound_draft(self):
        return {
            'name': 'Draft Inbound Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.inbound.order',
            'view_mode': 'list,form',
            'domain': [('state', '=', 'draft')],
            'target': 'current',
        }

    def action_view_inbound_confirmed(self):
        return {
            'name': 'Confirmed Inbound Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.inbound.order',
            'view_mode': 'list,form',
            'domain': [('state', '=', 'confirmed')],
            'target': 'current',
        }

    def action_view_all_inbound(self):
        return {
            'name': 'All Inbound Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.inbound.order',
            'view_mode': 'list,form',
            'target': 'current',
        }

    # Outbound Order Actions
    def action_view_outbound_draft(self):
        return {
            'name': 'Draft Outbound Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.outbound.order',
            'view_mode': 'list,form',
            'domain': [('state', '=', 'draft')],
            'target': 'current',
        }

    def action_view_outbound_confirmed(self):
        return {
            'name': 'Confirmed Outbound Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.outbound.order',
            'view_mode': 'list,form',
            'domain': [('state', '=', 'confirmed')],
            'target': 'current',
        }

    def action_view_all_outbound(self):
        return {
            'name': 'All Outbound Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.outbound.order',
            'view_mode': 'list,form',
            'target': 'current',
        }

    # Service Order Actions
    def action_view_service_draft(self):
        return {
            'name': 'Draft Service Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.service.order',
            'view_mode': 'list,form',
            'domain': [('state', '=', 'draft')],
            'target': 'current',
        }

    def action_view_service_in_progress(self):
        return {
            'name': 'In Progress Service Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.service.order',
            'view_mode': 'list,form',
            'domain': [('state', '=', 'in_progress')],
            'target': 'current',
        }

    def action_view_all_services(self):
        return {
            'name': 'All Service Orders',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.service.order',
            'view_mode': 'list,form',
            'target': 'current',
        }