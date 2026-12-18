/* Overview Dashboard Controller & Chart.js Visualizations */

(() => {
    const { apiFetch, escapeHtml, formatTimestamp, severityBadge, onLiveUpdate, showToast } = window.LogWatch;

    let severityChart = null;
    let errorsTimeChart = null;
    let alertsTimeChart = null;
    let topErrorsChart = null;

    function initOrUpdateCharts(data) {
        if (typeof Chart === "undefined") {
            return;
        }
        Chart.defaults.color = "#94a3b8";
        Chart.defaults.borderColor = "#263248";

        const dist = data.severity_distribution || {};
        const sevLabels = ["INFO", "WARNING", "ERROR", "CRITICAL", "DEBUG", "UNKNOWN"];
        const sevValues = sevLabels.map((k) => dist[k] || 0);
        const sevColors = ["#38bdf8", "#f59e0b", "#ef4444", "#f43f5e", "#a78bfa", "#64748b"];

        const sevCtx = document.getElementById("chart-severity");
        if (sevCtx) {
            if (!severityChart) {
                severityChart = new Chart(sevCtx, {
                    type: "doughnut",
                    data: {
                        labels: sevLabels,
                        datasets: [{ data: sevValues, backgroundColor: sevColors, borderWidth: 1, borderColor: "#161f2e" }],
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: { legend: { position: "right" } },
                    },
                });
            } else {
                severityChart.data.datasets[0].data = sevValues;
                severityChart.update();
            }
        }

        const errSeries = data.errors_over_time || [];
        const errCtx = document.getElementById("chart-errors-time");
        if (errCtx) {
            const labels = errSeries.map((p) => p.label.slice(5));
            const vals = errSeries.map((p) => p.count);
            if (!errorsTimeChart) {
                errorsTimeChart = new Chart(errCtx, {
                    type: "line",
                    data: {
                        labels,
                        datasets: [{
                            label: "Errors & Critical",
                            data: vals,
                            borderColor: "#ef4444",
                            backgroundColor: "rgba(239, 68, 68, 0.18)",
                            fill: true,
                            tension: 0.3,
                        }],
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
                    },
                });
            } else {
                errorsTimeChart.data.labels = labels;
                errorsTimeChart.data.datasets[0].data = vals;
                errorsTimeChart.update();
            }
        }

        const alertSeries = data.alerts_over_time || [];
        const alertCtx = document.getElementById("chart-alerts-time");
        if (alertCtx) {
            const labels = alertSeries.map((p) => p.label.slice(5));
            const vals = alertSeries.map((p) => p.count);
            if (!alertsTimeChart) {
                alertsTimeChart = new Chart(alertCtx, {
                    type: "bar",
                    data: {
                        labels,
                        datasets: [{
                            label: "Alerts Generated",
                            data: vals,
                            backgroundColor: "#f59e0b",
                            borderRadius: 4,
                        }],
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
                    },
                });
            } else {
                alertsTimeChart.data.labels = labels;
                alertsTimeChart.data.datasets[0].data = vals;
                alertsTimeChart.update();
            }
        }

        const topPatterns = (data.top_recurring_errors || []).slice(0, 6);
        const topCtx = document.getElementById("chart-top-errors");
        if (topCtx) {
            const labels = topPatterns.map((p) =>
                p.message.length > 36 ? p.message.slice(0, 36) + "..." : p.message
            );
            const vals = topPatterns.map((p) => p.occurrence_count);
            if (!topErrorsChart) {
                topErrorsChart = new Chart(topCtx, {
                    type: "bar",
                    data: {
                        labels,
                        datasets: [{
                            label: "Occurrences",
                            data: vals,
                            backgroundColor: "#f43f5e",
                            borderRadius: 4,
                        }],
                    },
                    options: {
                        indexAxis: "y",
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: { x: { beginAtZero: true, ticks: { precision: 0 } } },
                        plugins: { legend: { display: false } },
                    },
                });
            } else {
                topErrorsChart.data.labels = labels;
                topErrorsChart.data.datasets[0].data = vals;
                topErrorsChart.update();
            }
        }
    }

    function renderAnomalies(items) {
        const tbody = document.getElementById("recent-anomalies-body");
        if (!tbody) return;
        if (!items || items.length === 0) {
            tbody.innerHTML = '<tr><td colspan="4" class="empty-state">No anomalies detected yet.</td></tr>';
            return;
        }
        tbody.innerHTML = items
            .map(
                (a) => `
            <tr>
                <td><span class="mono">${escapeHtml(a.anomaly_type)}</span></td>
                <td>${severityBadge(a.severity)}</td>
                <td>${escapeHtml(a.file_name)}</td>
                <td class="mono">${formatTimestamp(a.detected_at)}</td>
            </tr>`
            )
            .join("");
    }

    function renderRecentLogs(items) {
        const tbody = document.getElementById("recent-logs-body");
        if (!tbody) return;
        if (!items || items.length === 0) {
            tbody.innerHTML = '<tr><td colspan="4" class="empty-state">No log entries recorded yet.</td></tr>';
            return;
        }
        tbody.innerHTML = items
            .map(
                (l) => `
            <tr>
                <td class="mono">${formatTimestamp(l.timestamp)}</td>
                <td>${severityBadge(l.severity)}</td>
                <td>${escapeHtml(l.file_name)}</td>
                <td class="mono msg-cell">${escapeHtml(l.message)}</td>
            </tr>`
            )
            .join("");
    }

    async function loadDashboard() {
        try {
            const hoursSelect = document.getElementById("chart-hours-select");
            const hours = hoursSelect ? hoursSelect.value : 24;
            const data = await apiFetch(`/api/dashboard/summary?hours=${hours}`);
            const k = data.kpis || {};

            document.getElementById("kpi-files").textContent = k.total_monitored_files ?? 0;
            document.getElementById("kpi-active-files").textContent = `${k.active_monitored_files ?? 0} active`;
            document.getElementById("kpi-entries").textContent = (k.total_entries ?? 0).toLocaleString();
            document.getElementById("kpi-info-warn").textContent = `INFO: ${k.info_count ?? 0} | WARN: ${k.warning_count ?? 0}`;
            document.getElementById("kpi-errors").textContent = k.combined_error_count ?? 0;
            document.getElementById("kpi-critical-sub").textContent = `CRITICAL: ${k.critical_count ?? 0}`;
            document.getElementById("kpi-alerts").textContent = k.active_alerts ?? 0;
            document.getElementById("kpi-total-alerts").textContent = `${k.total_alerts ?? 0} total active/ack`;
            document.getElementById("kpi-anomalies").textContent = k.total_anomalies ?? 0;

            initOrUpdateCharts(data);
            renderAnomalies(data.recent_anomalies);
            renderRecentLogs(data.recent_logs);
        } catch (err) {
            showToast(`Failed to load dashboard: ${err.message}`, "error");
        }
    }

    document.addEventListener("DOMContentLoaded", () => {
        loadDashboard();
        onLiveUpdate(loadDashboard);

        const hoursSelect = document.getElementById("chart-hours-select");
        if (hoursSelect) {
            hoursSelect.addEventListener("change", loadDashboard);
        }

        const scanBtn = document.getElementById("btn-manual-scan");
        if (scanBtn) {
            scanBtn.addEventListener("click", async () => {
                try {
                    const res = await apiFetch("/api/files/scan", { method: "POST" });
                    showToast(`Scan complete (${res.processed_entries} new entries).`, "success");
                    await loadDashboard();
                } catch (err) {
                    showToast(err.message, "error");
                }
            });
        }
    });
})();
