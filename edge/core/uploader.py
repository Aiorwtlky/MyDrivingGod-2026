"""
雲端傳輸模組
封裝 Google Pub/Sub 和 Cloud Storage 客戶端
提供事件上傳功能：先上傳影片到 GCS，再發送事件到 Pub/Sub
"""

import json
import os
from pathlib import Path
from typing import Optional, Dict
from datetime import datetime

from google.cloud import pubsub_v1
from google.cloud import storage
from google.oauth2 import service_account
import sys
from pathlib import Path

# 添加 edge 目錄到路徑以導入 config
sys.path.insert(0, str(Path(__file__).parent.parent))
import config

class CloudUploader:
    """
    雲端上傳類別
    負責將影片上傳到 GCS 並將事件發送到 Pub/Sub
    """
    
    def __init__(self):
        """初始化上傳模組"""
        # 載入 GCP 憑證
        credentials = None
        if config.CREDENTIALS_PATH.exists():
            credentials = service_account.Credentials.from_service_account_file(
                str(config.CREDENTIALS_PATH)
            )
        else:
            print(f"錯誤：GCP 憑證檔案不存在：{config.CREDENTIALS_PATH}")
            raise FileNotFoundError(f"GCP 憑證檔案不存在：{config.CREDENTIALS_PATH}")
        
        # 初始化 Pub/Sub Publisher
        self.publisher = pubsub_v1.PublisherClient(credentials=credentials)
        self.topic_path = self.publisher.topic_path(
            config.GCP_PROJECT_ID,
            config.GCP_TOPIC_NAME
        )
        
        # 初始化 Cloud Storage Client
        self.storage_client = storage.Client(
            credentials=credentials,
            project=config.GCP_PROJECT_ID
        )
        self.bucket = self.storage_client.bucket(config.GCP_BUCKET_NAME)
        
        print(f"雲端上傳模組已初始化")
        print(f"  - Project: {config.GCP_PROJECT_ID}")
        print(f"  - Topic: {config.GCP_TOPIC_NAME}")
        print(f"  - Bucket: {config.GCP_BUCKET_NAME}")
    
    def upload_video_to_gcs(self, local_video_path: Path) -> Optional[str]:
        """
        上傳影片到 Cloud Storage
        
        Args:
            local_video_path: 本地影片檔案路徑
        
        Returns:
            str: GCS 公開 URL（gs:// 格式），如果失敗則返回 None
        """
        if not local_video_path.exists():
            print(f"錯誤：影片檔案不存在：{local_video_path}")
            return None
        
        try:
            # 產生 GCS 物件名稱（使用時間戳記）
            timestamp_str = datetime.now().strftime("%Y%m%d/%H%M%S")
            blob_name = f"videos/{timestamp_str}/{local_video_path.name}"
            
            # 上傳檔案
            blob = self.bucket.blob(blob_name)
            blob.upload_from_filename(str(local_video_path))
            
            # 產生 GCS URL（gs:// 格式）
            gcs_url = f"gs://{config.GCP_BUCKET_NAME}/{blob_name}"
            
            print(f"影片已上傳到 GCS：{gcs_url}")
            return gcs_url
        
        except Exception as e:
            print(f"錯誤：上傳影片到 GCS 失敗 - {e}")
            return None
    
    def publish_event(self, event_data: Dict) -> bool:
        """
        發送事件到 Pub/Sub
        
        Args:
            event_data: 事件資料（字典格式）
        
        Returns:
            bool: 是否成功發送
        """
        try:
            # 將事件資料轉換為 JSON 字串
            message_json = json.dumps(event_data, ensure_ascii=False)
            message_bytes = message_json.encode('utf-8')
            
            # 發送到 Pub/Sub
            future = self.publisher.publish(self.topic_path, message_bytes)
            message_id = future.result()  # 等待發送完成
            
            print(f"事件已發送到 Pub/Sub (Message ID: {message_id})")
            return True
        
        except Exception as e:
            print(f"錯誤：發送事件到 Pub/Sub 失敗 - {e}")
            return False
    
    def upload_event(self, event_data: Dict, video_path: Optional[Path] = None) -> bool:
        """
        上傳事件（主要方法）
        1. 如果有影片，先上傳到 GCS
        2. 更新 event_data 中的 video_url
        3. 發送完整的事件資料到 Pub/Sub
        
        Args:
            event_data: 事件資料（字典格式）
            video_path: 影片檔案路徑（可選）
        
        Returns:
            bool: 是否成功上傳
        """
        # 如果有影片，先上傳到 GCS
        if video_path and video_path.exists():
            gcs_url = self.upload_video_to_gcs(video_path)
            
            if gcs_url:
                # 更新事件資料中的 video_url
                event_data["event"]["snapshot_gcs_url"] = gcs_url
            else:
                print("警告：影片上傳失敗，但繼續發送事件資料")
        
        # 發送事件到 Pub/Sub
        success = self.publish_event(event_data)
        
        if success:
            # 上傳成功後，可以選擇刪除本地暫存檔案（節省空間）
            if video_path and video_path.exists():
                try:
                    video_path.unlink()
                    print(f"本地暫存檔案已刪除：{video_path}")
                except Exception as e:
                    print(f"警告：無法刪除本地暫存檔案 - {e}")
        
        return success
