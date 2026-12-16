/*
 * Dashboard card of Household Budget (household_budget): a page per person and one for everyone together.
 *
 * All data comes from the integration over one websocket subscription (household_budget/subscribe): the people with
 * their periods, the items, the recurring items, the earlier periods, the wishlist and the forecast of the coming
 * periods. Changes go back with household_budget/save_item, save_recurring, save_wish, delete, set_paid,
 * set_begin_day and start_period. The integration does all the period arithmetic.
 *
 * Use: type: custom:household-budget-card. Optional: person: <id> (or together) to show only that page, and entry_id.
 * The texts are in Dutch.
 */
const VERSIE = '0.1.1';
const WS = 'household_budget';
const SOORTEN = { fixed: 'Vaste kosten', variable: 'Losse kosten', income: 'Inkomsten', savings: 'Sparen' };
const SAMEN = 'together';
const MAANDEN = ['jan', 'feb', 'mrt', 'apr', 'mei', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec'];

/* ---- datums en bedragen ---- */
const naarDatum = (s) => new Date(`${s}T12:00:00`);
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const vandaag = () => iso(new Date());
const plus = (s, n) => { const d = naarDatum(s); d.setDate(d.getDate() + n); return iso(d); };
const dagen = (a, b) => Math.round((naarDatum(b) - naarDatum(a)) / 864e5);
const kort = (s) => (s ? `${naarDatum(s).getDate()} ${MAANDEN[naarDatum(s).getMonth()]}` : '');
const lang = (s) => (s ? `${kort(s)} ${s.slice(0, 4)}` : '');
const periodeTekst = (start, eind) => `${kort(start)} t/m ${lang(plus(eind, -1))}`;
const euro = (v) => `${v < -0.004 ? '−' : ''}€ ${Math.abs(v).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const invoerBedrag = (v) => (v == null ? '' : v.toLocaleString('nl-NL', { minimumFractionDigits: 2, useGrouping: false }));
const leesBedrag = (t) => {
  const s = String(t).replace(/[€\s]/g, '');
  if (s.includes(',') || /^\d{1,3}(\.\d{3})+$/.test(s)) return parseFloat(s.replace(/\./g, '').replace(',', '.'));
  return parseFloat(s);
};
const som = (posten) => posten.reduce((s, x) => s + x.amount, 0);
const opDatum = (a, b) => (a.date || '').localeCompare(b.date || '') || (a.name || '').localeCompare(b.name || '');
const isKosten = (x) => x.kind === 'fixed' || x.kind === 'variable';

/* Wat naar de koppeling gaat: zonder wat alleen de kaart gebruikt. */
const schoon = (x) => Object.fromEntries(Object.entries(x).filter(([k, v]) => !['per', 'wie', 'waar'].includes(k) && v != null && v !== ''));

const tel = (posten) => {
  const t = { income: 0, fixed: 0, variable: 0, savings: 0, open: 0, verwacht: 0 };
  for (const x of posten) {
    const k = SOORTEN[x.kind] ? x.kind : 'variable';
    t[k] += x.amount;
    if (!x.paid && k === 'income') t.verwacht += x.amount;
    if (!x.paid && isKosten({ kind: k })) t.open += x.amount;
  }
  t.kosten = t.fixed + t.variable;
  t.over = t.income - t.kosten - t.savings;
  return t;
};

/* ---- html ---- */
const el = (tag, opt = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(opt)) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) n[k] = v;
    else if (k === 'class') n.className = v;
    else if (k === 'value') n.value = v;
    else if (k === 'f') n.dataset.f = v;
    else n.setAttribute(k, v === true ? '' : v);
  }
  n.append(...kids.flat().filter((x) => x != null && x !== false && x !== ''));
  return n;
};
const icoon = (naam) => el('ha-icon', { icon: `mdi:${naam}` });
const knop = (tekst, onclick, klas = '') => el('button', { class: `k ${klas}`, type: 'button', onclick }, tekst);
const grijs = (...tekst) => el('p', { class: 'grijs' }, tekst);

const STIJL = `
:host{display:block;padding:12px;color:var(--primary-text-color);-webkit-tap-highlight-color:transparent}
*{box-sizing:border-box}
.vak{max-width:1500px;margin:0 auto;display:grid;gap:12px}
.kop,.kolom{display:grid;gap:12px;min-width:0}
.kop:empty,.kolom:empty{display:none}
.kolommen{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));grid-template-rows:auto 1fr;gap:12px;align-items:start}
.kolom:nth-child(2){grid-row:span 2}
ha-card{padding:14px 16px;min-width:0}
.tabs{display:flex;gap:4px;background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:14px;padding:4px;width:100%;max-width:440px;margin:0 auto}
.tabs[hidden]{display:none}
.tabs button{flex:1;border:0;background:none;color:var(--primary-text-color);font:inherit;font-size:15px;min-height:40px;border-radius:10px;cursor:pointer}
.tabs button[aria-pressed=true]{background:var(--primary-color);color:var(--text-primary-color,#fff);font-weight:500}
.nav{display:flex;align-items:center;gap:8px}
.nav div{flex:1;text-align:center;min-width:0}
.nav b{display:block;font-size:18px;font-weight:500}
.grijs{color:var(--secondary-text-color);font-size:13px;line-height:1.45;margin:8px 0}
.nav .grijs{margin:0}
h2{font-size:16px;font-weight:500;margin:0 0 4px;display:flex;justify-content:space-between;align-items:center;gap:8px;min-height:36px}
h2 span{font-size:14px;font-weight:400;color:var(--secondary-text-color)}
.kop{container-type:inline-size}
.kpi{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:12px}
@container (min-width:520px){.kpi{grid-template-columns:repeat(3,1fr)}}
@container (min-width:900px){.kpi{grid-template-columns:repeat(6,1fr)}}
.kpi div{background:var(--secondary-background-color);border-radius:10px;padding:10px 12px;min-width:0}
.kpi small{display:block;font-size:12px;line-height:1.4;color:var(--secondary-text-color)}
.kpi b{display:block;font-size:18px;line-height:1.35;font-weight:500}
.kpi .hoofd b{font-size:23px}
.rij{display:flex;align-items:center;gap:10px;border-bottom:1px solid var(--divider-color);min-height:50px}
.rij:last-child{border-bottom:0}
.rij input{width:22px;height:22px;min-height:0;margin:0;flex:none;accent-color:var(--primary-color);cursor:pointer}
.rij .d{width:48px;flex:none;font-size:13px;color:var(--secondary-text-color)}
.zonder .d{display:none}
.rij .n{flex:1;min-width:0;background:none;border:0;padding:7px 0;text-align:left;color:inherit;font:inherit;overflow-wrap:anywhere}
button.n{cursor:pointer}
.rij .n small{display:block;font-size:12px;color:var(--secondary-text-color)}
.rij .b{white-space:nowrap;font-variant-numeric:tabular-nums}
.ok .n,.ok .b{color:var(--secondary-text-color)}
.merk{display:inline-block;font-size:11px;line-height:1.6;padding:0 7px;border-radius:9px;margin-left:6px;background:var(--secondary-background-color);border:1px solid var(--divider-color);white-space:nowrap}
.rij .let,.let{color:var(--error-color,#db4437)}
button.k{border:1px solid var(--divider-color);background:none;color:var(--primary-color);border-radius:18px;min-height:36px;padding:4px 14px;font:inherit;font-size:14px;cursor:pointer}
button.k.vol{background:var(--primary-color);color:var(--text-primary-color,#fff);border-color:var(--primary-color)}
button.k.weg{color:var(--error-color,#db4437)}
button:disabled{opacity:.35;cursor:default}
button.i{border:0;background:none;color:inherit;width:44px;height:44px;border-radius:50%;cursor:pointer;flex:none}
.snel{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}
.snel .sn{flex:2 1 96px}
.snel .sb{flex:1 1 76px;width:76px}
.melding{flex-basis:100%;margin:8px 0 0;font-size:14px}
.melding:empty{display:none}
input,select{font:inherit;font-size:16px;color:var(--primary-text-color);background:var(--secondary-background-color);border:1px solid var(--divider-color);border-radius:8px;min-height:42px;padding:6px 10px;min-width:0}
input[type=date]{-webkit-appearance:none;appearance:none}
input::-webkit-date-and-time-value{text-align:left}
.balk{margin:10px 0}
.balk div{display:flex;justify-content:space-between;gap:8px;font-size:14px}
.balk i{display:block;height:6px;border-radius:0 4px 4px 0;background:var(--primary-color);margin-top:5px}
table{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
td,th{padding:8px 0 8px 6px;border-bottom:1px solid var(--divider-color);text-align:right;font-weight:400;white-space:nowrap}
td:first-child,th:first-child{text-align:left;padding-left:0;white-space:normal}
tr:last-child td{border-bottom:0}
th,.straks td{color:var(--secondary-text-color)}
th{font-size:13px}
.vet td{font-weight:500}
summary{cursor:pointer;font-size:16px;font-weight:500;min-height:36px;display:flex;align-items:center;justify-content:space-between;gap:8px;list-style:none}
summary::-webkit-details-marker{display:none}
summary span{font-size:14px;font-weight:400;color:var(--secondary-text-color);display:flex;align-items:center;gap:4px}
summary ha-icon{--mdc-icon-size:20px;transition:transform .15s}
details[open] summary ha-icon{transform:rotate(180deg)}
dialog{border:0;border-radius:16px;padding:0;width:min(460px,94vw);max-height:92vh;overflow:auto;background:var(--card-background-color,#fff);color:var(--primary-text-color)}
dialog:focus{outline:none}
dialog::backdrop{background:rgba(0,0,0,.55)}
dialog form{padding:18px}
dialog h2{font-size:18px}
dialog label{display:block;font-size:13px;color:var(--secondary-text-color);margin-top:10px;min-width:0}
dialog label input,dialog label select{display:block;width:100%;margin-top:4px}
dialog .vink{display:flex;align-items:center;gap:10px;font-size:15px;color:var(--primary-text-color);min-height:38px;margin-top:4px;cursor:pointer}
dialog .vink input{width:22px;height:22px;min-height:0;margin:0;flex:none;accent-color:var(--primary-color)}
.twee{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.knop{display:flex;gap:8px;justify-content:flex-end;margin-top:16px;flex-wrap:wrap}
.knop .weg{margin-right:auto}
a{color:var(--primary-color)}
`;

class HouseholdBudgetCard extends HTMLElement {
  setConfig(c) {
    if (c.person != null && typeof c.person !== 'string') throw new Error('person moet een id zijn, of together');
    this._c = c;
    this._blad = c.person === 'samen' ? SAMEN : c.person || null;
    this._i = 0; // 0 = lopende periode, -1 = vorige, 1 = volgende
    this._open = this._open || {};
    this._teken();
  }

  static getStubConfig() { return {}; }

  getCardSize() { return 12; }

  getGridOptions() { return { columns: 'full' }; }

  set hass(h) {
    this._h = h;
    if (this.isConnected && !this._sub && !this._wacht) this._abonneer();
    if (vandaag() !== this._dag) { this._dag = vandaag(); this._teken(); }
  }

  connectedCallback() { if (this._h && !this._sub && !this._wacht) this._abonneer(); }

  disconnectedCallback() { this._stop(); }

  _stop() {
    if (this._sub) this._sub.then((f) => f()).catch(() => {});
    this._sub = null;
  }

  /* Na een tijdje opnieuw abonneren, bijvoorbeeld na het herladen van de koppeling. */
  _straks(ms) {
    this._stop();
    this._wacht = true;
    setTimeout(() => {
      this._wacht = false;
      if (this.isConnected && this._h && !this._sub) this._abonneer();
    }, ms);
  }

  _abonneer() {
    const sub = this._h.connection.subscribeMessage((d) => {
      if (d.reload) { this._straks(2000); return; }
      this._d = d;
      this._fout = '';
      if (!this._bezig) this._teken();
    }, { type: `${WS}/subscribe`, ...(this._c?.entry_id ? { entry_id: this._c.entry_id } : {}) });
    this._sub = sub;
    sub.catch((f) => {
      if (this._sub !== sub) return;
      this._fout = `Het budget is niet te laden (${f.message || f.code}). Over 10 seconden probeert de kaart het opnieuw.`;
      this._teken();
      this._straks(10000);
    });
  }

  /* ---- gegevens ---- */
  _mensen() { return this._d?.people || []; }

  _eerder(p) {
    return this._d.archive.filter((x) => x.person === p.id).sort((a, b) => a.start.localeCompare(b.start)).map((a) => {
      const per = { soort: 'eerder', id: a.id, person: a.person, start: a.start, eind: a.end };
      per.posten = a.items.map((x) => ({ ...x, per })).sort(opDatum);
      return per;
    });
  }

  _periode(p, i) {
    if (i === 0) {
      return { soort: 'nu', start: p.start, eind: p.next_start, posten: this._d.items.filter((x) => x.person === p.id && (x.date || '') < p.next_start).map((x) => ({ ...x })).sort(opDatum) };
    }
    if (i < 0) return this._eerder(p).at(i) || null;
    const f = (this._d.forecast[p.id] || [])[i - 1];
    return f ? { soort: 'later', start: f.start, eind: f.end, posten: f.items.map((x) => ({ ...x })).sort(opDatum) } : null;
  }

  /* ---- opslaan ---- */
  async _ws(soort, data) {
    try {
      const r = await this._h.callWS({ type: `${WS}/${soort}`, ...(this._c.entry_id ? { entry_id: this._c.entry_id } : {}), ...data });
      this._fout = '';
      return r || true;
    } catch (f) {
      this._fout = `Opslaan is niet gelukt: ${f.message || f}`;
      return false;
    }
  }

  /* Slaat een nieuwe of gewijzigde post, vaste post of wens op. */
  _bewaar(x) {
    const item = schoon(x);
    if (x.waar === 'vast') return this._ws('save_recurring', { item });
    if (x.waar === 'wens') return this._ws('save_wish', { wish: item });
    return this._ws('save_item', { item, ...(x.per && !x.id ? { period_id: x.per.id } : {}) });
  }

  _verwijder(x) { return this._ws('delete', { item_id: x.id }); }

  /* Voert wijzigingen uit zonder tussendoor te hertekenen. */
  async _achterElkaar(werk) {
    this._bezig = true;
    this._teken();
    try { await werk(); } finally { this._bezig = false; this._teken(); }
  }

  _vink(posten, aan) {
    const sleutel = (x) => (x.waar === 'wens' ? 'bought' : 'paid');
    posten.forEach((x) => { x[sleutel(x)] = aan; });
    return this._achterElkaar(async () => {
      if (!(await this._ws('set_paid', { ids: posten.map((x) => x.id), paid: aan }))) posten.forEach((x) => { x[sleutel(x)] = !aan; });
    });
  }

  /* ---- tekenen ---- */
  _bouw() {
    this.attachShadow({ mode: 'open' });
    this._tabs = el('div', { class: 'tabs', role: 'group', 'aria-label': 'Pagina' });
    this._kop = el('div', { class: 'kop' });
    this._kol = [0, 1, 2].map(() => el('div', { class: 'kolom' }));
    this._dlg = el('dialog', { tabindex: '-1' });
    this.shadowRoot.append(el('style', {}, STIJL), el('div', { class: 'vak' }, this._tabs, this._kop, el('div', { class: 'kolommen' }, this._kol)), this._dlg);
  }

  _tekenTabs() {
    const mensen = this._mensen();
    const tonen = !this._c.person && mensen.length > 1;
    this._tabs.hidden = !tonen;
    const bladen = tonen ? [...mensen.map((p) => [p.id, p.name]), [SAMEN, 'Samen']] : [];
    const sig = JSON.stringify(bladen);
    if (sig !== this._tabSig) {
      this._tabSig = sig;
      this._tabs.replaceChildren(...bladen.map(([id, naam]) => {
        const b = el('button', { type: 'button', onclick: () => { this._blad = id; this._i = 0; this._teken(); } }, naam);
        b.dataset.blad = id;
        return b;
      }));
    }
    [...this._tabs.children].forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.blad === this._blad)));
  }

  _teken() {
    if (!this._h || !this._c) return;
    if (!this.shadowRoot) this._bouw();
    const mensen = this._mensen();
    if (this._d && (!this._blad || (this._blad !== SAMEN && !mensen.some((p) => p.id === this._blad)))) {
      const naam = (this._h.user?.name || '').toLowerCase();
      this._blad = mensen.find((p) => naam.startsWith(p.name.toLowerCase()) || naam.startsWith(p.id))?.id || (mensen.length > 1 ? SAMEN : mensen[0]?.id);
    }
    this._tekenTabs();
    const focus = this.shadowRoot.activeElement?.dataset?.f;
    let kop = [];
    let kolommen = [[], [], []];
    if (!this._d || !mensen.length) {
      if (!this._fout) kop.push(el('ha-card', {}, grijs(this._d ? 'Er staan nog geen personen in het budget. Voeg ze toe bij de opties van de koppeling.' : 'Budget laden…')));
    } else ({ kop, kolommen } = this._blad === SAMEN ? this._samen() : this._persoon(mensen.find((p) => p.id === this._blad)));
    if (this._fout) kop.unshift(el('ha-card', { class: 'let', role: 'alert' }, this._fout));
    this._zet(this._kop, kop);
    this._kol.forEach((k, i) => this._zet(k, kolommen[i]));
    if (focus && this.shadowRoot.activeElement?.dataset?.f !== focus) this.shadowRoot.querySelector(`[data-f="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  }

  /* Vervangt de inhoud, maar laat elementen die blijven staan op hun plek. Zo houdt het invoerveld de cursor. */
  _zet(vak, nieuw) {
    const inhoud = nieuw.filter(Boolean);
    [...vak.childNodes].forEach((n) => { if (!inhoud.includes(n)) n.remove(); });
    let plek = vak.firstChild;
    inhoud.forEach((n) => { if (n === plek) plek = plek.nextSibling; else vak.insertBefore(n, plek); });
  }

  _kaart(titel, rechts, ...inhoud) { return el('ha-card', {}, el('h2', {}, titel, typeof rechts === 'string' ? el('span', {}, rechts) : rechts), ...inhoud); }

  _uitklap(sleutel, titel, rechts, ...inhoud) {
    const d = el('details', { open: this._open[sleutel] }, el('summary', { f: `uitklap-${sleutel}` }, titel, el('span', {}, rechts, icoon('chevron-down'))), ...inhoud);
    d.ontoggle = () => { this._open[sleutel] = d.open; };
    return el('ha-card', {}, d);
  }

  _tegel(naam, waarde, sub, klas) { return el('div', { class: klas }, el('small', {}, naam), el('b', { class: waarde < -0.004 ? 'let' : null }, euro(waarde)), sub ? el('small', {}, sub) : null); }

  _tegels(t, sub) {
    return el('div', { class: 'kpi' },
      this._tegel('Over', t.over, sub, 'hoofd'),
      this._tegel('Nog te betalen', t.open, `van ${euro(t.kosten)}`, 'hoofd'),
      this._tegel('Inkomsten', t.income, t.verwacht > 0.004 ? `nog ${euro(t.verwacht)} te ontvangen` : 'alles ontvangen'),
      this._tegel('Vaste kosten', t.fixed),
      this._tegel('Losse kosten', t.variable),
      this._tegel('Sparen', t.savings));
  }

  _rij(x) {
    const onder = [this._blad === SAMEN ? x.wie : null, x.category, x.supplier, x.credit_card ? 'creditcard' : null].filter((s, i, a) => s && s !== x.name && a.indexOf(s) === i).join(' · ');
    const naam = [x.name, x.manual && !x.paid ? el('span', { class: 'merk' }, 'zelf betalen') : null, x.mutual ? el('span', { class: 'merk' }, 'onderling') : null, onder ? el('small', {}, onder) : null];
    const gedaan = { income: 'ontvangen', savings: 'opzijgezet' }[x.kind] || 'betaald';
    const laat = x.id && !x.per && x.manual && !x.paid && x.date && x.date < vandaag();
    return el('div', { class: `rij${x.paid ? ' ok' : ''}` },
      x.id ? el('input', { type: 'checkbox', checked: x.paid, f: x.id, 'aria-label': `${x.name} ${gedaan}`, onchange: (e) => this._vink([x], e.target.checked) }) : null,
      el('span', { class: `d${laat ? ' let' : ''}` }, kort(x.date)),
      x.id ? el('button', { class: 'n', type: 'button', onclick: () => this._bewerk(x) }, naam) : el('span', { class: 'n' }, naam),
      el('span', { class: 'b' }, euro(x.amount)));
  }

  _rijen(posten, leeg) { return el('div', { class: posten.some((x) => x.date) ? null : 'zonder' }, posten.length ? posten.map((x) => this._rij(x)) : grijs(leeg)); }

  _komtEraan(posten, soort, vorige = []) {
    const komt = posten.filter((x) => x.kind === 'fixed' && !x.paid);
    const voorbij = komt.filter((x) => x.id && !x.manual && x.date && x.date <= vandaag());
    return this._kaart(soort === 'eerder' ? 'Niet afgevinkt' : 'Komt eraan', voorbij.length > 1 ? knop(`Vink ${voorbij.length} af t/m vandaag`, () => this._vink(voorbij, true)) : euro(som(komt)),
      this._rijen(komt, 'Niets meer te betalen.'),
      vorige.length ? grijs(`Uit de vorige periode ${vorige.length === 1 ? 'is nog 1 post' : `zijn nog ${vorige.length} posten`} niet afgevinkt, samen ${euro(som(vorige))}.`) : null);
  }

  _betaald(posten) {
    const vast = posten.filter((x) => x.kind === 'fixed');
    const klaar = vast.filter((x) => x.paid);
    return this._uitklap('betaald', 'Betaald', `${klaar.length} van ${vast.length} · ${euro(som(klaar))}`, this._rijen(klaar, 'Nog niets afgevinkt.'));
  }

  _categorieen(posten) {
    const c = {};
    posten.filter(isKosten).forEach((x) => { const k = x.category || (x.kind === 'variable' ? 'Losse kosten' : 'Overig'); c[k] = (c[k] || 0) + x.amount; });
    const rijen = Object.entries(c).filter((x) => x[1] > 0).sort((a, b) => b[1] - a[1]);
    const totaal = rijen.reduce((s, x) => s + x[1], 0);
    return this._kaart('Per categorie', euro(totaal), rijen.length ? rijen.map(([k, v]) => el('div', { class: 'balk', title: `${Math.round((v / totaal) * 100)}% van de kosten` },
      el('div', {}, el('span', {}, k), el('span', {}, euro(v))), el('i', { style: `width:${Math.max(1, (v / rijen[0][1]) * 100)}%` }))) : grijs('Nog geen kosten.'));
  }

  /* ---- pagina van een persoon ---- */
  _persoon(p) {
    const per = this._periode(p, this._i) || this._periode(p, (this._i = 0));
    const { start, eind, soort, posten } = per;
    const t = tel(posten);
    const rest = dagen(vandaag(), eind);
    const status = { later: 'Vooruitblik', eerder: 'Eerdere periode', nu: rest > 0 ? `Nog ${rest} ${rest === 1 ? 'dag' : 'dagen'}` : 'De nieuwe periode begint vannacht' }[soort];
    const pijl = (kant, naam, stap) => el('button', { class: 'i', type: 'button', f: naam, 'aria-label': naam, disabled: !this._periode(p, this._i + stap), onclick: () => { this._i += stap; this._teken(); } }, icoon(`chevron-${kant}`));
    const erin = posten.filter((x) => x.kind === 'income' || x.kind === 'savings').sort((a, b) => a.kind.localeCompare(b.kind) || opDatum(a, b));
    const nieuw = () => this._bewerk({ ...this._plek(p, per), name: '', kind: 'income' }, p);
    const vorige = (soort === 'nu' && this._periode(p, -1)?.posten.filter((x) => !x.paid && x.amount > 0 && isKosten(x))) || [];
    return {
      kop: [el('ha-card', {},
        el('div', { class: 'nav' },
          pijl('left', 'Vorige periode', -1),
          el('div', {}, el('b', {}, periodeTekst(start, eind)), el('span', { class: 'grijs' }, status)),
          pijl('right', 'Volgende periode', 1)),
        this._tegels(t, `${euro(t.over / (dagen(start, eind) / 7))} per week`))],
      kolommen: [
        [this._komtEraan(posten, soort, vorige), soort === 'later' ? null : this._betaald(posten)],
        [this._losseKosten(p, per), this._kaart('Inkomsten en sparen', knop('Toevoegen', nieuw), this._rijen(erin, 'Nog geen inkomsten.'))],
        [this._categorieen(posten), this._vastePosten(p), this._instellingen(p)],
      ],
    };
  }

  /* Bij wie, in welke periode en met welke datum een nieuwe post komt. */
  _plek(p, per) {
    if (per.soort === 'eerder') return { person: p.id, per, date: '' };
    return { person: p.id, date: per.soort === 'later' ? per.start : vandaag() < per.eind ? vandaag() : plus(per.eind, -1) };
  }

  /* Blijft hetzelfde element zolang persoon en periode gelijk zijn, zodat je door kunt typen. */
  _losseKosten(p, per) {
    const los = per.posten.filter((x) => x.kind === 'variable');
    const sleutel = `${p.id} ${per.soort} ${per.start}`;
    if (this._los?.sleutel !== sleutel) {
      const kop = el('h2');
      const rijen = el('div');
      this._los = { sleutel, kop, rijen, kaart: el('ha-card', {}, kop, rijen, this._snel(p)) };
    }
    this._los.per = per;
    this._los.kop.replaceChildren('Losse kosten', el('span', {}, euro(som(los))));
    this._los.rijen.replaceChildren(this._rijen(los, 'Nog geen losse kosten.'));
    return this._los.kaart;
  }

  _snel(p) {
    const naam = el('input', { class: 'sn', placeholder: 'Naam', 'aria-label': 'Naam', autocomplete: 'off' });
    const bedrag = el('input', { class: 'sb', placeholder: 'Bedrag', 'aria-label': 'Bedrag', inputmode: 'decimal', autocomplete: 'off' });
    const melding = el('p', { class: 'melding let', role: 'alert' });
    const form = el('form', { class: 'snel' }, naam, bedrag, el('button', { class: 'k vol', type: 'submit' }, 'Toevoegen'), melding);
    naam.oninput = () => { melding.textContent = ''; };
    bedrag.oninput = naam.oninput;
    form.onsubmit = async (e) => {
      e.preventDefault();
      const v = leesBedrag(bedrag.value);
      if (!naam.value.trim()) { melding.textContent = 'Vul een naam in.'; naam.focus(); return; }
      if (!(v > 0)) { melding.textContent = 'Vul een bedrag in, zoals 45,00.'; bedrag.focus(); return; }
      const { per } = this._los;
      const x = { ...this._plek(p, per), name: naam.value.trim(), amount: v, kind: 'variable', paid: per.soort !== 'later' };
      naam.value = '';
      bedrag.value = '';
      naam.focus();
      let goed = false;
      await this._achterElkaar(async () => { goed = await this._bewaar(x); });
      if (!goed && !naam.value) { naam.value = x.name; bedrag.value = invoerBedrag(v); }
    };
    return form;
  }

  _vastePosten(p) {
    const volgorde = Object.keys(SOORTEN);
    const oud = (v) => !!v.until && v.until < p.start;
    const vast = this._d.recurring.filter((v) => v.person === p.id).map((v) => ({ ...v, waar: 'vast' }))
      .sort((a, b) => oud(a) - oud(b) || volgorde.indexOf(a.kind) - volgorde.indexOf(b.kind) || (a.day || 0) - (b.day || 0) || a.name.localeCompare(b.name) || (a.from || '').localeCompare(b.from || ''));
    const onder = (v) => [v.kind === 'fixed' ? v.category : SOORTEN[v.kind], v.from ? `vanaf ${lang(v.from)}` : null, v.until ? `${oud(v) ? 'liep ' : ''}t/m ${lang(v.until)}` : null].filter(Boolean).join(' · ');
    return this._uitklap('vast', 'Vaste posten', `${vast.filter((v) => !oud(v)).length} posten`,
      grijs('Dit komt elke maand terug. Een wijziging telt vanaf de volgende periode.'),
      vast.map((v) => el('div', { class: `rij${oud(v) ? ' ok' : ''}` },
        el('span', { class: 'd' }, v.day ? `de ${v.day}e` : 'begin'),
        el('button', { class: 'n', type: 'button', onclick: () => this._bewerk(v, p) }, v.name, el('small', {}, onder(v))),
        el('span', { class: 'b' }, euro(v.amount)))),
      el('div', { class: 'knop' }, knop('Vaste post toevoegen', () => this._bewerk({ waar: 'vast', person: p.id, name: '', kind: 'fixed', day: 1 }, p))));
  }

  _instellingen(p) {
    const nu = knop('Nu een nieuwe periode beginnen');
    nu.disabled = vandaag() <= p.start;
    let zeker = false;
    nu.onclick = async () => {
      if (!zeker) { zeker = true; nu.textContent = 'Zeker weten? Tik nog een keer'; nu.classList.add('weg'); return; }
      nu.disabled = true;
      await this._ws('start_period', { person: p.id, start: vandaag() });
      this._teken();
    };
    const kies = el('select', { f: 'begindag', 'aria-label': 'Begindag', onchange: async (e) => { if (!(await this._ws('set_begin_day', { person: p.id, day: Number(e.target.value) }))) this._teken(); } },
      Array.from({ length: 28 }, (_, i) => el('option', { value: i + 1, selected: i + 1 === p.begin_day }, `De ${i + 1}e`)));
    return this._uitklap('begindag', 'Begindag', `de ${p.begin_day}e`,
      grijs('Op deze dag begint een nieuwe periode, meestal als het salaris komt.'), kies,
      grijs(p.next_start > vandaag() ? `De volgende periode begint vanzelf op ${lang(p.next_start)}.` : 'De nieuwe periode begint vannacht.', ' Een periode duurt minstens 20 dagen.'), nu);
  }

  /* ---- pagina samen ---- */
  _samen() {
    const mensen = this._mensen();
    const per = mensen.map((p) => {
      const x = this._periode(p, 0);
      x.posten.forEach((y) => { y.wie = p.name; });
      return x;
    });
    const alles = per.flatMap((x) => x.posten).filter((x) => !x.mutual).sort(opDatum);
    const t = tel(alles);
    const pp = per.map((x) => tel(x.posten));
    const onderling = per.flatMap((x, i) => {
      const o = tel(x.posten.filter((y) => y.mutual));
      return [o.kosten ? `${mensen[i].name} betaalt ${euro(o.kosten)}` : null, o.income ? `${mensen[i].name} ontvangt ${euro(o.income)}` : null];
    }).filter(Boolean);
    const los = alles.filter((x) => x.kind === 'variable');
    const regel = (naam, k, klas) => el('tr', { class: klas }, el('td', {}, naam), pp.map((x) => el('td', {}, euro(x[k]))));
    const namen = () => mensen.map((p) => el('th', {}, p.name));
    return {
      kop: [el('ha-card', {},
        el('div', { class: 'nav' }, el('div', {}, el('b', {}, mensen.map((p) => p.name).join(' en ').replace(/ en (?=.* en )/g, ', ') + ' samen'), el('span', { class: 'grijs' }, per.map((x, i) => `${mensen[i].name}: ${kort(x.start)} t/m ${kort(plus(x.eind, -1))}`).join(' · ')))),
        this._tegels(t),
        onderling.length ? grijs(`Wat jullie aan elkaar betalen telt hier niet mee: ${onderling.join(', ')}.`) : null)],
      kolommen: [
        [this._kaart('Per persoon', null, el('table', {}, el('tr', {}, el('th'), namen()),
          regel('Inkomsten', 'income'), regel('Vaste kosten', 'fixed'), regel('Losse kosten', 'variable'), regel('Sparen', 'savings'), regel('Over', 'over', 'vet'), regel('Nog te betalen', 'open')),
        onderling.length ? grijs('In deze tabel tellen onderlinge betalingen wel mee.') : null),
        this._overPerPeriode(namen())],
        [this._komtEraan(alles, 'nu'), this._betaald(alles),
          this._kaart('Losse kosten', euro(som(los)), this._rijen(los, 'Nog geen losse kosten.')),
          this._kaart('Inkomsten', euro(t.income), this._rijen(alles.filter((x) => x.kind === 'income'), 'Nog geen inkomsten.'))],
        [this._categorieen(alles), this._wensen()],
      ],
    };
  }

  _overPerPeriode(namen) {
    const mensen = this._mensen();
    const terug = Math.min(6, Math.max(...mensen.map((p) => this._eerder(p).length)));
    const rijen = [];
    for (let i = -terug; i <= 3; i++) {
      const per = mensen.map((p) => this._periode(p, i));
      const samen = per.every(Boolean) ? euro(tel(per.flatMap((x) => x.posten.filter((y) => !y.mutual))).over) : '–';
      rijen.push(el('tr', { class: i === 0 ? 'vet' : i > 0 ? 'straks' : null },
        el('td', {}, per.map((x) => (x ? kort(x.start) : '–')).join(' / ')), per.map((x) => el('td', {}, x ? euro(tel(x.posten).over) : '–')), el('td', {}, samen)));
    }
    return this._kaart('Over per periode', null, el('table', {}, el('tr', {}, el('th', {}, 'Vanaf'), namen, el('th', {}, 'Samen')), rijen),
      grijs('De vette regel is nu. Daaronder de verwachting uit de vaste posten en wat al gepland is.'));
  }

  _wensen() {
    const alle = this._d.wishlist.map((x) => ({ ...x, waar: 'wens' })).sort((a, b) => a.bought - b.bought || (a.priority || 9) - (b.priority || 9) || a.name.localeCompare(b.name));
    const open = som(alle.filter((x) => !x.bought));
    const delen = this._mensen().length || 1;
    return this._kaart('Wensenlijst', knop('Toevoegen', () => this._bewerkWens({ waar: 'wens', name: '', priority: 3 })),
      alle.map((x) => el('div', { class: `rij${x.bought ? ' ok' : ''}` },
        el('input', { type: 'checkbox', checked: x.bought, f: x.id, 'aria-label': `${x.name} gekocht`, onchange: (e) => this._vink([x], e.target.checked) }),
        el('button', { class: 'n', type: 'button', onclick: () => this._bewerkWens(x) }, x.name, el('small', {}, x.bought ? 'gekocht' : `prioriteit ${x.priority || '–'}`)),
        /^https?:\/\//.test(x.link || '') ? el('a', { href: x.link, target: '_blank', rel: 'noreferrer' }, 'bekijk') : null,
        el('span', { class: 'b' }, euro(x.amount)))),
      grijs(alle.length ? `Samen ${euro(open)}${delen > 1 ? `, dat is ${euro(open / delen)} per persoon` : ''}.` : 'Nog niets op de lijst.'));
  }

  /* ---- vensters ---- */
  /* velden: [sleutel, label, type, waarde, keuzes]; velden in een eigen array komen naast elkaar. */
  _venster(titel, velden, bewaar, verwijder) {
    const invoer = {};
    const maak = ([k, label, type, waarde, keuzes]) => {
      const n = type === 'keuze' ? el('select', {}, keuzes.map(([v, tekst]) => el('option', { value: v, selected: String(v) === String(waarde) }, tekst)))
        : el('input', { type: { vink: 'checkbox', datum: 'date' }[type] || 'text', autocomplete: 'off', inputmode: type === 'bedrag' ? 'decimal' : null, list: keuzes ? `lijst-${k}` : null, checked: type === 'vink' && !!waarde, value: type === 'vink' ? null : (waarde ?? '') });
      invoer[k] = n;
      if (type === 'vink') return el('label', { class: 'vink' }, n, label);
      return el('label', {}, label, n, keuzes && type !== 'keuze' ? el('datalist', { id: `lijst-${k}` }, keuzes.map((v) => el('option', { value: v }))) : null);
    };
    const waarden = () => Object.fromEntries(Object.entries(invoer).map(([k, n]) => [k, n.type === 'checkbox' ? n.checked : n.value.trim()]));
    const melding = el('p', { class: 'melding let', role: 'alert' });
    const dicht = () => this._dlg.close();
    const weg = verwijder ? knop('Verwijderen', null, 'weg') : null;
    let zeker = false;
    if (weg) {
      weg.onclick = () => {
        if (!zeker) { zeker = true; weg.textContent = 'Zeker weten?'; return; }
        dicht();
        this._achterElkaar(() => verwijder(waarden()));
      };
    }
    const form = el('form', {}, el('h2', {}, titel), velden.filter(Boolean).map((v) => (Array.isArray(v[0]) ? el('div', { class: 'twee' }, v.map(maak)) : maak(v))), melding,
      el('div', { class: 'knop' }, weg, knop('Annuleren', dicht), el('button', { class: 'k vol', type: 'submit' }, 'Opslaan')));
    form.onsubmit = (e) => {
      e.preventDefault();
      const w = waarden();
      w.amount = leesBedrag(w.amount);
      if (!w.name) { melding.textContent = 'Vul een naam in.'; invoer.name.focus(); return; }
      if (!(w.amount >= 0)) { melding.textContent = 'Vul een bedrag in, zoals 45,00.'; invoer.amount.focus(); return; }
      dicht();
      this._achterElkaar(() => bewaar(w));
    };
    this._dlg.replaceChildren(form);
    this._dlg.showModal();
    (invoer.name.value ? this._dlg : invoer.name).focus(); // bij een bestaande post springt het toetsenbord niet open
  }

  _bewerk(x, p = this._mensen().find((q) => q.id === (x.person || x.per?.person))) {
    const vast = x.waar === 'vast';
    const nieuw = !x.id;
    const sjabloon = !vast && x.ref ? this._d.recurring.find((v) => x.ref.startsWith(`${v.id}@`)) : null;
    const velden = [
      ['name', 'Naam', 'tekst', x.name],
      [['amount', 'Bedrag', 'bedrag', invoerBedrag(x.amount)], vast ? ['day', 'Dag', 'keuze', x.day || 0, [[0, 'Begin van de periode'], ...Array.from({ length: 31 }, (_, i) => [i + 1, `De ${i + 1}e`])]] : ['date', 'Datum', 'datum', x.date]],
      [['kind', 'Soort', 'keuze', x.kind, Object.entries(SOORTEN)], ['category', 'Categorie', 'tekst', x.category, this._d.categories]],
      ['supplier', 'Leverancier', 'tekst', x.supplier],
      vast ? [['from', 'Vanaf', 'datum', x.from], ['until', 'Tot en met', 'datum', x.until]] : null,
      ['manual', 'Zelf betalen, dus geen incasso', 'vink', x.manual],
      ['credit_card', 'Met de creditcard', 'vink', x.credit_card],
      ['mutual', 'Onderling, telt niet mee bij Samen', 'vink', x.mutual],
      vast ? null : ['ook', sjabloon ? 'Ook wijzigen voor de volgende periodes' : 'Komt elke maand terug', 'vink', false],
    ];
    const titel = vast ? (nieuw ? 'Vaste post toevoegen' : 'Vaste post wijzigen') : nieuw ? 'Post toevoegen' : 'Post wijzigen';
    this._venster(titel, velden, async (w) => {
      const { ook, day, ...rest } = w;
      const verplaatst = !vast && w.date !== x.date;
      const nu = { ...x, ...rest, ...(vast ? { day: Number(day) } : {}) };
      if (!(await this._bewaar(nu)) || !ook) return;
      const { from, until, date, ...gedeeld } = rest;
      if (sjabloon) await this._bewaar({ ...sjabloon, waar: 'vast', ...gedeeld, ...(verplaatst && date ? { day: naarDatum(date).getDate() } : {}) });
      else await this._bewaar({ ...gedeeld, waar: 'vast', person: p.id, day: date ? naarDatum(date).getDate() : 0, from: date >= p.next_start ? plus(date, 1) : p.next_start });
    }, nieuw ? null : async (w) => {
      if (await this._verwijder(x) && w.ook && sjabloon) await this._verwijder(sjabloon);
    });
  }

  _bewerkWens(x) {
    const nieuw = !x.id;
    this._venster(nieuw ? 'Wens toevoegen' : 'Wens wijzigen', [
      ['name', 'Naam', 'tekst', x.name],
      [['amount', 'Bedrag', 'bedrag', invoerBedrag(x.amount)], ['priority', 'Prioriteit', 'keuze', x.priority || 3, [[1, '1 (eerst)'], [2, '2'], [3, '3'], [4, '4'], [5, '5 (laatst)']]]],
      ['link', 'Link', 'tekst', x.link],
    ], (w) => this._bewaar({ ...x, ...w, priority: Number(w.priority), waar: 'wens' }), nieuw ? null : () => this._verwijder(x));
  }
}
if (!customElements.get('household-budget-card')) customElements.define('household-budget-card', HouseholdBudgetCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === 'household-budget-card')) window.customCards.push({ type: 'household-budget-card', name: 'Household budget', description: `Budget per persoon en samen (versie ${VERSIE})` });
