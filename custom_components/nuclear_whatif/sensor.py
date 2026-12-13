"""Sensors: current what-if price per zone and series, plus a status sensor."""

from __future__ import annotations

import datetime as dt
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import WhatIfConfigEntry
from .const import ACTUAL, ATTRIBUTION, DOMAIN, NAME, REPO_URL, SERIES_LABEL, UNIT, VERSION
from .coordinator import WhatIfCoordinator
from .engine import const as EC
from .engine.cache import CET
from .statistics import sensor_unique_id, statistic_id


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WhatIfConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [StatusSensor(coordinator)]
    for zone in coordinator.zones:
        for series in [ACTUAL, *coordinator.scenarios]:
            entities.append(PriceSensor(coordinator, zone, series))
    async_add_entities(entities)


class _Base(CoordinatorEntity[WhatIfCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: WhatIfCoordinator) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=NAME,
            entry_type=DeviceEntryType.SERVICE,
            manufacturer="Community project (unofficial)",
            model="Counterfactual price model",
            sw_version=VERSION,
            configuration_url=REPO_URL,
        )


class PriceSensor(_Base):
    """The price of the current market time unit for one zone and series."""

    _attr_translation_key = "price"
    _attr_native_unit_of_measurement = UNIT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _unrecorded_attributes = frozenset({"today", "tomorrow", "scenario_description"})

    def __init__(self, coordinator: WhatIfCoordinator, zone: str, series: str) -> None:
        super().__init__(coordinator)
        self.zone, self.series = zone, series
        self._attr_unique_id = sensor_unique_id(coordinator.config_entry.entry_id, zone, series)
        self._attr_translation_placeholders = {"zone": zone, "series": SERIES_LABEL[series]}
        self._attr_entity_registry_enabled_default = True

    def _day(self, offset: int = 0) -> dt.date:
        return dt_util.utcnow().astimezone(CET).date() + dt.timedelta(days=offset)

    @property
    def native_value(self) -> float | None:
        now = dt_util.utcnow().timestamp()
        for start, end, value in self.coordinator.series(self._day(), self.zone, self.series) or []:
            if start <= now < end:
                return value
        return None

    @property
    def available(self) -> bool:
        return self.coordinator.series(self._day(), self.zone, self.series) is not None

    @staticmethod
    def _rows(rows) -> list[dict[str, Any]]:
        tz = dt_util.get_default_time_zone()
        return [
            {
                "start": dt.datetime.fromtimestamp(s, tz).isoformat(),
                "end": dt.datetime.fromtimestamp(e, tz).isoformat(),
                "value": v,
            }
            for s, e, v in rows
        ]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        today = self.coordinator.series(self._day(), self.zone, self.series) or []
        tomorrow = self.coordinator.series(self._day(1), self.zone, self.series) or []
        attrs: dict[str, Any] = {
            "zone": self.zone,
            "series": self.series,
            "scenario_description": (
                EC.SCENARIOS.get(self.series) or "Actual day-ahead price (model input)"
            ),
            "statistic_id": statistic_id(self.zone, self.series),
            "hypothetical": self.series != ACTUAL,
        }
        if today:
            vals = [v for _, _, v in today]
            attrs |= {
                "average_today": round(sum(vals) / len(vals), 2),
                "min_today": min(vals),
                "max_today": max(vals),
            }
            if self.series != ACTUAL:
                act = self.coordinator.series(self._day(), self.zone, ACTUAL) or []
                if act:
                    a = sum(v for _, _, v in act) / len(act)
                    attrs["change_vs_actual_today"] = round(attrs["average_today"] - a, 2)
        attrs["today"] = self._rows(today)
        attrs["tomorrow"] = self._rows(tomorrow)
        return attrs


class StatusSensor(_Base):
    """Model status: ready / calculating / backfilling / error."""

    _attr_translation_key = "status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["starting", "calculating", "backfilling", "ready", "error"]

    def __init__(self, coordinator: WhatIfCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_status"

    @property
    def native_value(self) -> str:
        return self.coordinator.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self.coordinator
        today = c.results.get(dt_util.utcnow().astimezone(CET).date().isoformat(), {})
        calib = today.get("calibration_error") or {}
        return {
            "detail": c.status_detail,
            "last_error": c.last_error,
            "history_days_available": c.history_available(),
            "history_days_requested": c.history_days,
            "calibration_error_max": max(calib.values()) if calib else None,
            "computed_at": today.get("computed_at"),
            "border_mode": c.model_options.border_mode,
            "availability": c.model_options.availability,
            "notes": today.get("notes", []),
            "requests_made_since_start": c.client.requests_made,
        }
