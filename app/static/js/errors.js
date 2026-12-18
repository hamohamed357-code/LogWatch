/* Errors & Recurring Patterns Page Controller */

(() => {
    const { apiFetch, escapeHtml, formatTimestamp, severityBadge, loadFileOptions, onLiveUpdate, showToast } =
        window.LogWatch;

    async function loadPatterns() {
        try {
            const params = new URLSearchParams();
            const keyword = document.getElementById("err-keyword").value.trim();
            const severity = document.getElementById("err-severity").value;
            const fileId = document.getElementById("err-file").value;
            const status = document.getElementById("err-status").value;

            if (keyword) params.set("keyword", keyword);
            if (severity !== "ALL") params.set("severity", severity);
            if (fileId) params.set("file_id", fileId);
            if (status !== "ALL") params.set("status", status);

            const patterns = await apiFetch(`/api/errors/patterns?${params.toString()}`);
            const tbody = document.getElementById("patterns-table-body");

            if (!patterns.length) {
                tbody.innerHTML = '<tr><td colspan="7" class="empty-state">No recurring error patterns found.</td></tr>';
                return;
            }

            tbody.innerHTML = patterns
                .map(
                    (p) => `
                <tr>
                    <td>${severityBadge(p.severity)}</td>
                    <td class="mono msg-cell">${escapeHtml(p.message)}</td>
                    <td>${escapeHtml(p.file_name)}</td>
                    <td><strong>${p.occurrence_count}</strong></td>
                    <td class="mono">${formatTimestamp(p.first_seen)}</td>
                    <td class="mono">${formatTimestamp(p.last_seen)}</td>
                    <td>
                        <button class="btn btn-secondary btn-sm" onclick="window.inspectPattern(${p.id})">Inspect</button>
                    </td>
                </tr>`
                )
                .join("");
        } catch (err) {
            showToast(`Failed to load error patterns: ${err.message}`, "error");
        }
    }

    async function loadLatestErrors() {
        try {
            const params = new URLSearchParams({ page: "1", page_size: "25" });
            const keyword = document.getElementById("err-keyword").value.trim();
            const severity = document.getElementById("err-severity").value;
            const fileId = document.getElementById("err-file").value;

            if (keyword) params.set("keyword", keyword);
            if (severity !== "ALL") params.set("severity", severity);
            if (fileId) params.set("file_id", fileId);

            const data = await apiFetch(`/api/errors?${params.toString()}`);
            const tbody = document.getElementById("latest-errors-body");
            if (!data.items.length) {
                tbody.innerHTML = '<tr><td colspan="4" class="empty-state">No errors recorded.</td></tr>';
                return;
            }
            tbody.innerHTML = data.items
                .map(
                    (e) => `
                <tr>
                    <td class="mono">${formatTimestamp(e.timestamp)}</td>
                    <td>${severityBadge(e.severity)}</td>
                    <td>${escapeHtml(e.file_name)}</td>
                    <td class="mono msg-cell">${escapeHtml(e.message)}</td>
                </tr>`
                )
                .join("");
        } catch (err) {
            showToast(`Failed to load latest errors: ${err.message}`, "error");
        }
    }

    window.inspectPattern = async (patternId) => {
        try {
            const detail = await apiFetch(`/api/errors/patterns/${patternId}`);
            const p = detail.pattern;
            const occurrences = detail.recent_occurrences || [];

            document.getElementById("modal-pattern-title").textContent = `Pattern #${p.id} (${p.severity})`;
            document.getElementById("modal-pattern-body").innerHTML = `
                <p style="margin-bottom:8px;"><strong>Source File:</strong> ${escapeHtml(p.file_name)} &nbsp;|&nbsp;
                   <strong>Occurrences:</strong> ${p.occurrence_count} &nbsp;|&nbsp;
                   <strong>Status:</strong> <span class="badge badge-${escapeHtml(p.status)}">${escapeHtml(p.status)}</span></p>
                <p style="margin-bottom:8px;"><strong>Message:</strong></p>
                <pre class="mono" style="background:#0b0f17;padding:10px;border-radius:6px;white-space:pre-wrap;margin-bottom:12px;">${escapeHtml(p.message)}</pre>
                <p style="margin-bottom:8px;"><strong>Signature:</strong> <span class="mono">${escapeHtml(p.signature)}</span></p>
                <div style="display:flex;gap:8px;margin-bottom:14px;">
                    <button class="btn btn-secondary btn-sm" onclick="window.setPatternStatus(${p.id}, 'ACKNOWLEDGED')">Mark Acknowledged</button>
                    <button class="btn btn-success btn-sm" onclick="window.setPatternStatus(${p.id}, 'RESOLVED')">Mark Resolved</button>
                </div>
                <h4 style="font-size:13px;margin-bottom:8px;">Recent Matching Occurrences</h4>
                <div class="table-wrap">
                    <table>
                        <thead><tr><th>Timestamp</th><th>Severity</th><th>Message</th></tr></thead>
                        <tbody>
                            ${occurrences.length
                                ? occurrences
                                      .map(
                                          (o) => `<tr><td class="mono">${formatTimestamp(o.timestamp)}</td><td>${severityBadge(o.severity)}</td><td class="mono">${escapeHtml(o.message)}</td></tr>`
                                      )
                                      .join("")
                                : '<tr><td colspan="3" class="empty-state">No recent entries cached.</td></tr>'
                            }
                        </tbody>
                    </table>
                </div>
            `;
            document.getElementById("pattern-modal").classList.add("open");
        } catch (err) {
            showToast(err.message, "error");
        }
    };

    window.setPatternStatus = async (patternId, status) => {
        try {
            await apiFetch(`/api/errors/patterns/${patternId}/status`, {
                method: "PATCH",
                body: JSON.stringify({ status }),
            });
            showToast(`Pattern status updated to ${status}.`, "success");
            document.getElementById("pattern-modal").classList.remove("open");
            loadPatterns();
        } catch (err) {
            showToast(err.message, "error");
        }
    };

    async function refreshAll() {
        await Promise.all([loadPatterns(), loadLatestErrors()]);
    }

    document.addEventListener("DOMContentLoaded", async () => {
        await loadFileOptions("err-file");
        await refreshAll();

        document.getElementById("err-filter-form").addEventListener("submit", (e) => {
            e.preventDefault();
            refreshAll();
        });

        document.getElementById("modal-close-btn").addEventListener("click", () => {
            document.getElementById("pattern-modal").classList.remove("open");
        });

        onLiveUpdate(refreshAll);
    });
})();
