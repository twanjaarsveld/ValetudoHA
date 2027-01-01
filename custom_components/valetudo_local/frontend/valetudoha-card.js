/* ValetudoHA Fleet — bundled dashboard card. No external frontend dependencies. */
(() => {
  "use strict";
  const TAG = "valetudoha-card";
  if (customElements.get(TAG)) return;

  const NS = "valetudo_local";
  const EDITOR_TAG = "valetudoha-card-editor";
  const ROBOT_ICON_URL = "/valetudoha/robot.png";
  const DEFAULTS = {
    title: "Vacuums", columns: 2, show_title: true, show_summary: true,
    show_icon: true, show_names: true, short_names: true, show_status: true,
    show_battery: true, show_quick_actions: true, show_maps: true,
    show_power: true, power_off_action: "return_to_base",
  };
  const labels = {
    cleaning: "Cleaning", returning: "Returning", docked: "Docked",
    charging: "Charging", idle: "Idle", paused: "Paused", error: "Error",
    unavailable: "Offline", unknown: "Unknown", manual_control: "Manual control",
    off: "Idle", on: "Active",
  };
  const cleanable = new Set(["idle", "docked", "charging", "paused", "off"]);
  const moving = new Set(["cleaning", "returning", "manual_control", "on"]);
  const powerActive = state => moving.has(state) || state==="paused";
  const offline = new Set(["unavailable", "unknown"]);
  const label = (state) => labels[state] || state.replaceAll("_", " ");
  const el = (tag, cls, txt) => {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    if (txt !== undefined) element.textContent = txt;
    return element;
  };
  const icon = (name) => {
    const element = el("ha-icon");
    element.setAttribute("icon", name);
    return element;
  };
  const button = (text, ico, cls, handler) => {
    const element = el("button", cls);
    element.type = "button";
    element.setAttribute("aria-label", text);
    element.append(icon(ico), el("span", "", text));
    element.addEventListener("click", handler);
    return element;
  };

  // Use the very same bundled Roborock artwork as the integration's brand.
  const robotImage = () => {
    const node = el("span","robot");
    const img = el("img","robot-image");
    img.src = ROBOT_ICON_URL;
    img.alt = "";
    img.decoding = "async";
    node.append(img);
    return node;
  };
  const displayName = (robot, config, compact=false) => {
    const alias = config.names?.[robot.id];
    if (typeof alias === "string" && alias.trim()) return alias.trim();
    return compact && config.short_names !== false
      ? robot.name.replace(/^Roborock\s+(?=S\d)/i, "") : robot.name;
  };
  // Paused cleaning is still a started session; returning is already docking.
  const quickAction = robot => (moving.has(robot.state) || ["paused","error"].includes(robot.state))
    ? "return_to_base" : "start";

  function mapFor(hass, id, attributes) {
    // Preserve renamed entities. The backend supplies the exact registry ID;
    // the same-device lookup also works before the first full status refresh.
    const exists = (x) => typeof x === "string" && x.startsWith("image.") && hass.states[x];
    if (exists(attributes.valetudoha_map)) return attributes.valetudoha_map;
    const entries = hass.entities || {};
    const device = entries[id]?.device_id;
    if (!device) return null;
    return Object.entries(entries).find(([entity, item]) =>
      exists(entity) && item.device_id === device && item.platform === NS
    )?.[0] || null;
  }

  function discover(hass) {
    if (!hass) return [];
    return Object.entries(hass.states || {})
      .filter(([id, state]) => id.startsWith("vacuum.") &&
        (state.attributes?.valetudoha === true || hass.entities?.[id]?.platform === NS))
      .map(([id, entity]) => {
        const a = entity.attributes || {};
        const state = entity.state === "unavailable" ? entity.state : (a.status || entity.state || "unknown");
        let battery = a.valetudoha_battery ?? a.battery_level;
        if (typeof battery !== "number" || !Number.isFinite(battery) || battery < 0 || battery > 100) battery = null;
        const mapId = mapFor(hass, id, a);
        const map = mapId ? hass.states[mapId] : null;
        let mapUrl = null;
        if (map && !offline.has(map.state) && map.attributes?.access_token) {
          mapUrl = "/api/image_proxy/" + encodeURIComponent(mapId)
            + "?token=" + encodeURIComponent(map.attributes.access_token)
            + "&state=" + encodeURIComponent(map.state);
        }
        // hassUrl respects externally proxied/relative HA installations.
        if (mapUrl && typeof hass.hassUrl === "function") mapUrl = hass.hassUrl(mapUrl);
        const fan = Array.isArray(a.fan_speed_list) ? a.fan_speed_list.filter(x => typeof x === "string") : [];
        return {id, name: a.friendly_name || id.slice(7).replaceAll("_", " "),
          state, battery, mapUrl, fan, fanSpeed: a.fan_speed || "", voiceSupported: a.valetudoha_voice_supported === true, sshSupported: a.valetudoha_ssh_supported === true, locateSupported: a.valetudoha_locate_supported === true};
      }).sort((a, b) => a.name.localeCompare(b.name, undefined, {numeric: true}) || a.id.localeCompare(b.id));
  }

  const CSS = `
    :host { display:block; container: fleet / inline-size; font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif);
      color:var(--primary-text-color); --accent:var(--primary-color, #03a9f4);
      --muted:var(--secondary-text-color,#777); --line:var(--divider-color,rgba(127,127,127,.23));
      --surface:var(--card-background-color,var(--ha-card-background,#fff)); }
    * { box-sizing:border-box; }
    ha-card { padding:15px; }
    button, select { font:inherit; }
    button { cursor:pointer; color:inherit; background:transparent; border:0; border-radius:12px;
      display:inline-flex; align-items:center; justify-content:center; gap:7px; min-height:40px;
      padding:8px 11px; -webkit-tap-highlight-color:transparent; }
    button:hover:not(:disabled) { background:var(--secondary-background-color,rgba(127,127,127,.12)); }
    button:focus-visible,select:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
    button:disabled { opacity:.38; cursor:default; }
    ha-icon { --mdc-icon-size:20px; flex:none; }
    .header { display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:11px; }
    h2,h3,p { margin:0; }
    h2 { font-size:19px; font-weight:600; line-height:1.3; }
    h3 { font-size:15px; font-weight:600; line-height:1.3; overflow-wrap:anywhere; }
    .summary, .meta { color:var(--muted); font-size:12px; line-height:1.4; }
    .header > div:first-child {min-width:0;overflow-wrap:anywhere}
    .header-actions {margin-left:auto;display:flex;align-items:center;gap:4px;flex:none}
    .power {width:40px;height:40px;padding:7px;flex:none;border-radius:50%;
      background:color-mix(in srgb,var(--primary-text-color) 7%,transparent);color:var(--muted)}
    .power span {display:none} .power ha-icon {--mdc-icon-size:24px}
    .power.on {color:var(--accent);background:color-mix(in srgb,var(--accent) 15%,transparent)}
    .open { margin-left:auto; flex-direction:row-reverse; color:var(--accent); font-weight:600; white-space:nowrap; padding:5px 3px 5px 8px; }
    .tiles { display:grid; grid-template-columns:repeat(var(--columns,2),minmax(0,1fr)); gap:8px; }
    .tile { display:flex; align-items:center; gap:4px; min-width:0; padding:7px 8px; border-radius:12px;
      background:color-mix(in srgb,var(--primary-text-color) 5%,transparent); container: robot-tile / inline-size; }
    .tile-main { display:flex; flex:1; align-items:center; justify-content:flex-start; text-align:left; gap:8px; padding:2px 0;
      min-height:43px; min-width:0; border-radius:8px; }
    .tile-info { display:block; flex:1; min-width:0; }
    .tile-main .name { font-weight:600; font-size:14px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .robot { display:grid; place-items:center; width:37px; height:37px; flex:none; }
    .robot-image { display:block; width:100%; height:100%; object-fit:contain; }
    .tile .status { font-size:12px; color:var(--muted); margin-top:3px; overflow-wrap:anywhere; line-height:1.35; }
    .active .status { color:var(--accent); }
    .error .status { color:var(--error-color,#dc4848); }
    .quick { flex:none; min-width:0; min-height:36px; border-radius:10px; padding:7px 8px; gap:4px;
      color:var(--primary-text-color); background:color-mix(in srgb,var(--primary-text-color) 7%,transparent);
      font-size:12px; font-weight:600; white-space:nowrap; }
    .quick ha-icon { --mdc-icon-size:18px; }
    .active .quick { color:var(--accent); background:color-mix(in srgb,var(--accent) 12%,transparent); }
    @container robot-tile (max-width:195px) {
      .quick { width:36px; height:40px; padding:6px; }
      .quick span { display:none; }
      .tile-main { gap:5px; }
      .tile-main .robot { width:29px; height:29px; }
      .tile-main .name { font-size:13px; }
      .tile .status { font-size:11px; }
    }
    @container fleet (max-width:470px) {
      .tiles { grid-template-columns:repeat(var(--small-columns,2),minmax(0,1fr)); }
    }
    @container fleet (max-width:275px) {
      .header-actions .open span {display:none} .tiles { grid-template-columns:1fr; }
    }
    .battery { display:flex; gap:4px; align-items:center; font-size:12px; color:var(--muted); white-space:nowrap; }
    .battery ha-icon { --mdc-icon-size:16px; }
    .bulk { display:flex; flex-wrap:wrap; gap:7px; margin-top:14px; }
    .bulk button { flex:1 1 max-content; min-height:39px; font-size:13px; border:1px solid var(--line); }
    .bulk .primary { color:var(--accent); background:color-mix(in srgb,var(--accent) 11%,transparent); border-color:transparent; font-weight:600; }
    .automation.on { color:var(--accent); }
    .feedback { font-size:12px; color:var(--muted); margin-top:9px; overflow-wrap:anywhere; }
    .feedback:empty { display:none; }
    .empty { color:var(--muted); text-align:center; font-size:14px; padding:20px 2px; }
    [hidden] { display:none !important; }
    /* The modal lives in the top layer; never size it to the dashboard card. */
    dialog { color:var(--primary-text-color); background:var(--surface); padding:0;
      overscroll-behavior:contain; }
    dialog::backdrop { background:rgba(0,0,0,.62); }
    .fleet-dialog { position:fixed; inset:0; margin:0; width:100vw; height:100vh; height:100dvh;
      max-width:none; max-height:none; border:0; border-radius:0; overflow:hidden;
      background:var(--primary-background-color,var(--surface)); }
    .fleet-dialog[open] { display:flex; flex-direction:column; }
    .dialog-head { display:flex; align-items:center; justify-content:space-between; gap:12px;
      padding:clamp(10px,1.5vw,20px) clamp(12px,2vw,28px); flex:none;
      padding-top:max(12px,env(safe-area-inset-top)); border-bottom:1px solid var(--line); }
    .dialog-head h2 { font-size:clamp(19px,2vw,27px); letter-spacing:-.025em; }
    .dialog-head .close { width:42px; height:42px; padding:8px; border-radius:50%;
      background:color-mix(in srgb,var(--primary-text-color) 7%,transparent); flex:none; }
    .dialog-head .close span { display:none; }
    .dialog-body { padding:clamp(8px,1.3vw,18px) clamp(10px,2vw,28px);
      padding-bottom:max(12px,env(safe-area-inset-bottom)); flex:1; min-height:0;
      display:flex; flex-direction:column; gap:clamp(8px,1.2vw,14px); }
    .dialog-body > .bulk { margin:0; flex:none; display:grid; grid-auto-flow:column; grid-auto-columns:1fr; gap:6px; }
    .dialog-body > .bulk button { white-space:nowrap; min-width:0; padding:6px; min-height:38px; }
    .details { flex:1; min-height:0; display:grid;
      grid-template-columns:repeat(var(--fleet-cols,2),minmax(0,1fr));
      grid-template-rows:repeat(var(--fleet-rows,2),minmax(0,1fr)); gap:clamp(8px,1.2vw,16px); }
    .robot-detail { background:var(--surface); border:1px solid var(--line); border-radius:16px;
      padding:clamp(7px,1vw,13px); min-width:0; min-height:0; overflow:hidden;
      display:flex; flex-direction:column; gap:6px; container:detail / inline-size; }
    .detail-head { display:flex; align-items:center; gap:9px; justify-content:space-between; flex:none; }
    .detail-head .robot { width:38px; height:38px; }
    .detail-info { flex:1; min-width:0; }
    .detail-info h3 { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
    .detail-info .status { font-size:12px; color:var(--muted); margin-top:3px; }
    .robot-detail.active .status { color:var(--accent); }
    .robot-detail.error .status { color:var(--error-color,#dc4848); }
    .detail-head .battery { font-size:13px; }
    .map { flex:1; min-height:0; position:relative; border-radius:9px; display:grid; place-items:center;
      overflow:hidden; background:color-mix(in srgb,var(--primary-text-color) 3%,transparent); }
    .map img { position:absolute; inset:0; width:100%; height:100%; object-fit:contain; display:block; }
    .map .meta { text-align:center; padding:4px; }
    .map-expand {position:absolute;right:5px;bottom:5px;z-index:1;min-width:32px;min-height:32px;
      padding:5px;border:1px solid var(--line);background:var(--surface);border-radius:8px}
    .map-expand span {display:none}
    .dialog-nav {display:flex;gap:6px;align-items:center;flex:none}
    .dialog-nav .back-fleet {color:var(--accent);font-weight:600;white-space:nowrap}
    .single .robot-detail {padding:clamp(8px,1.3vw,18px);gap:10px}
    .single .detail-head .robot {width:42px;height:42px}
    .single .detail-actions button {min-height:44px;font-size:14px}
    .single .detail-options {justify-content:flex-end}
    .single .fanline {margin-right:auto}
    .single .voice-open {min-height:40px;font-size:13px;border:1px solid var(--line);padding:6px 12px}
    .map-only .robot-detail {border:0;padding:0;background:transparent}
    .map-only .robot-detail .detail-head,.map-only .detail-actions,.map-only .detail-options {display:none}
    .map-only .dialog-body {padding:5px}
    .map-only .dialog-head {padding-block:5px}
    .voice-open.locked {color:var(--muted)}
    @media(max-width:420px) {.header-actions .open span{display:none}.single .detail-actions button {font-size:12px;min-height:40px}.dialog-nav .back-fleet span{display:none}}

    .detail-actions { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:5px; flex:none; }
    .detail-actions button { min-width:0; min-height:35px; font-size:12px; padding:5px 3px; gap:4px;
      background:color-mix(in srgb,var(--primary-text-color) 6%,transparent); }
    .no-locate .detail-actions {grid-template-columns:repeat(3,minmax(0,1fr))}
    .detail-actions button:first-child:not(:disabled) { color:var(--accent);
      background:color-mix(in srgb,var(--accent) 12%,transparent); font-weight:600; }
    .detail-actions ha-icon { --mdc-icon-size:18px; }
    .detail-options { display:flex; align-items:center; justify-content:space-between; gap:8px; flex:none; }
    .voice-open { min-height:30px; font-size:12px; color:var(--accent); padding:3px 6px; margin-left:auto; }
    .fanline { display:flex; align-items:center; gap:6px; font-size:12px; color:var(--muted); min-width:0; }
    select { color:var(--primary-text-color); background:var(--surface); border:1px solid var(--line);
      border-radius:8px; padding:4px 6px; max-width:100%; min-width:0; }
    .fleet-pages { flex:none; display:flex; align-items:center; justify-content:center; gap:10px; }
    .fleet-pages button { min-height:32px; border:1px solid var(--line); padding:2px 8px; }
    .dialog-body > .feedback { flex:none; margin:0; max-height:2.8em; overflow:auto; }
    .cleaning .robot-image { animation:vacuum-clean 2.4s ease-in-out infinite; }
    @keyframes vacuum-clean { 0%,100% {transform:translate(-1px,0) rotate(-8deg)}
      25% {transform:translate(2px,-2px) rotate(5deg)} 50% {transform:translate(0,2px) rotate(11deg)}
      75% {transform:translate(-2px,1px) rotate(-3deg)} }
    @media(prefers-reduced-motion:reduce) {.cleaning .robot-image {animation:none}}
    @container detail (max-width:290px) {
      .detail-actions button span {display:none} .detail-actions button {min-height:34px}
      .detail-head .robot {width:30px;height:30px} .detail-head h3 {font-size:13px}
      .voice-open {font-size:11px;padding-inline:3px;white-space:normal;line-height:1.15} .fanline {gap:4px}
    }
    @media(max-width:570px) {
      ha-card {padding:12px} .tile {padding:7px 6px}
      .dialog-body > .bulk button {font-size:11px;gap:4px}
      .dialog-body > .bulk ha-icon {--mdc-icon-size:16px}
    }
    @media(max-height:600px) {
      .dialog-head {padding-block:7px} .dialog-head .close {width:36px;height:36px;min-height:36px}
      .robot-detail {gap:4px;padding:7px} .detail-head .robot {width:31px;height:31px}
      .detail-actions button {min-height:32px} .voice-open {min-height:28px}
      .dialog-body {gap:7px;padding-block:7px} .dialog-body > .bulk button {min-height:34px}
    }
    @media(max-height:400px) {
      .dialog-head .summary {display:none} .dialog-head {padding-block:4px}
      .dialog-body {gap:5px}
    }
  `;

  class ValetudoHACard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({mode:"open"});
      this._robots = [];
      this._tiles = new Map();
      this._details = new Map();
      this._busy = new Set();
      this._bulkBusy = false;
      this._lastSignature = "";
      this._feedback = "";
      this._detailPage = 0;
      this._selectedRobot = null;
      this._mapOnly = false;
      this._resizeFleet = () => this._layoutFleet();
    }

    static getStubConfig() { return {type:"custom:valetudoha-card"}; }
    static getConfigElement() { return document.createElement(EDITOR_TAG); }

    setConfig(config) {
      if (!config || typeof config !== "object") throw new Error("Invalid ValetudoHA card configuration.");
      if (config.automation && (typeof config.automation !== "string" || !config.automation.startsWith("automation."))) {
        throw new Error("automation must be an automation entity ID.");
      }
      if (config.columns !== undefined && (!Number.isInteger(config.columns) || config.columns < 1 || config.columns > 4)) {
        throw new Error("columns must be an integer from 1 to 4.");
      }
      if (config.power_off_action !== undefined && !["return_to_base","stop"].includes(config.power_off_action)) throw new Error("Invalid fleet power off action.");
      if (config.names !== undefined && (!config.names || typeof config.names !== "object" || Array.isArray(config.names))) {
        throw new Error("names must map robot entity IDs to display names.");
      }
      this._config = {...DEFAULTS,...config};
      if (!this._card) this._build();
      this._lastSignature = "";
      this._render(true);
    }

    set hass(value) {
      this._hass = value;
      if (this._card) this._render();
    }
    getCardSize() { return Math.max(2, 1 + Math.ceil(this._robots.length / (this._config?.columns || 2))); }
    getGridOptions() { return {columns:12, min_columns:6, rows:"auto"}; }
    disconnectedCallback() { this.shadowRoot.querySelector(".voice-manager")?.close(); if (this._dialog?.open) this._dialog.close(); }

    _build() {
      const style = el("style");
      style.textContent = CSS;
      this._card = el("ha-card");
      const header = el("div", "header");
      const heading = el("div");
      this._title = el("h2");
      this._summary = el("p", "summary");
      heading.append(this._title,this._summary);
      this._open = button("Fleet","mdi:chevron-right","open",() => this._showDialog());
      this._open.setAttribute("aria-label","Open all vacuum controls");
      this._power=button("Start all vacuums","mdi:power","power",()=>this._togglePower());
      const headerActions=el("div","header-actions");headerActions.append(this._power,this._open);
      header.append(heading,headerActions);
      this._grid = el("div","tiles");
      this._empty = el("p","empty","No ValetudoHA robots found.");
      this._compactFeedback = el("p","feedback");
      this._compactFeedback.setAttribute("role","status");
      this._card.append(header,this._grid,this._empty,this._compactFeedback);

      this._dialog = el("dialog","fleet-dialog");
      this._dialog.setAttribute("aria-label","All ValetudoHA vacuums");
      const dialogHeader = el("div","dialog-head");
      const dialogHeading = el("div");
      this._dialogTitle = el("h2","", "Vacuums");
      this._dialogSummary = el("p","summary");
      dialogHeading.append(this._dialogTitle,this._dialogSummary);
      this._close = button("Close","mdi:close","close",() => this._dialog.close());
      this._close.setAttribute("aria-label","Close fleet");
      this._backFleet=button("Fleet","mdi:view-grid-outline","back-fleet",()=>this._showDialog());
      this._backFleet.setAttribute("aria-label","Back to all vacuums");
      this._backFleet.hidden=true;
      const nav=el("div","dialog-nav");nav.append(this._backFleet,this._close);
      dialogHeader.append(dialogHeading,nav);
      const body = el("div","dialog-body");
      this._detailBulk = this._makeBulk();
      this._detailGrid = el("div","details");
      this._dialogEmpty = el("p","empty","No ValetudoHA robots found.");
      this._detailFeedback = el("p","feedback");
      this._detailFeedback.setAttribute("role","status");
      this._pageBar=el("nav","fleet-pages");
      this._pagePrev=button("Previous","mdi:chevron-left","",()=>{this._detailPage--;this._layoutFleet();});
      this._pageNext=button("Next","mdi:chevron-right","",()=>{this._detailPage++;this._layoutFleet();});
      this._pageLabel=el("span","meta");this._pageLabel.setAttribute("aria-live","polite");
      this._pageBar.append(this._pagePrev,this._pageLabel,this._pageNext);
      this._pageBar.hidden=true;
      body.append(this._detailBulk.node,this._detailGrid,this._dialogEmpty,this._pageBar,this._detailFeedback);
      this._dialog.append(dialogHeader,body);
      this._dialog.addEventListener("click", event => {
        if (event.target !== this._dialog) return;
        const r = this._dialog.getBoundingClientRect();
        if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom)
          this._dialog.close();
      });
      this._dialog.addEventListener("close", () => {
        window.removeEventListener?.("resize",this._resizeFleet);
        const focus=this._selectedRobot?this._tiles.get(this._selectedRobot)?.main:this._open;
        this._selectedRobot=null;this._mapOnly=false;
        this._details.clear();
        this._detailGrid.replaceChildren();
        this._lastSignature = "";
        (focus||this._open).focus();
      });
      this.shadowRoot.append(style,this._card,this._dialog);
    }

    _makeBulk() {
      const node = el("div","bulk");
      const start = button("Start all","mdi:play","primary",()=>this._runBulk("start"));
      const stop = button("Stop all","mdi:stop","",()=>this._runBulk("stop"));
      const dock = button("Return all","mdi:home","",()=>this._runBulk("return_to_base"));
      const auto = button("Auto","mdi:calendar-clock","automation",()=>this._toggleAuto());
      node.append(start,stop,dock,auto);
      return {node,start,stop,dock,auto};
    }

    _showDialog(id=null,mapOnly=false) {
      if(id!==null&&!this._robots.some(r=>r.id===id)) return;
      this._selectedRobot=id;
      this._mapOnly=!!id&&mapOnly;
      this._detailPage=0;
      if (!this._dialog.open) {
        this._dialog.showModal();
        window.addEventListener?.("resize",this._resizeFleet);
      }
      this._render(true);
    }

    _visibleRobots() {
      return this._selectedRobot?this._robots.filter(r=>r.id===this._selectedRobot):this._robots;
    }

    _layoutFleet() {
      if (!this._dialog?.open) return;
      const robots=this._visibleRobots();
      const w=window.innerWidth||1024,h=window.innerHeight||768,n=robots.length;
      const maxCols=Math.max(1,Math.min(4,Math.floor((w-24)/225)));
      const maxRows=Math.max(1,Math.min(w<580?2:3,Math.floor((h-138)/(h<600?155:205))));
      const preferred=w>=1450||(w>=1200&&h<660)?4:w>=650?2:1;
      const cols=Math.max(1,Math.min(n||1,maxCols,Math.max(preferred,Math.ceil(Math.min(n,4)/maxRows))));
      const rows=Math.max(1,Math.min(maxRows,Math.ceil(n/cols)));
      const perPage=rows*cols,pages=Math.max(1,Math.ceil(n/perPage));
      this._detailPage=Math.max(0,Math.min(this._detailPage,pages-1));
      this._detailGrid.style.setProperty("--fleet-cols",String(cols));
      this._detailGrid.style.setProperty("--fleet-rows",String(rows));
      this._robotPageSize=perPage;
      robots.forEach((r,i)=>{
        const d=this._details.get(r.id);
        if(d)d.node.hidden=Math.floor(i/perPage)!==this._detailPage;
      });
      this._pageBar.hidden=pages<=1;
      this._pagePrev.disabled=this._detailPage===0;
      this._pageNext.disabled=this._detailPage>=pages-1;
      this._pageLabel.textContent=(this._detailPage+1)+" / "+pages;
      this._detailGrid.hidden=n===0;
    }

    _battery(percentage) {
      const node = el("div","battery");
      node.append(icon("mdi:battery"),el("span","",percentage === null ? "—" : Math.round(percentage)+"%"));
      return node;
    }

    _makeTile(id) {
      const node = el("div","tile");
      const main = el("button","tile-main");
      main.type = "button";
      main.addEventListener("click",()=>this._showDialog(id));
      const robot = robotImage();
      const info = el("span","tile-info");
      const name = el("div","name");
      const status = el("div","status");
      info.append(name,status);
      main.append(robot,info);
      const toggle=button("Start","mdi:play","quick",()=>this._toggle(id));
      node.append(main,toggle);
      return {node,main,robot,info,name,status,toggle};
    }

    _makeDetail(id) {
      const node=el("article","robot-detail");
      const head=el("div","detail-head");
      const robot=robotImage();
      const info=el("div","detail-info");
      const name=el("h3");
      const status=el("p","status");
      info.append(name,status);
      const battery=this._battery(null);
      head.append(robot,info,battery);
      const map=el("div","map");
      const img=el("img");
      img.alt="Live vacuum map";
      img.hidden=true;
      const mapMessage=el("span","meta","Map unavailable");
      img.addEventListener("load",()=>{img.hidden=false;mapMessage.hidden=true;});
      img.addEventListener("error",()=>{img.hidden=true;mapMessage.hidden=false;});
      const expand=button("Expand map","mdi:fullscreen","map-expand",()=>{
        this._showDialog(id,this._selectedRobot===id?!this._mapOnly:false);
      });
      map.append(img,mapMessage,expand);
      const actions=el("div","detail-actions");
      const play=button("Start","mdi:play","",()=> {
        const r=this._robots.find(x=>x.id===id);
        if (r) this._call(r.state==="cleaning"?"pause":"start",id);
      });
      const stop=button("Stop","mdi:stop","",()=>this._call("stop",id));
      const dock=button("Dock","mdi:home","",()=>this._call("return_to_base",id));
      const locate=button("Locate","mdi:volume-high","",()=>this._call("locate",id));
      actions.append(play,stop,dock,locate);
      const fanline=el("label","fanline","Suction");
      const fan=el("select");
      fan.addEventListener("change",()=>this._call("set_fan_speed",id,{fan_speed:fan.value}));
      fanline.append(fan);
      const voice=button("Voice & sounds","mdi:account-voice","voice-open",async()=>{
        const r=this._robots.find(x=>x.id===id);
        if(!r)return;
        if(this._hass?.user?.is_admin!==true) {
          this._feedback="Voice & sounds requires a Home Assistant administrator account. Sign in as an administrator to manage audio and SSH keys.";
          this._render(true);
          return;
        }
        try {
          const {openVoiceManager}=await import("/valetudoha/voice-manager.js?v=0.1.10");
          await openVoiceManager(this.shadowRoot,()=>this._hass,r);
        } catch(e) { this._feedback=e.message||"Could not open voice manager";this._render(true); }
      });
      const options=el("div","detail-options");options.append(fanline,voice);
      node.append(head,map,actions,options);
      return {node,name,status,battery,map,img,mapMessage,expand,play,stop,dock,locate,options,fanline,fan,voice,lastMap:null};
    }

    _setButton(b,text,ico) {
      b.setAttribute("aria-label",text);
      b.querySelector("span").textContent=text;
      b.querySelector("ha-icon").setAttribute("icon",ico);
    }

    _can(robot, action) {
      if (!robot || offline.has(robot.state) || this._busy.has(robot.id)) return false;
      if (action==="start") return cleanable.has(robot.state);
      if (action==="pause") return robot.state==="cleaning";
      if (action==="stop") return moving.has(robot.state) || robot.state==="paused";
      if (action==="return_to_base") return !["docked","charging","returning"].includes(robot.state);
      if (action==="locate") return robot.locateSupported;
      if (action==="set_fan_speed") return robot.fan.length>0;
      return false;
    }

    _syncBulk(b) {
      b.start.disabled=this._bulkBusy || !this._robots.some(r=>this._can(r,"start"));
      b.stop.disabled=this._bulkBusy || !this._robots.some(r=>this._can(r,"stop"));
      b.dock.disabled=this._bulkBusy || !this._robots.some(r=>this._can(r,"return_to_base"));
      const auto=this._config.automation && this._hass?.states?.[this._config.automation];
      b.auto.hidden=!this._config.automation;
      b.auto.disabled=!auto || offline.has(auto.state) || this._busy.has(this._config.automation);
      b.auto.classList.toggle("on",auto?.state==="on");
      b.auto.setAttribute("aria-pressed",String(auto?.state==="on"));
      this._setButton(b.auto,auto?.state==="on"?"Auto on":"Auto off", "mdi:calendar-clock");
    }

    _syncTiles() {
      const present = new Set(this._robots.map(r=>r.id));
      for (const [id,t] of this._tiles) if (!present.has(id)) { t.node.remove();this._tiles.delete(id); }
      for (let i=0;i<this._robots.length;i++) {
        const r=this._robots[i];
        let t=this._tiles.get(r.id);
        if (!t) { t=this._makeTile(r.id);this._tiles.set(r.id,t); }
        if (this._grid.children[i]!==t.node) this._grid.insertBefore(t.node,this._grid.children[i]||null);
        t.node.classList.toggle("active",moving.has(r.state));
        t.node.classList.toggle("cleaning",r.state==="cleaning");
        t.node.classList.toggle("error",r.state==="error");
        const fullName=displayName(r,this._config);
        t.name.textContent=displayName(r,this._config,true);
        t.main.title=fullName;
        t.main.setAttribute("aria-label","Open "+fullName);
        t.robot.hidden=this._config.show_icon===false;
        const statusParts=[];
        if (this._config.show_status!==false) statusParts.push(label(r.state));
        if (this._config.show_battery!==false && r.battery!==null) statusParts.push(Math.round(r.battery)+"%");
        t.status.textContent=statusParts.join(" · ");
        t.status.hidden=!statusParts.length;
        // Never render an empty, unidentifiable tile if all display fields are hidden.
        t.name.hidden=this._config.show_names===false && (!t.robot.hidden || !t.status.hidden);
        t.info.hidden=t.name.hidden && t.status.hidden;
        const action=quickAction(r);
        const dock=action==="return_to_base";
        this._setButton(t.toggle,dock?"Dock":"Start",dock?"mdi:home":"mdi:play");
        t.toggle.hidden=this._config.show_quick_actions===false;
        t.toggle.disabled=!this._can(r,action);
        t.toggle.title=(dock?"Dock ":"Start ")+fullName;
        t.toggle.setAttribute("aria-label",t.toggle.title);
      }
    }

    _syncDetails() {
      if (!this._dialog.open) return;
      const robots=this._visibleRobots();
      const present=new Set(robots.map(r=>r.id));
      for (const [id,d] of this._details) if (!present.has(id)) {d.node.remove();this._details.delete(id);}
      for (let i=0;i<robots.length;i++) {
        const r=robots[i];
        let d=this._details.get(r.id);
        if (!d) {d=this._makeDetail(r.id);this._details.set(r.id,d);}
        if (this._detailGrid.children[i]!==d.node) this._detailGrid.insertBefore(d.node,this._detailGrid.children[i]||null);
        d.node.classList.toggle("active",moving.has(r.state));
        d.node.classList.toggle("cleaning",r.state==="cleaning");
        d.node.classList.toggle("error",r.state==="error");
        const name=displayName(r,this._config);
        d.name.textContent=name;
        d.status.textContent=label(r.state);
        d.battery.querySelector("span").textContent=r.battery===null?"—":Math.round(r.battery)+"%";
        const pause=r.state==="cleaning";
        this._setButton(d.play,pause?"Pause":"Start",pause?"mdi:pause":"mdi:play");
        d.play.disabled=!this._can(r,pause?"pause":"start");
        d.stop.disabled=!this._can(r,"stop");
        d.dock.disabled=!this._can(r,"return_to_base");
        d.locate.hidden=!r.locateSupported;
        d.locate.disabled=!this._can(r,"locate");
        d.locate.setAttribute("aria-label","Locate "+name);
        d.locate.title="Play location sound on "+name;
        d.node.classList.toggle("no-locate",!r.locateSupported);
        d.play.setAttribute("aria-label",(pause?"Pause ":"Start ")+name);
        d.stop.setAttribute("aria-label","Stop "+name);
        d.dock.setAttribute("aria-label","Return "+name+" to dock");
        d.map.hidden=!this._selectedRobot&&this._config.show_maps===false;
        const url=d.map.hidden?null:r.mapUrl;
        this._setButton(d.expand,this._mapOnly?"Exit full-screen map":"Expand map",this._mapOnly?"mdi:fullscreen-exit":"mdi:fullscreen");
        d.expand.setAttribute("aria-label",(this._mapOnly?"Exit full-screen map for ":"Expand map for ")+name);
        if (url!==d.lastMap) {
          d.lastMap=url;
          if (url) { d.img.src=url; }
          else {d.img.removeAttribute("src");d.img.hidden=true;d.mapMessage.hidden=false;}
        }
        // No re-creation of the image element on HA state updates.
        d.fanline.hidden=!r.fan.length;
        const fanKey=JSON.stringify(r.fan);
        if (d.fan.dataset.options!==fanKey) {
          d.fan.dataset.options=fanKey;
          d.fan.replaceChildren(...r.fan.map(value=>{
            const opt=el("option","",value);opt.value=value;return opt;
          }));
        }
        d.fan.value=r.fanSpeed;
        d.fan.disabled=!this._can(r,"set_fan_speed");
        d.voice.hidden=!(r.voiceSupported||r.sshSupported);
        const admin=this._hass?.user?.is_admin===true;
        d.voice.classList.toggle("locked",!admin);
        this._setButton(d.voice,"Voice & sounds",admin?"mdi:account-voice":"mdi:lock");
        d.voice.title=admin?"Voice & sounds":"Administrator account required";
        d.voice.disabled=offline.has(r.state);
        d.options.hidden=d.fanline.hidden && d.voice.hidden;
      }
    }

    _render(force=false) {
      if (!this._config || !this._card) return;
      this._robots=discover(this._hass);
      if(this._selectedRobot&&!this._robots.some(r=>r.id===this._selectedRobot)){this._selectedRobot=null;this._mapOnly=false;}
      const autoState=this._hass?.states?.[this._config.automation]?.state;
      const signature=JSON.stringify([this._robots,autoState,this._dialog.open,this._config.title,
        this._config.columns,this._config.show_maps,this._feedback,[...this._busy],this._bulkBusy,this._selectedRobot,this._mapOnly,this._hass?.user?.is_admin]);
      if (!force && signature===this._lastSignature) return;
      this._lastSignature=signature;
      const robots=this._robots;
      const docked=robots.filter(r=>["docked","charging"].includes(r.state)).length;
      const groups=[
        [docked,"docked"],[robots.filter(r=>r.state==="cleaning").length,"cleaning"],
        [robots.filter(r=>r.state==="returning").length,"returning"],
        [robots.filter(r=>r.state==="paused").length,"paused"],
        [robots.filter(r=>r.state==="error").length,"error"],
        [robots.filter(r=>offline.has(r.state)).length,"offline"],
        [robots.filter(r=>["manual_control","on"].includes(r.state)).length,"active"],
      ];
      const other=robots.length-groups.reduce((n,[count])=>n+count,0);
      if (other) groups.push([other,"idle / other"]);
      const parts=groups.filter(([count])=>count).map(([count,state])=>count+" "+state);
      const summary=robots.length ? robots.length+" robot"+(robots.length===1?"":"s")+(parts.length?" · "+parts.join(" · "):"") : "No robots";
      this._title.textContent=this._config.title || "Vacuums";
      const selected=this._robots.find(r=>r.id===this._selectedRobot);
      this._dialogTitle.textContent=selected?displayName(selected,this._config):this._title.textContent;
      this._dialog.classList.toggle("single",!!selected);
      this._dialog.classList.toggle("map-only",this._mapOnly);
      this._dialog.setAttribute("aria-label",selected?displayName(selected,this._config):"All ValetudoHA vacuums");
      this._backFleet.hidden=!selected;
      this._close.setAttribute("aria-label",selected?"Close robot":"Close fleet");
      this._detailBulk.node.hidden=!!selected;
      this._title.hidden=this._config.show_title===false;
      this._summary.textContent=parts.join(" · ") || "No robots";
      this._summary.hidden=this._config.show_summary===false;
      this._dialogSummary.textContent=selected?[label(selected.state),selected.battery===null?null:Math.round(selected.battery)+"%"].filter(Boolean).join(" · "):summary;
      this._empty.hidden=robots.length>0;
      this._dialogEmpty.hidden=robots.length>0;
      this._grid.style.setProperty("--columns",String(this._config.columns));
      this._grid.style.setProperty("--small-columns",String(Math.min(this._config.columns,2)));
      this._syncTiles();
      this._syncDetails();
      this._layoutFleet();
      this._syncBulk(this._detailBulk);
      this._syncPower();
      this._compactFeedback.textContent=this._feedback;
      this._detailFeedback.textContent=this._feedback;
    }

    _powerAction() {
      return this._robots.some(r=>powerActive(r.state))?this._config.power_off_action:"start";
    }

    _syncPower() {
      const action=this._powerAction(),on=action!=="start";
      this._power.hidden=this._config.show_power===false;
      this._power.classList.toggle("on",on);
      this._power.setAttribute("aria-pressed",String(on));
      const title=on?(action==="stop"?"Stop all active vacuums":"Return all vacuums to dock"):"Start all vacuums";
      this._power.title=title;
      this._power.setAttribute("aria-label",title);
      this._power.disabled=this._bulkBusy||!this._robots.some(r=>this._can(r,action));
    }

    _togglePower() {return this._runBulk(this._powerAction());}

    _toggle(id) {
      const r=this._robots.find(x=>x.id===id);
      if (r) return this._call(quickAction(r),id);
    }

    async _call(action,id,data={}) {
      const robot=this._robots.find(r=>r.id===id);
      if (!this._can(robot,action)) return;
      this._busy.add(id);
      this._feedback="";
      this._render(true);
      try {
        await this._hass.callService("vacuum",action,data,{entity_id:id});
      } catch (error) {
        this._feedback=robot.name+": "+(error?.message || "Command failed");
      } finally {
        this._busy.delete(id);
        this._render(true);
      }
    }

    async _runBulk(action) {
      if (this._bulkBusy) return;
      const targets=this._robots.filter(r=>this._can(r,action));
      if (!targets.length) return;
      this._bulkBusy=true;
      for (const r of targets) this._busy.add(r.id);
      this._feedback="";
      this._render(true);
      try {
        const results=await Promise.allSettled(targets.map(async r=>
          this._hass.callService("vacuum",action,{}, {entity_id:r.id})));
        const failed=targets.filter((_,i)=>results[i].status==="rejected").map(r=>r.name);
        this._feedback=failed.length?"Command failed for: "+failed.join(", "):"Sent to "+targets.length+" robot"+(targets.length===1?"":"s")+".";
      } finally {
        for (const r of targets) this._busy.delete(r.id);
        this._bulkBusy=false;
        this._render(true);
      }
    }

    async _toggleAuto() {
      const id=this._config.automation;
      const a=this._hass?.states?.[id];
      if (!a || offline.has(a.state) || this._busy.has(id)) return;
      this._busy.add(id);this._feedback="";this._render(true);
      try {
        await this._hass.callService("automation",a.state==="on"?"turn_off":"turn_on",{}, {entity_id:id});
      } catch (error) {this._feedback=error?.message||"Automation command failed";}
      finally {this._busy.delete(id);this._render(true);}
    }
  }

  // Native custom-card editor: HA supplies hass and setConfig, and persists the
  // complete config from config-changed. No separate frontend resource needed.
  class ValetudoHACardEditor extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({mode:"open"});
      this._fields=new Map();
      this._nameFields=new Map();
      this._robotSignature="";
      this._automationSignature="";
    }

    setConfig(config) {
      this._config={...config};
      if (!this._root) this._build();
      this._sync();
    }

    set hass(value) {
      this._hass=value;
      if (this._root) this._sync();
    }

    _emit(next) {
      this._config=next;
      this._sync();
      this.dispatchEvent(new CustomEvent("config-changed",{
        detail:{config:{...next}},bubbles:true,composed:true,
      }));
    }

    _change(key,value) {
      const next={...this._config,[key]:value};
      if (key==="automation" && !value) delete next.automation;
      this._emit(next);
    }

    _changeName(id,value) {
      const names={...this._config.names};
      if (value) names[id]=value;
      else delete names[id];
      const next={...this._config};
      if (Object.keys(names).length) next.names=names;
      else delete next.names;
      this._emit(next);
    }

    _field(parent,key,labelText,type="text") {
      const row=el("label",type==="checkbox"?"check":"field");
      const caption=el("span","",labelText);
      const input=el(type==="select"?"select":"input");
      if (type!=="select") input.type=type;
      input.setAttribute("aria-label",labelText);
      if (type==="checkbox") {
        row.append(caption,input);
        input.addEventListener("change",()=>this._change(key,input.checked));
      } else {
        row.append(caption,input);
        input.addEventListener(type==="text"?"input":"change",()=>{
          this._change(key,key==="columns"?Number(input.value):input.value);
        });
      }
      parent.append(row);
      this._fields.set(key,{input,type});
      return input;
    }

    _build() {
      const style=el("style");
      style.textContent=`
        :host {display:block; color:var(--primary-text-color); font-family:var(--paper-font-body1_-_font-family,Roboto,sans-serif);}
        * {box-sizing:border-box;}
        .editor {display:grid; gap:18px; padding:2px 0 6px;}
        section {display:grid; gap:8px;}
        h3 {margin:0 0 2px; font-size:15px; font-weight:600;}
        .helper {margin:0; color:var(--secondary-text-color); font-size:12px; line-height:1.45; overflow-wrap:anywhere;}
        .fields {display:grid; gap:8px; grid-template-columns:repeat(2,minmax(0,1fr));}
        .field {display:grid; min-width:0; gap:5px; font-size:13px; color:var(--secondary-text-color);}
        input:not([type=checkbox]), select {width:100%; min-width:0; border:1px solid var(--divider-color,#8885);
          border-radius:8px; color:var(--primary-text-color); background:var(--card-background-color,#fff);
          min-height:42px; padding:9px 10px; font:inherit; font-size:14px;}
        input:focus-visible,select:focus-visible {outline:2px solid var(--primary-color,#03a9f4); outline-offset:1px;}
        .check {min-height:44px; display:flex; align-items:center; justify-content:space-between; gap:10px;
          border-radius:9px; background:var(--secondary-background-color,#8881); padding:7px 10px; font-size:13px; cursor:pointer;}
        input[type=checkbox] {width:19px; height:19px; flex:none; margin:0; accent-color:var(--primary-color,#03a9f4);}
        .names {display:grid; gap:10px;}
        .name-row {display:grid; gap:4px;}
        .name-row .field {color:var(--primary-text-color);}
        .entity {font-size:11px; color:var(--secondary-text-color); overflow-wrap:anywhere;}
        @media(max-width:420px) {.fields {grid-template-columns:1fr;}}
      `;
      this._root=el("div","editor");
      const layout=el("section");
      layout.append(el("h3","","Layout"));
      const layoutFields=el("div","fields");
      const title=this._field(layoutFields,"title","Card title");
      title.placeholder=DEFAULTS.title;
      const columns=this._field(layoutFields,"columns","Columns","select");
      for (let i=1;i<=4;i++) {
        const option=el("option","",String(i));option.value=String(i);columns.append(option);
      }
      layout.append(layoutFields);

      const display=el("section");
      display.append(el("h3","","Main card"));
      const switches=el("div","fields");
      for (const [key,labelText] of [
        ["show_title","Show title"],["show_summary","Fleet summary"],
        ["show_icon","Robot image"],["show_names","Robot names"],
        ["short_names","Short Roborock names"],["show_status","Status"],
        ["show_battery","Battery percentage"],["show_quick_actions","Start / Dock button"],
        ["show_power","Fleet power button"],
      ]) this._field(switches,key,labelText,"checkbox");
      display.append(switches);
      const power=this._field(display,"power_off_action","Power button: switch off","select");
      for(const [value,title] of [["return_to_base","Return to dock"],["stop","Stop in place"]]){
        const opt=el("option","",title);opt.value=value;power.append(opt);
      }

      const names=el("section");
      names.append(el("h3","","Robot display names"),
        el("p","helper","Optional names for this card and its popup. Leave blank for the original name. New robots appear automatically."));
      this._nameList=el("div","names");
      names.append(this._nameList);

      const popup=el("section");
      popup.append(el("h3","","Fleet popup"));
      this._field(popup,"show_maps","Live maps","checkbox");
      this._field(popup,"automation","Optional cleaning automation","select");
      this._root.append(layout,display,names,popup);
      this.shadowRoot.append(style,this._root);
    }

    _sync() {
      if (!this._config || !this._root) return;
      const cfg={...DEFAULTS,...this._config};
      // State updates arrive repeatedly; never rebuild active inputs for them.
      for (const [key,{input,type}] of this._fields) {
        if (type==="checkbox") input.checked=cfg[key]!==false;
        else if (key!=="automation") {
          const value=String(cfg[key]??"");
          if (input.value!==value) input.value=value;
        }
      }
      const robots=discover(this._hass);
      const robotSignature=JSON.stringify(robots.map(r=>[r.id,r.name]));
      if (robotSignature!==this._robotSignature) {
        this._robotSignature=robotSignature;
        this._nameFields.clear();
        this._nameList.replaceChildren();
        if (!robots.length) this._nameList.append(el("p","helper","No ValetudoHA robots found yet."));
        for (const robot of robots) {
          const row=el("div","name-row");
          const field=el("label","field");
          const text=el("span","",robot.name);
          const input=el("input");
          input.type="text";
          input.placeholder=cfg.short_names===false?robot.name:displayName(robot,{short_names:true},true);
          input.setAttribute("aria-label","Display name for "+robot.name);
          input.addEventListener("input",()=>this._changeName(robot.id,input.value));
          field.append(text,input);
          row.append(field,el("span","entity",robot.id));
          this._nameList.append(row);
          this._nameFields.set(robot.id,input);
        }
      }
      for (const robot of robots) {
        const input=this._nameFields.get(robot.id);
        const value=typeof cfg.names?.[robot.id]==="string"?cfg.names[robot.id]:"";
        if (input.value!==value) input.value=value;
        input.placeholder=displayName(robot,{short_names:cfg.short_names},true);
      }

      const automations=Object.entries(this._hass?.states||{})
        .filter(([id])=>id.startsWith("automation."))
        .map(([id,a])=>[id,a.attributes?.friendly_name||id])
        .sort((a,b)=>a[1].localeCompare(b[1]));
      if (cfg.automation && !automations.some(([id])=>id===cfg.automation))
        automations.push([cfg.automation,cfg.automation]);
      const auto=this._fields.get("automation").input;
      const autoSignature=JSON.stringify(automations);
      if (autoSignature!==this._automationSignature) {
        this._automationSignature=autoSignature;
        const none=el("option","","None");none.value="";
        auto.replaceChildren(none,...automations.map(([id,name])=>{
          const option=el("option","",name);option.value=id;return option;
        }));
      }
      const autoValue=cfg.automation||"";
      if (auto.value!==autoValue) auto.value=autoValue;
    }
  }

  customElements.define(EDITOR_TAG,ValetudoHACardEditor);
  customElements.define(TAG,ValetudoHACard);
  window.customCards=window.customCards||[];
  if (!window.customCards.some(card=>card.type===TAG)) window.customCards.push({
    type:TAG,name:"ValetudoHA Fleet",description:"All ValetudoHA vacuums, controls and live maps in one card.",preview:true,
  });
})();
