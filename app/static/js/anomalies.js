/* Anomalies Page Controller */

(() => {
    const { apiFetch, escapeHtml, formatTimestamp, severityBadge, loadFileOptions, onLiveUpdate, showToast } =
        window.LogWatch;

    async function loadAnomalies() {
        try {
            const params = new URLSearchParams();
            const anomalyType = document.getElementById("anom-type").value;
            const severity = document.getElementById("anom-severity").value;
            const fileId = document.getElementById("anom-file").value;

            if (anomalyType !== "ALL") params.set("anomaly_type", anomalyType);
            if (severity !== "ALL") params.set("severity", severity);
            if (fileId) params.set("file_id", fileId);

            const items = await apiFetch(`/api/anomalies?${params.toString()}`);
            const tbody = document.getElementById("anomalies-table-body");

            if (!items.length) {
                tbody.innerHTML = '<tr><td colspan="6" class="empty-state">No anomalies detected matching filters.</td></tr>';
                return;
            }

            tbody.innerHTML = items
                .map(
                    (a) => `
                <tr>
                    <td><span class="mono">${escapeHtml(a.anomaly_type)}</span></td>
                    <td>${severityBadge(a.severity)}</td>
                    <td class="msg-cell">${escapeHtml(a.description)}</td>
                    <td>${escapeHtml(a.file_name || "unknown")}</td>
                    <td><strong>${a.event_count}</strong></td>
                    <td class="mono">${formatTimestamp(a.detected_at)}</td>
                </tr>`
                )
                .join("");
        } catch (err) {
            showToast(`Failed to load anomalies: ${err.message}`, "error");
        }
    }

    document.addEventListener("DOMContentLoaded", async () => {
        await loadFileOptions("anom-file");
        await loadAnomalies();

        document.getElementById("anom-filter-form").addEventListener("submit", (e) => {
            e.preventDefault();
            loadAnomalies();
        });

        onLiveUpdate(loadAnomalies);
    });
})();
