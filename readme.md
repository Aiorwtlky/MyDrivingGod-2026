系統全域整合架構書 (Master System Architecture Blueprint)
1. 系統全貌與資料流 (End-to-End Data Flow)
這不是三個獨立的系統，而是一條完整的資料流水線。我們將系統定義為四個層級：感知層 (Edge) -> 傳輸層 (Cloud/Network) -> 核心層 (Backend/Data) -> 應用層 (Application)。
核心資料流向圖
1. [Edge] 啟動與身份驗證 -> [Edge] 雙執行緒並行 (錄影緩衝 + AI 推論) -> [Edge] 異常觸發 -> [Cloud] 影片存 GCS / 數據入 Pub/Sub -> [Server] Worker 拉取數據 -> [Server] 權重計算與寫入 DB -> [Server] RAG 檢索與生成教練建議 -> [App/Web] 呈現與互動。

2. 第一層：邊緣感知端 (Edge Layer)
硬體環境: Raspberry Pi 5 + Hailo-8 NPU + 外接 SSD + 觸控螢幕 + USB Cam 開發環境: Mac (模擬) -> 部署至 RPi
2.1 啟動與身份驗證流程 (Initialization)
系統開機後的同步阻塞 (Blocking) 流程，必須嚴格執行，否則不啟動監控。
1. 硬體自檢: 檢查 Hailo 驅動掛載、Cam 連線、網路連線 (Ping GCP)。
2. 生物識別:
    * 啟動 Cam 擷取人臉。
    * 呼叫 Hailo 人臉識別模型 (Face Recognition)。
    * 比對本地緩存的 driver_embeddings.json (若離線也能運作)。
    * 失敗: 螢幕顯示紅鎖，記錄 Unauthorized access。
    * 成功: 取得 driver_id。
3. 車輛綁定:
    * UI 顯示「請確認目前車輛：TP-1234」。
    * 駕駛確認後，打包 {driver_id, vehicle_id, timestamp} 發送至 MQTT trip/start Topic。
2.2 雙執行緒核心運作 (The Core Loop)
驗證通過後，系統進入非同步並行 (Async Parallel) 模式。
* 執行緒 A：視覺記憶 (The Visual Cortex)
    * 技術: FFmpeg subprocess with pipe。
    * 邏輯: 維護 Ring Buffer (環形緩衝區)。
    * 細節: 記憶體中始終保留 T-10s 到 T_now 的 H.264 Raw Stream。這不是寫入 SSD，而是在 RAM 中輪詢，確保零延遲與低寫入耗損。
    * 觸發: 收到執行緒 B 的 Event Signal 後，立即擷取 Buffer[-10s] + 繼續錄 Future[+5s] -> 合併寫入 SSD -> 上傳 GCS。
* 執行緒 B：神經推論 (The Brain)
    * 技術: Hailo SDK (Python API)。
    * 模型: Multi-task Learning (或多模型串接)。
        * Model 1: Face Analysis (Gaze, Head Pose, Eyes Open/Close)。
        * Model 2: Object Detection (Phone, Cigarette)。
    * 邏輯:
        * 計算 PERCLOS (閉眼佔比)。
        * 若 PERCLOS > 0.4 或 Phone_Conf > 0.8 -> 觸發異常。
        * 絕不計算評分: Edge 端只負責產出「客觀事實 (Raw Facts)」，不帶業務邏輯（如扣幾分）。
2.3 邊緣戰情儀表板 (Dashboard UI)
* 技術: PyQt5 (直接跑在 Framebuffer 或 X11)。
* 畫面構成:
    * 左側: 即時 Camera Feed (疊加 Bounding Box)。
    * 右側: 滾動 Log 視窗 (顯示：偵測數值、硬體溫度、上傳狀態)。
    * 狀態列: 顯示目前駕駛姓名、連線狀態 (MQTT Connected)、SSD 剩餘空間。

3. 第二層：雲端傳輸與中介層 (Cloud Middleware Layer)
環境: GCP (Google Cloud Platform) 策略: 使用 GCP 作為「緩衝區」，解決學校防火牆擋 Inbound 連線的問題。
3.1 訊息佇列 (Pub/Sub)
* Topic: driving-events
* 功能: 接收 Edge 發出的 JSON Payload。
* Payload 規範 (完整版):JSON{
*   "meta": { "driver_id": 101, "vehicle_id": "BUS-001", "timestamp": 1705888888 },
*   "hardware": { "cpu_temp": 55, "ssd_usage": 0.4 },
*   "event": {
*     "type": "fatigue",
*     "subtype": "eyes_closed",
*     "duration_ms": 3500,
*     "confidence": 0.98,
*     "snapshot_gcs_url": "gs://bucket/video.mp4"
*   }
* }
* 
3.2 媒體儲存 (Cloud Storage)
* Bucket: my-driving-god-videos
* Lifecycle: 設定 30 天自動刪除 (節省成本)。
* Video Intelligence (預留): 設定 Cloud Function 監聽 Bucket，若檔案上傳則觸發 API (目前程式碼中實作但預設關閉)。

4. 第三層：後端核心與資料處理 (Backend Layer)
環境: 學校 Windows Server (Docker Container) 網路策略: Pull Mode (主動外連 GCP，無需開防火牆 Port)。
4.1 資料處理 Worker (Python ETL)
這是系統的「邏輯大腦」。
1. Subscriber: 長連線監聽 GCP Pub/Sub。
2. 動態權重計算:
    * 讀取 DB config_weights 表 (例如：夜間權重 1.5)。
    * 計算 Absolute_Score = Base_Score * Weight。
3. 時空歸一化 (Normalization):
    * 查詢 trips 表，取得該駕駛今日累計工時。
    * 計算 Density = Absolute_Score / Total_Hours。
4. 語意向量化 (Embedding):
    * 將違規描述 ("夜間閉眼3秒") 丟給 Gemini Embedding API。
    * 取得 vector[1536]。
5. 寫入資料庫: 交易式寫入 (Transactional Write) 至 events 和 event_embeddings。
4.2 AI 教練引擎 (The Coach)
* RAG 檢索:
    * 當 Density 超標，觸發教練邏輯。
    * SQL: SELECT message FROM coaching_history ORDER BY embedding <-> current_vector LIMIT 3;(找出過去怎麼教他的)。
* 生成建議:
    * Prompt: 結合「本次違規」、「歷史教訓」、系統全域整合架構書 (Master System Architecture Blueprint)
* 1. 系統全貌與資料流 (End-to-End Data Flow)
* 這不是三個獨立的系統，而是一條完整的資料流水線。我們將系統定義為四個層級：感知層 (Edge) -> 傳輸層 (Cloud/Network) -> 核心層 (Backend/Data) -> 應用層 (Application)。
* 核心資料流向圖
* [Edge] 啟動與身份驗證 -> [Edge] 雙執行緒並行 (錄影緩衝 + AI 推論) -> [Edge] 異常觸發 -> [Cloud] 影片存 GCS / 數據入 Pub/Sub -> [Server] Worker 拉取數據 -> [Server] 權重計算與寫入 DB -> [Server] RAG 檢索與生成教練建議 -> [App/Web] 呈現與互動。
* 
* 2. 第一層：邊緣感知端 (Edge Layer)
* 硬體環境: Raspberry Pi 5 + Hailo-8 NPU + 外接 SSD + 觸控螢幕 + USB Cam 開發環境: Mac (模擬) -> 部署至 RPi
* 2.1 啟動與身份驗證流程 (Initialization)
* 系統開機後的同步阻塞 (Blocking) 流程，必須嚴格執行，否則不啟動監控。
* 硬體自檢: 檢查 Hailo 驅動掛載、Cam 連線、網路連線 (Ping GCP)。
* 生物識別:
    * 啟動 Cam 擷取人臉。
    * 呼叫 Hailo 人臉識別模型 (Face Recognition)。
    * 比對本地緩存的 driver_embeddings.json (若離線也能運作)。
    * 失敗: 螢幕顯示紅鎖，記錄 Unauthorized access。
    * 成功: 取得 driver_id。
* 車輛綁定:
    * UI 顯示「請確認目前車輛：TP-1234」。
    * 駕駛確認後，打包 {driver_id, vehicle_id, timestamp} 發送至 MQTT trip/start Topic。
* 2.2 雙執行緒核心運作 (The Core Loop)
* 驗證通過後，系統進入非同步並行 (Async Parallel) 模式。
* 執行緒 A：視覺記憶 (The Visual Cortex)
    * 技術: FFmpeg subprocess with pipe。
    * 邏輯: 維護 Ring Buffer (環形緩衝區)。
    * 細節: 記憶體中始終保留 T-10s 到 T_now 的 H.264 Raw Stream。這不是寫入 SSD，而是在 RAM 中輪詢，確保零延遲與低寫入耗損。
    * 觸發: 收到執行緒 B 的 Event Signal 後，立即擷取 Buffer[-10s] + 繼續錄 Future[+5s] -> 合併寫入 SSD -> 上傳 GCS。
* 執行緒 B：神經推論 (The Brain)
    * 技術: Hailo SDK (Python API)。
    * 模型: Multi-task Learning (或多模型串接)。
        * Model 1: Face Analysis (Gaze, Head Pose, Eyes Open/Close)。
        * Model 2: Object Detection (Phone, Cigarette)。
    * 邏輯:
        * 計算 PERCLOS (閉眼佔比)。
        * 若 PERCLOS > 0.4 或 Phone_Conf > 0.8 -> 觸發異常。
        * 絕不計算評分: Edge 端只負責產出「客觀事實 (Raw Facts)」，不帶業務邏輯（如扣幾分）。
* 2.3 邊緣戰情儀表板 (Dashboard UI)
* 技術: PyQt5 (直接跑在 Framebuffer 或 X11)。
* 畫面構成:
    * 左側: 即時 Camera Feed (疊加 Bounding Box)。
    * 右側: 滾動 Log 視窗 (顯示：偵測數值、硬體溫度、上傳狀態)。
    * 狀態列: 顯示目前駕駛姓名、連線狀態 (MQTT Connected)、SSD 剩餘空間。
* 
* 3. 第二層：雲端傳輸與中介層 (Cloud Middleware Layer)
* 環境: GCP (Google Cloud Platform) 策略: 使用 GCP 作為「緩衝區」，解決學校防火牆擋 Inbound 連線的問題。
* 3.1 訊息佇列 (Pub/Sub)
* Topic: driving-events
* 功能: 接收 Edge 發出的 JSON Payload。
* Payload 規範 (完整版):JSON{
*   "meta": { "driver_id": 101, "vehicle_id": "BUS-001", "timestamp": 1705888888 },
*   "hardware": { "cpu_temp": 55, "ssd_usage": 0.4 },
*   "event": {
*     "type": "fatigue",
*     "subtype": "eyes_closed",
*     "duration_ms": 3500,
*     "confidence": 0.98,
*     "snapshot_gcs_url": "gs://bucket/video.mp4"
*   }
* }
* 
* 3.2 媒體儲存 (Cloud Storage)
* Bucket: my-driving-god-videos
* Lifecycle: 設定 30 天自動刪除 (節省成本)。
* Video Intelligence (預留): 設定 Cloud Function 監聽 Bucket，若檔案上傳則觸發 API (目前程式碼中實作但預設關閉)。
* 
* 4. 第三層：後端核心與資料處理 (Backend Layer)
* 環境: 學校 Windows Server (Docker Container) 網路策略: Pull Mode (主動外連 GCP，無需開防火牆 Port)。
* 4.1 資料處理 Worker (Python ETL)
* 這是系統的「邏輯大腦」。
* Subscriber: 長連線監聽 GCP Pub/Sub。
* 動態權重計算:
    * 讀取 DB config_weights 表 (例如：夜間權重 1.5)。
    * 計算 Absolute_Score = Base_Score * Weight。
* 時空歸一化 (Normalization):
    * 查詢 trips 表，取得該駕駛今日累計工時。
    * 計算 Density = Absolute_Score / Total_Hours。
* 語意向量化 (Embedding):
    * 將違規描述 ("夜間閉眼3秒") 丟給 Gemini Embedding API。
    * 取得 vector[1536]。
* 寫入資料庫: 交易式寫入 (Transactional Write) 至 events 和 event_embeddings。
* 4.2 AI 教練引擎 (The Coach)
* RAG 檢索:
    * 當 Density 超標，觸發教練邏輯。
    * SQL: SELECT message FROM coaching_history ORDER BY embedding <-> current_vector LIMIT 3;(找出過去怎麼教他的)。
* 生成建議:
    * Prompt: 結合「本次違規」、「歷史教訓」、「團隊平均」。
    * Call Gemini Pro 生成一段語意通順的建議。
* 強制介入標記: 若違規嚴重，更新 driver_status 為 locked，必須在 App 上閱讀建議並回覆後才能解鎖。
* 
* 5. 第四層：資料儲存層 (Database Layer)
* 技術: PostgreSQL 16 + pgvector Extension 完整 Schema 規劃:
Table Name	用途	關鍵欄位
users	駕駛/管理員帳號	id, org_id, role, password
trips	行車綁定紀錄	id, driver_id, vehicle_id, start_time, end_time
events	違規事實 (結構化)	id, trip_id, type, raw_score, normalized_score, video_url
event_embeddings	違規語意 (向量)	event_id, vector(1536)
coaching_logs	AI 教練互動紀錄	id, driver_id, ai_advice, driver_reply, is_resolved
system_logs	硬體健康日誌	id, device_id, cpu_temp, error_code
匯出到試算表
* 
* 6. 第五層：平台應用層 (Application Layer)
* 6.1 管理端 (Admin Dashboard)
* 技術: React + FastAPI。
* 戰情地圖: 雖然沒 GPS，但用列表顯示所有 Active Trips。若 Edge 斷線 (MQTT Last Will)，顯示離線警告。
* 排班干預: 讀取 coaching_logs 中 is_resolved=False 的駕駛，禁止排入明日班表。
* 權限: Fleet Manager 只能看自己車隊，Admin 看全部。
* 6.2 駕駛端 (Driver App/Web)
* 技術: PWA (Progressive Web App)。
* 學習模式:
    * 顯示 AI 給出的建議。
    * 提供對話框："教練，我當時是因為閃避機車才偏離車道..."
    * 後端再呼叫 Gemini 分析其回覆，若合理則標記 Resolved 並解鎖。
* 
* 開發順序與驗證計畫 (Revised Execution Plan)
* 為了確保這龐大的架構能落地，我們依循 "Data First, Logic Second, UI Last" 的原則。
* Phase 1: 基礎建設與資料庫 (The Foundation)
    * 在 Mac 建立 Docker Compose (Postgres + pgvector)。
    * 在 GCP 開好 Pub/Sub Topic 與 Storage Bucket。
    * 產出: 確保 DB 能存，GCP 能收。
* Phase 2: 邊緣端核心 (Edge Core)
    * 實作 Python Camera + FFmpeg Buffer + Mock Inference。
    * 實作 MQTT 上傳。
    * 驗證: 在 Mac 執行，確認資料能一路流到 GCP Pub/Sub。
* Phase 3: 後端與邏輯串接 (The Connection)
    * 實作 Windows Server 上的 Worker。
    * 拉取 Pub/Sub -> 寫入 DB -> 呼叫 Embedding API。
    * 驗證: Mac 發送假資料，DB 裡出現向量資料。
* Phase 4: AI 教練與 API (The Intelligence)
    * 實作 RAG 搜尋邏輯。
    * 實作 Gemini 教練 Prompting。
    * 開發 FastAPI 接口供前端呼叫。
* Phase 5: 前端與展示 (The Visualization)
    * 開發 RPi Dashboard (PyQt)。
    * 開發 Web Admin/Driver UI。
    * 「團隊平均」。
    * Call Gemini Pro 生成一段語意通順的建議。
* 強制介入標記: 若違規嚴重，更新 driver_status 為 locked，必須在 App 上閱讀建議並回覆後才能解鎖。

5. 第四層：資料儲存層 (Database Layer)
技術: PostgreSQL 16 + pgvector Extension 完整 Schema 規劃:
Table Name	用途	關鍵欄位
users	駕駛/管理員帳號	id, org_id, role, password
trips	行車綁定紀錄	id, driver_id, vehicle_id, start_time, end_time
events	違規事實 (結構化)	id, trip_id, type, raw_score, normalized_score, video_url
event_embeddings	違規語意 (向量)	event_id, vector(1536)
coaching_logs	AI 教練互動紀錄	id, driver_id, ai_advice, driver_reply, is_resolved
system_logs	硬體健康日誌	id, device_id, cpu_temp, error_code
匯出到試算表

6. 第五層：平台應用層 (Application Layer)
6.1 管理端 (Admin Dashboard)
* 技術: React + FastAPI。
* 戰情地圖: 雖然沒 GPS，但用列表顯示所有 Active Trips。若 Edge 斷線 (MQTT Last Will)，顯示離線警告。
* 排班干預: 讀取 coaching_logs 中 is_resolved=False 的駕駛，禁止排入明日班表。
* 權限: Fleet Manager 只能看自己車隊，Admin 看全部。
6.2 駕駛端 (Driver App/Web)
* 技術: PWA (Progressive Web App)。
* 學習模式:
    * 顯示 AI 給出的建議。
    * 提供對話框："教練，我當時是因為閃避機車才偏離車道..."
    * 後端再呼叫 Gemini 分析其回覆，若合理則標記 Resolved 並解鎖。

開發順序與驗證計畫 (Revised Execution Plan)
為了確保這龐大的架構能落地，我們依循 "Data First, Logic Second, UI Last" 的原則。
1. Phase 1: 基礎建設與資料庫 (The Foundation)
    * 在 Mac 建立 Docker Compose (Postgres + pgvector)。
    * 在 GCP 開好 Pub/Sub Topic 與 Storage Bucket。
    * 產出: 確保 DB 能存，GCP 能收。
2. Phase 2: 邊緣端核心 (Edge Core)
    * 實作 Python Camera + FFmpeg Buffer + Mock Inference。
    * 實作 MQTT 上傳。
    * 驗證: 在 Mac 執行，確認資料能一路流到 GCP Pub/Sub。
3. Phase 3: 後端與邏輯串接 (The Connection)
    * 實作 Windows Server 上的 Worker。
    * 拉取 Pub/Sub -> 寫入 DB -> 呼叫 Embedding API。
    * 驗證: Mac 發送假資料，DB 裡出現向量資料。
4. Phase 4: AI 教練與 API (The Intelligence)
    * 實作 RAG 搜尋邏輯。
    * 實作 Gemini 教練 Prompting。
    * 開發 FastAPI 接口供前端呼叫。
5. Phase 5: 前端與展示 (The Visualization)
    * 開發 RPi Dashboard (PyQt)。
    * 開發 Web Admin/Driver UI。
