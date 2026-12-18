/* Live Logs Page Controller */

(() => {
    const { apiFetch, escapeHtml, formatTimestamp, severityBadge, loadFileOptions, onLiveUpdate, showToast } =
        window.LogWatch;

    let currentPage = 1;
    let totalPages = 1;
    let autoRefresh = true;

    function buildQueryParams() {
        const params = new URLSearchParams();
        params.set("page", String(currentPage));
        params.set("page_size", document.getElementById("filter-page-size").value || "25");

        const keyword = document.getElementById("filter-keyword").value.trim();
        const severity = document.getElementById("filter-severity").value;
        const fileId = document.getElementById("filter-file").value;
        const category = document.getElementById("filter-category").value;
        const startDate = document.getElementById("filter-start").value;
        const endDate = document.getElementById("filter-end").value;

        if (keyword) params.set("keyword", keyword);
        if (severity && severity !== "ALL") params.set("severity", severity);
        if (fileId) params.set("file_id", fileId);
        if (category && category !== "ALL") params.set("category", category);
        if (startDate) params.set("start_date", startDate);
        if (endDate) params.set("end_date", endDate);

        return params.toString();
    }

    async function loadLogs() {
        try {
            const data = await apiFetch(`/api/logs?${buildQueryParams()}`);
            const tbody = document.getElementById("logs-table-body");
            totalPages = data.total_pages || 1;
            currentPage = Math.min(currentPage, totalPages);

            document.getElementById("logs-total-label").textContent =
                `Showing ${data.items.length} of ${data.total} entries (Page ${data.page} of ${totalPages})`;
            document.getElementById("btn-prev-page").disabled = data.page <= 1;
            document.getElementById("btn-next-page").disabled = data.page >= totalPages;

            if (!data.items.length) {
                tbody.innerHTML = '<tr><td colspan="5" class="empty-state">No log entries match your filters.</td></tr>';
                return;
            }

            tbody.innerHTML = data.items
                .map(
                    (row) => `
                <tr>
                    <td class="mono">${formatTimestamp(row.timestamp)}</td>
                    <td>${severityBadge(row.severity)}</td>
                    <td>${escapeHtml(row.file_name || "unknown")}</td>
                    <td><span class="mono">${escapeHtml(row.category || "GENERAL")}</span></td>
                    <td class="mono msg-cell">${escapeHtml(row.message)}</td>
                </tr>`
                )
                .join("");
        } catch (err) {
            showToast(`Failed to load logs: ${err.message}`, "error");
        }
    }

    document.addEventListener("DOMContentLoaded", async () => {
        await loadFileOptions("filter-file");
        await loadLogs();

        document.getElementById("logs-filter-form").addEventListener("submit", (e) => {
            e.preventDefault();
            currentPage = 1;
            loadLogs();
        });

        document.getElementById("btn-reset-filters").addEventListener("click", () => {
            document.getElementById("logs-filter-form").reset();
            currentPage = 1;
            loadLogs();
        });

        document.getElementById("btn-prev-page").addEventListener("click", () => {
            if (currentPage > 1) {
                currentPage -= 1;
                loadLogs();
            }
        });

        document.getElementById("btn-next-page").addEventListener("click", () => {
            if (currentPage < totalPages) {
                currentPage += 1;
                loadLogs();
            }
        });

        document.getElementById("toggle-auto-refresh").addEventListener("change", (e) => {
            autoRefresh = e.target.checked;
        });

        onLiveUpdate(() => {
            if (autoRefresh && currentPage === 1) {
                loadLogs();
            }
        });
    });
})();
