/* Lidar pop-up for every HMI page.
 * Polls /api/state and shows WHY the lidar holds the AGV (AUTO RUNNING only):
 *   - INNER field  -> red card "AGV STOPPED - OBSTACLE"
 *   - not ready    -> red card "AGV STOPPED - LIDAR NOT READY"
 *   - area clear   -> green card with the drive-on countdown
 *   - OUTER/MIDDLE -> yellow strip "obstacle ahead - slowing down"
 * The card never blocks the page: clicks pass through the backdrop, so the
 * EMERGENCY / RESET buttons stay usable. HIDE hides it until the next stop.
 *
 * Plain ES5 (var, function, XMLHttpRequest): the AGV tablet's browser may be
 * old, and one unsupported keyword would stop the whole script.
 */
(function () {
  var css =
    '#obst-back{position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.25);z-index:900;pointer-events:none;display:none}' +
    '#obst-card{position:fixed;top:90px;left:4%;right:4%;max-width:760px;margin:0 auto;z-index:901;display:none;' +
    'font-family:Consolas,"Courier New",monospace;background:#c0c0c0;border-top:3px solid #fff;border-left:3px solid #fff;' +
    'border-right:3px solid #404040;border-bottom:3px solid #404040;box-shadow:0 8px 30px rgba(0,0,0,0.45)}' +
    '#obst-card .t{padding:14px 20px;font-size:34px;font-weight:bold;letter-spacing:2px;color:#fff}' +
    '#obst-card.stop .t{background:#c00000;-webkit-animation:obstBlink 1s steps(2) infinite;animation:obstBlink 1s steps(2) infinite}' +
    '#obst-card.clear .t{background:#008000}' +
    '#obst-card .b{padding:16px 22px;font-size:22px;line-height:1.4;color:#000}' +
    '#obst-card .big{font-size:44px;font-weight:bold;margin:6px 0}' +
    '#obst-card .f{padding:0 22px 16px;font-size:17px;color:#303030;overflow:hidden}' +
    '#obst-card .f span{float:left;line-height:44px}' +
    '#obst-card button{float:right;font-family:inherit;font-size:20px;font-weight:bold;padding:8px 22px;background:#c0c0c0;cursor:pointer;' +
    'border-top:2px solid #fff;border-left:2px solid #fff;border-right:2px solid #404040;border-bottom:2px solid #404040}' +
    '#obst-strip.off{background:#c00000;color:#fff;border-bottom-color:#600000}' +
    '#obst-strip{position:fixed;top:0;left:0;right:0;z-index:899;display:none;text-align:center;background:#f0c000;color:#000;' +
    'font:bold 24px Consolas,"Courier New",monospace;padding:8px;letter-spacing:1px;border-bottom:3px solid #806000}' +
    '@-webkit-keyframes obstBlink{50%{background:#800000}}@keyframes obstBlink{50%{background:#800000}}';
  var st = document.createElement('style');
  st.type = 'text/css';
  st.appendChild(document.createTextNode(css));
  document.getElementsByTagName('head')[0].appendChild(st);

  var back = document.createElement('div'); back.id = 'obst-back';
  var card = document.createElement('div'); card.id = 'obst-card';
  card.innerHTML = '<div class="t">&#9888; <span id="obst-title"></span></div>' +
                   '<div class="b" id="obst-body"></div>' +
                   '<div class="f"><span id="obst-since"></span><button id="obst-hide">HIDE</button></div>';
  var strip = document.createElement('div'); strip.id = 'obst-strip';
  document.body.appendChild(back);
  document.body.appendChild(card);
  document.body.appendChild(strip);

  var hiddenFor = null;      // the stop (its "since") the operator hid
  var lastSince = null;
  document.getElementById('obst-hide').onclick = function () { hiddenFor = lastSince; show(false); };

  function el(id) { return document.getElementById(id); }
  function show(on) { card.style.display = back.style.display = on ? 'block' : 'none'; }
  function beep() {
    try {
      var A = window.AudioContext || window.webkitAudioContext;
      if (!A) return;
      var a = new A(), o = a.createOscillator();
      o.frequency.value = 880; o.connect(a.destination);
      o.start(0); o.stop(a.currentTime + 0.25);
    } catch (e) { /* browser blocks sound until the page was touched */ }
  }

  function update(agv) {
    var ls = agv.lidar_stop;
    var running = agv.mode === 'running' || agv.mode === 'manual';
    var manual = !!(ls && ls.manual);
    var forced = agv.do_forced || [], ftxt = '', fi;
    for (fi = 0; fi < forced.length; fi++) {
      ftxt += (fi ? ', ' : '') + 'DO' + forced[fi][0] + (forced[fi][1] ? ' ON' : ' OFF');
    }
    if (agv.lidar_enabled === false || forced.length) {
      strip.className = 'off';
      strip.innerHTML = (agv.lidar_enabled === false
          ? '&#9888; LIDAR SAFETY OFF &mdash; AGV WILL NOT STOP FOR OBSTACLES (PARAMS &rarr; LIDAR SAFETY)' : '') +
        (agv.lidar_enabled === false && forced.length ? '<br>' : '') +
        (forced.length ? '&#9888; DEBUG: OUTPUT FORCED &mdash; ' + ftxt + ' (IO &rarr; RELEASE ALL)' : '');
      strip.style.display = 'block';
    } else if (running && !ls && (agv.lidar_zone === 'outer' || agv.lidar_zone === 'middle')) {
      strip.className = '';
      var pct = agv.lidar_zone === 'outer' ? agv.lidar_outer_percent : agv.lidar_middle_percent;
      strip.innerHTML = '&#9888; OBSTACLE AHEAD &mdash; SLOWING DOWN TO ' + Math.round(pct || 0) + ' %';
      strip.style.display = 'block';
    } else {
      strip.style.display = 'none';
    }
    if (!ls) { show(false); lastSince = null; hiddenFor = null; return; }
    if (ls.since !== lastSince && ls.reason !== 'clear') beep();
    lastSince = ls.since;
    if (hiddenFor !== null && hiddenFor === ls.since) return;
    var delay = agv.lidar_resume_delay_s;
    if (ls.reason === 'inner') {
      card.className = 'stop';
      el('obst-title').innerHTML = 'AGV STOPPED &mdash; OBSTACLE';
      el('obst-body').innerHTML = manual
        ? 'Something is in the <b>stop field</b> in front of the AGV.<br>FORWARD is blocked &mdash; REVERSE and TURN still work. ' +
          'Forward works again ' + delay + ' s after the area is clear.'
        : 'Something is in the <b>stop field</b> in front of the AGV.<br>' +
          'Remove it or step away. The AGV drives on <b>by itself ' + delay + ' s</b> after the area is clear.';
    } else if (ls.reason === 'fault') {
      card.className = 'stop';
      el('obst-title').innerHTML = 'AGV STOPPED &mdash; LIDAR NOT READY';
      el('obst-body').innerHTML = 'The lidar does not report ready.<br>' +
        'Check its power, cable and window. ' + (manual ? 'FORWARD works again' : 'The AGV drives on') +
        ' when the lidar is ready again.' + (manual ? ' REVERSE and TURN still work.' : '');
    } else {
      card.className = 'clear';
      el('obst-title').innerHTML = 'AREA CLEAR';
      var r = (ls.resume_in === null || ls.resume_in === undefined) ? 0 : ls.resume_in;
      el('obst-body').innerHTML = (manual ? 'Keep clear &mdash; FORWARD works again in' : 'Keep clear &mdash; the AGV drives on in') +
        '<div class="big">' + Number(r).toFixed(1) + ' s</div>';
    }
    var s = ls.since ? Math.max(0, Math.round(new Date().getTime() / 1000 - ls.since)) : null;
    el('obst-since').innerHTML = s === null ? '' : 'stopped for ' + s + ' s';
    show(true);
  }

  function poll() {
    var x = new XMLHttpRequest();
    x.open('GET', '/api/state?_=' + new Date().getTime(), true);
    x.timeout = 2000;
    x.onload = function () {
      if (x.status !== 200) return;
      try { var d = JSON.parse(x.responseText); if (d && d.agv) update(d.agv); } catch (e) { }
    };
    x.send();
  }
  poll();
  setInterval(poll, 400);
})();
