"""
MyDrivingGod Edge 端主程式
整合相機、推論引擎、上傳模組和儀表板
採用「嚴格信號隔離」：只有主執行緒持有並操作 UI 物件
"""

import sys
import threading
import signal
from pathlib import Path

# 添加 edge 目錄到 Python 路徑
sys.path.insert(0, str(Path(__file__).parent))

from PyQt5.QtWidgets import QApplication

from core.camera import CameraRingBuffer
from core.inference import HailoInference
from core.uploader import CloudUploader
from core.signals import SystemSignals
from ui.dashboard import EdgeDashboard
import config


class MainApp:
    """
    邊緣端主應用，確保所有 UI 操作僅在主執行緒透過信號進行
    """

    def __init__(self):
        self.camera = None
        self.inference = None
        self.uploader = None
        self.app = None
        self.dashboard = None
        self.signals = None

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
        """初始化所有模組（僅在主執行緒執行）"""
        print("=== 初始化 MyDrivingGod Edge 系統 ===")

        # 0. 建立 QApplication
        if QApplication.instance() is None:
            self.app = QApplication(sys.argv)
        else:
            self.app = QApplication.instance()

        # 1. 建立系統信號（主執行緒）
        print("\n[1/5] 初始化信號...")
        self.signals = SystemSignals()
        print("✓ 信號已建立")

        # 2. 初始化相機
        print("\n[2/5] 初始化相機模組...")
        self.camera = CameraRingBuffer(signals=self.signals)
        if not self.camera.start(config.CAMERA_INDEX):
            raise RuntimeError("相機啟動失敗，請檢查相機是否連接")
        print("✓ 相機模組已啟動")

        # 3. 初始化推論引擎
        print("\n[3/5] 初始化推論引擎（Mock 模式）...")
        self.inference = HailoInference(signals=self.signals)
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

        # 5. 建立儀表板（僅主執行緒持有）
        print("\n[5/5] 初始化儀表板...")
        self.dashboard = EdgeDashboard(camera_buffer=self.camera)
        self._connect_signals()
        print("✓ 儀表板已準備就緒")

        print("\n=== 系統初始化完成 ===\n")

    def _connect_signals(self):
        """將系統信號連接到儀表板槽函式"""
        if not self.signals or not self.dashboard:
            return

        self.signals.log_message.connect(self.dashboard.add_log)
        self.signals.frame_update.connect(self.dashboard.update_frame)
        self.signals.alert_trigger.connect(self.dashboard.update_status)

    def _on_event_detected(self, event_data):
        """
        推論執行緒的事件回調
        只發射信號，不直接觸碰 UI
        """
        event_type = event_data["event"]["type"]
        event_subtype = event_data["event"]["subtype"]
        confidence = event_data["event"]["confidence"]

        if self.signals:
            self.signals.log_message.emit(
                f"🚨 偵測到違規事件：{event_type}/{event_subtype} (confidence: {confidence:.2f})"
            )
            self.signals.alert_trigger.emit("偵測到違規事件")

        # 啟動上傳執行緒（非阻塞）
        upload_thread = threading.Thread(
            target=self._handle_event_upload,
            args=(event_data,),
            daemon=True
        )
        upload_thread.start()

    def _handle_event_upload(self, event_data):
        """處理事件上傳（在獨立執行緒中執行）"""
        try:
            if self.signals:
                self.signals.log_message.emit("📹 正在儲存影片片段...")

            video_path = self.camera.save_clip()

            if not video_path:
                if self.signals:
                    self.signals.log_message.emit("⚠️ 警告：影片片段儲存失敗")
            else:
                if self.signals:
                    self.signals.log_message.emit(f"✓ 影片片段已儲存：{video_path.name}")

            if self.signals:
                self.signals.log_message.emit("☁️ 正在上傳到雲端...")

            success = self.uploader.upload_event(event_data, video_path)

            if success:
                if self.signals:
                    self.signals.log_message.emit("✓ 事件已成功上傳到 GCP Pub/Sub")
            else:
                if self.signals:
                    self.signals.log_message.emit("✗ 事件上傳失敗")

        except Exception as e:
            error_msg = f"錯誤：處理事件上傳時發生異常 - {e}"
            print(error_msg)
            if self.signals:
                self.signals.log_message.emit(f"✗ {error_msg}")

    def start(self, driver_id: int = 101, vehicle_id: str = "BUS-001"):
        """啟動系統（阻塞至 GUI 關閉）"""
        if self.is_running:
            print("警告：系統已在執行中")
            return

        self.is_running = True

        if self.signals:
            self.signals.log_message.emit(f"🚗 駕駛 ID: {driver_id}, 車輛 ID: {vehicle_id}")
            self.signals.log_message.emit("▶️ 系統已啟動，開始監控...")
            self.signals.alert_trigger.emit("系統運行中")

        self.inference.start(driver_id=driver_id, vehicle_id=vehicle_id)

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

        if self.signals:
            self.signals.log_message.emit("⏹️ 正在關閉系統...")
            self.signals.alert_trigger.emit("系統關閉中")

        if self.inference:
            self.inference.stop()
            print("✓ 推論引擎已停止")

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

    if not config.CREDENTIALS_PATH.exists():
        print(f"\n❌ 錯誤：GCP 憑證檔案不存在")
        print(f"   請確保 {config.CREDENTIALS_PATH} 檔案存在")
        print("\n   提示：請將 GCP Service Account Key 放置於專案根目錄")
        sys.exit(1)

    app = MainApp()

    try:
        app.initialize()

        driver_id = 101
        vehicle_id = "BUS-001"

        if len(sys.argv) > 1:
            driver_id = int(sys.argv[1])
        if len(sys.argv) > 2:
            vehicle_id = sys.argv[2]

        app.start(driver_id=driver_id, vehicle_id=vehicle_id)

    except KeyboardInterrupt:
        print("\n收到中斷訊號")
        app.shutdown()
    except Exception as e:
        print(f"\n❌ 系統錯誤：{e}")
        import traceback
        traceback.print_exc()
        app.shutdown()
        sys.exit(1)


if __name__ == "__main__":
    main()
