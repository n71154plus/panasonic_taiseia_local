"""Fan (air cleaner) platform for Panasonic TaiSEIA local."""

from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util.percentage import (
    ordered_list_item_to_percentage,
    percentage_to_ordered_list_item,
)

from .capability import filter_option_map
from .catalog import air_cleaner_fan_map
from .const import (
    DATA_CLIENT,
    DATA_COORDINATOR,
    DATA_PROFILE,
    DOMAIN,
    LABEL_AIR_CLEANER,
    STATUS_MODE,
    STATUS_POWER,
    SVC_MODE,
    SVC_POWER,
    TYPE_AIR_CLEANER,
)
from .entity import TaiSeiaBaseEntity

PARALLEL_UPDATES = 1

# 0x01 value 0 lets the unit pick its own speed; the other values are speeds.
_AUTO = 0

# Generic entities this platform replaces (unique_id suffix per platform).
_REPLACED = (("switch", "switch_00"), ("select", "select_01"))


async def async_setup_entry(hass, entry, async_add_entities) -> bool:
    client = hass.data[DOMAIN][entry.entry_id][DATA_CLIENT]
    coordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    profile = hass.data[DOMAIN][entry.entry_id].get(DATA_PROFILE)
    # Same rule as climate / humidifier: only the probed SA type decides.
    if client.device.sa_type_id != TYPE_AIR_CLEANER:
        return True

    registry = er.async_get(hass)
    for platform, key in _REPLACED:
        entity_id = registry.async_get_entity_id(
            platform, DOMAIN, f"{client.device.unique_id}_{key}"
        )
        if entity_id:
            registry.async_remove(entity_id)

    async_add_entities(
        [TaiSeiaAirCleaner(coordinator, client, entry.entry_id, profile)],
        True,
    )
    return True


class TaiSeiaAirCleaner(TaiSeiaBaseEntity, FanEntity):
    _entity_key = "air_cleaner"
    _attr_icon = "mdi:air-purifier"

    def __init__(self, coordinator, client, entry_id, profile) -> None:
        self._profile = profile
        super().__init__(coordinator, client, entry_id)

    @property
    def label(self) -> str:
        return LABEL_AIR_CLEANER

    @property
    def available(self) -> bool:
        return self.has_status(STATUS_POWER)

    @property
    def is_on(self) -> bool:
        return self.status_bool(STATUS_POWER)

    def _fan_map(self) -> dict[int, str]:
        base = air_cleaner_fan_map(self._profile)
        return dict(sorted(filter_option_map(self.client, SVC_MODE, base).items()))

    def _speeds(self) -> list[int]:
        """Speed values from slowest to fastest."""
        return [value for value in self._fan_map() if value != _AUTO]

    @property
    def supported_features(self) -> FanEntityFeature:
        features = FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
        if self._speeds():
            features |= FanEntityFeature.SET_SPEED
        if self.preset_modes:
            features |= FanEntityFeature.PRESET_MODE
        return features

    @property
    def speed_count(self) -> int:
        return len(self._speeds()) or 1

    @property
    def percentage(self) -> int | None:
        if not self.is_on:
            return 0
        raw = self.status_int(STATUS_MODE, -1)
        speeds = self._speeds()
        if raw not in speeds:
            return None
        return ordered_list_item_to_percentage(speeds, raw)

    @property
    def preset_modes(self) -> list[str] | None:
        auto = self._fan_map().get(_AUTO)
        return [auto] if auto else None

    @property
    def preset_mode(self) -> str | None:
        if not self.is_on or self.status_int(STATUS_MODE, -1) != _AUTO:
            return None
        return self._fan_map().get(_AUTO)

    async def _async_write(self, service: int, value: int, key: str) -> None:
        prev = self.device_status.get(key)
        try:
            await self.async_write_with_rollback(service, value, key, prev)
        except Exception as err:  # noqa: BLE001
            raise HomeAssistantError(str(err)) from err

    async def _async_set_fan(self, value: int) -> None:
        """Pick a fan value, switching the unit on first when it is off."""
        if not self.is_on:
            await self._async_write(SVC_POWER, 1, STATUS_POWER)
        await self._async_write(SVC_MODE, value, STATUS_MODE)

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        if preset_mode is not None:
            await self.async_set_preset_mode(preset_mode)
        elif percentage is not None:
            await self.async_set_percentage(percentage)
        else:
            await self._async_write(SVC_POWER, 1, STATUS_POWER)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_write(SVC_POWER, 0, STATUS_POWER)

    async def async_set_percentage(self, percentage: int) -> None:
        if percentage == 0:
            await self.async_turn_off()
            return
        speeds = self._speeds()
        if speeds:
            await self._async_set_fan(
                percentage_to_ordered_list_item(speeds, percentage)
            )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        if preset_mode in (self.preset_modes or []):
            await self._async_set_fan(_AUTO)
