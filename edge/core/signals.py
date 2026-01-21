"""
定義系統層級的 Qt Signals，用於跨執行緒的事件傳遞
確保所有 UI 更新都透過主執行緒的槽函式執行
"""

from PyQt5.QtCore import QObject, pyqtSignal


class SystemSignals(QObject):
    """
    系統信號容器
    僅在主執行緒建立，並傳遞給背景執行緒以發射事件
    """

    # 一般文字日誌
    log_message = pyqtSignal(str)

    # 影像幀更新（object 以容納 numpy.ndarray）
    frame_update = pyqtSignal(object)

    # 警示或狀態文字
    alert_trigger = pyqtSignal(str)

    def __init__(self):
        super().__init__()
