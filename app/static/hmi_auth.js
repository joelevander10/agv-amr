/* Web HMI roles: ENGINEER button -> 4-digit PIN pad -> engineering mode (all pages).
 * EXIT ENG -> back to operator mode (HOME, MANUAL, ERRORS). The server enforces it
 * (app/app.py); this file only draws the PIN pad and moves the page along.
 * Plain ES5 for the AGV tablet's browser.
 */
(function () {
  var css =
    '.hmi-role-btn{flex:0 0 auto !important;padding:0 16px;font-size:17px !important;line-height:1.15;text-align:center;letter-spacing:1px !important;color:#ffd040 !important}' +
    '.hmi-role-btn.eng{background:#806000;color:#fff !important}' +
    '#hmi-pin-back{position:fixed;top:0;left:0;right:0;bottom:0;background:rgba(0,0,0,0.45);z-index:950;display:none}' +
    '#hmi-pin{position:fixed;top:60px;left:50%;width:380px;margin-left:-190px;z-index:951;display:none;font-family:Consolas,"Courier New",monospace;' +
    'background:#c0c0c0;border-top:3px solid #fff;border-left:3px solid #fff;border-right:3px solid #404040;border-bottom:3px solid #404040}' +
    '#hmi-pin .t{background:#000080;color:#fff;font-size:22px;font-weight:bold;padding:8px 14px;letter-spacing:2px}' +
    '#hmi-pin .d{margin:14px 16px 6px;background:#000;color:#40ff40;font-size:40px;letter-spacing:18px;text-align:center;height:56px;line-height:56px;border:2px inset #808080}' +
    '#hmi-pin .m{min-height:24px;margin:0 16px;font-size:17px;color:#a00000;font-weight:bold;text-align:center}' +
    '#hmi-pin .k{padding:8px 16px 16px;overflow:hidden}' +
    '#hmi-pin button{float:left;width:31%;margin:1.1%;height:64px;font-family:inherit;font-size:28px;font-weight:bold;background:#c0c0c0;cursor:pointer;' +
    'border-top:2px solid #fff;border-left:2px solid #fff;border-right:2px solid #404040;border-bottom:2px solid #404040}' +
    '#hmi-pin button:active{border-top-color:#404040;border-left-color:#404040;border-right-color:#fff;border-bottom-color:#fff}' +
    '#hmi-pin button.ok{background:#008000;color:#fff}#hmi-pin button.x{font-size:20px}';
  var st = document.createElement('style');
  st.appendChild(document.createTextNode(css));
  document.getElementsByTagName('head')[0].appendChild(st);

  var pin = '', box, disp, msg, back;

  function param(name) {
    var m = new RegExp('[?&]' + name + '=([^&]*)').exec(window.location.search);
    return m ? decodeURIComponent(m[1]) : '';
  }
  function safeNext() {
    var n = param('next');
    return (n && n.charAt(0) === '/' && n.charAt(1) !== '/') ? n : '';
  }
  function post(url, body, cb) {
    var x = new XMLHttpRequest();
    x.open('POST', url, true);
    x.setRequestHeader('Content-Type', 'application/json');
    x.onreadystatechange = function () {
      if (x.readyState !== 4) return;
      var d = {};
      try { d = JSON.parse(x.responseText); } catch (e) {}
      cb(x.status, d);
    };
    x.send(JSON.stringify(body || {}));
  }
  function show() {
    disp.innerHTML = '';
    for (var i = 0; i < 4; i++) disp.innerHTML += (i < pin.length ? '*' : '_');
  }
  function key(k) {
    if (k === 'C') { pin = ''; msg.innerHTML = ''; }
    else if (k === 'OK') { submit(); return; }
    else if (pin.length < 4) { pin += k; msg.innerHTML = ''; }
    show();
    if (pin.length === 4) submit();
  }
  function submit() {
    if (pin.length !== 4) { msg.innerHTML = 'Enter 4 digits'; return; }
    msg.innerHTML = 'Checking...';
    post('/api/hmi/login', { pin: pin }, function (status, d) {
      pin = ''; show();
      if (status === 200 && d.ok) {
        msg.innerHTML = '';
        var n = safeNext();
        if (n) window.location.href = n; else window.location.reload();
      } else {
        msg.innerHTML = d.error || ('Error ' + status);
      }
    });
  }
  function build() {
    back = document.createElement('div'); back.id = 'hmi-pin-back';
    box = document.createElement('div'); box.id = 'hmi-pin';
    box.innerHTML = '<div class="t">ENGINEERING MODE - PIN</div><div class="d" id="hmi-pin-d"></div>' +
      '<div class="m" id="hmi-pin-m"></div><div class="k" id="hmi-pin-k"></div>';
    document.body.appendChild(back); document.body.appendChild(box);
    disp = document.getElementById('hmi-pin-d'); msg = document.getElementById('hmi-pin-m');
    var keys = ['1','2','3','4','5','6','7','8','9','C','0','OK'], kd = document.getElementById('hmi-pin-k');
    for (var i = 0; i < keys.length; i++) {
      var b = document.createElement('button');
      b.innerHTML = keys[i] === 'C' ? 'CLEAR' : keys[i];
      if (keys[i] === 'OK') b.className = 'ok';
      if (keys[i] === 'C') b.className = 'x';
      b.onclick = (function (k) { return function () { key(k); }; })(keys[i]);
      kd.appendChild(b);
    }
    var c = document.createElement('button'); c.innerHTML = 'CANCEL'; c.className = 'x';
    c.style.width = '97.8%'; c.onclick = close; kd.appendChild(c);
    back.onclick = close;
  }
  function close() { if (box) { box.style.display = 'none'; back.style.display = 'none'; } pin = ''; }

  window.hmiPinPad = function () {
    if (!box) build();
    pin = ''; show(); msg.innerHTML = safeNext() ? 'That page needs engineering mode' : '';
    box.style.display = 'block'; back.style.display = 'block';
  };
  window.hmiExitEngineer = function () {
    post('/api/hmi/logout', {}, function () { window.location.href = '/'; });
  };
  document.addEventListener('keydown', function (e) {
    if (!box || box.style.display !== 'block') return;
    var k = e.key || '';
    if (/^[0-9]$/.test(k)) key(k);
    else if (k === 'Enter') key('OK');
    else if (k === 'Backspace' || k === 'Escape') { if (k === 'Escape') close(); else { pin = pin.slice(0, -1); show(); } }
  });

  // Redirected here from an engineering page: open the PIN pad at once.
  if (!window.HMI_ENGINEER && param('engineer') === '1') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', window.hmiPinPad);
    else window.hmiPinPad();
  }
  // On an engineering page: when engineering mode ends (timeout, other screen logged out), go home.
  if (window.HMI_ENGINEER) {
    var p = window.location.pathname;
    if (p !== '/' && p !== '/manual' && p !== '/errors') {
      setInterval(function () {
        var x = new XMLHttpRequest();
        x.open('GET', '/api/hmi/role?_=' + new Date().getTime(), true);
        x.onreadystatechange = function () {
          if (x.readyState !== 4 || x.status !== 200) return;
          try { if (JSON.parse(x.responseText).role !== 'engineer') window.location.href = '/'; } catch (e) {}
        };
        x.send();
      }, 30000);
    }
  }
})();
