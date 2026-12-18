/* LogWatch Shared Frontend Utilities and SSE Live Stream */

window.LogWatch = (() => {
    const refreshCallbacks = new Set();
    let eventSource = null;

    function escapeHtml(str) {
        if (str === null || str === undefined) return "";
        return String(str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function formatTimestamp(isoString) {
        if (!isoString) return "—";
        return String(isoString).replace("T", " ").slice(0, 19);
    }

    function severityBadge(severity) {
        const sev = (severity || "UNKNOWN").toUpperCase();
        return `<span class="badge badge-${escapeHtml(sev)}">${escapeHtml(sev)}</span>`;
    }

    function showToast(message, type = "info") {
        let container = document.getElementById("toast-container");
        if (!container) {
            container = document.createElement("div");
            container.id = "toast-container";
            container.className = "toast-container";
            document.body.appendChild(container);
        }
        const toast = document.createElement("div");
        toast.className = `toast ${type}`;
        toast.textContent = message;
        container.appendChild(toast);
        setTimeout(() => {
            toast.remove();
        }, 3800);
    }

    async function apiFetch(url, options = {}) {
        const resp = await fetch(url, {
            headers: {
                "Content-Type": "application/json",
                ...(options.headers || {}),
            },
            ...options,
        });
        if (!resp.ok) {
            let msg = `HTTP ${resp.status}`;
            try {
                const body = await resp.json();
                msg = body.detail || body.message || msg;
            } catch (_) {}
            throw new Error(msg);
        }
        return resp.json();
    }

    async function updateAlertNavBadge() {
        try {
            const summary = await apiFetch("/api/dashboard/summary");
            const badge = document.getElementById("nav-alert-badge");
            if (badge && summary.kpis) {
                const count = summary.kpis.active_alerts || 0;
                badge.textContent = count;
                badge.classList.toggle("hidden", count === 0);
            }
        } catch (_) {
            // Silent ignore for nav badge refresh
        }
    }

    async function loadFileOptions(selectId) {
        const select = document.getElementById(selectId);
        if (!select) return;
        try {
            const files = await apiFetch("/api/files");
            const current = select.value;
            select.innerHTML = '<option value="">All Files</option>';
            files.forEach((f) => {
                const opt = document.createElement("option");
                opt.value = String(f.id);
                opt.textContent = f.file_name;
                select.appendChild(opt);
            });
            if (current) select.value = current;
        } catch (_) {}
    }

    function setStreamStatus(connected) {
        const el = document.getElementById("live-indicator");
        if (!el) return;
        el.classList.toggle("offline", !connected);
        const label = el.querySelector(".live-text");
        if (label) {
            label.textContent = connected ? "Live SSE" : "Reconnecting";
        }
    }

    function onLiveUpdate(callback) {
        refreshCallbacks.add(callback);
    }

    function connectStream() {
        if (eventSource) return;
        eventSource = new EventSource("/api/dashboard/stream");

        eventSource.addEventListener("connected", () => {
            setStreamStatus(true);
        });

        eventSource.addEventListener("log_batch", () => {
            setStreamStatus(true);
            updateAlertNavBadge();
            refreshCallbacks.forEach((cb) => {
                try {
                    cb();
                } catch (err) {
                    console.error("Live refresh callback error:", err);
                }
            });
        });

        eventSource.onerror = () => {
            setStreamStatus(false);
        };
    }

    document.addEventListener("DOMContentLoaded", () => {
        connectStream();
        updateAlertNavBadge();
    });

    return {
        escapeHtml,
        formatTimestamp,
        severityBadge,
        showToast,
        apiFetch,
        loadFileOptions,
        onLiveUpdate,
        updateAlertNavBadge,
    };
})();
