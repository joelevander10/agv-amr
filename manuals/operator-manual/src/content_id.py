"""Manual AMR, Bahasa Indonesia. Nama tombol, halaman dan kode tetap seperti di layar."""

META = {
    "lang": "id",
    "title": "AMR New Gen (AMR QR-01)",
    "subtitle": "Buku Panduan Operasi, Perawatan dan Troubleshooting",
    "edition": "Edisi 2.0 · Desember 2026 · software: AMR SLAM New Gen (profil amr-qr-01, branch amr-slam)",
    "fill_title": "Isi untuk kendaraan ini",
    "fill": [("Alamat halaman web", "http://______________________:5001"), ("Jaringan Wi-Fi", ""),
             ("Engineer / kontak", ""), ("Telepon", ""), ("Peta yang dipakai (map id, revisi)", ""),
             ("Beban maksimum (setelah tes beban, Bab 9)", "__________ kg")],
    "contents": "Daftar isi",
    "part": "Bagian",
    "page": "hal.",
    "footer": "AMR New Gen - Panduan Operasi, Perawatan dan Troubleshooting",
    "chapter": "Bab",
    "who_title": "Siapa membaca apa",
    "who": [("Bagian 1 - Operasi", "Semua orang yang bekerja dengan AMR"), ("Bagian 2 - Perawatan dan troubleshooting", "Teknisi, kepala shift"),
            ("Bagian 3 - Tugas engineer", "Engineer (perlu PIN engineer)")],
}

B = []
A = B.append

# ---------------------------------------------------------------- pendahuluan
A(("h1", "Keselamatan dulu", False))
A(("p", "AMR (autonomous mobile robot) berjalan sendiri mengikuti route yang dibuat di atas peta. AMR melihat sekelilingnya dengan "
        "laser scanner safety di depan, lalu melambat atau berhenti kalau ada orang atau benda. Walau begitu, AMR tetap mesin yang berat. "
        "Baca halaman ini sebelum bekerja dengan AMR."))
A(("warn", "<b>Tombol E-stop merah adalah stop yang sesungguhnya.</b> Ketahui letaknya sebelum AMR bergerak. Menekannya langsung "
           "memutus motor dan mengaktifkan rem."))
A(("bul", [
    "Jangan berada di jalur AMR yang sedang bergerak, dan jangan pernah menaikinya.",
    "Scanner hanya melihat ke <b>depan</b>. Saat AMR mundur (langkah mundur pendek di beberapa route), AMR tidak melihat ke belakang.",
    "Pada 0,7 m/s AMR butuh sekitar <b>0,6 m untuk berhenti</b>. Jangan melangkah ke depannya di saat terakhir.",
    "AMR yang berhenti bisa <b>jalan lagi sendiri</b>: setelah benda keluar dari field scanner, setelah AMR menemukan posisinya lagi, "
    "atau setelah peringatan 2 detik waktu seseorang menekan START. AMR tidak punya klakson - perhatikan AMR.",
    "Sebelum tangan mendekati roda, tekan E-stop.",
    "Beban harus di tengah, rendah dan diikat. Jangan membawa lebih dari beban maksimum yang tertulis di sampul (Bab 6).",
    "<b>Push mode</b> (rem dilepas) hanya di lantai datar: AMR menggelinding bebas.",
    "Jangan memutus power utama saat AMR berjalan (lihat Bab 8, Akhir shift).",
    "Hanya orang yang sudah dilatih yang boleh mengubah peta, route atau setting (Bagian 3).",
]))
A(("h2", "Istilah di buku ini"))
A(("table", ["Istilah", "Arti"], [
    ["Peta (map)", "Gambar lantai milik AMR (dinding, mesin, rak), dibuat dengan menjalankan AMR mengelilingi area sekali. Setiap perubahan membuat <b>revisi</b> baru (rev 1, rev 2, ...)."],
    ["Route", "Jalur yang digambar di peta: lurus, belokan, putar di tempat, titik tunggu."],
    ["Mission (misi)", "Route yang siap dijalankan di satu revisi peta. Operator memuat dan menjalankan misi."],
    ["Homepost", "Titik awal route, ditandai di lantai. AMR mulai dan berakhir di sini."],
    ["POS 1-4", "Empat titik berhenti (stasiun). Tiap route POS berjalan dari homepost ke titik berhentinya lalu kembali."],
    ["Lokalisasi", "AMR mengetahui posisinya di peta. Harus <b>READY</b> sebelum misi bisa dijalankan."],
    ["MANUAL / AUTO", "MANUAL: AMR dijalankan dengan tangan. AUTO: misi yang menjalankan AMR."],
    ["Titik stop / Wait", "Tempat di route di mana AMR berhenti dan menunggu sampai seseorang menekan Continue atau START."],
    ["Peta start-up", "Peta yang dinyalakan AMR sendiri setelah dinyalakan (diatur oleh engineer)."],
    ["Cycle time", "Lama satu perjalanan: homepost → titik stop → homepost. Tampil di halaman Run."],
    ["E-stop", "Tombol berhenti darurat (merah)."],
], [0.22, 0.78]))

# ---------------------------------------------------------------- BAGIAN 1
A(("part", "1", "Operasi", "Untuk semua orang yang bekerja dengan AMR"))

A(("h1", "Mengenal AMR", True))
A(("fig", "overview", "Bagian utama (skema tampak atas). E-stop ada di depan; letak tombol lain dan caster hanya ilustrasi.", 0.95))
A(("table", ["", ""], [
    ["Ukuran", "Panjang 1,18 m × lebar 0,675 m"],
    ["Penggerak", "Dua roda penggerak (kiri dan kanan) dengan encoder; caster menahan sisanya"],
    ["Kecepatan saat misi", "0,70 m/s di lurusan, 0,40 m/s di belokan (tiap belokan bisa punya kecepatan sendiri), lebih pelan di slow zone; 1,5 m terakhir masuk homepost 0,25 m/s"],
    ["Beban", "Dibawa di meja atas. Maksimum: sesuai yang tertulis di sampul setelah tes beban (Bab 6 dan 9)"],
    ["Kecepatan manual", "0,10-0,40 m/s dari halaman web, 0,50 m/s dari keypad USB"],
    ["Sensor", "Laser scanner safety SICK nanoScan3 (depan), encoder roda, giroskop (IMU)"],
    ["Kontrol", "PC industri; halaman web di tablet, HP atau laptop lewat Wi-Fi; tombol START / STOP; E-stop; keypad USB"],
    ["Navigasi", "Peta laser (SLAM). Tidak perlu pita atau kode QR di lantai"],
], [0.28, 0.72], False))

A(("h1", "Tombol, keypad dan halaman web", True))
A(("fig", "panel", "Tombol panel dan keypad USB.", 1.0))
A(("h2", "Tombol panel"))
A(("table", ["Tombol", "Saat MANUAL", "Saat AUTO"], [
    ["<b>START</b> (hijau)", "Pindah ke AUTO. Tidak ada yang bergerak. Misi terakhir dimuat otomatis.", "Menjalankan misi yang dimuat, atau melanjutkan misi yang berhenti."],
    ["<b>STOP</b>", "Acknowledge (reset) fault misi.", "Kembali ke MANUAL. Misi yang berjalan dibatalkan."],
    ["<b>E-stop</b> (merah)", "Motor mati, rem aktif.", "Motor mati, rem aktif. Misi ditahan (BLOCKED). Lepas E-stop, lalu tekan START untuk melanjutkan."],
], [0.18, 0.37, 0.45]))
A(("note", "<b>Setelah E-stop tidak ada tombol reset di AMR ini.</b> Melepas (memutar) E-stop sudah cukup. Beberapa teks di layar "
           "berbunyi \"press the blue Reset button on the cabinet\" - teks itu untuk kendaraan lain; abaikan. Saat misi, tekan START untuk "
           "melanjutkan."))
A(("bul", [
    "Setelah dinyalakan, AMR selalu dalam mode <b>MANUAL</b>.",
    "Tombol yang sudah ditekan waktu power dinyalakan tidak berfungsi sampai dilepas dan ditekan lagi.",
    "Halaman web tidak pernah menjalankan misi sendiri. Gerakan butuh START di panel/keypad, tombol POS, atau tombol jog yang ditahan.",
]))
A(("h2", "Keypad USB"))
A(("p", "Keypad wireless bekerja seperti panel. Dongle-nya dicolok ke PC AMR dan terdeteksi otomatis."))
A(("table", ["Tombol", "Fungsi"], [
    ["W / ↑, S / ↓", "Maju / mundur selama ditahan (hanya MANUAL)"],
    ["A / ←, D / →", "Putar di tempat kiri / kanan selama ditahan (hanya MANUAL). W+A, W+D ... untuk belok"],
    ["G", "= tombol START"],
    ["ENTER", "= tombol STOP"],
    ["Q", "Ganti MANUAL ⇄ AUTO"],
    ["E", "Stop keypad (terkunci). ENTER melepasnya. <b>Ini stop software, bukan E-stop safety.</b>"],
    ["F1 ... F4", "Ke POS 1 ... POS 4 (saat AUTO, AMR di homepost, tidak ada misi berjalan). F5 dan F6 tidak berfungsi"],
], [0.2, 0.8]))
A(("h2", "Halaman web"))
A(("p", "Buka alamat yang tertulis di sampul (port 5001) di browser tablet, HP atau laptop yang tersambung ke Wi-Fi AMR. "
        "Tampilan operator punya empat halaman:"))
A(("table", ["Halaman", "Untuk apa"], [
    ["<b>Home</b>", "Satu baris kondisi AMR, kecepatan, dan satu kalimat apa yang harus dilakukan. Pause, Abort, Return to idle, Recover."],
    ["<b>Run</b>", "Pilih peta, set posisi AMR, muat misi, tombol POS, Continue, Pause, Abort, Ack fault. Peta mengikuti AMR."],
    ["<b>Manual</b>", "Jalan manual dengan jog pad; push mode (rem off / on)."],
    ["<b>Alarms</b>", "Apa yang menahan kendaraan sekarang (\"Standing now\"), riwayat kejadian, kehilangan lokalisasi, Save report."],
], [0.18, 0.82]))
A(("fig", "webpage", "Tata letak halaman Run.", 1.0))
A(("h2", "Halaman Home"))
A(("p", "Halaman Home adalah halaman pertama setelah alamat dibuka. Halaman ini menulis kondisi AMR dalam satu kata, dan dalam satu kalimat "
        "apa yang harus dilakukan. Nomor di gambar dijelaskan di tabel di bawah setiap gambar."))
A(("shot", "ui_home", "Halaman Home saat misi sudah dimuat (contoh layar).", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>Tile status</b> (sama di setiap halaman): Mode, Selector, Drives, Command, Scanner, Lokalisasi, Run, Wheels"],
    ["2", "<b>Job</b>: misi yang dimuat atau sedang berjalan"],
    ["3", "Kondisi dalam satu kata: <b>READY</b>, <b>RUNNING</b>, <b>STOPPED (needs you)</b> ..."],
    ["4", "<b>Kecepatan</b> AMR sekarang"],
    ["5", "Apa yang terjadi, dan <b>satu kalimat apa yang harus dilakukan</b>"],
    ["6", "Tombol: Pause, Abort, Return to idle, Recover (hanya yang masuk akal saat itu yang muncul)"],
    ["7", "<b>Op / Eng</b>: pindah tampilan operator dan engineer (engineer perlu PIN)"],
    ["8", "<b>↻</b> reload halaman (setelah update software: Ctrl+Shift+R)"],
], [0.08, 0.92]))
A(("shot", "ui_home_fault", "Saat AMR membutuhkan Anda: halaman Home menulis apa yang terjadi dan apa yang harus ditekan.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>STOPPED (needs you)</b>: AMR tidak akan lanjut sendiri"],
    ["2", "Alasannya, dan apa yang harus dilakukan (di sini: tekan Acknowledge di halaman Run)"],
    ["3", "Tombol untuk kasus ini: <b>Acknowledge</b>, Return to idle, Recover"],
    ["4", "Tile Run di kolom status menjadi merah (FAULT)"],
], [0.08, 0.92]))
A(("h2", "Tile status (sisi kiri setiap halaman)"))
A(("table", ["Tile", "Normal", "Arti / kalau tidak normal"], [
    ["Mode", "IDLE (tanpa peta), NAVIGATION (peta dipakai), MAPPING", "FAULT atau banner merah: lihat halaman Alarms"],
    ["Selector", "MANUAL atau AUTO", "STALE / INVALID: modul I/O panel tidak menjawab (Bab 10)"],
    ["Drives", "ARMED saat MANUAL dan saat misi berjalan; OFF saat AUTO tanpa misi (standby, rem ditahan)",
     "OFF \"push mode\": rem dilepas - halaman Manual, Brakes ON. Merah: E-stop atau fault driver"],
    ["Command", "none, atau siapa yang menjalankan (manual, follow ...)", ""],
    ["Scanner", "CLEAR", "WARNING (setengah kecepatan) atau PROTECT (berhenti): ada benda di depan"],
    ["Localis.", "READY", "CHECKING (menunggu Confirm), LOST (posisi hilang)"],
    ["Run", "READY, EXECUTING, DONE", "BLOCKED, WAITING, FAULT: lihat Bab 7"],
    ["Wheels", "Kecepatan perintah kiri / kanan", ""],
], [0.14, 0.4, 0.46]))
A(("fig", "modes", "Mode kendaraan (kiri) dan status misi (kanan).", 1.0))

A(("h1", "Awal shift", True))
A(("fig", "startflow", "Dari menyalakan sampai misi pertama.", 1.0))
A(("steps", [
    "Periksa sekeliling AMR: tidak ada barang di atas yang bisa jatuh, tidak ada apa-apa di bawah roda, jendela scanner bersih, area aman.",
    "Lepas E-stop. Nyalakan AMR. Tunggu sekitar satu menit sampai software siap.",
    "Buka halaman web. <b>Home</b> harus menunjukkan: Mode <b>IDLE</b> atau NAVIGATION, tidak ada banner merah, Selector <b>MANUAL</b>, Drives <b>ARMED</b>.",
    "Jangan sentuh atau dorong AMR beberapa detik setelah menyala: giroskop mengkalibrasi diri selama AMR diam.",
    "Kalau halaman Home menulis <b>\"The vehicle lost power last time\"</b> (UNCLEAN_SHUTDOWN): matikan lalu nyalakan lagi power driver motor "
    "(tanya teknisi di mana saklarnya) sebelum misi pertama.",
    "<b>Peta start-up:</b> kalau engineer sudah mengaturnya, Mode berubah menjadi <b>NAVIGATION</b> sendiri beberapa detik setelah AMR siap "
    "(Alarms: \"The start-up map was switched on\"). Tidak perlu memilih peta. Kalau Mode tetap IDLE, pilih sendiri (Bab 5).",
    "Lanjut ke Bab 5 (posisi) dan Bab 6 (menjalankan misi). Posisi selalu harus di-set, juga dengan peta start-up.",
]))
A(("tip", "Cek harian 1 menit: E-stop menghentikan motor; START pindah ke AUTO dan STOP kembali ke MANUAL; LED scanner hijau kalau "
          "tidak ada apa-apa di depan. Catat masalah di logbook."))

A(("h1", "Menjalankan secara manual", True))
A(("bul", [
    "AMR harus dalam mode <b>MANUAL</b> (tekan STOP kalau tile Selector menunjukkan AUTO).",
    "<b>Halaman web</b> (halaman Manual, Run atau Maps): tahan tombol jog pad atau tombol W/A/S/D / panah. Dilepas = AMR berhenti. "
    "Pilih 0,10-0,40 m/s. Pindah tab browser juga menghentikan AMR.",
    "<b>Keypad USB</b>: tahan W/A/S/D atau panah; 0,50 m/s. Lepas semua tombol untuk berhenti.",
    "Field scanner tidak memperlambat jalan manual, tetapi output safety scanner tetap menghentikan motor. Kalau tombol terus ditahan "
    "saat AMR dihentikan, roda melaporkan \"stalled\" setelah 2 detik - lepas tombol dan panggil teknisi untuk menghapusnya.",
]))
A(("h2", "Push mode (mendorong AMR dengan rem dilepas)"))
A(("steps", [
    "MANUAL, tidak ada misi berjalan. Di halaman <b>Manual</b> tekan <b>Brakes OFF (push)</b>. Tile Drives menunjukkan OFF · push mode.",
    "Dorong AMR pelan-pelan. Hanya di lantai datar - AMR menggelinding bebas.",
    "Tekan <b>Brakes ON (drive)</b> setelah selesai. AMR tidak bisa dijalankan sebelum itu.",
]))
A(("shot", "ui_manual", "Halaman Manual.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>Jog pad</b>: tahan tombol untuk jalan (FWD, REV, LEFT, RIGHT, belok). Lepas = berhenti. Keyboard: panah atau W/A/S/D, Space = stop"],
    ["2", "Kondisi kendaraan: mode, apakah jalan manual diizinkan (MANUAL YES), siapa yang menjalankan"],
    ["3", "<b>Brakes OFF (push)</b>: lepas rem untuk mendorong AMR dengan tangan"],
    ["4", "<b>Brakes ON (drive)</b>: rem aktif lagi - perlu sebelum AMR bisa jalan lagi"],
], [0.08, 0.92]))

A(("h1", "Memberi tahu posisi AMR (lokalisasi)", True))
A(("p", "Setelah AMR dinyalakan, atau setelah posisinya hilang, AMR harus diberi tahu posisinya di peta. Misi hanya bisa mulai kalau "
        "Lokalisasi <b>READY</b>."))
A(("steps", [
    "Halaman <b>Run</b>, tab <b>Map & pose</b>. Kalau tile Active map bukan peta yang dipakai: pilih di <b>View / activate</b> lalu tekan "
    "<b>Use this map on the vehicle</b> (hanya saat AMR diam). Mode menjadi NAVIGATION.",
    "Cara termudah: parkir AMR tepat di tanda homepost di lantai, menghadap arah yang sama dengan tanda, lalu tekan <b>Initial pose = route start</b> "
    "(untuk misi yang dipilih di tab Mission) atau <b>Initial pose = survey mark</b>.",
    "Cara lain: tekan <b>Set initial pose on map</b>, tekan di peta posisi AMR yang sebenarnya, tarik ke arah hadap AMR, lepas.",
    "Lokalisasi menunjukkan CHECKING. Lihat peta: titik merah scanner harus tepat di dinding hitam (gambar di bawah). Kalau tidak, set posisi lagi.",
    "Kalau <b>Can confirm</b> menunjukkan YES dan titik-titik tepat di dinding, tekan <b>Confirm: scans align</b>. Lokalisasi menjadi <b>READY</b>.",
]))
A(("fig", "localise", "Cek sebelum confirm: titik scanner harus tepat di dinding peta.", 0.95))
A(("tip", "Kalau Can confirm tetap NO, jalankan AMR sekitar setengah meter maju-mundur dan putar sedikit di mode MANUAL - ini membantu AMR menemukan posisinya."))
A(("h2", "Di layar"))
A(("shot", "ui_pose", "Halaman Run, tab Map & pose: pilih dan nyalakan peta.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>Active</b>: peta yang dipakai AMR sekarang (NO MAP = belum ada; pilih satu)"],
    ["2", "<b>View / activate</b>: pilih revisi peta. Memilih hanya mengubah gambar"],
    ["3", "<b>Use this map on the vehicle</b>: AMR memakai peta itu (AMR harus diam)"],
    ["4", "<b>Make default at start-up</b> / <b>No default</b>: peta yang dinyalakan sendiri setelah power-on"],
    ["5", "Tiga langkah: 1 Map, 2 Position, 3 Check. Tanda centang muncul kalau langkahnya selesai"],
    ["6", "Peta: AMR (garis luar dan panah), route, titik merah scanner"],
], [0.08, 0.92]))
A(("shot", "ui_loc", "Halaman Run, tab Map & pose, lebih ke bawah: set dan konfirmasi posisi.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>Set initial pose on map</b>: lalu tekan di peta posisi AMR dan tarik ke arah hadapnya"],
    ["2", "<b>Initial pose = survey mark</b> / <b>= route start</b>: kalau AMR tepat di tanda lantai itu"],
    ["3", "<b>Confirm: scans align</b>: hanya kalau titik merah tepat di dinding. Lokalisasi menjadi READY"],
], [0.08, 0.92]))

A(("h2", "Parkir tepat di homepost"))
A(("p", "Homepost route adalah start pose yang digambar di peta, bukan tempat AMR berdiri. START menerima AMR sampai "
        "<b>0,20 m dan 10°</b> menyimpang, tetapi setiap sentimeter terlihat: AMR membuat huruf S kecil di meter pertama, dan satu loop berakhir "
        "di homepost yang digambar, bukan di tempat AMR mulai."))
A(("fig", "homemarks", "Tanda lantai untuk homepost: tanda sudut L dan garis samping di sekitar garis luar AMR.", 0.95))
A(("bul", [
    "Tandai <b>garis luar</b> AMR di lantai (dua tanda sudut L dan satu garis di satu sisi), bukan hanya satu titik. Parkir di dalam tanda itu.",
    "Pakai <b>Initial pose = route start</b> hanya kalau AMR tepat di atas tanda.",
    "Ringkasan run (halaman Alarms, <b>RUN_SUMMARY</b>) menulis seberapa jauh AMR mulai dari route start dan seberapa jauh berhenti terakhirnya "
    "dari akhir route, dalam mm ke depan / ke kiri. Bab 12 menjelaskan arti angkanya.",
]))

A(("h1", "Menjalankan misi", True))
A(("h2", "Cara cepat: tombol POS"))
A(("steps", [
    "Lokalisasi READY, AMR di homepost (dalam 20 cm dan 10°), area aman.",
    "Tekan START sekali (atau Q di keypad): Selector menunjukkan AUTO.",
    "Tekan <b>Go to POS n</b> di halaman Run (tab Mission) atau F1-F4 di keypad. Setelah peringatan 2 detik AMR berjalan ke POS tersebut.",
    "Di POS misi <b>menunggu</b> (status Run WAITING, dengan nama titik tunggunya). Kerjakan tugasnya (muat / bongkar), menjauh, lalu tekan "
    "<b>Continue</b> (halaman Run) atau <b>START</b>. AMR kembali ke homepost.",
]))
A(("h2", "Misi apa saja"))
A(("steps", [
    "Lokalisasi READY. Taruh AMR di homepost route (dalam <b>0,20 m dan 10°</b>).",
    "Hanya pertama kali, atau untuk ganti misi: di tab Mission pilih misi lalu tekan <b>Load (READY)</b>. Setelah itu misi terakhir "
    "dimuat otomatis setiap kali AMR masuk AUTO tanpa misi yang dimuat.",
    "Pastikan area aman dan tetap dekat dengan E-stop.",
    "Tekan <b>START</b>: Selector AUTO; status Run menunjukkan READY (\"loaded by itself ... press START to run it\").",
    "Tekan <b>START</b> lagi: status Run EXECUTING. Selama 2 detik tidak ada yang bergerak (peringatan; driver dinyalakan), lalu AMR berjalan.",
    "Di akhir: status Run <b>DONE</b>. Untuk menjalankan lagi tekan START lagi (masih AUTO).",
]))
A(("shot", "ui_mission", "Halaman Run, tab Mission: tombol POS, misi, status.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>Go to POS 1-4</b>: sekali tekan memuat misi POS dan menjalankannya (AUTO, AMR di homepost, peringatan 2 detik)"],
    ["2", "Daftar <b>Mission</b>: misi di peta yang aktif"],
    ["3", "<b>Load (READY)</b>: memuat misi yang dipilih; START di panel menjalankannya"],
    ["4", "<b>Status run</b>: READY / EXECUTING / WAITING / BLOCKED / FAULT, run, langkah, seberapa jauh dari jalur"],
    ["5", "<b>Continue</b>: melepas titik tunggu (sama dengan START)"],
    ["6", "<b>Pause</b>, <b>Abort</b>, <b>Ack fault</b>: selalu di bawah"],
    ["7", "Peta mengikuti AMR (FOLLOW): route, AMR, titik scanner"],
], [0.08, 0.92]))
A(("fig", "fields", "Saat berjalan, scanner memperlambat dan menghentikan AMR kalau ada sesuatu di depan.", 0.95))
A(("h2", "Selama misi berjalan"))
A(("table", ["Anda ingin ...", "Lakukan"], [
    ["Berhenti sekarang (misi selesai)", "Tekan STOP (AMR ke MANUAL) atau Abort di halaman web"],
    ["Berhenti darurat", "Tekan E-stop. Untuk lanjut: lepas, tekan START"],
    ["Menahan dan lanjut nanti", "Pause (web). Untuk lanjut: Prepare resume, lalu START"],
    ["Lanjut setelah titik tunggu", "Continue (halaman Run) atau START"],
    ["Melanjutkan misi yang di-abort atau fault", "Halaman Run, tab Mission: <b>Continue route from here</b>, lalu START (Bab 7)"],
], [0.4, 0.6]))
A(("note", "Peta di halaman Run menjaga AMR tetap di tengah (FOLLOW menyala). Geser peta untuk melihat tempat lain; tekan FOLLOW untuk kembali."))
A(("h2", "Melambat dan pulang ke homepost"))
A(("bul", [
    "Sebelum setiap stop (titik tunggu, akhir route) AMR mengerem pelan sendiri. Dari 0,70 m/s mulai sekitar 1,2 m sebelum titik stop.",
    "Pada <b>putaran terakhir</b> sebuah run, <b>1,5 m terakhir masuk homepost</b> berjalan <b>0,25 m/s</b>, supaya berhenti tepat di tanda. "
    "Putaran yang lanjut mengelilingi loop tidak melambat di sana.",
    "Slow zone yang digambar engineer (pintu, persimpangan, titik stop) memperlambat AMR dengan cara yang sama, di setiap putaran.",
]))
A(("fig", "speed", "Kecepatan menuju titik stop: biru = sebelum titik tunggu, oranye = masuk homepost di akhir run.", 1.0))
A(("h2", "Cycle time"))
A(("fig", "cycle", "Apa yang diukur ketiga angka. Peringatan 2 detik setelah START tidak dihitung; peringatan setelah Continue dihitung sebagai waktu di titik stop.", 1.0))
A(("p", "Halaman Run, tab <b>Mission</b>, bagian <b>Cycle time</b>. Setiap run diukur otomatis; tidak ada yang perlu dinyalakan."))
A(("table", ["Angka", "Dari → sampai"], [
    ["<b>HP → stop</b>", "AMR keluar homepost → berdiri di titik stop (WAITING). Berhenti di jalan (field scanner, E-stop, Pause) ikut dihitung, dan juga ditampilkan sebagai <b>held</b>."],
    ["<b>At stop</b>", "Tiba di titik stop → jalan lagi (pekerjaan, Continue / START dan peringatan 2 detik)."],
    ["<b>Stop → HP</b>", "Jalan lagi → route DONE di homepost."],
    ["<b>Total</b> (Last cycle)", "Keluar homepost → DONE."],
], [0.22, 0.78]))
A(("bul", [
    "<b>Now</b> berjalan langsung selama route jalan: bagian mana, berapa lama, dan cycle sejauh ini.",
    "<b>Average per route</b>: per route POS, dari 50 cycle selesai terbaru. Tahan jari atau mouse di sebuah waktu untuk melihat yang terbaik dan terburuk.",
    "<b>Last cycles</b>: 20 terbaru. Tahan di satu baris untuk melihat setiap bagian cycle itu.",
    "Cycle yang berakhir FAULT atau Abort ditampilkan dengan kata itu dan <b>tidak</b> masuk rata-rata.",
    "<b>Download CSV</b>: semua cycle yang tersimpan di AMR, satu baris per cycle, untuk spreadsheet. Tetap ada setelah restart.",
]))
A(("shot", "ui_cycle", "Bagian Cycle time (angka contoh). Kiri: cycle langsung dan terakhir serta rata-rata; kanan: cycle terakhir dan download CSV.", 0.85))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1 (kiri)", "<b>Now</b> (langsung), <b>HP → stop</b>, <b>At stop</b>, <b>Stop → HP</b>, <b>Last cycle</b>"],
    ["2 (kiri)", "<b>Average per route</b>: rata-rata tiap bagian; tahan di sebuah waktu untuk terbaik / terburuk"],
    ["1 (kanan)", "<b>Last cycles</b>: jam mulai, route, tiga bagian, total. Baris merah berakhir FAULT / Abort"],
    ["2 (kanan)", "<b>Download CSV</b>: semua cycle untuk Excel"],
], [0.14, 0.86]))
A(("h2", "Membawa beban"))
A(("fig", "load", None, 1.0))
A(("bul", [
    "Taruh beban di <b>tengah</b> meja, se<b>rendah</b> mungkin, dan ikat: AMR bisa berhenti mendadak (E-stop, scanner).",
    "Jangan pernah lebih dari <b>beban maksimum</b> yang tertulis di sampul. Sebelum tes beban selesai (Bab 9), hanya berat yang sudah dicoba "
    "(30-50 kg pada Desember 2026) yang diketahui aman.",
    "Tanda beban terlalu berat: roda selip saat mulai, putar di tempat fault (\"turn centre drifted\"), berhenti lebih jauh dari biasanya, "
    "offset homepost makin besar, atau driver melaporkan \"stalled\". Berhenti dan beri tahu engineer.",
]))

A(("h1", "Saat AMR berhenti", True))
A(("p", "Baca <b>status Run</b> dan baris di bawahnya di halaman Run. Halaman Home juga menulis dalam satu kalimat apa yang harus dilakukan."))
A(("fig", "stopflow", "Lihat dulu status Run; setiap status punya cara lanjutnya sendiri.", 1.0))
A(("shot", "ui_blocked", "Misi yang tertahan: status Run BLOCKED (1) dan tile Run di kolom status (2). Alasannya tertulis di bawah status.", 0.85))
A(("table", ["Yang terlihat", "Penyebab", "Lakukan"], [
    ["BLOCKED - E-stop", "E-stop ditekan", "Lepas, tekan START"],
    ["BLOCKED - lidar stop", "Ada sesuatu di field merah scanner", "Bersihkan area. AMR lanjut sendiri"],
    ["BLOCKED - path blocked", "Software melihat benda di jalur", "Singkirkan. AMR mencoba lagi sendiri, selama diperlukan"],
    ["BLOCKED - relocalising", "Posisi hilang dan AMR sedang mencarinya lagi (sampai 3 kali per misi)", "Menjauh. AMR lanjut sendiri dalam beberapa detik"],
    ["WAITING", "Titik tunggu di route", "Kerjakan tugasnya, menjauh, Continue atau START"],
    ["Continue refused", "Bukan AUTO, tidak READY, AMR bergeser dari titik tunggu, atau E-stop", "Baca alasannya, perbaiki, tekan Continue lagi"],
    ["FAULT", "Masalah yang tidak bisa diatasi sendiri (lihat alasannya)", "Perbaiki penyebabnya, tekan <b>Ack fault</b> (atau STOP saat MANUAL), lalu <b>Continue route from here</b> + START, atau mulai misi lagi dari homepost"],
    ["FAULT - posisi tidak ditemukan lagi", "Relokalisasi gagal (sering di tempat lantainya berubah)", "Set posisi manual (Bab 5), Confirm, Ack fault, Continue route from here"],
    ["FAULT - turn centre drifted", "Saat putar di tempat AMR bergeser ke samping (lantai licin, benda di bawah roda, troli tergandeng)", "Cek roda dan lantai; Ack fault; Continue"],
    ["FAULT - endpoint missed", "Di akhir gerakan AMR berdiri lebih dari 0,20 m / 8° dari titik akhir langkah - biasanya posisinya dikoreksi tepat saat berhenti", "Ack fault; Continue route from here. Sering di tempat yang sama → engineer mengecek peta di sana (Bab 12)"],
    ["DONE, tetapi di samping tanda homepost", "AMR mulai tidak tepat di tanda, atau peta di homepost lemah", "Lain kali parkir tepat di tanda (Bab 5); beri tahu engineer kalau berulang"],
    ["Lokalisasi LOST", "Posisi hilang di luar misi", "Set posisi lagi (Bab 5)"],
    ["Drives tidak ARMED", "E-stop, push mode masih aktif, atau masalah driver / I/O", "Bab 10"],
], [0.24, 0.36, 0.4]))
A(("h2", "Melanjutkan misi setelah Abort atau FAULT"))
A(("steps", [
    "Setelah FAULT: perbaiki penyebabnya dan tekan <b>Ack fault</b>. Setelah restart: aktifkan peta yang sama dan set posisi (Bab 5).",
    "Tab Mission: kotak <b>Stopped route</b> menunjukkan di mana misi berhenti. Tekan <b>Continue route from here</b>. Tidak ada yang bergerak.",
    "Pastikan AMR dekat dengan jalur tempat berhenti (maksimal 0,30 m di samping jalur, arah dalam 20°). Kalau tidak, jalankan ke sana saat MANUAL.",
    "START (AUTO), START lagi: setelah peringatan 2 detik AMR melanjutkan dari langkah itu.",
]))

A(("h1", "Akhir shift", True))
A(("steps", [
    "Biarkan misi selesai (DONE) atau Abort. Tekan <b>STOP</b> sehingga AMR dalam mode MANUAL.",
    "Halaman Run: <b>Return to idle</b>.",
    "Parkir AMR di tempat parkirnya, di lantai datar.",
    "Matikan PC dengan benar <b>sebelum</b> memutus power utama: tekan singkat tombol power PC (jangan ditahan), dan tunggu sampai PC "
    "mati - atau minta engineer. (Pastikan sekali dengan engineer bahwa tekan singkat melakukan ini di kendaraan Anda.)",
    "Matikan power utama. Isi daya atau ganti baterai sesuai prosedur di lokasi Anda.",
]))
A(("warn", "Memutus power saat software berjalan bisa membuat driver motor tetap memegang perintah terakhirnya dan membuat start berikutnya "
           "lebih lama (\"The vehicle lost power last time\" - matikan lalu nyalakan lagi driver)."))

# ---------------------------------------------------------------- BAGIAN 2
A(("part", "2", "Perawatan dan troubleshooting", "Untuk teknisi dan kepala shift"))

A(("h1", "Perawatan", True))
A(("p", "Jadwal di bawah ini adalah titik awal untuk kendaraan ini. Ikuti petunjuk pabrik untuk baterai, driver motor dan scanner "
        "safety kalau petunjuknya lebih lengkap. Catat setiap pengecekan dan perbaikan di logbook."))
A(("table", ["Kapan", "Cek", "Cara / OK kalau"], [
    ["Setiap shift", "E-stop", "Tekan saat jalan manual pelan: AMR langsung berhenti. Dilepas: Drives ARMED lagi"],
    ["Setiap shift", "Jendela scanner", "Bersihkan dengan kain lembut (tanpa pelarut). Scanner tidak boleh menunjukkan peringatan kotor (contamination)"],
    ["Setiap shift", "Roda dan caster", "Tidak ada yang terlilit, tidak ada sobek atau bagian datar, caster berputar bebas"],
    ["Setiap shift", "Tombol dan keypad", "START → AUTO, STOP → MANUAL; keypad bisa menjalankan saat MANUAL"],
    ["Mingguan", "Tes stop scanner", "Saat AUTO pelan, berjalan masuk ke jalur: setengah kecepatan (kuning) lalu berhenti (merah). Harus berhenti sebelum Anda"],
    ["Mingguan", "Kabel dan konektor", "Kabel encoder, CAN, scanner dan I/O kencang, tidak bergesekan; tidak ada colokan longgar di PC"],
    ["Mingguan", "Kopling encoder", "Kopling antara encoder dan roda kencang, tidak ada main (encoder goyang = jarak salah)"],
    ["Mingguan", "Tanda lantai", "Tanda homepost dan POS masih terlihat dan di tempatnya"],
    ["Mingguan", "Halaman Alarms", "Lihat Localisation losses: tempat yang sama berulang-ulang → peta perlu diperbarui (Bagian 3)"],
    ["Bulanan", "Rem", "Saat MANUAL dan diam, coba dorong AMR: rem menahan"],
    ["Bulanan", "Tes jalan lurus", "Jalankan manual 10 m lurus: tidak menarik ke satu sisi (tile Wheels R − L mendekati 0)"],
    ["Bulanan", "Backup peta", "Engineer: push peta ke GitHub (Bab 17)"],
    ["Bulanan", "Ruang disk", "Tidak ada alarm DISK_LOW. Engineer menghapus report / trash lama bila perlu"],
    ["Bulanan", "Cycle time", "Bandingkan rata-rata dengan bulan lalu (halaman Run). Pelan-pelan naik = lebih banyak tertahan, roda selip atau peta memburuk"],
    ["Setelah tabrakan", "Scanner dan dudukannya", "Scanner tidak bergeser atau longgar; lakukan tes stop scanner sebelum AUTO lagi"],
    ["Setelah listrik mati", "Driver", "Matikan lalu nyalakan driver; cek Home tidak menunjukkan UNCLEAN_SHUTDOWN"],
    ["Saat tata letak lantai berubah", "Peta", "Engineer memperbarui peta (dynamic area atau Re-map area, Bagian 3)"],
], [0.17, 0.22, 0.61]))

A(("h2", "Tes beban (sebelum membawa beban lebih berat)"))
A(("p", "Dilakukan teknisi bersama engineer, setiap kali beban dinaikkan. Pakai karung pasir atau beban uji dan naikkan bertahap, "
        "misalnya <b>100 → 200 → 300 kg</b>. Di setiap tahap:"))
A(("table", ["Cek", "Cara", "OK kalau"], [
    ["Roda selip", "Jalankan 10 m lurus di MANUAL; bandingkan meteran dengan jarak di halaman Run (tile Wheels)", "Selisih di bawah 1 % (10 cm)"],
    ["Putar di tempat", "Route dengan putaran 90° dan 180°, 3 kali", "Tidak ada EXEC_TURN_FAILED, tidak ada \"turn centre drifted\""],
    ["Jarak berhenti", "Dari 0,70 m/s: E-stop, dan kotak di jalur (stop scanner). Ukur jaraknya", "Berhenti sebelum kotak; field merah (sekitar 1,0 m) masih cukup panjang"],
    ["Putaran", "5 putaran penuh route normal", "Tidak ada fault stall / runaway; kehilangan lokalisasi tidak lebih banyak dari tanpa beban"],
    ["Suhu dan baterai", "Raba motor dan driver setelah putaran; baterai setelah satu shift penuh", "Hangat, tidak panas; baterai cukup satu shift"],
    ["Mekanik", "Caster, rangka, meja, suspensi", "Dalam batas beban ratingnya; suspensi penggerak tidak mentok"],
], [0.2, 0.5, 0.3]))
A(("note", "Roda penggerak duduk di modul berpegas, jadi tambahan berat sebagian besar jatuh ke caster, bukan ke roda penggerak: AMR menggerakkan "
           "massa lebih besar dengan cengkeraman yang hampir sama. Jadi selip adalah batas pertama yang harus dicek. Tulis maksimum yang sudah diuji di sampul."))

A(("h1", "Troubleshooting", True))
A(("fig", "trouble", None, 1.0))
A(("h2", "Berdasarkan gejala"))
A(("table", ["Gejala", "Kemungkinan penyebab", "Yang dilakukan"], [
    ["Halaman web tidak terbuka", "Tablet tidak di Wi-Fi AMR; AMR mati atau masih start; alamat salah", "Cek Wi-Fi dan alamat di sampul; tunggu 1 menit setelah menyala; reload (tombol ↻ kanan atas)"],
    ["Halaman menunjukkan nilai lama / tile abu-abu (STALE)", "Wi-Fi lemah atau putus", "Mendekat, reload. AMR sendiri tetap bekerja"],
    ["Selector STALE / INVALID", "Modul I/O panel (192.168.1.40) tidak menjawab", "Cek power dan kabel jaringannya. AMR tetap MANUAL dengan rem aktif sampai modul kembali"],
    ["Drives OFF saat MANUAL", "E-stop ditekan, push mode aktif, modul I/O mati, CAN putus", "Lepas E-stop; halaman Manual Brakes ON; cek halaman Alarms"],
    ["Drives FAULT \"stalled\"", "Roda diperintah tapi tidak berputar 2 detik: roda terhalang, scanner stop saat tombol ditahan, driver mati", "Hilangkan penyebab; teknisi menghapus fault (Bab 18)"],
    ["Drives FAULT \"AGAINST the command\"", "Roda berputar ke arah yang salah (kabel atau setting)", "<b>Jangan dijalankan.</b> Panggil engineer"],
    ["Drives FAULT \"encoder feedback lost\" / CAN_DOWN", "Kabel encoder atau adaptor USB-CAN tercabut", "Cek adaptor USB-CAN dan kabel encoder; lalu fault bisa dihapus"],
    ["Scanner SILENT / STALE", "Kabel atau power scanner; jaringan scanner (192.168.3.2)", "AMR masih bisa dijalankan manual; tidak ada misi sampai diperbaiki"],
    ["Berhenti padahal tidak ada apa-apa di depan", "Jendela scanner kotor, pantulan, benda rendah di field", "Bersihkan jendela; cek lantai di depan; panggil engineer kalau berulang di satu tempat"],
    ["Posisi sering hilang di satu tempat", "Lantai di sana berubah (troli, palet, mesin baru)", "Lihat Alarms → Localisation losses → Show on map; engineer menandai dynamic area atau re-map (Bagian 3)"],
    ["Bergoyang kiri-kanan di lurusan", "Sedikit benda tetap yang terlihat (dynamic area); caster aus", "Laporkan tempatnya; engineer memeriksa peta dan caster"],
    ["Start refused \"... from the route start\"", "AMR tidak di homepost (lebih dari 0,20 m / 10°)", "STOP (MANUAL), jalankan ke tanda, START dua kali"],
    ["\"localisation not READY\"", "Posisi belum di-set atau belum dikonfirmasi", "Bab 5"],
    ["Keypad tidak berfungsi", "Dongle tercabut; baterai keypad; E keypad ditekan", "Colok dongle; baterai; tekan ENTER untuk melepas stop keypad"],
    ["Bar merah \"Page error - reload this page\"", "Browser masih menyimpan halaman lama setelah update software", "Reload dengan Ctrl+Shift+R (atau ↻). Kalau tetap, Save report dan panggil engineer"],
    ["Setelah dinyalakan tidak ada peta aktif", "Peta start-up belum diatur, atau tidak bisa dinyalakan (Alarms: DEFAULT_MAP_FAILED)", "Pilih peta, Use this map on the vehicle; engineer: atur peta start-up (Bab 15)"],
    ["Tombol POS ditolak: \"no saved mission for route posN\"", "Route POS itu belum punya misi di revisi peta yang dipakai", "Engineer: Routes → Create mission, atau bawa route ke revisi baru (Bab 15)"],
    ["Fault di tempat yang sama berulang-ulang (LOC_JUMP)", "Peta sudah tidak cocok dengan tempat itu", "Bab 12, \"Tempat di mana AMR selalu fault\""],
    ["Cycle time lebih lama dari biasanya", "Tertahan di jalan (\"held\"), benda di jalur, slow zone, kendaraan lain", "Halaman Run: Last cycles (tahan di barisnya); Alarms pada jam itu"],
    ["Home: \"The vehicle lost power last time\"", "Power diputus saat software berjalan", "Matikan lalu nyalakan lagi driver"],
    ["Home: pesan \"Needs service\"", "Sebagian software berhenti", "Tekan <b>Recover</b> atau <b>Restart</b> di halaman Home sesuai petunjuknya. Tunggu 1 menit"],
], [0.26, 0.37, 0.37]))

A(("h1", "Pesan alarm", True))
A(("shot", "ui_alarms", "Halaman Alarms.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>Standing now</b>: apa yang menahan AMR saat ini, dengan apa yang harus dilakukan"],
    ["2", "<b>What happened</b>: riwayat, terbaru di atas. Baris merah adalah error. Tetap ada setelah restart"],
    ["3", "<b>Localisation losses</b>: setiap posisi hilang atau dikoreksi, dengan kemungkinan penyebab dan <b>Show on map</b>"],
    ["4", "<b>Save report</b>: mengemas log untuk engineer (Bab 13)"],
], [0.08, 0.92]))
A(("p", "Setiap alarm punya kode (misalnya <b>LOC_JUMP</b>). Halaman Alarms menunjukkan kode, judul dan apa yang harus dilakukan. Yang paling sering:"))
A(("table", ["Kode", "Arti", "Lakukan"], [
    ["ESTOP", "E-stop ditekan", "Amankan, lepas E-stop. (Tidak ada tombol Reset di AMR ini)"],
    ["ESTOP_HOLD", "Misi ditahan oleh E-stop", "Area aman, lalu START atau Continue"],
    ["FIELD_PROTECTIVE / FIELD_BLOCKED", "Ada sesuatu di field merah scanner", "Singkirkan; lanjut sendiri"],
    ["FIELD_WARNING", "Ada sesuatu di field kuning: setengah kecepatan", "Tidak perlu apa-apa; kecepatan penuh kembali kalau sudah aman"],
    ["PATH_BLOCKED", "Jalur di depan terhalang", "Bersihkan route; AMR mencoba lagi sendiri"],
    ["RUN_WAITING", "Menunggu di titik tunggu", "Kerjakan tugasnya, Continue atau START"],
    ["CONTINUE_REFUSED", "Continue tidak menjalankan AMR", "Perbaiki sesuai detailnya, Continue lagi"],
    ["LOC_CORRECTED", "Posisi dikoreksi, AMR tetap berjalan", "Tidak perlu apa-apa. Sering di tempat yang sama → lapor engineer"],
    ["LOC_RELOCALIZING / LOC_RELOCALIZED", "Posisi hilang saat misi / ditemukan lagi", "Menjauh; AMR lanjut sendiri"],
    ["LOC_RELOC_FAILED", "Posisi tidak bisa ditemukan lagi", "Set posisi manual, Confirm, Ack fault, Continue route from here"],
    ["LOC_JUMP / LOC_LOST / LOC_SCAN_MISMATCH / LOC_COV_GREW", "Posisi hilang atau tidak yakin", "Set posisi lagi (Bab 5)"],
    ["LOC_NOT_SET / LOC_NOT_CONFIRMED", "Posisi belum diberikan / belum dikonfirmasi", "Bab 5"],
    ["EXEC_OFF_PATH / EXEC_ENDPOINT_MISSED / EXEC_TURN_FAILED / EXEC_OVERSHOOT", "AMR tidak mengikuti route dalam batasnya", "Ack fault; cek halangan atau lantai licin; Continue route from here"],
    ["EXEC_PREREQ_LOST", "Sensor atau panel putus saat misi", "Ack fault, lihat halaman Alarms"],
    ["DRIVES_NOT_READY", "Motor tidak bertenaga", "Lepas E-stop, Brakes ON; saat AUTO tekan START"],
    ["UNCLEAN_SHUTDOWN", "Power diputus terakhir kali", "Matikan lalu nyalakan lagi driver"],
    ["AUTO_LOAD_REFUSED", "Misi terakhir tidak bisa dimuat otomatis (peta lain aktif)", "Muat misi di halaman Run"],
    ["DEST_REFUSED", "Tombol POS tidak menjalankan misi", "Baca detailnya: MANUAL, misi sedang berjalan, tidak di homepost ..."],
    ["SCANNER_SILENT / SCANNER_STALE", "Tidak ada data dari scanner safety", "Hanya jalan manual; panggil engineer"],
    ["PANEL_STALE", "I/O panel tidak menjawab", "Cek modul I/O; panggil engineer"],
    ["DEFAULT_MAP_STARTED", "Peta start-up dinyalakan setelah power-on", "Set posisi (Bab 5)"],
    ["DEFAULT_MAP_FAILED", "Peta start-up tidak bisa dinyalakan (teksnya menulis alasannya)", "Pilih peta di halaman Run, Use this map"],
    ["RUN_SUMMARY", "Misi selesai: waktu, jarak, berhenti, offset awal dan akhir", "Tidak perlu apa-apa; engineer membacanya"],
    ["COSTMAP_CLEARED", "AMR memperbarui gambaran halangan di dekatnya", "Tidak perlu apa-apa"],
    ["CAN_DOWN", "Encoder motor tidak bisa dihubungi", "Cek adaptor USB-CAN; panggil engineer"],
    ["DISK_LOW / DISK_FULL", "Penyimpanan hampir penuh", "Panggil engineer"],
    ["Needs service: ... (BASE_EXITED, SUPERVISOR_DOWN, WEB_DOWN ...)", "Bagian software berhenti", "Recover / Restart di halaman Home; kalau berulang, Save report dan panggil engineer"],
], [0.33, 0.33, 0.34]))
A(("note", "Pesan yang menyebut \"blue Reset button on the cabinet\", \"pendant enable switch\" atau \"safety reset\" berasal dari "
           "tipe kendaraan lain. Di AMR ini: lepas E-stop; saat MANUAL, STOP meng-acknowledge fault."))

A(("h1", "Masalah posisi dan perubahan peta", True))
A(("p", "Setiap kali AMR kehilangan atau mengoreksi posisinya, AMR menulis laporan. <b>Alarms → Localisation losses</b> menampilkannya, "
        "yang terbaru di atas, dengan kemungkinan penyebabnya. <b>Show on map</b> menggambar kejadiannya: titik hijau = scanner di dinding peta, "
        "merah = di benda yang tidak ada di peta, oranye = menembus dinding peta (sesuatu yang dipetakan sudah tidak ada)."))
A(("table", ["Laporan menulis", "Arti", "Siapa / apa"], [
    ["Banyak % \"on things not on the map\"", "Troli, palet, benda baru", "Engineer: tandai area sebagai dynamic, atau re-map kalau bendanya menetap"],
    ["Banyak % \"through mapped walls\"", "Sesuatu yang dipetakan sudah hilang", "Engineer: re-map area itu"],
    ["Koreksi searah jalur, scan cocok", "Drift odometri di lorong panjang - normal kalau kecil", "Tidak perlu apa-apa, kecuali sangat sering"],
    ["Sensor diam (went quiet)", "Kabel atau jaringan sensor itu", "Teknisi: cek kabel sensor tersebut"],
    ["Kecepatan di laporan jauh di atas kecepatan route (0,7 m/s)", "Masalah pengukuran roda, bukan kecepatan sebenarnya", "Engineer: cek encoder (Bab 18)"],
], [0.32, 0.34, 0.34]))
A(("tip", "Catat jam dan tempat saat AMR berhenti atau bergoyang. Engineer bisa menemukannya di laporan."))

A(("h2", "Tempat di mana AMR selalu fault"))
A(("p", "Contoh (Desember 2026): AMR fault berulang-ulang di satu tikungan dengan <b>LOC_JUMP \"localisation corrected by 0.16 m / 4.0°\"</b>, "
        "50 % scan mengenai benda yang tidak ada di peta. Yang terjadi di sana:"))
A(("fig", "locjump", None, 1.0))
A(("steps", [
    "Di lurusan sebelum tikungan scanner hanya melihat sedikit benda melintang lorong; posisi searah lorong pelan-pelan bergeser (di sini 16 cm).",
    "Di tikungan scanner melihat melintang lagi dan mengoreksi pergeseran itu sekaligus.",
    "Koreksi lebih dari <b>0,15 m atau 5°</b> hanya diterima kalau sesudahnya minimal <b>75 %</b> scan tepat di peta (sinar yang masuk "
    "dynamic area tidak dihitung). Di sini hanya 47 % - separuh yang dilihat tidak ada di peta.",
    "Jadi koreksi itu dianggap \"posisi hilang\". AMR berhenti dan mencari posisinya lagi (sampai 3 kali); di tempat yang sama "
    "itu juga gagal, dan run berakhir FAULT.",
]))
A(("p", "Solusinya peta, bukan software: <b>re-map tikungan itu sesuai kondisi sekarang</b> (Bab 15), buat dynamic area hanya menutupi "
        "tempat troli benar-benar berdiri, dan beri scanner sesuatu yang tetap untuk dilihat - 2-3 papan datar (sekitar 30 × 30 cm) di tiang "
        "atau sisi mesin setinggi scanner, lalu re-map sekali lagi supaya papan itu masuk peta. Slow zone (0,25 m/s) melewati tikungan juga membantu."))
A(("h2", "Membaca ringkasan run (offset homepost)"))
A(("table", ["RUN_SUMMARY menunjukkan", "Penyebab", "Solusi"], [
    ["<b>started</b> besar, <b>last stop</b> kecil", "AMR diparkir tidak tepat di tanda, atau tanda lantai tidak di bawah start yang digambar", "Parkir di dalam tanda garis luar; atau tandai ulang lantai di tempat AMR berhenti setelah satu loop"],
    ["<b>last stop</b> besar, selalu hampir sama", "Setiap loop berakhir di samping homepost (mengerem terlambat, langkah terakhir berupa kurva)", "Akhiri route dengan lurusan minimal 1,5 m di garis homepost; engineer bisa menyetel titik tujuannya"],
    ["<b>last stop</b> berbeda-beda", "Roda selip atau peta di homepost lemah", "Cek roda dan beban (Bab 9); usahakan dinding tetap terlihat scanner di homepost"],
    ["Keduanya kecil, tetapi terlihat meleset dari tanda", "Peta di homepost meleset", "Engineer: re-map area homepost"],
], [0.28, 0.38, 0.34]))

A(("h1", "Mengumpulkan bukti untuk engineer", True))
A(("steps", [
    "Secepatnya setelah masalah: halaman <b>Alarms</b> → <b>Save report</b>. Bacakan nama report ke engineer (atau foto).",
    "Catat: jam, tempat di lantai, apa yang dilakukan AMR, apa yang tertulis di layar.",
    "Foto layar dan foto lantai di tempat kejadian sangat membantu.",
    "Kalau bisa, jangan matikan AMR sebelum report disimpan.",
]))

# ---------------------------------------------------------------- BAGIAN 3
A(("part", "3", "Tugas engineer", "Peta, route, update dan backup - perlu PIN engineer"))

A(("h1", "Tampilan engineer", True))
A(("p", "Tekan <b>Op</b> di header halaman dan ketik PIN engineer. Halaman tambahan muncul: <b>Maps</b> dan <b>Routes</b> (di bawah Run), "
        "<b>Monitor</b>, <b>I/O</b>, <b>Params</b>, <b>Blind run</b>. Tekan <b>Eng</b> untuk kembali ke tampilan operator. PIN disimpan di robot "
        "dalam <b>~/.amr/web.json</b>; berikan hanya ke orang yang sudah dilatih. Panduan engineer yang lengkap ada di <b>OPERATE_AMR_QR.md</b> dan "
        "<b>RUNBOOK.md</b> di folder software."))

A(("h1", "Peta", True))
A(("h2", "Membuat peta baru"))
A(("steps", [
    "Tempel tanda panah di lantai (survey mark). Parkir AMR di atasnya, menghadap panah, diam.",
    "Halaman Maps: Map id, deskripsi tanda, <b>New map (start survey)</b>. Mode menjadi MAPPING.",
    "Jalankan pelan-pelan melewati setiap lorong yang akan dipakai route (jog web, keypad, atau push mode). Hindari putaran cepat; kembali melewati area yang sudah dipetakan.",
    "Kembali ke tanda yang sama, arah yang sama, <b>Returned to start</b>. Selisih penutupan (closure) sebaiknya beberapa cm dan 1-2°.",
    "<b>Save map revision</b>.",
]))
A(("shot", "ui_maps", "Halaman Maps saat memetakan (peta langsung bertambah selama AMR berjalan).", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "Status survey: IDLE / MAPPING / RETURN_REVIEW, dan peta yang sedang dibuat"],
    ["2", "<b>Map id</b> (huruf, angka, _ dan -) dan <b>deskripsi tanda awal</b> (di mana panah ditempel)"],
    ["3", "<b>New map (start survey)</b>: mulai memetakan dari tanda"],
    ["4", "<b>Returned to start</b>: tekan saat AMR kembali di tanda, arah sama"],
    ["5", "<b>Closure</b>: seberapa jauh akhir peta dari awalnya - beberapa cm dan 1-2° itu baik"],
    ["6", "<b>Save map revision</b>"],
    ["7", "Peta langsung: abu-abu = sudah terlihat, hijau = AMR, merah = scan sekarang"],
], [0.08, 0.92]))
A(("h2", "Menjaga peta tetap sesuai"))
A(("table", ["Perubahan di lantai", "Tool (Maps → Edit areas)"], [
    ["Benda yang datang dan pergi (troli, palet)", "Kotak <b>Dynamic area</b> - lokalisasi mengabaikannya. Biarkan dinding/mesin tetap di luar kotak"],
    ["Titik noise", "<b>Remove noise</b>"],
    ["Halangan baru yang permanen", "<b>Static obstacle</b>"],
    ["Satu bagian benar-benar berubah (mesin dipindah, rak hilang)", "<b>Re-map area</b>: gambar Re-map box, Continue mapping melewati bagian itu, lalu Preview dan Save di revisi baru"],
    ["Peta miring", "<b>Rotate map</b> dengan reference line di sepanjang dinding panjang"],
    ["Menambah area baru", "<b>Continue mapping</b> dari revisi yang dipakai"],
], [0.4, 0.6]))
A(("p", "Edit areas juga menampilkan <b>Changes seen during runs</b>: merah = ada di peta tapi hilang, kuning = ada sekarang tapi tidak di peta, dengan saran "
        "per area. Setiap simpan (edit, re-map, rotasi) membuat <b>revisi baru</b>; revisi lama tetap seperti semula. Route dan misi terikat "
        "pada revisi persis tempat mereka dicek, jadi harus dibawa ke revisi baru (lihat di bawah)."))
A(("h2", "Dynamic area"))
A(("fig", "dynamic", None, 1.0))
A(("bul", [
    "Gambar kotak kuning tepat di tempat troli, palet atau bin datang dan pergi - jangan di atas dinding, tiang atau mesin.",
    "Sinar scanner yang jatuh di dynamic area tidak dipakai untuk mengecek posisi. Dynamic area terlalu banyak membuat AMR kehilangan pegangan.",
    "Setelah disimpan, lihat halaman Run saat AMR lewat: titik merah harus tetap tepat di dinding yang tetap.",
]))
A(("h2", "Route dan misi ikut ke revisi baru"))
A(("p", "Di bawah <b>Note</b> di Edit areas, kotak <b>Bring routes and missions to the new revision</b> tercentang secara default. Dengan itu, "
        "<b>Save as new revision</b> dan <b>Save re-mapped revision</b> juga:"))
A(("bul", [
    "menyalin versi terbaru setiap route yang digambar di revisi yang diedit ke revisi baru, dan mengeceknya lagi di sana (main route dulu; "
    "route POS otomatis diarahkan ke versi baru main route-nya);",
    "membuat ulang misi untuk setiap route yang punya misi - tombol POS dan F1-F4 langsung bekerja di revisi baru;",
    "menulis setiap route di log (\"pos2 rev3 → rev4 · mission ...\"). Route yang tidak cocok lagi dengan peta baru ditulis <b>NOT brought</b> "
    "beserta alasannya: perbaiki route itu saja di Routes.",
]))
A(("shot", "ui_review", "Maps → Edit areas: dynamic area sudah digambar (kuning), siap disimpan dengan route ikut dibawa.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>Dynamic area</b> / <b>Clear dynamic</b>: lalu tarik kotak di peta"],
    ["2", "<b>Re-map box</b>: kotak untuk Re-map area"],
    ["3", "<b>Pending edits</b>: yang akan disimpan (× menghapus satu)"],
    ["4", "<b>Note</b>: catatan singkat untuk riwayat revisi"],
    ["5", "<b>Bring routes and missions to the new revision</b> (biarkan tercentang)"],
    ["6", "<b>Save as new revision</b>"],
    ["7", "Peta dengan editannya; x / y penunjuk tampil di pojok kiri atas"],
], [0.08, 0.92]))
A(("p", "Setelah <b>rotasi</b> tidak ada yang dibawa (route akan menunjuk ke tempat lain): gambar ulang. Lalu: halaman Run, pilih revisi baru, "
        "<b>Use this map on the vehicle</b>, dan tekan lagi <b>Make default at start-up</b> kalau itu peta start-up."))
A(("h2", "Re-map area, langkah demi langkah"))
A(("fig", "remap", "Re-map area: satu jalan singkat merekam bagian itu sesuai kondisi sekarang; kotak menentukan di mana peta memakainya.", 1.0))
A(("steps", [
    "Pilih saat bagian itu terlihat <b>normal</b> seperti saat produksi. Selector MANUAL, tidak ada route berjalan, lantai bebas dari orang.",
    "<b>Maps</b> → pilih revisi yang dipakai (rev N) → <b>Continue mapping</b>. Jalankan AMR ke survey mark peta, menghadap seperti saat "
    "dipetakan, diam, tekan <b>Continue … (start survey)</b>. (Peta yang dirotasi terlihat miring ke arah lama selama jalan - itu normal.)",
    "Jalankan <b>pelan</b> ke bagian itu; pastikan titik merah tetap di dinding yang dikenal. Lewati bagian itu dua arah kalau bisa, berhenti 3-5 detik "
    "menghadap area abu-abu (belum pernah terlihat), dan teruskan beberapa meter ke dinding yang tidak berubah.",
    "Kembali di survey mark, arah sama: <b>Returned to start</b>. Closure harus beberapa cm; kalau puluhan cm, jangan simpan - ulangi lebih pelan. "
    "<b>Save map revision</b> → rev N+1 (peta lama ditambah scan dari jalan tadi).",
    "Maps → rev N+1 → <b>Edit areas</b>. Di Draw pilih <b>Re-map box</b> dan tarik di atas bagian itu, atau ketik dua sudut (x / y dalam meter) "
    "lalu <b>Add box by numbers</b>. Kotak harus mencapai dinding atau mesin yang <b>tidak</b> berubah.",
    "<b>Preview</b>. OK: centang <b>Show after</b> untuk melihat hasilnya. \"displaced about N cm\": jalannya selip - ulangi langkah 3-4 lebih pelan. "
    "\"not checked\": perbesar kotak supaya mencapai struktur yang tetap.",
    "<b>Save re-mapped revision</b> → rev N+2 (route dan misi ikut dibawa). Perbaiki kotak dynamic di Edit areas kalau perlu.",
    "Halaman Run: pakai rev N+2, Make default at start-up, set posisi, jalankan beberapa putaran dan cek Alarms → Localisation losses.",
]))
A(("fig", "remapbox", "Re-map box harus mencapai dinding yang tidak berubah, kalau tidak Preview tidak bisa mengecek hasil jalan.", 1.0))
A(("shot", "ui_review_remap", "Edit areas, bagian Re-map area.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "Catatan menulis apakah revisi ini punya scan dari jalan tadi (perlu untuk Preview dan Save)"],
    ["2", "<b>x from / to, y from / to</b> (meter): kotak dengan angka"],
    ["3", "<b>Add box by numbers</b> (kotak juga bisa ditarik di peta dengan Re-map box)"],
    ["4", "<b>Preview</b> dan <b>Show after</b>: mengecek kecocokan, menampilkan hasilnya"],
    ["5", "<b>Save re-mapped revision</b>"],
], [0.08, 0.92]))
A(("h2", "Peta start-up"))
A(("bul", [
    "Halaman Run, <b>Map & pose</b>: pilih revisi di View / activate, tekan <b>Make default at start-up</b>. Baris di bawah tombol menulis peta mana yang diatur.",
    "Setelah dinyalakan atau restart, AMR menyalakannya sendiri dalam beberapa detik (seperti Use this map). Kalau tidak bisa (E-stop ditekan selama 2 menit, "
    "revisinya dihapus), Alarms menulis alasannya dan AMR tetap IDLE.",
    "<b>No default</b> kembali ke start dalam IDLE. Setelah setiap revisi baru tekan lagi Make default at start-up di revisi baru.",
    "Posisi tetap harus di-set dan dikonfirmasi setiap kali start.",
]))

A(("h1", "Route, misi dan POS", True))
A(("bul", [
    "Halaman <b>Routes</b>: pilih revisi peta, ketik route id, set start pose (homepost: survey mark, atau <b>Start = AMR here</b>).",
    "Tambahkan langkah: lurus, putar (45/90/180/270), arc (radius ≥ 1 m), mundur pendek, <b>Wait</b> (titik berhenti bernama), <b>Go home</b> (langkah terakhir).",
    "Kecepatan: lurusan 0,70 m/s; belokan 0,40 m/s kecuali belokan punya kotak kecepatan sendiri; slow zone untuk pintu, persimpangan dan jalur pejalan kaki.",
    "<b>Validate</b> (merah = AMR akan menyentuh dinding), <b>Save revision</b>, <b>Create mission from saved revision</b>.",
    "Route POS: gambar main route sekali; untuk setiap POS pakai <b>Branch → Stop point on map</b>; route id pos1 ... pos4 (dipakai tombol POS dan F1-F4). Jumlah POS diatur di profil (panel.destinations).",
    "Hapus peta, route atau misi dengan tombol Remove; tidak ada yang benar-benar terhapus - dipindah ke <b>~/amr_maps/.trash</b>.",
]))
A(("h2", "Halaman Routes"))
A(("shot", "ui_editor", "Halaman Routes: nama route, membuka route tersimpan dan alat menggambar.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>Route id</b>: main, pos1 ... pos4"],
    ["2", "<b>Load saved</b>: buka revisi route tersimpan untuk diubah"],
    ["3", "<b>Start pose</b> / <b>Start = survey mark</b> / <b>Start = AMR here</b>: tempat route (homepost) mulai"],
    ["4", "<b>Straight</b>: klik di peta, atau ketik panjang dalam mm lalu <b>Add</b>; <b>Reverse</b> untuk mundur pendek"],
    ["5", "<b>Slow zone on map</b>: ketik kecepatan, klik A dan B di route"],
    ["6", "<b>Speed waypoint</b> → <b>Split</b>: potong lurusan pada suatu jarak (untuk titik stop dan bagian pelan)"],
], [0.08, 0.92]))
A(("shot", "ui_editor_save", "Halaman Routes, bawah: cek dan simpan.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>Validate</b>: mengecek route terhadap peta (merah = AMR akan menyentuh sesuatu)"],
    ["2", "<b>Save revision</b>: menyimpan route (revisi baru setiap kali)"],
    ["3", "<b>Create mission from saved revision</b>: misi yang dijalankan operator dan tombol POS"],
    ["4", "<b>Result</b>: VALID / INVALID, panjang, putaran, apakah loop tertutup, kecepatan"],
], [0.08, 0.92]))
A(("warn", "Pada 0,70 m/s AMR butuh sekitar 0,6 m untuk berhenti. Pastikan field merah scanner cukup panjang (sekitar 1,0 m, kuning sekitar 1,8 m) "
           "dan uji jarak berhenti terhadap sebuah kotak setiap kali kecepatan atau field diubah."))
A(("h2", "Titik stop (POS 1-4)"))
A(("p", "Setiap POS adalah route sendiri, bernama persis <b>pos1</b> ... <b>pos4</b>: main route dengan satu Wait. Tombol POS dan F1-F4 memuat "
        "misi terbaru dari route id itu di peta yang dipakai. Gambar dulu main route (route id <b>main</b>): start pose, lurusan, arc, "
        "putar, <b>Go home</b> sebagai langkah terakhir; Validate, Save revision. Ada tiga jenis titik stop:"))
A(("fig", "stops", "A berhenti di jalur itu sendiri. B (default) dan C keluar dari jalur, jadi kendaraan lain bisa lewat kalau ada ruang.", 1.0))
A(("h2", "A. Titik stop di jalur"))
A(("steps", [
    "Route perlu satu langkah yang berakhir tepat di titik stop. Buka <b>main</b>; dengan <b>Measure</b> (Snap menyala) klik awal lurusan dan "
    "titik stop: catat jaraknya dalam mm.",
    "<b>Speed waypoint</b>: pilih lurusan itu, ketik mm-nya, split. Lurusan sekarang berakhir di titik stop; sisanya mendapat id kosong berikutnya "
    "(mis. s9). Titik stop kedua di lurusan yang sama: split bagian sisanya, ukur dari awal <b>bagian itu</b>. Catat langkah mana yang berakhir di titik stop mana.",
    "Validate, Save revision (main rev N).",
    "<b>Branch</b>: Main route = main rev N, <b>Leave after</b> = langkah yang berakhir di titik stop, <b>Start branch</b>.",
    "Ketik nama Wait (mis. \"POS 2 - bongkar\", maksimal 40 karakter) lalu tekan <b>Wait</b>.",
    "Biarkan <b>Rejoin after</b> di langkah yang sama, tekan <b>Rejoin main</b>: sisa loop sampai homepost ditambahkan.",
    "Route id <b>pos2</b>, Validate, Save revision, <b>Create mission from saved revision</b>. Ulangi untuk POS lain.",
]))
A(("fig", "split", None, 1.0))
A(("shot", "ui_editor_branch", "Halaman Routes, bagian Branch: alat untuk route POS.", 1.0))
A(("table", ["No.", "Yang ditunjukkan / fungsinya"], [
    ["1", "<b>Main route</b>: main route tersimpan yang menjadi dasar route POS"],
    ["2", "<b>Leave after</b> + <b>Start branch</b>: langkah yang berakhir di tempat cabang mulai (A: titik stop itu sendiri)"],
    ["3", "<b>Rejoin after</b> + <b>Rejoin main</b>: kembali ke main; sisa sampai homepost ditambahkan"],
    ["4", "<b>Stop point on map</b> + cara pergi dan kembali (sideways / turn round / reverse): B dan C sekali klik"],
    ["5", "<b>Rebase on newest main</b>: setelah main diubah"],
], [0.08, 0.92]))
A(("h2", "B. Di samping route, menyamping (default)"))
A(("steps", [
    "<b>Branch</b>: Main route = main. Ketik route id (pos1 ... pos4) dan nama Wait.",
    "Biarkan pilihan cara kembali di <b>sideways: S-curves, keeps its heading (no rotation)</b>.",
    "Tekan <b>Stop point on map</b> dan klik tempat tengah AMR harus berhenti. Peta menampilkan pratinjau kurva S saat mouse digerakkan.",
    "Validate, Save revision, Create mission.",
]))
A(("p", "AMR keluar dari lurusan main dengan kurva S (dua arc dengan radius kolom <b>Arc</b>, minimal 1 m, pada kecepatan arc), jalan lurus "
        "0,40 m, berhenti menghadap arah yang sama dengan main route, dan setelah Continue / START mengambil kurva S kembali ke lurusan yang sama "
        "lebih jauh di depan. Batasnya:"))
A(("table", ["Batas", "Nilai (R 1 m)"], [
    ["Jarak titik stop dari route", "minimal 0,59 m (2R(1 − cos 45°)); lebih besar dengan radius lebih besar"],
    ["Ruang di lurusan main", "sekitar 1,9 m sebelum dan 1,6 m sesudah titik stop (pada 0,7 m ke samping); editor menulis berapa yang kurang"],
    ["Lebih dari 2R dari route", "lurusan tegak lurus route menyambung dua arc 90°"],
], [0.4, 0.6]))
A(("h2", "C. Di samping route dengan putar 90°"))
A(("p", "Pilih <b>back: turn round, forward</b> atau <b>back: reverse (≤ 2 m, rear not scanned)</b> sebelum klik titik stop. AMR "
        "putar 90° dari lurusan main, jalan ke titik itu, menunggu, kembali dan putar ke arah main. Titiknya minimal "
        "0,30 m dari route. Putar di tempat lebih lambat dan butuh cengkeraman - pilih B kalau ada ruang."))
A(("h2", "Melambat sebelum titik stop"))
A(("p", "AMR selalu mengerem pelan sebelum berhenti. Untuk mendekat lebih pelan (berhenti presisi, ada orang di dekatnya), tambahkan bagian pelan "
        "di <b>main</b> sebelum titik stop: <b>Slow zone on map</b> (ketik 0,30, klik A sekitar 2 m sebelum titik stop dan B di titik stop) atau Speed "
        "waypoint dengan kecepatan di daftar langkah. Main melambat di sana setiap putaran. Tambahkan bagian pelan <b>sebelum</b> membuat route POS: "
        "split mengubah langkah mana yang berakhir di titik stop, jadi route POS yang dibuat sebelumnya harus dibuat ulang."))
A(("h2", "Setelah main diubah"))
A(("p", "Simpan main sebagai revisi baru, lalu muat setiap route POS dan tekan <b>Rebase on newest main</b>, Validate, Save revision, Create "
        "mission. Rebase ditolak kalau titik cabang atau langkah rejoin bergeser: buat ulang route POS itu. Usahakan titik stop di luar "
        "jalur AGV (Bab 20)."))

A(("h1", "Update software, restart dan backup", True))
A(("h2", "Update software"))
A(("fig", "update", None, 1.0))
A(("p", "Software disimpan di repository GitHub <b>agv-amr</b>, branch <b>amr-slam</b> (AGV punya branch sendiri di repository yang sama). "
        "Di komputer engineer: commit, lalu <b>Push origin</b> di GitHub Desktop pada branch amr-slam. "
        "<b>Jangan pernah merge main (atau branch kendaraan lain) ke amr-slam</b> - itu program yang berbeda (\"unrelated histories\")."))
A(("code", "sudo systemctl stop amr.service\ncd ~/agv_can && git checkout amr-slam && git pull origin amr-slam\n"
           "cd amr_ws && source /opt/ros/jazzy/setup.bash\n"
           "colcon build --packages-select <paket yang berubah>\nsudo systemctl start amr.service"))
A(("table", ["Yang berubah", "Build"], [
    ["Halaman web (Run, Routes, Maps, cycle time)", "amr_web"],
    ["Cara route berjalan (kecepatan, stop, pengecekan)", "amr_mission"],
    ["Setting launch, peta start-up, supervisor", "amr_bringup"],
    ["Aturan route, cek editor", "amr_navigation"],
    ["Lokalisasi", "amr_localization"],
    ["Driver, encoder, keypad, panel", "amr_base"],
    ["Hanya profil (profiles/amr-qr-01.json)", "tidak perlu - cukup restart"],
], [0.6, 0.4]))
A(("p", "Lalu reload halaman web dengan <b>Ctrl+Shift+R</b> (atau tombol ↻) supaya browser memuat halaman baru; bar merah \"Page error\" "
        "setelah update biasanya berarti halaman lama masih tersimpan."))
A(("h2", "Backup peta (GitHub, repository private amr-maps)"))
A(("code", "cd ~/amr_maps && git add -A && git commit -m \"maps $(date +%F)\" && git push"))
A(("p", "Lakukan setiap ada revisi peta, route atau misi baru. Untuk mengembalikan di PC baru: hentikan service, "
        "<b>git clone</b> repository ke ~/amr_maps."))
A(("h2", "Restart dan log"))
A(("table", ["Tugas", "Perintah / tempat"], [
    ["Status service / log langsung", "systemctl status amr.service · journalctl -u amr.service -f"],
    ["Restart software", "Restart di halaman Home, atau sudo systemctl restart amr.service"],
    ["Log", "~/.amr/logs/base.log (driver, panel), layer.log (peta, navigasi), events.jsonl (riwayat kejadian)"],
    ["Report (Save report)", "~/.amr/reports"],
    ["Laporan kehilangan lokalisasi", "~/.amr/loc_losses"],
    ["Setting kendaraan ini", "~/agv_can/profiles/amr-qr-01.json, ~/agv_can/amr_ws/deploy/amr.env"],
], [0.32, 0.68]))

A(("h1", "Tool dan perbaikan yang berguna", True))
A(("table", ["Masalah", "Tool / perintah"], [
    ["Menghapus fault driver yang terkunci (stalled, encoder lost)", "ros2 service call /drives/ack_fault std_srvs/srv/Trigger"],
    ["Merekam jalan untuk analisis (kirim foldernya ke engineer)", "~/agv_can/tools/run_log.sh, jalankan, Ctrl-C"],
    ["Apakah AMR menarik ke satu sisi?", "python3 ~/agv_can/tools/straight_run.py"],
    ["Apakah panjang peta sudah benar?", "python3 ~/agv_can/tools/map_scale.py"],
    ["Cek roda vs lidar", "python3 ~/agv_can/tools/scan_odom_sync.py"],
    ["Keypad tidak terdeteksi", "ros2 run amr_base qr_keypad --list (service dihentikan)"],
    ["Tes bench I/O, encoder, IMU", "ros2 run amr_base qr_calibrate io | enc | imu (service dihentikan)"],
], [0.45, 0.55]))
A(("p", "Sebelum menjalankan tool secara manual: <b>source ~/agv_can/amr_ws/install/setup.bash</b> dan <b>source ~/agv_can/amr_ws/env/vehicle.sh</b>. "
        "Tool yang menggerakkan motor butuh service dihentikan dan AMR di atas blok atau di area yang aman."))

A(("h1", "Setting kendaraan", True))
A(("p", "Setting AMR ini ada di <b>~/agv_can/profiles/amr-qr-01.json</b> (di repository: profiles/amr-qr-01.json). Ubah di repository lalu "
        "update, atau di robot untuk percobaan; lalu <b>restart</b> service. Nilai di luar batas ditolak saat start dengan alasan di log - AMR "
        "tidak mau start sampai diperbaiki."))
A(("table", ["Setting (qr_base.*)", "Sekarang", "Fungsinya"], [
    ["route_v_mps", "0,70", "Kecepatan setiap lurusan (m/s). Maksimal 95 % dari kecepatan tertinggi motor"],
    ["arc_v_mps", "0,40", "Kecepatan arc dan kurva Go home yang tidak punya kecepatan sendiri; tidak pernah di atas route_v_mps"],
    ["home_slow_m", "1,5", "Meter terakhir masuk homepost berjalan pelan (hanya di akhir run). 0 = mati, maksimal 5"],
    ["home_slow_v_mps", "0,25", "Kecepatan di sana"],
    ["keypad_*", "-", "Keypad USB: perangkat mana, tombolnya"],
], [0.28, 0.12, 0.6]))
A(("table", ["Setting (lainnya)", "Sekarang", "Fungsinya"], [
    ["panel.destinations", "POS 1-4 → pos1 ... pos4", "Tombol POS dan F1-F4: nama dan route id masing-masing"],
    ["Cek start", "0,20 m / 10°", "Seberapa jauh dari route start START masih diterima"],
    ["Cek akhir langkah", "0,20 m / 8°", "Seberapa jauh dari titik akhir langkah AMR boleh berhenti (juga titik tunggu dan Continue route from here)"],
    ["Relokalisasi", "3 per run", "Berapa kali posisi yang hilang dicari lagi sebelum FAULT"],
    ["Cek koreksi posisi", "0,15 m / 5°, cocok 75 %", "Koreksi lebih besar butuh scan cocok dengan peta sesudahnya (Bab 12)"],
    ["Field scanner", "merah ≈ 1,0 m, kuning ≈ 1,8 m", "Diatur di scanner SICK sendiri (Safety Designer); uji setelah kecepatan diubah"],
], [0.28, 0.24, 0.48]))
A(("note", "Batas pengecekan diatur di amr_ws/src/amr_bringup/launch/navigation_layer.launch.py (setting AMR QR) - ubah hanya bersama "
           "engineer software, dan uji setelah setiap perubahan."))

A(("h1", "Berbagi lantai dengan AGV", True))
A(("p", "AMR berbagi lorong dengan AGV magnetic tape, dan tidak ada ruang untuk menyalip. AGV menjaga line produksi tetap jalan, jadi AGV "
        "tidak boleh menunggu AMR. Aturan menggambar route AMR (status Desember 2026: route dan kontrol lalu lintas masih direncanakan):"))
A(("fig", "traffic", None, 1.0))
A(("bul", [
    "<b>Satu arah di mana-mana</b> di bagian yang dipakai bersama, supaya tidak ada yang berhadapan atau harus mundur.",
    "<b>AMR mengalah.</b> AMR hanya bisa menghalangi AGV kalau berada di depannya - di belakang AGV tidak pernah. Jadi AMR masuk bagian "
    "bersama tepat setelah AGV lewat dan keluar sebelum AGV berikutnya menyusul.",
    "<b>Titik stop di luar jalur AGV</b> (titik stop B atau C, Bab 16) kalau ada ruang; berhenti di jalur menahan semua kendaraan di belakangnya.",
    "<b>Bagian bersama sependek mungkin</b>; pakai jalur AMR sendiri kalau ada (lorong bawah).",
    "<b>Penggabungan</b> (tempat AMR masuk ke jalur AGV) adalah tempat berisiko: scanner saling terlihat terlambat. AMR menunggu di jalurnya sendiri, "
    "di luar field scanner AGV.",
    "<b>Fault AMR di bagian bersama menghentikan line</b>: buat lokalisasi di sana sangat baik, dan latih mengeluarkan AMR dengan keypad.",
]))

A(("h1", "Kartu ringkas", True))
A(("table", ["", ""], [
    ["Menjalankan misi", "Posisi READY · AMR di homepost · START (AUTO) · START (jalan)"],
    ["Ke POS", "AUTO · Go to POS n (web) atau F1-F4 · di POS: Continue / START"],
    ["Berhenti sekarang", "STOP (batal, MANUAL) · E-stop (ditahan; lepas + START untuk lanjut)"],
    ["Berhenti karena benda di depan", "Singkirkan - lanjut sendiri"],
    ["WAITING", "Kerjakan tugas, menjauh, Continue / START"],
    ["FAULT", "Baca alasan · perbaiki · Ack fault · Continue route from here · START"],
    ["Posisi hilang", "Halaman Run: set initial pose · cek titik di dinding · Confirm"],
    ["Drives OFF", "E-stop sudah dilepas? push mode mati (Brakes ON)?"],
    ["Masalah aneh", "Alarms → Save report · catat jam dan tempat · panggil engineer"],
    ["Setelah dinyalakan", "Peta start-up menyala sendiri · set posisi · Confirm"],
    ["Cycle time", "Halaman Run → Mission → Cycle time (Now, rata-rata, CSV)"],
    ["Akhir shift", "STOP · Return to idle · parkir · matikan PC · power off"],
], [0.3, 0.7], False))
