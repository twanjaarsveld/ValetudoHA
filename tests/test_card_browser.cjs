/* Real Chromium smoke test using simulated HA state and service calls. */
const test=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const { chromium }=require("playwright");

test("fleet card renders and operates in desktop and phone layouts", async () => {
  const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:["--no-sandbox","--disable-dev-shm-usage"]}:{})});
  try {
    const page=await browser.newPage({viewport:{width:1000,height:840}});
    const errors=[];
    page.on("pageerror",error=>errors.push(error.message));
    await page.route("https://ha.test/**",async route=>{
      const url=new URL(route.request().url());
      if(url.pathname==="/valetudoha/voice-manager.js") {
        await route.fulfill({path:path.join(__dirname,"../custom_components/valetudo_local/frontend/voice-manager.js"),contentType:"text/javascript"});
      } else if(url.pathname.startsWith("/api/valetudoha/voice/")) {
        const action=url.pathname.split('/').pop();
        const request=route.request();
        const result={ssh_status:{configured:false},ssh_probe:{public_key:"test-host",fingerprint:"SHA256:test"},ssh_save:{configured:true,fingerprint:"SHA256:test"},sounds:{sounds:["start.wav","charging.wav"]},play:{message:"Audio playback finished"}}[action];
        if(action==="play") {
          const audio=request.postDataBuffer();
          assert.equal(audio.subarray(0,4).toString(),"RIFF");
          assert.equal(audio.readUInt32LE(24),16000);
        }
        if(action==="ssh_save") {
          assert.equal(url.searchParams.get("entity_id"),"vacuum.s5_1");
          assert.equal(request.postDataJSON().private_key,"test-key\n");
          assert.equal(request.postDataJSON().host_key,"test-host");
        }
        await route.fulfill({contentType:"application/json",body:JSON.stringify(result||{message:"OK"})});
      } else if(url.pathname==="/valetudoha/robot.png") {
        await route.fulfill({path:path.join(__dirname,"../custom_components/valetudo_local/brand/dark_icon.png"),contentType:"image/png"});
      } else if(url.pathname.startsWith("/api/image_proxy/")) {
        // A tiny valid image to exercise loading and refreshing without HA.
        await route.fulfill({contentType:"image/svg+xml",body:'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="70"><rect width="100" height="70" fill="#627e8e"/><circle cx="35" cy="35" r="10" fill="white"/></svg>'});
      } else {
        await route.fulfill({contentType:"text/html",body:`<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1"><style>body{margin:8px;font:14px Arial;--primary-text-color:#eee;--secondary-text-color:#bbb;--primary-color:#ef9c23;--card-background-color:#222;--secondary-background-color:#353535;background:#171717;color:#eee}ha-card{display:block;border:1px solid #444;border-radius:16px;background:#222}ha-icon{display:inline-flex;width:18px;height:18px;align-items:center;font-size:12px}ha-icon:before{content:"●"}</style><main style="max-width:480px;margin:auto"></main>`});
      }
    });
    await page.goto("https://ha.test/");
    await page.addScriptTag({path:path.join(__dirname,"../custom_components/valetudo_local/frontend/valetudoha-card.js")});
    await page.evaluate(()=>{
      window.calls=[];
      window.hass={states:{},entities:{},user:{is_admin:true},fetchWithAuth:(url,opts)=>fetch(url,opts),callService:async(...args)=>window.calls.push(args)};
      for(let i=1;i<=4;i++) {
        const name="Roborock S5 "+i;
        const id="vacuum.s5_"+i;
        const image="image.s5_"+i+"_map";
        const state=i===2?"cleaning":i===4?"unavailable":"docked";
        window.hass.states[id]={state,attributes:{friendly_name:name,status:state,valetudoha:true,valetudoha_battery:100-i*3,valetudoha_map:image,valetudoha_locate_supported:true,fan_speed_list:["low","medium","high"],fan_speed:"medium"}};
        if(i===1)Object.assign(window.hass.states[id].attributes,{valetudoha_voice_supported:true,valetudoha_ssh_supported:true,valetudoha_voice_status:{language:"va",status:"idle"}});
        window.hass.states[image]={state:"2027-01-01T10:00:00+00:00",attributes:{access_token:"test"}};
      }
      window.hass.states["tts.example"]={state:"ready",attributes:{friendly_name:"Example TTS"}};
      window.hass.states["vacuum.legacy_mqtt"]={state:"docked",attributes:{friendly_name:"Legacy MQTT"}};
      window.hass.states["automation.automatic_vacuum_2"]={state:"on"};
      const card=document.createElement("valetudoha-card");
      card.setConfig({type:"custom:valetudoha-card",automation:"automation.automatic_vacuum_2"});
      document.querySelector("main").append(card);
      card.hass=window.hass;
      window.fleetCard=card;
    });
    const card=page.locator("valetudoha-card");
    assert.equal(await card.locator(".tile").count(),4);
    assert.equal(await card.locator("ha-card .bulk").count(),0);
    assert.equal(await card.locator(".tile .quick").count(),4);
    assert.equal(await card.locator(".tile.cleaning").count(),1);
    assert.equal(await card.locator(".tile.cleaning .robot-image").evaluate(el=>getComputedStyle(el).animationName),"vacuum-clean");
    await page.emulateMedia({reducedMotion:"reduce"});
    assert.equal(await card.locator(".tile.cleaning .robot-image").evaluate(el=>getComputedStyle(el).animationName),"none");
    await page.emulateMedia({reducedMotion:"no-preference"});
    await page.waitForFunction(()=>[...window.fleetCard.shadowRoot.querySelectorAll(".tile .robot-image")]
      .every(img=>img.complete && img.naturalWidth===256));
    await card.getByRole("button",{name:"Start Roborock S5 1",exact:true}).click();
    await card.getByRole("button",{name:"Dock Roborock S5 2",exact:true}).click();
    let quickCalls=await page.evaluate(()=>window.calls);
    assert.deepEqual(quickCalls.map(x=>[x[1],x[3].entity_id]),[
      ["start","vacuum.s5_1"],["return_to_base","vacuum.s5_2"]]);
    await page.evaluate(()=>{window.calls.length=0;});
    // Mixed states cause an OFF action only, never restart an idle robot.
    const power=card.locator(".power");
    assert.equal(await power.getAttribute("aria-pressed"),"true");
    await power.click();
    assert.deepEqual((await page.evaluate(()=>window.calls)).map(x=>[x[1],x[3].entity_id]),[["return_to_base","vacuum.s5_2"]]);
    await page.evaluate(()=>{
      window.calls.length=0;
      const r=window.hass.states["vacuum.s5_2"];r.state=r.attributes.status="docked";window.fleetCard.hass=window.hass;
    });
    assert.equal(await power.getAttribute("aria-pressed"),"false");
    await power.click();
    assert.deepEqual((await page.evaluate(()=>window.calls)).map(x=>[x[1],x[3].entity_id]),[["start","vacuum.s5_1"],["start","vacuum.s5_2"],["start","vacuum.s5_3"]]);
    await page.evaluate(()=>{
      window.calls.length=0;
      const r=window.hass.states["vacuum.s5_2"];r.state=r.attributes.status="cleaning";window.fleetCard.hass=window.hass;
    });
    await card.getByRole("button",{name:"Open Roborock S5 1",exact:true}).click();
    assert.equal(await card.locator(".robot-detail").count(),1);
    assert.equal(await card.locator(".robot-detail h3").textContent(),"Roborock S5 1");
    assert.equal(await card.locator(".dialog-body .bulk").isVisible(),false);
    await card.getByRole("button",{name:"Expand map for Roborock S5 1"}).click();
    assert.equal(await card.locator(".detail-actions").isVisible(),false);
    const mapSize=await card.locator(".robot-detail .map").boundingBox();
    assert.ok(mapSize.height>700,JSON.stringify(mapSize));
    await card.getByRole("button",{name:"Exit full-screen map for Roborock S5 1"}).click();
    assert.equal(await card.locator(".detail-actions").isVisible(),true);
    await card.getByRole("button",{name:"Back to all vacuums"}).click();
    assert.equal(await card.locator(".robot-detail").count(),4);
    await card.locator(".robot-detail .map img").first().waitFor({state:"visible"});
    const img=card.locator(".robot-detail .map img").first();
    const previous=await img.getAttribute("src");
    await page.evaluate(()=>{
      window.hass.states["image.s5_1_map"].state="2027-01-01T10:00:03+00:00";
      window.fleetCard.hass=window.hass;
    });
    assert.notEqual(await img.getAttribute("src"),previous);
    await card.locator("dialog").getByRole("button",{name:"Pause Roborock S5 2",exact:true}).click();
    let calls=await page.evaluate(()=>window.calls);
    assert.deepEqual(calls[0],["vacuum","pause",{}, {entity_id:"vacuum.s5_2"}]);
    await card.locator("dialog").getByRole("button",{name:"Start all",exact:true}).click();
    calls=await page.evaluate(()=>window.calls);
    assert.deepEqual(calls.slice(1).map(x=>x[3].entity_id).sort(),["vacuum.s5_1","vacuum.s5_3"]);
    await card.getByRole("button",{name:"Locate Roborock S5 1",exact:true}).click();
    assert.deepEqual((await page.evaluate(()=>window.calls)).at(-1),["vacuum","locate",{}, {entity_id:"vacuum.s5_1"}]);
    assert.equal(await card.getByRole("button",{name:"Locate Roborock S5 4",exact:true}).isDisabled(),true);
    for(const viewport of [{width:1280,height:720},{width:1024,height:600},{width:800,height:480}]){
      await page.setViewportSize(viewport);
      await page.waitForTimeout(100);
      const geometry=await card.locator(".fleet-dialog").evaluate(node=>{
        const bounds=node.getBoundingClientRect();
        const robots=[...node.querySelectorAll(".robot-detail:not([hidden])")].map(r=>({card:r.getBoundingClientRect().toJSON(),map:r.querySelector(".map").getBoundingClientRect().toJSON(),buttons:r.querySelector(".detail-actions").getBoundingClientRect().toJSON(),options:r.querySelector(".detail-options").getBoundingClientRect().toJSON()}));
        return {width:bounds.width,height:bounds.height,scroll:node.scrollHeight,client:node.clientHeight,robots};
      });
      assert.equal(geometry.robots.length,4,JSON.stringify(geometry));
      assert.ok(Math.abs(geometry.width-viewport.width)<2 && Math.abs(geometry.height-viewport.height)<2,JSON.stringify(geometry));
      assert.ok(geometry.scroll<=geometry.client+2,JSON.stringify(geometry));
      for(const r of geometry.robots){
        assert.ok(r.card.bottom<=viewport.height && r.card.right<=viewport.width,JSON.stringify(r));
        assert.ok(r.map.height>=30 && r.buttons.bottom<=r.card.bottom && r.options.bottom<=r.card.bottom,JSON.stringify(r));
      }
    }
    await page.setViewportSize({width:1024,height:600});
    await page.evaluate(()=>{window.hass.user={is_admin:false};window.fleetCard.hass=window.hass;});
    const voiceButton=card.getByRole("button",{name:"Voice & sounds",exact:true});
    assert.equal(await voiceButton.isVisible(),true);
    await voiceButton.click();
    assert.match(await card.locator(".dialog-body .feedback").textContent(),/administrator account/);
    assert.equal(await card.locator(".voice-manager").count(),0);
    await page.evaluate(()=>{window.hass.user={is_admin:true};window.fleetCard.hass=window.hass;});
    await voiceButton.click();
    const voice=card.locator(".voice-manager");
    assert.equal(await voice.getByRole("tab",{name:"Sounds",exact:true}).getAttribute("aria-selected"),"true");
    assert.equal(await voice.getByText("Voice Pack Manager by Johannes Deml").count(),0);
    const voiceGeometry=await voice.evaluate(node=>({height:node.clientHeight,scroll:node.scrollHeight,pane:node.querySelector(".voice-sounds").clientHeight,content:node.querySelector(".voice-sounds").scrollHeight}));
    assert.ok(voiceGeometry.scroll<=voiceGeometry.height+2 && voiceGeometry.content<=voiceGeometry.pane+2,JSON.stringify(voiceGeometry));
    await voice.getByRole("tab",{name:"SSH key settings",exact:true}).click();
    await voice.getByLabel("Private SSH key file").setInputFiles({name:"robot.id_rsa",mimeType:"text/plain",buffer:Buffer.from("test-key\n")});
    await voice.getByRole("button",{name:"Read robot host fingerprint",exact:true}).click();
    await voice.getByText("SHA256:test",{exact:true}).waitFor();
    await voice.getByLabel("I verified this host fingerprint").check();
    await voice.getByRole("button",{name:"Test & save key",exact:true}).click();
    await voice.getByText("SSH connected · SHA256:test",{exact:true}).waitFor();
    await voice.getByRole("tab",{name:"Sounds",exact:true}).click();
    await voice.getByRole("button",{name:"Load sounds from robot",exact:true}).click();
    await voice.getByRole("combobox",{name:"Robot sound",exact:true}).selectOption("start.wav");
    await voice.getByRole("tab",{name:"Upload",exact:true}).click();
    // A one-second silent WAV exercises browser conversion and authenticated delivery.
    const wav=Buffer.alloc(44+16000*2);
    wav.write("RIFF",0);wav.writeUInt32LE(wav.length-8,4);wav.write("WAVEfmt ",8);wav.writeUInt32LE(16,16);
    wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);wav.writeUInt32LE(16000,24);wav.writeUInt32LE(32000,28);wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);wav.write("data",36);wav.writeUInt32LE(wav.length-44,40);
    await voice.getByLabel("Upload audio").setInputFiles({name:"test.wav",mimeType:"audio/wav",buffer:wav});
    await voice.getByRole("button",{name:"Speak on robot",exact:true}).click();
    await voice.getByText("Audio playback finished",{exact:true}).waitFor();
    await voice.getByRole("button",{name:"Close",exact:true}).click();
    await voice.waitFor({state:"detached"});
    await page.setViewportSize({width:390,height:844});
    await page.waitForTimeout(100);
    const layout=await card.locator("dialog").evaluate(node=>({scroll:node.scrollWidth,client:node.clientWidth,vertical:node.scrollHeight,height:node.clientHeight,visible:node.open}));
    assert.equal(layout.visible,true);
    assert.ok(layout.scroll<=layout.client+2,JSON.stringify(layout));
    assert.ok(layout.vertical<=layout.height+2,JSON.stringify(layout));
    assert.equal(await card.locator(".robot-detail:visible").count(),2);
    await card.getByRole("button",{name:"Next",exact:true}).click();
    assert.equal(await card.locator(".robot-detail:visible h3").first().textContent(),"Roborock S5 3");
    await card.getByRole("button",{name:"Close fleet"}).click();
    assert.equal(await card.locator("dialog").evaluate(node=>node.open),false);
    const compact=await card.locator("ha-card").evaluate(node=>({scroll:node.scrollWidth,client:node.clientWidth}));
    assert.ok(compact.scroll<=compact.client+2,JSON.stringify(compact));
    await page.evaluate(()=>{
      const editor=window.fleetCard.constructor.getConfigElement();
      editor.setConfig({type:"custom:valetudoha-card",automation:"automation.automatic_vacuum_2"});
      editor.hass=window.hass;
      editor.addEventListener("config-changed",event=>window.fleetCard.setConfig(event.detail.config));
      document.querySelector("main").append(editor);
    });
    const editor=page.locator("valetudoha-card-editor");
    await editor.getByRole("textbox",{name:"Card title",exact:true}).fill("My robots");
    assert.equal(await card.locator("ha-card h2").textContent(),"My robots");
    await editor.getByRole("textbox",{name:"Display name for Roborock S5 1",exact:true}).fill("Kitchen");
    assert.equal(await card.locator(".tile .name").first().textContent(),"Kitchen");
    await editor.getByRole("checkbox",{name:"Battery percentage",exact:true}).uncheck();
    assert.equal(await card.locator(".tile .status").first().textContent(),"Docked");
    await editor.getByRole("checkbox",{name:"Start / Dock button",exact:true}).uncheck();
    assert.equal(await card.locator(".tile .quick").first().isVisible(),false);
    await editor.getByRole("checkbox",{name:"Fleet summary",exact:true}).uncheck();
    assert.equal(await card.locator("ha-card .summary").isVisible(),false);
    await editor.getByRole("checkbox",{name:"Fleet power button",exact:true}).uncheck();
    assert.equal(await power.isVisible(),false);
    await editor.getByRole("checkbox",{name:"Fleet power button",exact:true}).check();
    await editor.getByRole("combobox",{name:"Power button: switch off",exact:true}).selectOption("stop");
    await page.evaluate(()=>{window.calls.length=0;});
    await power.click();
    assert.deepEqual((await page.evaluate(()=>window.calls)).map(x=>[x[1],x[3].entity_id]),[["stop","vacuum.s5_2"]]);
    await editor.getByRole("combobox",{name:"Columns",exact:true}).selectOption("1");
    assert.equal(await card.locator(".tiles").evaluate(el=>el.style.getPropertyValue("--columns")),"1");
    assert.deepEqual(errors,[]);
  } finally { await browser.close(); }
});
