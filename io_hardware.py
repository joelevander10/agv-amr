import asyncio
import socket
import binascii
import struct
import os
import time
import can
from pymodbus.client import AsyncModbusTcpClient
import serial.tools.list_ports as list_ports

import config

# -- Input loops ---------------------------------------------------------------

async def dio_handler(state):
    """
    Combined handler for Digital Input and Output.
    Industrial Modbus TCP modules often allow only 1-2 concurrent connections.
    Unifying these prevents 'fighting' for the same socket between reader and writer.
    """
    client = AsyncModbusTcpClient(config.DIO_IP, port=config.MODBUS_PORT, timeout=3) # Increased timeout for better connection stability

    while True:
        try:
            if not client.connected:
                print(f"[DIO] Connecting to {config.DIO_IP}...")
                success = await client.connect()
                if not client.connected:
                    await asyncio.sleep(0.5)  # Coba reconnect lebih cepat
                    continue
                print(f"[DIO] Connected successfully.")

            # 1. Drain the DO queue and write commands to hardware (Output Priority)
            while not state.do_queue.empty():
                try:
                    channel_no, active_state = state.do_queue.get_nowait()
                    # print(f"[DIO] Writing CH{channel_no} -> {active_state}")
                    result = await client.write_coil(
                        address=config.DO_BASE + channel_no, 
                        value=bool(active_state), 
                        device_id=config.DEVICE_ID
                    )
                    if not result.isError():
                        state.latest_do[channel_no] = bool(active_state)
                    else:
                        print(f"[DIO] Write error at CH{channel_no}: {result}. Closing client to force reconnect.")
                        client.close() # Close client on write error to force reconnect
                except asyncio.QueueEmpty:
                    break

            # 2. Read Digital Inputs (Status Update)
            result = await client.read_discrete_inputs(
                address=config.DI_BASE, 
                count=config.NUM_DI, 
                device_id=config.DEVICE_ID
            )
            
            if not result.isError():
                # Invert (balik) logika bit karena wiring hardware bersifat Active-Low / NPN
                state.latest_di = [not b for b in result.bits[:config.NUM_DI]]
                state.dio_last_rx = time.time()
                
                # Update queue for tasks using the legacy stream
                if state.di_queue.empty():
                    await state.di_queue.put(state.latest_di)
            else:
                print(f"[DIO] Read error: {result}. Closing client to force reconnect.")
                client.close() # Close client on read error to force reconnect

        except Exception as e:
            print(f"[DIO] Handler exception: {e}. Closing client.")
            if client.connected:
                client.close()
            await asyncio.sleep(0.5)  # Reconnect lebih cepat (dari 1s → 0.5s)
            
        await asyncio.sleep(0.05)
 
async def rfid_reader(state):
    loop = asyncio.get_event_loop()
    while True:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setblocking(False)
        try:
            print(f"[{time.strftime('%H:%M:%S')}][RFID] Connecting to {config.RFID_IP}:{config.RFID_PORT}...")
            await loop.sock_connect(sock, (config.RFID_IP, config.RFID_PORT))
            state.rfid_stats.update(connected=True, connected_at=time.time(), last_error="")

            await loop.sock_sendall(sock, config.RFID_INIT_CMD)
            print(f"[{time.strftime('%H:%M:%S')}][RFID] Connected. Activation command sent. Waiting for tags...")

            while True:
                data = await loop.sock_recv(sock, 1024)
                if not data:
                    print(f"[{time.strftime('%H:%M:%S')}][RFID] Connection closed by reader.")
                    state.rfid_stats["last_error"] = "connection closed by reader"
                    break

                hex_data = binascii.hexlify(data).decode().upper()

                # Split on the CF start-of-frame delimiter and process every frame
                # that arrived in this recv() call.
                frames_found = 0
                for part in hex_data.split("CF")[1:]:
                    frame = "CF" + part
                    if len(frame) < 34:
                        # Incomplete frame fragment  discard silently.
                        state.rfid_stats["partial"] += 1
                        continue
                    tag = frame[26:30] # 4-char tag
                    tag_dec = int(tag, 16)
                    print(
                        f"[{time.strftime('%H:%M:%S')}][RFID] Tag detected ? hex={tag}  dec={tag_dec}  "
                        f"raw_frame={frame[:34]}"
                    )
                    state.latest_rfid_tag = tag
                    state.rfid_stats["frames"] += 1
                    state.rfid_stats["last_frame"] = frame[:34]
                    state.rfid_last_rx = time.time()
                    await state.rfid_queue.put(tag)
                    frames_found += 1

                if frames_found == 0:
                    # recv() returned data but no complete frame  likely a
                    # partial or non-tag protocol message.
                    print(f"[{time.strftime('%H:%M:%S')}][RFID] Received data but no complete frame  raw hex: {hex_data[:64]}")

        except Exception as e:
            print(f"[{time.strftime('%H:%M:%S')}][RFID] Error: {e}. Retrying in 2s...")
            state.rfid_stats["last_error"] = str(e)[:120]
        finally:
            sock.close()
            if state.rfid_stats["connected"]:
                state.rfid_stats["reconnects"] += 1
            state.rfid_stats["connected"] = False

        await asyncio.sleep(2)

def find_canable_port():
    ports = list(list_ports.comports())
    for p in ports:
        if "CANable" in p.description or "SLCAN" in p.description or "ACM" in p.device:
            return p.device
    return None

async def can_reader(state):
    while True:
        CAN_CHANNEL = config.CAN_PORT if os.path.exists(config.CAN_PORT) else find_canable_port()
        if CAN_CHANNEL is None:
            print(f"CAN channel {config.CAN_PORT} or CANable2 not found, retrying in 2s...")
            await asyncio.sleep(2)
            continue
            
        bus = None
        notifier = None
        try:
            bus = can.interface.Bus(
                channel=CAN_CHANNEL,
                interface="slcan",
                bitrate=config.CAN_BAUD,
                ttyBaudrate=3_000_000)
            reader = can.AsyncBufferedReader()
            
            notifier = can.Notifier(bus, [reader])
            bus.send(can.Message(
                arbitration_id=0x000,
                data=[0x01, config.CAN_NODE_ID],
                is_extended_id=False
            ))
            
            print(f"CAN connected on {CAN_CHANNEL}")
            state.can_last_rx = time.time()
            _cs = state.can_stats
            _cs.update(channel=CAN_CHANNEL, connected=True, connected_at=time.time(), last_error="")
            _win_t, _win_n = time.time(), 0
            
            async for msg in reader:
                _cs["frames"] += 1
                _win_n += 1
                _now = time.time()
                if _now - _win_t >= 1.0:
                    _cs["rate_hz"] = round(_win_n / (_now - _win_t), 1)
                    _win_t, _win_n = _now, 0
                # FIX: Changed >= 6 to >= 5 to prevent dropping valid minimal payloads
                if msg.arbitration_id == config.SENSOR_COB_ID and len(msg.data) >= 5:
                    left, right = struct.unpack_from("<hh", msg.data, 0)
                    flags = msg.data[4]
                    
                    # --- KOREKSI SENSOR TERBALIK ---
                    # 1. Silangkan nilai Kiri & Kanan
                    # 2. Balikkan polaritas (+/-) dengan menambahkan minus
                    real_left_mm  = -right
                    real_right_mm = -left
                    
                    # 3. Silangkan bit deteksi marker Kiri (0x04) dan Kanan (0x08)
                    real_left_marker  = bool(flags & 0x08)
                    real_right_marker = bool(flags & 0x04)
                    # -------------------------------

                    sensor_data = {
                        "left_mm":        real_left_mm,
                        "right_mm":       real_right_mm,
                        "tape_detected":  bool(flags & config.FLAG_TAPE_DETECT),
                        "sensor_failure": bool(flags & config.FLAG_SENSOR_FAIL),
                        "left_marker":    real_left_marker,
                        "right_marker":   real_right_marker,
                        "tape_cross":     bool(flags & 0x01), # Deteksi Percabangan
                    }
                    state.can_last_rx = time.time()
                    _cs["sensor_frames"] += 1
                    _cs["last_flags"] = flags
                    _cs["last_data_hex"] = bytes(msg.data).hex().upper()
                    
                    # Update offset UI menggunakan nilai kanan yang sudah dikoreksi
                    state.magnet_offset = real_right_mm
                    
                    state.latest_sensor_data = sensor_data
                    await state.sensor_queue.put(sensor_data)
                elif msg.arbitration_id == config.SENSOR_COB_ID:
                    _cs["short_frames"] += 1
                else:
                    _cs["other_frames"] += 1
                    _cs["last_other_id"] = msg.arbitration_id
                    
        except Exception as e:
            print(f"CAN error or disconnect: {e}, retrying in 2s...")
            state.can_stats["last_error"] = str(e)[:120]
            
        finally:
            if state.can_stats["connected"]:
                state.can_stats["reconnects"] += 1
            state.can_stats["connected"] = False
            state.can_stats["rate_hz"] = 0.0
            if notifier is not None:
                notifier.stop()
            if bus is not None:
                bus.shutdown()
                
            await asyncio.sleep(2)


async def ao_writer(state):
    client = AsyncModbusTcpClient(config.AO_IP, port=config.MODBUS_PORT)
    while True:
        try:
            if not client.connected:
                await client.connect()
            
            try:
                # Tunggu perintah dari antrian, timeout setelah 1 detik
                voltages = await asyncio.wait_for(state.ao_queue.get(), timeout=1.0)
                
                # Drain queue: Ambil hanya perintah terbaru jika antrean menumpuk
                while not state.ao_queue.empty():
                    voltages = state.ao_queue.get_nowait()
                
                v_left, v_right = voltages
                dac_left = int(v_left / config.V_RANGE * config.DAC_RES)
                dac_right = int(v_right / config.V_RANGE * config.DAC_RES)
                
                # Gunakan write_registers untuk mengirim kedua channel sekaligus
                await client.write_registers(address=config.AO_BASE, values=[dac_left, dac_right], device_id=config.DEVICE_ID)
                
                state.latest_ao[0] = v_left
                state.latest_ao[1] = v_right
                state.ao_last_write = time.time()
            except asyncio.TimeoutError:
                # Jika tidak ada perintah (idle), lakukan ping (baca register) untuk menjaga status koneksi
                if client.connected:
                    result = await client.read_holding_registers(address=config.AO_BASE, count=1, device_id=config.DEVICE_ID)
                    if not result.isError():
                        state.ao_last_write = time.time()
                    else:
                        client.close()
            
        except Exception as e:
            print(f"AO Writer error: {e}. Reconnecting...")
            client.close()
            await asyncio.sleep(1)
