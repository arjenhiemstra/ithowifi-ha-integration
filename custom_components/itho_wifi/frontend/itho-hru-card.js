/* Itho HRU card: the system overview of the add-on's landing page for a heat recovery unit (heat
 * exchanger, the four air flows with their temperatures, fans, bypass, frost valve and tiles), drawn
 * from the "System overview" sensor of the IthoWiFi device. Served by the itho_wifi integration.
 *
 *   type: custom:itho-hru-card
 *   entity: sensor.<...>_system_overview   (optional, the first heat recovery unit is used otherwise)
 *   title: Heat recovery unit              (optional)
 *   tiles: true                            (optional, false hides the tiles below the drawing)
 */
(function () {
  'use strict';

  var STYLE = [
    'ha-card { padding: 12px 16px 16px; }',
    '.hd { display: flex; flex-wrap: wrap; align-items: center; gap: .5em .8em; margin-bottom: .4em; }',
    '.hd h2 { margin: 0; font-size: 1.5em; font-weight: 300; }',
    '.empty { color: var(--secondary-text-color); padding: 1em 0; }',
    '.hru-pill { display: inline-block; padding: .15em .8em; border-radius: 1em; background: #e5e7eb; color: #222; font-weight: 600; font-size: .9em; }',
    '.hru-pill.on { background: #bfdbfe; } .hru-pill.warm { background: #fde68a; } .hru-pill.alert { background: #fca5a5; }',
    '.hru-svg { width: 100%; height: auto; display: block; max-width: 760px; margin: 0 auto; }',
    '.hru-svg text { font-family: inherit; fill: var(--primary-text-color); }',
    '.hru-svg .hru-lbl { font-size: 11px; fill: var(--secondary-text-color); }',
    '.hru-svg .hru-dark { fill: #333; }',
    '.hru-out { fill: #3b82c4; fill-opacity: .1; } .hru-in { fill: #e8943a; fill-opacity: .12; }',
    '.hru-unit { fill: #888; fill-opacity: .1; stroke: #888; }',
    '.hru-hx { fill: #fff; stroke: #555; stroke-width: 2; }',
    '.hru-fanc { fill: #fff; stroke: #555; stroke-width: 2; } .hru-blade { fill: #555; }',
    '@keyframes hruflow { to { stroke-dashoffset: -24; } }',
    '.hru-flow { animation: hruflow 1.2s linear infinite; }',
    '.paused .hru-flow { animation-play-state: paused; }',
    '.hru-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 8px; margin-top: 10px; }',
    '.hru-tile { border: 1px solid var(--divider-color, #e3e3e3); border-radius: 8px; padding: 8px 10px; }',
    '.hru-tile .k { font-size: .78em; color: var(--secondary-text-color); } .hru-tile .v { font-size: 1.25em; font-weight: 600; } .hru-tile small { font-weight: 400; color: var(--secondary-text-color); font-size: .7em; margin-left: .25em; }'
  ].join('\n');

  // ---- HRU system overview: heat exchanger, four air flows, fans, bypass. Shared by the add-on's landing page
  // and the Home Assistant card (keep both copies the same). Keys are status labels; api_normalize names match
  // too because everything but letters and digits is dropped before comparing.
  var hruKeys = {
    outdoor: ['Outdoor temp (°C)', 'Measured outside temperature (°C)', 'Outside temperature (°C)'],
    supply: ['Supply temp (°C)', 'Temp of supply air (°C)', 'Inlet temperature (°C)'],
    extract: ['Temperature of the extracted air (°C)'],
    exhaust: ['Temperature of the blown out air of the house (°C)', 'Air discharge temperature (°C)'],
    // HRU 350 and HRU ECO: two sensors, both behind the exchanger (supply to the house, exhaust to outside)
    exhaust2: ['Exhaust temp (°C)', 'Temp of exhaust air (°C)'],
    room: ['Room temp (°C)'],
    supRpm: ['Supply fan actual (RPM)', 'Supply actual (rpm)', 'Supply fan (RPM)', 'Supply fan speed (rpm)'],
    exhRpm: ['Exhaust fan actual (RPM)', 'Drain actual (rpm)', 'Exhaust fan (RPM)', 'Drain fan speed (rpm)'],
    rpm: ['RPM of the motor (rpm)', 'Actual speed (rpm)'],
    supFlow: ['The flow of the inflated air (M3/h)'],
    exhFlow: ['The flow of the blown air (m3/h)'],
    speed: ['Requested fanspeed (%)', 'Requested speed (%)', 'Relative fanspeed (%)', 'Ventilation setpoint (%)'],
    balance: ['Balance (%)'],
    bypassPct: ['Current bypass share (%)'],
    // HRU 250-300: reads 100 during heat recovery and 0 during summer bypass (issue 411)
    bypassInv: ['Percentage that the bypass valve is open (%)'],
    mixed: ['Measured temperature of mixed outside air (°C)'],
    bypassPos: ['Bypass position', 'Bypass position (pulse)'],
    frost: ['Frost status'],
    status: ['Status'],
    frostValve: ['Position of frost valve (%)', 'Number of steps the frost valve is open (steps)', 'Valve position', 'Valve position (pulse)'],
    filter: ['Airfilter counter', 'Air filter counter', 'Filter use counter (hour)'],
    co2: ['Highest received CO2 value (Ppm)', 'Highest measured CO2 (ppm)', 'Max. CO2 level (ppm)'],
    rh: ['Highest received RH value (%RH)', 'Highest measured RH (%)', 'Max. RH level (%)'],
    aq: ['Air Quality (%)'],
    timer: ['Remaining override timer (Sec)'],
    fault: ['Global fault code', 'Error number', 'Error'],
    // only filled from RF, see hruFromRf()
    supPct: ['Supply fan (%)'],
    exhPct: ['Exhaust fan (%)'],
    rfCo2: ['CO2 (ppm)'],
    rhIn: ['Indoor humidity (%)'],
    rhOut: ['Outdoor humidity (%)'],
    preHeat: ['Pre heater (%)'],
    postHeat: ['Post heater (%)'],
    rfFault: ['RF internal fault'],
    filterDirty: ['RF filter dirty'],
    filterDays: ['RF filter remaining (days)']
  };

  // The status a heat recovery unit sends over RF (HRU 400, Orcon WTW), translated to keys of hruKeys.
  // Returns null when the values are not those of a heat recovery unit (no supply temperature).
  function hruFromRf(d) {
    var x = {};
    Object.keys(d || {}).forEach(function (k) { x[String(k).toLowerCase().replace(/[^a-z0-9]/g, '')] = d[k]; });
    // a percentage is "... (%)" in the full labels and "..._perc" in the normalized ones
    var n = function (k) { var v = x[k] !== undefined ? x[k] : x[k.replace(/perc$/, '')]; if (v === undefined || v === null || v === '' || isNaN(Number(v))) return undefined; return Number(v); };
    var outdoor = n('outdoortempc'), supply = n('supplytempc'), indoor = n('indoortempc'), exhaust = n('exhausttempc');
    if (supply === undefined || (outdoor === undefined && exhaust === undefined && indoor === undefined)) return null;
    var exhPct = n('exhfanspeedperc'), supPct = n('infanspeedperc'), spd = n('speedstatus');
    var supFlow = n('inflowlsec'), exhFlow = n('exhflowlsec'), rem = n('remainingtimemin');
    var o = {
      'Outdoor temp (°C)': outdoor, 'Supply temp (°C)': supply,
      'Temperature of the extracted air (°C)': indoor, 'Air discharge temperature (°C)': exhaust,
      // Itho units send 0 as fan speed in the long status, the real speed is in the short one
      'Requested speed (%)': exhPct ? exhPct : supPct ? supPct : spd,
      'Supply fan (%)': supPct ? supPct : undefined, 'Exhaust fan (%)': exhPct ? exhPct : undefined,
      // l/s to m3/h
      'The flow of the inflated air (M3/h)': supFlow === undefined ? undefined : supFlow * 3.6,
      'The flow of the blown air (m3/h)': exhFlow === undefined ? undefined : exhFlow * 3.6,
      'Current bypass share (%)': n('bypassposperc'),
      'Remaining override timer (Sec)': rem ? rem * 60 : undefined,
      'Air Quality (%)': n('airqualityperc'), 'CO2 (ppm)': n('co2levelppm'),
      'Indoor humidity (%)': n('indoorhumidityperc'), 'Outdoor humidity (%)': n('outdoorhumidityperc'),
      'Pre heater (%)': n('preheatperc'), 'Post heater (%)': n('postheatperc'),
      'Frost status': n('frostcycle'), 'RF internal fault': n('internalfault'), 'RF filter dirty': n('filterdirty'),
      'RF filter remaining (days)': n('filterremainingdays')
    };
    Object.keys(o).forEach(function (k) { if (o[k] === undefined) delete o[k]; });
    return o;
  }

  // status: object with the status keys. Returns { any, pills, svg, tiles } as HTML strings.
  function hruBuild(status) {
    var norm = function (k) { return String(k).toLowerCase().replace(/[^a-z0-9]/g, ''); };
    var esc = function (t) { return String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); };
    var x = {};
    Object.keys(status || {}).forEach(function (k) { x[norm(k)] = status[k]; });
    var num = function (name) {
      var keys = hruKeys[name];
      for (var i = 0; i < keys.length; i++) {
        var v = x[norm(keys[i])];
        if (v === undefined || v === null || v === '' || v === 'not available') continue;
        var n = Number(v);
        if (!isNaN(n)) return n;
      }
      return undefined;
    };
    var r1 = function (n) { return Math.round(n * 10) / 10; };
    var temp = function (n) { return n === undefined ? '' : r1(n) + ' °C'; };
    var outdoor = num('outdoor'), supply = num('supply'), extract = num('extract'), exhaust = num('exhaust');
    var supRpm = num('supRpm'), exhRpm = num('exhRpm'), rpm = num('rpm'), supFlow = num('supFlow'), exhFlow = num('exhFlow');
    var speed = num('speed'), bypassPct = num('bypassPct'), bypassPos = num('bypassPos'), frost = num('frost'), frostValve = num('frostValve');
    var timer = num('timer'), fault = num('fault'), supPct = num('supPct'), exhPct = num('exhPct');
    var room = num('room'), exhaust2 = num('exhaust2'), bypassInv = num('bypassInv');
    if (exhaust2 !== undefined) {
      exhaust = exhaust2;
      // these units repeat their two sensors as outdoor and room temperature: not measured there
      if (outdoor === supply || outdoor === exhaust2) outdoor = undefined;
      if (room === supply || room === exhaust2) room = undefined;
      // status 1 to 4 are the steps of the frost protection
      var st = num('status');
      if (st >= 1 && st <= 4) frost = st;
    }
    if (bypassInv !== undefined) {
      if (bypassPct === undefined) bypassPct = Math.max(0, Math.min(100, 100 - bypassInv));
      // an HRU 250-300 without these sensors reports fixed values; the outdoor air is then only
      // measured behind the frost valve (-327.68 = no sensor)
      if (supply === 22 && outdoor === 10 && exhaust === 10) {
        supply = outdoor = exhaust = undefined;
        var mixed = num('mixed');
        if (mixed > -100 && mixed < 100) outdoor = mixed;
      }
    }
    if (speed < 0) speed = undefined;
    var any = [outdoor, supply, extract, exhaust, supRpm, exhRpm, rpm, speed].some(function (v) { return v !== undefined; });
    var bypassKnown = bypassPct !== undefined || bypassPos !== undefined;
    var bypassOpen = (bypassPct || 0) > 0 || (bypassPos || 0) > 0;
    // fan activity: rpm when known, else the requested speed
    var supAct = supRpm !== undefined ? supRpm : rpm !== undefined ? rpm : supFlow !== undefined ? supFlow : supPct !== undefined ? supPct : speed;
    var exhAct = exhRpm !== undefined ? exhRpm : rpm !== undefined ? rpm : exhFlow !== undefined ? exhFlow : exhPct !== undefined ? exhPct : speed;
    var supOn = supAct === undefined || supAct > 0, exhOn = exhAct === undefined || exhAct > 0;
    var dur = function (rpmVal) { return rpmVal === undefined ? 2 : Math.max(0.5, Math.min(4, 3000 / Math.max(rpmVal, 1))); };
    var fanLabel = function (r, f, p) { return r !== undefined ? Math.round(r) + ' rpm' : f !== undefined ? Math.round(f) + ' m3/h' : rpm !== undefined ? Math.round(rpm) + ' rpm' : p !== undefined ? Math.round(p) + ' %' : ''; };
    // heat recovery of the supply side, only with a meaningful temperature difference and the bypass closed
    var rec;
    if (outdoor !== undefined && supply !== undefined && extract !== undefined && Math.abs(extract - outdoor) >= 3 && !bypassOpen) {
      rec = Math.round((supply - outdoor) / (extract - outdoor) * 100);
      if (rec < 0 || rec > 100) rec = undefined;
    }

    var pills = '';
    if (speed !== undefined) pills += '<span class="hru-pill on">Speed ' + Math.round(speed) + ' %</span>';
    if (timer) pills += '<span class="hru-pill warm">Timer ' + (timer >= 90 ? Math.round(timer / 60) + ' min' : Math.round(timer) + ' s') + '</span>';
    if (bypassOpen) pills += '<span class="hru-pill warm">Bypass open</span>';
    if (frost) pills += '<span class="hru-pill on">Frost protection</span>';
    if (fault) pills += '<span class="hru-pill alert">Fault ' + esc(fault) + '</span>';
    if (num('rfFault')) pills += '<span class="hru-pill alert">Internal fault</span>';
    if (num('filterDirty')) pills += '<span class="hru-pill warm">Filter dirty</span>';

    var cold = '#3b82c4', coldBg = '#bcd7ee', warm = '#d9534f', warmBg = '#f2c4b3', off = '#bbb', offBg = '#e6e6e6';
    var o = '<svg class="hru-svg" viewBox="0 0 760 320" xmlns="http://www.w3.org/2000/svg">';
    o += '<rect class="hru-out" x="4" y="8" width="170" height="304" rx="10"/><text x="16" y="30" font-size="13" font-weight="bold">Outside</text>';
    o += '<rect class="hru-in" x="586" y="8" width="170" height="304" rx="10"/><text x="598" y="30" font-size="13" font-weight="bold">House</text>';
    o += '<rect class="hru-unit" x="214" y="30" width="332" height="264" rx="12"/>';
    // fresh air: bottom left to top right. Extract air: bottom right to top left. With the bypass open the
    // extract air passes under the exchanger instead of through it.
    var fresh = 'M40 232 H300 L460 98 H720', used = bypassOpen ? 'M720 232 H510 C510 286 250 286 250 232 L250 98 H40' : 'M720 232 H460 L300 98 H40';
    o += '<path d="' + fresh + '" fill="none" stroke="' + (supOn ? coldBg : offBg) + '" stroke-width="18" stroke-linejoin="round"/>';
    o += '<path d="' + used + '" fill="none" stroke="' + (exhOn ? warmBg : offBg) + '" stroke-width="18" stroke-linejoin="round"/>';
    o += '<path' + (supOn ? ' class="hru-flow"' : '') + ' d="' + fresh + '" fill="none" stroke="' + (supOn ? cold : off) + '" stroke-width="3" stroke-dasharray="6 6" stroke-linejoin="round"/>';
    o += '<path' + (exhOn ? ' class="hru-flow"' : '') + ' d="' + used + '" fill="none" stroke="' + (exhOn ? warm : off) + '" stroke-width="3" stroke-dasharray="6 6" stroke-linejoin="round"/>';
    if (bypassKnown && !bypassOpen) o += '<path d="M250 241 C250 286 510 286 510 241" fill="none" stroke="#aaa" stroke-width="5" stroke-dasharray="2 6"/>';
    // heat exchanger
    o += '<polygon class="hru-hx" points="380,62 483,165 380,268 277,165"' + (bypassOpen ? ' opacity=".55"' : '') + '/>';
    o += '<g stroke="#bbb" stroke-width="1"><line x1="330" y1="115" x2="430" y2="215"/><line x1="355" y1="90" x2="455" y2="190"/><line x1="305" y1="140" x2="405" y2="240"/></g>';
    o += '<text x="380" y="' + (rec !== undefined ? 161 : 169) + '" text-anchor="middle" font-size="12" font-weight="bold" class="hru-dark">Heat exchanger</text>';
    if (rec !== undefined) o += '<text x="380" y="179" text-anchor="middle" font-size="13" style="fill:#2a7d2a">recovery ' + rec + ' %</text>';
    if (bypassKnown) o += '<text x="380" y="' + (bypassOpen ? 306 : 288) + '" text-anchor="middle" class="hru-lbl">bypass ' + (bypassOpen ? 'open' : 'closed') + (bypassPct !== undefined ? ' (' + Math.round(bypassPct) + ' %)' : bypassPos ? ' (position ' + esc(bypassPos) + ')' : '') + '</text>';
    // fans: blades drawn around the centre, turned with animateTransform
    var fan = function (cx, on, act, name, label) {
      var f = '<g transform="translate(' + cx + ' 98)"><circle class="hru-fanc" r="17"/><g>';
      if (on) f += '<animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="' + dur(act) + 's" repeatCount="indefinite"/>';
      for (var b = 0; b < 3; b++) f += '<path d="M0 0 L10 -4 L5 -13 Z" class="hru-blade" transform="rotate(' + (b * 120) + ')"/>';
      f += '</g></g><text x="' + cx + '" y="58" text-anchor="middle" class="hru-lbl">' + name + '</text>';
      if (label) f += '<text x="' + cx + '" y="73" text-anchor="middle" font-size="12">' + label + '</text>';
      return f;
    };
    o += fan(505, supOn, supAct === speed ? undefined : supAct, 'supply fan', fanLabel(supRpm, supFlow, supPct));
    o += fan(255, exhOn, exhAct === speed ? undefined : exhAct, 'exhaust fan', fanLabel(exhRpm, exhFlow, exhPct));
    // frost valve on the outdoor air inlet
    if (frostValve !== undefined || frost !== undefined) {
      o += '<rect x="186" y="220" width="16" height="24" rx="3" fill="' + (frost ? '#bfdbfe' : '#fff') + '" stroke="' + cold + '" stroke-width="1.5"/>';
      o += '<text x="194" y="260" text-anchor="middle" class="hru-lbl">frost' + (frostValve !== undefined ? ' ' + Math.round(frostValve) : '') + '</text>';
    }
    var side = function (xp, anchor, y, name, val) {
      if (val === '') return '';
      return '<text x="' + xp + '" y="' + y + '" text-anchor="' + anchor + '" class="hru-lbl">' + name + '</text><text x="' + xp + '" y="' + (y + 18) + '" text-anchor="' + anchor + '" font-size="15" font-weight="bold">' + val + '</text>';
    };
    o += side(16, 'start', 200, 'outdoor air in', temp(outdoor));
    o += side(16, 'start', 66, 'exhaust air out', temp(exhaust));
    o += side(744, 'end', 66, 'supply to house', temp(supply));
    o += side(744, 'end', 200, 'extract from house', temp(extract));
    o += '</svg>';

    var tile = function (k, v, unit) { return v === undefined ? '' : '<div class="hru-tile"><div class="k">' + k + '</div><div class="v">' + esc(v) + (unit ? '<small>' + unit + '</small>' : '') + '</div></div>'; };
    var co2 = num('co2'), rh = num('rh'), aq = num('aq'), balance = num('balance'), filter = num('filter');
    var tiles = tile('Room temperature', room === undefined ? undefined : r1(room), '°C') + tile('Highest CO2', co2 ? Math.round(co2) : undefined, 'ppm') +
      tile('Highest humidity', rh && rh <= 100 ? Math.round(rh) : undefined, '%') + tile('Air quality', aq === undefined ? undefined : Math.round(aq), '%') +
      tile('Balance', balance === undefined ? undefined : Math.round(balance), '%') + tile('Filter counter', filter === undefined ? undefined : Math.round(filter), '');
    var rfCo2 = num('rfCo2'), rhIn = num('rhIn'), rhOut = num('rhOut'), preHeat = num('preHeat'), postHeat = num('postHeat');
    tiles += tile('CO2', rfCo2 ? Math.round(rfCo2) : undefined, 'ppm') + tile('Indoor humidity', rhIn === undefined ? undefined : Math.round(rhIn), '%') +
      tile('Outdoor humidity', rhOut === undefined ? undefined : Math.round(rhOut), '%') +
      tile('Pre heater', preHeat === undefined ? undefined : Math.round(preHeat), '%') + tile('Post heater', postHeat === undefined ? undefined : Math.round(postHeat), '%') +
      tile('Filter remaining', num('filterDays'), 'days');
    return { any: any, pills: pills, svg: o, tiles: tiles };
  }

  function esc(t) { return String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); }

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

  class IthoHruCard extends HTMLElement {
    static findEntity(hass) {
      if (!hass || !hass.states) return null;
      var ids = Object.keys(hass.states);
      for (var i = 0; i < ids.length; i++) {
        var a = hass.states[ids[i]].attributes;
        if (a && a.itho_key === 'hru_overview') return ids[i];
      }
      return null;
    }
    static getStubConfig(hass) {
      var e = IthoHruCard.findEntity(hass);
      return e ? { entity: e } : {};
    }
    static getConfigElement() { return document.createElement('itho-hru-card-editor'); }

    setConfig(config) {
      this._config = Object.assign({ tiles: true }, config || {});
      this._last = null;
      this._svg = null;
      if (this.shadowRoot) this.shadowRoot.innerHTML = '';
      if (this._hass) this._update();
    }

    getCardSize() { return 7; }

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
      var draw = this.shadowRoot && this.shadowRoot.getElementById('draw');
      if (!draw) return;
      var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      var run = (!this._config || this._config.animation !== false) && !still && this._visible !== false && !this._busy && !document.hidden;
      draw.classList.toggle('paused', !run);
      var svg = draw.querySelector('svg');
      if (svg && svg.pauseAnimations) { if (run) svg.unpauseAnimations(); else svg.pauseAnimations(); }
    }

    set hass(hass) {
      this._hass = hass;
      this._update();
    }

    _update() {
      if (!this._hass) return;
      if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
      var root = this.shadowRoot;
      var id = (this._config && this._config.entity) || IthoHruCard.findEntity(this._hass);
      var st = id ? this._hass.states[id] : null;
      var stamp = st ? id + '|' + st.last_updated : 'none';
      if (stamp === this._last) return;
      this._last = stamp;
      if (!root.getElementById('draw')) {
        root.innerHTML = '<style>' + STYLE + '</style><ha-card><div class="hd"><h2>' + esc((this._config && this._config.title) || 'Heat recovery unit') +
          '</h2><span id="pills" style="display:contents"></span></div><div id="empty" class="empty"></div><div id="draw"></div><div id="tiles" class="hru-tiles"></div></ha-card>';
        this._svg = null;
      }
      var vals = st && st.attributes ? st.attributes.values : {};
      // a unit heard over RF (HRU 400, Orcon WTW) reports other keys
      if (st && st.attributes && st.attributes.source === 'rf') vals = hruFromRf(vals) || {};
      var r = hruBuild(vals);
      var empty = root.getElementById('empty');
      empty.textContent = r.any ? '' : !st ? (id ? 'Entity ' + id + ' not found.' : 'No IthoWiFi heat recovery unit found. Set entity in the card configuration.') : 'No values from the unit yet.';
      empty.style.display = r.any ? 'none' : '';
      root.getElementById('pills').innerHTML = r.any ? r.pills : '';
      // redraw only on a change, so the fan and flow animations keep running
      var svg = r.any ? r.svg : '';
      if (svg !== this._svg) { this._svg = svg; root.getElementById('draw').innerHTML = svg; this._anim(); }
      root.getElementById('tiles').innerHTML = r.any && this._config.tiles !== false ? r.tiles : '';
    }
  }

  defineEditor('itho-hru-card-editor', [
    { name: 'entity', selector: { entity: { domain: 'sensor', integration: 'itho_wifi' } } },
    { name: 'title', selector: { text: {} } },
    { name: 'animation', selector: { boolean: {} } },
    { name: 'tiles', selector: { boolean: {} } }
  ], { entity: 'System overview sensor (empty: first heat recovery unit)', title: 'Title', animation: 'Animate the air flow and fans', tiles: 'Show the tiles below the drawing' },
  { animation: true, tiles: true });
  if (!customElements.get('itho-hru-card')) customElements.define('itho-hru-card', IthoHruCard);
  window.customCards = window.customCards || [];
  if (!window.customCards.some(function (c) { return c.type === 'itho-hru-card'; })) {
    window.customCards.push({
      type: 'itho-hru-card',
      name: 'Itho heat recovery unit',
      description: 'System overview of an Itho heat recovery unit (HRU) through the IthoWiFi add-on',
      preview: true
    });
  }
})();
