# MyDrivingGod Edge Core System

Phase 2：邊緣端核心開發（Mac 模擬 RPi 環境）

## 📁 專案結構

```
edge/
├── requirements.txt      # Python 依賴套件
├── config.py            # 配置檔案（GCP、相機等設定）
├── main.py              # 主程式入口
├── README.md            # 本檔案
│
├── core/                # 核心模組
│   ├── __init__.py
│   ├── camera.py        # 視覺記憶（環形緩衝區）
│   ├── inference.py     # 神經推論（Mock 版本）
│   └── uploader.py      # 雲端傳輸（GCP）
│
├── ui/                  # 使用者介面
│   ├── __init__.py
│   └── dashboard.py     # PyQt5 儀表板
│
├── temp/                # 暫存檔案（影片片段）
└── logs/                # 日誌檔案
```

## 🚀 安裝與執行

### 1. 前置需求

- Python 3.8 或更高版本
- Mac 電腦（或支援 OpenCV 的環境）
- Webcam（用於相機模組）
- GCP Service Account Key（`gcp-key.json` 放在專案根目錄）

### 2. 安裝依賴

```bash
cd /Users/aiorwtlky/Downloads/MDG2026/edge
pip install -r requirements.txt
```

**注意**：如果遇到 PyQt5 安裝問題，可以嘗試：

```bash
pip install PyQt5 --upgrade
```

或在 macOS 上使用：

```bash
brew install pyqt5
pip install PyQt5
```

### 3. 設定 GCP 憑證

確保專案根目錄有 `gcp-key.json` 檔案（GCP Service Account Key）。

### 4. 設定 GCP 資源

在執行前，請確保以下 GCP 資源已建立：

- **Pub/Sub Topic**: `driving-events`
- **Cloud Storage Bucket**: `my-driving-god-videos-main`

如果尚未建立，可以使用以下命令（需要 `gcloud` CLI）：

```bash
# 設定專案
gcloud config set project my-driving-god-2026

# 建立 Pub/Sub Topic
gcloud pubsub topics create driving-events

# 建立 Cloud Storage Bucket
gsutil mb -p my-driving-god-2026 gs://my-driving-god-videos-main
```

### 5. 執行系統

```bash
cd /Users/aiorwtlky/Downloads/MDG2026/edge
python main.py
```

或指定駕駛 ID 和車輛 ID：

```bash
python main.py 101 BUS-001
```

### 6. 使用儀表板

執行後會開啟 PyQt5 視窗：

- **左側**：即時相機畫面
- **右側**：系統日誌（顯示偵測事件、上傳狀態等）

### 7. 停止系統

- 按 `Ctrl+C` 在終端機中停止
- 或關閉 PyQt5 視窗

## 🔧 配置說明

編輯 `config.py` 可修改以下設定：

- `GCP_PROJECT_ID`: GCP 專案 ID（預設：`my-driving-god-2026`）
- `GCP_TOPIC_NAME`: Pub/Sub Topic 名稱（預設：`driving-events`）
- `GCP_BUCKET_NAME`: Cloud Storage Bucket 名稱（預設：`my-driving-god-videos-main`）
- `CAMERA_INDEX`: 相機索引（Mac 上通常是 0 或 1）
- `RING_BUFFER_DURATION`: 環形緩衝區保留秒數（預設：10 秒）
- `CLIP_EXTENSION_DURATION`: 觸發後繼續錄製秒數（預設：5 秒）

## 📊 運作流程

1. **相機模組**：持續從 Webcam 擷取畫面，存入環形緩衝區（保留最近 10 秒）
2. **推論引擎（Mock）**：每隔 10-20 秒隨機觸發違規事件（疲勞、滑手機等）
3. **事件處理**：當偵測到違規時：
   - 從緩衝區儲存過去 10 秒 + 未來 5 秒的影片片段
   - 上傳影片到 GCS
   - 組合事件資料並發送到 Pub/Sub
4. **儀表板**：即時顯示相機畫面和系統日誌

## 🐛 疑難排解

### 相機無法啟動

- 確認 Webcam 已連接
- 嘗試修改 `config.py` 中的 `CAMERA_INDEX`（0 或 1）
- 確認沒有其他程式佔用相機

### GCP 上傳失敗

- 確認 `gcp-key.json` 檔案存在且有效
- 確認 Service Account 有足夠權限（Pub/Sub Publisher、Storage Object Creator）
- 確認 GCP 資源（Topic、Bucket）已建立

### PyQt5 無法顯示

- 確認 PyQt5 已正確安裝：`python -c "import PyQt5; print('OK')"`
- 在 macOS 上，可能需要安裝 XQuartz：`brew install --cask xquartz`

## 📝 開發說明

### Mock 模式

目前的推論引擎為 **Mock 版本**，會隨機觸發違規事件。在實際部署到 RPi 時，需要：

1. 替換 `core/inference.py` 中的 `HailoInference` 類別
2. 實作真正的 Hailo SDK 整合
3. 移除 Mock 邏輯，使用真實的 AI 推論結果

### 後續開發

- Phase 3：後端 Worker（拉取 Pub/Sub 資料並寫入資料庫）
- Phase 4：AI 教練引擎（RAG 檢索與 Gemini 生成建議）
- Phase 5：前端應用（管理端 Dashboard 和駕駛端 App）

## 📄 授權

本專案屬於 MyDrivingGod 系統的一部分。
