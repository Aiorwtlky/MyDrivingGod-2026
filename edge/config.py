"""
MyDrivingGod Edge 端配置檔案
用於設定 GCP 連線、Topic、Bucket 等參數
"""

import os
from pathlib import Path

# 專案根目錄路徑
PROJECT_ROOT = Path(__file__).parent.parent

# GCP 設定
# 注意：若需要修改 Project ID，請在此處更改
GCP_PROJECT_ID = "mdg2026"
GCP_TOPIC_NAME = "driving-events"
GCP_BUCKET_NAME = "my-driving-god-videos-main"

# GCP 憑證路徑（指向根目錄的 gcp-key.json）
CREDENTIALS_PATH = PROJECT_ROOT / "gcp-key.json"

# 確認憑證檔案存在
if not CREDENTIALS_PATH.exists():
    print(f"警告：GCP 憑證檔案不存在於 {CREDENTIALS_PATH}")
    print("請確保 gcp-key.json 檔案位於專案根目錄")

# Pub/Sub Topic 完整路徑
PUBSUB_TOPIC = f"projects/{GCP_PROJECT_ID}/topics/{GCP_TOPIC_NAME}"

# 相機設定
CAMERA_INDEX = 0  # Mac 上通常是 0 或 1，可根據實際情況調整
CAMERA_FPS = 30  # 相機幀率

# 環形緩衝區設定
RING_BUFFER_DURATION = 10  # 保留最近 10 秒的畫面
CLIP_EXTENSION_DURATION = 5  # 觸發後繼續錄製 5 秒

# 本地儲存路徑
TEMP_DIR = PROJECT_ROOT / "edge" / "temp"
LOG_DIR = PROJECT_ROOT / "edge" / "logs"

# 確保目錄存在
TEMP_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

# 日誌設定
LOG_FILE = LOG_DIR / "edge.log"
