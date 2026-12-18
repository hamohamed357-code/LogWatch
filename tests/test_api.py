"""FastAPI + HTTPX endpoint and HTML dashboard integration tests against logwatch_test_db."""

import pytest


@pytest.mark.mysql
def test_dashboard_pages_and_health(api_client):
    health = api_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["database"] == "connected"

    for path in ("/", "/logs", "/errors", "/alerts", "/anomalies", "/files", "/settings"):
        resp = api_client.get(path)
        assert resp.status_code == 200
        assert "LogWatch" in resp.text


@pytest.mark.mysql
def test_files_logs_errors_alerts_and_settings_endpoints(api_client, tmp_path):
    sample_log = tmp_path / "api_sample.log"
    sample_log.write_text(
        "2026-12-18 17:00:00 INFO Service booted\n"
        "2026-12-18 17:00:05 ERROR Payment gateway timeout order 1\n"
        "2026-12-18 17:00:10 ERROR Payment gateway timeout order 2\n"
        "2026-12-18 17:00:15 CRITICAL Fatal storage outage\n",
        encoding="utf-8",
    )

    # Register file
    add_resp = api_client.post(
        "/api/files",
        json={"path": str(sample_log), "is_active": True, "read_from_beginning": True},
    )
    assert add_resp.status_code == 201
    assert add_resp.json()["added_count"] == 1

    # Trigger manual scan
    scan_resp = api_client.post("/api/files/scan")
    assert scan_resp.status_code == 200
    assert scan_resp.json()["processed_entries"] == 4

    # Dashboard summary reflects real data
    summary_resp = api_client.get("/api/dashboard/summary")
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["kpis"]["total_entries"] == 4
    assert summary["kpis"]["critical_count"] == 1
    assert summary["kpis"]["error_count"] == 2
    assert summary["kpis"]["active_alerts"] >= 1

    # Logs filtering & pagination (case-insensitive)
    logs_resp = api_client.get("/api/logs", params={"keyword": "PAYMENT", "severity": "ERROR"})
    assert logs_resp.status_code == 200
    logs_data = logs_resp.json()
    assert logs_data["total"] == 2

    # Error patterns grouped
    patterns_resp = api_client.get("/api/errors/patterns")
    assert patterns_resp.status_code == 200
    assert len(patterns_resp.json()) == 2

    # Anomalies & alerts
    anomalies_resp = api_client.get("/api/anomalies")
    assert anomalies_resp.status_code == 200
    assert len(anomalies_resp.json()) >= 1

    alerts_resp = api_client.get("/api/alerts")
    assert alerts_resp.status_code == 200
    alerts_list = alerts_resp.json()
    assert len(alerts_list) >= 1

    # Acknowledge alert
    ack_resp = api_client.post(f"/api/alerts/{alerts_list[0]['id']}/acknowledge")
    assert ack_resp.status_code == 200
    assert ack_resp.json()["is_acknowledged"] is True

    # Settings validation & update
    bad_settings = api_client.put("/api/settings", json={"monitor_interval_seconds": 0.01})
    assert bad_settings.status_code == 422

    good_settings = api_client.put("/api/settings", json={"monitor_interval_seconds": 3.5})
    assert good_settings.status_code == 200

    # Invalid file path returns 404
    missing_resp = api_client.post("/api/files", json={"path": str(tmp_path / "nope.log")})
    assert missing_resp.status_code == 404

    # Unsupported extension returns 400
    bad_ext = tmp_path / "bad.json"
    bad_ext.write_text("{}", encoding="utf-8")
    ext_resp = api_client.post("/api/files", json={"path": str(bad_ext)})
    assert ext_resp.status_code == 400
