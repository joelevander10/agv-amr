"""AMR manual, English. Blocks are rendered by build.py."""

META = {
    "lang": "en",
    "title": "AMR New Gen (AMR QR-01)",
    "subtitle": "Operation, Maintenance and Troubleshooting Manual",
    "edition": "Edition 2.0 · December 2026 · software: AMR SLAM New Gen (profile amr-qr-01, branch amr-slam)",
    "fill_title": "Fill in for this vehicle",
    "fill": [("Web page address", "http://______________________:5001"), ("Wi-Fi network", ""),
             ("Engineer / contact", ""), ("Phone", ""), ("Map in use (map id, revision)", ""),
             ("Maximum load (after the load test, Chapter 9)", "__________ kg")],
    "contents": "Contents",
    "part": "Part",
    "page": "page",
    "footer": "AMR New Gen - Operation, Maintenance and Troubleshooting",
    "chapter": "Chapter",
    "who_title": "Who reads what",
    "who": [("Part 1 - Operating", "Everyone who works with the AMR"), ("Part 2 - Maintenance and troubleshooting", "Technician, shift leader"),
            ("Part 3 - Engineer tasks", "Engineer (needs the engineer PIN)")],
}

B = []
A = B.append

# ---------------------------------------------------------------- intro
A(("h1", "Safety first", False))
A(("p", "The AMR (autonomous mobile robot) drives by itself along routes taught on a map. It sees its surroundings with a "
        "safety laser scanner at the front and slows down or stops for people and objects. It is still a heavy machine. "
        "Read this page before you work with it."))
A(("warn", "<b>The red E-stop button is the real stop.</b> Know where it is before the AMR moves. Pressing it cuts the motors "
           "and holds the brakes at once."))
A(("bul", [
    "Stay out of the path of a moving AMR, and never ride on it.",
    "The scanner only looks <b>forward</b>. When the AMR reverses (short reverse steps in some routes) it does not see behind it.",
    "At 0.7 m/s the AMR needs about <b>0.6 m to stop</b>. Do not step in front of it at the last moment.",
    "A stopped AMR may <b>start again by itself</b>: after something leaves the scanner field, after it found its position again, "
    "or after a 2-second warning when someone presses START. The AMR has no horn - watch it.",
    "Before you put your hands near the wheels, press the E-stop.",
    "A load must be centred, low and tied down. Do not carry more than the maximum load written on the cover (Chapter 6).",
    "<b>Push mode</b> (brakes released) only on a level floor: the AMR rolls freely.",
    "Do not cut the main power while the AMR is driving (see Chapter 8, End of shift).",
    "Only trained people change maps, routes or settings (Part 3).",
]))
A(("h2", "Words used in this book"))
A(("table", ["Word", "Meaning"], [
    ["Map", "The AMR's drawing of the floor (walls, machines, racks), made by driving it around once. Each change makes a new <b>revision</b> (rev 1, rev 2, ...)."],
    ["Route", "A path drawn on the map: straights, curves, turns, wait points."],
    ["Mission", "A route ready to run on one map revision. The operator loads and runs missions."],
    ["Homepost", "The start point of a route, marked on the floor. The AMR starts and ends there."],
    ["POS 1-4", "The four stop points (stations). Each POS route goes from the homepost to its stop point and back."],
    ["Localisation", "The AMR knowing where it is on the map. It must read <b>READY</b> before a mission can run."],
    ["MANUAL / AUTO", "MANUAL: you drive it by hand. AUTO: the mission drives it."],
    ["Stop point / Wait", "A place in a route where the AMR stops and waits until someone presses Continue or START."],
    ["Start-up map", "The map the AMR switches on by itself after power-on (set by the engineer)."],
    ["Cycle time", "How long a trip takes: homepost → stop point → homepost. Shown on the Run page."],
    ["E-stop", "Emergency stop button (red)."],
], [0.22, 0.78]))

# ---------------------------------------------------------------- PART 1
A(("part", "1", "Operating", "For everyone who works with the AMR"))

A(("h1", "Get to know the AMR", True))
A(("fig", "overview", "The main parts (schematic top view). The E-stop is at the front; the positions of the other buttons and the casters are only illustrative.", 0.95))
A(("table", ["", ""], [
    ["Size", "1.18 m long × 0.675 m wide"],
    ["Drive", "Two driven wheels (left and right) with encoders; casters carry the rest"],
    ["Speed in a mission", "0.70 m/s on straights, 0.40 m/s in curves (each curve can have its own speed), slower in slow zones; the last 1.5 m into the homepost at 0.25 m/s"],
    ["Load", "Carried on the top table. Maximum: as written on the cover after the load test (Chapter 6 and 9)"],
    ["Speed by hand", "0.10-0.40 m/s from the web page, 0.50 m/s from the USB keypad"],
    ["Sensors", "SICK nanoScan3 safety laser scanner (front), wheel encoders, gyroscope (IMU)"],
    ["Control", "Industrial PC; web page on a tablet, phone or laptop over Wi-Fi; START / STOP buttons; E-stop; USB keypad"],
    ["Navigation", "Laser map (SLAM). No tape or QR codes on the floor are needed"],
], [0.28, 0.72], False))

A(("h1", "Buttons, keypad and the web page", True))
A(("fig", "panel", "Panel buttons and the USB keypad.", 1.0))
A(("h2", "The panel buttons"))
A(("table", ["Button", "In MANUAL", "In AUTO"], [
    ["<b>START</b> (green)", "Switches to AUTO. Nothing moves. The last mission loads by itself.", "Starts the loaded mission, or continues a stopped one."],
    ["<b>STOP</b>", "Acknowledges (resets) a mission fault.", "Back to MANUAL. A running mission is aborted."],
    ["<b>E-stop</b> (red)", "Motors off, brakes on.", "Motors off, brakes on. The mission is held (BLOCKED). Release the E-stop, then press START to continue."],
], [0.18, 0.37, 0.45]))
A(("note", "<b>After an E-stop there is no reset button on this AMR.</b> Releasing (twisting) the E-stop is enough. Some screen texts "
           "say \"press the blue Reset button on the cabinet\" - that text belongs to another vehicle; ignore it. In a mission, press "
           "START to continue."))
A(("bul", [
    "After switching on, the AMR is always in <b>MANUAL</b>.",
    "A button already held down at power-up does nothing until you release it and press it again.",
    "The web page never starts a mission by itself. Movement needs START on the panel/keypad, a POS button, or a held jog key.",
]))
A(("h2", "The USB keypad"))
A(("p", "The wireless keypad works like the panel. Its dongle is plugged into the AMR's PC and is found by itself."))
A(("table", ["Key", "Does"], [
    ["W / ↑, S / ↓", "Forward / reverse while held (MANUAL only)"],
    ["A / ←, D / →", "Turn on the spot left / right while held (MANUAL only). W+A, W+D ... drive a curve"],
    ["G", "= START button"],
    ["ENTER", "= STOP button"],
    ["Q", "Switch MANUAL ⇄ AUTO"],
    ["E", "Keypad stop (latched). ENTER releases it. <b>This is a software stop, not the safety E-stop.</b>"],
    ["F1 ... F4", "Go to POS 1 ... POS 4 (in AUTO, AMR on the homepost, no mission running). F5 and F6 do nothing"],
], [0.2, 0.8]))
A(("h2", "The web page"))
A(("p", "Open the address written on the cover (port 5001) in the browser of a tablet, phone or laptop on the AMR's Wi-Fi. "
        "The operator view has four pages:"))
A(("table", ["Page", "What it is for"], [
    ["<b>Home</b>", "One line telling you the state of the AMR, the speed, and one sentence of what to do. Pause, Abort, Return to idle, Recover."],
    ["<b>Run</b>", "Choose the map, set the AMR's position, load missions, the POS buttons, Continue, Pause, Abort, Ack fault. The map follows the AMR."],
    ["<b>Manual</b>", "Drive by hand with the jog pad; push mode (brakes off / on)."],
    ["<b>Alarms</b>", "What stops the vehicle now (\"Standing now\"), what happened, localisation losses, Save report."],
], [0.18, 0.82]))
A(("fig", "webpage", "Layout of the Run page.", 1.0))
A(("h2", "The Home page"))
A(("p", "The Home page is the first page after opening the address. It tells in one word how the AMR is, and in one sentence what to do. "
        "The numbers in the pictures are explained in the table under each picture."))
A(("shot", "ui_home", "The Home page while a mission is loaded (example screen).", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>Status tiles</b> (same on every page): Mode, Selector, Drives, Command, Scanner, Localisation, Run, Wheels"],
    ["2", "<b>Job</b>: the mission loaded or running"],
    ["3", "The state in one word: <b>READY</b>, <b>RUNNING</b>, <b>STOPPED (needs you)</b> ..."],
    ["4", "<b>Speed</b> of the AMR now"],
    ["5", "What is going on, and <b>one sentence of what to do</b>"],
    ["6", "Buttons: Pause, Abort, Return to idle, Recover (only the ones that make sense now are shown)"],
    ["7", "<b>Op / Eng</b>: switch between operator and engineer view (engineer needs the PIN)"],
    ["8", "<b>↻</b> reload the page (after a software update: Ctrl+Shift+R)"],
], [0.08, 0.92]))
A(("shot", "ui_home_fault", "When the AMR needs you: the Home page says what happened and what to press.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>STOPPED (needs you)</b>: the AMR will not go on by itself"],
    ["2", "The reason, and what to do (here: press Acknowledge on the Run page)"],
    ["3", "The buttons for this case: <b>Acknowledge</b>, Return to idle, Recover"],
    ["4", "The Run tile in the status column turns red (FAULT)"],
], [0.08, 0.92]))
A(("h2", "The status tiles (left side of every page)"))
A(("table", ["Tile", "Normal", "Meaning / if not normal"], [
    ["Mode", "IDLE (no map), NAVIGATION (map in use), MAPPING", "FAULT or a red banner: see the Alarms page"],
    ["Selector", "MANUAL or AUTO", "STALE / INVALID: the panel I/O module is not answering (Chapter 10)"],
    ["Drives", "ARMED in MANUAL and while a mission drives; OFF in AUTO without a mission (standby, brakes held)",
     "OFF \"push mode\": brakes released - Manual page, Brakes ON. Red: E-stop or a drive fault"],
    ["Command", "none, or who drives (manual, follow ...)", ""],
    ["Scanner", "CLEAR", "WARNING (half speed) or PROTECT (stopped): something in front"],
    ["Localis.", "READY", "CHECKING (waiting for Confirm), LOST (position lost)"],
    ["Run", "READY, EXECUTING, DONE", "BLOCKED, WAITING, FAULT: see Chapter 7"],
    ["Wheels", "Commanded speed left / right", ""],
], [0.14, 0.4, 0.46]))
A(("fig", "modes", "Vehicle mode (left) and mission states (right).", 1.0))

A(("h1", "Start of shift", True))
A(("fig", "startflow", "From switching on to the first mission.", 1.0))
A(("steps", [
    "Look around the AMR: nothing on top that can fall, nothing under the wheels, the scanner window clean, the area clear.",
    "Release the E-stop. Switch the AMR on. Wait about one minute for the software to start.",
    "Open the web page. <b>Home</b> should show: Mode <b>IDLE</b> or NAVIGATION, no red banner, Selector <b>MANUAL</b>, Drives <b>ARMED</b>.",
    "Do not touch or push the AMR for a few seconds after it starts: the gyroscope calibrates itself while it stands still.",
    "If the Home page says <b>\"The vehicle lost power last time\"</b> (UNCLEAN_SHUTDOWN): switch the drive power off and on once "
    "(ask the technician where the switch is) before the first mission.",
    "<b>Start-up map:</b> if the engineer set one, Mode changes to <b>NAVIGATION</b> by itself a few seconds after the AMR is ready "
    "(Alarms: \"The start-up map was switched on\"). You do not have to choose the map. If Mode stays IDLE, choose it yourself (Chapter 5).",
    "Continue with Chapter 5 (position) and Chapter 6 (run a mission). The position must always be set, also with a start-up map.",
]))
A(("tip", "Daily 1-minute check: E-stop stops the motors; START switches to AUTO and STOP back to MANUAL; the scanner LED is green with "
          "nothing in front. Write problems in the logbook."))

A(("h1", "Driving by hand", True))
A(("bul", [
    "The AMR must be in <b>MANUAL</b> (press STOP if the Selector tile shows AUTO).",
    "<b>Web page</b> (Manual, Run or Maps page): hold a jog pad button or the W/A/S/D / arrow keys. Releasing stops the AMR. "
    "Choose 0.10-0.40 m/s. Switching browser tab also stops it.",
    "<b>USB keypad</b>: hold W/A/S/D or the arrows; 0.50 m/s. Release every key to stop.",
    "The scanner fields do not slow a hand drive, but the scanner's safety output still stops the motors. If you keep holding a key "
    "while it is stopped, the wheels report \"stalled\" after 2 s - release the key and call the technician to clear it.",
]))
A(("h2", "Push mode (move it by hand with the brakes off)"))
A(("steps", [
    "MANUAL, no mission running. On the <b>Manual</b> page press <b>Brakes OFF (push)</b>. The Drives tile shows OFF · push mode.",
    "Push the AMR slowly. Level floor only - it rolls freely.",
    "Press <b>Brakes ON (drive)</b> when done. Nothing drives until you do.",
]))
A(("shot", "ui_manual", "The Manual page.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>Jog pad</b>: hold a button to drive (FWD, REV, LEFT, RIGHT, curves). Release = stop. Keyboard: arrows or W/A/S/D, Space = stop"],
    ["2", "Vehicle state: mode, whether hand driving is allowed (MANUAL YES), who drives now"],
    ["3", "<b>Brakes OFF (push)</b>: release the brakes to push the AMR by hand"],
    ["4", "<b>Brakes ON (drive)</b>: brakes back on - needed before the AMR can drive again"],
], [0.08, 0.92]))

A(("h1", "Telling the AMR where it is (localisation)", True))
A(("p", "After the AMR is switched on, or after its position was lost, it must be told where it is on the map. A mission only starts "
        "when Localisation reads <b>READY</b>."))
A(("steps", [
    "<b>Run</b> page, tab <b>Map & pose</b>. If the Active map tile does not show the map you use: pick it under <b>View / activate</b> and press "
    "<b>Use this map on the vehicle</b> (only with the AMR standing still). Mode becomes NAVIGATION.",
    "Easiest: park the AMR exactly on the homepost floor mark, facing the same way as the mark, and press <b>Initial pose = route start</b> "
    "(for the mission picked on the Mission tab) or <b>Initial pose = survey mark</b>.",
    "Otherwise: press <b>Set initial pose on map</b>, press on the map where the AMR really is, drag towards where it faces, release.",
    "Localisation shows CHECKING. Look at the map: the red scanner dots must lie on the black walls (picture below). If they do not, set the pose again.",
    "When <b>Can confirm</b> shows YES and the dots lie on the walls, press <b>Confirm: scans align</b>. Localisation becomes <b>READY</b>.",
]))
A(("fig", "localise", "Check before you confirm: the scanner dots must lie on the walls of the map.", 0.95))
A(("tip", "If Can confirm stays NO, drive the AMR about half a metre forward and back and turn it a little in MANUAL - this helps it settle."))
A(("h2", "On the screen"))
A(("shot", "ui_pose", "Run page, tab Map & pose: choose and switch on the map.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>Active</b>: the map the AMR uses now (NO MAP = none; choose one)"],
    ["2", "<b>View / activate</b>: pick a map revision. Picking only changes the picture"],
    ["3", "<b>Use this map on the vehicle</b>: switches the AMR to that map (AMR standing still)"],
    ["4", "<b>Make default at start-up</b> / <b>No default</b>: the map switched on by itself after power-on"],
    ["5", "The three steps: 1 Map, 2 Position, 3 Check. A tick appears when a step is done"],
    ["6", "The map: the AMR (outline and arrow), the route, the red scanner dots"],
], [0.08, 0.92]))
A(("shot", "ui_loc", "Run page, tab Map & pose, further down: set and confirm the position.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>Set initial pose on map</b>: then press on the map where the AMR is and drag towards where it faces"],
    ["2", "<b>Initial pose = survey mark</b> / <b>= route start</b>: when the AMR stands exactly on that floor mark"],
    ["3", "<b>Confirm: scans align</b>: only when the red dots lie on the walls. Localisation becomes READY"],
], [0.08, 0.92]))

A(("h2", "Park exactly on the homepost"))
A(("p", "The route's homepost is the start pose drawn on the map, not the place where the AMR stands. START accepts the AMR up to "
        "<b>0.20 m and 10°</b> away, but every centimetre off shows: the AMR makes a small S in the first metres, and a loop ends "
        "where the drawn homepost is, not where it started."))
A(("fig", "homemarks", "Floor marks for the homepost: corner L-marks and a side line around the AMR's outline.", 0.95))
A(("bul", [
    "Mark the AMR's <b>outline</b> on the floor (two corner L-marks and a line along one side), not only a point. Park inside the outline.",
    "Use <b>Initial pose = route start</b> only when the AMR stands exactly on the marks.",
    "The run summary (Alarms page, <b>RUN_SUMMARY</b>) says how far it started from the route start and how far its last stop was "
    "from the end, in mm ahead / left. Chapter 12 explains what the numbers mean.",
]))

A(("h1", "Running a mission", True))
A(("h2", "The quick way: POS buttons"))
A(("steps", [
    "Localisation READY, AMR on the homepost (within 20 cm and 10°), area clear.",
    "Press START once (or Q on the keypad): Selector shows AUTO.",
    "Press <b>Go to POS n</b> on the Run page (Mission tab) or F1-F4 on the keypad. After a 2-second warning the AMR drives to that POS.",
    "At the POS the mission <b>waits</b> (Run state WAITING, with the wait's name). Do the job (load / unload), step clear, then press "
    "<b>Continue</b> (Run page) or <b>START</b>. The AMR drives back to the homepost.",
]))
A(("h2", "Any mission"))
A(("steps", [
    "Localisation READY. Put the AMR on the route's homepost (within <b>0.20 m and 10°</b>).",
    "Only the first time, or to change the mission: on the Mission tab pick the mission and press <b>Load (READY)</b>. After that the last "
    "loaded mission loads by itself every time the AMR is in AUTO with nothing loaded.",
    "Clear the area and stay within reach of the E-stop.",
    "Press <b>START</b>: Selector AUTO; the Run state shows READY (\"loaded by itself ... press START to run it\").",
    "Press <b>START</b> again: Run state EXECUTING. For 2 s nothing moves (warning; the drives power up), then the AMR drives.",
    "At the end: Run state <b>DONE</b>. For another run press START again (still AUTO).",
]))
A(("shot", "ui_mission", "Run page, tab Mission: POS buttons, mission, state.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>Go to POS 1-4</b>: one press loads the POS mission and starts it (AUTO, AMR on the homepost, 2 s warning)"],
    ["2", "<b>Mission</b> list: the missions on the active map"],
    ["3", "<b>Load (READY)</b>: loads the picked mission; START on the panel runs it"],
    ["4", "<b>Run state</b>: READY / EXECUTING / WAITING / BLOCKED / FAULT, the run, the step, how far off the line"],
    ["5", "<b>Continue</b>: releases a wait point (the same as START)"],
    ["6", "<b>Pause</b>, <b>Abort</b>, <b>Ack fault</b>: always at the bottom"],
    ["7", "The map follows the AMR (FOLLOW): the route, the AMR, the scanner dots"],
], [0.08, 0.92]))
A(("fig", "fields", "While it drives, the scanner slows and stops the AMR for anything in front.", 0.95))
A(("h2", "While the mission runs"))
A(("table", ["You want to ...", "Do"], [
    ["Stop now (end the mission)", "Press STOP (the AMR goes to MANUAL) or Abort on the web page"],
    ["Stop now in an emergency", "Press the E-stop. To continue: release it, press START"],
    ["Hold it and continue later", "Pause (web). To continue: Prepare resume, then START"],
    ["Continue after a wait point", "Continue (Run page) or START"],
    ["Continue a mission that was aborted or faulted", "Run page, Mission tab: <b>Continue route from here</b>, then START (Chapter 7)"],
], [0.4, 0.6]))
A(("note", "The Run page map keeps the AMR in the middle (FOLLOW is lit). Drag the map to look elsewhere; press FOLLOW to come back."))
A(("h2", "Slowing down and coming home"))
A(("bul", [
    "Before every stop (a wait point, the end of a route) the AMR brakes gently by itself. From 0.70 m/s it starts about 1.2 m before the stop.",
    "On the <b>last pass</b> of a run, the last <b>1.5 m into the homepost</b> run at <b>0.25 m/s</b>, so it stops exactly on the mark. "
    "A pass that goes on round the loop does not slow down there.",
    "Slow zones drawn by the engineer (doors, crossings, stop points) slow it down in the same way, on every pass.",
]))
A(("fig", "speed", "Speed into a stop: blue = before a wait point, orange = into the homepost at the end of a run.", 1.0))
A(("h2", "Cycle time"))
A(("fig", "cycle", "What the three numbers measure. The 2-second warning after START is not part of the cycle; the warning after Continue counts as time at the stop.", 1.0))
A(("p", "Run page, <b>Mission</b> tab, section <b>Cycle time</b>. Every run is timed by itself; nothing has to be switched on."))
A(("table", ["Number", "From → to"], [
    ["<b>HP → stop</b>", "The AMR leaves the homepost → it stands at the stop point (WAITING). Stops on the way (scanner field, E-stop, Pause) count, and are also shown as <b>held</b>."],
    ["<b>At stop</b>", "It arrives at the stop point → it moves on again (the work, Continue / START and the 2-second warning)."],
    ["<b>Stop → HP</b>", "It moves on → the route is DONE at the homepost."],
    ["<b>Total</b> (Last cycle)", "Leaves the homepost → DONE."],
], [0.22, 0.78]))
A(("bul", [
    "<b>Now</b> runs live while a route runs: which part, how long, and the cycle so far.",
    "<b>Average per route</b>: per POS route, over its newest 50 finished cycles. Hold a finger or the mouse on a time to see the best and the worst.",
    "<b>Last cycles</b>: the newest 20. Hold on a row to see every part of that cycle.",
    "A cycle that ended in FAULT or Abort is listed with that word and is <b>not</b> in the averages.",
    "<b>Download CSV</b>: every cycle kept on the AMR, one row each, for a spreadsheet. They survive a restart.",
]))
A(("shot", "ui_cycle", "Cycle time section (example numbers). Left: the live and last cycle and the averages; right: the last cycles and the CSV download.", 0.85))
A(("table", ["No.", "What it shows / does"], [
    ["1 (left)", "<b>Now</b> (live), <b>HP → stop</b>, <b>At stop</b>, <b>Stop → HP</b>, <b>Last cycle</b>"],
    ["2 (left)", "<b>Average per route</b>: average of each part; hold on a time for best / worst"],
    ["1 (right)", "<b>Last cycles</b>: start time, route, the three parts, total. A red row ended in FAULT / Abort"],
    ["2 (right)", "<b>Download CSV</b>: all cycles for Excel"],
], [0.14, 0.86]))
A(("h2", "Carrying a load"))
A(("fig", "load", None, 1.0))
A(("bul", [
    "Put the load in the <b>middle</b> of the table, as <b>low</b> as possible, and tie it down: the AMR can stop hard (E-stop, scanner).",
    "Never more than the <b>maximum load</b> written on the cover. Until the load test is done (Chapter 9), only the weights already tried "
    "(30-50 kg in December 2026) are known to work.",
    "Signs the load is too much: the wheels slip when it starts, turns on the spot fault (\"turn centre drifted\"), it stops later than "
    "usual, the homepost offset grows, or the drives report \"stalled\". Stop and tell the engineer.",
]))

A(("h1", "When the AMR stops", True))
A(("p", "Read the <b>Run state</b> and the line under it on the Run page. The Home page also says in one sentence what to do."))
A(("fig", "stopflow", "First look at the Run state; each state has its own way to go on.", 1.0))
A(("shot", "ui_blocked", "A held mission: the Run state BLOCKED (1) and the Run tile in the status column (2). The reason is written under the state.", 0.85))
A(("table", ["You see", "Why", "Do"], [
    ["BLOCKED - E-stop", "The E-stop was pressed", "Release it, press START"],
    ["BLOCKED - lidar stop", "Something in the scanner's red field", "Clear the area. It continues by itself"],
    ["BLOCKED - path blocked", "The software sees an object in the path", "Clear it. It tries again by itself, as long as needed"],
    ["BLOCKED - relocalising", "It lost its position and is finding it again (up to 3 times per mission)", "Keep clear. It continues by itself in a few seconds"],
    ["WAITING", "A wait point in the route", "Do the job, step clear, Continue or START"],
    ["Continue refused", "Not in AUTO, not READY, the AMR was moved off the wait point, or E-stop", "Read the reason, fix it, press Continue again"],
    ["FAULT", "A problem it cannot solve alone (see the reason)", "Fix the cause, press <b>Ack fault</b> (or STOP in MANUAL), then <b>Continue route from here</b> + START, or start the mission again from the homepost"],
    ["FAULT - could not find the position again", "Relocalisation failed (often where the floor changed)", "Set the position by hand (Chapter 5), Confirm, Ack fault, Continue route from here"],
    ["FAULT - turn centre drifted", "During a turn on the spot it slid sideways (slippery floor, something under a wheel, a hitched trolley)", "Check the wheels and floor; Ack fault; Continue"],
    ["FAULT - endpoint missed", "At the end of a move it stood more than 0.20 m / 8° from the step's end point - usually its position was corrected just as it stopped", "Ack fault; Continue route from here. Same place often → the engineer checks the map there (Chapter 12)"],
    ["DONE, but beside the homepost mark", "It started off the mark, or the map is weak at the homepost", "Park exactly on the marks next time (Chapter 5); tell the engineer if it repeats"],
    ["Localisation LOST", "Position lost while not in a mission", "Set the position again (Chapter 5)"],
    ["Drives not ARMED", "E-stop, push mode left on, or a drive / I/O problem", "Chapter 10"],
], [0.24, 0.36, 0.4]))
A(("h2", "Continue a mission after Abort or FAULT"))
A(("steps", [
    "After a FAULT: fix the cause and press <b>Ack fault</b>. After a restart: activate the same map and set the position (Chapter 5).",
    "Mission tab: the <b>Stopped route</b> box shows where it stopped. Press <b>Continue route from here</b>. Nothing moves.",
    "Make sure the AMR is near the line where it stopped (at most 0.30 m beside it, heading within 20°). If not, drive it there in MANUAL.",
    "START (AUTO), START again: after the 2 s warning it continues from that step.",
]))

A(("h1", "End of shift", True))
A(("steps", [
    "Let the mission finish (DONE) or Abort it. Press <b>STOP</b> so the AMR is in MANUAL.",
    "Run page: <b>Return to idle</b>.",
    "Park the AMR in its parking place, on a level floor.",
    "Shut the PC down properly <b>before</b> cutting the main power: a short press of the PC's power button (do not hold it), and "
    "wait until the PC is off - or ask the engineer. (Check once with the engineer that a short press does this on your vehicle.)",
    "Switch off the main power. Charge or swap the battery as your site does it.",
]))
A(("warn", "Cutting the power while the software runs can leave the motor drivers with their last command and makes the next start "
           "slower (\"The vehicle lost power last time\" - switch the drives off and on)."))

# ---------------------------------------------------------------- PART 2
A(("part", "2", "Maintenance and troubleshooting", "For the technician and the shift leader"))

A(("h1", "Maintenance", True))
A(("p", "The schedule below is a starting point for this vehicle. Follow the manufacturers' instructions for the battery, the motor "
        "drivers and the safety scanner where they say more. Write every check and repair in the logbook."))
A(("table", ["When", "Check", "How / OK when"], [
    ["Every shift", "E-stop", "Press during a slow hand drive: the AMR stops at once. Release: Drives ARMED again"],
    ["Every shift", "Scanner window", "Clean with a soft cloth (no solvent). The scanner must not show a contamination warning"],
    ["Every shift", "Wheels and casters", "Nothing wound around them, no cuts or flat spots, casters turn freely"],
    ["Every shift", "Buttons and keypad", "START → AUTO, STOP → MANUAL; keypad drives in MANUAL"],
    ["Weekly", "Scanner stop test", "In AUTO at low speed, walk into the path: half speed (yellow) then stop (red). Must stop before you"],
    ["Weekly", "Cables and connectors", "Encoder, CAN, scanner and I/O cables tight, not rubbing; no loose plugs on the PC"],
    ["Weekly", "Encoder couplings", "The couplings between encoder and wheel are tight, no play (wobble at the encoder = wrong distance)"],
    ["Weekly", "Floor marks", "Homepost and POS marks still visible and in place"],
    ["Weekly", "Alarms page", "Look at Localisation losses: the same place again and again → the map needs updating (Part 3)"],
    ["Monthly", "Brakes", "In MANUAL, standing still, try to push the AMR: the brakes hold"],
    ["Monthly", "Drive straight test", "Drive 10 m straight by hand: it does not pull to one side (Wheels tile R − L near 0)"],
    ["Monthly", "Map backup", "Engineer: push the maps to GitHub (Chapter 17)"],
    ["Monthly", "Disk space", "No DISK_LOW alarm. Engineer removes old reports / trash if needed"],
    ["Monthly", "Cycle time", "Compare the averages with last month (Run page). Slowly growing = more holds, a slipping wheel or the map getting worse"],
    ["After any collision", "Scanner and mounting", "Scanner not moved or loose; do a scanner stop test before running AUTO again"],
    ["After a power cut", "Drives", "Switch the drives off and on; check Home shows no UNCLEAN_SHUTDOWN"],
    ["When the floor layout changes", "Map", "Engineer updates the map (dynamic areas or Re-map area, Part 3)"],
], [0.17, 0.22, 0.61]))

A(("h2", "Load test (before carrying more weight)"))
A(("p", "Done by the technician with the engineer, every time the load goes up. Use sandbags or test weights and raise the load in steps, "
        "for example <b>100 → 200 → 300 kg</b>. At every step:"))
A(("table", ["Check", "How", "OK when"], [
    ["Wheel slip", "Drive 10 m straight in MANUAL; compare a tape measure with the distance on the Run page (Wheels tiles)", "Difference under 1 % (10 cm)"],
    ["Turns on the spot", "A route with 90° and 180° turns, 3 times", "No EXEC_TURN_FAILED, no \"turn centre drifted\""],
    ["Stopping distance", "From 0.70 m/s: E-stop, and a box placed in the path (scanner stop). Measure the distance", "Stops before the box; the red field (about 1.0 m) is still long enough"],
    ["Laps", "5 full laps of the normal route", "No stall / runaway faults; localisation losses not more than without load"],
    ["Temperature and battery", "Touch-check motors and drivers after the laps; battery after a full shift", "Warm, not hot; battery lasts the shift"],
    ["Mechanics", "Casters, frame, table, suspension", "Within their rated load; the drive suspension does not bottom out"],
], [0.2, 0.5, 0.3]))
A(("note", "The drive wheels sit on spring-loaded modules, so extra weight goes mostly onto the casters, not the drive wheels: the AMR moves more "
           "mass with about the same grip. Slip is therefore the first limit to look for. Write the tested maximum on the cover."))

A(("h1", "Troubleshooting", True))
A(("fig", "trouble", None, 1.0))
A(("h2", "By symptom"))
A(("table", ["Symptom", "Likely cause", "What to do"], [
    ["Web page does not open", "Tablet not on the AMR's Wi-Fi; AMR off or still starting; wrong address", "Check Wi-Fi and the address on the cover; wait 1 minute after power-on; reload (↻ button top right)"],
    ["Page shows old values / greyed tiles (STALE)", "Wi-Fi weak or dropped", "Move closer, reload. The AMR itself keeps working"],
    ["Selector STALE / INVALID", "Panel I/O module (192.168.1.40) not answering", "Check its power and network cable. The AMR stays in MANUAL with brakes on until it is back"],
    ["Drives OFF in MANUAL", "E-stop pressed, push mode on, I/O module off, CAN down", "Release E-stop; Manual page Brakes ON; check the Alarms page"],
    ["Drives FAULT \"stalled\"", "Wheel commanded but did not turn for 2 s: blocked wheel, scanner stop while holding a key, driver off", "Remove the cause; technician clears it (Chapter 18)"],
    ["Drives FAULT \"AGAINST the command\"", "Wheel turned the wrong way (wiring or setting)", "<b>Do not drive.</b> Call the engineer"],
    ["Drives FAULT \"encoder feedback lost\" / CAN_DOWN", "Encoder cable or USB-CAN adapter unplugged", "Check the USB-CAN adapter and encoder cables; then the fault can be cleared"],
    ["Scanner SILENT / STALE", "Scanner cable or power; scanner network (192.168.3.2)", "The AMR can still be driven by hand; no missions until fixed"],
    ["Stops with nothing in front", "Dirty scanner window, a reflection, something low in the field", "Clean the window; check the floor in front; call the engineer if it repeats at one place"],
    ["Position lost often at one place", "The floor changed there (trolleys, pallets, a new machine)", "Look at Alarms → Localisation losses → Show on map; engineer marks a dynamic area or re-maps (Part 3)"],
    ["Wobbles left-right on straights", "Few fixed things in view (dynamic areas); worn caster", "Report the place; engineer checks map and casters"],
    ["Start refused \"... from the route start\"", "The AMR is not on the homepost (more than 0.20 m / 10° off)", "STOP (MANUAL), drive onto the mark, START twice"],
    ["\"localisation not READY\"", "Position not set or not confirmed", "Chapter 5"],
    ["Keypad does nothing", "Dongle unplugged; keypad battery; keypad E pressed", "Plug the dongle in; batteries; press ENTER to release the keypad stop"],
    ["Red bar \"Page error - reload this page\"", "The browser kept an old page after a software update", "Reload with Ctrl+Shift+R (or ↻). If it stays, Save report and call the engineer"],
    ["After power-on no map is active", "No start-up map set, or it could not be switched on (Alarms: DEFAULT_MAP_FAILED)", "Pick the map, Use this map on the vehicle; engineer: set the start-up map (Chapter 15)"],
    ["POS button refused: \"no saved mission for route posN\"", "That POS route has no mission on the map revision in use", "Engineer: Routes → Create mission, or bring the routes along (Chapter 15)"],
    ["Faults at the same place again and again (LOC_JUMP)", "The map no longer matches that place", "Chapter 12, \"A place where it always faults\""],
    ["Cycle time longer than usual", "Holds on the way (\"held\"), things in the path, slow zones, other vehicles", "Run page: Last cycles (hold on the row); Alarms at that time"],
    ["Home: \"The vehicle lost power last time\"", "Power was cut while the software ran", "Switch the drives off and on"],
    ["Home: a \"Needs service\" message", "Part of the software stopped", "Press <b>Recover</b> or <b>Restart</b> on the Home page as it says. Wait 1 minute"],
], [0.26, 0.37, 0.37]))

A(("h1", "Alarm messages", True))
A(("shot", "ui_alarms", "The Alarms page.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>Standing now</b>: what holds the AMR at this moment, with what to do"],
    ["2", "<b>What happened</b>: the history, newest first. Red rows are errors. It survives a restart"],
    ["3", "<b>Localisation losses</b>: every lost or corrected position, with the likely cause and <b>Show on map</b>"],
    ["4", "<b>Save report</b>: packs the logs for the engineer (Chapter 13)"],
], [0.08, 0.92]))
A(("p", "Every alarm has a code (for example <b>LOC_JUMP</b>). The Alarms page shows the code, a title and what to do. The most common ones:"))
A(("table", ["Code", "Means", "Do"], [
    ["ESTOP", "Emergency stop pressed", "Make safe, release the E-stop. (No Reset button on this AMR)"],
    ["ESTOP_HOLD", "Mission held by the E-stop", "Area clear, then START or Continue"],
    ["FIELD_PROTECTIVE / FIELD_BLOCKED", "Something in the red scanner field", "Clear it; continues by itself"],
    ["FIELD_WARNING", "Something in the yellow field: half speed", "Nothing; full speed returns when clear"],
    ["PATH_BLOCKED", "Path blocked ahead", "Clear the route; it retries by itself"],
    ["RUN_WAITING", "Waiting at a wait point", "Do the job, Continue or START"],
    ["CONTINUE_REFUSED", "Continue did not start", "Fix what the detail says, Continue again"],
    ["LOC_CORRECTED", "Position corrected, kept going", "Nothing. Same place often → tell the engineer"],
    ["LOC_RELOCALIZING / LOC_RELOCALIZED", "Lost its position in a mission / found it again", "Keep clear; it continues by itself"],
    ["LOC_RELOC_FAILED", "Could not find its position again", "Set position by hand, Confirm, Ack fault, Continue route from here"],
    ["LOC_JUMP / LOC_LOST / LOC_SCAN_MISMATCH / LOC_COV_GREW", "Position lost or uncertain", "Set the position again (Chapter 5)"],
    ["LOC_NOT_SET / LOC_NOT_CONFIRMED", "Position not given / not confirmed yet", "Chapter 5"],
    ["EXEC_OFF_PATH / EXEC_ENDPOINT_MISSED / EXEC_TURN_FAILED / EXEC_OVERSHOOT", "The AMR did not follow the route within its limits", "Ack fault; check for an obstacle or slippery floor; Continue route from here"],
    ["EXEC_PREREQ_LOST", "A sensor or the panel dropped out in a mission", "Ack fault, look at the Alarms page"],
    ["DRIVES_NOT_READY", "Motors not powered", "Release E-stop, Brakes ON; in AUTO press START"],
    ["DEFAULT_MAP_STARTED", "The start-up map was switched on after power-on", "Set the position (Chapter 5)"],
    ["DEFAULT_MAP_FAILED", "The start-up map could not be switched on (the text says why)", "Pick the map on the Run page, Use this map"],
    ["RUN_SUMMARY", "A mission finished: time, distance, stops, start and end offsets", "Nothing; the engineer reads it"],
    ["COSTMAP_CLEARED", "The AMR refreshed its picture of nearby obstacles", "Nothing"],
    ["UNCLEAN_SHUTDOWN", "Power was cut last time", "Switch the drives off and on"],
    ["AUTO_LOAD_REFUSED", "The last mission could not load itself (other map active)", "Load a mission on the Run page"],
    ["DEST_REFUSED", "POS button did not start", "Read the detail: MANUAL, a mission running, not on the homepost ..."],
    ["SCANNER_SILENT / SCANNER_STALE", "No data from the safety scanner", "Drive by hand only; call the engineer"],
    ["PANEL_STALE", "Panel I/O not answering", "Check the I/O module; call the engineer"],
    ["CAN_DOWN", "Motor encoders cannot be reached", "Check the USB-CAN adapter; call the engineer"],
    ["DISK_LOW / DISK_FULL", "Storage nearly full", "Call the engineer"],
    ["Needs service: ... (BASE_EXITED, SUPERVISOR_DOWN, WEB_DOWN ...)", "A software part stopped", "Recover / Restart on the Home page; if it repeats, Save report and call the engineer"],
], [0.33, 0.33, 0.34]))
A(("note", "Messages that mention a \"blue Reset button on the cabinet\", \"the pendant enable switch\" or \"the safety reset\" come from "
           "another vehicle type. On this AMR: release the E-stop; in MANUAL, STOP acknowledges a fault."))

A(("h1", "Position problems and map changes", True))
A(("p", "Every time the AMR loses or corrects its position, it writes a report. <b>Alarms → Localisation losses</b> lists them, "
        "newest first, with the likely cause. <b>Show on map</b> draws the moment: green dots = scanner on mapped walls, "
        "red = on things that are not on the map, orange = through mapped walls (something mapped is gone)."))
A(("table", ["The report says", "Means", "Who / what"], [
    ["Many % \"on things not on the map\"", "Trolleys, pallets, new objects", "Engineer: mark the area dynamic, or re-map it if they stay"],
    ["Many % \"through mapped walls\"", "Something mapped has gone", "Engineer: re-map that area"],
    ["Correction along the path, scan fitted well", "Odometry drift in a long aisle - normal if small", "Nothing, unless very frequent"],
    ["A sensor went quiet", "Cable or network of that sensor", "Technician: check that sensor's cable"],
    ["Speed in the report far above the route speed (0.7 m/s)", "Wheel measurement problem, not real speed", "Engineer: check encoders (Chapter 18)"],
], [0.32, 0.34, 0.34]))
A(("tip", "Write down the time and place when the AMR stops or wobbles. The engineer can find it in the report."))

A(("h2", "A place where it always faults"))
A(("p", "Example (December 2026): the AMR faulted again and again at one corner with <b>LOC_JUMP \"localisation corrected by 0.16 m / 4.0°\"</b>, "
        "50 % of the scan on things not on the map. What happens there:"))
A(("fig", "locjump", None, 1.0))
A(("steps", [
    "On the straight before the corner the scanner sees little across the aisle; the position along the aisle slowly drifts (here 16 cm).",
    "At the corner it sees across again and corrects the drift in one step.",
    "A correction over <b>0.15 m or 5°</b> is accepted only if afterwards at least <b>75 %</b> of the scan lies on the map (beams into "
    "dynamic areas do not count). Here only 47 % did - half of what it saw was not on the map.",
    "So the correction counts as \"position lost\". The AMR stops and tries to find its position again (up to 3 times); at the same "
    "place that fails too, and the run ends in FAULT.",
]))
A(("p", "The fix is the map, not the software: <b>re-map that corner as it is now</b> (Chapter 15), make the dynamic area cover only "
        "where trolleys really stand, and give the scanner something fixed to see - 2-3 flat boards (about 30 × 30 cm) on pillars "
        "or machine sides at scanner height, then re-map once more so they are on the map. A slow zone (0.25 m/s) through the corner helps too."))
A(("h2", "Reading the run summary (homepost offset)"))
A(("table", ["RUN_SUMMARY shows", "Cause", "Fix"], [
    ["<b>started</b> large, <b>last stop</b> small", "The AMR was parked off the mark, or the floor mark is not under the drawn start", "Park inside the outline marks; or re-mark the floor where the AMR stops after a loop"],
    ["<b>last stop</b> large, always about the same", "It ends each loop off the homepost (late braking, the last leg is a curve)", "End the route with a straight of at least 1.5 m on the homepost's line; engineer can tune where it aims"],
    ["<b>last stop</b> different every time", "Wheel slip or a weak map at the homepost", "Check the wheels and load (Chapter 9); keep fixed walls in the scanner's view at the homepost"],
    ["Both small, but visibly off the mark", "The map at the homepost is off", "Engineer: re-map the homepost area"],
], [0.28, 0.38, 0.34]))

A(("h1", "Collecting evidence for the engineer", True))
A(("steps", [
    "As soon as possible after the problem: <b>Alarms</b> page → <b>Save report</b>. Read the report's name to the engineer (or take a photo).",
    "Write down: time, place on the floor, what the AMR did, what the screen said.",
    "Photos of the screen and of the floor at the place help a lot.",
    "Do not switch the AMR off before saving the report if you can avoid it.",
]))

# ---------------------------------------------------------------- PART 3
A(("part", "3", "Engineer tasks", "Maps, routes, updates and backups - needs the engineer PIN"))

A(("h1", "The engineer view", True))
A(("p", "Press <b>Op</b> in the page header and type the engineer PIN. Extra pages appear: <b>Maps</b> and <b>Routes</b> (under Run), "
        "<b>Monitor</b>, <b>I/O</b>, <b>Params</b>, <b>Blind run</b>. Press <b>Eng</b> to go back to the operator view. The PIN is stored on the "
        "robot in <b>~/.amr/web.json</b>; give it only to trained people. The detailed engineer guide is <b>OPERATE_AMR_QR.md</b> and "
        "<b>RUNBOOK.md</b> in the software folder."))

A(("h1", "Maps", True))
A(("h2", "Make a new map"))
A(("steps", [
    "Tape an arrow on the floor (the survey mark). Park the AMR on it, facing the arrow, still.",
    "Maps page: Map id, mark description, <b>New map (start survey)</b>. Mode becomes MAPPING.",
    "Drive slowly through every aisle the routes will use (web jog, keypad, or push mode). Avoid fast turns; loop back over known areas.",
    "Drive back onto the same mark, same direction, <b>Returned to start</b>. The closure should be a few cm and 1-2°.",
    "<b>Save map revision</b>.",
]))
A(("shot", "ui_maps", "Maps page while mapping (the live map grows while the AMR drives).", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "Survey state: IDLE / MAPPING / RETURN_REVIEW, and the map being made"],
    ["2", "<b>Map id</b> (letters, digits, _ and -) and <b>start mark description</b> (where the arrow is taped)"],
    ["3", "<b>New map (start survey)</b>: starts mapping from the mark"],
    ["4", "<b>Returned to start</b>: press when the AMR is back on the mark, same direction"],
    ["5", "<b>Closure</b>: how far the map's end is from its start - a few cm and 1-2° is good"],
    ["6", "<b>Save map revision</b>"],
    ["7", "Live map: grey = seen, green = the AMR, red = the scan now"],
], [0.08, 0.92]))
A(("h2", "Keep the map up to date"))
A(("table", ["Change on the floor", "Tool (Maps → Edit areas)"], [
    ["Things that come and go (trolleys, pallets)", "<b>Dynamic area</b> rectangle - localisation ignores them. Keep fixed walls/machines outside it"],
    ["Noise dots", "<b>Remove noise</b>"],
    ["A permanent new obstacle", "<b>Static obstacle</b>"],
    ["A stretch really changed (machine moved, rack gone)", "<b>Re-map area</b>: draw a Re-map box, Continue mapping through the stretch, then Preview and Save on the new revision"],
    ["Map is tilted", "<b>Rotate map</b> with a reference line along a long wall"],
    ["Add a new area", "<b>Continue mapping</b> from the revision in use"],
], [0.4, 0.6]))
A(("p", "Edit areas also shows <b>Changes seen during runs</b>: red = mapped but gone, yellow = there now but not on the map, with advice "
        "per area. Every save (an edit, a re-map, a rotation) makes a <b>new revision</b>; the old one stays as it was. Routes and missions "
        "are bound to the exact revision they were checked on, so they have to come along to the new one (see below)."))
A(("h2", "Dynamic areas"))
A(("fig", "dynamic", None, 1.0))
A(("bul", [
    "Draw the yellow rectangle over exactly the places where trolleys, pallets or bins come and go - not over walls, pillars or machines.",
    "The scanner beams that land in a dynamic area are not used to check the position. Too much dynamic area leaves the AMR little to hold on to.",
    "After saving, look at the Run page while the AMR drives past: the red dots must still lie on the fixed walls.",
]))
A(("h2", "Routes and missions come along to the new revision"))
A(("p", "Under <b>Note</b> in Edit areas, the box <b>Bring routes and missions to the new revision</b> is ticked by default. With it, "
        "<b>Save as new revision</b> and <b>Save re-mapped revision</b> also:"))
A(("bul", [
    "copy the newest version of every route drawn on the revision you edited onto the new one, and check it again there (main routes first; "
    "a POS route is pointed at its main route's new version by itself);",
    "make the mission again for every route that had one - the POS buttons and F1-F4 work on the new revision at once;",
    "list every route in the log (\"pos2 rev3 → rev4 · mission ...\"). A route that no longer fits the new map is listed as <b>NOT brought</b> "
    "with the reason: fix only that one in Routes.",
]))
A(("shot", "ui_review", "Maps → Edit areas: a dynamic area drawn (yellow), ready to save with the routes brought along.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>Dynamic area</b> / <b>Clear dynamic</b>: then drag a rectangle on the map"],
    ["2", "<b>Re-map box</b>: the box for Re-map area"],
    ["3", "<b>Pending edits</b>: what will be saved (× removes one)"],
    ["4", "<b>Note</b>: a short note for the revision history"],
    ["5", "<b>Bring routes and missions to the new revision</b> (keep it ticked)"],
    ["6", "<b>Save as new revision</b>"],
    ["7", "The map with the edits; the pointer's x / y are shown in the top-left corner"],
], [0.08, 0.92]))
A(("p", "Nothing is carried after a <b>rotation</b> (the routes would point elsewhere): draw them again. Then: Run page, pick the new revision, "
        "<b>Use this map on the vehicle</b>, and press <b>Make default at start-up</b> again if it is the start-up map."))
A(("h2", "Re-map area, step by step"))
A(("fig", "remap", "Re-map area: a short drive records the stretch as it is now; boxes decide where the map takes it.", 1.0))
A(("steps", [
    "Choose a moment when the stretch looks as it <b>normally</b> does in production. Selector MANUAL, no route running, the floor clear of people.",
    "<b>Maps</b> → select the revision in use (rev N) → <b>Continue mapping</b>. Drive the AMR onto the map's survey mark, facing as when it was "
    "mapped, stand still, press <b>Continue … (start survey)</b>. (A rotated map looks turned the old way during the drive - that is normal.)",
    "Drive <b>slowly</b> to the stretch; check the red dots stay on the known walls. Drive through it in both directions if you can, stop for 3-5 s "
    "facing into any grey (never seen) area, and go a few metres past it into walls that did not change.",
    "Back on the survey mark, same direction: <b>Returned to start</b>. The closure must be a few cm; if it is tens of cm, do not save - drive again, slower. "
    "<b>Save map revision</b> → rev N+1 (the old map plus the drive's scans).",
    "Maps → rev N+1 → <b>Edit areas</b>. Under Draw choose <b>Re-map box</b> and drag it over the stretch, or type two corners (x / y in metres) "
    "and <b>Add box by numbers</b>. The box must reach into walls or machines that did <b>not</b> change.",
    "<b>Preview</b>. OK: tick <b>Show after</b> to see the result. \"displaced about N cm\": the drive slipped - repeat step 3-4 slower. "
    "\"not checked\": make the box bigger so it reaches fixed structure.",
    "<b>Save re-mapped revision</b> → rev N+2 (routes and missions come along). Fix the dynamic rectangle in Edit areas if needed.",
    "Run page: use rev N+2, Make default at start-up, set the position, run a few laps and check Alarms → Localisation losses.",
]))
A(("fig", "remapbox", "The Re-map box must reach into walls that did not change, or Preview cannot check the drive.", 1.0))
A(("shot", "ui_review_remap", "Edit areas, Re-map area part.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "The note says whether this revision has the drive's scans (needed for Preview and Save)"],
    ["2", "<b>x from / to, y from / to</b> (metres): a box by numbers"],
    ["3", "<b>Add box by numbers</b> (boxes can also be dragged on the map with Re-map box)"],
    ["4", "<b>Preview</b> and <b>Show after</b>: checks the fit, shows the result"],
    ["5", "<b>Save re-mapped revision</b>"],
], [0.08, 0.92]))
A(("h2", "The start-up map"))
A(("bul", [
    "Run page, <b>Map & pose</b>: pick the revision under View / activate, press <b>Make default at start-up</b>. The line under the buttons says which one is set.",
    "After power-on or a restart the AMR switches it on by itself within a few seconds (as Use this map). If it cannot (E-stop pressed for 2 minutes, "
    "the revision removed), Alarms says why and the AMR stays in IDLE.",
    "<b>No default</b> goes back to starting in IDLE. After every new revision press Make default at start-up again on the new one.",
    "The position still has to be set and confirmed after every start.",
]))

A(("h1", "Routes, missions and POS", True))
A(("bul", [
    "<b>Routes</b> page: pick the map revision, type a route id, set the start pose (homepost: survey mark, or <b>Start = AMR here</b>).",
    "Add steps: straight, turn (45/90/180/270), arc (radius ≥ 1 m), short reverse, <b>Wait</b> (named stop), <b>Go home</b> (last step).",
    "Speeds: straights 0.70 m/s; curves 0.40 m/s unless the curve has its own speed box; slow zones for doors, crossings and walkways.",
    "<b>Validate</b> (red = the AMR would touch a wall), <b>Save revision</b>, <b>Create mission from saved revision</b>.",
    "POS routes: draw the main route once; for each POS use <b>Branch → Stop point on map</b>; route ids pos1 ... pos4 (used by the POS buttons and F1-F4). The number of POS is set in the profile (panel.destinations).",
    "Remove maps, routes or missions with the Remove buttons; nothing is erased - it goes to <b>~/amr_maps/.trash</b>.",
]))
A(("h2", "The Routes page"))
A(("shot", "ui_editor", "Routes page: the route's name, loading a saved route and the drawing tools.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>Route id</b>: main, pos1 ... pos4"],
    ["2", "<b>Load saved</b>: open a saved route revision to change it"],
    ["3", "<b>Start pose</b> / <b>Start = survey mark</b> / <b>Start = AMR here</b>: where the route (the homepost) starts"],
    ["4", "<b>Straight</b>: click on the map, or type the length in mm and <b>Add</b>; <b>Reverse</b> for a short reverse"],
    ["5", "<b>Slow zone on map</b>: type the speed, click A and B on the route"],
    ["6", "<b>Speed waypoint</b> → <b>Split</b>: cut a straight at a distance (for stop points and slow parts)"],
], [0.08, 0.92]))
A(("shot", "ui_editor_save", "Routes page, bottom: check and save.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>Validate</b>: checks the route against the map (red = the AMR would touch something)"],
    ["2", "<b>Save revision</b>: saves the route (a new revision each time)"],
    ["3", "<b>Create mission from saved revision</b>: the mission the operator and the POS buttons run"],
    ["4", "<b>Result</b>: VALID / INVALID, length, turns, whether it closes the loop, speed"],
], [0.08, 0.92]))
A(("warn", "At 0.70 m/s the AMR needs about 0.6 m to stop. Check the scanner's red field is long enough (about 1.0 m, yellow about 1.8 m) "
           "and test the stopping distance against a box after any speed or field change."))
A(("h2", "Stop points (POS 1-4)"))
A(("p", "Each POS is a route of its own, named exactly <b>pos1</b> ... <b>pos4</b>: the main route with one Wait. The POS buttons and F1-F4 load the "
        "newest mission of that route id on the map in use. Draw the main route (route id <b>main</b>) first: start pose, straights, arcs, "
        "turns, <b>Go home</b> as the last step; Validate, Save revision. There are three kinds of stop point:"))
A(("fig", "stops", "A stops on the line itself. B (the default) and C leave the line, so others can pass if there is room.", 1.0))
A(("h2", "A. Stop point ON the route"))
A(("steps", [
    "The route needs a step that ends exactly at the stop. Open <b>main</b>; with <b>Measure</b> (Snap on) click the start of the straight and "
    "the stop: note the distance in mm.",
    "<b>Speed waypoint</b>: pick that straight, type the mm, split. The straight now ends at the stop; the rest of it gets the next free id "
    "(e.g. s9). A second stop on the same straight: split the rest part, measuring from <b>its</b> start. Write down which step ends at which stop.",
    "Validate, Save revision (main rev N).",
    "<b>Branch</b>: Main route = main rev N, <b>Leave after</b> = the step that ends at the stop, <b>Start branch</b>.",
    "Type the Wait name (e.g. \"POS 2 - unload\", at most 40 characters) and press <b>Wait</b>.",
    "Leave <b>Rejoin after</b> on the same step, press <b>Rejoin main</b>: the rest of the loop to the homepost is added.",
    "Route id <b>pos2</b>, Validate, Save revision, <b>Create mission from saved revision</b>. Repeat for the other POS.",
]))
A(("fig", "split", None, 1.0))
A(("shot", "ui_editor_branch", "Routes page, Branch part: the tools for POS routes.", 1.0))
A(("table", ["No.", "What it shows / does"], [
    ["1", "<b>Main route</b>: the saved main route the POS route is made from"],
    ["2", "<b>Leave after</b> + <b>Start branch</b>: the step that ends where the branch starts (A: the stop itself)"],
    ["3", "<b>Rejoin after</b> + <b>Rejoin main</b>: back onto main; the rest to the homepost is added"],
    ["4", "<b>Stop point on map</b> + the way there and back (sideways / turn round / reverse): B and C in one click"],
    ["5", "<b>Rebase on newest main</b>: after main was changed"],
], [0.08, 0.92]))
A(("h2", "B. Beside the route, sideways (the default)"))
A(("steps", [
    "<b>Branch</b>: Main route = main. Type the route id (pos1 ... pos4) and the Wait name.",
    "Leave the way-back choice on <b>sideways: S-curves, keeps its heading (no rotation)</b>.",
    "Press <b>Stop point on map</b> and click where the AMR's centre must stop. The map previews the S-curves while you move the mouse.",
    "Validate, Save revision, Create mission.",
]))
A(("p", "The AMR leaves the main straight on an S-curve (two arcs of the <b>Arc</b> radius, at least 1 m, at the arc speed), drives 0.40 m "
        "straight, stops facing the same way as the main route, and after Continue / START takes an S-curve back onto the same straight "
        "further on. Limits:"))
A(("table", ["Limit", "Value (R 1 m)"], [
    ["Distance of the stop point from the route", "at least 0.59 m (2R(1 − cos 45°)); more with a larger radius"],
    ["Room on the main straight", "about 1.9 m before and 1.6 m after the stop point (at 0.7 m off); the editor says how much is missing"],
    ["Beyond 2R off the route", "a straight square to the route joins two 90° arcs"],
], [0.4, 0.6]))
A(("h2", "C. Beside the route with a 90° turn"))
A(("p", "Choose <b>back: turn round, forward</b> or <b>back: reverse (≤ 2 m, rear not scanned)</b> before clicking the stop point. The AMR "
        "turns 90° off the main straight, drives to the point, waits, comes back and turns onto the main heading. The point must be at least "
        "0.30 m off the route. Turning on the spot is slower and needs grip - prefer B where there is room."))
A(("h2", "Slowing down before a stop"))
A(("p", "The AMR always brakes gently before a stop. For a slower approach (precise stop, people nearby), add a slow piece in <b>main</b> "
        "before the stop: <b>Slow zone on map</b> (type 0.30, click A about 2 m before the stop and B at the stop) or a Speed waypoint with a "
        "speed in the step list. Main slows there on every pass. Add slow pieces <b>before</b> making the POS routes: splitting changes "
        "which step ends at the stop, so POS routes made earlier must be made again."))
A(("h2", "After changing main"))
A(("p", "Save main as a new revision, then load each POS route and press <b>Rebase on newest main</b>, Validate, Save revision, Create "
        "mission. Rebase is refused if the junction or the rejoin step moved: make that POS route again. Keep stop points off the "
        "AGVs' line where possible (Chapter 20)."))

A(("h1", "Software updates, restarts and backups", True))
A(("h2", "Update the software"))
A(("fig", "update", None, 1.0))
A(("p", "The software is kept in the GitHub repository <b>agv-amr</b>, branch <b>amr-slam</b> (the AGVs have their own branches in the same "
        "repository). On the engineer's computer: commit, then <b>Push origin</b> in GitHub Desktop on branch amr-slam. "
        "<b>Never merge main (or another vehicle's branch) into amr-slam</b> - they are different programs (\"unrelated histories\")."))
A(("code", "sudo systemctl stop amr.service\ncd ~/agv_can && git checkout amr-slam && git pull origin amr-slam\n"
           "cd amr_ws && source /opt/ros/jazzy/setup.bash\n"
           "colcon build --packages-select <changed packages>\nsudo systemctl start amr.service"))
A(("table", ["Changed", "Build"], [
    ["Web pages (Run, Routes, Maps, cycle time)", "amr_web"],
    ["How routes run (speeds, stops, checks)", "amr_mission"],
    ["Launch settings, start-up map, supervisor", "amr_bringup"],
    ["Route rules, editor checks", "amr_navigation"],
    ["Localisation", "amr_localization"],
    ["Drives, encoders, keypad, panel", "amr_base"],
    ["Only the profile (profiles/amr-qr-01.json)", "nothing - a restart is enough"],
], [0.6, 0.4]))
A(("p", "Then reload the web page with <b>Ctrl+Shift+R</b> (or the ↻ button) so the browser loads the new pages; a red \"Page error\" bar "
        "after an update usually means the old page was kept."))
A(("h2", "Back up the maps (GitHub, private repository amr-maps)"))
A(("code", "cd ~/amr_maps && git add -A && git commit -m \"maps $(date +%F)\" && git push"))
A(("p", "Do it after every new map revision, route or mission. To restore on a new PC: stop the service, "
        "<b>git clone</b> the repository to ~/amr_maps."))
A(("h2", "Restart and logs"))
A(("table", ["Task", "Command / place"], [
    ["Service state / live log", "systemctl status amr.service · journalctl -u amr.service -f"],
    ["Restart the software", "Home page Restart, or sudo systemctl restart amr.service"],
    ["Logs", "~/.amr/logs/base.log (drives, panel), layer.log (map, navigation), events.jsonl (what happened)"],
    ["Reports (Save report)", "~/.amr/reports"],
    ["Localisation loss reports", "~/.amr/loc_losses"],
    ["Settings of this vehicle", "~/agv_can/profiles/amr-qr-01.json, ~/agv_can/amr_ws/deploy/amr.env"],
], [0.32, 0.68]))

A(("h1", "Useful tools and fixes", True))
A(("table", ["Problem", "Tool / command"], [
    ["Clear a latched drive fault (stalled, encoder lost)", "ros2 service call /drives/ack_fault std_srvs/srv/Trigger"],
    ["Record a drive for analysis (send the folder to the engineer)", "~/agv_can/tools/run_log.sh, drive, Ctrl-C"],
    ["Does it pull to one side?", "python3 ~/agv_can/tools/straight_run.py"],
    ["Is the map the right length?", "python3 ~/agv_can/tools/map_scale.py"],
    ["Wheels vs lidar check", "python3 ~/agv_can/tools/scan_odom_sync.py"],
    ["Keypad not found", "ros2 run amr_base qr_keypad --list (service stopped)"],
    ["I/O, encoders, IMU bench tests", "ros2 run amr_base qr_calibrate io | enc | imu (service stopped)"],
], [0.45, 0.55]))
A(("p", "Before running a tool by hand: <b>source ~/agv_can/amr_ws/install/setup.bash</b> and <b>source ~/agv_can/amr_ws/env/vehicle.sh</b>. "
        "Tools that drive the motors need the service stopped and the AMR on blocks or in a clear area."))

A(("h1", "Vehicle settings", True))
A(("p", "The settings of this AMR are in <b>~/agv_can/profiles/amr-qr-01.json</b> (in the repository: profiles/amr-qr-01.json). Change them "
        "in the repository and update, or on the robot for a test; then <b>restart</b> the service. A value out of range is refused at start "
        "with the reason in the log - the AMR then does not start until it is fixed."))
A(("table", ["Setting (qr_base.*)", "Now", "What it does"], [
    ["route_v_mps", "0.70", "Speed of every straight (m/s). At most 95 % of the top speed the motors give"],
    ["arc_v_mps", "0.40", "Speed of arcs and the Go home curve without their own speed; never above route_v_mps"],
    ["home_slow_m", "1.5", "The last metres into the homepost run slow (end of the run only). 0 = off, at most 5"],
    ["home_slow_v_mps", "0.25", "The speed there"],
    ["keypad_*", "-", "The USB keypad: which device, its keys"],
], [0.28, 0.12, 0.6]))
A(("table", ["Setting (other)", "Now", "What it does"], [
    ["panel.destinations", "POS 1-4 → pos1 ... pos4", "The POS buttons and F1-F4: name and route id each"],
    ["Start check", "0.20 m / 10°", "How far from the route start START is accepted"],
    ["End-of-step check", "0.20 m / 8°", "How far from a step's end point a stop may be (also the wait point and Continue route from here)"],
    ["Relocalisation", "3 per run", "How often a lost position is searched again before FAULT"],
    ["Position correction check", "0.15 m / 5°, 75 % fit", "Bigger corrections need the scan to fit the map afterwards (Chapter 12)"],
    ["Scanner fields", "red ≈ 1.0 m, yellow ≈ 1.8 m", "Set in the SICK scanner itself (Safety Designer); test after any speed change"],
], [0.28, 0.24, 0.48]))
A(("note", "The check limits are set in amr_ws/src/amr_bringup/launch/navigation_layer.launch.py (AMR QR settings) - change them only with "
           "the software engineer, and test after each change."))

A(("h1", "Sharing the floor with the AGVs", True))
A(("p", "The AMR shares aisles with the magnetic-tape AGVs, and there is no room to pass. The AGVs keep the production line going, so they "
        "must never wait for the AMR. Rules for drawing the AMR's routes (status December 2026: routes and traffic control still being planned):"))
A(("fig", "traffic", None, 1.0))
A(("bul", [
    "<b>Same direction everywhere</b> on shared stretches, so nobody ever meets head-on or has to reverse.",
    "<b>The AMR yields.</b> It may block an AGV only by standing in front of it - behind an AGV it never can. So the AMR enters a shared "
    "stretch right after an AGV has passed and leaves before the next one catches up.",
    "<b>Keep stop points off the AGV line</b> (stop points B or C, Chapter 16) wherever there is room; a stop on the line holds every vehicle behind it.",
    "<b>Keep shared stretches short</b>; use the AMR's own track wherever it has one (the bottom aisle).",
    "<b>Merges</b> (where the AMR joins the AGV line) are the risky places: the scanners see each other late. The AMR waits on its own track, "
    "outside the AGVs' scanner fields.",
    "<b>An AMR fault on a shared stretch stops the line</b>: make localisation especially good there, and practise driving it out with the keypad.",
]))

A(("h1", "Quick reference card", True))
A(("table", ["", ""], [
    ["Start a mission", "Position READY · AMR on homepost · START (AUTO) · START (go)"],
    ["Go to a POS", "AUTO · Go to POS n (web) or F1-F4 · at the POS: Continue / START"],
    ["Stop now", "STOP (aborts, MANUAL) · E-stop (holds; release + START continues)"],
    ["Stopped by something in front", "Clear it - continues by itself"],
    ["WAITING", "Do the job, step clear, Continue / START"],
    ["FAULT", "Read reason · fix · Ack fault · Continue route from here · START"],
    ["Position lost", "Run page: set initial pose · check dots on walls · Confirm"],
    ["Drives OFF", "E-stop released? push mode off (Brakes ON)?"],
    ["Strange problem", "Alarms → Save report · note time and place · call the engineer"],
    ["After power-on", "Start-up map switches on by itself · set position · Confirm"],
    ["Cycle time", "Run page → Mission → Cycle time (Now, averages, CSV)"],
    ["End of shift", "STOP · Return to idle · park · PC shut down · power off"],
], [0.3, 0.7], False))
