from odoo import models, fields, api
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)

class StockPicking(models.Model):
    _inherit = 'stock.picking'

    tpl_job_id = fields.Many2one(
        'tpl.job.order',
        string='TPL Job Order',
        help="The TPL Job Order this transfer is associated with.",
        ondelete='set null',
        compute='_compute_tpl_job_id',
        store=True,
        readonly=False,
    )

    tpl_inbound_order_id = fields.Many2one(
        'tpl.inbound.order',
        string='TPL Inbound Order',
        help="The TPL Inbound Order that created this transfer",
        readonly=True,
        copy=False
    )

    tpl_outbound_order_id = fields.Many2one(
        'tpl.outbound.order',
        string='TPL Outbound Order',
        help="The TPL Outbound Order that created this transfer",
        readonly=True,
        copy=False
    )

    is_tpl_operation = fields.Boolean(
        string='Is TPL Operation',
        compute='_compute_is_tpl_operation',
        store=True
    )

    @api.depends('tpl_job_id', 'tpl_inbound_order_id', 'tpl_outbound_order_id')
    def _compute_is_tpl_operation(self):
        for picking in self:
            picking.is_tpl_operation = bool(
                picking.tpl_job_id or
                picking.tpl_inbound_order_id or
                picking.tpl_outbound_order_id
            )

    @api.depends('partner_id', 'sale_id', 'origin', 'tpl_inbound_order_id', 'tpl_outbound_order_id')
    def _compute_tpl_job_id(self):
        for picking in self:
            # If already set or not a relevant picking type, skip
            if picking.tpl_job_id or picking.picking_type_id.code not in ['incoming', 'outgoing']:
                continue

            # Priority 1: Direct link from inbound/outbound order
            if picking.tpl_inbound_order_id:
                picking.tpl_job_id = picking.tpl_inbound_order_id.job_id
                continue

            if picking.tpl_outbound_order_id:
                picking.tpl_job_id = picking.tpl_outbound_order_id.job_id
                continue

            # Priority 2: Link via sale order
            if picking.sale_id and picking.partner_id:
                domain = [
                    ('sale_order_id', '=', picking.sale_id.id),
                    ('client_id', '=', picking.partner_id.id),
                    ('state', '=', 'in_progress')
                ]
                job = self.env['tpl.job.order'].search(domain, limit=1)
                if job:
                    picking.tpl_job_id = job
                    continue

            # Priority 3: Link via partner and most recent active job
            if picking.partner_id:
                domain = [
                    ('client_id', '=', picking.partner_id.id),
                    ('state', '=', 'in_progress')
                ]
                job = self.env['tpl.job.order'].search(domain, order='create_date desc', limit=1)
                if job:
                    picking.tpl_job_id = job

    def button_validate(self):
        """Override validate to trigger recomputation and handle TPL-specific logic"""
        # Store original state for comparison
        original_state = self.state

        result = super(StockPicking, self).button_validate()

        # After validation, handle TPL-specific logic
        if self.is_tpl_operation:
            # Update linked inbound/outbound order state if transfer is done
            self._update_linked_order_state()

            # Trigger recomputation of the counters
            if self.tpl_job_id:
                self.tpl_job_id._compute_wh_movements()
                self._create_service_orders_if_needed()

        return result

    def _update_linked_order_state(self):
        """Update the state of linked inbound/outbound orders when transfer is completed"""
        if self.state == 'done':
            if self.tpl_inbound_order_id and self.tpl_inbound_order_id.state != 'done':
                self.tpl_inbound_order_id.write({'state': 'done'})
                _logger.info("Marked inbound order %s as done", self.tpl_inbound_order_id.name)

            if self.tpl_outbound_order_id and self.tpl_outbound_order_id.state != 'done':
                self.tpl_outbound_order_id.write({'state': 'done'})
                _logger.info("Marked outbound order %s as done", self.tpl_outbound_order_id.name)

    def _create_service_orders_if_needed(self):
        """Automatically create service orders based on transfer type"""
        if not self.tpl_job_id or self.state != 'done':
            return

        try:
            if self.picking_type_code == 'incoming':
                # Check if unloading service is needed
                self._create_unloading_service()

            elif self.picking_type_code == 'outgoing':
                # Check if delivery service is needed
                self._create_delivery_service()

        except Exception as e:
            _logger.error("Failed to create service orders for picking %s: %s", self.name, str(e))

    def _create_unloading_service(self):
        """Create unloading service order for inbound transfers"""
        # Récupérer le type de service "Unloading"
        service_type = self.env['tpl.service.type'].search([('name', '=', 'Unloading')], limit=1)
        if not service_type:
            raise UserError(_("Service Type 'Unloading' not found. Please configure it."))

        # Vérifier si un service existe déjà
        existing_service = self.env['tpl.service.order'].search([
            ('job_id', '=', self.tpl_job_id.id),
            ('service_type', '=', service_type.id),
            ('state', '!=', 'cancel')
        ], limit=1)

        if not existing_service:
            service_vals = {
                'job_id': self.tpl_job_id.id,
                'service_type': service_type.id,
                'instructions': f"Unloading service for transfer {self.name}",
                'state': 'done',  # Marqué comme fait car le transfert est terminé
            }
            self.env['tpl.service.order'].create(service_vals)
            _logger.info("Created unloading service for transfer %s", self.name)


    def _create_delivery_service(self):
        """Create delivery service order for outbound transfers"""
        # Récupérer le type de service "Loading"
        service_type = self.env['tpl.service.type'].search([('name', '=', 'Loading')], limit=1)
        if not service_type:
            raise UserError(_("Service Type 'Loading' not found. Please configure it."))

        # Vérifier si un service existe déjà
        existing_service = self.env['tpl.service.order'].search([
            ('job_id', '=', self.tpl_job_id.id),
            ('service_type', '=', service_type.id),
            ('state', '!=', 'cancel')
        ], limit=1)

        if not existing_service:
            service_vals = {
                'job_id': self.tpl_job_id.id,
                'service_type': service_type.id,
                'instructions': f"Loading service for transfer {self.name}",
                'state': 'done',  # Marqué comme fait car le transfert est terminé
            }
            self.env['tpl.service.order'].create(service_vals)
            _logger.info("Created loading service for transfer %s", self.name)


    def action_cancel(self):
        """Override cancel to trigger recomputation and update linked orders"""
        result = super(StockPicking, self).action_cancel()

        if self.is_tpl_operation:
            # Update linked order state if needed
            if self.tpl_inbound_order_id and self.tpl_inbound_order_id.state == 'confirmed':
                self.tpl_inbound_order_id.write({'state': 'draft'})

            if self.tpl_outbound_order_id and self.tpl_outbound_order_id.state == 'confirmed':
                self.tpl_outbound_order_id.write({'state': 'draft'})

            # Trigger recomputation
            if self.tpl_job_id:
                self.tpl_job_id._compute_wh_movements()

        return result

    def action_toggle_done(self):
        """Override toggle done to trigger recomputation"""
        result = super(StockPicking, self).action_toggle_done()

        if self.is_tpl_operation and self.tpl_job_id:
            self.tpl_job_id._compute_wh_movements()

        return result

    def action_view_tpl_job(self):
        """Action to view the linked TPL Job"""
        self.ensure_one()
        if not self.tpl_job_id:
            raise UserError("No TPL Job Order linked to this transfer.")

        return {
            'name': 'TPL Job Order',
            'type': 'ir.actions.act_window',
            'res_model': 'tpl.job.order',
            'view_mode': 'form',
            'res_id': self.tpl_job_id.id,
            'target': 'current',
        }

    def action_view_linked_order(self):
        """Action to view the linked inbound/outbound order"""
        self.ensure_one()
        if self.tpl_inbound_order_id:
            return {
                'name': 'Inbound Order',
                'type': 'ir.actions.act_window',
                'res_model': 'tpl.inbound.order',
                'view_mode': 'form',
                'res_id': self.tpl_inbound_order_id.id,
                'target': 'current',
            }
        elif self.tpl_outbound_order_id:
            return {
                'name': 'Outbound Order',
                'type': 'ir.actions.act_window',
                'res_model': 'tpl.outbound.order',
                'view_mode': 'form',
                'res_id': self.tpl_outbound_order_id.id,
                'target': 'current',
            }
        else:
            raise UserError("No linked TPL order found for this transfer.")

    @api.model
    def create(self, vals):
        """Override create to handle TPL-specific logic"""
        if vals.get("origin"):
            origin = vals["origin"]

            # Chercher l'inbound order par name
            inbound_order = self.env["tpl.inbound.order"].search([
                ("name", "=", origin)
            ], limit=1)
            if inbound_order:
                vals["tpl_inbound_order_id"] = inbound_order.id
                if not vals.get("tpl_job_id") and inbound_order.job_id:
                    vals["tpl_job_id"] = inbound_order.job_id.id

            # Chercher l'outbound order par name
            outbound_order = self.env["tpl.outbound.order"].search([
                ("name", "=", origin)
            ], limit=1)
            if outbound_order:
                vals["tpl_outbound_order_id"] = outbound_order.id
                if not vals.get("tpl_job_id") and outbound_order.job_id:
                    vals["tpl_job_id"] = outbound_order.job_id.id

        return super(StockPicking, self).create(vals)

    def _create_backorder(self):
        """
        Ensure backorders inherit the same TPL Inbound/Outbound linkage.
        """
        try:
            backorders = super()._create_backorder()
            for backorder in backorders:
                # Use write instead of direct assignment to ensure proper ORM handling
                vals = {}
                if self.tpl_inbound_order_id:
                    vals['tpl_inbound_order_id'] = self.tpl_inbound_order_id.id
                    _logger.info(
                        "Linked backorder %s to inbound order %s",
                        backorder.name, self.tpl_inbound_order_id.name
                    )
                if self.tpl_outbound_order_id:
                    vals['tpl_outbound_order_id'] = self.tpl_outbound_order_id.id
                    _logger.info(
                        "Linked backorder %s to outbound order %s",
                        backorder.name, self.tpl_outbound_order_id.name
                    )
                if self.tpl_job_id and not backorder.tpl_job_id:
                    vals['tpl_job_id'] = self.tpl_job_id.id
                
                if vals:
                    backorder.write(vals)
            return backorders
        except Exception as e:
            _logger.error("Error creating backorder: %s", str(e))
            # Re-raise the exception to maintain the original error behavior
            raise