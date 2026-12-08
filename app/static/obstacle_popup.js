/* Lidar pop-up for every HMI page.
 * Polls /api/state and shows WHY the AGV is held by the lidar:
 *   - INNER field  -> red card "AGV STOPPED - OBSTACLE"
 *   - not ready    -> red card "AGV STOPPED - LIDAR NOT READY"
 *   - area clear   -> green card with the drive-on countdown
 *   - OUTER/MIDDLE -> yellow strip "obstacle ahead - slowing down"
 * The card never blocks the page: clicks pass through the backdrop, so the
 * EMERGENCY / RESET buttons stay usable. HIDE hides it until the next stop.
 */
(function () {
  const css = `
  #obst-back { position: fixed; inset: 0; background: rgba(0,0,0,0.25); z-index: 900; pointer-events: none; display: none; }
  #obst-card { position: fixed; top: 90px; left: 50%; transform: translateX(-50%); width: min(760px, 92vw);
    z-index: 901; display: none; font-family: Consolas, 'Courier New', monospace; background: #c0c0c0;
    border-top: 3px solid #fff; border-left: 3px solid #fff; border-right: 3px solid #404040; border-bottom: 3px solid #404040;
    box-shadow: 0 8px 30px rgba(0,0,0,0.45); }
  #obst-card .t { padding: 14px 20px; font-size: 34px; font-weight: bold; letter-spacing: 2px; color: #fff; display: flex; align-items: center; gap: 16px; }
  #obst-card.stop .t { background: #c00000; animation: obstBlink 1s steps(2) infinite; }
  #obst-card.clear .t { background: #008000; }
  #obst-card .b { padding: 16px 22px; font-size: 22px; line-height: 1.4; color: #000; }
  #obst-card .big { font-size: 44px; font-weight: bold; margin: 6px 0; }
  #obst-card .f { display: flex; justify-content: space-between; align-items: center; padding: 0 22px 16px; font-size: 17px; color: #303030; }
  #obst-card button { font-family: inherit; font-size: 20px; font-weight: bold; padding: 8px 22px; background: #c0c0c0; cursor: pointer;
    border-top: 2px solid #fff; border-left: 2px solid #fff; border-right: 2px solid #404040; border-bottom: 2px solid #404040; }
  #obst-strip { position: fixed; top: 0; left: 0; right: 0; z-index: 899; display: none; text-align: center;
    background: #f0c000; color: #000; font: bold 24px Consolas, 'Courier New', monospace; padding: 8px; letter-spacing: 1px;
    border-bottom: 3px solid #806000; }
  @keyframes obstBlink { 50% { background: #800000; } }`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  const back = document.createElement('div'); back.id = 'obst-back';
  const card = document.createElement('div'); card.id = 'obst-card';
  card.innerHTML = '<div class="t"><span>&#9888;</span><span id="obst-title"></span></div>' +
                   '<div class="b" id="obst-body"></div>' +
                   '<div class="f"><span id="obst-since"></span><button id="obst-hide">HIDE</button></div>';
  const strip = document.createElement('div'); strip.id = 'obst-strip';
  document.body.append(back, card, strip);

  let hiddenFor = null;      // the stop (its "since") the operator hid
  let lastSince = null;
  document.getElementById('obst-hide').onclick = () => { hiddenFor = lastSince; show(false); };

  function beep() {
    try {
      const a = new (window.AudioContext || window.webkitAudioContext)();
      const o = a.createOscillator(); o.frequency.value = 880; o.connect(a.destination);
      o.start(); o.stop(a.currentTime + 0.25);
    } catch (e) { /* browser blocks sound until the page was touched */ }
  }
  function show(on) { card.style.display = back.style.display = on ? 'block' : 'none'; }

  function update(agv) {
    const ls = agv.lidar_stop;
    const running = agv.mode === 'running';
    // yellow strip: slowing down for an obstacle (OUTER / MIDDLE field)
    if (running && !ls && (agv.lidar_zone === 'outer' || agv.lidar_zone === 'middle')) {
      const pct = agv.lidar_zone === 'outer' ? agv.lidar_outer_percent : agv.lidar_middle_percent;
      strip.textContent = '⚠ OBSTACLE AHEAD — SLOWING DOWN TO ' + Math.round(pct) + ' %';
      strip.style.display = 'block';
    } else {
      strip.style.display = 'none';
    }
    if (!ls) { show(false); lastSince = null; hiddenFor = null; return; }
    if (ls.since !== lastSince && ls.reason !== 'clear') beep();
    lastSince = ls.since;
    if (hiddenFor !== null && hiddenFor === ls.since) return;
    const delay = agv.lidar_resume_delay_s;
    if (ls.reason === 'inner') {
      card.className = 'stop';
      document.getElementById('obst-title').textContent = 'AGV STOPPED — OBSTACLE';
      document.getElementById('obst-body').innerHTML =
        'Something is in the <b>stop field</b> in front of the AGV.<br>' +
        'Remove it or step away. The AGV drives on <b>by itself ' + delay + ' s</b> after the area is clear.';
    } else if (ls.reason === 'fault') {
      card.className = 'stop';
      document.getElementById('obst-title').textContent = 'AGV STOPPED — LIDAR NOT READY';
      document.getElementById('obst-body').innerHTML =
        'The lidar does not report ready.<br>Check its power, cable and window. The AGV drives on when the lidar is ready again.';
    } else {
      card.className = 'clear';
      document.getElementById('obst-title').textContent = 'AREA CLEAR';
      document.getElementById('obst-body').innerHTML =
        'Keep clear — the AGV drives on in<div class="big">' + (ls.resume_in ?? 0).toFixed(1) + ' s</div>';
    }
    const s = ls.since ? Math.max(0, Math.round(Date.now() / 1000 - ls.since)) : null;
    document.getElementById('obst-since').textContent = s === null ? '' : 'stopped for ' + s + ' s';
    show(true);
  }

  function poll() {
    fetch('/api/state').then(r => r.json()).then(d => { if (d && d.agv) update(d.agv); }).catch(() => {});
  }
  poll(); setInterval(poll, 400);
})();
