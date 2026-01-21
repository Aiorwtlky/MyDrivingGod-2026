"""
神經推論模組 (The Brain) - Mock 版本
在 Mac 開發環境中，模擬 Hailo 推論引擎的行為
每隔隨機時間觸發違規事件（疲勞、滑手機等）
"""

import time
import random
import threading
from typing import Optional, Dict, Callable
from datetime import datetime
import sys
from pathlib import Path

# 添加 edge 目錄到路徑以導入 config（如果需要）
sys.path.insert(0, str(Path(__file__).parent.parent))
from core.signals import SystemSignals

class HailoInference:
    """
    Hailo 推論引擎類別（Mock 版本）
    模擬 Edge 端的 AI 推論行為
    """
    
    def __init__(self, signals: Optional[SystemSignals] = None):
        """初始化推論引擎"""
        self.is_running = False
        self.inference_thread: Optional[threading.Thread] = None
        self.event_callback: Optional[Callable] = None
        self.signals = signals

        # Mock 參數設定
        self.min_interval = 10  # 最小觸發間隔（秒）
        self.max_interval = 20  # 最大觸發間隔（秒）

        # 違規類型選項
        self.event_types = [
            {
                "type": "fatigue",
                "subtype": "eyes_closed",
                "base_confidence": 0.85,
                "description": "偵測到閉眼"
            },
            {
                "type": "fatigue",
                "subtype": "perclos_high",
                "base_confidence": 0.75,
                "description": "PERCLOS 值過高"
            },
            {
                "type": "phone",
                "subtype": "phone_detected",
                "base_confidence": 0.90,
                "description": "偵測到使用手機"
            },
            {
                "type": "distraction",
                "subtype": "gaze_away",
                "base_confidence": 0.70,
                "description": "視線偏離道路"
            }
        ]
    
    def set_event_callback(self, callback: Callable):
        """
        設定事件回調函數
        當偵測到違規事件時，會呼叫此函數
        
        Args:
            callback: 回調函數，接受 event_data (Dict) 作為參數
        """
        self.event_callback = callback
    
    def start(self, driver_id: int = 101, vehicle_id: str = "BUS-001"):
        """
        啟動推論引擎（Mock 模式）
        
        Args:
            driver_id: 駕駛 ID（預設 101）
            vehicle_id: 車輛 ID（預設 "BUS-001"）
        """
        if self.is_running:
            print("警告：推論引擎已在執行中")
            return
        
        self.driver_id = driver_id
        self.vehicle_id = vehicle_id
        self.is_running = True
        
        # 啟動推論執行緒
        self.inference_thread = threading.Thread(target=self._mock_inference_loop, daemon=True)
        self.inference_thread.start()
        
        if self.signals:
            self.signals.log_message.emit("✓ 推論引擎（Mock）已啟動")
        else:
            print("推論引擎（Mock）已啟動")
    
    def _mock_inference_loop(self):
        """內部方法：Mock 推論迴圈，隨機觸發違規事件"""
        while self.is_running:
            # 隨機等待一段時間
            wait_time = random.uniform(self.min_interval, self.max_interval)
            time.sleep(wait_time)
            
            if not self.is_running:
                break
            
            # 隨機選擇一個違規類型
            event_template = random.choice(self.event_types)
            
            # 產生事件資料（符合架構書規範）
            event_data = {
                "meta": {
                    "driver_id": self.driver_id,
                    "vehicle_id": self.vehicle_id,
                    "timestamp": int(time.time())
                },
                "hardware": {
                    "cpu_temp": round(random.uniform(45.0, 65.0), 1),
                    "ssd_usage": round(random.uniform(0.2, 0.6), 2)
                },
                "event": {
                    "type": event_template["type"],
                    "subtype": event_template["subtype"],
                    "duration_ms": random.randint(2000, 5000),
                    "confidence": round(random.uniform(event_template["base_confidence"] - 0.1, 
                                                       event_template["base_confidence"] + 0.1), 2),
                    "snapshot_gcs_url": None  # 先設為 None，上傳後會更新
                }
            }
            
            # 觸發回調函數
            if self.event_callback:
                try:
                    self.event_callback(event_data)
                except Exception as e:
                    if self.signals:
                        self.signals.log_message.emit(f"✗ 事件回調函數執行失敗：{e}")
                    else:
                        print(f"錯誤：事件回調函數執行失敗 - {e}")
            
            log_text = f"[推論] 觸發事件：{event_template['description']} (confidence: {event_data['event']['confidence']})"
            if self.signals:
                self.signals.log_message.emit(log_text)
                self.signals.alert_trigger.emit(f"偵測事件：{event_template['description']}")
            else:
                print(log_text)
    
    def stop(self):
        """停止推論引擎"""
        self.is_running = False
        
        if self.inference_thread:
            self.inference_thread.join(timeout=2.0)
        
        if self.signals:
            self.signals.log_message.emit("推論引擎已停止")
        else:
            print("推論引擎已停止")
    
    def run_mock(self, driver_id: int = 101, vehicle_id: str = "BUS-001"):
        """
        Mock 模式的別名方法（向後兼容）
        
        Args:
            driver_id: 駕駛 ID
            vehicle_id: 車輛 ID
        """
        self.start(driver_id, vehicle_id)
