import json
import os

# -- Construct Absolute Path --------------------------------------------------
_dir = os.path.dirname(os.path.abspath(__file__))
_param_path = os.path.join(_dir, "parameters.json")

# -- Load JSON Data -----------------------------------------------------------
try:
    with open(_param_path, "r") as f:
        _params = json.load(f)
except FileNotFoundError:
    raise FileNotFoundError(f"CRITICAL: parameters.json not found at {_param_path}")
except json.JSONDecodeError as e:
    raise ValueError(f"CRITICAL: parameters.json is malformed: {e}")

# -- Networking ---------------------------------------------------------------
DIO_IP      = _params["networking"]["DIO_IP"]
AO_IP       = _params["networking"]["AO_IP"]
MODBUS_PORT = _params["networking"]["MODBUS_PORT"]
DEVICE_ID   = _params["networking"]["DEVICE_ID"]
RFID_IP     = _params["networking"]["RFID_IP"]
RFID_PORT   = _params["networking"]["RFID_PORT"]

# -- IO Mapping ---------------------------------------------------------------
DI_BASE        = _params["io_mapping"]["DI_BASE"]
DO_BASE        = _params["io_mapping"]["DO_BASE"]
NUM_DI         = _params["io_mapping"]["NUM_DI"]
NUM_DO         = _params["io_mapping"]["NUM_DO"]
AO_BASE        = _params["io_mapping"]["AO_BASE"]
NUM_AO         = _params["io_mapping"]["NUM_AO"]
DI_EMERGENCY   = _params["io_mapping"]["DI_EMERGENCY"]
DI_FWD         = _params["io_mapping"]["DI_FWD"]
DI_REV         = _params["io_mapping"]["DI_REV"]
DI_LEFT        = _params["io_mapping"]["DI_LEFT"]
DI_RIGHT       = _params["io_mapping"]["DI_RIGHT"]
DI_MODE_SWITCH = _params["io_mapping"]["DI_MODE_SWITCH"]
DI_START       = _params["io_mapping"]["DI_START"]
DI_RESET       = _params["io_mapping"]["DI_RESET"]
DO_L_FWD       = _params["io_mapping"].get("DO_L_FWD", 4)
DO_L_REV       = _params["io_mapping"].get("DO_L_REV", 5)
DO_L_BRK       = _params["io_mapping"].get("DO_L_BRK", 2)
DO_R_FWD       = _params["io_mapping"].get("DO_R_FWD", 7)
DO_R_REV       = _params["io_mapping"].get("DO_R_REV", 6)
DO_R_BRK       = _params["io_mapping"].get("DO_R_BRK", 3)
DO_PUSH_R1     = _params["io_mapping"].get("DO_PUSH_R1", 8)
DO_PUSH_R2     = _params["io_mapping"].get("DO_PUSH_R2", 10)
DO_PUSH_E1     = _params["io_mapping"].get("DO_PUSH_E1", 9)
DO_PUSH_E2     = _params["io_mapping"].get("DO_PUSH_E2", 11)
DO_HORN        = _params["io_mapping"].get("DO_HORN", 0)
DO_LIDAR_A1    = _params["io_mapping"].get("DO_LIDAR_A1", 14)
DO_LIDAR_A2    = _params["io_mapping"].get("DO_LIDAR_A2", 15)
AO_CH_L        = _params["io_mapping"].get("AO_CH_L", 0)
AO_CH_R        = _params["io_mapping"].get("AO_CH_R", 1)

# -- Hardware Specs -----------------------------------------------------------
V_RANGE = _params["hardware"]["V_RANGE"]
V_MAX_LIMIT = _params["hardware"].get("V_MAX_LIMIT", 7.5)
DAC_RES = _params["hardware"]["DAC_RES"]

# -- Kinematics ---------------------------------------------------------------
WHEEL_DIAMETER      = _params["kinematics"]["WHEEL_DIAMETER"]
GEAR_RATIO          = _params["kinematics"]["GEAR_RATIO"]
WHEEL_CIRCUMFERENCE = 3.14159 * WHEEL_DIAMETER

# -- Speeds -------------------------------------------------------------------
MANUAL_TARGET_HIGH_SPEED     = _params["speeds"]["MANUAL_TARGET_HIGH_SPEED"]
MANUAL_TARGET_SLOW_SPEED     = _params["speeds"]["MANUAL_TARGET_SLOW_SPEED"]
AUTO_TARGET_HIGH_SPEED       = _params["speeds"]["AUTO_TARGET_HIGH_SPEED"]
AUTO_TARGET_NORMAL_SPEED     = _params["speeds"]["AUTO_TARGET_NORMAL_SPEED"]
AUTO_TARGET_SLOW_SPEED       = _params["speeds"]["AUTO_TARGET_SLOW_SPEED"]
AUTO_TARGET_EXTRA_SLOW_SPEED = _params["speeds"]["AUTO_TARGET_EXTRA_SLOW_SPEED"]
AUTO_TARGET_MAXIMUM_SPEED    = _params["speeds"]["AUTO_TARGET_MAXIMUM_SPEED"]
ACCEL_RATE                   = _params["speeds"]["ACCEL_RATE"]

# -- PID Tuning  HIGH speed (0.4 m/s, loaded) --------------------------------
KP = _params["pid_tuning"]["KP"]
TD = _params["pid_tuning"]["TD"]
N  = _params["pid_tuning"]["N"]

# -- PID Tuning  MAXIMUM speed (1.8 m/s) -------------------------------------
KP_MAX = _params["pid_tuning"]["KP_MAX"]
TD_MAX = _params["pid_tuning"]["TD_MAX"]
N_MAX  = _params["pid_tuning"]["N_MAX"]

# -- PID Tuning  SLOW speed ------------------------------------------------
KP_SLOW = _params["pid_tuning"]["KP_SLOW"]
TD_SLOW = _params["pid_tuning"]["TD_SLOW"]
N_SLOW  = _params["pid_tuning"]["N_SLOW"]

# -- PID Tuning  EXTRA_SLOW speed (milah cabang / jalan sempit) -------------
KP_EXTRA_SLOW = _params["pid_tuning"]["KP_EXTRA_SLOW"]
TD_EXTRA_SLOW = _params["pid_tuning"]["TD_EXTRA_SLOW"]
N_EXTRA_SLOW  = _params["pid_tuning"]["N_EXTRA_SLOW"]

# -- PID Tuning  Shared (integral + timing) -----------------------------------
TI          = _params["pid_tuning"]["TI"]
TI_DEADBAND = _params["pid_tuning"]["TI_DEADBAND"]
TI_MAX      = _params["pid_tuning"]["TI_MAX"]
DT          = _params["pid_tuning"]["DT"]

# -- PID Tuning  Speed reduction ---------------------------------------------
V_RED_COEF_MAX        = _params["pid_tuning"]["V_RED_COEF_MAX"]
V_RED_COEF       = _params["pid_tuning"]["V_RED_COEF"]
V_RED_COEF_SLOW       = _params["pid_tuning"]["V_RED_COEF_SLOW"]
V_RED_COEF_EXTRA_SLOW = _params["pid_tuning"]["V_RED_COEF_EXTRA_SLOW"]
OUTPUT_CLAMP_RPM = _params["pid_tuning"]["OUTPUT_CLAMP_RPM"]
SR_ALPHA         = _params["pid_tuning"]["SR_ALPHA"]
SR_CAP           = _params["pid_tuning"]["SR_CAP"]

# -- CAN Sensor ---------------------------------------------------------------
SENSOR_COB_ID    = _params["can_sensor"]["SENSOR_COB_ID"]
FLAG_TAPE_DETECT = _params["can_sensor"]["FLAG_TAPE_DETECT"]
FLAG_SENSOR_FAIL = _params["can_sensor"]["FLAG_SENSOR_FAIL"]
CAN_TIMEOUT      = _params["can_sensor"]["CAN_TIMEOUT"]
CAN_NODE_ID      = _params["can_sensor"]["CAN_NODE_ID"]
CAN_PORT         = _params["can_sensor"].get("CAN_PORT", "/dev/ttyACM0")
CAN_BAUD         = int(_params["can_sensor"].get("CAN_BAUD", 500000))

# -- RFID ---------------------------------------------------------------------
RFID_INIT_CMD       = bytes.fromhex(_params["rfid"]["RFID_INIT_CMD_HEX"])
RFID_COMMANDS       = _params["rfid_commands"]
SEQUENCE_STOP_DELAY = _params["rfid"]["SEQUENCE_STOP_DELAY"]

# -- PID auto-tune (autotune.py) -----------------------------------------------
# Distance (m) from the drive-wheel axle to the magnetic sensor; lets the tuner
# separate sensor look-ahead from drive lag.
SENSOR_LOOKAHEAD_M = _params.get("autotune", {}).get("SENSOR_LOOKAHEAD_M", 0.076)

# -- Track Recovery -----------------------------------------------------------
NEAR_LOSS_START         = _params["track_recovery"]["NEAR_LOSS_START"]
NEAR_LOSS_CRITICAL      = _params["track_recovery"]["NEAR_LOSS_CRITICAL"]
NEAR_LOSS_MIN_SCALING   = _params["track_recovery"]["NEAR_LOSS_MIN_SCALING"]
RECOVERY_TIMEOUT        = _params["track_recovery"]["RECOVERY_TIMEOUT"]
RECOVERY_BASE_RPM       = _params["track_recovery"]["RECOVERY_BASE_RPM"]
RECOVERY_STEER_RPM      = _params["track_recovery"]["RECOVERY_STEER_RPM"]