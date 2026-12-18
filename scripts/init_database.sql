-- LogWatch MySQL 8.0+ Manual Initialization Script
-- Run with: mysql -u root -p < scripts/init_database.sql

CREATE DATABASE IF NOT EXISTS `logwatch_db`
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

CREATE DATABASE IF NOT EXISTS `logwatch_test_db`
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE `logwatch_db`;

CREATE TABLE IF NOT EXISTS `monitored_files` (
    `id` INT NOT NULL AUTO_INCREMENT,
    `file_path` VARCHAR(512) NOT NULL,
    `file_name` VARCHAR(255) NOT NULL,
    `is_active` TINYINT(1) NOT NULL DEFAULT 1,
    `last_read_position` BIGINT NOT NULL DEFAULT 0,
    `file_header_hash` VARCHAR(64) NULL,
    `last_status` VARCHAR(64) NOT NULL DEFAULT 'OK',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `last_modified_at` DATETIME NULL,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_monitored_files_path` (`file_path`),
    KEY `ix_monitored_files_active` (`is_active`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `log_entries` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `monitored_file_id` INT NOT NULL,
    `timestamp` DATETIME NOT NULL,
    `severity` VARCHAR(16) NOT NULL,
    `category` VARCHAR(64) NULL,
    `message` TEXT NOT NULL,
    `normalized_message` VARCHAR(512) NOT NULL,
    `file_offset` BIGINT NOT NULL DEFAULT 0,
    `dedup_key` VARCHAR(64) NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_log_entries_dedup_key` (`dedup_key`),
    KEY `ix_log_entries_file_id` (`monitored_file_id`),
    KEY `ix_log_entries_timestamp` (`timestamp`),
    KEY `ix_log_entries_severity` (`severity`),
    KEY `ix_log_entries_category` (`category`),
    KEY `ix_log_entries_normalized` (`normalized_message`),
    KEY `ix_log_entries_created` (`created_at`),
    KEY `ix_log_entries_file_timestamp` (`monitored_file_id`, `timestamp`),
    KEY `ix_log_entries_severity_timestamp` (`severity`, `timestamp`),
    CONSTRAINT `fk_log_entries_file`
        FOREIGN KEY (`monitored_file_id`) REFERENCES `monitored_files` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `error_patterns` (
    `id` INT NOT NULL AUTO_INCREMENT,
    `signature` VARCHAR(128) NOT NULL,
    `message` TEXT NOT NULL,
    `monitored_file_id` INT NOT NULL,
    `occurrence_count` INT NOT NULL DEFAULT 1,
    `first_seen` DATETIME NOT NULL,
    `last_seen` DATETIME NOT NULL,
    `severity` VARCHAR(16) NOT NULL,
    `category` VARCHAR(64) NULL,
    `status` VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_error_pattern_file_sig` (`monitored_file_id`, `signature`),
    KEY `ix_error_patterns_signature` (`signature`),
    KEY `ix_error_patterns_last_seen` (`last_seen`),
    KEY `ix_error_patterns_severity` (`severity`),
    KEY `ix_error_patterns_status` (`status`),
    KEY `ix_error_patterns_count` (`occurrence_count`),
    CONSTRAINT `fk_error_patterns_file`
        FOREIGN KEY (`monitored_file_id`) REFERENCES `monitored_files` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `anomalies` (
    `id` INT NOT NULL AUTO_INCREMENT,
    `anomaly_type` VARCHAR(64) NOT NULL,
    `description` TEXT NOT NULL,
    `monitored_file_id` INT NOT NULL,
    `detected_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `severity` VARCHAR(16) NOT NULL,
    `event_count` INT NOT NULL DEFAULT 1,
    `related_pattern_id` INT NULL,
    `metadata_json` TEXT NULL,
    PRIMARY KEY (`id`),
    KEY `ix_anomalies_type` (`anomaly_type`),
    KEY `ix_anomalies_file_id` (`monitored_file_id`),
    KEY `ix_anomalies_detected` (`detected_at`),
    KEY `ix_anomalies_severity` (`severity`),
    KEY `ix_anomalies_type_detected` (`anomaly_type`, `detected_at`),
    CONSTRAINT `fk_anomalies_file`
        FOREIGN KEY (`monitored_file_id`) REFERENCES `monitored_files` (`id`) ON DELETE CASCADE,
    CONSTRAINT `fk_anomalies_pattern`
        FOREIGN KEY (`related_pattern_id`) REFERENCES `error_patterns` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `alerts` (
    `id` INT NOT NULL AUTO_INCREMENT,
    `alert_type` VARCHAR(64) NOT NULL,
    `severity` VARCHAR(16) NOT NULL,
    `description` TEXT NOT NULL,
    `monitored_file_id` INT NULL,
    `anomaly_id` INT NULL,
    `error_pattern_id` INT NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `is_acknowledged` TINYINT(1) NOT NULL DEFAULT 0,
    `acknowledged_at` DATETIME NULL,
    `is_archived` TINYINT(1) NOT NULL DEFAULT 0,
    PRIMARY KEY (`id`),
    KEY `ix_alerts_type` (`alert_type`),
    KEY `ix_alerts_severity` (`severity`),
    KEY `ix_alerts_file_id` (`monitored_file_id`),
    KEY `ix_alerts_created` (`created_at`),
    KEY `ix_alerts_ack` (`is_acknowledged`),
    KEY `ix_alerts_archived` (`is_archived`),
    KEY `ix_alerts_ack_created` (`is_acknowledged`, `created_at`),
    KEY `ix_alerts_archived_created` (`is_archived`, `created_at`),
    CONSTRAINT `fk_alerts_file`
        FOREIGN KEY (`monitored_file_id`) REFERENCES `monitored_files` (`id`) ON DELETE CASCADE,
    CONSTRAINT `fk_alerts_anomaly`
        FOREIGN KEY (`anomaly_id`) REFERENCES `anomalies` (`id`) ON DELETE SET NULL,
    CONSTRAINT `fk_alerts_pattern`
        FOREIGN KEY (`error_pattern_id`) REFERENCES `error_patterns` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `monitoring_rules` (
    `id` INT NOT NULL AUTO_INCREMENT,
    `rule_name` VARCHAR(128) NOT NULL,
    `rule_type` VARCHAR(64) NOT NULL,
    `threshold` INT NOT NULL,
    `time_window` INT NOT NULL,
    `is_enabled` TINYINT(1) NOT NULL DEFAULT 1,
    `description` VARCHAR(255) NULL,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_monitoring_rules_name` (`rule_name`),
    KEY `ix_monitoring_rules_type` (`rule_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `app_settings` (
    `id` INT NOT NULL AUTO_INCREMENT,
    `setting_key` VARCHAR(64) NOT NULL,
    `setting_value` VARCHAR(512) NOT NULL,
    `description` VARCHAR(255) NULL,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uq_app_settings_key` (`setting_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO `monitoring_rules` (`rule_name`, `rule_type`, `threshold`, `time_window`, `is_enabled`, `description`) VALUES
('Error Spike Detection', 'ERROR_SPIKE', 5, 120, 1, 'Triggers when ERROR/CRITICAL entries exceed threshold within the time window (seconds).'),
('Warning Spike Detection', 'WARNING_SPIKE', 8, 180, 1, 'Triggers when WARNING entries exceed threshold within the time window (seconds).'),
('Repeated Error Detection', 'REPEATED_ERROR', 3, 300, 1, 'Triggers when the same normalized error occurs repeatedly within the time window (seconds).'),
('Critical Event Detection', 'CRITICAL_EVENT', 1, 60, 1, 'Triggers immediately whenever a CRITICAL or FATAL log event is detected.'),
('Suspicious Security Activity', 'SUSPICIOUS_ACTIVITY', 4, 300, 1, 'Triggers on repeated failed logins, unauthorized access, or security warnings in the window.'),
('Total Error Threshold', 'ERROR_THRESHOLD', 20, 3600, 1, 'Triggers when cumulative errors in a file cross the configured hourly threshold.');

INSERT IGNORE INTO `app_settings` (`setting_key`, `setting_value`, `description`) VALUES
('monitor_interval_seconds', '2.0', 'Polling fallback interval in seconds for checking monitored files.'),
('alert_retention_days', '30', 'Number of days before old acknowledged alerts are eligible for cleanup.'),
('anomaly_cooldown_seconds', '60', 'Minimum cooldown in seconds between identical spike anomalies per file.'),
('max_lines_per_batch', '500', 'Maximum log lines processed per file batch transaction.');
