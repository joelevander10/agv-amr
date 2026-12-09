import asyncio
import logging
import time

from pymodbus.client import AsyncModbusTcpClient

import config
from core.lidar_watch import LidarFilter, zone_from_di
from drivers.base import SensorDriver

logger = logging.getLogger(__name__)


class DIReader(SensorDriver):

    def __init__(self):
        super().__init__("DI Modbus")
        self._lidar_filter = LidarFilter()

    def _lidar_sample(self, state, bits):
        """Every DI sample: lidar zone -> blip filter (lidar.FILTER_MS) and the
        event log (IO page -> LIDAR EVENTS). Never lets an error stop DI reads."""
        try:
            raw = zone_from_di(bits, config.LIDAR_NORMALLY_CLOSED, config.LIDAR_DI_READY,
                               config.LIDAR_DI_INNER, config.LIDAR_DI_MIDDLE, config.LIDAR_DI_OUTER)
            t = time.monotonic()
            self._lidar_filter.hold_s = max(0.0, config.LIDAR_FILTER_MS) / 1000.0
            state.lidar_zone_filtered = self._lidar_filter.update(raw, t)
            log = state.lidar_log
            if log is not None:
                log.blip_ms = config.LIDAR_BLIP_MS
                log.sample(raw, t, time.time(), {
                    "mode": state.current_mode, "speed_mode": state.speed_mode,
                    "speed": round(float(state.target_speed or 0.0), 2),
                    "tag": state.latest_rfid_tag, "ignored": bool(state.lidar_ignored)})
        except Exception as e:                       # diagnostics only
            logger.debug("lidar sample: %s", e)

    async def run(self, state):
        client = AsyncModbusTcpClient(config.DIO_IP, port=config.MODBUS_PORT)

        while True:
            try:
                if not client.connected:
                    await client.connect()
                    if not client.connected:
                        logger.warning("DIO not ready at %s. Retrying...", config.DIO_IP)
                        await asyncio.sleep(2)
                        continue

                result = await client.read_discrete_inputs(
                    address=config.DI_BASE, count=config.NUM_DI,
                    device_id=config.DEVICE_ID)

                if not result.isError():
                    bits = result.bits[:config.NUM_DI]
                    if config.DI_FLIPPED:
                        bits = [not b for b in bits]
                    state.latest_di = bits
                    self._lidar_sample(state, bits)
                    await state.di_queue.put(state.latest_di)
                    self._record_rx()
                else:
                    logger.warning("Modbus DI read error, reconnecting...")
                    client.close()

            except Exception as e:
                logger.error("DI Reader exception: %s", e)
                client.close()

            await asyncio.sleep(config.DI_POLL_INTERVAL)


# ── Module-level shim so io_hardware.di_reader still works ──────────────────

_instance = DIReader()

async def di_reader(state):
    await _instance.run(state)
