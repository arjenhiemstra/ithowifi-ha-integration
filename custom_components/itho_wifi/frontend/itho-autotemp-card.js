/* Itho Autotemp card: the system overview of the add-on's landing page (heat source, one manifold
 * per distributor with its twelve valves, the rooms with their thermostat values), drawn from the
 * "System overview" sensor of the IthoWiFi device. Served by the itho_wifi integration.
 *
 *   type: custom:itho-autotemp-card
 *   entity: sensor.<...>_system_overview     (optional, the first Autotemp is used otherwise)
 *   title: Autotemp                           (optional)
 */
(function () {
  'use strict';

  var COLORS = ['#9ecae1', '#fdae6b', '#a1d99b', '#fc9fb5', '#bcbddc', '#fdd0a2',
    '#c7e9c0', '#f2b6d2', '#c6dbef', '#e6c889', '#b3e2cd', '#d9b8a6'];
  var STYLE = [
    'ha-card { padding: 12px 16px 16px; }',
    'h2 { margin: 0 0 .2em 0; font-size: 1.5em; font-weight: 300; }',
    '.sub { color: var(--secondary-text-color); font-size: .9em; margin-bottom: .4em; }',
    '.warn { color: var(--warning-color, #c77700); font-size: .9em; margin: .2em 0 .4em 1.2em; padding: 0; }',
    '.empty { color: var(--secondary-text-color); padding: 1em 0; }',
    'svg { width: 100%; height: auto; display: block; margin: 0 auto; font-family: inherit; }',
    'svg text { fill: var(--primary-text-color); }',
    'svg .dim { fill: var(--secondary-text-color); }',
    'svg .onc { fill: #222; }',
    'svg .box { fill: var(--secondary-background-color); stroke: var(--divider-color, #888); }',
    'svg .card { fill: var(--card-background-color, #fff); stroke: var(--divider-color, #bbb); }'
  ].join('\n');

  function color(letter) { return COLORS[String(letter).charCodeAt(0) - 65] || '#ddd'; }
  function norm(k) { return String(k).toLowerCase().replace(/[^a-z0-9]/g, ''); }
  function esc(t) { return String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); }
  function fmt(v, unit) {
    if (v === undefined || v === null) return '-';
    var n = Number(v);
    return (isNaN(n) ? v : Math.round(n * 100) / 100) + (unit || '');
  }

  class IthoAutotempCard extends HTMLElement {
    static findEntity(hass) {
      if (!hass || !hass.states) return null;
      var ids = Object.keys(hass.states);
      for (var i = 0; i < ids.length; i++) {
        var a = hass.states[ids[i]].attributes;
        if (a && a.itho_key === 'autotemp_overview') return ids[i];
      }
      return null;
    }
    static getStubConfig(hass) {
      var e = IthoAutotempCard.findEntity(hass);
      return e ? { entity: e } : {};
    }

    setConfig(config) {
      this._config = Object.assign({}, config || {});
      this._last = null;
      if (this._hass) this._update();
    }

    getCardSize() { return 8; }

    set hass(hass) {
      this._hass = hass;
      this._update();
    }

    _update() {
      if (!this._hass) return;
      if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
      var id = (this._config && this._config.entity) || IthoAutotempCard.findEntity(this._hass);
      var st = id ? this._hass.states[id] : null;
      // redraw only when the entity changed
      var stamp = st ? id + '|' + st.last_updated : 'none';
      if (stamp === this._last) return;
      this._last = stamp;
      var title = esc((this._config && this._config.title) || 'Autotemp');
      var body;
      if (!st) body = '<div class="empty">' + (id ? 'Entity ' + esc(id) + ' not found.' : 'No IthoWiFi Autotemp found. Set entity in the card configuration.') + '</div>';
      else body = this._draw(st.attributes || {});
      this.shadowRoot.innerHTML = '<style>' + STYLE + '</style><ha-card><h2>' + title + '</h2>' + body + '</ha-card>';
    }

    _draw(a) {
      var dists = a.distributors || [], rooms = a.rooms || [], values = {};
      Object.keys(a.values || {}).forEach(function (k) { values[norm(k)] = a.values[k]; });
      var val = function (names) {
        for (var i = 0; i < names.length; i++) { var v = values[norm(names[i])]; if (v !== undefined) return v; }
        return undefined;
      };
      if (!rooms.length && !dists.length) {
        var why = a.state === 'reading' ? 'Reading the room configuration...' : a.state === 'unsupported' ? 'The Autotemp does not answer room configuration requests.' : 'The room configuration has not been read yet.';
        return '<div class="empty">' + why + '</div>';
      }
      var sub = rooms.length + ' rooms, ' + dists.length + (dists.length === 1 ? ' distributor' : ' distributors');
      var o = '<div class="sub">' + sub + '</div>';
      if ((a.warnings || []).length) o += '<ul class="warn">' + a.warnings.map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('') + '</ul>';

      // manifolds on top, below them the heat source with the room cards next to it
      var portW = 52, portGap = 6, portX0 = 110, manH = 118, manY0 = 4;
      // ports after the last valve in use (fitted or linked to a room) on any distributor are left out
      var nPorts = 1;
      dists.forEach(function (d) { (d.valves || []).forEach(function (v, vi) { if (v.fitted || (v.rooms || []).length) nPorts = Math.max(nPorts, vi + 1); }); });
      var hsX = 20, hsW = 150, hsGap = 16, roomW = 166, roomH = 82, roomGap = 10;
      var roomsX = hsX + hsW + hsGap;
      var W = Math.max(roomsX + 3 * (roomW + roomGap) + 10, portX0 + nPorts * (portW + portGap) + 30);
      var perRow = Math.max(1, Math.floor((W - roomsX - 10) / (roomW + roomGap)));
      var roomRows = rooms.length ? Math.ceil(rooms.length / perRow) : 0;
      var lowerY = manY0 + dists.length * manH + 24;
      var lowerH = Math.max(roomH, roomRows * (roomH + roomGap) - roomGap);
      var H = lowerY + lowerH + 6;
      o += '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + W + ' ' + H + '" style="max-width:' + W + 'px">';
      var flowX = hsX + 30, retX = hsX + 62;
      var hs = val(['Heat source']), pw = val(['Desired power (%)', 'Desired power %', 'Desired power perc']), mode = val(['Mode']);
      o += '<rect class="box" x="' + hsX + '" y="' + lowerY + '" width="' + hsW + '" height="' + lowerH + '" rx="8"/>';
      o += '<text x="' + (hsX + hsW / 2) + '" y="' + (lowerY + 22) + '" text-anchor="middle" font-size="14" font-weight="bold">Heat source</text>';
      var lines = [];
      if (hs !== undefined) lines.push('type ' + hs);
      if (pw !== undefined) lines.push('power ' + fmt(pw, ' %'));
      if (mode !== undefined) lines.push('mode ' + mode);
      lines.forEach(function (t, i) {
        o += '<text class="dim" x="' + (hsX + hsW / 2) + '" y="' + (lowerY + 42 + i * 17) + '" text-anchor="middle" font-size="12">' + esc(t) + '</text>';
      });
      if (dists.length) {
        var firstY = manY0 + 40;
        o += '<line x1="' + flowX + '" y1="' + lowerY + '" x2="' + flowX + '" y2="' + firstY + '" stroke="#d9534f" stroke-width="6"/>';
        o += '<line x1="' + retX + '" y1="' + lowerY + '" x2="' + retX + '" y2="' + (firstY + 22) + '" stroke="#5b9bd5" stroke-width="6"/>';
        o += '<text x="' + (flowX - 8) + '" y="' + (lowerY - 6) + '" text-anchor="end" font-size="10" style="fill:#d9534f">flow</text>';
        o += '<text x="' + (retX + 8) + '" y="' + (lowerY - 6) + '" font-size="10" style="fill:#5b9bd5">return</text>';
      }
      dists.forEach(function (d, di) {
        // the master is at the bottom, next to the heat source, the sub distributors above it
        var y = manY0 + (dists.length - 1 - di) * manH;
        var manX1 = portX0 - 14, manX2 = portX0 + nPorts * (portW + portGap) - portGap + 10;
        var fail = val(['Valve failure distributor ' + d.n, 'Valve failure detection distributor ' + d.n, 'Malfunction valve detection dist ' + d.n, 'Malfunction valve detection distributor ' + d.n]);
        o += '<line x1="' + flowX + '" y1="' + (y + 40) + '" x2="' + manX1 + '" y2="' + (y + 40) + '" stroke="#d9534f" stroke-width="6"/>';
        o += '<line x1="' + retX + '" y1="' + (y + 62) + '" x2="' + manX1 + '" y2="' + (y + 62) + '" stroke="#5b9bd5" stroke-width="6"/>';
        o += '<rect x="' + manX1 + '" y="' + (y + 34) + '" width="' + (manX2 - manX1) + '" height="12" rx="4" fill="#d9534f"/>';
        o += '<rect x="' + manX1 + '" y="' + (y + 56) + '" width="' + (manX2 - manX1) + '" height="12" rx="4" fill="#5b9bd5"/>';
        var failTxt = (fail !== undefined && Number(fail) !== 0) ? ' <tspan font-size="13" style="fill:#c62828">valve failure ' + esc(fail) + '</tspan>' : '';
        o += '<text x="' + (portX0 + 70) + '" y="' + (y + 24) + '" font-size="14" font-weight="bold">Distributor ' + esc(d.n) + ' (' + esc(d.name) + ')' + failTxt + '</text>';
        (d.valves || []).forEach(function (v, vi) {
          if (vi >= nPorts) return;
          var vr = v.rooms || [], used = v.fitted || vr.length;
          var x = portX0 + vi * (portW + portGap), py = y + 72;
          var live = val(['Distributor ' + d.n + ' valve ' + v.valve]);
          var tip = 'Distributor ' + d.n + ' valve ' + v.valve + ': ';
          var fill = 'var(--secondary-background-color)', stroke = 'var(--divider-color, #ccc)', dash = '', label = '', cls = 'dim';
          if (vr.length) {
            fill = color(vr[0]); stroke = '#555'; label = vr.join('+'); cls = 'onc';
            tip += 'room ' + vr.join(' and ') + (v.fitted ? '' : ', not fitted');
            if (!v.fitted) { stroke = '#c62828'; dash = ' stroke-dasharray="4 3"'; }
          } else if (v.fitted) {
            fill = 'var(--card-background-color, #fff)'; stroke = '#888'; dash = ' stroke-dasharray="4 3"'; label = 'X'; cls = '';
            tip += 'fitted, not linked to a thermostat';
          } else tip += 'not fitted';
          if (live !== undefined) tip += ', value ' + live;
          o += '<line x1="' + (x + portW / 2) + '" y1="' + (y + 68) + '" x2="' + (x + portW / 2) + '" y2="' + py + '" stroke="#888" stroke-opacity="' + (used ? 1 : .3) + '" stroke-width="3"/>';
          o += '<g><title>' + esc(tip) + '</title>';
          o += '<rect x="' + x + '" y="' + py + '" width="' + portW + '" height="34" rx="5" style="fill:' + fill + ';stroke:' + stroke + '" stroke-width="1.5"' + dash + '/>';
          if (vr.length > 1) o += '<rect x="' + (x + portW / 2) + '" y="' + py + '" width="' + (portW / 2) + '" height="34" rx="5" fill="' + color(vr[1]) + '" stroke="' + stroke + '" stroke-width="1.5"/>';
          o += '<text class="' + cls + '" x="' + (x + portW / 2) + '" y="' + (py + 14) + '" text-anchor="middle" font-size="12" font-weight="bold">' + esc(label || v.valve) + '</text>';
          if (used) o += '<text class="' + cls + '" x="' + (x + portW / 2) + '" y="' + (py + 29) + '" text-anchor="middle" font-size="11">' + (live !== undefined ? esc(live) : esc(v.valve)) + '</text>';
          if (vr.length > 1 || (vr.length && !v.fitted))
            o += '<circle cx="' + (x + portW - 4) + '" cy="' + (py + 4) + '" r="7" fill="#c62828"/><text x="' + (x + portW - 4) + '" y="' + (py + 8) + '" text-anchor="middle" font-size="11" font-weight="bold" style="fill:#fff">!</text>';
          o += '</g>';
        });
      });
      rooms.forEach(function (r, i) {
        var x = roomsX + (i % perRow) * (roomW + roomGap), y = lowerY + Math.floor(i / perRow) * (roomH + roomGap);
        var p = 'Room ' + r.n + ' ';
        var t = val([p + 'temp']), sp = val([p + 'setp']), pct = val([p + 'power % (%)', p + 'power %', p + 'power perc']);
        var comm = val(['Comm space ' + r.letter + ' (sec)', 'Comm space ' + r.letter + ' sec', 'Comm space ' + r.letter]);
        var vl = (r.valves || []).map(function (v) { return v.distributor + '.' + v.valve; }).join(' ');
        var name = r.name ? r.letter + ' ' + r.name : 'Room ' + r.letter;
        o += '<g><title>' + esc(name + ' (thermostat ' + r.letter + '), valves (distributor.valve): ' + vl) + '</title>';
        o += '<rect class="card" x="' + x + '" y="' + y + '" width="' + roomW + '" height="' + roomH + '" rx="6"/>';
        o += '<rect x="' + x + '" y="' + y + '" width="' + roomW + '" height="22" rx="6" fill="' + color(r.letter) + '"/>';
        o += '<text class="onc" x="' + (x + 10) + '" y="' + (y + 16) + '" font-size="13" font-weight="bold">' + esc(name) + '</text>';
        if (comm !== undefined) { var c = Number(comm); o += '<circle cx="' + (x + roomW - 12) + '" cy="' + (y + 11) + '" r="5" fill="' + (c >= 3600 ? '#c62828' : c > 900 ? '#c77700' : '#2a7d2a') + '"/>'; }
        o += '<text x="' + (x + 10) + '" y="' + (y + 42) + '" font-size="13">' + esc(fmt(t, ' °C')) + ' <tspan class="dim">/ ' + esc(fmt(sp, ' °C')) + '</tspan></text>';
        o += '<text class="dim" x="' + (x + 10) + '" y="' + (y + 60) + '" font-size="12">power ' + esc(fmt(pct, ' %')) + '</text>';
        o += '<text class="dim" x="' + (x + 10) + '" y="' + (y + 76) + '" font-size="11">valves ' + esc(vl || '-') + '</text>';
        o += '</g>';
      });
      return o + '</svg>';
    }
  }

  if (!customElements.get('itho-autotemp-card')) customElements.define('itho-autotemp-card', IthoAutotempCard);
  window.customCards = window.customCards || [];
  if (!window.customCards.some(function (c) { return c.type === 'itho-autotemp-card'; })) {
    window.customCards.push({
      type: 'itho-autotemp-card',
      name: 'Itho Autotemp',
      description: 'System overview of an Itho Autotemp (distributors, valves and rooms) through the IthoWiFi add-on',
      preview: true
    });
  }
})();
