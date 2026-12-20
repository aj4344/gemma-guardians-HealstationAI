"""A snapshot of config.py values for the case store, ingestion and job system.

config.py stays the only place that reads the environment; this dataclass
lets tests build an isolated runtime (temporary data directory, test key)
without patching module globals.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path

import config

MB = 1024 * 1024


@dataclass
class Settings:
    deployment_mode: str = config.DEPLOYMENT_MODE
    api_host: str = config.API_HOST
    behind_tls_proxy: bool = config.BEHIND_TLS_PROXY
    trusted_proxy_ips: str = config.TRUSTED_PROXY_IPS
    cors_allow_origins: list[str] = field(default_factory=lambda: list(config.CORS_ALLOW_ORIGINS))
    data_dir: Path = config.DATA_DIR
    kek_env: str = config.HEALSTATION_KEK
    kek_file: Path | None = config.KEK_FILE
    kek_use_keyring: bool = config.KEK_USE_KEYRING
    kek_auto_create: bool = config.KEK_AUTO_CREATE

    session_idle_minutes: int = config.SESSION_IDLE_MINUTES
    session_absolute_hours: int = config.SESSION_ABSOLUTE_HOURS
    login_max_attempts: int = config.LOGIN_MAX_ATTEMPTS
    login_lockout_minutes: int = config.LOGIN_LOCKOUT_MINUTES
    login_rate_per_minute: int = config.LOGIN_RATE_PER_MINUTE
    password_min_length: int = config.PASSWORD_MIN_LENGTH
    device_lock_idle_minutes: int = config.DEVICE_LOCK_IDLE_MINUTES
    allow_insecure_lan: bool = config.ALLOW_INSECURE_LAN

    enable_malware_scan: bool = config.ENABLE_MALWARE_SCAN
    clamd_host: str = config.CLAMD_HOST
    clamd_port: int = config.CLAMD_PORT
    clamd_socket: str = config.CLAMD_SOCKET
    malware_scan_timeout_s: int = config.MALWARE_SCAN_TIMEOUT_S
    malware_scan_fail_open: bool = config.MALWARE_SCAN_FAIL_OPEN

    facilities_file: str = config.FACILITIES_FILE

    case_retention_days: int = config.CASE_RETENTION_DAYS
    outcome_stats_retention_days: int = config.OUTCOME_STATS_RETENTION_DAYS
    problem_report_retention_days: int = config.PROBLEM_REPORT_RETENTION_DAYS
    retain_raw_uploads: bool = config.RETAIN_RAW_UPLOADS
    sweep_interval_seconds: int = config.SWEEP_INTERVAL_SECONDS
    backup_dir: str = config.BACKUP_DIR
    backup_hour: int = config.BACKUP_HOUR
    backup_keep_days: int = config.BACKUP_KEEP_DAYS
    audio_retention_seconds: int = config.AUDIO_RETENTION_SECONDS

    max_audio_bytes: int = config.MAX_AUDIO_MB * MB
    max_audio_seconds: int = config.MAX_AUDIO_SECONDS
    max_image_bytes: int = config.MAX_IMAGE_MB * MB
    max_image_pixels: int = config.MAX_IMAGE_PIXELS
    image_max_edge_px: int = config.IMAGE_MAX_EDGE_PX
    max_pdf_bytes: int = config.MAX_PDF_MB * MB
    max_pdf_pages: int = config.MAX_PDF_PAGES
    max_ocr_pages: int = config.MAX_OCR_PAGES
    pdf_parser_cpu_seconds: int = config.PDF_PARSER_CPU_SECONDS
    pdf_parser_memory_mb: int = config.PDF_PARSER_MEMORY_MB
    pdf_scanned_page_min_chars: int = config.PDF_SCANNED_PAGE_MIN_CHARS
    ocr_dpi: int = config.OCR_DPI
    ocr_languages: str = config.OCR_LANGUAGES
    lab_result_max_age_days: int = config.LAB_RESULT_MAX_AGE_DAYS
    max_dicom_upload_bytes: int = config.MAX_DICOM_UPLOAD_MB * MB
    max_dicom_files: int = config.MAX_DICOM_FILES
    max_dicom_uncompressed_bytes: int = config.MAX_DICOM_UNCOMPRESSED_MB * MB
    max_zip_ratio: int = config.MAX_ZIP_RATIO
    max_key_slices: int = config.MAX_KEY_SLICES
    max_dicom_file_bytes: int = config.MAX_DICOM_FILE_MB * MB
    max_dicom_series: int = config.MAX_DICOM_SERIES
    max_dicom_slice_pixels: int = config.MAX_DICOM_SLICE_PIXELS
    dicom_key_image_edge_px: int = config.DICOM_KEY_IMAGE_EDGE_PX
    dicom_worker_cpu_seconds: int = config.DICOM_WORKER_CPU_SECONDS
    dicom_worker_memory_mb: int = config.DICOM_WORKER_MEMORY_MB
    enable_imaging_assist: bool = config.ENABLE_IMAGING_ASSIST
    imaging_assist_max_images: int = config.IMAGING_ASSIST_MAX_IMAGES
    imaging_assist_image_edge_px: int = config.IMAGING_ASSIST_IMAGE_EDGE_PX
    max_attachments_per_case: int = config.MAX_ATTACHMENTS_PER_CASE
    max_recordings_per_case: int = config.MAX_RECORDINGS_PER_CASE

    max_queue_depth: int = config.MAX_QUEUE_DEPTH
    pools: dict[str, int] = field(
        default_factory=lambda: {
            "llm": config.POOL_LLM,
            "stt": config.POOL_STT,
            "ocr": config.POOL_OCR,
            "pdf": config.POOL_PDF,
            "imaging": config.POOL_IMAGING,
        }
    )
    timeout_llm_s: float = config.TIMEOUT_LLM_S
    timeout_ocr_page_s: float = config.TIMEOUT_OCR_PAGE_S
    timeout_imaging_s: float = config.TIMEOUT_IMAGING_S
    timeout_imaging_assist_s: float = config.TIMEOUT_IMAGING_ASSIST_S

    storage_quota_bytes: int = int(config.CASE_STORAGE_QUOTA_GB * 1024 * MB)
    min_free_disk_bytes: int = int(config.MIN_FREE_DISK_GB * 1024 * MB)

    @property
    def is_hub(self) -> bool:
        return self.deployment_mode == "hub"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "healstation.db"

    def replace(self, **changes) -> Settings:
        return dataclasses.replace(self, **changes)
