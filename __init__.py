# -*- coding: utf-8 -*-
import globalPluginHandler
import ui
from scriptHandler import script, getLastScriptRepeatCount
import ctypes
import subprocess
import re
import addonHandler

# เปิดการแปล (สำหรับ _() ใน description)
addonHandler.initTranslation()

# ===== Battery helpers =====
class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]

def _getSystemPowerStatus():
    status = SYSTEM_POWER_STATUS()
    result = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
    if result == 0:
        return None
    return status

def getBatteryAnnouncement():
    status = _getSystemPowerStatus()
    if status is None:
        return "ไม่สามารถอ่านสถานะแบตเตอรี่ได้"
    # BatteryFlag bit 7 (128) indicates no system battery
    if status.BatteryFlag & 128:
        return "อุปกรณ์นี้ไม่มีแบตเตอรี่"
    # BatteryLifePercent: 255 means unknown
    percent = status.BatteryLifePercent
    if percent == 255:
        return "ไม่ทราบเปอร์เซ็นต์แบตเตอรี่"
    # ACLineStatus: 0=offline (on battery), 1=online (plugged), 255=unknown
    if status.ACLineStatus == 1:
        return f"กำลังชาร์จ ระดับแบตเตอรี่ {percent} เปอร์เซ็นต์"
    elif status.ACLineStatus == 0:
        return f"พลังงานแบตเตอรี่{percent} เปอร์เซ็นต์"
    else:
        return f"สถานะแบตเตอรี่ {percent} เปอร์เซ็นต์"

# ===== Network helpers =====
def _run(cmd):
    try:
        completed = subprocess.run(cmd, capture_output=True, text=True, shell=True)
        return completed.stdout or completed.stderr
    except Exception:
        return ""

def _parseWlanInterfaces(output):
    # Return list of dicts per interface from 'netsh wlan show interfaces'
    interfaces = []
    blocks = re.split(r"\n\s*\n", output, flags=re.IGNORECASE)
    for b in blocks:
        if "State" in b and "SSID" in b:
            state = re.search(r"State\s*:\s*(.+)", b)
            ssid = re.search(r"SSID\s*:\s*(.+)", b)
            signal = re.search(r"Signal\s*:\s*(\d+)%", b)
            name = re.search(r"Name\s*:\s*(.+)", b)
            interfaces.append({
                "name": name.group(1).strip() if name else "",
                "state": state.group(1).strip() if state else "",
                "ssid": ssid.group(1).strip() if ssid else "",
                "signal": int(signal.group(1)) if signal else None,
            })
    return interfaces

def getNetworkAnnouncement():
    # Try WLAN first
    out = _run("netsh wlan show interfaces")
    if "There is no wireless interface" in out or out.strip() == "":
        # Fall back to general interface state
        eth = _run("netsh interface show interface")
        # Look for connected ethernet
        # Admin State    State          Type             Interface Name
        # Enabled        Connected      Dedicated        Ethernet
        for line in eth.splitlines():
            if re.search(r"\bConnected\b", line) and re.search(r"Dedicated|Ethernet|Wired", line, re.I):
                return "เชื่อมต่ออินเทอร์เน็ตผ่านสายแลน"
        # Not connected
        return "ไม่ได้เชื่อมต่ออินเทอร์เน็ต"
    # Parse WLAN
    interfaces = _parseWlanInterfaces(out)
    for iface in interfaces:
        if iface.get("state","").lower().startswith("connected"):
            ssid = iface.get("ssid","ไม่ทราบเครือข่าย")
            sig = iface.get("signal")
            if sig is not None:
                return f"กำลังเชื่อมต่อไวไฟกับ{ssid} ความแรงสัญญาณ {sig} เปอร์เซ็นต์"
            else:
                return f"เชื่อมต่อไวไฟ ชื่อเครือข่าย {ssid}"
    # If no connected interfaces
    return "ไม่ได้เชื่อมต่ออินเทอร์เน็ต"

# ===== Helper: เรียกใช้สคริปต์ NVDA เดิมของ NVDA+Tab (รายงานโฟกัส) =====
def _callNVDAReportCurrentFocus():
    """
    เรียกใช้สคริปต์รายงานโฟกัสของ NVDA เดิม
    ถ้าเรียกไม่สำเร็จ จะเงียบ ๆ (เพื่อไม่รบกวนการทำงานหลัก)
    """
    try:
        import globalCommands
        # สร้างอินสแตนซ์ชั่วคราวเพื่อเรียกเมธอดสคริปต์ของ NVDA
        gc = globalCommands.GlobalCommands()
        gc.script_reportCurrentFocus(None)
    except Exception:
        # ถ้าล้มเหลว ไม่พูดอะไร เพื่อไม่ซ้ำซ้อนกับ NVDA
        pass

class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self):
        super(GlobalPlugin, self).__init__()

    @script(
        description=_("กด NVDA+Tab ครั้งแรก: ทำงานตามค่าเริ่มต้นของ NVDA | ครั้งที่ 2: แจ้งแบตเตอรี่ | ครั้งที่ 3: แจ้งสถานะอินเทอร์เน็ต"),
        gestures=["kb:NVDA+tab"],
    )
    def script_powerNetInfo(self, gesture):
        count = getLastScriptRepeatCount()
        try:
            if count == 0:
                # ครั้งแรก ให้ทำงานเหมือน NVDA เดิม
                _callNVDAReportCurrentFocus()
                return
            elif count == 1:
                # ครั้งที่ 2 → แบตเตอรี่
                msg = getBatteryAnnouncement()
            elif count >= 2:
                # ครั้งที่ 3 ขึ้นไป → สถานะเน็ต
                msg = getNetworkAnnouncement()
            else:
                msg = ""
        except Exception:
            msg = "เกิดข้อผิดพลาดในการอ่านข้อมูล"
        if msg:
            ui.message(msg)

    __gestures = {
        "kb:NVDA+tab": "powerNetInfo",
    }
