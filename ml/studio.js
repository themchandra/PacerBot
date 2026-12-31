"use strict";
const $ = id => document.getElementById(id);
const canvas = $("layer"), ctx = canvas.getContext("2d");
const tools = {paint:1, ignore:255, erase:0};
let frames, fields, index, data, version, tool = "paint", busy = true, dirty = false;
let undo = [], redo = [], anchor, drawing, pending = Promise.resolve();
const current = () => frames[index];
const locked = () => busy || current()?.status === "approved";
const paintCount = () => data.reduce((n,v) => n + (v === 1),0);
const report = e => $("error").textContent = e.message;

async function request(url, options) {
  const response = await fetch(url,options);
  if (!response.ok) {
    const doc = new DOMParser().parseFromString(await response.text(),"text/html");
    throw Error(doc.querySelector("p")?.textContent || "Request failed. Check the local server.");
  }
  return response;
}

function splitLabel(split) {
  switch (split) {
    case "train": return "TRAINING CLIP";
    case "val": return "VALIDATION CLIP";
    case "test": return "TEST CLIP";
    case "unassigned": return "UNASSIGNED";
    default: return "UNKNOWN SPLIT";
  }
}

function summary() {
  const n = frames.filter(f=>f.status==="approved").length;
  $("progress").textContent = n+" of "+frames.length+" approved";
  $("bar").max = frames.length;
  $("bar").value = n;
  $("queue").replaceChildren(...frames.map((f,i)=>new Option(
    (i+1)+" / "+frames.length+"   ·   "+f.source_video.slice(-10,-4)+"   ·   "+
    f.timestamp.toFixed(2)+" s   ·   "+f.split+"   ·   "+f.status,i)));
  $("queue").value = index;
}

function controls() {
  const readOnly = locked();
  for (const id of ["queue","skip","prev","next"]) $(id).disabled = busy;
  $("prev").disabled ||= index===0;
  $("next").disabled ||= index===frames.length-1;
  $("skip").disabled ||= !frames.some((f,i)=>i!==index && f.status!=="approved");
  for (const id of [...Object.keys(tools),...Object.keys(fields),"approve","size"]) $(id).disabled = readOnly;
  $("undo").disabled = readOnly || !undo.length;
  $("redo").disabled = readOnly || !redo.length;
  const count = paintCount();
  $("count").textContent = count.toLocaleString()+" paint pixels";
  $("approve").textContent = current().status==="approved" ? "Approved · locked" :
    count ? "Approve & next →" : "Confirm no paint →";
}

function render() {
  const pixels = ctx.createImageData(canvas.width,canvas.height);
  for(let i=0;i<data.length;i++) {
    if(data[i]) pixels.data.set(data[i]===1 ? [33,255,143,255] : [255,50,164,255],4*i);
  }
  ctx.putImageData(pixels,0,0);
}

function persist(action="draft") {
  const snapshot = data.slice();
  dirty = true;
  $("status").textContent = "Saving…";
  const send = async () => {
    const details = Object.fromEntries(Object.keys(fields).map(k=>[k,$(k).value]));
    const res = await request("/"+action+"/"+current().id,{method:"POST",
      headers:{"X-Version":version,"X-Details":JSON.stringify(details)},body:snapshot});
    version = await res.text();
    current().status = action==="draft" ? "draft" : "approved";
    summary();
    if (pending===job) {
      dirty = false;
      $("status").textContent = action==="draft" ? "Draft saved" : "Approved";
      $("error").textContent = "";
    }
  };
  const job = pending.catch(()=>{}).then(send);
  pending = job;
  job.catch(e=>{report(e); $("status").textContent="Unsaved";});
  return job;
}

async function openFrame(i, approval) {
  if (!frames || busy || drawing || !frames[i]) return;
  busy = true;
  if(data) controls();
  try {
    await pending;
    if(approval) {
      try {await persist(approval);} catch(e) {pending=Promise.resolve(); dirty=false; $("status").textContent="Check label"; throw e;}
    }
    const f = frames[i], photo = new Image();
    photo.src = "/image/"+f.id;
    const result = await request("/mask/"+f.id);
    const bytes = new Uint8Array(await result.arrayBuffer());
    await photo.decode();
    if(bytes.length!==f.width*f.height || photo.naturalWidth!==f.width ||
       photo.naturalHeight!==f.height) throw Error("Frame dimensions differ");
    index = i;
    data = bytes;
    version = result.headers.get("X-Version");
    canvas.width = f.width;
    canvas.height = f.height;
    $("photo").src = photo.src;
    $("viewport").scrollTo(0,0);
    undo = []; redo = []; anchor = null;
    for(const k in fields) $(k).value=f[k];
    $("info").textContent = f.width+" × "+f.height+"   ·   Frame "+f.frame_number;
    $("split").textContent = splitLabel(f.split);
    $("status").textContent = {approved:"Approved",draft:"Draft saved",new:"Unlabeled"}[f.status];
    $("error").textContent = "";
    summary(); render(); showMask(true);
    tool = "paint";
    for(const k in tools) $(k).setAttribute("aria-pressed",k===tool);
  } catch(e) {
    report(e);
    $("queue").value = index;
  } finally {
    busy = false;
    if(data) controls();
  }
}

function unfinished() {
  for(let d=1;d<frames.length;d++) {
    const i = (index+d)%frames.length;
    if(frames[i].status!=="approved") return i;
  }
  return index;
}

$("approve").onclick = () => {
  const hasPaint = paintCount()>0;
  const note = hasPaint ? "Approve the visible lane paint?" : "Confirm this frame contains NO visible lane paint?";
  if(confirm(note+" Approved masks are locked for training.")) {
    for(const k in fields) current()[k]=$(k).value;
    openFrame(unfinished(),hasPaint?"approve":"negative");
  }
};
$("skip").onclick = ()=>openFrame(unfinished());
$("queue").onchange = e=>openFrame(Number(e.target.value));
$("prev").onclick = ()=>openFrame(index-1);
$("next").onclick = ()=>openFrame(index+1);
$("size").oninput = ()=>$("px").value = $("size").value+" px";
$("zoom").onchange = () => {
  const z = Number($("zoom").value);
  $("stage").style.width = z*100+"%";
  $("stage").style.maxWidth = z*86.6+"vh";
};
function showMask(visible) {
  canvas.style.opacity = visible ? ".75" : "0";
  $("hide").textContent = visible ? "Hide mask" : "Show mask";
}
$("hide").onclick = ()=>showMask(canvas.style.opacity==="0");
for(const id in tools) $(id).onclick = () => {
  tool = id;
  anchor = null;
  for(const k in tools) $(k).setAttribute("aria-pressed",k===id);
};

function point(e) {
  const box = canvas.getBoundingClientRect();
  const x = e.clientX-box.left, y = e.clientY-box.top;
  const size = $("size").value*box.width/canvas.width;
  Object.assign($("cursor").style,{display:"block",width:size+"px",height:size+"px",left:x+"px",top:y+"px"});
  return [Math.floor(x*canvas.width/box.width),Math.floor(y*canvas.height/box.height)];
}
function stroke([x,y],[u,v]) {
  const steps = Math.max(1,Math.abs(u-x),Math.abs(v-y));
  const r = Number($("size").value)/2, a = Math.floor(r), b = Math.ceil(r);
  const shift = a===b ? .5 : 0;
  for(let n=0;n<=steps;n++) {
    const cx = Math.round(x+(u-x)*n/steps), cy = Math.round(y+(v-y)*n/steps);
    for(let j=-a;j<b;j++) for(let k=-a;k<b;k++) {
      if((j+shift)**2+(k+shift)**2>r*r || cy+j<0 || cy+j>=canvas.height ||
          cx+k<0 || cx+k>=canvas.width) continue;
      data[(cy+j)*canvas.width+cx+k] = tools[tool];
    }
  }
  anchor = [u,v];
  render();
}
canvas.onpointerdown = e => {
  if(locked() || e.button!==0 || drawing) return;
  showMask(true);
  canvas.setPointerCapture(e.pointerId);
  drawing = {id:e.pointerId};
  undo.push(data.slice());
  if(undo.length>50) undo.shift();
  redo=[];
  const p=point(e);
  stroke(e.shiftKey && anchor ? anchor : p,p);
};
canvas.onpointermove = e => {
  if(locked()) return;
  const p=point(e);
  if(drawing?.id===e.pointerId) stroke(anchor,p);
};
canvas.onpointerleave = ()=>$("cursor").style.display="none";
canvas.onlostpointercapture = e => {
  if(drawing?.id!==e.pointerId) return;
  drawing=null;
  controls(); persist();
};
function restore(from,to) {
  if(locked() || drawing || !from.length) return;
  to.push(data);
  data = from.pop();
  anchor = null;
  render(); controls(); persist();
}
$("undo").onclick = ()=>restore(undo,redo);
$("redo").onclick = ()=>restore(redo,undo);
window.onkeydown = e => {
  if(busy || drawing || e.target.tagName==="SELECT") return;
  if(e.metaKey || e.ctrlKey) {
    if(e.key.toLowerCase()==="z") {e.preventDefault(); $(e.shiftKey?"redo":"undo").click();}
    return;
  }
  const id = {p:"paint",i:"ignore",e:"erase"}[e.key];
  if(id) $(id).click();
  if(["[","]"].includes(e.key)) {
    $("size").value = Number($("size").value)+(e.key==="["?-1:1);
    $("size").oninput();
  }
};
window.onbeforeunload = e => {if(dirty || drawing) {e.preventDefault(); e.returnValue = "";}};
async function start() {
  ({frames,fields} = await (await request("/index")).json());
  for(const [key,options] of Object.entries(fields)) {
    const label = document.createElement("label"), select = document.createElement("select");
    label.textContent = key[0].toUpperCase()+key.slice(1);
    select.id = key;
    for(const v of options) select.add(new Option(v,v));
    label.append(select);
    $("details").append(label);
  }
  busy=false;
  let i=frames.findIndex(f=>f.status==="draft");
  if(i<0) i=frames.findIndex(f=>f.status==="new");
  await openFrame(Math.max(0,i));
}
start().catch(report);
