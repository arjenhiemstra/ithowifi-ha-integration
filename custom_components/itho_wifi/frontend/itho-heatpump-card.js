/* Itho heat pump card: the system overview of the add-on's landing page, drawn from the
 * Home Assistant entities of one IthoWiFi device. Served by the itho_wifi integration.
 *
 *   type: custom:itho-heatpump-card
 *   device_id: <device id of the add-on>   (optional, the first heat pump is used otherwise)
 *   title: Heat pump                        (optional)
 *   tiles: true                             (optional, the refrigerant and energy tiles)
 */
(function () {
  'use strict';

  // Candidate status keys per concept: first present key wins. Full labels and normalized keys both match.
  var WPD = {
    outside: ['Outside temp (°C)'],
    room: ['Room temp (°C)'],
    roomSet: ['Requested room temp (°C)'],
    chSup: ['CV supply temp (°C)', 'HP supply temperature (°C)'],
    chRet: ['CV return temp (°C)', 'HP return temperature (°C)'],
    chFlow: ['Flow sensor (lt_hr)'],
    chPress: ['CV pressure (Bar)'],
    chPump: ['Cv pump (%)', 'Pump speed'],
    srcIn: ['Temp from source (°C)'],
    srcOut: ['Temp to source (°C)'],
    srcFlow: [],
    srcPump: ['Well pump (%)'],
    dhwTop: ['Boiler temp up (°C)'],
    dhwBot: ['Boiler temp down (°C)'],
    dhwPump: ['Boiler pump (%)'],
    dhwMode: [],
    demand: ['Heat demand total (%)', 'Heat demand thermost. (%)'],
    coolDemand: [],
    compSpeed: ['Compressor speed (Hz)'],
    compOn: ['Compressor'],
    fan: ['Fan speed (rpm)'],
    zoneReq: ['Request OT zone 1'],
    superheat: ['Super heating (°C)'],
    exv: ['EXV expansion valve position (steps)', 'Expansion valve position (steps)', 'Expansion valve (pls)'],
    mixTemp: ['HP mix temperature (°C)'],
    hxWater: ['Water side heat exchanger temperature (°C)'],
    hxAir: ['Air side heat exchanger temperature (°C)'],
    airTemp: ['Measured air mix temperature (°C)'],
    hpMode: ['HP mode'],
    power: [],
    thermal: [],
    cop: [],
    evap: ['Evaporator temp (°C)', 'Calculated evaporation temp CV (°C)'],
    suction: ['Suction gas temp (°C)', 'Suction temperature (°C)'],
    cond: ['Calculated CV condensation temp (°C)'],
    discharge: ['Compressed gas temp (°C)', 'Discharge temperature (°C)'],
    element: ['Element'],
    status5g: ['Status', 'HP state'],
    eCh: ['E-consumption during heating (kWh)', 'E-consumption heating (kWh)'],
    eDhw: ['E-consumption during DHW (kWh)', 'E-consumption DHW (kWh)'],
    eCool: ['E-consumption during cooling (kWh)', 'E-consumption cooling (kWh)'],
    eStandby: ['E-consumption during stand-by (kWh)', 'E-consumption stand-by (kWh)'],
    eComp: [],
    eSrcOut: ['Energy out of source (MWh)'],
    eSrcIn: ['Energy returned to source (MWh)'],
    hComp: ['Compressor on (h)'],
    nComp: ['Compressor starts'],
    hCh: ['CH mode (h)'],
    hDhw: ['DHW mode (h)']
  };
  var TILES = [
    ['evap', 'Evaporating temperature'], ['suction', 'Suction gas temperature'],
    ['cond', 'Condensation temperature'], ['discharge', 'Discharge temperature'],
    ['chPress', 'CH water pressure'], ['thermal', 'Thermal power'],
    ['hxWater', 'Water side heat exchanger'], ['hxAir', 'Air side heat exchanger'], ['superheat', 'Superheat'],
    ['exv', 'Expansion valve'], ['mixTemp', 'Mix temperature']
  ];
  var TILES_E = [
    ['eCh', 'Heating'], ['eDhw', 'Hot water'], ['eCool', 'Cooling'], ['eStandby', 'Standby'], ['eComp', 'Compressor'],
    ['eSrcOut', 'From source'], ['eSrcIn', 'To source'], ['hComp', 'Compressor hours'], ['nComp', 'Compressor starts'], ['hCh', 'Heating hours'], ['hDhw', 'Hot water hours']
  ];
  var STATUS5G = ['Init', 'Off', 'Heating', 'Hot water', 'Cooling', 'Venting'];

  var STYLE = [
    ':host { display: block; }',
    'ha-card { padding: 12px 16px 16px; }',
    '.hd { display: flex; flex-wrap: wrap; align-items: center; gap: .5em 1em; margin: 0 0 .5em; }',
    '.hd h2 { margin: 0; font-size: 1.3em; font-weight: 400; color: var(--primary-text-color); }',
    '.mode { display: inline-block; padding: .2em .8em; border-radius: 1em; background: #e5e7eb; color: #222; font-weight: 600; }',
    '.mode.heat { background: #f9c7a8; } .mode.dhw { background: #fde68a; } .mode.cool { background: #bfdbfe; } .mode.off { background: #e5e7eb; } .mode.alert { background: #fca5a5; }',
    '.hidden { display: none; }',
    '.sub { color: var(--secondary-text-color); font-size: .9em; }',
    'svg { width: 100%; height: auto; display: block; max-width: 720px; margin: 0 auto; }',
    'svg text { font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif); fill: var(--primary-text-color); }',
    'svg .lbl { font-size: 11px; fill: var(--secondary-text-color); }',
    'svg .val { font-size: 15px; font-weight: 600; }',
    'svg .big { font-size: 18px; font-weight: 700; }',
    'svg .pipe { fill: none; stroke-width: 6; stroke-linecap: round; stroke-linejoin: round; }',
    'svg .warm { stroke: #e2714c; } svg .cool { stroke: #4a90d9; } svg .dhwp { stroke: #e0a93a; }',
    'svg .flow { stroke-dasharray: 10 8; } svg .flow.on { animation: wpuflow 1.2s linear infinite; }',
    '@keyframes wpuflow { to { stroke-dashoffset: -18; } }',
    'svg .box { fill: var(--card-background-color, #fafafa); stroke: #999; stroke-width: 1.5; }',
    'svg .comp { fill: var(--card-background-color, #fff); stroke: #666; stroke-width: 2; } svg .comp.on { stroke: #e2714c; }',
    'svg .rotor { fill: none; stroke: #999; stroke-width: 3; transform-origin: 320px 200px; }',
    'svg .rotor.on { stroke: #e2714c; animation: wpuspin 1.6s linear infinite; }',
    '@keyframes wpuspin { to { transform: rotate(360deg); } }',
    '.paused svg .flow.on, .paused svg .rotor.on { animation-play-state: paused; }',
    'svg .house { fill: var(--card-background-color, #fff); stroke: #777; stroke-width: 1.5; }',
    'svg .ground { fill: #d9c9a6; }',
    'svg .tank { fill: #fff8e6; stroke: #b98a2c; stroke-width: 1.5; } svg .tank ~ text { fill: #333; }',
    'svg .heater { fill: none; stroke: #e2714c; stroke-width: 2; opacity: .25; } svg .heater.on { opacity: 1; }',
    '.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: .6em; margin: .6em 0 0; }',
    '.tile { border: 1px solid var(--divider-color, #e3e3e3); border-radius: 8px; padding: .5em .7em; min-height: 3.4em; }',
    '.tile .k { color: var(--secondary-text-color); font-size: .78em; line-height: 1.2; }',
    '.tile .v { font-size: 1.2em; font-weight: 600; margin-top: .15em; }',
    '.tile .v small { font-size: .6em; font-weight: 400; color: var(--secondary-text-color); margin-left: .2em; }',
    'h3 { margin: 1em 0 .3em; font-size: 1em; color: var(--secondary-text-color); border-bottom: 1px solid var(--divider-color, #eee); padding-bottom: .2em; }',
    '.empty { color: var(--secondary-text-color); padding: 1em 0; }'
  ].join('\n');

  var SVG = '<svg id="wpd-svg" viewBox="0 0 720 400" xmlns="http://www.w3.org/2000/svg" aria-label="Heat pump schematic">' +
    '<g id="wpd-g-ground">' +
    '<rect class="ground" x="0" y="300" width="720" height="100"></rect>' +
    '<text class="lbl" x="12" y="318" style="fill:#555">ground source</text>' +
    '<circle cx="44" cy="44" r="16" fill="#fde68a" stroke="#e0a93a" stroke-width="1.5"></circle>' +
    '<text class="lbl" x="68" y="38">outside</text><text class="val" id="wpd-outside" x="68" y="56">-</text>' +
    '<path id="wpd-src-in" class="pipe cool flow" d="M 120 390 L 120 250 L 250 250"></path>' +
    '<path id="wpd-src-out" class="pipe cool flow" d="M 250 280 L 150 280 L 150 390"></path>' +
    '<text class="lbl" x="128" y="238">from source</text><text class="val" id="wpd-src-in-t" x="128" y="222">-</text>' +
    '<text class="lbl" x="160" y="298">to source</text><text class="val" id="wpd-src-out-t" x="160" y="278" dy="-4">-</text>' +
    '<text class="lbl" x="18" y="372" style="fill:#555">flow</text><text class="val" id="wpd-src-flow" x="18" y="390" style="fill:#333">-</text>' +
    '<text class="lbl" x="18" y="342" style="fill:#555">pump</text><text class="val" id="wpd-src-pump" x="18" y="358" style="fill:#333">-</text>' +
    '</g>' +
    '<g id="wpd-g-air" style="display:none">' +
    '<rect class="box" x="30" y="130" width="170" height="120" rx="8"></rect>' +
    '<text class="lbl" x="115" y="148" text-anchor="middle">outdoor unit</text>' +
    '<circle class="comp" cx="78" cy="198" r="28"></circle>' +
    '<g id="wpd-fan" class="rotor" style="transform-origin: 78px 198px"><path d="M 78 170 L 78 226 M 50 198 L 106 198 M 58 178 L 98 218 M 58 218 L 98 178"></path></g>' +
    '<text class="lbl" x="118" y="180">fan</text><text class="val" id="wpd-fan-v" x="118" y="198">-</text>' +
    '<text class="lbl" x="118" y="222">air</text><text class="val" id="wpd-air-t" x="118" y="240">-</text>' +
    '<path id="wpd-air-in" class="pipe cool flow" d="M 200 170 L 250 170"></path>' +
    '<path id="wpd-air-out" class="pipe warm flow" d="M 250 210 L 200 210"></path>' +
    '</g>' +
    '<rect class="box" x="250" y="120" width="140" height="180" rx="10"></rect>' +
    '<text class="lbl" x="320" y="140" text-anchor="middle">heat pump</text>' +
    '<circle id="wpd-comp" class="comp" cx="320" cy="200" r="34"></circle>' +
    '<g id="wpd-rotor" class="rotor"><path d="M 320 172 L 320 228 M 292 200 L 348 200 M 300 180 L 340 220 M 300 220 L 340 180"></path></g>' +
    '<text class="lbl" x="320" y="252" text-anchor="middle">compressor</text>' +
    '<text class="val" id="wpd-comp-v" x="320" y="270" text-anchor="middle">-</text>' +
    '<text class="lbl" x="320" y="290" text-anchor="middle" id="wpd-comp-sub"></text>' +
    '<path id="wpd-elem" class="heater" d="M 262 160 l 8 -8 l 8 8 l 8 -8 l 8 8 l 8 -8 l 8 8"></path>' +
    '<text class="lbl" x="262" y="172" id="wpd-elem-lbl" style="display:none">element on</text>' +
    '<path id="wpd-ch-out" class="pipe warm flow" d="M 390 160 L 470 160 L 470 90 L 560 90"></path>' +
    '<path id="wpd-ch-in" class="pipe warm flow" d="M 560 120 L 500 120 L 500 190 L 390 190"></path>' +
    '<text class="lbl" x="398" y="150">supply</text><text class="val" id="wpd-ch-sup" x="398" y="135" dy="-2">-</text>' +
    '<text class="lbl" x="398" y="210">return</text><text class="val" id="wpd-ch-ret" x="398" y="227">-</text>' +
    '<path class="house" d="M 560 70 L 640 20 L 720 70 L 720 150 L 560 150 Z"></path>' +
    '<text class="lbl" id="wpd-room-l" x="640" y="92" text-anchor="middle">room</text>' +
    '<text class="big" id="wpd-room" x="640" y="114" text-anchor="middle">-</text>' +
    '<text class="lbl" id="wpd-room-set" x="640" y="132" text-anchor="middle"></text>' +
    '<text class="lbl" id="wpd-demand-l" x="568" y="170">demand</text><text class="val" id="wpd-demand" x="568" y="188">-</text>' +
    '<text class="lbl" id="wpd-ch-flow-l" x="640" y="170">flow</text><text class="val" id="wpd-ch-flow" x="640" y="188">-</text>' +
    '<g id="wpd-g-dhw">' +
    '<path id="wpd-dhw-out" class="pipe dhwp flow" d="M 390 240 L 450 240 L 450 300 L 560 300"></path>' +
    '<path id="wpd-dhw-in" class="pipe dhwp flow" d="M 560 330 L 430 330 L 430 270 L 390 270"></path>' +
    '<rect class="tank" x="560" y="220" width="130" height="150" rx="18"></rect>' +
    '<text class="lbl" x="625" y="240" text-anchor="middle">hot water</text>' +
    '<text class="val" id="wpd-dhw-top" x="625" y="268" text-anchor="middle">-</text>' +
    '<text class="val" id="wpd-dhw-bot" x="625" y="332" text-anchor="middle">-</text>' +
    '<text class="lbl" id="wpd-dhw-mode" x="625" y="356" text-anchor="middle"></text>' +
    '<text class="lbl" x="398" y="258">dhw</text>' +
    '</g></svg>';

  function splitUnit(label) {
    var a = label.lastIndexOf('('), b = label.lastIndexOf(')');
    if (a > 0 && b > a) return [label.substring(0, a).trim(), label.substring(a + 1, b)];
    return [label, ''];
  }
  function slug(label) {
    var parts = splitUnit(label), s = parts[0].toLowerCase().split(' ').join('-');
    if (parts[1]) s += '_' + (parts[1] === '%' ? 'perc' : parts[1].toLowerCase().replace(/[^a-z0-9]/g, ''));
    return s;
  }
  function num(v) { var n = parseFloat(v); return isNaN(n) ? null : n; }
  function isNa(v) { var n = num(v); return n === null || n >= 300 || n <= -300; }
  function fmt(v, unit) {
    var n = num(v);
    if (n === null) return (v === undefined || v === null) ? '-' : String(v);
    if (unit === '°C' || unit === 'K' || unit === 'bar' || unit === 'Bar') return isNa(n) ? 'n/a' : n.toFixed(1);
    if (Math.abs(n) >= 100 || n === Math.round(n)) return String(Math.round(n));
    return n.toFixed(1);
  }
  function tile(name, label) {
    return '<div class="tile" id="wpd-tile-' + name + '"><div class="k">' + label + '</div><div class="v">-</div></div>';
  }

  // Card editor: a form with the options; values equal to the default are left out of the card config
  function defineEditor(tag, schema, labels, defaults) {
    if (customElements.get(tag)) return;
    customElements.define(tag, class extends HTMLElement {
      setConfig(config) { this._config = config; this._draw(); }
      set hass(hass) { this._hass = hass; this._draw(); }
      _draw() {
        if (!this._hass || !this._config) return;
        var self = this;
        if (!this._form) {
          this._form = document.createElement('ha-form');
          this._form.schema = schema;
          this._form.computeLabel = function (s) { return labels[s.name] || s.name; };
          this._form.addEventListener('value-changed', function (e) {
            e.stopPropagation();
            var c = Object.assign({}, e.detail.value);
            Object.keys(c).forEach(function (k) { if (c[k] === defaults[k] || c[k] === '' || c[k] === undefined || c[k] === null) delete c[k]; });
            self.dispatchEvent(new CustomEvent('config-changed', { detail: { config: c }, bubbles: true, composed: true }));
          });
          this.appendChild(this._form);
        }
        this._form.hass = this._hass;
        this._form.data = Object.assign({}, defaults, this._config);
      }
    });
  }

  class IthoHeatpumpCard extends HTMLElement {
    static getStubConfig(hass) {
      var dev = IthoHeatpumpCard.findDevice(hass);
      return dev ? { device_id: dev } : {};
    }
    static getConfigElement() { return document.createElement('itho-heatpump-card-editor'); }

    // The first device with the heat pump fault entity of the itho_wifi integration
    static findDevice(hass) {
      if (!hass || !hass.entities) return null;
      var ids = Object.keys(hass.entities);
      for (var i = 0; i < ids.length; i++) {
        var e = hass.entities[ids[i]];
        if (e.platform !== 'itho_wifi') continue;
        var st = hass.states[ids[i]];
        if (st && st.attributes && (st.attributes.itho_key === 'wpu_fault' || st.attributes.itho_key === 'mode')) return e.device_id;
      }
      return null;
    }

    setConfig(config) {
      this._config = Object.assign({ tiles: true }, config || {});
      this._matched = {};
      this._render();
    }

    getCardSize() { return 8; }

    // The animations repaint the drawing every frame, also when the card is out of view. On a phone that
    // makes the dashboard stutter, so they only run while the card is in view and the page is not scrolled.
    connectedCallback() {
      var self = this;
      this._visible = true;
      this._busy = false;
      if (window.IntersectionObserver) {
        this._io = new IntersectionObserver(function (e) { self._visible = e[e.length - 1].isIntersecting; self._anim(); });
        this._io.observe(this);
      }
      this._onScroll = function () {
        clearTimeout(self._busyTimer);
        self._busyTimer = setTimeout(function () { self._busy = false; self._anim(); }, 300);
        if (!self._busy) { self._busy = true; self._anim(); }
      };
      this._onVis = function () { self._anim(); };
      window.addEventListener('scroll', this._onScroll, { capture: true, passive: true });
      window.addEventListener('touchmove', this._onScroll, { capture: true, passive: true });
      document.addEventListener('visibilitychange', this._onVis);
      this._anim();
    }

    disconnectedCallback() {
      if (this._io) this._io.disconnect();
      clearTimeout(this._busyTimer);
      window.removeEventListener('scroll', this._onScroll, { capture: true });
      window.removeEventListener('touchmove', this._onScroll, { capture: true });
      document.removeEventListener('visibilitychange', this._onVis);
    }

    _anim() {
      var draw = this.shadowRoot && this.shadowRoot.getElementById('wpd-body');
      if (!draw) return;
      var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      var run = (!this._config || this._config.animation !== false) && !still && this._visible !== false && !this._busy && !document.hidden;
      draw.classList.toggle('paused', !run);
      var svg = draw.querySelector('svg');
      if (svg && svg.pauseAnimations) { if (run) svg.unpauseAnimations(); else svg.pauseAnimations(); }
    }

    set hass(hass) {
      this._hass = hass;
      if (!this._root) this._render();
      this._update();
    }

    _render() {
      if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
      this.shadowRoot.innerHTML = '<style>' + STYLE + '</style><ha-card>' +
        '<div class="hd"><h2 id="wpd-title"></h2><span id="wpd-mode" class="mode off">-</span>' +
        '<span id="wpd-fault" class="mode alert hidden"></span><span id="wpd-sub" class="sub"></span></div>' +
        '<div id="wpd-body">' + SVG +
        '<h3 id="wpd-h-main">Refrigerant circuit</h3><div id="wpd-tiles" class="tiles">' + TILES.map(function (t) { return tile(t[0], t[1]); }).join('') + '</div>' +
        '<h3 id="wpd-h-energy">Energy</h3><div id="wpd-tiles-energy" class="tiles">' + TILES_E.map(function (t) { return tile(t[0], t[1]); }).join('') + '</div>' +
        '</div><div id="wpd-empty" class="empty hidden"></div></ha-card>';
      this._root = this.shadowRoot;
      this._anim();
    }

    $(id) { return this._root ? this._root.getElementById(id) : null; }
    setText(id, t) { var el = this.$(id); if (el) el.textContent = t; }
    setOn(id, on) { var el = this.$(id); if (el) el.classList.toggle('on', !!on); }
    show(id, on) { var el = this.$(id); if (el) el.style.display = on ? '' : 'none'; }

    // Status values of the device keyed by the add-on's status key (the itho_key attribute)
    _collect() {
      var hass = this._hass, x = {}, fault = null, devtype = '';
      var device = (this._config && this._config.device_id) || IthoHeatpumpCard.findDevice(hass);
      if (!device || !hass.entities) return { x: x, fault: fault, device: device, devtype: devtype };
      var ids = Object.keys(hass.entities);
      for (var i = 0; i < ids.length; i++) {
        var e = hass.entities[ids[i]];
        if (e.device_id !== device) continue;
        var st = hass.states[ids[i]];
        if (!st || !st.attributes) continue;
        var key = st.attributes.itho_key;
        if (!key) continue;
        if (key === 'wpu_fault') { fault = st; continue; }
        if (key === 'mode' || key === 'compressor' || key === 'element' || key === 'wpu_current_fault') continue;
        if (st.state !== 'unavailable' && st.state !== 'unknown') x[key] = st.state;
        if (st.attributes.device_type) devtype = st.attributes.device_type;
      }
      return { x: x, fault: fault, device: device, devtype: devtype };
    }

    pick(x, name) {
      var keys = WPD[name] || [];
      for (var i = 0; i < keys.length; i++) {
        if (keys[i] in x) { this._matched[name] = keys[i]; return x[keys[i]]; }
        var sl = slug(keys[i]);
        if (sl in x) { this._matched[name] = keys[i]; return x[sl]; }
      }
      return undefined;
    }
    unitOf(name) {
      var k = this._matched[name] || (WPD[name] && WPD[name][0]) || '';
      var u = splitUnit(k)[1];
      return u === 'lt_hr' ? 'l/h' : u;
    }

    _update() {
      if (!this._hass || !this._root) return;
      var self = this, c = this._collect(), x = c.x;
      var pick = function (n) { return self.pick(x, n); };
      var empty = this.$('wpd-empty'), body = this.$('wpd-body');
      if (!c.device || !Object.keys(x).length) {
        if (empty) { empty.textContent = c.device ? 'No heat pump values on this device yet.' : 'No IthoWiFi heat pump found. Set device_id in the card configuration.'; empty.classList.remove('hidden'); }
        if (body) body.style.display = 'none';
        return;
      }
      if (empty) empty.classList.add('hidden');
      if (body) body.style.display = '';

      var aw = pick('fan') !== undefined || c.devtype === 'AWHeatpump';
      this.setText('wpd-title', this._config.title || (aw ? 'Air to water heat pump' : 'Heat pump'));

      // mode
      var modeTxt = '-', st = pick('status5g');
      if (st !== undefined) { var n = num(st); modeTxt = STATUS5G[n] || ('Status ' + n); }
      else if (aw && pick('hpMode') !== undefined) modeTxt = 'Mode ' + pick('hpMode');
      var low = modeTxt.toLowerCase();
      var modeCls = low.indexOf('heating') >= 0 ? 'heat' : low.indexOf('hot water') >= 0 ? 'dhw' : (low.indexOf('cool') >= 0 || low.indexOf('defrost') >= 0) ? 'cool' : 'off';
      var mEl = this.$('wpd-mode'); if (mEl) { mEl.textContent = modeTxt; mEl.className = 'mode ' + modeCls; }

      // fault badge
      var fEl = this.$('wpd-fault');
      if (fEl) {
        var active = (c.fault && c.fault.attributes.active) || [];
        if (c.fault && c.fault.state === 'on' && active.length) {
          var txt = active.map(function (a) { return a.text || ('fault ' + a.code); });
          fEl.textContent = 'Fault: ' + txt[0] + (txt.length > 1 ? ' +' + (txt.length - 1) : '');
          fEl.title = txt.join(', ');
          fEl.classList.remove('hidden');
        } else { fEl.classList.add('hidden'); fEl.textContent = ''; }
      }

      // compressor and element
      var speed = num(pick('compSpeed')), compOn;
      if (pick('compOn') !== undefined) compOn = num(pick('compOn')) > 0;
      else compOn = speed !== null && speed > 0;
      this.setOn('wpd-comp', compOn); this.setOn('wpd-rotor', compOn);
      this.setText('wpd-comp-v', speed !== null ? fmt(speed) + ' ' + this.unitOf('compSpeed') : (compOn ? 'on' : 'off'));
      var p = num(pick('power')), cop = num(pick('cop'));
      this.setText('wpd-comp-sub', (p !== null ? Math.round(p) + ' W' : '') + (cop !== null && cop > 0 ? (p !== null ? ' · ' : '') + 'COP ' + cop.toFixed(1) : ''));
      var elemOn = num(pick('element')) > 0;
      this.setOn('wpd-elem', elemOn); this.show('wpd-elem-lbl', elemOn);

      // flows
      var heating = low.indexOf('heating') >= 0 || low.indexOf('cool') >= 0, dhw = low.indexOf('hot water') >= 0;
      var chPump = num(pick('chPump')), srcPump = num(pick('srcPump')), dhwPump = num(pick('dhwPump'));
      var srcOn = srcPump !== null ? srcPump > 0 : compOn;
      var chOn = chPump !== null ? chPump > 0 : heating;
      var dhwOn = dhwPump !== null ? dhwPump > 0 : dhw;
      ['wpd-src-in', 'wpd-src-out'].forEach(function (i) { self.setOn(i, srcOn); });
      ['wpd-ch-in', 'wpd-ch-out'].forEach(function (i) { self.setOn(i, chOn); });
      ['wpd-dhw-in', 'wpd-dhw-out'].forEach(function (i) { self.setOn(i, dhwOn); });

      // ground loop or outdoor unit, tank only with hot water temperatures
      this.show('wpd-g-ground', !aw); this.show('wpd-g-air', aw);
      var hasDhw = pick('dhwTop') !== undefined || pick('dhwBot') !== undefined;
      this.show('wpd-g-dhw', hasDhw);
      var svg = this.$('wpd-svg'); if (svg) svg.setAttribute('viewBox', (aw && !hasDhw) ? '0 0 720 310' : '0 0 720 400');
      if (aw) {
        var fan = num(pick('fan'));
        this.setOn('wpd-fan', fan !== null ? fan > 0 : compOn);
        this.setText('wpd-fan-v', fan !== null ? fmt(fan) + ' rpm' : (compOn ? 'on' : 'off'));
        var at = pick('airTemp'); this.setText('wpd-air-t', at !== undefined ? fmt(at, '°C') + ' °C' : '-');
        ['wpd-air-in', 'wpd-air-out'].forEach(function (i) { self.setOn(i, compOn); });
      }

      // values in the drawing
      this.setText('wpd-outside', fmt(pick('outside'), '°C') + ' °C');
      var rt = pick('room'), rs = pick('roomSet'), zone = pick('zoneReq');
      this.setText('wpd-room-l', rt !== undefined ? 'room' : (zone !== undefined ? 'zone 1' : ''));
      this.setText('wpd-room', rt !== undefined ? fmt(rt, '°C') + ' °C' : (zone !== undefined ? (num(zone) > 0 ? 'heat request' : 'idle') : ''));
      this.setText('wpd-room-set', rs !== undefined ? 'set ' + fmt(rs, '°C') + ' °C' : '');
      this.setText('wpd-ch-sup', fmt(pick('chSup'), '°C') + ' °C');
      this.setText('wpd-ch-ret', fmt(pick('chRet'), '°C') + ' °C');
      var cf = pick('chFlow'); this.setText('wpd-ch-flow', cf !== undefined ? fmt(cf) + ' l/h' : ''); this.setText('wpd-ch-flow-l', cf !== undefined ? 'flow' : '');
      var dm = pick('demand'), cd = pick('coolDemand');
      this.setText('wpd-demand', dm !== undefined ? fmt(dm) + ' %' + (cd !== undefined && num(cd) > 0 ? ' / cool ' + fmt(cd) + ' %' : '') : '');
      this.setText('wpd-demand-l', dm !== undefined ? 'demand' : '');
      this.setText('wpd-src-in-t', fmt(pick('srcIn'), '°C') + ' °C');
      this.setText('wpd-src-out-t', fmt(pick('srcOut'), '°C') + ' °C');
      var sf = pick('srcFlow'); this.setText('wpd-src-flow', sf !== undefined ? fmt(sf) + ' l/h' : '-');
      this.setText('wpd-src-pump', srcPump !== null ? fmt(srcPump) + ' %' : (srcOn ? 'on' : 'off'));
      var top = pick('dhwTop'), bot = pick('dhwBot');
      this.setText('wpd-dhw-top', top !== undefined && !isNa(top) ? fmt(top, '°C') + ' °C' : '');
      this.setText('wpd-dhw-bot', bot !== undefined && !isNa(bot) ? fmt(bot, '°C') + ' °C' : '');
      var dmode = pick('dhwMode'); this.setText('wpd-dhw-mode', dmode !== undefined ? String(dmode) : '');
      this.setText('wpd-sub', elemOn ? 'electric element on' : '');

      // tiles
      var showTiles = this._config.tiles !== false;
      // energy counters (kWh/MWh) stay hidden while all of them read 0, e.g. no kWh meter on the unit
      var counters = TILES_E.filter(function (t) { return /^e[A-Z]/.test(t[0]); }).map(function (t) { return pick(t[0]); });
      var noCounters = counters.every(function (v) { return v === undefined || num(v) === 0; });
      var fill = function (list) {
        var any = false;
        list.forEach(function (t) {
          var name = t[0], v = pick(name), el = self.$('wpd-tile-' + name);
          if (!el) return;
          if (v === undefined || !showTiles || (noCounters && /^e[A-Z]/.test(name))) { el.style.display = 'none'; return; }
          any = true; el.style.display = '';
          var unit = self.unitOf(name), txt = name === 'cop' && num(v) !== null ? num(v).toFixed(2) : fmt(v, unit);
          el.querySelector('.v').innerHTML = txt + (unit && txt !== 'n/a' ? '<small>' + unit + '</small>' : '');
        });
        return any;
      };
      this.show('wpd-h-main', fill(TILES)); this.show('wpd-tiles', showTiles);
      this.show('wpd-h-energy', fill(TILES_E)); this.show('wpd-tiles-energy', showTiles);
    }
  }

  defineEditor('itho-heatpump-card-editor', [
    { name: 'device_id', selector: { device: { integration: 'itho_wifi' } } },
    { name: 'title', selector: { text: {} } },
    { name: 'animation', selector: { boolean: {} } },
    { name: 'tiles', selector: { boolean: {} } }
  ], { device_id: 'Device (empty: first heat pump)', title: 'Title', animation: 'Animate the flows, pumps and compressor', tiles: 'Show the tiles below the drawing' },
  { animation: true, tiles: true });
  if (!customElements.get('itho-heatpump-card')) customElements.define('itho-heatpump-card', IthoHeatpumpCard);
  window.customCards = window.customCards || [];
  if (!window.customCards.some(function (c) { return c.type === 'itho-heatpump-card'; })) {
    window.customCards.push({
      type: 'itho-heatpump-card',
      name: 'Itho heat pump',
      description: 'System overview of an Itho heat pump (WPU or air to water) through the IthoWiFi add-on',
      preview: true
    });
  }
})();
