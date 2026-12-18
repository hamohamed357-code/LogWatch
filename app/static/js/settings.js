/* Settings & Monitoring Rules Page Controller */

(() => {
    const { apiFetch, escapeHtml, showToast } = window.LogWatch;

    async function loadSettings() {
        try {
            const data = await apiFetch("/api/settings");
            const settingsMap = {};
            (data.app_settings || []).forEach((s) => {
                settingsMap[s.setting_key] = s.setting_value;
            });

            if (settingsMap.monitor_interval_seconds !== undefined) {
                document.getElementById("setting-interval").value = settingsMap.monitor_interval_seconds;
            }
            if (settingsMap.alert_retention_days !== undefined) {
                document.getElementById("setting-retention").value = settingsMap.alert_retention_days;
            }
            if (settingsMap.anomaly_cooldown_seconds !== undefined) {
                document.getElementById("setting-cooldown").value = settingsMap.anomaly_cooldown_seconds;
            }
            if (settingsMap.max_lines_per_batch !== undefined) {
                document.getElementById("setting-batch").value = settingsMap.max_lines_per_batch;
            }

            const tbody = document.getElementById("rules-table-body");
            const rules = data.rules || [];
            if (!rules.length) {
                tbody.innerHTML = '<tr><td colspan="6" class="empty-state">No monitoring rules found.</td></tr>';
                return;
            }

            tbody.innerHTML = rules
                .map(
                    (r) => `
                <tr>
                    <td>
                        <strong>${escapeHtml(r.rule_name)}</strong>
                        <div style="font-size:12px;color:var(--text-muted);">${escapeHtml(r.description || "")}</div>
                    </td>
                    <td><span class="mono">${escapeHtml(r.rule_type)}</span></td>
                    <td>
                        <input type="number" id="rule-threshold-${r.id}" value="${r.threshold}" min="1" max="100000" style="width:90px;">
                    </td>
                    <td>
                        <input type="number" id="rule-window-${r.id}" value="${r.time_window}" min="1" max="86400" style="width:95px;">
                    </td>
                    <td>
                        <input type="checkbox" id="rule-enabled-${r.id}" ${r.is_enabled ? "checked" : ""}>
                    </td>
                    <td>
                        <button class="btn btn-primary btn-sm" onclick="window.saveRule(${r.id})">Save</button>
                    </td>
                </tr>`
                )
                .join("");
        } catch (err) {
            showToast(`Failed to load settings: ${err.message}`, "error");
        }
    }

    window.saveRule = async (ruleId) => {
        const threshold = Number(document.getElementById(`rule-threshold-${ruleId}`).value);
        const timeWindow = Number(document.getElementById(`rule-window-${ruleId}`).value);
        const isEnabled = document.getElementById(`rule-enabled-${ruleId}`).checked;

        if (!Number.isInteger(threshold) || threshold < 1) {
            showToast("Threshold must be an integer >= 1.", "error");
            return;
        }
        if (!Number.isInteger(timeWindow) || timeWindow < 1) {
            showToast("Time window must be an integer >= 1 second.", "error");
            return;
        }

        try {
            await apiFetch(`/api/settings/rules/${ruleId}`, {
                method: "PUT",
                body: JSON.stringify({
                    threshold,
                    time_window: timeWindow,
                    is_enabled: isEnabled,
                }),
            });
            showToast("Monitoring rule updated.", "success");
        } catch (err) {
            showToast(err.message, "error");
        }
    };

    document.addEventListener("DOMContentLoaded", () => {
        loadSettings();

        document.getElementById("app-settings-form").addEventListener("submit", async (e) => {
            e.preventDefault();
            const payload = {
                monitor_interval_seconds: parseFloat(document.getElementById("setting-interval").value),
                alert_retention_days: parseInt(document.getElementById("setting-retention").value, 10),
                anomaly_cooldown_seconds: parseInt(document.getElementById("setting-cooldown").value, 10),
                max_lines_per_batch: parseInt(document.getElementById("setting-batch").value, 10),
            };

            try {
                await apiFetch("/api/settings", {
                    method: "PUT",
                    body: JSON.stringify(payload),
                });
                showToast("Application settings saved to MySQL.", "success");
            } catch (err) {
                showToast(err.message, "error");
            }
        });
    });
})();
