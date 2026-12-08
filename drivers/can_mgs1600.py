import asyncio
import logging
import struct
import time

import can
import serial.tools.list_ports as list_ports

import config
from core.wheel_odom import WheelPair, decode_position
from drivers.base import SensorDriver

logger = logging.getLogger(__name__)


def _find_canable_port(VID=0x16D0, PID=0x117E):
    for port in list_ports.comports():
        if port.vid == VID and port.pid == PID:
            logger.debug("CANable2 found at: %s", port.device)
            return port.device
    return None


class CANReader(SensorDriver):
    """The one owner of the CANable bus: the MGS1600 frame and, with
    wheel_encoders.ENABLED (semi-trackless), the two wheel encoders' TPDO1.
    The encoders must run at the same bit rate as the MGS1600."""

    def __init__(self):
        super().__init__("CAN MGS1600")
        self._enc_cob = {}
        if config.WHEEL_ENC_ENABLED:
            self._enc_cob = {config.WHEEL_ENC_TPDO_COB_BASE + config.WHEEL_ENC_LEFT_NODE: "left",
                             config.WHEEL_ENC_TPDO_COB_BASE + config.WHEEL_ENC_RIGHT_NODE: "right"}

    @staticmethod
    def _new_wheels():
        return WheelPair(config.WHEEL_ENC_COUNTS_PER_REV, config.WHEEL_ENC_TOTAL_RANGE,
                         invert_left=config.WHEEL_ENC_INVERT_LEFT, invert_right=config.WHEEL_ENC_INVERT_RIGHT,
                         scale_left=config.WHEEL_ENC_SCALE_LEFT, scale_right=config.WHEEL_ENC_SCALE_RIGHT,
                         timeout_s=config.WHEEL_ENC_TIMEOUT_S)

    async def run(self, state):
        while True:
            channel = _find_canable_port()
            if channel is None:
                logger.warning("CANable2 not found, retrying in 2s...")
                await asyncio.sleep(2)
                continue

            bus      = None
            notifier = None
            try:
                loop = asyncio.get_running_loop()
                bus = await loop.run_in_executor(None, lambda: can.interface.Bus(
                    channel=channel,
                    interface="slcan",
                    bitrate=config.CAN_BITRATE,
                    ttyBaudrate=3_000_000))
                reader = can.AsyncBufferedReader()

                notifier = can.Notifier(bus, [reader])
                bus.send(can.Message(
                    arbitration_id=0x000,
                    data=[0x01, config.CAN_NODE_ID],
                    is_extended_id=False))

                if self._enc_cob:
                    # NMT start the wheel encoders too (they then send TPDO1 on
                    # their event timer) and begin a fresh count after a reconnect.
                    for node in (config.WHEEL_ENC_LEFT_NODE, config.WHEEL_ENC_RIGHT_NODE):
                        bus.send(can.Message(arbitration_id=0x000, data=[0x01, node], is_extended_id=False))
                    state.wheels = self._new_wheels()
                logger.info("CAN connected on %s", channel)
                state.can_last_rx = time.time()

                async for msg in reader:
                    side = self._enc_cob.get(msg.arbitration_id)
                    if side is not None and state.wheels is not None:
                        try:
                            state.wheels.feed(side, decode_position(msg.data, config.WHEEL_ENC_POS_BYTES),
                                              time.monotonic())
                        except ValueError:
                            pass
                        continue
                    if (msg.arbitration_id == config.SENSOR_COB_ID
                            and len(msg.data) >= 5):
                        left, right = struct.unpack_from("<hh", msg.data, 0)
                        flags = msg.data[4]
                        state.can_last_rx = time.time()
                        frame = {
                            "left_mm":        left,
                            "right_mm":       right,
                            "tape_detected":  bool(flags & config.FLAG_TAPE_DETECT),
                            "left_marker":    bool(flags & config.FLAG_LEFT_MARKER),
                            "right_marker":   bool(flags & config.FLAG_RIGHT_MARKER),
                            "sensor_failure": bool(flags & config.FLAG_SENSOR_FAIL),
                        }
                        state.latest_sensor = frame
                        await state.sensor_queue.put(frame)
                        self._record_rx()

            except Exception as e:
                logger.warning("CAN error or disconnect: %s, retrying in 2s...", e)

            finally:
                if notifier is not None:
                    notifier.stop()
                if bus is not None:
                    bus.shutdown()

            await asyncio.sleep(2)


# ── Module-level shim ────────────────────────────────────────────────────────

_instance = CANReader()

async def can_reader(state):
    await _instance.run(state)
