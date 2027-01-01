"""Shared constants."""
DOMAIN = "valetudo_local"
SCAN_SECONDS = 15
CAP_BASE = "/robot/capabilities/"
BASIC = "BasicControlCapability"
LOCATE = "LocateCapability"
FAN = "FanSpeedControlCapability"
WATER = "WaterUsageControlCapability"
MODE = "OperationModeControlCapability"
SEGMENTS = "MapSegmentationCapability"
CONSUMABLES = "ConsumableMonitoringCapability"
PRESETS = {FAN: "fan_speed", WATER: "water_grade", MODE: "operation_mode"}
