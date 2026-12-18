/* Alerts Management Page Controller */

(() => {
    const { apiFetch, escapeHtml, formatTimestamp, severityBadge, onLiveUpdate, showToast, updateAlertNavBadge } =
        window.LogWatch;

    async function loadAlerts() {
        try {
            const params = new URLSearchParams();
            const severity = document.getElementById("alert-severity").value;
            const alertType = document.getElementById("alert-type").value;
            const ack = document.getElementById("alert-ack").value;

            if (severity !== "ALL") params.set("severity", severity);
            if (alertType !== "ALL") params.set("alert_type", alertType);
            if (ack !== "ALL") params.set("acknowledged", ack);

            const alerts = await apiFetch(`/api/alerts?${params.toString()}`);
            const tbody = document.getElementById("alerts-table-body");

            if (!alerts.length) {
                tbody.innerHTML = '<tr><td colspan="7" class="empty-state">No active alerts match your filter.</td></tr>';
                return;
            }

            tbody.innerHTML = alerts
                .map(
                    (a) => `
                <tr>
                    <td class="mono">#${a.id}</td>
                    <td><span class="mono">${escapeHtml(a.alert_type)}</span></td>
                    <td>${severityBadge(a.severity)}</td>
                    <td class="msg-cell">${escapeHtml(a.description)}</td>
                    <td>${escapeHtml(a.file_name || "System")}</td>
                    <td class="mono">${formatTimestamp(a.created_at)}</td>
                    <td>
                        ${a.is_acknowledged
                            ? `<span class="badge badge-ACKNOWLEDGED">Acknowledged</span>`
                            : `<button class="btn btn-primary btn-sm" onclick="window.ackAlert(${a.id})">Acknowledge</button>`
                        }
                    </td>
                </tr>`
                )
                .join("");
        } catch (err) {
            showToast(`Failed to load alerts: ${err.message}`, "error");
        }
    }

    window.ackAlert = async (alertId) => {
        try {
            await apiFetch(`/api/alerts/${alertId}/acknowledge`, { method: "POST" });
            showToast(`Alert #${alertId} acknowledged.`, "success");
            await loadAlerts();
            await updateAlertNavBadge();
        } catch (err) {
            showToast(err.message, "error");
        }
    };

    document.addEventListener("DOMContentLoaded", () => {
        loadAlerts();
        onLiveUpdate(loadAlerts);

        document.getElementById("alert-filter-form").addEventListener("submit", (e) => {
            e.preventDefault();
            loadAlerts();
        });

        document.getElementById("btn-ack-all").addEventListener("click", async () => {
            try {
                const res = await apiFetch("/api/alerts/acknowledge-all", { method: "POST" });
                showToast(`Acknowledged ${res.acknowledged_count} alert(s).`, "success");
                await loadAlerts();
                await updateAlertNavBadge();
            } catch (err) {
                showToast(err.message, "error");
            }
        });

        document.getElementById("btn-archive-ack").addEventListener("click", async () => {
            try {
                const res = await apiFetch("/api/alerts/archive", {
                    method: "POST",
                    body: JSON.stringify({ acknowledged_only: true, delete_permanently: false }),
                });
                showToast(`Archived ${res.affected_count} acknowledged alert(s).`, "info");
                await loadAlerts();
                await updateAlertNavBadge();
            } catch (err) {
                showToast(err.message, "error");
            }
        });
    });
})();
