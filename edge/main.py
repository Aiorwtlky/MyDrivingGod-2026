"""
MyDrivingGod Edge 端主程式
整合相機、推論引擎、上傳模組和儀表板
使用多執行緒架構運行
"""

import sys
import threading
import signal
from pathlib import Path
import numpy as np

# 添加 edge 目錄到 Python 路徑
sys.path.insert(0, str(Path(__file__).parent))

from PyQt5.QtCore import QObject, pyqtSignal
from core.camera import CameraRingBuffer
from core.inference import HailoInference
from core.uploader import CloudUploader
from ui.dashboard import create_dashboard
import config


class SignalManager(QObject):
    """
    信號管理器（繼承自 QObject）
    定義所有用於線程間通信的 PyQt Signal
    必須在主線程中創建，確保線程安全
    """
    
    # 日誌信號：發送日誌訊息到 GUI
    log_signal = pyqtSignal(str)
    
    # 狀態更新信號：更新狀態標籤
    status_signal = pyqtSignal(str)
    
    # 相機畫面更新信號（如果需要從其他線程直接發送畫面）
    # 注意：目前使用定時器在主線程輪詢，此信號預留給未來使用
    frame_signal = pyqtSignal(np.ndarray)
    
    def __init__(self):
        """初始化信號管理器"""
        super().__init__()

class EdgeSystem:
    """
    邊緣端系統主類別
    管理所有模組的生命週期和執行緒
    """
    
    def __init__(self):
        """初始化系統"""
        self.camera = None
        self.inference = None
        self.uploader = None
        self.app = None
        self.dashboard = None
        self.signal_manager = None  # 使用 SignalManager 取代 log_emitter
        
        self.is_running = False
        
        # 設定訊號處理（優雅關閉）
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame):
        """處理終止訊號"""
        print("\n收到終止訊號，正在關閉系統...")
        self.shutdown()
        sys.exit(0)
    
    def initialize(self):
        """初始化所有模組"""
        print("=== 初始化 MyDrivingGod Edge 系統 ===")
        
        # 0. 先創建 QApplication（必須先於 SignalManager）
        # 注意：如果還沒有 QApplication，需要創建一個
        from PyQt5.QtWidgets import QApplication
        if QApplication.instance() is None:
            self.app = QApplication(sys.argv)
        else:
            self.app = QApplication.instance()
        
        # 1. 初始化信號管理器（必須在主線程中創建，且必須在 QApplication 之後）
        print("\n[1/5] 初始化信號管理器...")
        self.signal_manager = SignalManager()
        print("✓ 信號管理器已初始化")
        
        # 2. 初始化相機緩衝區
        print("\n[2/5] 初始化相機模組...")
        self.camera = CameraRingBuffer()
        if not self.camera.start(config.CAMERA_INDEX):
            raise RuntimeError("相機啟動失敗，請檢查相機是否連接")
        print("✓ 相機模組已啟動")
        
        # 3. 初始化推論引擎（Mock）
        print("\n[3/5] 初始化推論引擎（Mock 模式）...")
        self.inference = HailoInference()
        
        # 設定事件回調：當偵測到違規事件時的處理
        self.inference.set_event_callback(self._on_event_detected)
        print("✓ 推論引擎已準備就緒")
        
        # 4. 初始化上傳模組
        print("\n[4/5] 初始化雲端上傳模組...")
        try:
            self.uploader = CloudUploader()
            print("✓ 雲端上傳模組已初始化")
        except Exception as e:
            print(f"✗ 雲端上傳模組初始化失敗：{e}")
            print("  提示：請確保 gcp-key.json 檔案存在且有效")
            raise
        
        # 5. 初始化儀表板（傳入 signal_manager）
        print("\n[5/5] 初始化儀表板...")
        self.dashboard = create_dashboard(self.camera, self.signal_manager)
        print("✓ 儀表板已準備就緒")
        
        print("\n=== 系統初始化完成 ===\n")
    
    def _on_event_detected(self, event_data):
        """
        違規事件偵測回調函數
        當推論引擎偵測到違規時，此函數會被呼叫
        
        注意：此函數可能在任何線程中執行，因此只能通過信號更新 UI
        
        Args:
            event_data: 事件資料（字典格式）
        """
        event_type = event_data["event"]["type"]
        event_subtype = event_data["event"]["subtype"]
        confidence = event_data["event"]["confidence"]
        
        # 通過信號發送日誌訊息（線程安全）
        if self.signal_manager:
            self.signal_manager.log_signal.emit(
                f"🚨 偵測到違規事件：{event_type}/{event_subtype} "
                f"(confidence: {confidence:.2f})"
            )
        
        # 啟動上傳執行緒（非阻塞）
        upload_thread = threading.Thread(
            target=self._handle_event_upload,
            args=(event_data,),
            daemon=True
        )
        upload_thread.start()
    
    def _handle_event_upload(self, event_data):
        """
        處理事件上傳（在獨立執行緒中執行）
        
        注意：此函數在獨立線程中執行，所有 UI 更新必須通過信號完成
        
        Args:
            event_data: 事件資料
        """
        try:
            # 1. 從相機緩衝區儲存影片片段（過去 10 秒 + 未來 5 秒）
            if self.signal_manager:
                self.signal_manager.log_signal.emit("📹 正在儲存影片片段...")
            
            video_path = self.camera.save_clip()
            
            if not video_path:
                if self.signal_manager:
                    self.signal_manager.log_signal.emit("⚠️ 警告：影片片段儲存失敗")
                # 即使沒有影片，也繼續上傳事件資料
            else:
                if self.signal_manager:
                    self.signal_manager.log_signal.emit(f"✓ 影片片段已儲存：{video_path.name}")
            
            # 2. 上傳事件和影片到雲端
            if self.signal_manager:
                self.signal_manager.log_signal.emit("☁️ 正在上傳到雲端...")
            
            success = self.uploader.upload_event(event_data, video_path)
            
            if success:
                if self.signal_manager:
                    self.signal_manager.log_signal.emit(
                        f"✓ 事件已成功上傳到 GCP Pub/Sub"
                    )
            else:
                if self.signal_manager:
                    self.signal_manager.log_signal.emit("✗ 事件上傳失敗")
        
        except Exception as e:
            error_msg = f"錯誤：處理事件上傳時發生異常 - {e}"
            print(error_msg)
            if self.signal_manager:
                self.signal_manager.log_signal.emit(f"✗ {error_msg}")
    
    def start(self, driver_id: int = 101, vehicle_id: str = "BUS-001"):
        """
        啟動系統
        
        Args:
            driver_id: 駕駛 ID（預設 101）
            vehicle_id: 車輛 ID（預設 "BUS-001"）
        """
        if self.is_running:
            print("警告：系統已在執行中")
            return
        
        self.is_running = True
        
        # 記錄到儀表板（通過信號）
        if self.signal_manager:
            self.signal_manager.log_signal.emit(f"🚗 駕駛 ID: {driver_id}, 車輛 ID: {vehicle_id}")
            self.signal_manager.log_signal.emit("▶️ 系統已啟動，開始監控...")
        
        # 啟動推論引擎
        self.inference.start(driver_id=driver_id, vehicle_id=vehicle_id)
        
        # 記錄啟動訊息（通過信號）
        if self.signal_manager:
            self.signal_manager.log_signal.emit("✓ 推論引擎（Mock）已啟動")
            self.signal_manager.log_signal.emit(
                f"  將在 10-20 秒間隔隨機觸發違規事件"
            )
        
        # 運行 GUI（阻塞）
        print("\n=== 系統已啟動，GUI 正在運行 ===")
        print("按 Ctrl+C 或關閉視窗以停止系統\n")
        
        try:
            self.dashboard.show()
            sys.exit(self.app.exec_())
        except KeyboardInterrupt:
            print("\n收到中斷訊號")
            self.shutdown()
    
    def shutdown(self):
        """優雅關閉系統"""
        if not self.is_running:
            return
        
        print("\n=== 正在關閉系統 ===")
        
        # 記錄到儀表板（通過信號）
        if self.signal_manager:
            self.signal_manager.log_signal.emit("⏹️ 正在關閉系統...")
        
        # 停止推論引擎
        if self.inference:
            self.inference.stop()
            print("✓ 推論引擎已停止")
        
        # 停止相機
        if self.camera:
            self.camera.stop()
            print("✓ 相機已停止")
        
        self.is_running = False
        print("=== 系統已關閉 ===")


def main():
    """主函數入口"""
    print("""
    ╔═══════════════════════════════════════════╗
    ║   MyDrivingGod - Edge Core System         ║
    ║   Phase 2: Edge Development (Mock Mode)   ║
    ╚═══════════════════════════════════════════╝
    """)
    
    # 檢查 GCP 憑證
    if not config.CREDENTIALS_PATH.exists():
        print(f"\n❌ 錯誤：GCP 憑證檔案不存在")
        print(f"   請確保 {config.CREDENTIALS_PATH} 檔案存在")
        print("\n   提示：請將 GCP Service Account Key 放置於專案根目錄")
        sys.exit(1)
    
    # 建立並啟動系統
    system = EdgeSystem()
    
    try:
        # 初始化
        system.initialize()
        
        # 啟動（可以從命令列參數取得 driver_id 和 vehicle_id，這裡使用預設值）
        driver_id = 101
        vehicle_id = "BUS-001"
        
        if len(sys.argv) > 1:
            driver_id = int(sys.argv[1])
        if len(sys.argv) > 2:
            vehicle_id = sys.argv[2]
        
        system.start(driver_id=driver_id, vehicle_id=vehicle_id)
    
    except KeyboardInterrupt:
        print("\n收到中斷訊號")
        system.shutdown()
    except Exception as e:
        print(f"\n❌ 系統錯誤：{e}")
        import traceback
        traceback.print_exc()
        system.shutdown()
        sys.exit(1)


if __name__ == "__main__":
    main()
