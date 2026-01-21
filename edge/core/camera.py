"""
視覺記憶模組 (The Visual Cortex)
使用 OpenCV 擷取 Webcam，實作環形緩衝 (Ring Buffer)
當觸發事件時，將過去 10 秒 + 未來 5 秒的畫面合併儲存為 MP4 檔案
"""

import cv2
import time
import threading
from queue import Queue
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Tuple
import sys

# 添加 edge 目錄到路徑以導入 config
sys.path.insert(0, str(Path(__file__).parent.parent))
import config
from core.signals import SystemSignals

class CameraRingBuffer:
    """
    環形緩衝區類別
    維護最近 N 秒的畫面幀，使用 Queue 實作
    """
    
    def __init__(self, duration_seconds: int = config.RING_BUFFER_DURATION, fps: int = config.CAMERA_FPS, signals: Optional[SystemSignals] = None):
        """
        初始化環形緩衝區
        
        Args:
            duration_seconds: 緩衝區保留的秒數（預設 10 秒）
            fps: 相機幀率（預設 30 FPS）
        """
        self.duration_seconds = duration_seconds
        self.fps = fps
        self.max_frames = duration_seconds * fps
        
        # 使用 Queue 作為緩衝區（線程安全）
        self.buffer = Queue(maxsize=self.max_frames)
        self.lock = threading.Lock()
        
        # 相機相關
        self.cap: Optional[cv2.VideoCapture] = None
        self.is_recording = False
        self.capture_thread: Optional[threading.Thread] = None

        # 當前的 frame（供即時顯示使用）
        self.current_frame = None
        self.frame_lock = threading.Lock()

        # 信號（僅引用，不在此建立）
        self.signals = signals
        self._last_emit_ts = 0.0
        # 影像更新的最小發射間隔（避免 30 FPS 過度塞車）
        self.frame_emit_interval = max(1.0 / max(self.fps, 1), 0.03)
    
    def start(self, camera_index: int = config.CAMERA_INDEX) -> bool:
        """
        啟動相機並開始錄製到緩衝區
        
        Args:
            camera_index: 相機索引（Mac 上通常是 0 或 1）
        
        Returns:
            bool: 是否成功啟動
        """
        self.cap = cv2.VideoCapture(camera_index)
        
        if not self.cap.isOpened():
            print(f"錯誤：無法開啟相機 {camera_index}")
            return False
        
        # 設定相機參數
        self.cap.set(cv2.CAP_PROP_FPS, self.fps)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        
        self.is_recording = True
        
        # 啟動錄製執行緒
        self.capture_thread = threading.Thread(target=self._capture_loop, daemon=True)
        self.capture_thread.start()
        
        print(f"相機啟動成功，開始錄製到緩衝區（保留 {self.duration_seconds} 秒）")
        return True
    
    def _capture_loop(self):
        """內部方法：持續從相機擷取畫面並存入緩衝區"""
        while self.is_recording and self.cap is not None:
            ret, frame = self.cap.read()
            
            if not ret:
                print("警告：無法讀取相機畫面")
                time.sleep(0.1)
                continue
            
            # 更新當前畫面（供即時顯示）
            with self.frame_lock:
                self.current_frame = frame.copy()

            # 將畫面透過信號送往主執行緒（若有）
            if self.signals:
                now = time.time()
                if now - self._last_emit_ts >= self.frame_emit_interval:
                    self._last_emit_ts = now
                    # 以 copy 確保背景執行緒與主執行緒間的資料安全
                    self.signals.frame_update.emit(frame.copy())
            
            # 存入緩衝區
            timestamp = time.time()
            with self.lock:
                # 如果緩衝區滿了，自動移除最舊的幀
                if self.buffer.full():
                    try:
                        self.buffer.get_nowait()
                    except:
                        pass
                
                # 存入新幀（包含時間戳）
                self.buffer.put((timestamp, frame.copy()))
            
            # 控制幀率
            time.sleep(1.0 / self.fps)
    
    def get_current_frame(self):
        """
        取得當前畫面（供 GUI 顯示用）
        
        Returns:
            numpy.ndarray: 當前畫面，如果沒有則返回 None
        """
        with self.frame_lock:
            return self.current_frame.copy() if self.current_frame is not None else None
    
    def save_clip(self, duration_after: int = config.CLIP_EXTENSION_DURATION) -> Optional[Path]:
        """
        儲存影片片段：過去 10 秒 + 未來 N 秒
        
        Args:
            duration_after: 觸發後繼續錄製的秒數（預設 5 秒）
        
        Returns:
            Path: 儲存的影片檔案路徑，如果失敗則返回 None
        """
        if not self.cap or not self.is_recording:
            print("錯誤：相機未啟動，無法儲存片段")
            return None
        
        # 從緩衝區取得所有幀
        frames_before = []
        with self.lock:
            while not self.buffer.empty():
                timestamp, frame = self.buffer.get()
                frames_before.append((timestamp, frame))
        
        # 排序（按時間戳）
        frames_before.sort(key=lambda x: x[0])
        
        if not frames_before:
            print("警告：緩衝區為空，無法儲存片段")
            return None
        
        # 繼續錄製未來 N 秒
        frames_after = []
        end_time = time.time() + duration_after
        
        while time.time() < end_time:
            ret, frame = self.cap.read()
            if ret:
                frames_after.append((time.time(), frame.copy()))
            time.sleep(1.0 / self.fps)
        
        # 合併所有幀
        all_frames = frames_before + frames_after
        
        if not all_frames:
            print("警告：沒有可儲存的畫面")
            return None
        
        # 產生檔案名稱
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        output_path = config.TEMP_DIR / f"clip_{timestamp_str}.mp4"
        
        # 取得畫面尺寸
        height, width = all_frames[0][1].shape[:2]
        
        # 使用 OpenCV VideoWriter 儲存影片
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(str(output_path), fourcc, self.fps, (width, height))
        
        try:
            for _, frame in all_frames:
                out.write(frame)
            out.release()
            
            print(f"影片片段已儲存：{output_path} ({len(all_frames)} 幀)")
            return output_path
        except Exception as e:
            print(f"錯誤：儲存影片片段失敗 - {e}")
            if out:
                out.release()
            return None
    
    def stop(self):
        """停止相機錄製"""
        self.is_recording = False
        
        if self.capture_thread:
            self.capture_thread.join(timeout=2.0)
        
        if self.cap:
            self.cap.release()
            self.cap = None
        
        # 清空緩衝區
        with self.lock:
            while not self.buffer.empty():
                try:
                    self.buffer.get_nowait()
                except:
                    break
        
        print("相機已停止")
