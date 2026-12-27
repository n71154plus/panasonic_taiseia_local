"""APK / EMS CommandList catalog (primary feature definition for entities)."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

from homeassistant.components.climate import HVACMode

from .const import (
    TYPE_AC,
    TYPE_AIR_CLEANER,
    TYPE_DEHUMIDIFIER,
    TYPE_DRYING_MACHINE,
    TYPE_FULL_HEAT_EXCHANGER,
    TYPE_LAMP,
    TYPE_LIVING_SPACE_CONTROLLER,
    TYPE_REFRIGERATOR,
    TYPE_WASHING_MACHINE,
    TYPE_WEIGHT_PLATE,
)

_LOGGER = logging.getLogger(__package__)

EntityKind = Literal["switch", "select", "number", "sensor", "binary_sensor", "owned"]

# Claimed by climate / humidifier / fan platforms (not duplicated as generic entities).
_OWNED_BY_CLIMATE = {0x00, 0x01, 0x02, 0x03, 0x0F}
_OWNED_BY_HUMIDIFIER = {0x00, 0x01, 0x04}
_OWNED_BY_FAN = {0x00, 0x01}

# TaiSEIA-only sensors often missing from CommandList (still useful locally).
_EXTRA_AC_SENSORS = (
    (0x14, "室內濕度", "humidity"),
    (0x15, "系統點檢", None),
    (0x21, "室外溫度", "temperature"),
    (0x22, "室內機耗電", None),  # undocumented constant on many models, not kWh
    (0x23, "室外機耗電", None),
    (0x24, "室外機電流", "current"),  # compressor current in A (verified vs 0x27)
    (0x27, "即時功率", "power"),
    (0x29, "顯示錯誤", None),
    # Module publishes a fresh µg/m³ sample about every 5 minutes when 0x38 is on.
    (0x37, "PM2.5（約每5分鐘）", "pm25"),
)
# (service, label, device_class_hint) — "problem" only for real fault/warning flags.
_EXTRA_AC_BINARY = (
    (0x12, "濾網清洗通知", "problem"),
)

# Prefer these kinds when building from device 0x07 (overrides span heuristics).
# Values: switch | binary_sensor | sensor
_AC_SERVICE_KIND: dict[int, str] = {
    0x0E: "switch",  # 上下自動風向
    0x10: "switch",  # 左右自動風向
    0x12: "binary_sensor",  # 濾網
    0x15: "sensor",  # 系統點檢
    0x16: "switch",  # 空氣偵測
    0x17: "switch",  # 乾燥防霉（多數機種）
    0x56: "switch",  # 乾燥防霉（UX/VX CommandList）；AC only — DH 0x56 is PM1.0
    0x22: "sensor",
    0x23: "sensor",
    0x24: "sensor",
    0x25: "sensor",
    0x26: "sensor",
    0x27: "sensor",  # 即時功率: RO with span 0 (255–255) would otherwise hit the binary heuristic
    0x28: "sensor",
    0x29: "sensor",
    0x2A: "sensor",
    0x2B: "sensor",
    0x2C: "sensor",
    0x2D: "sensor",
    0x2E: "sensor",
    0x2F: "sensor",
    0x30: "sensor",
    0x33: "sensor",
    0x38: "switch",  # PM2.5 關機廣播（=1 時關機仍約每 5 分鐘廣播 0x37）
}
# MHW/F-YV air-quality services: absent from the module's advertised service
# list (12 entries) yet readable over LAN — verified on F-YV32MH via
# read_service (0x53=PM2.5, 0x56=PM1.0, 0x52=PM Level, 0x51=odor).
_EXTRA_DH_SENSORS = (
    (0x53, "PM2.5", "pm25"),
    (0x56, "PM1.0", "pm10"),
    (0x52, "PM Level", None),
)

_EXTRA_RF_SENSORS = (
    (0x03, "冷凍溫度", "temperature"),
    (0x05, "冷藏溫度", "temperature"),
    (0x58, "微凍結溫度", "temperature"),
)

_DEFAULT_MODEL_TYPE = {
    TYPE_AC: "PXGD",
    TYPE_DEHUMIDIFIER: "JHW",
    TYPE_REFRIGERATOR: "F657",
    TYPE_AIR_CLEANER: "LHW",
    # NA-V150/170/190MDH share the HDH CommandList; MDH is the cloud ModelType.
    TYPE_WASHING_MACHINE: "MDH",
    TYPE_DRYING_MACHINE: "CN-HP",
    TYPE_FULL_HEAT_EXCHANGER: "FYZY",
    TYPE_LAMP: "WTY",
    TYPE_WEIGHT_PLATE: "PZE1",
    TYPE_LIVING_SPACE_CONTROLLER: "CSC",
}

# App UI ModelTypes with no standalone CommandList JSON → reuse a close catalog.
# SP / RPH appear in washer_tw activities; official list ships MDH/HDH/….
_MODEL_TYPE_ALIASES = {
    "SP": "MDH",
    "RPH": "MDH",
}

_HVAC_NAME_MAP = {
    "冷氣": HVACMode.COOL,
    "制冷": HVACMode.COOL,
    "除濕": HVACMode.DRY,
    "清淨": HVACMode.FAN_ONLY,
    "送風": HVACMode.FAN_ONLY,
    "自動": HVACMode.AUTO,
    "暖氣": HVACMode.HEAT,
    "制熱": HVACMode.HEAT,
}
# Manufacturer modes that are climate presets, not HVACMode (issue #19).
_PRESET_NAME_CODES = {
    "舒適冷房": 5,
}

_ICON_RULES = (
    ("nanoe", "mdi:atom"),
    ("econavi", "mdi:leaf"),
    ("急速", "mdi:clock-fast"),
    ("睡眠", "mdi:sleep"),
    ("舒眠", "mdi:sleep"),
    ("點檢", "mdi:stethoscope"),
    ("耗電", "mdi:lightning-bolt"),
    ("電流", "mdi:current-ac"),
    ("電壓", "mdi:flash"),
    ("錯誤", "mdi:alert"),
    ("偵測", "mdi:air-purifier"),
    ("旗標", "mdi:flag-outline"),
    ("濾網", "mdi:air-filter"),
    ("防霉", "mdi:weather-windy"),
    ("自體淨", "mdi:broom"),
    ("提示音", "mdi:volume-high"),
    ("燈光", "mdi:lightbulb-on-outline"),
    ("動向", "mdi:motion-sensor"),
    ("風向", "mdi:arrow-up-down"),
    ("風量", "mdi:fan"),
    ("時間", "mdi:timer-outline"),
    ("定時", "mdi:timer-outline"),
    ("濕度", "mdi:water-percent"),
    ("pm", "mdi:dots-hexagon"),
    ("異味", "mdi:air-filter"),
    ("滿水", "mdi:cup-water"),
    ("ai", "mdi:brain"),
    ("製冰", "mdi:ice-cream"),
    ("除霜", "mdi:car-defrost-rear"),
    ("電源", "mdi:power"),
)


@dataclass(frozen=True)
class CommandDef:
    service: int
    name: str
    parameter_type: str
    parameters: list
    unit: str = ""

    @property
    def status_key(self) -> str:
        return f"0x{self.service:02X}"


@dataclass
class ClassifiedCommand:
    command: CommandDef
    kind: EntityKind
    inverted: bool = False
    option_map: dict[int, str] = field(default_factory=dict)
    range_min: int | None = None
    range_max: int | None = None
    icon: str = "mdi:tune"
    device_class_hint: str | None = None  # temperature | power | pm25 | humidity | problem


@dataclass
class DeviceProfile:
    model_type: str
    device_type: int
    device_name: str
    protocol: str
    commands: list[CommandDef]
    classified: list[ClassifiedCommand]

    @property
    def service_ids(self) -> list[int]:
        return [c.service for c in self.commands]


_CATALOG: dict[str, dict[str, Any]] | None = None


def _catalog_path() -> Path:
    return Path(__file__).parent / "commands" / "command_list.json"


def load_catalog() -> dict[str, dict[str, Any]]:
    """Load ModelType → metadata + command list (cached)."""
    global _CATALOG
    if _CATALOG is not None:
        return _CATALOG
    path = _catalog_path()
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = raw.get("CommandList", raw)
    catalog: dict[str, dict[str, Any]] = {}
    for entry in entries:
        mt = entry.get("ModelType")
        if not mt:
            continue
        block = (entry.get("JSON") or [{}])[0]
        cmds: list[CommandDef] = []
        for item in block.get("list") or []:
            try:
                sid = int(str(item.get("CommandType", "0")), 16)
            except ValueError:
                continue
            cmds.append(
                CommandDef(
                    service=sid,
                    name=str(item.get("CommandName") or f"0x{sid:02X}"),
                    parameter_type=str(item.get("ParameterType") or ""),
                    parameters=list(item.get("Parameters") or []),
                    unit=str(item.get("ParameterUnit") or ""),
                )
            )
        catalog[mt] = {
            "ModelType": mt,
            "DeviceType": int(block.get("DeviceType") or 0),
            "DeviceName": str(block.get("DeviceName") or ""),
            "ProtocalType": str(block.get("ProtocalType") or ""),
            "commands": cmds,
        }
    for alias, target in _MODEL_TYPE_ALIASES.items():
        if alias in catalog or target not in catalog:
            continue
        base = catalog[target]
        catalog[alias] = {
            **base,
            "ModelType": alias,
            "commands": list(base["commands"]),
            "alias_of": target,
        }
    _CATALOG = catalog
    _LOGGER.debug("Loaded CommandList: %s ModelTypes", len(catalog))
    return catalog


async def async_load_catalog(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """Load CommandList off the event loop. Later calls reuse the cache."""
    if _CATALOG is not None:
        return _CATALOG
    return await hass.async_add_executor_job(load_catalog)


def list_model_types(device_type: int | None = None) -> list[str]:
    cat = load_catalog()
    if device_type is None:
        return sorted(cat)
    return sorted(mt for mt, info in cat.items() if info["DeviceType"] == device_type)


def default_model_type(sa_type_id: int) -> str | None:
    return _DEFAULT_MODEL_TYPE.get(sa_type_id)


def parse_enum_params(parameters: list) -> dict[int, str]:
    out: dict[int, str] = {}
    for row in parameters:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        label, value = row[0], row[1]
        try:
            out[int(value)] = str(label)
        except (TypeError, ValueError):
            continue
    return out


def parse_range_params(parameters: list) -> tuple[int | None, int | None]:
    lo = hi = None
    for row in parameters:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        key, value = str(row[0]), row[1]
        try:
            ivalue = int(value)
        except (TypeError, ValueError):
            continue
        if key.lower() == "min":
            lo = ivalue
        elif key.lower() == "max":
            hi = ivalue
    return lo, hi


def parse_range_a_params(parameters: list) -> dict[int, str]:
    """Auto + Min..Max → option map (APK rangeA)."""
    auto_label, auto_val = "自動", 0
    lo = hi = None
    for row in parameters:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        key, value = str(row[0]), row[1]
        try:
            ivalue = int(value)
        except (TypeError, ValueError):
            continue
        kl = key.lower()
        if kl == "auto":
            auto_label, auto_val = key if key != "Auto" else "自動", ivalue
        elif kl == "min":
            lo = ivalue
        elif kl == "max":
            hi = ivalue
    out = {auto_val: auto_label}
    if lo is not None and hi is not None and lo <= hi:
        for i in range(lo, hi + 1):
            out.setdefault(i, str(i))
    return out


def _icon_for(name: str) -> str:
    low = name.lower()
    for needle, icon in _ICON_RULES:
        if needle.lower() in low or needle in name:
            return icon
    return "mdi:tune"


# Two-value App enums that should become HA switches (not selects).
_TOGGLE_LABEL_PAIRS = (
    frozenset({"關閉", "開啟"}),
    frozenset({"開", "關"}),
    frozenset({"停止", "運轉"}),
    frozenset({"停止", "啟動"}),  # 冰箱製冰停止／快速製冰
    frozenset({"通常", "運作中"}),  # ECO設定
    frozenset({"通常", "除霜中"}),  # 除霜設定
    frozenset({"OFF", "ON"}),
    frozenset({"Off", "On"}),
)


def _is_toggle_enum(option_map: dict[int, str]) -> bool:
    if len(option_map) != 2:
        return False
    labels = set(option_map.values())
    if labels in _TOGGLE_LABEL_PAIRS:
        return True
    joined = "".join(labels)
    if {"關閉", "開啟"} <= labels or {"停止", "運轉"} <= labels or {"停止", "啟動"} <= labels:
        return True
    return "開" in joined and "關" in joined


def _toggle_inverted(option_map: dict[int, str]) -> bool:
    """True when the 'active/on' label maps to 0 (e.g. 操作提示音 開啟=0)."""
    on_labels = {
        "開啟",
        "開",
        "運轉",
        "啟動",
        "運作中",
        "除霜中",
        "ON",
        "On",
    }
    for value, label in option_map.items():
        if label in on_labels or label.endswith("開"):
            return value == 0
    return False


def _is_binary_name(name: str) -> bool:
    return any(
        k in name
        for k in ("警告", "滿水", "通知", "旗標", "AI舒適")
    )


def _binary_device_class_hint(service_id: int, name: str) -> str | None:
    """Map binary TaiSEIA flags to HA device classes.

    Names mentioning PM2.5 must not use ``problem`` (not a fault flag).
    """
    upper = name.upper()
    if "PM2.5" in name or "PM25" in upper:
        return None
    if _is_binary_name(name):
        return "problem"
    return None


def _sensor_hint(name: str) -> str | None:
    if "溫" in name:
        return "temperature"
    if "濕" in name:
        return "humidity"
    if "電流" in name:
        return "current"
    if "功率因數" in name:
        return None  # dimensionless, not power
    if "即時功率" in name or name.endswith("功率"):
        return "power"
    if "耗電" in name and ("累計" in name or "本月" in name or "本期" in name):
        # Energy counters (0x28/0x33) tick in 0.1 kWh units; per-unit 耗電
        # registers (0x22/0x23) are undocumented and often constant.
        return "energy"
    if "PM" in name.upper() or "pm" in name.lower():
        return "pm25"
    return None


def _known_service_kind(
    sa_type_id: int, service_id: int, *, writable: bool, span: int
) -> str | None:
    """Return preferred entity kind for well-known TaiSEIA services."""
    if sa_type_id == TYPE_AC:
        kind = _AC_SERVICE_KIND.get(service_id)
        if kind == "switch" and not writable:
            # Spec says RW but module advertises RO → expose as binary/sensor.
            return "binary_sensor" if span <= 1 else "sensor"
        if kind:
            return kind
    # Heuristic: 0/1 only
    if span <= 1:
        return "switch" if writable else "binary_sensor"
    return None


def classify_command(cmd: CommandDef, device_type: int) -> ClassifiedCommand:
    from .const import LABEL_DH_BUZZER, SVC_DH_BUZZER, TYPE_DEHUMIDIFIER

    owned = set()
    if device_type == 1:
        owned = _OWNED_BY_CLIMATE
    elif device_type == 4:
        owned = _OWNED_BY_HUMIDIFIER
    elif device_type == TYPE_AIR_CLEANER:
        owned = _OWNED_BY_FAN

    # Dehumidifier 0x18 only beeps on remote/LAN writes; rename for clarity.
    if device_type == TYPE_DEHUMIDIFIER and cmd.service == SVC_DH_BUZZER:
        cmd = CommandDef(
            cmd.service,
            LABEL_DH_BUZZER,
            cmd.parameter_type,
            cmd.parameters,
            cmd.unit,
        )

    if cmd.service in owned:
        return ClassifiedCommand(command=cmd, kind="owned", icon=_icon_for(cmd.name))

    pt = cmd.parameter_type
    icon = _icon_for(cmd.name)

    # Honour TaiSEIA kind table when CommandDef was built as a plain sensor.
    if device_type == TYPE_AC and _AC_SERVICE_KIND.get(cmd.service) == "sensor":
        if pt in ("", "binary"):
            return ClassifiedCommand(
                command=cmd,
                kind="sensor",
                icon=icon,
                device_class_hint=_sensor_hint(cmd.name),
            )

    if pt == "binary":
        return ClassifiedCommand(
            command=cmd,
            kind="binary_sensor",
            icon=icon,
            device_class_hint=_binary_device_class_hint(cmd.service, cmd.name),
        )

    if pt == "enum":
        option_map = parse_enum_params(cmd.parameters)
        if _is_toggle_enum(option_map):
            return ClassifiedCommand(
                command=cmd,
                kind="switch",
                inverted=_toggle_inverted(option_map),
                option_map=option_map,
                icon=icon,
            )
        return ClassifiedCommand(
            command=cmd, kind="select", option_map=option_map, icon=icon
        )

    if pt == "rangeA":
        option_map = parse_range_a_params(cmd.parameters)
        # App 左右風向：Auto + 1..N 段（與 TaiSEIA 段數語意對齊）
        if "左右" in cmd.name:
            from .const import CLIMATE_AVAILABLE_SWING_LR

            labeled = {
                k: CLIMATE_AVAILABLE_SWING_LR.get(k, f"{k}段" if k else "自動")
                for k in option_map
            }
            option_map = labeled
        return ClassifiedCommand(
            command=cmd,
            kind="select",
            option_map=option_map,
            icon=icon,
        )

    if pt == "range":
        lo, hi = parse_range_params(cmd.parameters)
        return ClassifiedCommand(
            command=cmd,
            kind="number",
            range_min=lo,
            range_max=hi,
            icon=icon,
        )

    # Empty ParameterType → read-only
    if _is_binary_name(cmd.name):
        return ClassifiedCommand(
            command=cmd,
            kind="binary_sensor",
            icon=icon,
            device_class_hint=_binary_device_class_hint(cmd.service, cmd.name),
        )
    return ClassifiedCommand(
        command=cmd,
        kind="sensor",
        icon=icon,
        device_class_hint=_sensor_hint(cmd.name),
    )


def _command_from_device_service(
    sa_type_id: int,
    sid: int,
    info: Any,
    *,
    name: str,
) -> CommandDef:
    """Build a CommandDef from a TaiSEIA 0x07 service descriptor."""
    writable = bool(getattr(info, "writable", False))
    try:
        lo = int(getattr(info, "min_value", 0))
        hi = int(getattr(info, "max_value", 0))
    except (TypeError, ValueError):
        lo, hi = 0, 0
    if hi < lo:
        lo, hi = hi, lo
    span = hi - lo

    kind = _known_service_kind(sa_type_id, sid, writable=writable, span=span)

    if kind == "switch" or (kind is None and writable and span <= 1):
        return CommandDef(
            sid,
            name,
            "enum",
            [["關閉", lo], ["開啟", hi if hi != lo else lo + 1]],
            "",
        )
    if kind == "binary_sensor" or (kind is None and (not writable) and span <= 1):
        return CommandDef(sid, name, "binary", [], "")
    if kind == "sensor" or not writable:
        return CommandDef(sid, name, "", [], "")
    if span <= 20:
        return CommandDef(
            sid,
            name,
            "enum",
            [[str(i), i] for i in range(lo, hi + 1)],
            "",
        )
    return CommandDef(
        sid,
        name,
        "range",
        [["Min", lo], ["Max", hi]],
        "",
    )


def build_profile(model_type: str) -> DeviceProfile | None:
    cat = load_catalog()
    info = cat.get(model_type)
    if not info:
        return None
    commands: list[CommandDef] = list(info["commands"])
    device_type = int(info["DeviceType"])
    classified = [classify_command(c, device_type) for c in commands]
    return DeviceProfile(
        model_type=model_type,
        device_type=device_type,
        device_name=info["DeviceName"],
        protocol=info["ProtocalType"],
        commands=commands,
        classified=classified,
    )


def build_generic_profile(
    sa_type_id: int,
    services: dict[int, Any] | None,
) -> DeviceProfile:
    """Build entities from TaiSEIA service descriptors when no CommandList exists."""
    from .const import DEVICE_TYPE_NAMES
    from .probe_info import is_known_service_label, service_label

    services = services or {}
    commands: list[CommandDef] = []
    classified: list[ClassifiedCommand] = []
    device_name = DEVICE_TYPE_NAMES.get(sa_type_id, f"0x{sa_type_id:02X}")

    for sid, info in sorted(services.items()):
        name = service_label(sid, sa_type_id)
        if not is_known_service_label(name):
            name = f"{name}（裝置回報）"
        cmd = _command_from_device_service(sa_type_id, sid, info, name=name)
        commands.append(cmd)
        classified.append(classify_command(cmd, sa_type_id))

    return DeviceProfile(
        model_type="",
        device_type=sa_type_id,
        device_name=device_name,
        protocol="SAANET",
        commands=commands,
        classified=classified,
    )


def merge_hidden_device_services(
    profile: DeviceProfile,
    services: dict[int, Any] | None,
) -> DeviceProfile:
    """Add entities for services the module advertises but App CommandList omits.

    Known TaiSEIA / App names keep a clean label. Only anonymous
    ``服務 0xNN`` entries are marked ``（裝置回報）``.
    """
    from .probe_info import is_known_service_label, service_label

    services = services or {}
    present = {c.service for c in profile.commands}
    missing = {sid: info for sid, info in services.items() if sid not in present}
    if not missing:
        return profile

    commands: list[CommandDef] = []
    classified: list[ClassifiedCommand] = []
    for sid, info in sorted(missing.items()):
        name = service_label(sid, profile.device_type)
        if not is_known_service_label(name):
            name = f"{name}（裝置回報）"
        cmd = _command_from_device_service(
            profile.device_type, sid, info, name=name
        )
        commands.append(cmd)
        classified.append(classify_command(cmd, profile.device_type))

    return DeviceProfile(
        model_type=profile.model_type,
        device_type=profile.device_type,
        device_name=profile.device_name,
        protocol=profile.protocol,
        commands=[*profile.commands, *commands],
        classified=[*profile.classified, *classified],
    )


def model_type_matches_device(model_type: str | None, sa_type_id: int) -> bool:
    """True when the catalog ModelType belongs to the given SA device type."""
    if not model_type:
        return False
    info = load_catalog().get(model_type)
    if not info:
        return False
    # Unknown SA type (0): refuse catalog codes — they may belong to any
    # appliance and would create the wrong entity set.
    if not sa_type_id:
        return False
    return int(info["DeviceType"]) == int(sa_type_id)


def resolve_model_type(
    explicit: str | None,
    sa_type_id: int,
    suggested: str | None = None,
) -> str | None:
    """Pick ModelType: user/option → hint → default for SA type.

    Candidates whose catalog DeviceType conflicts with the known SA type are
    rejected: cloud ModelType strings are not unique across appliance kinds
    (e.g. a washing-machine code can collide with a dehumidifier code), and
    applying a wrong-type profile makes the device show up as the wrong
    appliance.
    """
    for candidate in (explicit, suggested, default_model_type(sa_type_id)):
        if not candidate:
            continue
        if model_type_matches_device(candidate, sa_type_id):
            return candidate
    return None


def get_command(profile: DeviceProfile, service: int) -> CommandDef | None:
    for cmd in profile.commands:
        if cmd.service == service:
            return cmd
    return None


def climate_hvac_mappings(profile: DeviceProfile | None) -> list[dict]:
    """Build HVACMode mappings from CommandList 0x01 when available."""
    if not profile:
        return []
    cmd = get_command(profile, 0x01)
    if not cmd or cmd.parameter_type != "enum":
        return []
    mappings = []
    for value, label in parse_enum_params(cmd.parameters).items():
        if label in _PRESET_NAME_CODES:
            continue
        mode = _HVAC_NAME_MAP.get(label)
        if mode is None:
            continue
        mappings.append({"key": mode, "mappingCode": value, "label": label})
    return mappings


def climate_preset_codes(profile: DeviceProfile | None) -> dict[int, str]:
    """Return CommandList 0x01 codes that are climate presets (not HVACMode)."""
    out: dict[int, str] = {}
    if not profile:
        return out
    cmd = get_command(profile, 0x01)
    if not cmd or cmd.parameter_type != "enum":
        return out
    for value, label in parse_enum_params(cmd.parameters).items():
        if label in _PRESET_NAME_CODES:
            out[int(value)] = label
    return out


def climate_fan_map(profile: DeviceProfile | None) -> dict[int, str] | None:
    if not profile:
        return None
    cmd = get_command(profile, 0x02)
    if not cmd:
        return None
    if cmd.parameter_type == "rangeA":
        return parse_range_a_params(cmd.parameters)
    if cmd.parameter_type == "enum":
        return parse_enum_params(cmd.parameters)
    return None


def climate_swing_map(profile: DeviceProfile | None) -> dict[int, str] | None:
    if not profile:
        return None
    cmd = get_command(profile, 0x0F)
    if not cmd:
        return None
    if cmd.parameter_type == "rangeA":
        return parse_range_a_params(cmd.parameters)
    if cmd.parameter_type == "enum":
        return parse_enum_params(cmd.parameters)
    return None


def climate_temp_limits(profile: DeviceProfile | None) -> tuple[int | None, int | None]:
    if not profile:
        return None, None
    cmd = get_command(profile, 0x03)
    if not cmd or cmd.parameter_type != "range":
        return None, None
    return parse_range_params(cmd.parameters)


def dehumidifier_mode_map(profile: DeviceProfile | None) -> dict[int, str] | None:
    """Return 0x01 mode labels for a dehumidifier profile.

    Merges the ModelType CommandList with the shared fallback map so capability
    bits beyond a sparse App list (e.g. 防霉抑菌 / 送風 on LXW/NXW) still get
    human labels when the module advertises them.
    """
    from .const import DEHUMIDIFIER_AVAILABLE_MODE

    base = dict(DEHUMIDIFIER_AVAILABLE_MODE)
    if not profile:
        return base
    cmd = get_command(profile, 0x01)
    if not cmd or cmd.parameter_type != "enum":
        return base
    # Profile-specific labels win (e.g. NXW 智慧節能 vs generic 自動除濕).
    base.update(parse_enum_params(cmd.parameters))
    return base


def air_cleaner_fan_map(profile: DeviceProfile | None) -> dict[int, str]:
    """Return 0x01 風量 labels for an air cleaner profile."""
    from .const import AIR_CLEANER_AVAILABLE_FAN

    cmd = get_command(profile, 0x01) if profile else None
    if not cmd or cmd.parameter_type != "enum":
        return dict(AIR_CLEANER_AVAILABLE_FAN)
    return parse_enum_params(cmd.parameters) or dict(AIR_CLEANER_AVAILABLE_FAN)


def dehumidifier_humidity_map(profile: DeviceProfile | None) -> dict[int, int] | None:
    """Map index → humidity % from CommandList 0x04 enum if present."""
    if not profile:
        return None
    cmd = get_command(profile, 0x04)
    if not cmd or cmd.parameter_type != "enum":
        return None
    out: dict[int, int] = {}
    for value, label in parse_enum_params(cmd.parameters).items():
        digits = "".join(ch for ch in label if ch.isdigit())
        if digits:
            out[value] = int(digits)
    return out or None


def iter_kind(profile: DeviceProfile, kind: EntityKind):
    for item in profile.classified:
        if item.kind == kind:
            yield item


def service_allowed(
    client_services: dict, service: int, sa_type_id: int | None = None
) -> bool:
    """If device reported a service list, require membership; else allow.

    ``PROBED_CORE_BY_TYPE`` services are answered despite being absent from
    the advertisement, so they pass the gate too.
    """
    if not client_services:
        return True
    if service in client_services:
        return True
    from .const import PROBED_CORE_BY_TYPE

    return service in PROBED_CORE_BY_TYPE.get(int(sa_type_id or 0), frozenset())


def extra_local_sensors(sa_type_id: int, profile: DeviceProfile | None) -> list[ClassifiedCommand]:
    """TaiSEIA sensors not always present in APK CommandList."""
    present = {c.service for c in (profile.commands if profile else [])}
    extras: list[ClassifiedCommand] = []
    if sa_type_id == TYPE_AC:
        for sid, name, hint in _EXTRA_AC_SENSORS:
            if sid in present:
                continue
            extras.append(
                ClassifiedCommand(
                    command=CommandDef(sid, name, "", [], ""),
                    kind="sensor",
                    icon=_icon_for(name),
                    device_class_hint=hint,
                )
            )
    elif sa_type_id == TYPE_DEHUMIDIFIER:
        for sid, name, hint in _EXTRA_DH_SENSORS:
            if sid in present:
                continue
            extras.append(
                ClassifiedCommand(
                    command=CommandDef(sid, name, "", [], ""),
                    kind="sensor",
                    icon=_icon_for(name),
                    device_class_hint=hint,
                )
            )
    elif sa_type_id == TYPE_REFRIGERATOR:
        for sid, name, hint in _EXTRA_RF_SENSORS:
            if sid in present:
                continue
            extras.append(
                ClassifiedCommand(
                    command=CommandDef(sid, name, "", [], ""),
                    kind="sensor",
                    icon=_icon_for(name),
                    device_class_hint=hint,
                )
            )
    return extras


def extra_local_binaries(sa_type_id: int, profile: DeviceProfile | None) -> list[ClassifiedCommand]:
    present = {c.service for c in (profile.commands if profile else [])}
    extras: list[ClassifiedCommand] = []
    if sa_type_id == TYPE_AC:
        for sid, name, hint in _EXTRA_AC_BINARY:
            if sid in present:
                continue
            extras.append(
                ClassifiedCommand(
                    command=CommandDef(sid, name, "", [], ""),
                    kind="binary_sensor",
                    icon=_icon_for(name),
                    device_class_hint=hint,
                )
            )
    return extras
