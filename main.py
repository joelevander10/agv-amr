import asyncio
import signal
import threading
from pymodbus.client import AsyncModbusTcpClient

import csv
import datetime
import config
from state import AMRState
import io_hardware
import modes
from rfid_processor import rfid_processor
from app.app import run_server

async def shutdown():
    """Zero all DO and AO outputs via direct Modbus writes, bypassing the queues."""
    print("\nShutting down ? zeroing all outputs...")
    try:
        dio_client = AsyncModbusTcpClient(config.DIO_IP, port=config.MODBUS_PORT)
        ao_client  = AsyncModbusTcpClient(config.AO_IP,  port=config.MODBUS_PORT)
        await dio_client.connect()
        await ao_client.connect()

        for i in range(config.NUM_DO):
            await dio_client.write_coil(address=config.DO_BASE + i, value=False, device_id=config.DEVICE_ID)
        for i in range(config.NUM_AO):
            await ao_client.write_register(address=config.AO_BASE + i, value=0, device_id=config.DEVICE_ID)

        dio_client.close()
        ao_client.close()
        print("All outputs zeroed. Shutdown complete.")
    except Exception as e:
        print(f"Shutdown error: {e}")

async def run():
    loop = asyncio.get_running_loop()

    state = AMRState()

    # -- Buka file CSV log sekali saat startup (satu file per sesi) -----------
    log_filename = f"agv_pid_log_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    state.log_file   = open(log_filename, mode='w', newline='')
    state.log_writer = csv.writer(state.log_file)
    state.log_writer.writerow([
        "Time", "Speed_Mode", "Target_Speed", "Error_mm",
        "P_Term", "I_Term", "D_Term", "PID_Out", "Speed_Reduction",
        "Left_Volt", "Right_Volt"
    ])
    state.log_file.flush()
    print(f"[LOGGER] Log file opened: {log_filename}")

    threading.Thread(target=run_server, args=(state,), daemon=True).start()

    def terminate_gracefully():
        print("\nTermination signal received. Cancelling tasks...")
        for task in asyncio.all_tasks(loop):
            task.cancel()

    try:
        loop.add_signal_handler(signal.SIGTERM, terminate_gracefully)
        loop.add_signal_handler(signal.SIGINT, terminate_gracefully)
    except NotImplementedError:
        # Windows tidak mendukung add_signal_handler pada asyncio loop.
        # Shutdown di Windows akan mengandalkan KeyboardInterrupt di bawah.
        pass

    tasks = asyncio.gather(
        io_hardware.dio_handler(state),
        io_hardware.rfid_reader(state),
        io_hardware.can_reader(state),
        io_hardware.ao_writer(state),
        rfid_processor(state),
        modes.mode_manager(state),
    )

    try:
        await tasks
    except asyncio.CancelledError:
        print("Main loops cancelled. Executing Modbus hardware shutdown...")
        await shutdown()
    finally:
        # Tutup file CSV saat program dihentikan
        if state.log_file:
            state.log_file.flush()
            state.log_file.close()
            print(f"[LOGGER] Log file '{log_filename}' closed.")

if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass