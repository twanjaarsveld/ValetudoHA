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
  };
  const labels = {
    cleaning: "Cleaning", returning: "Returning", docked: "Docked",
    charging: "Charging", idle: "Idle", paused: "Paused", error: "Error",
    unavailable: "Offline", unknown: "Unknown", manual_control: "Manual control",
    off: "Idle", on: "Active",
  };
  const cleanable = new Set(["idle", "docked", "charging", "paused", "off"]);
  const moving = new Set(["cleaning", "returning", "manual_control", "on"]);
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
          state, battery, mapUrl, fan, fanSpeed: a.fan_speed || "", voiceSupported: a.valetudoha_voice_supported === true, sshSupported: a.valetudoha_ssh_supported === true};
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
      .tiles { grid-template-columns:1fr; }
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
    dialog { border:1px solid var(--line); border-radius:20px; color:var(--primary-text-color); background:var(--surface);
      padding:0; width:min(940px,calc(100vw - 24px)); max-width:none; max-height:calc(100dvh - 26px);
      box-shadow:0 12px 64px rgba(0,0,0,.26); overflow:auto; overscroll-behavior:contain; }
    dialog::backdrop { background:rgba(0,0,0,.53); }
    .dialog-head { display:flex; align-items:center; justify-content:space-between; gap:10px; padding:17px 19px 13px;
      position:sticky; top:0; z-index:1; background:var(--surface); border-bottom:1px solid var(--line); }
    .dialog-head .close { width:42px; height:42px; padding:8px; border-radius:50%; }
    .dialog-head .close span { display:none; }
    .dialog-body { padding:16px 19px 19px; }
    .dialog-body > .bulk { margin:0 0 15px; }
    .details { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:13px; }
    .robot-detail { border:1px solid var(--line); border-radius:16px; padding:12px; min-width:0; }
    .detail-head { display:flex; align-items:center; gap:9px; justify-content:space-between; }
    .detail-info { flex:1; min-width:0; }
    .detail-info .status { font-size:12px; color:var(--muted); margin-top:3px; }
    .detail-head .battery { font-size:13px; }
    .map { margin:12px 0; height:clamp(140px,27vh,280px); border-radius:11px;
      display:grid; place-items:center; overflow:hidden; background:transparent; }
    .map img { width:100%; height:100%; object-fit:contain; min-height:0; display:block; }
    .map .meta { text-align:center; padding:10px; }
    .detail-actions { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:5px; margin-top:8px; }
    .detail-actions button { min-width:0; font-size:12px; padding:6px 3px; background:var(--secondary-background-color,rgba(127,127,127,.12)); }
    .detail-actions ha-icon { --mdc-icon-size:17px; }
    .voice-open { margin-top:8px; width:100%; font-size:12px; color:var(--accent); }
    .fanline { margin-top:8px; display:flex; align-items:center; justify-content:space-between; gap:8px; font-size:12px; color:var(--muted); }
    select { color:var(--primary-text-color); background:var(--surface); border:1px solid var(--line); border-radius:8px; padding:5px 8px; max-width:65%; }
    @media (max-width:570px) {
      ha-card { padding:12px; } .tile { padding:7px 6px; }
      dialog { width:calc(100vw - 14px); max-height:calc(100dvh - 14px); border-radius:15px; }
      .dialog-head { padding:12px; } .dialog-body { padding:12px; } .details { gap:9px; }
      .robot-detail { padding:9px; } .detail-head { gap:5px; } .detail-head .robot { width:28px; height:28px; }
      .detail-head h3 { font-size:13px; }
      .detail-actions { grid-template-columns:1fr 1fr; } .detail-actions button:first-child { grid-column:1/-1; }
      .map { height:clamp(120px,22vh,210px); } .fanline { display:none; }
    }
    @media (max-width:350px) { .details { grid-template-columns:1fr; } }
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
      header.append(heading,this._open);
      this._grid = el("div","tiles");
      this._empty = el("p","empty","No ValetudoHA robots found.");
      this._compactFeedback = el("p","feedback");
      this._compactFeedback.setAttribute("role","status");
      this._card.append(header,this._grid,this._empty,this._compactFeedback);

      this._dialog = el("dialog");
      this._dialog.setAttribute("aria-label","All ValetudoHA vacuums");
      const dialogHeader = el("div","dialog-head");
      const dialogHeading = el("div");
      this._dialogTitle = el("h2","", "Vacuums");
      this._dialogSummary = el("p","summary");
      dialogHeading.append(this._dialogTitle,this._dialogSummary);
      const close = button("Close","mdi:close","close",() => this._dialog.close());
      close.setAttribute("aria-label","Close fleet");
      dialogHeader.append(dialogHeading,close);
      const body = el("div","dialog-body");
      this._detailBulk = this._makeBulk();
      this._detailGrid = el("div","details");
      this._dialogEmpty = el("p","empty","No ValetudoHA robots found.");
      this._detailFeedback = el("p","feedback");
      this._detailFeedback.setAttribute("role","status");
      body.append(this._detailBulk.node,this._detailGrid,this._dialogEmpty,this._detailFeedback);
      this._dialog.append(dialogHeader,body);
      this._dialog.addEventListener("click", event => {
        if (event.target !== this._dialog) return;
        const r = this._dialog.getBoundingClientRect();
        if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom)
          this._dialog.close();
      });
      this._dialog.addEventListener("close", () => {
        this._details.clear();
        this._detailGrid.replaceChildren();
        this._lastSignature = "";
        this._open.focus();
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

    _showDialog() {
      if (!this._dialog.open) {
        this._dialog.showModal();
        this._render(true);
      }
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
      main.addEventListener("click",()=>this._showDialog());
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
      map.append(img,mapMessage);
      const actions=el("div","detail-actions");
      const play=button("Start","mdi:play","",()=> {
        const r=this._robots.find(x=>x.id===id);
        if (r) this._call(r.state==="cleaning"?"pause":"start",id);
      });
      const stop=button("Stop","mdi:stop","",()=>this._call("stop",id));
      const dock=button("Dock","mdi:home","",()=>this._call("return_to_base",id));
      actions.append(play,stop,dock);
      const fanline=el("label","fanline","Suction");
      const fan=el("select");
      fan.addEventListener("change",()=>this._call("set_fan_speed",id,{fan_speed:fan.value}));
      fanline.append(fan);
      const voice=button("Voice & sounds","mdi:account-voice","voice-open",async()=>{
        const r=this._robots.find(x=>x.id===id);
        if(!r)return;
        try {
          const {openVoiceManager}=await import("/valetudoha/voice-manager.js?v=0.1.7");
          await openVoiceManager(this.shadowRoot,()=>this._hass,r);
        } catch(e) { this._feedback=e.message||"Could not open voice manager";this._render(true); }
      });
      node.append(head,map,actions,fanline,voice);
      return {node,name,status,battery,map,img,mapMessage,play,stop,dock,fanline,fan,voice,lastMap:null};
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
        t.node.classList.toggle("error",r.state==="error");
        const fullName=displayName(r,this._config);
        t.name.textContent=displayName(r,this._config,true);
        t.main.title=fullName;
        t.main.setAttribute("aria-label","Open fleet: "+fullName);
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
      const present=new Set(this._robots.map(r=>r.id));
      for (const [id,d] of this._details) if (!present.has(id)) {d.node.remove();this._details.delete(id);}
      for (let i=0;i<this._robots.length;i++) {
        const r=this._robots[i];
        let d=this._details.get(r.id);
        if (!d) {d=this._makeDetail(r.id);this._details.set(r.id,d);}
        if (this._detailGrid.children[i]!==d.node) this._detailGrid.insertBefore(d.node,this._detailGrid.children[i]||null);
        d.node.classList.toggle("active",moving.has(r.state));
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
        d.play.setAttribute("aria-label",(pause?"Pause ":"Start ")+name);
        d.stop.setAttribute("aria-label","Stop "+name);
        d.dock.setAttribute("aria-label","Return "+name+" to dock");
        d.map.hidden=this._config.show_maps===false;
        const url=this._config.show_maps===false?null:r.mapUrl;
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
        d.voice.hidden=!(r.voiceSupported||r.sshSupported)||this._hass?.user?.is_admin!==true;
        d.voice.disabled=offline.has(r.state);
      }
    }

    _render(force=false) {
      if (!this._config || !this._card) return;
      this._robots=discover(this._hass);
      const autoState=this._hass?.states?.[this._config.automation]?.state;
      const signature=JSON.stringify([this._robots,autoState,this._dialog.open,this._config.title,
        this._config.columns,this._config.show_maps,this._feedback,[...this._busy],this._bulkBusy]);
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
      this._dialogTitle.textContent=this._title.textContent;
      this._title.hidden=this._config.show_title===false;
      this._summary.textContent=parts.join(" · ") || "No robots";
      this._summary.hidden=this._config.show_summary===false;
      this._dialogSummary.textContent=summary;
      this._empty.hidden=robots.length>0;
      this._dialogEmpty.hidden=robots.length>0;
      this._grid.style.setProperty("--columns",String(this._config.columns));
      this._grid.style.setProperty("--small-columns",String(Math.min(this._config.columns,2)));
      this._syncTiles();
      this._syncDetails();
      this._syncBulk(this._detailBulk);
      this._compactFeedback.textContent=this._feedback;
      this._detailFeedback.textContent=this._feedback;
    }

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
      ]) this._field(switches,key,labelText,"checkbox");
      display.append(switches);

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
