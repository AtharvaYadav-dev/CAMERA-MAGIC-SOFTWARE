"""Exact constants and enumerations reverse-engineered from InfraView 2.0 & AOCameraSDK."""

from enum import IntEnum


class CamType(IntEnum):
    THERMCAM384 = 0
    THERMCAMPRO = 1
    THERMCAM80 = 2
    THERMCAM160 = 3
    THERMCAM640 = 4
    TE700 = 5
    THERMCAM160_ALT = 6
    INVALID_CAM = 7
    THERMCAM640_ALT = 8
    VISUAL_CAM = 99


CAM_MODEL_RESOLUTIONS = {
    0: ("THERMCAM 384", 384, 288),
    1: ("THERMCAM PRO", 384, 288),
    2: ("THERMCAM 80", 80, 64),
    3: ("THERMCAM 160", 160, 120),
    4: ("THERMCAM 640", 640, 480),
    5: ("TE 700", 640, 480),
    6: ("THERMCAM 160", 160, 120),
    8: ("THERMCAM 640", 640, 480),
}


class RoiType(IntEnum):
    NO_ROI = 0
    POINT_ROI = 1
    LINE_ROI = 2
    ELP_ROI = 3
    RECT_ROI = 4
    POLY_ROI = 5


ROI_TYPE_PREFIX = {
    RoiType.POINT_ROI: "Pt",
    RoiType.LINE_ROI: "Lin",
    RoiType.ELP_ROI: "Elp",
    RoiType.RECT_ROI: "Rec",
    RoiType.POLY_ROI: "Pol",
}

ROI_TYPE_LABEL = {
    RoiType.POINT_ROI: "Point",
    RoiType.LINE_ROI: "Line",
    RoiType.ELP_ROI: "Ellipse",
    RoiType.RECT_ROI: "Rectangle",
    RoiType.POLY_ROI: "Polygon",
}


class ThermalPalette(IntEnum):
    IRON = 0
    SEMI_ICON = 1
    MULTI_COLOR = 2
    SPECTRUM = 3
    THERMO = 4
    GREY = 5
    HOT_METAL = 6
    LIGHT = 7
    MIDGREY = 8
    GREYRED = 9
    GLOWBOW = 10


PALETTE_LIST = [
    (0, "Iron", "Iron.JPG"),
    (1, "Semi-Icon", "Semi-Icon.jpg"),
    (2, "Multi-Color", "Multi-Color.jpg"),
    (3, "Spectrum", "Spectrum.jpg"),
    (4, "Thermo", "Thermo.jpg"),
    (5, "Grey", "Grey.jpg"),
    (6, "Hot-Metal", "Hot-Metal.jpg"),
    (7, "Light", "Light.jpg"),
    (8, "Midgrey", "Midgrey.JPG"),
    (9, "Greyred", "Greyred.JPG"),
    (10, "Glowbow", "Glowbow.JPG"),
]


class TempUnit(IntEnum):
    FAHRENHEIT = 0
    CELSIUS = 1
    KELVIN = 2


TEMP_UNIT_SYMBOL = {
    TempUnit.FAHRENHEIT: "°F",
    TempUnit.CELSIUS: "°C",
    TempUnit.KELVIN: "K",
}

TEMP_UNIT_NAMES = {
    TempUnit.FAHRENHEIT: "Fahrenheit (°F)",
    TempUnit.CELSIUS: "Celsius (°C)",
    TempUnit.KELVIN: "Kelvin (K)",
}


class CameraParams(IntEnum):
    IMAGE_WIDTH = 0
    IMAGE_HEIGHT = 1
    FRAME_MAX_TEMP_INDEX = 2
    FRAME_MIN_TEMP_INDEX = 3
    MODE_MAX_TEMP = 4
    MODE_MIN_TEMP = 5


DEFAULT_TEMP_RANGES = [
    (0, "-20°C to 120°C", -20.0, 120.0),
    (1, "0°C to 250°C", 0.0, 250.0),
    (2, "0°C to 500°C", 0.0, 500.0),
    (3, "100°C to 1000°C", 100.0, 1000.0),
    (4, "100°C to 1500°C", 100.0, 1500.0),
    (5, "400°C to 1700°C", 400.0, 1700.0),
]

EMISSIVITY_PRESETS = [
    ("Custom", 1.00),
    ("Blackbody Reference (1.00)", 1.00),
    ("Human Skin (0.98)", 0.98),
    ("Water / Glass / Matte Paint (0.95)", 0.95),
    ("PCB Solder Mask / Epoxy (0.92)", 0.92),
    ("Oxidized Steel / Iron (0.85)", 0.85),
    ("Oxidized Copper (0.78)", 0.78),
    ("Stainless Steel 304 (0.45)", 0.45),
    ("Brushed Aluminum (0.20)", 0.20),
    ("Polished Aluminum / Mirror (0.09)", 0.09),
]


def c_to_unit(temp_c: float, unit: int) -> float:
    """Convert temperature in Celsius to target unit (0=F, 1=C, 2=K)."""
    if unit == TempUnit.FAHRENHEIT:
        return temp_c * 9.0 / 5.0 + 32.0
    if unit == TempUnit.KELVIN:
        return temp_c + 273.15
    return temp_c


def unit_to_c(temp_val: float, unit: int) -> float:
    """Convert temperature in target unit (0=F, 1=C, 2=K) back to Celsius."""
    if unit == TempUnit.FAHRENHEIT:
        return (temp_val - 32.0) * 5.0 / 9.0
    if unit == TempUnit.KELVIN:
        return temp_val - 273.15
    return temp_val
