-- ============================================================================
-- MyDrivingGod Database Initialization Script
-- PostgreSQL 16 with pgvector Extension
-- ============================================================================
-- 此腳本會在 Docker 容器首次啟動時自動執行
-- 用途：建立資料庫結構、啟用擴充功能、建立所有必要的資料表
-- ============================================================================

-- ============================================================================
-- 1. 啟用必要的擴充功能 (Extensions)
-- ============================================================================

-- pgvector: 用於儲存和查詢向量嵌入資料，支援 RAG 檢索
CREATE EXTENSION IF NOT EXISTS vector;

-- uuid-ossp: 用於生成 UUID 主鍵
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================================
-- 2. 建立資料表結構 (Schema Design)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 2.1 organizations: 車隊/分公司階層結構
-- ----------------------------------------------------------------------------
-- 用途：支援多層級的組織架構（例如：總公司 -> 分公司 -> 車隊）
-- parent_id 為 NULL 表示頂層組織（總公司）
-- ----------------------------------------------------------------------------
CREATE TABLE organizations (
    org_id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    parent_id INTEGER REFERENCES organizations(org_id) ON DELETE SET NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE organizations IS '組織階層表：用於管理車隊、分公司的多層級結構';
COMMENT ON COLUMN organizations.org_id IS '組織唯一識別碼（自動遞增）';
COMMENT ON COLUMN organizations.name IS '組織名稱（例如：台北分公司、A車隊）';
COMMENT ON COLUMN organizations.parent_id IS '上層組織ID，NULL表示頂層組織';

-- 建立索引以加速階層查詢
CREATE INDEX idx_organizations_parent_id ON organizations(parent_id);

-- ----------------------------------------------------------------------------
-- 2.2 users: 使用者帳號表（駕駛、管理員、車隊經理）
-- ----------------------------------------------------------------------------
-- 用途：儲存所有系統使用者的帳號資訊和權限
-- role 欄位定義使用者角色：'admin'（系統管理員）、'manager'（車隊經理）、'driver'（駕駛）
-- org_id 關聯到所屬組織，用於權限控制（例如：車隊經理只能看到自己車隊的資料）
-- ----------------------------------------------------------------------------
CREATE TABLE users (
    user_id SERIAL PRIMARY KEY,
    username VARCHAR(100) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('admin', 'manager', 'driver')),
    org_id INTEGER REFERENCES organizations(org_id) ON DELETE SET NULL,
    full_name VARCHAR(255),
    email VARCHAR(255),
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE users IS '使用者帳號表：儲存駕駛、管理員、車隊經理的帳號資訊';
COMMENT ON COLUMN users.user_id IS '使用者唯一識別碼（自動遞增）';
COMMENT ON COLUMN users.username IS '使用者帳號（唯一）';
COMMENT ON COLUMN users.password_hash IS '密碼雜湊值（建議使用 bcrypt）';
COMMENT ON COLUMN users.role IS '使用者角色：admin=系統管理員, manager=車隊經理, driver=駕駛';
COMMENT ON COLUMN users.org_id IS '所屬組織ID，NULL表示系統管理員（不屬於特定組織）';

-- 建立索引以加速查詢
CREATE INDEX idx_users_org_id ON users(org_id);
CREATE INDEX idx_users_role ON users(role);
CREATE INDEX idx_users_username ON users(username);

-- ----------------------------------------------------------------------------
-- 2.3 vehicles: 車輛基本資訊表
-- ----------------------------------------------------------------------------
-- 用途：儲存所有監控車輛的基本資訊
-- vehicle_id 使用 VARCHAR 因為可能使用車牌號碼或自訂編號作為主鍵
-- ----------------------------------------------------------------------------
CREATE TABLE vehicles (
    vehicle_id VARCHAR(50) PRIMARY KEY,
    model_type VARCHAR(100),
    license_plate VARCHAR(20) UNIQUE,
    org_id INTEGER REFERENCES organizations(org_id) ON DELETE SET NULL,
    status VARCHAR(20) DEFAULT 'active' CHECK (status IN ('active', 'maintenance', 'retired')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE vehicles IS '車輛基本資訊表：儲存所有監控車輛的資料';
COMMENT ON COLUMN vehicles.vehicle_id IS '車輛唯一識別碼（例如：BUS-001、TP-1234）';
COMMENT ON COLUMN vehicles.model_type IS '車輛型號（例如：Toyota Hiace、Volvo B7R）';
COMMENT ON COLUMN vehicles.license_plate IS '車牌號碼（唯一）';
COMMENT ON COLUMN vehicles.org_id IS '所屬組織ID';

-- 建立索引
CREATE INDEX idx_vehicles_org_id ON vehicles(org_id);
CREATE INDEX idx_vehicles_status ON vehicles(status);

-- ----------------------------------------------------------------------------
-- 2.4 trips: 行車行程綁定紀錄表
-- ----------------------------------------------------------------------------
-- 用途：記錄每次駕駛與車輛的綁定關係（行程）
-- 當 Edge 端完成身份驗證和車輛綁定後，會建立一筆 trip 記錄
-- status 欄位追蹤行程狀態：'active'（進行中）、'completed'（已完成）
-- 用於計算駕駛的累計工時，進而計算違規密度（Density = Score / Total_Hours）
-- ----------------------------------------------------------------------------
CREATE TABLE trips (
    trip_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    driver_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    vehicle_id VARCHAR(50) NOT NULL REFERENCES vehicles(vehicle_id) ON DELETE CASCADE,
    start_time TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    end_time TIMESTAMP WITH TIME ZONE,
    status VARCHAR(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed', 'cancelled')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE trips IS '行車行程綁定紀錄表：記錄駕駛與車輛的綁定關係，用於計算工時和違規密度';
COMMENT ON COLUMN trips.trip_id IS '行程唯一識別碼（UUID）';
COMMENT ON COLUMN trips.driver_id IS '駕駛ID（FK -> users.user_id）';
COMMENT ON COLUMN trips.vehicle_id IS '車輛ID（FK -> vehicles.vehicle_id）';
COMMENT ON COLUMN trips.start_time IS '行程開始時間（Edge 端發送 trip/start 訊息的時間戳）';
COMMENT ON COLUMN trips.end_time IS '行程結束時間（NULL表示進行中）';
COMMENT ON COLUMN trips.status IS '行程狀態：active=進行中, completed=已完成, cancelled=已取消';

-- 建立索引以加速查詢（常用於查詢某駕駛的活躍行程或歷史行程）
CREATE INDEX idx_trips_driver_id ON trips(driver_id);
CREATE INDEX idx_trips_vehicle_id ON trips(vehicle_id);
CREATE INDEX idx_trips_status ON trips(status);
CREATE INDEX idx_trips_start_time ON trips(start_time);
CREATE INDEX idx_trips_driver_start ON trips(driver_id, start_time); -- 複合索引：查詢某駕駛的行程列表

-- ----------------------------------------------------------------------------
-- 2.5 events: 違規事實表（結構化資料）
-- ----------------------------------------------------------------------------
-- 用途：儲存 Edge 端偵測到的違規事件，包含原始分數和歸一化分數
-- event_type: 違規類型（例如：'fatigue'疲勞、'phone_use'使用手機、'distraction'分心）
-- raw_score: Edge 端產生的原始分數（客觀事實，不帶業務邏輯）
-- normalized_score: 經過權重計算和時空歸一化後的分數（Absolute_Score / Total_Hours）
-- details JSONB: 儲存結構化的違規詳情（例如：PERCLOS值、持續時間、信心度等）
-- video_url: 指向 GCS 儲存的影片 URL
-- ----------------------------------------------------------------------------
CREATE TABLE events (
    event_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    trip_id UUID NOT NULL REFERENCES trips(trip_id) ON DELETE CASCADE,
    event_type VARCHAR(50) NOT NULL,
    raw_score FLOAT NOT NULL DEFAULT 0.0,
    normalized_score FLOAT NOT NULL DEFAULT 0.0,
    video_url TEXT,
    details JSONB DEFAULT '{}',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE events IS '違規事實表：儲存 Edge 端偵測到的違規事件，包含原始分數和歸一化分數';
COMMENT ON COLUMN events.event_id IS '違規事件唯一識別碼（UUID）';
COMMENT ON COLUMN events.trip_id IS '所屬行程ID（FK -> trips.trip_id）';
COMMENT ON COLUMN events.event_type IS '違規類型（例如：fatigue, phone_use, distraction, lane_departure）';
COMMENT ON COLUMN events.raw_score IS 'Edge 端產生的原始分數（客觀事實，不帶業務邏輯）';
COMMENT ON COLUMN events.normalized_score IS '經過權重計算和時空歸一化後的分數（Absolute_Score / Total_Hours）';
COMMENT ON COLUMN events.video_url IS 'GCS 影片 URL（例如：gs://bucket/video.mp4）';
COMMENT ON COLUMN events.details IS '違規詳情（JSON格式，例如：{"confidence": 0.98, "duration_ms": 3500, "subtype": "eyes_closed"}）';

-- 建立索引以加速查詢
CREATE INDEX idx_events_trip_id ON events(trip_id);
CREATE INDEX idx_events_event_type ON events(event_type);
CREATE INDEX idx_events_created_at ON events(created_at);
CREATE INDEX idx_events_normalized_score ON events(normalized_score); -- 用於查詢高風險違規
CREATE INDEX idx_events_details_gin ON events USING GIN(details); -- GIN 索引用於 JSONB 查詢

-- ----------------------------------------------------------------------------
-- 2.6 event_embeddings: 違規語意向量表（用於 RAG 檢索）
-- ----------------------------------------------------------------------------
-- 用途：儲存違規事件的語意向量嵌入，用於 RAG（Retrieval-Augmented Generation）檢索
-- 當 Worker 處理違規事件時，會將違規描述（例如："夜間閉眼3秒"）送給 Gemini Embedding API
-- 取得 768 維向量後，儲存在此表中
-- 當需要生成 AI 教練建議時，可以透過向量相似度搜尋歷史違規案例
-- SQL 範例：SELECT * FROM event_embeddings ORDER BY embedding <-> current_vector LIMIT 3;
-- ----------------------------------------------------------------------------
CREATE TABLE event_embeddings (
    id SERIAL PRIMARY KEY,
    event_id UUID NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
    embedding vector(768) NOT NULL,
    description TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE event_embeddings IS '違規語意向量表：儲存違規事件的語意向量嵌入，用於 RAG 檢索';
COMMENT ON COLUMN event_embeddings.id IS '向量記錄唯一識別碼（自動遞增）';
COMMENT ON COLUMN event_embeddings.event_id IS '關聯的違規事件ID（FK -> events.event_id）';
COMMENT ON COLUMN event_embeddings.embedding IS '語意向量（768維，使用 Gemini embedding-001 模型）';
COMMENT ON COLUMN event_embeddings.description IS '違規描述文字（用於除錯和人工檢視）';

-- 建立索引以加速向量相似度搜尋（使用 ivfflat 索引，適合大量資料）
-- 注意：需要先有一些資料才能建立 ivfflat 索引，這裡先建立基本的 HNSW 索引
CREATE INDEX idx_event_embeddings_event_id ON event_embeddings(event_id);
CREATE INDEX idx_event_embeddings_vector ON event_embeddings USING hnsw (embedding vector_cosine_ops);

-- ----------------------------------------------------------------------------
-- 2.7 coaching_sessions: AI 教練互動紀錄表
-- ----------------------------------------------------------------------------
-- 用途：記錄 AI 教練與駕駛的互動過程
-- 當違規密度超標時，系統會觸發 AI 教練邏輯：
--   1. 透過 RAG 檢索找出相似的歷史違規案例
--   2. 結合本次違規、歷史教訓、團隊平均，呼叫 Gemini Pro 生成建議
--   3. 將建議儲存在 ai_message 欄位
-- driver_reply: 駕駛在 App 上的回覆（例如："教練，我當時是因為閃避機車才偏離車道..."）
-- is_resolved: 是否已解決（後端會呼叫 Gemini 分析駕駛回覆，若合理則標記為 TRUE）
-- forced_interaction: 是否為強制介入（嚴重違規時，駕駛必須閱讀建議並回覆後才能解鎖）
-- ----------------------------------------------------------------------------
CREATE TABLE coaching_sessions (
    session_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    driver_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    trigger_event_id UUID REFERENCES events(event_id) ON DELETE SET NULL,
    ai_message TEXT NOT NULL,
    driver_reply TEXT,
    is_resolved BOOLEAN DEFAULT FALSE,
    forced_interaction BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE coaching_sessions IS 'AI 教練互動紀錄表：記錄 AI 教練與駕駛的互動過程';
COMMENT ON COLUMN coaching_sessions.session_id IS '教練互動會話唯一識別碼（UUID）';
COMMENT ON COLUMN coaching_sessions.driver_id IS '駕駛ID（FK -> users.user_id）';
COMMENT ON COLUMN coaching_sessions.trigger_event_id IS '觸發此次教練互動的違規事件ID（FK -> events.event_id）';
COMMENT ON COLUMN coaching_sessions.ai_message IS 'AI 教練生成的建議訊息（由 Gemini Pro 生成）';
COMMENT ON COLUMN coaching_sessions.driver_reply IS '駕駛的回覆（在 App 上輸入）';
COMMENT ON COLUMN coaching_sessions.is_resolved IS '是否已解決（TRUE表示駕駛回覆合理，問題已解決）';
COMMENT ON COLUMN coaching_sessions.forced_interaction IS '是否為強制介入（TRUE表示駕駛必須回覆後才能解鎖）';

-- 建立索引以加速查詢
CREATE INDEX idx_coaching_sessions_driver_id ON coaching_sessions(driver_id);
CREATE INDEX idx_coaching_sessions_trigger_event_id ON coaching_sessions(trigger_event_id);
CREATE INDEX idx_coaching_sessions_is_resolved ON coaching_sessions(is_resolved);
CREATE INDEX idx_coaching_sessions_forced_interaction ON coaching_sessions(forced_interaction);
CREATE INDEX idx_coaching_sessions_driver_resolved ON coaching_sessions(driver_id, is_resolved); -- 複合索引：查詢某駕駛未解決的教練互動

-- ----------------------------------------------------------------------------
-- 2.8 config_weights: 動態權重設定表
-- ----------------------------------------------------------------------------
-- 用途：儲存系統的動態權重設定，用於計算違規分數
-- Worker 在處理違規事件時，會讀取此表的權重值來計算 Absolute_Score
-- 例如：夜間時段權重 1.5、高速公路權重 1.2、雨天權重 1.3
-- 這樣可以讓系統根據不同情境動態調整違規分數的嚴重程度
-- ----------------------------------------------------------------------------
CREATE TABLE config_weights (
    config_key VARCHAR(100) PRIMARY KEY,
    value FLOAT NOT NULL DEFAULT 1.0,
    description TEXT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL
);

COMMENT ON TABLE config_weights IS '動態權重設定表：儲存系統的動態權重設定，用於計算違規分數';
COMMENT ON COLUMN config_weights.config_key IS '權重設定鍵值（例如：night_time_weight, highway_weight, rainy_weight）';
COMMENT ON COLUMN config_weights.value IS '權重數值（例如：1.5 表示該情境下分數乘以 1.5）';
COMMENT ON COLUMN config_weights.description IS '權重設定的說明（例如：夜間時段（22:00-06:00）的權重倍數）';
COMMENT ON COLUMN config_weights.updated_by IS '最後更新者ID（FK -> users.user_id）';

-- 插入預設權重設定
INSERT INTO config_weights (config_key, value, description) VALUES
    ('night_time_weight', 1.5, '夜間時段（22:00-06:00）的權重倍數'),
    ('highway_weight', 1.2, '高速公路路段的權重倍數'),
    ('rainy_weight', 1.3, '雨天時段的權重倍數'),
    ('default_weight', 1.0, '預設權重（無特殊情境時使用）');

-- ============================================================================
-- 3. 建立觸發器（Triggers）用於自動更新 updated_at 欄位
-- ============================================================================

-- 建立更新 updated_at 的通用函數
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 為需要的表建立觸發器
CREATE TRIGGER update_organizations_updated_at BEFORE UPDATE ON organizations
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_users_updated_at BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_vehicles_updated_at BEFORE UPDATE ON vehicles
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_trips_updated_at BEFORE UPDATE ON trips
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_coaching_sessions_updated_at BEFORE UPDATE ON coaching_sessions
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_config_weights_updated_at BEFORE UPDATE ON config_weights
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- 4. 初始化完成訊息
-- ============================================================================

DO $$
BEGIN
    RAISE NOTICE '========================================';
    RAISE NOTICE 'MyDrivingGod Database Initialization';
    RAISE NOTICE 'Completed Successfully!';
    RAISE NOTICE '========================================';
    RAISE NOTICE 'Extensions enabled: vector, uuid-ossp';
    RAISE NOTICE 'Tables created: organizations, users, vehicles, trips, events, event_embeddings, coaching_sessions, config_weights';
    RAISE NOTICE 'Default weights inserted into config_weights';
    RAISE NOTICE '========================================';
END $$;
