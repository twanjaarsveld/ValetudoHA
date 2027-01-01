/* Dependency-free DOM contract tests for the actual bundled card. */
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
  constructor(tag="host") {
    this.tagName=tag;
    this.children=[];
    this.attributes={};
    this.events={};
    this.dataset={};
    this.style={setProperty:()=>{}};
    this.classList={toggle:()=>{}};
    this.hidden=false;
    this.disabled=false;
    this.open=false;
    this.textContent="";
  }
  append(...children) { for(const child of children){child.remove();child.parent=this;this.children.push(child);} }
  insertBefore(child,before) {
    if(child===before)return;
    child.remove();const i=before?this.children.indexOf(before):this.children.length;
    this.children.splice(i<0?this.children.length:i,0,child);child.parent=this;
  }
  replaceChildren(...children) { for(const c of [...this.children])c.remove();this.append(...children); }
  remove() { if(this.parent){const i=this.parent.children.indexOf(this);if(i!==-1)this.parent.children.splice(i,1);this.parent=null;} }
  setAttribute(k,v) {this.attributes[k]=String(v);}
  removeAttribute(k) {delete this.attributes[k];if(k==="src")delete this.src;}
  addEventListener(k,fn) {this.events[k]=fn;}
  dispatchEvent(event) {this.events[event.type]?.(event);return true;}
  querySelector(q) {
    for(const c of this.children){if(c.tagName===q)return c;const n=c.querySelector(q);if(n)return n;}return null;
  }
  attachShadow(){this.shadowRoot=new Element("shadow");}
  showModal(){this.open=true;}
  close(){this.open=false;this.events.close?.();}
  focus(){}
}
const registry=new Map();
const window={customCards:[]};
const code=fs.readFileSync(path.join(__dirname,"../custom_components/valetudo_local/frontend/valetudoha-card.js"),"utf8");
vm.runInNewContext(code,{HTMLElement:Element,document:{createElement:tag=>registry.has(tag)?new (registry.get(tag))():new Element(tag)},window,
  CustomEvent:class {constructor(type,options){this.type=type;Object.assign(this,options);}},
  customElements:{get:name=>registry.get(name),define:(name,cls)=>registry.set(name,cls)}});
const Card=registry.get("valetudoha-card");
const robot=(name,state="docked",extra={})=>({state,attributes:{friendly_name:name,status:state,valetudoha:true,valetudoha_battery:87,...extra}});
const map=(state="2027-01-01T12:00:00+00:00")=>({state,attributes:{access_token:"test-token"}});
function fixture() {
  const calls=[];
  const hass={
    states:{
      "vacuum.robot_1":robot("Roborock S5 1","docked",{valetudoha_map:"image.renamed_map"}),
      "vacuum.robot_2":robot("Roborock S5 2","cleaning",{fan_speed:"medium",fan_speed_list:["low","medium"]}),
      "vacuum.robot_3":robot("Roborock S5 3","paused"),
      "vacuum.robot_4":{state:"unavailable",attributes:{friendly_name:"Roborock S5 4"}},
      "vacuum.old_mqtt":{state:"docked",attributes:{friendly_name:"Legacy MQTT"}},
      "vacuum.other":{state:"idle",attributes:{friendly_name:"Other vacuum"}},
      "image.renamed_map":map(),
      "image.robot_2_map":map(),
      "automation.automatic_vacuum_2":{state:"on"},
    },
    entities:{
      "vacuum.robot_4":{platform:"valetudo_local",device_id:"4"},
      "vacuum.robot_2":{platform:"valetudo_local",device_id:"2"},
      "image.robot_2_map":{platform:"valetudo_local",device_id:"2"},
      "vacuum.old_mqtt":{platform:"mqtt",device_id:"9"},
    },
    callService:async(...args)=>{calls.push(args);},
  };
  const card=new Card();
  card.setConfig({type:"custom:valetudoha-card",automation:"automation.automatic_vacuum_2"});
  card.hass=hass;
  return {card,hass,calls};
}
test("registers card and discovers only ValetudoHA entities, including offline ones",()=>{
  const {card,hass}=fixture();
  assert.equal(window.customCards[0].type,"valetudoha-card");
  assert.equal(card._robots.length,4);
  assert.equal(card._grid.children.length,4);
  assert.equal(card._tiles.get("vacuum.robot_4").toggle.disabled,true);
  hass.states["vacuum.renamed_new"]=robot("Roborock S5 5");
  card.hass=hass;
  assert.equal(card._grid.children.length,5);
  delete hass.states["vacuum.robot_3"];card.hass=hass;
  assert.equal(card._grid.children.length,4);
});
test("popup shows all robots, matches renamed maps and updates the existing image",()=>{
  const {card,hass}=fixture();
  card._showDialog();
  assert.equal(card._dialog.open,true);
  assert.equal(card._detailGrid.children.length,4);
  const detail=card._details.get("vacuum.robot_1");
  const img=detail.img;
  assert.match(img.src,/image\.renamed_map/);
  const first=img.src;
  assert.match(card._details.get("vacuum.robot_2").img.src,/image\.robot_2_map/);
  hass.states["image.renamed_map"]=map("2027-01-01T12:00:03+00:00");
  card.hass=hass;
  assert.equal(card._details.get("vacuum.robot_1").img,img);
  assert.notEqual(img.src,first);
  card._dialog.close();
  assert.equal(card._detailGrid.children.length,0);
});
test("individual controls invoke only the selected robot and skip offline devices",async()=>{
  const {card,calls}=fixture();
  await card._call("start","vacuum.robot_1");
  await card._call("stop","vacuum.robot_2");
  await card._call("return_to_base","vacuum.robot_3");
  await card._call("start","vacuum.robot_4");
  await card._call("start","vacuum.old_mqtt");
  assert.deepEqual(calls.map(x=>[x[0],x[1],x[3].entity_id]),[
    ["vacuum","start","vacuum.robot_1"],["vacuum","stop","vacuum.robot_2"],
    ["vacuum","return_to_base","vacuum.robot_3"]]);
});
test("bulk start and return skip irrelevant states and old MQTT devices",async()=>{
  const {card,calls}=fixture();
  await card._runBulk("start");
  assert.deepEqual(calls.map(x=>x[3].entity_id),["vacuum.robot_1","vacuum.robot_3"]);
  calls.length=0;
  await card._runBulk("return_to_base");
  assert.deepEqual(calls.map(x=>x[3].entity_id),["vacuum.robot_2","vacuum.robot_3"]);
});
test("optional automation switch and partial failure handling",async()=>{
  const {card,hass,calls}=fixture();
  await card._toggleAuto();
  assert.equal(calls[0][0],"automation");
  assert.equal(calls[0][1],"turn_off");
  assert.equal(calls[0][3].entity_id,"automation.automatic_vacuum_2");
  hass.callService=async(...args)=>{if(args[3].entity_id==="vacuum.robot_3")throw new Error("failed");};
  await card._runBulk("start");
  assert.match(card._feedback,/Roborock S5 3/);
  assert.equal(card._busy.size,0);
  assert.equal(card._bulkBusy,false);
});

test("compact tiles use the branded image and show only one state-aware action",async()=>{
  const {card,hass,calls}=fixture();
  const first=card._tiles.get("vacuum.robot_1");
  const second=card._tiles.get("vacuum.robot_2");
  const paused=card._tiles.get("vacuum.robot_3");
  assert.equal(first.node.children.length,2);
  assert.equal(first.robot.querySelector("img").src,"/valetudoha/robot.png");
  assert.equal(first.name.textContent,"S5 1");
  assert.equal(first.toggle.querySelector("span").textContent,"Start");
  assert.equal(second.toggle.querySelector("span").textContent,"Dock");
  assert.equal(paused.toggle.querySelector("span").textContent,"Dock");
  assert.equal(card._compactBulk,undefined);
  await first.toggle.events.click();
  await second.toggle.events.click();
  await paused.toggle.events.click();
  assert.deepEqual(calls.map(x=>[x[1],x[3].entity_id]),[
    ["start","vacuum.robot_1"],["return_to_base","vacuum.robot_2"],["return_to_base","vacuum.robot_3"]]);
  hass.states["vacuum.robot_2"]=robot("Roborock S5 2","returning");
  card.hass=hass;
  assert.equal(second.toggle.querySelector("span").textContent,"Dock");
  assert.equal(second.toggle.disabled,true);
  hass.states["vacuum.robot_2"]=robot("Roborock S5 2","docked");
  card.hass=hass;
  assert.equal(second.toggle.querySelector("span").textContent,"Start");
  assert.equal(second.toggle.disabled,false);
  card._showDialog();
  assert.ok(card._detailBulk.node);
  assert.equal(card._details.get("vacuum.robot_1").node.querySelector("img").src,"/valetudoha/robot.png");
});
test("visual editor emits whole config, changes robot names and display settings without losing discovery",()=>{
  const {card,hass}=fixture();
  const editor=Card.getConfigElement();
  assert.equal(editor.constructor,registry.get("valetudoha-card-editor"));
  const events=[];
  editor.addEventListener("config-changed",e=>{events.push(e);card.setConfig(e.detail.config);});
  editor.setConfig({type:"custom:valetudoha-card",automation:"automation.automatic_vacuum_2",custom_option:"keep"});
  editor.hass=hass;
  assert.equal(editor._nameFields.size,4);
  const title=editor._fields.get("title").input;
  title.value="My robots";title.events.input();
  assert.equal(card._title.textContent,"My robots");
  const alias=editor._nameFields.get("vacuum.robot_1");
  alias.value="Kitchen";alias.events.input();
  assert.equal(card._tiles.get("vacuum.robot_1").name.textContent,"Kitchen");
  const battery=editor._fields.get("show_battery").input;
  battery.checked=false;battery.events.change();
  assert.equal(card._tiles.get("vacuum.robot_1").status.textContent,"Docked");
  const status=editor._fields.get("show_status").input;
  status.checked=false;status.events.change();
  assert.equal(card._tiles.get("vacuum.robot_1").status.hidden,true);
  const quick=editor._fields.get("show_quick_actions").input;
  quick.checked=false;quick.events.change();
  assert.equal(card._tiles.get("vacuum.robot_1").toggle.hidden,true);
  const summary=editor._fields.get("show_summary").input;
  summary.checked=false;summary.events.change();
  assert.equal(card._summary.hidden,true);
  const columns=editor._fields.get("columns").input;
  columns.value="3";columns.events.change();
  assert.equal(card._config.columns,3);
  assert.equal(events.at(-1).detail.config.custom_option,"keep");
  assert.equal(events.at(-1).detail.config.automation,"automation.automatic_vacuum_2");
  assert.equal(events.at(-1).bubbles,true);
  assert.equal(events.at(-1).composed,true);
  card._showDialog();
  assert.equal(card._details.get("vacuum.robot_1").name.textContent,"Kitchen");
  assert.equal(card._details.get("vacuum.robot_2").name.textContent,"Roborock S5 2");
  hass.states["vacuum.robot_2"]=robot("Roborock S5 2","idle");
  editor.hass=hass;
  assert.equal(editor._nameFields.get("vacuum.robot_1"),alias);
  hass.states["vacuum.new"]=robot("New robot");
  editor.hass=hass;card.hass=hass;
  assert.equal(editor._nameFields.size,5);
  assert.equal(card._tiles.size,5);
  const updatedAlias=editor._nameFields.get("vacuum.robot_1");
  updatedAlias.value="";updatedAlias.events.input();
  assert.equal(card._tiles.get("vacuum.robot_1").name.textContent,"S5 1");
  assert.equal(events.at(-1).detail.config.names,undefined);
});
