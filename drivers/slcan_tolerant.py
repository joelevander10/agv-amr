"""
drivers/slcan_tolerant.py — survive one garbled slcan line
===========================================================
python-can's slcan driver raises ValueError when a line from the CANable is
not valid (seen on the bench with the TZBOT RFID: "non-hexadecimal number found
in fromhex()"). In the controller that exception ends python-can's Notifier
thread, so the CAN reader would wait for frames that never come. make_tolerant()
wraps the slcan receive so such a line is dropped (counted in BAD_LINES) and the
next one is read normally.
"""
BAD_LINES = [0]


def make_tolerant():
    from can.interfaces import slcan
    orig = slcan.slcanBus._recv_internal
    if getattr(orig, "_tolerant", False):
        return

    def _recv_internal(self, timeout):
        try:
            return orig(self, timeout)
        except (ValueError, IndexError):
            BAD_LINES[0] += 1
            return None, False

    _recv_internal._tolerant = True
    slcan.slcanBus._recv_internal = _recv_internal
