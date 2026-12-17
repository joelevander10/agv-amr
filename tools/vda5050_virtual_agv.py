#!/usr/bin/env python3
"""
Virtual AGV for the VDA 5050 test fleet
=======================================
A pretend AGV KIM2A on the broker, to try traffic control with only one real
AGV. It runs the SAME VDA 5050 code as the real AGV (core/vda5050.py,
rfid_processor's stop check); only the driving is simulated:

* an order arrives -> after 1 s the "operator" presses START
* every --node-s seconds it reads the next tag of its order, unless it is
  paused or waiting for release (stopped at its last released node)
* last tag 0000 -> back at the homepost (order finished)

    python3 tools/vda5050_virtual_agv.py --broker 127.0.0.1 --serial VIRTUAL-2
    (or let the fleet page start it: tools/vda5050_fleet_test.py --virtual 1)
"""
import argparse
import asyncio
import logging
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("AGV_ID", "agv1_kim")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--broker", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--interface", default="uagv")
    ap.add_argument("--serial", default="VIRTUAL-2")
    ap.add_argument("--node-s", type=float, default=3.0, help="driving time between two tags (s)")
    args = ap.parse_args()

    import config
    config.VDA_BROKER_HOST, config.VDA_BROKER_PORT = args.broker, args.port
    config.VDA_INTERFACE_NAME, config.VDA_SERIAL_NUMBER = args.interface, args.serial
    config.VDA_START_ON_ORDER = False
    config.VDA_STATE_PERIOD_S = 2.0
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    log = logging.getLogger("virtual")

    from core.vda5050 import Vda5050Agv, norm_tag
    import rfid_processor
    from state import AMRState

    async def run():
        st = AMRState()
        st.current_mode = "armed"
        agv = Vda5050Agv(st)
        task = asyncio.create_task(agv.run())
        start_at = None
        next_t = 0.0
        log.info("virtual AGV %s on %s:%d - %.1f s between tags", args.serial, args.broker, args.port, args.node_s)
        while not task.done():
            now = time.monotonic()
            if st.current_mode == "armed":
                if agv.order_active:
                    start_at = start_at or now + 1.0
                    if now >= start_at:
                        log.info("START (virtual operator)")
                        st.current_mode, st.last_run_end, start_at = "running", None, None
                        next_t = now + args.node_s
                else:
                    start_at = None
            elif st.current_mode == "running":
                if st.vda_cancel_request:
                    st.vda_cancel_request = False
                    st.last_run_end, st.current_mode = "cancel", "armed"
                    log.info("cancelOrder - AUTO ended")
                elif st.vda_pause or st.vda_wait_release:
                    next_t = max(next_t, now + args.node_s)       # stopped: the next tag is a full leg away
                elif now >= next_t:
                    tags = [n["nodeId"] for n in agv.nodes if norm_tag(n["nodeId"]) == n["nodeId"]
                            and len(n["nodeId"]) == 4]
                    if not tags:
                        st.last_run_end, st.current_mode = "homepost", "armed"
                        log.info("no tag left - at the homepost")
                    else:
                        t = tags[0]
                        st.latest_rfid_tag = t
                        rfid_processor._vda_hold_check(st, t)
                        st.rfid_tag_count += 1
                        log.info("reads tag %s", t)
                        await asyncio.sleep(0.15)                 # let the VDA loop take the tag
                        if t == "0000" and len(tags) == 1:
                            st.last_run_end, st.current_mode = "homepost", "armed"
                            log.info("at the homepost - order finished")
                        next_t = time.monotonic() + args.node_s
            await asyncio.sleep(0.1)

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
