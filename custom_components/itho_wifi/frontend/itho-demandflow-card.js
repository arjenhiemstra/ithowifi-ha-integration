/* Itho DemandFlow / QualityFlow card: the system overview of the add-on's landing page (fan unit,
 * plenum, twelve valves and their rooms), drawn from the "System overview" sensor of the IthoWiFi
 * device. Served by the itho_wifi integration. Needs add-on firmware 3.4.0-beta3 or newer.
 *
 *   type: custom:itho-demandflow-card
 *   entity: sensor.<...>_system_overview   (optional, the first DemandFlow is used otherwise)
 *   title: DemandFlow / QualityFlow        (optional)
 *   unused_zones: true                     (optional, false hides the zones without values)
 */
(function () {
  'use strict';

  var COLORS = ['#9ecae1', '#fdae6b', '#a1d99b', '#fc9fb5', '#bcbddc', '#fdd0a2',
    '#c7e9c0', '#f2b6d2', '#c6dbef', '#e6c889', '#b3e2cd', '#d9b8a6'];
  var STYLE = [
    'ha-card { padding: 12px 16px 16px; }',
    'h2 { margin: 0 0 .2em 0; font-size: 1.5em; font-weight: 300; }',
    '.sub { color: var(--secondary-text-color); font-size: .9em; margin-bottom: .4em; }',
    '.sub b { color: #c62828; }',
    '.empty { color: var(--secondary-text-color); padding: 1em 0; }',
    'svg { width: 100%; height: auto; display: block; margin: 0 auto; font-family: inherit; }',
    'svg text { fill: var(--primary-text-color); }',
    'svg .dim { fill: var(--secondary-text-color); }',
    'svg .off { fill: var(--disabled-text-color, #bbb); }',
    'svg .onc { fill: #222; }',
    'svg .wht { fill: #fff; }',
    'svg .box { fill: var(--secondary-background-color); stroke: var(--divider-color, #888); }',
    'svg .card { fill: var(--card-background-color, #fff); }'
  ].join('\n');

  function esc(t) { return String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); }
  function num(v) { if (v === undefined || v === null || v === '') return undefined; var n = Number(v); return isNaN(n) ? undefined : n; }
  function co2Color(ppm) { return ppm === undefined ? '#bbb' : ppm < 800 ? '#2a7d2a' : ppm < 1200 ? '#c77700' : '#c62828'; }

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

  class IthoDemandFlowCard extends HTMLElement {
    static findEntity(hass) {
      if (!hass || !hass.states) return null;
      var ids = Object.keys(hass.states);
      for (var i = 0; i < ids.length; i++) {
        var a = hass.states[ids[i]].attributes;
        if (a && a.itho_key === 'demandflow_overview') return ids[i];
      }
      return null;
    }
    static getStubConfig(hass) {
      var e = IthoDemandFlowCard.findEntity(hass);
      return e ? { entity: e } : {};
    }
    static getConfigElement() { return document.createElement('itho-demandflow-card-editor'); }

    setConfig(config) {
      this._config = Object.assign({ unused_zones: true }, config || {});
      this._last = null;
      this._svg = null;
      if (this.shadowRoot) this.shadowRoot.innerHTML = '';
      if (this._hass) this._update();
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
      var id = (this._config && this._config.entity) || IthoDemandFlowCard.findEntity(this._hass);
      var st = id ? this._hass.states[id] : null;
      var stamp = st ? id + '|' + st.last_updated : 'none';
      if (stamp === this._last) return;
      this._last = stamp;
      if (!root.getElementById('draw')) {
        root.innerHTML = '<style>' + STYLE + '</style><ha-card><h2>' + esc((this._config && this._config.title) || 'DemandFlow / QualityFlow') +
          '</h2><div id="sub" class="sub"></div><div id="empty" class="empty"></div><div id="draw"></div></ha-card>';
        this._svg = null;
      }
      var a = (st && st.attributes) || {}, zones = a.zones || [];
      var empty = root.getElementById('empty');
      empty.textContent = zones.length ? '' : !st ? (id ? 'Entity ' + id + ' not found.' : 'No IthoWiFi DemandFlow found. Set entity in the card configuration.') : 'No zone values from the unit yet.';
      empty.style.display = zones.length ? 'none' : '';
      var parts = [];
      if (a.status !== undefined && a.status !== null) parts.push('status ' + esc(a.status));
      if (a.setting !== undefined && a.setting !== null) parts.push('setting ' + esc(a.setting));
      if (num(a.fault_code)) parts.push('<b>fault ' + esc(a.fault) + '</b>');
      root.getElementById('sub').innerHTML = zones.length ? parts.join(' &middot; ') : '';
      // redraw only on a change, so the fan animation keeps running
      var svg = zones.length ? this._draw(a, zones) : '';
      if (svg !== this._svg) { this._svg = svg; root.getElementById('draw').innerHTML = svg; this._anim(); }
    }

    _draw(a, zones) {
      var showUnused = this._config.unused_zones !== false;
      var has = function (z) { return !!(num(z.co2) || num(z.valve) || num(z.flow) || num(z.rh)); };
      // zones 1 to 6 on the left, 7 to 12 on the right, as on the unit; hidden zones close the gaps
      var left = zones.filter(function (z) { return z.zone <= 6 && (showUnused || has(z)); });
      var right = zones.filter(function (z) { return z.zone > 6 && (showUnused || has(z)); });
      var rows = Math.max(1, left.length, right.length);
      var cardW = 190, cardH = 54, rowGap = 10, valveW = 46, valveH = 34, gapA = 16, gapB = 16, plenumW = 150;
      var cardXl = 10, valveXl = cardXl + cardW + gapA, plenumX = valveXl + valveW + gapB;
      var valveXr = plenumX + plenumW + gapB, cardXr = valveXr + valveW + gapA;
      var W = (right.length ? cardXr + cardW : plenumX + plenumW) + 10;
      var fanW = 140, fanH = 64, fanY = 8, plenumY = fanY + fanH + 44;
      var plenumH = Math.max(rows * (cardH + rowGap) - rowGap, 100);
      var H = plenumY + plenumH + 10;
      var o = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + W + ' ' + H + '" style="max-width:' + W + 'px">';
      var exh = num(a.exhaust_fan), sup = num(a.supply_fan), plenum = num(a.plenum_co2), sum = num(a.co2_sum);
      var cx = plenumX + plenumW / 2, fanX = cx - fanW / 2;
      o += '<rect class="box" x="' + fanX + '" y="' + fanY + '" width="' + fanW + '" height="' + fanH + '" rx="8"/>';
      o += '<text x="' + (fanX + 12) + '" y="' + (fanY + 24) + '" font-size="14" font-weight="bold">Fan unit</text>';
      var fl = [];
      if (exh !== undefined) fl.push('exhaust ' + exh + ' %');
      if (sup !== undefined) fl.push('supply ' + sup + ' %');
      fl.forEach(function (t, i) { o += '<text class="dim" x="' + (fanX + 12) + '" y="' + (fanY + 42 + i * 15) + '" font-size="11">' + esc(t) + '</text>'; });
      var fcx = fanX + fanW - 26, fcy = fanY + fanH / 2;
      o += '<g transform="translate(' + fcx + ' ' + fcy + ')"><circle r="13" fill="none" stroke="#888" stroke-width="2"/><g>';
      if (exh) o += '<animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="' + Math.max(0.4, 4 - exh / 30) + 's" repeatCount="indefinite"/>';
      for (var b = 0; b < 3; b++) o += '<path d="M0 0 L8 -3 L5 -10 Z" fill="#888" transform="rotate(' + (b * 120) + ')"/>';
      o += '</g></g>';
      var d1 = fanY + fanH, d2 = plenumY;
      o += '<rect x="' + (cx - 14) + '" y="' + d1 + '" width="28" height="' + (d2 - d1) + '" fill="#dfe8f3" stroke="#9fb3c8"/>';
      o += '<path d="M' + cx + ' ' + (d1 + 10) + ' l-6 10 l12 0 Z" fill="#5b9bd5"/><path d="M' + cx + ' ' + (d1 + 26) + ' l-6 10 l12 0 Z" fill="#5b9bd5"/>';
      o += '<text x="' + (cx + 20) + '" y="' + (d1 + 26) + '" font-size="10" style="fill:#5b9bd5">suction</text>';
      o += '<rect x="' + plenumX + '" y="' + plenumY + '" width="' + plenumW + '" height="' + plenumH + '" rx="10" fill="#5b9bd5"/>';
      o += '<text class="wht" x="' + cx + '" y="' + (plenumY + plenumH / 2 - 10) + '" text-anchor="middle" font-size="15" font-weight="bold">Plenum</text>';
      if (plenum !== undefined) o += '<text class="wht" x="' + cx + '" y="' + (plenumY + plenumH / 2 + 12) + '" text-anchor="middle" font-size="13">CO2 ' + plenum + ' ppm</text>';
      if (sum !== undefined) o += '<text class="wht" x="' + cx + '" y="' + (plenumY + plenumH / 2 + 30) + '" text-anchor="middle" font-size="11" opacity=".85">sum ' + sum + ' ppm</text>';
      var zone = function (z, row, isLeft) {
        var y = plenumY + row * (cardH + rowGap), ym = y + cardH / 2;
        var cardX = isLeft ? cardXl : cardXr, valveX = isLeft ? valveXl : valveXr;
        var co2 = num(z.co2), pos = num(z.valve), flow = num(z.flow), rh = num(z.rh), present = has(z);
        var tc = present ? '' : 'off', duct = present ? '#9fb3c8' : '#999', op = present ? '' : ' opacity=".35"';
        var name = z.name || z.unit_name || ('Zone ' + z.zone);
        var tip = name + (z.name && z.unit_name ? ' (' + z.unit_name + ')' : '') + (present ? '' : ': no values') + (pos !== undefined ? ', valve ' + pos : '') +
          (flow !== undefined ? ', ' + flow + ' m3/h' : '') + (co2 !== undefined ? ', CO2 ' + co2 + ' ppm' : '') + (rh !== undefined ? ', RH ' + rh + ' %' : '');
        var s = '<g><title>' + esc(tip) + '</title>';
        var c1 = isLeft ? cardX + cardW : cardX, v1 = isLeft ? valveX : valveX + valveW, v2 = isLeft ? valveX + valveW : valveX, p1 = isLeft ? plenumX : plenumX + plenumW;
        s += '<line x1="' + c1 + '" y1="' + ym + '" x2="' + v1 + '" y2="' + ym + '" stroke="' + duct + '" stroke-width="5"' + op + '/>';
        s += '<line x1="' + v2 + '" y1="' + ym + '" x2="' + p1 + '" y2="' + ym + '" stroke="' + duct + '" stroke-width="8"' + op + '/>';
        var vy = ym - valveH / 2, open = present && pos !== undefined ? Math.max(0, Math.min(100, pos)) : 0;
        s += '<rect class="card" x="' + valveX + '" y="' + vy + '" width="' + valveW + '" height="' + valveH + '" rx="5" stroke="#888" stroke-width="1.5"' + op + '/>';
        if (open > 0) s += '<rect x="' + (valveX + 2) + '" y="' + (vy + 2 + (valveH - 4) * (1 - open / 100)) + '" width="' + (valveW - 4) + '" height="' + ((valveH - 4) * open / 100) + '" rx="4" fill="#5b9bd5" fill-opacity=".3"/>';
        s += '<text class="' + tc + '" x="' + (valveX + valveW / 2) + '" y="' + (vy + 14) + '" text-anchor="middle" font-size="11" font-weight="bold">' + z.zone + '</text>';
        s += '<text class="' + tc + '" x="' + (valveX + valveW / 2) + '" y="' + (vy + 28) + '" text-anchor="middle" font-size="11">' + (pos !== undefined ? pos : '-') + '</text>';
        s += '<rect class="card" x="' + cardX + '" y="' + y + '" width="' + cardW + '" height="' + cardH + '" rx="6" stroke="#999"' + op + '/>';
        s += '<rect x="' + cardX + '" y="' + y + '" width="' + cardW + '" height="22" rx="6" fill="' + (COLORS[z.zone - 1] || '#ddd') + '"' + (present ? '' : ' opacity=".25"') + '/>';
        s += '<text class="' + (present ? 'onc' : 'off') + '" x="' + (cardX + 10) + '" y="' + (y + 16) + '" font-size="12" font-weight="bold">' + esc(name) + '</text>';
        var vals = '<tspan font-weight="bold" style="fill:' + (present ? co2Color(co2) : '#bbb') + '">' + (co2 !== undefined ? co2 : '-') + '</tspan> ppm';
        vals += '  <tspan class="' + tc + '">' + (flow !== undefined ? flow + ' m3/h' : '-') + '</tspan>';
        if (rh !== undefined) vals += '  RH ' + rh + ' %';
        s += '<text class="' + (present ? 'dim' : 'off') + '" x="' + (cardX + 10) + '" y="' + (y + 42) + '" font-size="12" xml:space="preserve">' + vals + '</text>';
        return s + '</g>';
      };
      left.forEach(function (z, i) { o += zone(z, i, true); });
      right.forEach(function (z, i) { o += zone(z, i, false); });
      return o + '</svg>';
    }
  }

  defineEditor('itho-demandflow-card-editor', [
    { name: 'entity', selector: { entity: { domain: 'sensor', integration: 'itho_wifi' } } },
    { name: 'title', selector: { text: {} } },
    { name: 'animation', selector: { boolean: {} } },
    { name: 'unused_zones', selector: { boolean: {} } }
  ], { entity: 'System overview sensor (empty: first DemandFlow)', title: 'Title', animation: 'Animate the fan', unused_zones: 'Show the zones without values' },
  { animation: true, unused_zones: true });
  if (!customElements.get('itho-demandflow-card')) customElements.define('itho-demandflow-card', IthoDemandFlowCard);
  window.customCards = window.customCards || [];
  if (!window.customCards.some(function (c) { return c.type === 'itho-demandflow-card'; })) {
    window.customCards.push({
      type: 'itho-demandflow-card',
      name: 'Itho DemandFlow / QualityFlow',
      description: 'System overview of an Itho DemandFlow or QualityFlow (fan unit, plenum, valves and rooms) through the IthoWiFi add-on',
      preview: true
    });
  }
})();
