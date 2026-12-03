"""Diagrams for the AMR manual, one set per language (labels from L[lang])."""
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle, Wedge

INK, INK2, GRID = "#0b0b0b", "#52514e", "#e1e0d9"
BLUE, ORANGE, AQUA, YELLOW = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"
GOOD, WARN, SERIOUS, CRIT, GRAY, PAPER = "#0ca30c", "#fab219", "#ec835a", "#d03b3b", "#a9a89f", "#f4f3ef"
NAVY_ = "#1d3a66"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})

L = {
    "en": {
        "front": "FRONT", "lidar": "Safety laser scanner\n(SICK nanoScan3)", "estop": "E-stop (red),\nat the front",
        "panel": "START / STOP\nbuttons", "wheelL": "Drive wheel L\n+ encoder", "wheelR": "Drive wheel R\n+ encoder",
        "caster": "caster", "pc": "PC + I/O\nmodules", "dims": "1.18 m × 0.675 m (top view, schematic)",
        "start": "START", "stop": "STOP", "estop1": "E-STOP",
        "start_m": "MANUAL: go to AUTO\nAUTO: start / continue", "stop_m": "MANUAL: reset a fault\nAUTO: back to MANUAL\n(aborts the run)",
        "estop_m": "Stops the motors at once,\nbrakes on. Twist to release.\nIn a run: START continues.",
        "kp": "USB keypad", "arrows": "arrows", "kp_drive": "drive (hold) - MANUAL only", "kp_g": "= START", "kp_enter": "= STOP",
        "kp_q": "MANUAL ⇄ AUTO", "kp_e": "keypad stop (ENTER releases)", "kp_f": "Go to POS 1-4 (AUTO)",
        "manual": "MANUAL", "auto": "AUTO", "s1": "START", "s2": "STOP", "pwr": "power on",
        "manual_d": "drive by hand\n(web jog / keypad)", "auto_d": "the route drives\nthe AMR",
        "idle": "no mission", "ready": "READY\nmission loaded", "exec": "EXECUTING\ndriving", "done": "DONE",
        "blocked": "BLOCKED\nheld (E-stop, lidar,\npath, position)", "waiting": "WAITING\nat a wait step",
        "fault": "FAULT\nneeds you", "a_start": "START", "a_auto": "loads by itself", "a_clear": "cleared",
        "a_cont": "Continue / START", "a_ack": "Ack fault /\nSTOP (MANUAL)", "modes_t": "Vehicle mode", "run_t": "Run state",
        "good": "GOOD: red scan dots lie on the black walls", "bad": "WRONG: dots beside the walls - set the pose again",
        "amr": "AMR", "fields_t": "What the scanner does in AUTO", "green": "clear: full speed",
        "yellow": "yellow field: half speed", "red": "red field:\nSTOP\n(goes on by itself\nwhen clear)",
        "dir": "driving direction",
        "flow": ["Switch on; E-stop released;\narea clear", "Open the web page:\nHome shows IDLE, MANUAL,\nDrives ARMED",
                 "Run page: map active,\nposition set and\nconfirmed (READY)", "Put the AMR on its\nhomepost (±20 cm, ±10°)",
                 "START once → AUTO\n(mission loads itself)", "START again → 2 s\nwarning → it drives"],
        "tr_t": "The AMR does not move - check in this order",
        "tr": [("E-stop pressed? (red banner)", "Release (twist) it. In a run: press START"),
               ("Selector MANUAL or AUTO as you expect?", "START = AUTO, STOP = MANUAL"),
               ("Drives tile ARMED? (AUTO standby = OFF is normal)", "OFF + 'push mode': Manual page → Brakes ON"),
               ("Localisation READY?", "Run page: set position, Confirm"),
               ("Run state READY / BLOCKED / WAITING / FAULT?", "Read the reason under the run state"),
               ("Something in front? (yellow / red scanner LED)", "Clear the area; it continues by itself"),
               ("Still nothing? Alarms page → Standing now", "Follow the action; Save report; call the engineer")],
        "yes": "if yes:", "home": "Home", "run": "Run", "man": "Manual", "alarms": "Alarms",
        "web_t": "The web page (operator view)", "rail": "status tiles\n(left rail)", "tabs": "page tabs",
        "map": "map: AMR (blue arrow + outline),\nroute (line), scanner dots", "zoom": "+ / − / FIT /\nFOLLOW",
        "side": "left column:\nMap & pose / Mission\nbuttons and tiles", "foot": "Pause · Abort · Ack fault\n(always visible)",
        "st_a": "A. ON the route", "st_a1": "Wait on the line.\nEveryone behind waits.",
        "st_b": "B. Beside it, sideways (default)", "st_b1": "S-curve out and back,\nsame heading - no turning",
        "st_b2": "≥ 0.59 m\n(R 1 m)", "st_b3": "≈ 1.9 m", "st_b4": "≈ 1.6 m",
        "st_c": "C. Beside it, 90° turn", "st_c1": "turn round, or\nreverse ≤ 2 m back", "st_c2": "≥ 0.30 m",
        "st_stop": "stop", "st_main": "main route",
        "cy_t": "How the cycle time is measured (POS route)", "cy_start": "START /\nPOS button", "cy_warn": "2 s\nwarning",
        "cy_leave": "leaves HP", "cy_arr": "WAITING\nat the stop", "cy_cont": "Continue /\nSTART", "cy_move": "moves on",
        "cy_done": "DONE\nat HP", "cy_go": "HP → stop", "cy_at": "At stop", "cy_back": "Stop → HP",
        "cy_held": "held (field, E-stop, Pause):\ncounted, also shown as 'held'", "cy_total": "Total cycle",
        "cy_not": "not counted",
        "rm": ["Maps: Continue mapping\nfrom rev N; drive the\nchanged stretch slowly",
               "Edit areas on rev N+1:\nRe-map box over the\nstretch + fixed walls",
               "Preview: the new scans\nmust line up with the\nmap around the box",
               "Save re-mapped revision\n→ rev N+2; routes and\nmissions come along",
               "Run: Use this map;\nMake default at start-up;\nset position, Confirm"],
        "sp_t": "Speed into a stop (from 0.70 m/s)", "sp_x": "distance to the stop point (m)", "sp_y": "speed (m/s)",
        "sp_wait": "a wait point: gentle braking only (starts ≈ 1.2 m before)", "sp_home": "end of the run at the homepost: last 1.5 m at 0.25 m/s",
        "sp_zone": "last 1.5 m", "sp_stop": "stop",
        "hm_t": "Mark the homepost so the AMR can be parked exactly", "hm_l": "corner L-marks", "hm_s": "side line",
        "hm_a": "route start (drawn on the map)", "hm_ok": "START accepts up to 0.20 m / 10° off -\nbut park inside the marks: every cm shows",
        "hm_front": "front",
        "sf_t": "The AMR has stopped - read the Run state", "sf_blk": "BLOCKED", "sf_blk1": "Something in front, E-stop\nor relocalising", "sf_blk2": "Clear it / release E-stop.\nIt continues by itself\n(E-stop: press START)",
        "sf_wait": "WAITING", "sf_wait1": "At a wait point", "sf_wait2": "Do the job, step clear,\nContinue or START",
        "sf_flt": "FAULT", "sf_flt1": "Read the reason\nunder the state", "sf_flt2": "Fix the cause →\nAck fault →\nContinue route from here\n→ START",
        "sf_lost": "Localis. LOST", "sf_lost1": "Position lost", "sf_lost2": "Set initial pose →\ncheck dots on walls →\nConfirm",
        "ld_t": "Carrying a load", "ld_good": "GOOD: centred, low, tied down", "ld_bad": "BAD: high, off-centre, loose",
        "ld_steps": "Raise the load in steps; test at every step (Chapter 9)", "ld_cg": "centre of\nweight",
        "lj_t": "Why it faults at a corner (LOC_JUMP)", "lj_true": "where the AMR really is", "lj_est": "where it thinks it is (drifts along the aisle)",
        "lj_few": "long aisle: little across it to measure distance by", "lj_jump": "at the corner it sees across:\ncorrects 0.16 m in one step",
        "lj_fit": "scan on the map after the correction", "lj_need": "needed ≥ 75 %", "lj_got": "got 47 %", "lj_res": "→ counted as 'position lost' → FAULT",
        "dy_good": "GOOD: only where trolleys stand", "dy_bad": "BAD: over walls and machines too", "dy_trol": "trolleys", "dy_wall": "fixed wall / machine",
        "rb_good": "GOOD: box reaches unchanged walls", "rb_bad": "BAD: box only on the changed part", "rb_chg": "changed", "rb_ok": "Preview can check the fit",
        "rb_no": "Preview: 'not checked'",
        "spl_t": "Stop ON the route: split the straight at the stop", "spl_before": "main before: one straight s3 (20 m)",
        "spl_after": "after Speed waypoint at 8 500 mm:", "spl_pos": "POS route: Leave after s3 → Wait → Rejoin after s3",
        "spl_stop": "stop", "spl_rest": "s9 (new id: the rest)",
        "up_t": "Software update: one way only", "up_mac": "Engineer's computer\nGitHub Desktop:\ncommit → Push origin\n(branch amr-slam)",
        "up_gh": "GitHub: agv-amr\namr-slam  ← AMR\nagv-kim2a · agv-kayaba\nmain", "up_robot": "AMR PC (~/agv_can):\ngit pull origin amr-slam\ncolcon build …\nrestart service",
        "up_br": "Browser:\nCtrl+Shift+R", "up_never": "Never merge main or another vehicle's branch into amr-slam",
        "tf_t": "Sharing the line with the AGVs", "tf_ok": "OK: the AMR follows an AGV - it can never block it", "tf_bad": "NOT OK: the AMR in front of an AGV,\nor standing on its line",
        "tf_side": "Stop point off the AGV line (B or C)", "tf_dir": "one direction",
    },
    "id": {
        "front": "DEPAN", "lidar": "Laser scanner safety\n(SICK nanoScan3)", "estop": "E-stop (merah),\ndi depan",
        "panel": "Tombol START /\nSTOP", "wheelL": "Roda penggerak kiri\n+ encoder", "wheelR": "Roda penggerak kanan\n+ encoder",
        "caster": "caster", "pc": "PC + modul\nI/O", "dims": "1,18 m × 0,675 m (tampak atas, skema)",
        "start": "START", "stop": "STOP", "estop1": "E-STOP",
        "start_m": "MANUAL: pindah ke AUTO\nAUTO: mulai / lanjut", "stop_m": "MANUAL: reset fault\nAUTO: kembali ke MANUAL\n(run dibatalkan)",
        "estop_m": "Motor langsung berhenti,\nrem aktif. Putar untuk lepas.\nSaat run: START melanjutkan.",
        "kp": "Keypad USB", "arrows": "panah", "kp_drive": "jalan (tahan) - hanya MANUAL", "kp_g": "= START", "kp_enter": "= STOP",
        "kp_q": "MANUAL ⇄ AUTO", "kp_e": "stop keypad (lepas dengan ENTER)", "kp_f": "Ke POS 1-4 (AUTO)",
        "manual": "MANUAL", "auto": "AUTO", "s1": "START", "s2": "STOP", "pwr": "dinyalakan",
        "manual_d": "jalan manual\n(jog web / keypad)", "auto_d": "route yang\nmenjalankan AMR",
        "idle": "tanpa misi", "ready": "READY\nmisi dimuat", "exec": "EXECUTING\nberjalan", "done": "DONE",
        "blocked": "BLOCKED\nditahan (E-stop, lidar,\njalur, posisi)", "waiting": "WAITING\ndi titik tunggu",
        "fault": "FAULT\nperlu operator", "a_start": "START", "a_auto": "dimuat otomatis", "a_clear": "sudah aman",
        "a_cont": "Continue / START", "a_ack": "Ack fault /\nSTOP (MANUAL)", "modes_t": "Mode kendaraan", "run_t": "Status run",
        "good": "BENAR: titik scan merah tepat di dinding hitam", "bad": "SALAH: titik di samping dinding - set posisi lagi",
        "amr": "AMR", "fields_t": "Yang dilakukan scanner saat AUTO", "green": "aman: kecepatan penuh",
        "yellow": "field kuning: setengah kecepatan", "red": "field merah:\nBERHENTI\n(lanjut sendiri\nkalau aman)",
        "dir": "arah jalan",
        "flow": ["Nyalakan; E-stop dilepas;\narea aman", "Buka halaman web:\nHome = IDLE, MANUAL,\nDrives ARMED",
                 "Halaman Run: peta aktif,\nposisi di-set dan\ndikonfirmasi (READY)", "Taruh AMR di homepost\n(±20 cm, ±10°)",
                 "START sekali → AUTO\n(misi dimuat otomatis)", "START lagi → peringatan\n2 detik → AMR jalan"],
        "tr_t": "AMR tidak mau jalan - cek dengan urutan ini",
        "tr": [("E-stop ditekan? (banner merah)", "Lepas (putar). Saat run: tekan START"),
               ("Selector MANUAL atau AUTO sesuai yang diinginkan?", "START = AUTO, STOP = MANUAL"),
               ("Tile Drives ARMED? (AUTO standby = OFF itu normal)", "OFF + 'push mode': halaman Manual → Brakes ON"),
               ("Lokalisasi READY?", "Halaman Run: set posisi, Confirm"),
               ("Status run READY / BLOCKED / WAITING / FAULT?", "Baca alasan di bawah status run"),
               ("Ada benda di depan? (LED scanner kuning / merah)", "Bersihkan area; AMR lanjut sendiri"),
               ("Masih tidak jalan? Halaman Alarms → Standing now", "Ikuti tindakannya; Save report; hubungi engineer")],
        "yes": "jika ya:", "home": "Home", "run": "Run", "man": "Manual", "alarms": "Alarms",
        "web_t": "Halaman web (tampilan operator)", "rail": "tile status\n(kolom kiri)", "tabs": "tab halaman",
        "map": "peta: AMR (panah biru + outline),\nroute (garis), titik scanner", "zoom": "+ / − / FIT /\nFOLLOW",
        "side": "kolom kiri:\nMap & pose / Mission\ntombol dan tile", "foot": "Pause · Abort · Ack fault\n(selalu terlihat)",
        "st_a": "A. Di jalur", "st_a1": "Menunggu di jalur.\nYang di belakang ikut menunggu.",
        "st_b": "B. Samping, menyamping", "st_b1": "(default) Kurva S keluar dan kembali,\narah sama - tanpa berputar",
        "st_b2": "≥ 0,59 m\n(R 1 m)", "st_b3": "≈ 1,9 m", "st_b4": "≈ 1,6 m",
        "st_c": "C. Samping, putar 90°", "st_c1": "putar balik, atau\nmundur ≤ 2 m", "st_c2": "≥ 0,30 m",
        "st_stop": "stop", "st_main": "main route",
        "cy_t": "Cara cycle time diukur (route POS)", "cy_start": "START /\ntombol POS", "cy_warn": "peringatan\n2 detik",
        "cy_leave": "keluar HP", "cy_arr": "WAITING\ndi titik stop", "cy_cont": "Continue /\nSTART", "cy_move": "jalan lagi",
        "cy_done": "DONE\ndi HP", "cy_go": "HP → stop", "cy_at": "Di stop", "cy_back": "Stop → HP",
        "cy_held": "tertahan (field, E-stop, Pause):\ndihitung, juga ditampilkan 'held'", "cy_total": "Total cycle",
        "cy_not": "tidak dihitung",
        "rm": ["Maps: Continue mapping\ndari rev N; jalankan\npelan di bagian berubah",
               "Edit areas di rev N+1:\nRe-map box di bagian itu\n+ dinding yang tetap",
               "Preview: scan baru harus\npas dengan peta di\nsekitar kotak",
               "Save re-mapped revision\n→ rev N+2; route dan\nmisi ikut dibawa",
               "Run: Use this map;\nMake default at start-up;\nset posisi, Confirm"],
        "sp_t": "Kecepatan menuju titik stop (dari 0,70 m/s)", "sp_x": "jarak ke titik stop (m)", "sp_y": "kecepatan (m/s)",
        "sp_wait": "titik tunggu: hanya pengereman pelan (mulai ≈ 1,2 m sebelum)", "sp_home": "akhir run di homepost: 1,5 m terakhir 0,25 m/s",
        "sp_zone": "1,5 m terakhir", "sp_stop": "stop",
        "hm_t": "Tandai homepost supaya AMR bisa diparkir tepat", "hm_l": "tanda sudut L", "hm_s": "garis samping",
        "hm_a": "route start (digambar di peta)", "hm_ok": "START menerima sampai 0,20 m / 10° -\ntetapi parkir di dalam tanda: setiap cm terlihat",
        "hm_front": "depan",
        "sf_t": "AMR berhenti - baca status Run", "sf_blk": "BLOCKED", "sf_blk1": "Ada benda di depan, E-stop\natau relokalisasi", "sf_blk2": "Singkirkan / lepas E-stop.\nLanjut sendiri\n(E-stop: tekan START)",
        "sf_wait": "WAITING", "sf_wait1": "Di titik tunggu", "sf_wait2": "Kerjakan tugas, menjauh,\nContinue atau START",
        "sf_flt": "FAULT", "sf_flt1": "Baca alasan\ndi bawah status", "sf_flt2": "Perbaiki penyebab →\nAck fault →\nContinue route from here\n→ START",
        "sf_lost": "Lokalisasi LOST", "sf_lost1": "Posisi hilang", "sf_lost2": "Set initial pose →\ncek titik di dinding →\nConfirm",
        "ld_t": "Membawa beban", "ld_good": "BAIK: di tengah, rendah, diikat", "ld_bad": "BURUK: tinggi, tidak di tengah, lepas",
        "ld_steps": "Naikkan beban bertahap; uji di setiap tahap (Bab 9)", "ld_cg": "titik\nberat",
        "lj_t": "Kenapa fault di tikungan (LOC_JUMP)", "lj_true": "posisi AMR sebenarnya", "lj_est": "posisi menurut AMR (bergeser searah lorong)",
        "lj_few": "lorong panjang: sedikit benda melintang untuk mengukur jarak", "lj_jump": "di tikungan terlihat melintang:\nkoreksi 0,16 m sekaligus",
        "lj_fit": "scan di peta setelah koreksi", "lj_need": "perlu ≥ 75 %", "lj_got": "dapat 47 %", "lj_res": "→ dianggap 'posisi hilang' → FAULT",
        "dy_good": "BAIK: hanya di tempat troli", "dy_bad": "BURUK: juga menutupi dinding dan mesin", "dy_trol": "troli", "dy_wall": "dinding / mesin tetap",
        "rb_good": "BAIK: kotak mencapai dinding yang tidak berubah", "rb_bad": "BURUK: kotak hanya di bagian yang berubah", "rb_chg": "berubah", "rb_ok": "Preview bisa mengecek",
        "rb_no": "Preview: 'not checked'",
        "spl_t": "Stop DI jalur: split lurusan di titik stop", "spl_before": "main sebelum: satu lurusan s3 (20 m)",
        "spl_after": "setelah Speed waypoint di 8 500 mm:", "spl_pos": "Route POS: Leave after s3 → Wait → Rejoin after s3",
        "spl_stop": "stop", "spl_rest": "s9 (id baru: sisanya)",
        "up_t": "Update software: satu arah saja", "up_mac": "Komputer engineer\nGitHub Desktop:\ncommit → Push origin\n(branch amr-slam)",
        "up_gh": "GitHub: agv-amr\namr-slam  ← AMR\nagv-kim2a · agv-kayaba\nmain", "up_robot": "PC AMR (~/agv_can):\ngit pull origin amr-slam\ncolcon build …\nrestart service",
        "up_br": "Browser:\nCtrl+Shift+R", "up_never": "Jangan pernah merge main atau branch kendaraan lain ke amr-slam",
        "tf_t": "Berbagi jalur dengan AGV", "tf_ok": "OK: AMR di belakang AGV - tidak pernah menghalangi", "tf_bad": "TIDAK OK: AMR di depan AGV,\natau berhenti di jalurnya",
        "tf_side": "Titik stop di luar jalur AGV (B atau C)", "tf_dir": "satu arah",
    },
}


def _ax(w, h):
    fig = plt.figure(figsize=(w, h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w * 10)
    ax.set_ylim(0, h * 10)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, text, fc=PAPER, ec=INK2, tc=INK, fs=8.5, bold=False, r=0.8):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}", fc=fc, ec=ec, lw=1.2))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, color=tc, fontweight="bold" if bold else "normal")


def arrow(ax, a, b, color=INK2, text=None, fs=7.5, rad=0.0, off=(0, 1.2)):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=12, color=color, lw=1.4, connectionstyle=f"arc3,rad={rad}"))
    if text:
        ax.text((a[0] + b[0]) / 2 + off[0], (a[1] + b[1]) / 2 + off[1], text, ha="center", va="center", fontsize=fs, color=color,
                bbox=dict(fc="white", ec="none", pad=0.6))


def overview(t, out):
    fig, ax = _ax(7.2, 3.6)
    cx, cy = 30, 18
    ax.add_patch(FancyBboxPatch((cx - 18, cy - 10), 36, 20, boxstyle="round,pad=0,rounding_size=1.5", fc="#eef3fb", ec=INK, lw=1.6))
    ax.add_patch(Wedge((cx + 18, cy), 4, -95, 95, fc=YELLOW, ec=INK, lw=1))
    ax.add_patch(Rectangle((cx - 1, cy - 12), 6, 3, fc=INK, ec=INK))
    ax.add_patch(Rectangle((cx - 1, cy + 9), 6, 3, fc=INK, ec=INK))
    for px, py in ((cx - 15, cy - 7), (cx - 15, cy + 7), (cx + 13, cy - 7), (cx + 13, cy + 7)):
        ax.add_patch(Circle((px, py), 1.1, fc=GRAY, ec=INK))
    ax.add_patch(Circle((cx + 10, cy + 2), 1.7, fc=CRIT, ec=INK))
    ax.add_patch(Rectangle((cx - 13, cy - 6), 6, 3.2, fc="#cfe0f6", ec=INK2))
    ax.add_patch(Rectangle((cx - 4, cy - 3), 10, 6, fc="white", ec=INK2, ls="--"))
    ax.text(cx + 1, cy, t["pc"], ha="center", va="center", fontsize=7.2, color=INK2)
    ax.annotate("", (cx + 26, cy), (cx + 19, cy), arrowprops=dict(arrowstyle="-|>", color=BLUE, lw=2))
    ax.text(cx + 27, cy, t["front"], va="center", fontsize=10, color=BLUE, fontweight="bold")
    lab = [(t["lidar"], (cx + 21, cy + 3), (62, 31)), (t["estop"], (cx + 10, cy + 3.6), (45, 33)),
           (t["panel"], (cx - 13, cy - 5), (7, 8)), (t["wheelL"], (cx + 2, cy + 12), (30, 33)),
           (t["wheelR"], (cx + 4, cy - 12), (56, 4)), (t["caster"], (cx - 15, cy - 8), (22, 3.5))]
    for txt, p, q in lab:
        ax.annotate(txt, p, q, fontsize=7.8, ha="center", va="center", arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
    ax.text(1, 0.8, t["dims"], fontsize=7.5, color=INK2, ha="left")
    fig.savefig(out, dpi=200); plt.close(fig)


def panel(t, out):
    fig, ax = _ax(7.2, 4.4)
    for i, (lbl, col, tc, desc) in enumerate(((t["start"], GOOD, "white", t["start_m"]), (t["stop"], "#3d3d3a", "white", t["stop_m"]),
                                              (t["estop1"], CRIT, "white", t["estop_m"]))):
        x = 7 + i * 13
        ax.add_patch(Circle((x, 33), 4.0, fc=col, ec=INK, lw=1.4))
        if i == 2:
            ax.add_patch(Circle((x, 33), 4.8, fc="none", ec=WARN, lw=3))
        ax.text(x, 33, lbl, ha="center", va="center", color=tc, fontsize=7.4, fontweight="bold")
        ax.text(x, 21, desc, ha="center", va="center", fontsize=6.4, color=INK)
    kx = 43
    ax.text(kx + 14, 41.5, t["kp"], ha="center", fontsize=9, fontweight="bold")
    keys = {"F1": (0, 36), "F2": (4.2, 36), "F3": (8.4, 36), "F4": (12.6, 36),
            "Q": (0, 31), "W": (4.2, 31), "E": (8.4, 31), "A": (0, 26.5), "S": (4.2, 26.5), "D": (8.4, 26.5),
            "G": (14, 26.5), "ENTER": (19, 26.5)}
    col = {"W": BLUE, "A": BLUE, "S": BLUE, "D": BLUE, "G": GOOD, "ENTER": "#3d3d3a", "E": CRIT, "Q": ORANGE}
    for k, (x, y) in keys.items():
        w = 6.5 if k == "ENTER" else 3.6
        c = col.get(k, YELLOW if k.startswith("F") else GRAY)
        ax.add_patch(FancyBboxPatch((kx + x, y - 1.8), w, 3.6, boxstyle="round,pad=0,rounding_size=0.5", fc=c, ec=INK, lw=0.8))
        ax.text(kx + x + w / 2, y, k, ha="center", va="center", fontsize=6.4, color="white" if c not in (YELLOW, GRAY) else INK, fontweight="bold")
    leg = [(BLUE, "W A S D / " + t["arrows"] + ": " + t["kp_drive"]), (GOOD, "G " + t["kp_g"]), ("#3d3d3a", "ENTER " + t["kp_enter"]),
           (ORANGE, "Q: " + t["kp_q"]), (CRIT, "E: " + t["kp_e"]), (YELLOW, "F1-F4: " + t["kp_f"])]
    for i, (c, s_) in enumerate(leg):
        y = 19 - i * 3.0
        ax.add_patch(Rectangle((kx, y - 0.8), 1.6, 1.6, fc=c, ec=INK, lw=0.5))
        ax.text(kx + 2.4, y, s_, fontsize=6.6, va="center")
    fig.savefig(out, dpi=200); plt.close(fig)


def modes(t, out):
    fig, ax = _ax(7.2, 4.6)
    ax.text(2, 43.5, t["modes_t"], fontsize=10, fontweight="bold")
    box(ax, 4, 30, 14, 8, t["manual"] + "\n" + t["manual_d"], fc="#eef3fb", ec=BLUE, fs=7.8)
    box(ax, 34, 30, 14, 8, t["auto"] + "\n" + t["auto_d"], fc="#eef8ee", ec=GOOD, fs=7.8)
    arrow(ax, (18, 36), (34, 36), color=GOOD, text=t["s1"], off=(0, 1.3))
    arrow(ax, (34, 32), (18, 32), color=INK, text=t["s2"], off=(0, -1.4))
    ax.annotate(t["pwr"], (8, 38), (2, 41.5), fontsize=7.5, color=INK2, arrowprops=dict(arrowstyle="-|>", color=INK2))
    ax.text(52, 43.5, t["run_t"] + " (AUTO)", fontsize=10, fontweight="bold")
    box(ax, 52, 34, 9, 6, t["idle"], fs=7.2)
    box(ax, 52, 22, 9, 7, t["ready"], fc="#eef3fb", ec=BLUE, fs=7)
    box(ax, 52, 10, 9, 7, t["exec"], fc="#eef8ee", ec=GOOD, fs=7)
    box(ax, 52, 1, 9, 5, t["done"], fc="#eef8ee", ec=GOOD, fs=7.5)
    box(ax, 63, 14, 8.5, 9, t["blocked"], fc="#fff6e0", ec=WARN, fs=6.1)
    box(ax, 63, 3, 8.5, 8, t["waiting"], fc="#fff6e0", ec=WARN, fs=6.4)
    box(ax, 40, 3, 9, 7, t["fault"], fc="#fbe9e9", ec=CRIT, fs=7)
    arrow(ax, (56.5, 34), (56.5, 29), text=t["a_auto"], off=(-5.5, 0))
    arrow(ax, (56.5, 22), (56.5, 17), text=t["a_start"], off=(-3.4, 0))
    arrow(ax, (56.5, 10), (56.5, 6))
    arrow(ax, (61, 14), (63, 17), color=WARN)
    arrow(ax, (63, 20), (61, 15.5), color=WARN, text=t["a_clear"], off=(1.5, 3.2), fs=6.5)
    arrow(ax, (61, 11), (63, 8), color=WARN)
    arrow(ax, (63, 5), (61, 10.5), color=WARN, text=t["a_cont"], off=(3.5, -3.0), fs=6.5)
    arrow(ax, (52, 12), (49, 8), color=CRIT)
    arrow(ax, (44.5, 10), (52, 25), color=CRIT, text=t["a_ack"], off=(-6.0, 2.5), fs=6.5, rad=-0.25)
    fig.savefig(out, dpi=200); plt.close(fig)


def localise(t, out):
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 2.6))
    walls = [[(0, 0), (8, 0), (8, 4), (0, 4), (0, 0)], [(2.5, 1.5), (6, 1.5), (6, 2.5), (2.5, 2.5), (2.5, 1.5)]]
    import numpy as np
    rng = np.random.default_rng(3)
    for ax, ok, title in ((axs[0], True, t["good"]), (axs[1], False, t["bad"])):
        for w in walls:
            p = np.array(w); ax.plot(p[:, 0], p[:, 1], color=INK, lw=2.4)
        pts = []
        for w in walls:
            for (x0, y0), (x1, y1) in zip(w, w[1:]):
                for s in np.linspace(0, 1, 18):
                    pts.append((x0 + s * (x1 - x0), y0 + s * (y1 - y0)))
        pts = np.array(pts) + rng.normal(0, 0.03, (len(pts), 2))
        if not ok:
            a = math.radians(9); c, s_ = math.cos(a), math.sin(a)
            pts = np.c_[c * (pts[:, 0] - 4) - s_ * (pts[:, 1] - 2) + 4.5, s_ * (pts[:, 0] - 4) + c * (pts[:, 1] - 2) + 1.7]
        ax.scatter(pts[:, 0], pts[:, 1], s=6, color=CRIT, zorder=3)
        ax.annotate("", (1.9, 0.9), (1.0, 0.9), arrowprops=dict(arrowstyle="-|>", color=BLUE, lw=2.4))
        ax.set_xlim(-0.6, 8.8); ax.set_ylim(-0.6, 4.6); ax.set_aspect("equal"); ax.axis("off")
        ax.set_title(title, fontsize=8.2, color=GOOD if ok else CRIT, fontweight="bold")
    fig.tight_layout(); fig.savefig(out, dpi=200); plt.close(fig)


def fields(t, out):
    fig, ax = _ax(7.2, 2.6)
    ax.add_patch(Polygon([(10, 4), (70, 2), (70, 24), (10, 22)], closed=True, fc="#eef8ee", ec="none"))
    ax.add_patch(Polygon([(10, 6), (40, 5), (40, 21), (10, 20)], closed=True, fc="#fff1c9", ec=YELLOW, lw=1))
    ax.add_patch(Polygon([(10, 8), (22, 8), (22, 18), (10, 18)], closed=True, fc="#f8d3d3", ec=CRIT, lw=1))
    ax.add_patch(FancyBboxPatch((1, 8), 9, 10, boxstyle="round,pad=0,rounding_size=0.8", fc="#eef3fb", ec=INK, lw=1.4))
    ax.text(5.5, 13, t["amr"], ha="center", va="center", fontweight="bold")
    ax.text(16, 13, t["red"], ha="center", va="center", fontsize=6.3, color=CRIT)
    ax.text(31, 13, t["yellow"], ha="center", va="center", fontsize=7.4, color="#9a6a00")
    ax.text(56, 13, t["green"], ha="center", va="center", fontsize=7.4, color=GOOD)
    ax.annotate("", (68, 1.5), (12, 1.5), arrowprops=dict(arrowstyle="-|>", color=INK2))
    ax.text(40, 0.2, t["dir"], ha="center", fontsize=7, color=INK2)
    ax.text(1, 24.5, t["fields_t"], fontsize=9.5, fontweight="bold")
    fig.savefig(out, dpi=200); plt.close(fig)


def startflow(t, out):
    fig, ax = _ax(7.2, 2.9)
    w, h = 19, 10
    for i, s_ in enumerate(t["flow"]):
        r, c = divmod(i, 3)
        x, y = 2 + c * 24, 16 - r * 14
        last = i == len(t["flow"]) - 1
        box(ax, x, y, w, h, s_, fc="#eef8ee" if last else PAPER, ec=GOOD if last else INK2, fs=7.2)
        ax.text(x + 1, y + h - 1.6, str(i + 1), fontsize=9, fontweight="bold", color=BLUE)
        if c < 2 and i < len(t["flow"]) - 1:
            arrow(ax, (x + w + 0.2, y + h / 2), (x + 24 - 0.2, y + h / 2))
    arrow(ax, (2 + 2 * 24 + w / 2, 16), (2 + w / 2, 12), rad=-0.08)
    fig.savefig(out, dpi=200); plt.close(fig)


def trouble(t, out):
    rows = t["tr"]
    fig, ax = _ax(7.2, 0.62 * len(rows) + 0.6)
    H = 0.62 * len(rows) * 10 + 6
    ax.text(1, H - 3, t["tr_t"], fontsize=10, fontweight="bold")
    for i, (q, a) in enumerate(rows):
        y = H - 9 - i * 6.2
        box(ax, 1, y, 36, 4.8, f"{i + 1}. {q}", fc="#eef3fb", ec=BLUE, fs=7.3)
        box(ax, 44, y, 27, 4.8, a, fc="#eef8ee", ec=GOOD, fs=7.0)
        arrow(ax, (37.2, y + 2.4), (43.8, y + 2.4), color=GOOD, text=t["yes"], off=(0, 1.6), fs=6.3)
        if i < len(rows) - 1:
            arrow(ax, (19, y), (19, y - 1.3), color=INK2)
    fig.savefig(out, dpi=200); plt.close(fig)


def webpage(t, out):
    fig, ax = _ax(7.2, 3.8)
    ax.add_patch(Rectangle((1, 1), 70, 36, fc="white", ec=INK, lw=1.4))
    ax.add_patch(Rectangle((1, 33), 70, 4, fc="#2b2b29", ec=INK))
    for i, s in enumerate((t["home"], t["run"], t["man"], t["alarms"])):
        ax.add_patch(Rectangle((14 + i * 7.5, 33.6), 7, 2.8, fc=BLUE if i == 1 else "#4a4a46", ec="none"))
        ax.text(17.5 + i * 7.5, 35, s, ha="center", va="center", color="white", fontsize=6.8)
    ax.add_patch(Rectangle((1, 1), 9, 32, fc="#f0efea", ec=INK2))
    for i in range(8):
        ax.add_patch(Rectangle((1.7, 29 - i * 3.6), 7.6, 3, fc="white", ec=GRID))
    ax.add_patch(Rectangle((10.5, 1.5), 19, 31, fc="#fafaf7", ec=INK2))
    ax.add_patch(Rectangle((10.9, 2), 18.2, 4.5, fc="#fff6e0", ec=WARN))
    ax.add_patch(Rectangle((30, 1.5), 40.5, 31, fc="#ecebe5", ec=INK2))
    ax.plot([34, 66, 66, 34, 34], [8, 8, 26, 26, 8], color=BLUE, lw=1.5)
    ax.annotate("", (52, 8), (46, 8), arrowprops=dict(arrowstyle="-|>", color=BLUE, lw=2.6))
    for i in range(4):
        ax.add_patch(Rectangle((66.8, 27.5 - i * 2.4), 3, 2, fc="white", ec=INK2))
    lab = [(t["rail"], (5.5, 20), (5.5, -5.5)), (t["tabs"], (25, 35), (25, 41)), (t["side"], (20, 20), (20, -7.5)),
           (t["foot"], (20, 4), (38, -7.0)), (t["map"], (50, 17), (55, -6.0)), (t["zoom"], (68.3, 26), (68, 41))]
    ax.set_ylim(-11, 44)
    for s, p, q in lab:
        ax.annotate(s, p, q, fontsize=6.8, ha="center", va="center", arrowprops=dict(arrowstyle="-", color=CRIT, lw=0.8))
    ax.text(1, 42, t["web_t"], fontsize=9.5, fontweight="bold")
    fig.savefig(out, dpi=200); plt.close(fig)


def stops(t, out):
    """The three kinds of stop point (2026-12-03)."""
    fig, ax = _ax(7.2, 3.0)
    def amr(x, y, ang=0, col=BLUE):
        import matplotlib.transforms as mt
        r = Rectangle((x - 2.2, y - 1.3), 4.4, 2.6, fc="#eef3fb", ec=col, lw=1.3)
        r.set_transform(mt.Affine2D().rotate_deg_around(x, y, ang) + ax.transData)
        ax.add_patch(r)
        ax.annotate("", (x + 3.0 * math.cos(math.radians(ang)), y + 3.0 * math.sin(math.radians(ang))), (x, y),
                    arrowprops=dict(arrowstyle="-|>", color=col, lw=1.4))
    for k, (title, x0) in enumerate(((t["st_a"], 1), (t["st_b"], 25), (t["st_c"], 49))):
        ax.text(x0, 28, title, fontsize=8.6, fontweight="bold", color=INK)
        ax.plot([x0, x0 + 22], [8, 8], color=INK2, lw=2.2)
        ax.annotate("", (x0 + 22, 8), (x0 + 19, 8), arrowprops=dict(arrowstyle="-|>", color=INK2, lw=2))
        ax.text(x0, 5.2, t["st_main"], fontsize=6.6, color=INK2)
    # A: on the line
    amr(12, 8)
    ax.add_patch(Circle((12, 8), 0.6, fc=CRIT, ec="none"))
    ax.text(12, 17.5, t["st_a1"], ha="center", fontsize=7, color=INK2)
    # B: sideways S-curve
    import numpy as np
    xs = np.linspace(0, 1, 40)
    def scurve(xa, xb, ya, yb):
        u = (1 - np.cos(np.pi * xs)) / 2
        return xa + (xb - xa) * xs, ya + (yb - ya) * u
    x1, y1 = scurve(27, 33, 8, 15)
    x2, y2 = scurve(38, 44, 15, 8)
    ax.plot(x1, y1, color=AQUA, lw=2); ax.plot([33, 38], [15, 15], color=AQUA, lw=2); ax.plot(x2, y2, color=AQUA, lw=2)
    amr(36, 15, 0, AQUA)
    ax.add_patch(Circle((36, 15), 0.6, fc=CRIT, ec="none"))
    ax.annotate("", (46, 15), (46, 8), arrowprops=dict(arrowstyle="<->", color=INK2, lw=0.9))
    ax.text(46.4, 11.4, t["st_b2"], fontsize=6.2, color=INK2, va="center")
    ax.annotate("", (36, 3.0), (27, 3.0), arrowprops=dict(arrowstyle="<->", color=INK2, lw=0.8))
    ax.text(31.5, 0.6, t["st_b3"], fontsize=6.2, color=INK2, ha="center")
    ax.annotate("", (44, 3.0), (36, 3.0), arrowprops=dict(arrowstyle="<->", color=INK2, lw=0.8))
    ax.text(40, 0.6, t["st_b4"], fontsize=6.2, color=INK2, ha="center")
    ax.text(36, 21.5, t["st_b1"], ha="center", fontsize=7, color=INK2)
    # C: 90 deg spur
    ax.plot([59, 59], [8, 18], color=ORANGE, lw=2)
    amr(59, 18, 90, ORANGE)
    ax.add_patch(Circle((59, 18), 0.6, fc=CRIT, ec="none"))
    ax.text(60.8, 13, t["st_c1"], fontsize=6.2, color=INK2, va="center")
    ax.text(58.2, 12, t["st_c2"], fontsize=6.2, color=INK2, va="center", ha="right")
    fig.savefig(out, dpi=200); plt.close(fig)


def cycle(t, out):
    """What the cycle-time legs measure (2026-12-03)."""
    fig, ax = _ax(7.2, 2.7)
    y = 11
    seg = [(2, 11, GRAY, t["cy_not"]), (11, 31, BLUE, t["cy_go"]), (31, 46, YELLOW, t["cy_at"]), (46, 69, BLUE, t["cy_back"])]
    for xa, xb, col, lab in seg:
        ax.add_patch(Rectangle((xa, y), xb - xa, 4, fc=col, ec="white", lw=1.5, alpha=0.9 if col != GRAY else 0.5))
        ax.text((xa + xb) / 2, y + 2, lab, ha="center", va="center", fontsize=7.6 if col != GRAY else 6.0,
                color="white" if col == BLUE else INK, fontweight="bold" if col != GRAY else "normal")
    ax.add_patch(Rectangle((25.5, y), 4, 4, fc="none", ec=CRIT, lw=1.3, hatch="///"))
    ax.annotate(t["cy_held"], (27.5, y), (24, 3.2), fontsize=6.4, ha="center", color=CRIT,
                arrowprops=dict(arrowstyle="-", color=CRIT, lw=0.8))
    ax.add_patch(Rectangle((41, y), 5, 4, fc="none", ec=INK2, lw=1, ls="--"))
    marks = [(2, t["cy_start"]), (11, t["cy_leave"]), (31, t["cy_arr"]), (41, t["cy_cont"]), (46, t["cy_move"]), (69, t["cy_done"])]
    for x, lab in marks:
        ax.plot([x, x], [y + 4, y + 6.5], color=INK2, lw=0.8)
        ax.text(x, y + 7.2, lab, ha="left" if x == 2 else "center", va="bottom", fontsize=6.4, color=INK2)
    ax.text(6.5, y - 1.6, t["cy_warn"], ha="center", va="top", fontsize=5.8, color=INK2)
    ax.text(43.5, y - 1.6, t["cy_warn"], ha="center", va="top", fontsize=5.8, color=INK2)
    ax.annotate("", (69, 7.6), (11, 7.6), arrowprops=dict(arrowstyle="<->", color=NAVY_, lw=1))
    ax.text(58, 6.2, t["cy_total"], ha="center", fontsize=7.2, color=NAVY_, fontweight="bold")
    ax.text(1, 25.5, t["cy_t"], fontsize=9.5, fontweight="bold")
    fig.savefig(out, dpi=200); plt.close(fig)


def remap(t, out):
    fig, ax = _ax(7.2, 1.7)
    n = len(t["rm"])
    w = 12.4
    for i, s_ in enumerate(t["rm"]):
        x = 1 + i * 14.2
        last = i == n - 1
        box(ax, x, 2, w, 12.5, s_, fc="#eef8ee" if last else PAPER, ec=GOOD if last else INK2, fs=6.3)
        ax.text(x + 0.8, 12.6, str(i + 1), fontsize=8.5, fontweight="bold", color=BLUE)
        if not last:
            arrow(ax, (x + w + 0.1, 8.2), (x + 14.1, 8.2))
    fig.savefig(out, dpi=200); plt.close(fig)


def speed(t, out):
    import numpy as np
    fig = plt.figure(figsize=(7.2, 2.6)); ax = fig.add_axes([0.08, 0.2, 0.9, 0.68])
    d = np.linspace(0, 4, 400)
    wait = np.minimum(0.7, np.sqrt(2 * 0.2 * d))
    home = np.minimum(wait, np.where(d <= 1.5, 0.25, np.minimum(0.7, 0.25 + 0.22 * (d - 1.5) * 2)))
    home = np.minimum(home, np.sqrt(2 * 0.2 * d) + 0.0)
    ax.plot(d, wait, color=BLUE, lw=2.2, label=t["sp_wait"])
    ax.plot(d, home, color=ORANGE, lw=2.2, label=t["sp_home"])
    ax.axvspan(0, 1.5, color=YELLOW, alpha=0.12); ax.text(0.75, 0.66, t["sp_zone"], ha="center", fontsize=7.5, color="#9a6a00")
    ax.invert_xaxis(); ax.set_xlim(4, 0); ax.set_ylim(0, 0.8)
    ax.set_xlabel(t["sp_x"], fontsize=8); ax.set_ylabel(t["sp_y"], fontsize=8)
    ax.tick_params(labelsize=7.5); ax.grid(color=GRID, lw=0.6)
    for sp in ("top", "right"): ax.spines[sp].set_visible(False)
    ax.annotate(t["sp_stop"], (0, 0), (0.35, 0.12), fontsize=7.5, arrowprops=dict(arrowstyle="->", color=INK2))
    ax.legend(fontsize=7, loc="lower left", frameon=False)
    ax.set_title(t["sp_t"], fontsize=9.5, fontweight="bold", loc="left")
    fig.savefig(out, dpi=200); plt.close(fig)


def homemarks(t, out):
    fig, ax = _ax(7.2, 2.8)
    cx, cy, L, W_ = 30, 13, 23.6, 13.5
    ax.add_patch(Rectangle((cx - L / 2, cy - W_ / 2), L, W_, fc="#eef3fb", ec=BLUE, lw=1.4, ls="--"))
    for sx in (-1, 1):
        for sy in (-1, 1):
            x0, y0 = cx + sx * (L / 2 + 0.6), cy + sy * (W_ / 2 + 0.6)
            ax.plot([x0, x0 - sx * 3.5], [y0, y0], color=INK, lw=3); ax.plot([x0, x0], [y0, y0 - sy * 3.5], color=INK, lw=3)
    ax.plot([cx - L / 2 + 3, cx + L / 2 - 3], [cy - W_ / 2 - 0.6] * 2, color=INK, lw=3)
    ax.annotate("", (cx + 9, cy), (cx - 3, cy), arrowprops=dict(arrowstyle="-|>", color=ORANGE, lw=2.4))
    ax.add_patch(Circle((cx - 3, cy), 0.8, fc=ORANGE, ec="none"))
    ax.text(cx + L / 2 + 2.5, cy + 0.2, t["hm_front"], fontsize=8, color=BLUE, va="center")
    ax.annotate(t["hm_l"], (cx + L / 2 + 0.6, cy + W_ / 2 + 0.6), (57, 24), fontsize=7.5, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
    ax.annotate(t["hm_s"], (cx, cy - W_ / 2 - 0.6), (52, 2.5), fontsize=7.5, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.8))
    ax.annotate(t["hm_a"], (cx - 3, cy), (4, 25), fontsize=7.5, color=ORANGE, arrowprops=dict(arrowstyle="-", color=ORANGE, lw=0.8))
    ax.text(48, 7.5, t["hm_ok"], fontsize=7.2, color=INK2, va="center")
    fig.savefig(out, dpi=200); plt.close(fig)


def stopflow(t, out):
    fig, ax = _ax(7.2, 3.3)
    ax.text(1, 31, t["sf_t"], fontsize=10, fontweight="bold")
    cols = [("sf_blk", WARN, "#fff6e0"), ("sf_wait", BLUE, "#eef3fb"), ("sf_flt", CRIT, "#fbeeee"), ("sf_lost", ORANGE, "#fdf0ea")]
    for i, (k, ec, fc) in enumerate(cols):
        x = 1 + i * 18
        box(ax, x, 23, 16, 5, t[k], fc=fc, ec=ec, fs=9, bold=True)
        box(ax, x, 14, 16, 6.5, t[k + "1"], fc="white", ec=GRID, fs=7.2)
        box(ax, x, 1, 16, 10.5, t[k + "2"], fc="#eef8ee", ec=GOOD, fs=7.2)
        arrow(ax, (x + 8, 23), (x + 8, 20.6)); arrow(ax, (x + 8, 14), (x + 8, 11.6))
    fig.savefig(out, dpi=200); plt.close(fig)


def load(t, out):
    fig, ax = _ax(7.2, 2.9)
    for k, (x0, good) in enumerate(((2, True), (26, False))):
        ax.add_patch(Rectangle((x0, 6), 20, 2.2, fc="#cfd8e6", ec=INK2))
        for wx in (x0 + 3, x0 + 17):
            ax.add_patch(Circle((wx, 5), 1.3, fc=GRAY, ec=INK))
        if good:
            ax.add_patch(Rectangle((x0 + 5, 8.2), 10, 5, fc="#e8d6b0", ec=INK2))
            ax.plot([x0 + 4, x0 + 10, x0 + 16], [8.2, 13.6, 8.2], color=GOOD, lw=1.4)
            ax.add_patch(Circle((x0 + 10, 10.7), 0.7, fc=CRIT)); ax.text(x0 + 11, 10.7, t["ld_cg"], fontsize=6, va="center")
            ax.text(x0 + 10, 20.5, "✓ " + t["ld_good"], ha="center", fontsize=7.6, color=GOOD, fontweight="bold")
        else:
            ax.add_patch(Rectangle((x0 + 11, 8.2), 7, 10.5, fc="#e8d6b0", ec=INK2, angle=0))
            ax.add_patch(Circle((x0 + 14.5, 14.5), 0.7, fc=CRIT))
            ax.text(x0 + 10, 20.5, "✗ " + t["ld_bad"], ha="center", fontsize=7.6, color=CRIT, fontweight="bold")
    xs = [50, 55.5, 61, 66.5]
    for i, (x, kg) in enumerate(zip(xs, ("50", "100", "200", "300"))):
        h = 2.5 + i * 3.4
        ax.add_patch(Rectangle((x - 2.3, 4), 4.6, h, fc=BLUE if i < 1 else "#cfe0f6", ec=BLUE))
        ax.text(x, 4 + h + 0.8, kg + " kg", ha="center", fontsize=7)
    ax.text(58.5, 22.5, t["ld_steps"].replace("; ", ";\n"), ha="center", fontsize=6.8, color=INK2)
    ax.text(1, 26, t["ld_t"], fontsize=10, fontweight="bold")
    fig.savefig(out, dpi=200); plt.close(fig)


def locjump(t, out):
    fig, ax = _ax(7.2, 3.1)
    ax.add_patch(Rectangle((2, 2), 44, 3, fc=GRID, ec="none")); ax.add_patch(Rectangle((2, 15), 34, 3, fc=GRID, ec="none"))
    ax.add_patch(Rectangle((40, 15), 3, 14, fc=GRID, ec="none"))
    ax.plot([4, 30, 34, 37, 37], [10, 10, 10.5, 13, 27], color=INK, lw=2)
    ax.plot([4, 30], [10, 10], color=INK, lw=2, label=t["lj_true"])
    ax.plot([4, 25.6, 28.6, 31, 31], [10.8, 10.8, 11.3, 13.8, 20], color=CRIT, lw=1.6, ls="--")
    ax.add_patch(Circle((37, 20), 0.9, fc=INK)); ax.add_patch(Circle((31, 20), 0.9, fc=CRIT))
    ax.annotate("", (36.2, 20), (31.8, 20), arrowprops=dict(arrowstyle="-|>", color=ORANGE, lw=2))
    ax.text(24, 3.5, t["lj_few"], fontsize=6.6, color=INK2, ha="center", va="center")
    ax.text(3, 7.9, t["lj_true"], fontsize=7, color=INK)
    ax.text(3, 12.0, t["lj_est"], fontsize=7, color=CRIT)
    ax.text(21, 23.5, t["lj_jump"], fontsize=7, color=ORANGE, ha="center")
    bx = 50
    ax.text(47, 27, t["lj_t"], fontsize=8.6, fontweight="bold")
    ax.text(bx, 21.5, t["lj_fit"], fontsize=7.2, color=INK2)
    ax.add_patch(Rectangle((bx, 15.5), 20, 4, fc="white", ec=INK2))
    ax.add_patch(Rectangle((bx, 15.5), 20 * 0.47, 4, fc=CRIT, ec="none", alpha=0.8))
    ax.plot([bx + 15, bx + 15], [14.5, 20.5], color=GOOD, lw=2)
    ax.text(bx + 15, 12.8, t["lj_need"], fontsize=7, color=GOOD, ha="center")
    ax.text(bx + 4.7, 17.5, t["lj_got"], fontsize=7, color="white", ha="center", va="center", fontweight="bold")
    ax.text(bx, 8.5, t["lj_res"], fontsize=7.2, color=CRIT)
    fig.savefig(out, dpi=200); plt.close(fig)


def dynamic(t, out):
    fig, ax = _ax(7.2, 2.6)
    for k, (x0, good) in enumerate(((1, True), (37, False))):
        ax.add_patch(Rectangle((x0, 2), 34, 20, fc="white", ec=INK2))
        ax.add_patch(Rectangle((x0 + 2, 15), 30, 3, fc="#555", ec="none")); ax.text(x0 + 17, 19.2, t["dy_wall"], ha="center", fontsize=6.6, color=INK2)
        for i in range(4):
            ax.add_patch(Rectangle((x0 + 4 + i * 6.5, 7), 4.5, 4, fc="#b9c6d8", ec=INK2))
        ax.text(x0 + 17, 4, t["dy_trol"], ha="center", fontsize=6.6, color=INK2)
        if good:
            ax.add_patch(Rectangle((x0 + 3, 6), 28, 6, fc=YELLOW, alpha=0.35, ec="#9a6a00", hatch="///"))
        else:
            ax.add_patch(Rectangle((x0 + 1, 5.5), 32, 14, fc=YELLOW, alpha=0.35, ec="#9a6a00", hatch="///"))
        ax.text(x0 + 17, 23.5, ("✓ " + t["dy_good"]) if good else ("✗ " + t["dy_bad"]), ha="center", fontsize=7.8,
                color=GOOD if good else CRIT, fontweight="bold")
    fig.savefig(out, dpi=200); plt.close(fig)


def remapbox(t, out):
    fig, ax = _ax(7.2, 2.6)
    for k, (x0, good) in enumerate(((1, True), (37, False))):
        ax.add_patch(Rectangle((x0, 2), 34, 18, fc="white", ec=INK2))
        ax.add_patch(Rectangle((x0 + 2, 15), 30, 2.5, fc="#555", ec="none"))
        ax.add_patch(Rectangle((x0 + 2, 4), 30, 2.5, fc="#555", ec="none"))
        ax.add_patch(Rectangle((x0 + 12, 8), 9, 5, fc="#ffd9c7", ec=ORANGE)); ax.text(x0 + 16.5, 10.5, t["rb_chg"], ha="center", fontsize=6.6, color=ORANGE)
        if good:
            ax.add_patch(Rectangle((x0 + 8, 3), 17, 15.5, fc="none", ec=BLUE, lw=2, ls="--"))
            ax.text(x0 + 17, 0.4, t["rb_ok"], ha="center", fontsize=6.6, color=GOOD)
        else:
            ax.add_patch(Rectangle((x0 + 11.3, 7.3), 10.4, 6.4, fc="none", ec=BLUE, lw=2, ls="--"))
            ax.text(x0 + 17, 0.4, t["rb_no"], ha="center", fontsize=6.6, color=CRIT)
        ax.text(x0 + 17, 22, ("✓ " + t["rb_good"]) if good else ("✗ " + t["rb_bad"]), ha="center", fontsize=7.6,
                color=GOOD if good else CRIT, fontweight="bold")
    fig.savefig(out, dpi=200); plt.close(fig)


def split(t, out):
    fig, ax = _ax(7.2, 2.6)
    ax.text(1, 24, t["spl_t"], fontsize=9.5, fontweight="bold")
    ax.text(2, 19.5, t["spl_before"], fontsize=7.4, color=INK2)
    ax.annotate("", (70, 17), (2, 17), arrowprops=dict(arrowstyle="-|>", color=INK2, lw=2.2))
    ax.text(36, 17.8, "s3", fontsize=7.5, ha="center")
    ax.text(2, 11.5, t["spl_after"], fontsize=7.4, color=INK2)
    ax.annotate("", (31, 9), (2, 9), arrowprops=dict(arrowstyle="-|>", color=BLUE, lw=2.4))
    ax.annotate("", (70, 9), (31.5, 9), arrowprops=dict(arrowstyle="-|>", color=AQUA, lw=2.4))
    ax.text(16, 9.8, "s3 (8.5 m)", fontsize=7.5, color=BLUE, ha="center"); ax.text(50, 9.8, t["spl_rest"], fontsize=7.5, color=AQUA, ha="center")
    ax.add_patch(Circle((31, 9), 1.0, fc=CRIT, ec="white")); ax.text(31, 6.3, t["spl_stop"], fontsize=7, color=CRIT, ha="center")
    ax.text(2, 2, t["spl_pos"], fontsize=7.6, color=INK, fontweight="bold")
    fig.savefig(out, dpi=200); plt.close(fig)


def update(t, out):
    fig, ax = _ax(7.2, 2.4)
    ax.text(1, 21.5, t["up_t"], fontsize=9.5, fontweight="bold")
    xs = [(1, "up_mac", PAPER, INK2), (20, "up_gh", "#eef3fb", BLUE), (39, "up_robot", PAPER, INK2), (58, "up_br", "#eef8ee", GOOD)]
    for i, (x, k, fc, ec) in enumerate(xs):
        box(ax, x, 6, 16 if i < 3 else 13, 12, t[k], fc=fc, ec=ec, fs=6.8)
        if i < 3:
            arrow(ax, (x + 16.2, 12), (xs[i + 1][0] - 0.2, 12))
    ax.text(36, 2, "✗ " + t["up_never"], ha="center", fontsize=7.4, color=CRIT, fontweight="bold")
    fig.savefig(out, dpi=200); plt.close(fig)


def traffic(t, out):
    fig, ax = _ax(7.2, 2.9)
    def veh(x, y, col, lab):
        ax.add_patch(FancyBboxPatch((x, y - 1.6), 6, 3.2, boxstyle="round,pad=0,rounding_size=0.5", fc=col, ec=INK))
        ax.text(x + 3, y, lab, ha="center", va="center", fontsize=6.8, color="white", fontweight="bold")
    for y in (21, 8):
        ax.plot([1, 71], [y, y], color=INK2, lw=2.4)
        ax.annotate("", (71, y), (66, y), arrowprops=dict(arrowstyle="-|>", color=INK2, lw=2))
    veh(34, 21, BLUE, "AGV"); veh(22, 21, ORANGE, "AMR")
    ax.text(36, 25.5, "✓ " + t["tf_ok"], ha="center", fontsize=7.6, color=GOOD, fontweight="bold")
    veh(30, 8, ORANGE, "AMR"); veh(19, 8, BLUE, "AGV")
    ax.add_patch(FancyBboxPatch((50, 11.5), 6, 3.2, boxstyle="round,pad=0,rounding_size=0.5", fc=ORANGE, ec=INK))
    ax.text(53, 13.1, "AMR", ha="center", va="center", fontsize=6.8, color="white", fontweight="bold")
    ax.plot([46, 49, 57, 60], [8, 13.1, 13.1, 8], color=AQUA, lw=1.6, ls="--")
    ax.text(53, 16.3, t["tf_side"], ha="center", fontsize=6.8, color=AQUA)
    ax.text(28, 3.0, "✗ " + t["tf_bad"], ha="center", fontsize=7.2, color=CRIT, fontweight="bold")
    ax.text(64, 23, t["tf_dir"], fontsize=6.6, color=INK2)
    fig.savefig(out, dpi=200); plt.close(fig)


def make_all(lang: str, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    t = L[lang]
    out = {}
    for name, fn in (("overview", overview), ("panel", panel), ("modes", modes), ("localise", localise), ("fields", fields),
                     ("startflow", startflow), ("trouble", trouble), ("webpage", webpage), ("stops", stops),
                     ("cycle", cycle), ("remap", remap), ("speed", speed), ("homemarks", homemarks), ("stopflow", stopflow),
                     ("load", load), ("locjump", locjump), ("dynamic", dynamic), ("remapbox", remapbox), ("split", split),
                     ("update", update), ("traffic", traffic)):
        p = os.path.join(outdir, f"{name}.png")
        fn(t, p)
        out[name] = p
    return out


if __name__ == "__main__":
    import sys
    d = os.path.dirname(os.path.abspath(__file__))
    for lang in sys.argv[1:] or ["en"]:
        make_all(lang, os.path.join(d, "fig_" + lang))
