"""
邊緣戰情儀表板 (Dashboard UI)
使用 PyQt5 顯示即時相機畫面和系統日誌
所有 UI 更新皆透過信號/槽在主執行緒進行
"""

import cv2
import numpy as np
from datetime import datetime
from PyQt5.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QLabel, QTextEdit, QPushButton)
from PyQt5.QtCore import Qt, pyqtSlot
from PyQt5.QtGui import QImage, QPixmap

class EdgeDashboard(QMainWindow):
    """
    邊緣端儀表板主視窗
    只允許在主執行緒被建立與操作，不可傳遞給其他執行緒
    """
    
    def __init__(self, camera_buffer=None):
        """
        初始化儀表板
        
        Args:
            camera_buffer: CameraRingBuffer 實例（用於取得即時畫面）
        """
        super().__init__()
        self.camera_buffer = camera_buffer
        
        # 設定視窗標題和大小
        self.setWindowTitle("MyDrivingGod - Edge Dashboard")
        self.setGeometry(100, 100, 1200, 700)
        
        # 初始化 UI
        self._init_ui()
        
        # 初始化日誌
        self.add_log("=== MyDrivingGod Edge Dashboard 啟動 ===")
        self.add_log(f"啟動時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    def _init_ui(self):
        """初始化使用者介面"""
        # 中央 Widget
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 主佈局（水平分割）
        main_layout = QHBoxLayout(central_widget)
        
        # === 左側：相機畫面區域 ===
        camera_layout = QVBoxLayout()
        
        camera_label = QLabel("即時相機畫面")
        camera_label.setStyleSheet("font-size: 16px; font-weight: bold; margin-bottom: 10px;")
        camera_layout.addWidget(camera_label)
        
        self.camera_display = QLabel()
        self.camera_display.setMinimumSize(640, 480)
        self.camera_display.setMaximumSize(640, 480)
        self.camera_display.setAlignment(Qt.AlignCenter)
        self.camera_display.setStyleSheet("border: 2px solid #333; background-color: #000;")
        self.camera_display.setText("等待相機啟動...")
        camera_layout.addWidget(self.camera_display)
        
        # 狀態標籤
        self.status_label = QLabel("狀態：未連接")
        self.status_label.setStyleSheet("font-size: 12px; color: #666; margin-top: 10px;")
        camera_layout.addWidget(self.status_label)
        
        main_layout.addLayout(camera_layout)
        
        # === 右側：日誌區域 ===
        log_layout = QVBoxLayout()
        
        log_label = QLabel("系統日誌")
        log_label.setStyleSheet("font-size: 16px; font-weight: bold; margin-bottom: 10px;")
        log_layout.addWidget(log_label)
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet("""
            background-color: #1e1e1e;
            color: #d4d4d4;
            font-family: 'Courier New', monospace;
            font-size: 11px;
            padding: 10px;
        """)
        log_layout.addWidget(self.log_text)
        
        # 清除日誌按鈕
        clear_button = QPushButton("清除日誌")
        clear_button.clicked.connect(self.log_text.clear)
        log_layout.addWidget(clear_button)
        
        main_layout.addLayout(log_layout)
        
        # 設定佈局比例（左側 50%，右側 50%）
        main_layout.setStretch(0, 1)
        main_layout.setStretch(1, 1)
    
    def add_log(self, message: str):
        """
        新增日誌訊息（槽函數）
        
        注意：此函數只會在主線程中被呼叫（通過信號/槽機制）
        確保所有對 QTextEdit 的操作都是線程安全的
        
        Args:
            message: 日誌訊息
        """
        timestamp = datetime.now().strftime("%H:%M:%S")
        log_entry = f"[{timestamp}] {message}"
        self.log_text.append(log_entry)
        
        # 自動滾動到底部
        scrollbar = self.log_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
    
    @pyqtSlot(str)
    def update_status(self, text: str):
        """
        更新狀態標籤（槽函數）
        僅由主執行緒的信號觸發
        """
        self.status_label.setText(f"狀態：{text}")

    @pyqtSlot(object)
    def update_frame(self, image):
        """
        更新相機畫面（槽函數）
        
        Args:
            image: 影像資料（預期為 numpy.ndarray，BGR 格式）
        """
        if image is None:
            self.status_label.setText("狀態：等待畫面...")
            return

        if not isinstance(image, np.ndarray):
            self.add_log("⚠️ 收到未知格式的畫面資料，略過顯示")
            return

        rgb_frame = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb_frame.shape
        bytes_per_line = ch * w

        qt_image = QImage(rgb_frame.data, w, h, bytes_per_line, QImage.Format_RGB888)
        pixmap = QPixmap.fromImage(qt_image)
        scaled_pixmap = pixmap.scaled(
            self.camera_display.size(),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation
        )

        self.camera_display.setPixmap(scaled_pixmap)
        self.status_label.setText("狀態：相機連接中")


def create_dashboard(camera_buffer=None):
    """
    建立並返回儀表板實例（僅主執行緒呼叫）
    """
    dashboard = EdgeDashboard(camera_buffer)
    return dashboard
