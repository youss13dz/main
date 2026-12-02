/** Real Estate dashboard (HSE Real Estate). */
import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { formatCurrency } from "@web/core/currency";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Layout } from "@web/search/layout";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

export class RealEstateDashboard extends Component {
    static template = "hse_real_estate.Dashboard";
    static components = { Layout };
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null, loading: true });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.data = await this.orm.call("hse.property", "get_dashboard_data", []);
        this.state.loading = false;
    }

    money(amount, compact = true) {
        return formatCurrency(amount || 0, this.state.data.currency_id, compact ? { humanReadable: true, digits: [16, 1] } : {});
    }

    get occupancyStyle() {
        const rate = this.state.data ? this.state.data.kpi.occupancy : 0;
        return `--re-rate: ${Math.min(Math.max(rate, 0), 100)}`;
    }

    barStyle(rate) {
        return `width: ${Math.min(Math.max(rate, 0), 100)}%`;
    }

    openAction(xmlId, extra = {}) {
        return this.action.doAction(xmlId, { additionalContext: extra.context || {}, ...extra.options });
    }

    openList(resModel, name, domain, context = {}) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: resModel,
            views: [[false, "list"], [false, "form"]],
            domain,
            context,
        });
    }

    openRecord(resModel, resId) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: resModel,
            res_id: resId,
            views: [[false, "form"]],
        });
    }

    openProperties(state) {
        const domain = state ? [["state", "=", state]] : [];
        return this.openList("hse.property", _t("Properties"), domain);
    }

    openExpiring() {
        return this.openList("hse.lease", _t("Expiring Contracts"), [["is_expiring", "=", true]]);
    }

    openOverdue() {
        return this.openList("hse.lease.installment", _t("Overdue Rent"), [["is_overdue", "=", true]]);
    }

    openCheques() {
        return this.openList("hse.cheque", _t("Cheques to Deposit"), [["state", "=", "received"]]);
    }

    openMaintenance() {
        return this.openList("hse.maintenance.request", _t("Open Maintenance"), [["state", "not in", ["done", "cancel"]]]);
    }

    openLeases() {
        return this.openList("hse.lease", _t("Active Contracts"), [["state", "=", "active"]]);
    }

    openSales() {
        return this.openList("hse.property.sale", _t("Sales in Progress"), [["state", "in", ["booked", "confirmed"]]]);
    }

    openProject(id) {
        return this.openList("hse.property", _t("Units"), [["project_id", "=", id]]);
    }
}

registry.category("actions").add("hse_real_estate.dashboard", RealEstateDashboard);
