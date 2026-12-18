/* Monitored Files Page Controller */

(() => {
    const { apiFetch, escapeHtml, formatTimestamp, onLiveUpdate, showToast } = window.LogWatch;

    async function loadFiles() {
        try {
            const files = await apiFetch("/api/files");
            const tbody = document.getElementById("files-table-body");

            if (!files.length) {
                tbody.innerHTML = '<tr><td colspan="7" class="empty-state">No files registered for monitoring.</td></tr>';
                return;
            }

            tbody.innerHTML = files
                .map(
                    (f) => `
                <tr>
                    <td><strong>${escapeHtml(f.file_name)}</strong></td>
                    <td class="mono" style="word-break:break-all;">${escapeHtml(f.file_path)}</td>
                    <td>
                        <span class="badge ${f.is_active ? "badge-ACTIVE" : "badge-PAUSED"}">
                            ${f.is_active ? "Active" : "Paused"}
                        </span>
                    </td>
                    <td>
                        <span class="badge ${f.last_status === "OK" ? "badge-OK" : "badge-MISSING"}">
                            ${escapeHtml(f.last_status)}
                        </span>
                    </td>
                    <td class="mono">${Number(f.last_read_position).toLocaleString()} B</td>
                    <td class="mono">${formatTimestamp(f.last_modified_at)}</td>
                    <td style="white-space:nowrap;">
                        <button class="btn btn-secondary btn-sm" onclick="window.toggleFile(${f.id}, ${!f.is_active})">
                            ${f.is_active ? "Disable" : "Enable"}
                        </button>
                        <button class="btn btn-danger btn-sm" onclick="window.deleteFile(${f.id}, '${escapeHtml(f.file_name)}')">
                            Remove
                        </button>
                    </td>
                </tr>`
                )
                .join("");
        } catch (err) {
            showToast(`Failed to load monitored files: ${err.message}`, "error");
        }
    }

    window.toggleFile = async (fileId, newActiveState) => {
        try {
            await apiFetch(`/api/files/${fileId}`, {
                method: "PATCH",
                body: JSON.stringify({ is_active: newActiveState }),
            });
            showToast(`Monitoring ${newActiveState ? "enabled" : "paused"}.`, "success");
            loadFiles();
        } catch (err) {
            showToast(err.message, "error");
        }
    };

    window.deleteFile = async (fileId, fileName) => {
        if (!confirm(`Stop monitoring and remove '${fileName}' and its stored records?`)) {
            return;
        }
        try {
            await apiFetch(`/api/files/${fileId}`, { method: "DELETE" });
            showToast(`Removed '${fileName}'.`, "info");
            loadFiles();
        } catch (err) {
            showToast(err.message, "error");
        }
    };

    document.addEventListener("DOMContentLoaded", () => {
        loadFiles();
        onLiveUpdate(loadFiles);

        document.getElementById("add-file-form").addEventListener("submit", async (e) => {
            e.preventDefault();
            const path = document.getElementById("new-file-path").value.trim();
            const readFromBeginning = document.getElementById("read-from-beginning").checked;

            try {
                const res = await apiFetch("/api/files", {
                    method: "POST",
                    body: JSON.stringify({
                        path,
                        is_active: true,
                        read_from_beginning: readFromBeginning,
                    }),
                });
                showToast(res.message, "success");
                document.getElementById("new-file-path").value = "";
                loadFiles();
            } catch (err) {
                showToast(err.message, "error");
            }
        });

        document.getElementById("btn-scan-now").addEventListener("click", async () => {
            try {
                const res = await apiFetch("/api/files/scan", { method: "POST" });
                showToast(`Scanned files: ${res.processed_entries} new entries processed.`, "success");
                loadFiles();
            } catch (err) {
                showToast(err.message, "error");
            }
        });
    });
})();
