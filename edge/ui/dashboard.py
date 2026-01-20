"""
邊緣戰情儀表板 (Dashboard UI)
使用 PyQt5 顯示即時相機畫面和系統日誌
所有 UI 更新都通過信號/槽機制完成，確保線程安全
"""

import sys
import cv2
import numpy as np
from datetime import datetime
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QLabel, QTextEdit, QPushButton)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QImage, QPixmap

class EdgeDashboard(QMainWindow):
    """
    邊緣端儀表板主視窗
    """
    
    def __init__(self, camera_buffer=None, signal_manager=None):
        """
        初始化儀表板
        
        Args:
            camera_buffer: CameraRingBuffer 實例（用於取得即時畫面）
            signal_manager: SignalManager 實例（用於接收線程間通信的信號）
        """
        super().__init__()
        self.camera_buffer = camera_buffer
        self.signal_manager = signal_manager
        
        # 設定視窗標題和大小
        self.setWindowTitle("MyDrivingGod - Edge Dashboard")
        self.setGeometry(100, 100, 1200, 700)
        
        # 初始化 UI
        self._init_ui()
        
        # 連接信號到槽函數（線程安全）
        if self.signal_manager:
            # 連接日誌信號到 add_log 槽函數
            self.signal_manager.log_signal.connect(self.add_log)
            
            # 連接狀態更新信號到 update_status 槽函數
            self.signal_manager.status_signal.connect(self.update_status)
            
            # 連接相機畫面信號（預留，目前使用定時器輪詢）
            # self.signal_manager.frame_signal.connect(self._update_frame_from_signal)
        
        # 設定定時器用於更新相機畫面（在主線程中執行）
        self.timer = QTimer()
        self.timer.timeout.connect(self._update_camera_frame)
        self.timer.start(33)  # 約 30 FPS
        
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
    
    def _update_camera_frame(self):
        """更新相機畫面（由定時器觸發）"""
        if self.camera_buffer:
            frame = self.camera_buffer.get_current_frame()
            
            if frame is not None:
                # 將 OpenCV BGR 格式轉換為 RGB
                rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                
                # 取得畫面尺寸
                h, w, ch = rgb_frame.shape
                bytes_per_line = ch * w
                
                # 轉換為 QImage
                qt_image = QImage(rgb_frame.data, w, h, bytes_per_line, QImage.Format_RGB888)
                
                # 縮放以適應顯示區域（保持比例）
                pixmap = QPixmap.fromImage(qt_image)
                scaled_pixmap = pixmap.scaled(
                    self.camera_display.size(),
                    Qt.KeepAspectRatio,
                    Qt.SmoothTransformation
                )
                
                self.camera_display.setPixmap(scaled_pixmap)
                self.status_label.setText("狀態：相機連接中")
            else:
                self.status_label.setText("狀態：等待畫面...")
    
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
    
    def update_status(self, status: str):
        """
        更新狀態標籤（槽函數）
        
        注意：此函數只會在主線程中被呼叫（通過信號/槽機制）
        確保所有對 QLabel 的操作都是線程安全的
        
        Args:
            status: 狀態文字
        """
        self.status_label.setText(f"狀態：{status}")
    
    def _update_frame_from_signal(self, frame: np.ndarray):
        """
        從信號更新相機畫面（槽函數，預留功能）
        
        注意：如果需要在其他線程直接發送畫面，可以使用此方法
        目前使用定時器在主線程輪詢，此方法預留給未來使用
        
        Args:
            frame: 相機畫面（numpy array）
        """
        if frame is not None:
            # 將 OpenCV BGR 格式轉換為 RGB
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            
            # 取得畫面尺寸
            h, w, ch = rgb_frame.shape
            bytes_per_line = ch * w
            
            # 轉換為 QImage
            qt_image = QImage(rgb_frame.data, w, h, bytes_per_line, QImage.Format_RGB888)
            
            # 縮放以適應顯示區域（保持比例）
            pixmap = QPixmap.fromImage(qt_image)
            scaled_pixmap = pixmap.scaled(
                self.camera_display.size(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation
            )
            
            self.camera_display.setPixmap(scaled_pixmap)
            self.status_label.setText("狀態：相機連接中")
    
    def set_camera_buffer(self, camera_buffer):
        """
        設定相機緩衝區（用於後續設定）
        
        Args:
            camera_buffer: CameraRingBuffer 實例
        """
        self.camera_buffer = camera_buffer

def create_dashboard(camera_buffer=None, signal_manager=None):
    """
    建立並返回儀表板實例
    
    Args:
        camera_buffer: CameraRingBuffer 實例
        signal_manager: SignalManager 實例（用於線程間通信）
    
    Returns:
        EdgeDashboard: 儀表板實例
    """
    dashboard = EdgeDashboard(camera_buffer, signal_manager)
    return dashboard
