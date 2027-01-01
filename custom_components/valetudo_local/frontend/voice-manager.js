/* ValetudoHA voice tools. Catalog/install workflow inspired by Johannes Deml.
 * Voice recordings stay in the browser until explicitly sent to the robot. */
const MAX_AUDIO = 24 * 1024 * 1024;
const MAX_PACK = 40 * 1024 * 1024;
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const btn = (text, fn) => {
  const b = el("button", text); b.type = "button"; b.addEventListener("click", fn); return b;
};
const option = (value, label) => { const o=el("option",label); o.value=value; return o; };
const field = (label, node) => { const l=el("label",label,"voice-field"); l.append(node); return l; };
const row = (...nodes) => { const r=el("div",null,"voice-row"); r.append(...nodes); return r; };
const section = (title, ...nodes) => { const s=el("section",null,"voice-section"); s.append(el("h3",title),...nodes); return s; };
const fileInput = (accept) => { const i=el("input"); i.type="file"; if(accept)i.accept=accept; return i; };
const note = text => el("p",text,"meta");
const humanize = name => name.replace(/\.wav$/i,"").replaceAll("_"," ");

// Read the actual sample rate of the original PCM WAV; preserve it on replacement.
export function wavRate(data) {
  const v=new DataView(data);
  if (v.byteLength<44 || v.getUint32(0)!==0x52494646 || v.getUint32(8)!==0x57415645) throw Error("Not a WAV file");
  for(let offset=12;offset+8<=v.byteLength;){
    const len=v.getUint32(offset+4,true);
    if (offset+8+len>v.byteLength) break;
    if(v.getUint32(offset)===0x666d7420 && len>=16){
      const rate=v.getUint32(offset+12,true);
      if(v.getUint16(offset+8,true)!==1 || v.getUint16(offset+10,true)!==1 || v.getUint16(offset+22,true)!==16 || rate<8000 || rate>48000) throw Error("Original is not supported mono PCM WAV");
      return rate;
    }
    offset+=8+len+(len%2);
  }
  throw Error("WAV format missing");
}

export function encodeWav(samples, rate) {
  if(!Number.isInteger(rate)||rate<8000||rate>48000||!samples.length||samples.length>rate*30) throw Error("Use an audio clip of 30 seconds or less");
  const b=new ArrayBuffer(44+samples.length*2),v=new DataView(b);
  const str=(offset,s)=>[...s].forEach((c,i)=>v.setUint8(offset+i,c.charCodeAt(0)));
  str(0,"RIFF");v.setUint32(4,b.byteLength-8,true);str(8,"WAVE");str(12,"fmt ");
  v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,rate,true);
  v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);str(36,"data");v.setUint32(40,samples.length*2,true);
  for(let i=0;i<samples.length;i++){const x=Math.max(-1,Math.min(1,samples[i]||0));v.setInt16(44+2*i,x<0?x*32768:x*32767,true);}
  return b;
}

async function convert(blob, rate){
  if(!blob || blob.size>MAX_AUDIO) throw Error("Choose an audio file smaller than 24 MB");
  const AC=globalThis.AudioContext||globalThis.webkitAudioContext;
  const Offline=globalThis.OfflineAudioContext||globalThis.webkitOfflineAudioContext;
  if(!AC||!Offline) throw Error("This browser cannot convert audio");
  const ac=new AC();
  try {
    const decoded=await ac.decodeAudioData(await blob.arrayBuffer());
    if(!decoded.duration||decoded.duration>30) throw Error("Use an audio clip of 30 seconds or less");
    const offline=new Offline(1,Math.max(1,Math.round(decoded.duration*rate)),rate);
    const source=offline.createBufferSource();source.buffer=decoded;source.connect(offline.destination);source.start();
    const rendered=await offline.startRendering();
    return encodeWav(rendered.getChannelData(0),rate);
  } finally { await ac.close(); }
}

export async function openVoiceManager(root, getHass, robot){
  if(root.querySelector(".voice-manager")) return;
  const dialog=el("dialog",null,"voice-manager");
  const style=el("style");style.textContent=`
    .voice-manager{position:fixed;inset:0;margin:0;width:100vw;height:100vh;height:100dvh;max-width:none;max-height:none;padding:0;overscroll-behavior:contain;color:var(--primary-text-color);background:var(--primary-background-color,var(--surface));border:0;border-radius:0;overflow:hidden}
    .voice-manager[open]{display:flex;flex-direction:column}
    .voice-manager::backdrop{background:#0007}
    .voice-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px clamp(12px,2vw,28px);padding-top:max(12px,env(safe-area-inset-top));border-bottom:1px solid var(--line);flex:none}
    .voice-head h2{font-size:clamp(19px,2vw,26px);letter-spacing:-.025em}
    .voice-head button{background:color-mix(in srgb,var(--primary-text-color) 7%,transparent)}
    .voice-tabs{display:flex;gap:6px;padding:8px clamp(10px,2vw,28px);flex:none;border-bottom:1px solid var(--line)}
    .voice-tabs button,.voice-source-tabs button{flex:1;min-width:0;font-size:13px;border-radius:9px;min-height:36px;padding:5px 7px;white-space:nowrap;color:var(--muted)}
    .voice-manager button[aria-selected=true]{color:var(--accent);font-weight:600;background:color-mix(in srgb,var(--accent) 12%,transparent)}
    .voice-body{flex:1;min-height:0;display:flex;flex-direction:column;gap:8px;padding:clamp(8px,1.3vw,18px) clamp(10px,2vw,28px);padding-bottom:max(10px,env(safe-area-inset-bottom))}
    .voice-pane{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:clamp(10px,2vw,24px);flex:1;min-height:0;overflow:auto;align-items:start;overscroll-behavior:contain}
    .voice-pane:not(.voice-sounds){grid-template-columns:minmax(0,720px);justify-content:center}
    .voice-section{display:flex;flex-direction:column;gap:9px;padding:clamp(10px,1.3vw,18px);border:1px solid var(--line);border-radius:16px;min-width:0;background:var(--surface)}
    .voice-section h3{font-size:17px;font-weight:600;letter-spacing:-.015em}
    .voice-field{display:flex;flex-direction:column;gap:4px;min-width:0;font-size:12px;color:var(--muted)}
    .voice-manager input,.voice-manager textarea,.voice-manager select{box-sizing:border-box;width:100%;max-width:100%;font:inherit;color:var(--primary-text-color);background:var(--surface);border:1px solid var(--line);padding:8px;border-radius:8px}
    .voice-manager input[type=checkbox]{width:auto;margin:0}
    .voice-manager input[type=file]{font-size:12px}
    .voice-manager textarea{resize:vertical;min-height:56px}
    .voice-row{display:flex;flex-wrap:wrap;gap:7px;align-items:center}
    .voice-row>*,.voice-row>.voice-field{flex:1;min-width:0}
    .voice-section button{min-height:36px;font-size:13px;background:color-mix(in srgb,var(--primary-text-color) 6%,transparent)}
    .voice-manager .primary{color:var(--accent);font-weight:600;background:color-mix(in srgb,var(--accent) 12%,transparent)}
    .voice-manager audio{width:100%;height:36px}
    .voice-result{white-space:pre-wrap;overflow-wrap:anywhere;flex:none;min-height:1.3em;max-height:3.8em;overflow:auto;color:var(--accent);font-size:13px}
    .voice-status{color:var(--muted);font-size:12px;overflow-wrap:anywhere}
    .voice-source-tabs{display:flex;gap:4px;background:color-mix(in srgb,var(--primary-text-color) 4%,transparent);padding:3px;border-radius:10px}
    .voice-source{display:flex;flex-direction:column;gap:7px}
    .voice-check{flex-direction:row-reverse;justify-content:flex-end;align-items:center;gap:7px}
    .voice-manager [hidden]{display:none!important}
    @media(max-width:650px){.voice-pane{grid-template-columns:1fr}.voice-tabs button{font-size:12px}.voice-section{padding:10px}}
    @media(max-height:650px){.voice-head{padding-block:7px}.voice-head button{min-height:34px}.voice-tabs{padding-block:5px}.voice-tabs button{min-height:32px}.voice-body{padding-block:8px;gap:5px}.voice-section{gap:6px;padding:10px}.voice-section h3{font-size:15px}.voice-section button{min-height:32px;padding:5px 8px}.voice-manager input,.voice-manager textarea,.voice-manager select{padding:6px}.voice-manager textarea{min-height:44px}.voice-source{gap:5px}.voice-source-tabs{padding:2px}.voice-source-tabs button{min-height:30px}.voice-manager audio{height:32px}}`;
  const heading=el("div");heading.append(el("h2","Voice & sounds"),note(robot.name));
  const header=el("header",null,"voice-head");header.append(heading,btn("Close",()=>dialog.close()));
  const tabs=el("nav",null,"voice-tabs");
  tabs.setAttribute("role","tablist");tabs.setAttribute("aria-label","Voice tools");
  const body=el("div",null,"voice-body");
  const tabEntries=[];
  const selectTab=key=>{for(const t of tabEntries){const active=t.key===key;t.panel.hidden=!active;t.button.setAttribute("aria-selected",String(active));}};
  function addTab(key,title,...sections){
    const panel=el("div",null,"voice-pane voice-"+key);
    panel.setAttribute("role","tabpanel");panel.setAttribute("aria-label",title);
    const button=btn(title,()=>selectTab(key));button.setAttribute("role","tab");
    panel.append(...sections);tabs.append(button);body.append(panel);
    tabEntries.push({key,panel,button});selectTab(tabEntries[0].key);
  }
  const feedback=el("p",null,"voice-result");feedback.setAttribute("role","status");
  let busy=false,closed=false,recording=null,stream=null,recordTimer=null,clip=null,clipUrl=null,originalUrl=null,originalRate=null,currentSound="",hostKey=null,configured=false;
  const controls=[];
  const action=(text,handler,primary=false)=>{
    const b=btn(text,()=>run(handler)); if(primary)b.classList.add("primary");controls.push(b);return b;
  };
  const report=t=>{if(!closed)feedback.textContent=t;};
  async function run(fn){
    if(busy||closed)return;busy=true;controls.forEach(b=>b.disabled=true);report("Working…");
    try{await fn();if(feedback.textContent==="Working…")report("Ready");}
    catch(e){report(e?.message||"Operation failed");}
    finally{busy=false;controls.forEach(b=>b.disabled=false);}
  }
  async function request(action, payload, sound, binary=false){
    let url="/api/valetudoha/voice/"+action+"?entity_id="+encodeURIComponent(robot.id);
    if(sound)url+="&sound="+encodeURIComponent(sound);
    const isBinary=payload instanceof Blob||payload instanceof ArrayBuffer;
    const response=await getHass().fetchWithAuth(url,{method:"POST",headers:{"Content-Type":isBinary?"application/octet-stream":"application/json"},body:isBinary?payload:JSON.stringify(payload||{})});
    if(!response.ok){let msg;try{msg=(await response.json()).message;}catch{}throw Error(msg||`Request failed (${response.status})`);}
    return binary?response.arrayBuffer():response.json();
  }
  const status=el("p",null,"voice-status");
  function updateStatus(){const v=getHass().states[robot.id]?.attributes?.valetudoha_voice_status;status.textContent=v?`Voice pack: ${v.language} · ${v.status}${v.progress==null?"":" · "+v.progress+"%"}`:"Voice pack status unavailable";}
  if(robot.voiceSupported){
    const catalog=el("select");catalog.append(option("","Load catalog first"));
    const load=action("Get official voice packs",async()=>{
      const result=await request("catalog");catalog.replaceChildren(option("","Choose a voice"),...result.packs.map(p=>option(p.id,`${p.title}${p.language?" · "+p.language:""}`)));report(result.packs.length+" downloadable packs found");
    });
    const upload=fileInput(".pkg");
    const install=action("Install selected voice pack",async()=>{
      if(!catalog.value)throw Error("Choose a voice pack first");
      if(!confirm(`Install a complete voice pack on ${robot.name}? This replaces the active pack. Use the SSH editor to preserve the other sounds.`))return report("Cancelled");
      const pack=await request("base",{id:catalog.value},null,true);
      report((await request("install",pack)).message);
    },true);
    const installFile=action("Install .pkg file",async()=>{
      const f=upload.files[0];if(!f||!f.name.toLowerCase().endsWith(".pkg")||f.size>MAX_PACK)throw Error("Choose a Roborock .pkg file under 40 MB");
      if(!confirm(`Replace the active voice pack on ${robot.name}?`))return report("Cancelled");
      report((await request("install",f)).message);
    });
    addTab("packs","Voice packs",section("Voice packs",status,note("Install a complete Roborock voice pack. Use Sounds to preserve the other recordings."),load,field("Official catalog",catalog),install,field("Upload a custom .pkg",upload),installFile));
  }
  let sshStatus;
  if(robot.sshSupported){
    sshStatus=el("p","Checking SSH configuration…","voice-status");
    const key=fileInput(); const pass=el("input");pass.type="password";pass.autocomplete="off";
    const fingerprint=el("p","","voice-status"); const trust=el("input");trust.type="checkbox";
    const trustLabel=field("I verified this host fingerprint",trust);trustLabel.classList.add("voice-check");
    const settings=el("div",null,"voice-source");settings.append(note("Use your .id_rsa private key (OpenSSH or PEM) over HTTPS. For .ppk files, export to OpenSSH using PuTTYgen. Verify the host fingerprint in WinSCP before saving."),row(field("Private SSH key file",key),field("Key passphrase (optional)",pass)),action("Read robot host fingerprint",async()=>{const r=await request("ssh_probe");hostKey=r.public_key;fingerprint.textContent=r.fingerprint;trust.checked=false;report("Verify the displayed fingerprint before saving");}),fingerprint,trustLabel,
      row(action("Test & save key",async()=>{if(!key.files[0]||key.files[0].size>60000||!hostKey||!trust.checked)throw Error("Select a private key and verify the host fingerprint");const r=await request("ssh_save",{private_key:await key.files[0].text(),passphrase:pass.value,host_key:hostKey});key.value="";pass.value="";trust.checked=false;hostKey=null;configured=true;sshStatus.textContent="SSH connected · "+r.fingerprint;report("SSH key saved in Home Assistant's private storage");},true),action("Remove key",async()=>{if(!confirm("Remove the saved SSH key for this robot?"))return report("Cancelled");await request("ssh_remove");configured=false;sshStatus.textContent="SSH not configured";report("SSH key removed");})));
    addTab("ssh","SSH key settings",section("SSH access",sshStatus,settings));
    const sounds=el("select");sounds.append(option("","Load robot sounds first"));
    const preview=el("audio");preview.controls=true;preview.hidden=true;
    const newPreview=el("audio");newPreview.controls=true;newPreview.hidden=true;
    const soundStatus=el("p","Select a sound to edit, or play a clip immediately.","meta");
    const replacement=el("input");replacement.type="file";replacement.accept="audio/*,.wav,.mp3,.ogg,.m4a,.webm";
    const requireSSH=()=>{if(!configured)throw Error("Configure the SSH key first");};
    function setClip(blob){clip=blob;if(clipUrl)URL.revokeObjectURL(clipUrl);clipUrl=URL.createObjectURL(blob);newPreview.src=clipUrl;newPreview.hidden=false;}
    async function selectedSound(){
      requireSSH();if(!sounds.value)throw Error("Choose a sound first");
      const name=sounds.value;const data=await request("sound",null,name,true);if(sounds.value!==name)throw Error("Sound selection changed; try again");
      currentSound=name;originalRate=wavRate(data);if(originalUrl)URL.revokeObjectURL(originalUrl);originalUrl=URL.createObjectURL(new Blob([data],{type:"audio/wav"}));preview.src=originalUrl;preview.hidden=false;soundStatus.textContent=`${name} · ${originalRate/1000} kHz`;return name;
    }
    sounds.addEventListener("change",()=>{currentSound="";originalRate=null;preview.hidden=true;soundStatus.textContent="Load the current sound to listen and edit.";});
    const loadSounds=action("Load sounds from robot",async()=>{requireSSH();const r=await request("sounds");sounds.replaceChildren(option("","Choose a WAV sound"),...r.sounds.map(s=>option(s,humanize(s)+" · "+s)));currentSound="";preview.hidden=true;report(r.sounds.length+" existing sounds found");});
    const listen=action("Load original",async()=>{await selectedSound();report("Original loaded");});
    const rec=btn("Record",async()=>{
      if(recording&&recording.state==="recording"){recording.stop();return;}
      if(busy)return;
      try{if(!navigator.mediaDevices?.getUserMedia||!globalThis.MediaRecorder)throw Error("Microphone requires HTTPS and browser permission. You can also upload a recording.");
        stream=await navigator.mediaDevices.getUserMedia({audio:true});if(closed){stream.getTracks().forEach(t=>t.stop());return;}
        const chunks=[];recording=new MediaRecorder(stream);recording.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};recording.onstop=()=>{clearTimeout(recordTimer);stream?.getTracks().forEach(t=>t.stop());stream=null;rec.textContent="Record";if(!closed&&chunks.length){setClip(new Blob(chunks,{type:recording.mimeType}));report("Recording ready");}recording=null;};recording.start();rec.textContent="Stop recording";report("Recording (max 30 seconds)…");recordTimer=setTimeout(()=>{if(recording?.state==="recording")recording.stop();},29000);
      }catch(e){stream?.getTracks().forEach(t=>t.stop());stream=null;report(e.message||"Microphone unavailable");}
    });
    replacement.addEventListener("change",()=>{const f=replacement.files[0];if(f){if(f.size>MAX_AUDIO)return report("Audio is too large");setClip(f);report("Audio file ready");}});
    const ttsEngines=el("select");ttsEngines.append(option("","Select TTS engine"),...Object.entries(getHass().states).filter(([id])=>id.startsWith("tts.")).map(([id,s])=>option(id,s.attributes?.friendly_name||id)));
    const phrase=el("textarea");phrase.placeholder="Type what your robot should say…";phrase.maxLength=500;
    const language=el("input");language.placeholder="e.g. nl or en (optional)";language.maxLength=20;
    const tts=action("Generate speech",async()=>{
      if(!ttsEngines.value||!phrase.value.trim())throw Error("Select a Home Assistant TTS engine and enter text");
      const p={engine_id:ttsEngines.value,message:phrase.value.trim(),cache:false};if(language.value.trim())p.language=language.value.trim();
      const result=await getHass().callApi("POST","tts_get_url",p);
      const path=result.path||new URL(result.url).pathname;
      if(typeof path!=="string"||!path.startsWith("/api/tts_proxy/"))throw Error("Unexpected TTS audio URL");
      const res=await getHass().fetchWithAuth(path);if(!res.ok)throw Error("Could not retrieve TTS audio");const blob=await res.blob();if(blob.size>MAX_AUDIO)throw Error("TTS audio is too large");setClip(blob);report("TTS ready. Preview or send it to the robot.");
    });
    const ensureClip=()=>{if(!clip)throw Error("Record, upload or generate audio first");};
    const play=action("Speak on robot",async()=>{requireSSH();ensureClip();report("Sending audio to "+robot.name+"…");report((await request("play",await convert(clip,16000))).message);},true);
    const replace=action("Replace selected sound",async()=>{requireSSH();ensureClip();if(!currentSound||sounds.value!==currentSound)await selectedSound();const name=currentSound;if(!confirm(`Replace only ${name} on ${robot.name}? The original will be backed up.`))return report("Cancelled");const wav=await convert(clip,originalRate);report((await request("replace",wav,name)).message);preview.hidden=true;currentSound="";},true);
    const restore=action("Restore original",async()=>{requireSSH();if(!sounds.value)throw Error("Choose a sound");if(!confirm(`Restore the backed-up original ${sounds.value} on ${robot.name}?`))return report("Cancelled");report((await request("restore",null,sounds.value)).message);preview.hidden=true;currentSound="";});
    const sources=el("div",null,"voice-source-tabs");sources.setAttribute("role","tablist");sources.setAttribute("aria-label","Audio source");
    const sourcePanels=[];
    const activateSource=key=>{for(const s of sourcePanels){s.panel.hidden=s.key!==key;s.button.setAttribute("aria-selected",String(s.key===key));}};
    const sourceArea=el("div",null,"voice-source");
    function sourceTab(key,title,...items){
      const panel=el("div",null,"voice-source");panel.setAttribute("role","tabpanel");panel.setAttribute("aria-label",title);
      const button=btn(title,()=>activateSource(key));button.setAttribute("role","tab");panel.append(...items);sourceArea.append(panel);sources.append(button);sourcePanels.push({key,panel,button});
    }
    sourceTab("upload","Upload",field("Upload audio",replacement));
    sourceTab("record","Record",rec,note("Requires microphone permission. Maximum 30 seconds."));
    sourceTab("tts","Text-to-speech",row(field("Home Assistant TTS engine",ttsEngines),field("TTS language",language)),field("Text to speak",phrase),tts);
    activateSource(ttsEngines.options.length>1?"tts":"upload");
    addTab("sounds","Sounds",
      section("Robot sounds",loadSounds,field("Robot sound",sounds),row(listen,restore),soundStatus,preview,note("Only the selected WAV is replaced. Other sounds stay untouched; the original is backed up.")),
      section("New audio",sources,sourceArea,newPreview,row(play,replace)));
    selectTab("sounds");
    request("ssh_status").then(r=>{if(closed)return;configured=r.configured;sshStatus.textContent=configured?"SSH configured · "+r.fingerprint:"SSH not configured";}).catch(e=>{if(!closed)sshStatus.textContent=e.message;});
  }
  body.append(feedback);dialog.append(style,header,tabs,body);root.append(dialog);
  const timer=setInterval(updateStatus,1000);updateStatus();
  dialog.addEventListener("close",()=>{closed=true;clearInterval(timer);clearTimeout(recordTimer);if(recording?.state==="recording")recording.stop();stream?.getTracks().forEach(t=>t.stop());if(clipUrl)URL.revokeObjectURL(clipUrl);if(originalUrl)URL.revokeObjectURL(originalUrl);dialog.remove();},{once:true});
  dialog.showModal();
}
