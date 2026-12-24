"use strict";
const $=id=>document.getElementById(id), esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const labels={overview:["Infrastructure overview","Deploy, monitor and operate your services from one control plane."],deployments:["Deployments","Create services, change capacity and track versions."],services:["Services","Send genuine HTTP requests to the managed replicas."],cluster:["Cluster","Inspect desired state, replica health and recovery."],observability:["Observability","Measured request outcomes and recent latency samples."],activity:["Activity","Persistent controller events and deployment history."],settings:["Settings","Runtime and local environment details."]};
let state=null,view="overview",busy=false,pending=false,action="deploy",target="",connection="loading",initialized=false,motionTransition=null,motionSequence=0,renderPending=false;
const reduceMotion=matchMedia("(prefers-reduced-motion: reduce)");
const navRoot=$("nav"),indicator=document.createElement("span");indicator.className="nav-indicator";indicator.setAttribute("aria-hidden","true");navRoot.prepend(indicator);
function moveIndicator(){const active=navRoot.querySelector("button.active");if(!active)return;indicator.style.setProperty("--x",active.offsetLeft+"px");indicator.style.setProperty("--y",active.offsetTop+"px");indicator.style.width=active.offsetWidth+"px";indicator.style.height=active.offsetHeight+"px";if(!navRoot.classList.contains("indicator-ready")){requestAnimationFrame(()=>navRoot.classList.add("indicator-ready"))}}
if(typeof ResizeObserver!=="undefined")new ResizeObserver(moveIndicator).observe(navRoot);
window.addEventListener("resize",moveIndicator);
const sidebarToggle=$("sidebar-toggle");
let sidebarResizeTimer;
sidebarToggle.addEventListener("click",()=>{
    const body=document.body,collapsed=body.classList.toggle("sidebar-collapsed");
    const label=collapsed?"Expand sidebar":"Collapse sidebar";
    sidebarToggle.setAttribute("aria-expanded",String(!collapsed));
    sidebarToggle.setAttribute("aria-label",label);
    sidebarToggle.title=label;
    sidebarToggle.querySelector(".sidebar-label").textContent=label;
    body.classList.add("sidebar-resizing");
    clearTimeout(sidebarResizeTimer);
    moveIndicator();
    sidebarResizeTimer=setTimeout(()=>{moveIndicator();body.classList.remove("sidebar-resizing")},reduceMotion.matches?0:460);
});

function offlineCard(){return '<section class="connection-card" role="status"><span class="connection-orb">◇</span><h2>'+(connection==="offline"?"Control plane disconnected":"Connecting to CloudForge")+'</h2><p>'+(connection==="offline"?"The local server is not responding. Start CloudForge again in VS Code, then reconnect.":"Waiting for the local control plane to respond.")+'</p><button class="button" data-action="reconnect">Retry connection</button></section>'}

function fmt(v){return v==null?"—":Number(v).toFixed(2)+" ms"}
function say(s,error=false){$("notice").textContent=s;$("notice").classList.toggle("error",error)}
async function api(path,data){const res=await fetch("/api/"+path,data===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});const j=await res.json();if(!res.ok)throw Error(j.error||"Request failed");return j}
function nav(v){
    if(!labels[v])v="overview";
    if(initialized&&view===v&&!busy&&!motionTransition)return;
    const first=!initialized;initialized=true;const seq=++motionSequence;
    if(motionTransition){motionTransition.skipTransition();motionTransition=null}
    const apply=()=>{
        if(seq!==motionSequence)return;
        view=v;navRoot.querySelectorAll("button[data-view]").forEach(b=>{const active=b.dataset.view===v;b.classList.toggle("active",active);if(active)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current")});
        moveIndicator();$("crumb").textContent=v[0].toUpperCase()+v.slice(1);$("title").textContent=labels[v][0];$("subtitle").textContent=labels[v][1];render(false);
        if(window.scrollY>90)window.scrollTo({top:0,behavior:"instant"})
    };
    if(first||busy||reduceMotion.matches){apply();return}
    if(typeof document.startViewTransition==="function"){
        document.documentElement.dataset.navigation="section";
        const transition=document.startViewTransition(apply);motionTransition=transition;
        transition.finished.catch(()=>{}).finally(()=>{if(seq===motionSequence){motionTransition=null;delete document.documentElement.dataset.navigation;refresh()}});
    }else{
        apply();for(const el of [document.querySelector(".section-header > div"),$("content")])el.animate([{opacity:.45,transform:"translateY(9px)"},{opacity:1,transform:"translateY(0)"}],{duration:280,easing:"cubic-bezier(.18,.86,.25,1)"})
    }
}
document.querySelector("#nav").addEventListener("click",e=>{const b=e.target.closest("button[data-view]");if(b)location.hash=b.dataset.view});
window.addEventListener("hashchange",()=>nav(location.hash.slice(1)||"overview"));
const empty=(msg="No deployments yet. Create one to see your infrastructure in action.")=>'<div class="empty"><p>'+esc(msg)+'</p><button class="button primary" data-action="deploy">+ New deployment</button></div>';
function table(s,withActions=true){if(!s.length)return empty();return '<div class="table-wrap"><table><thead><tr><th>Service</th><th>Version</th><th>Status</th><th>Replicas</th>'+(withActions?'<th>Actions</th>':'')+'</tr></thead><tbody>'+s.map(r=>'<tr><td><b>'+esc(r.name)+'</b><br><small>HTTP workload</small></td><td>'+esc(r.version)+'</td><td class="status '+(!r.paused&&r.ready===r.replicas?"ready":"pending")+'">'+(r.paused?"Paused":r.ready===r.replicas?"Healthy":"Reconciling")+'</td><td>'+r.ready+' / '+r.replicas+'</td>'+(withActions?'<td class="actions">'+(r.paused?["resume"]:["scale","rollout","rollback","request","load","policy","fail","pause"]).map(a=>'<button data-action="'+a+'" data-name="'+esc(r.name)+'">'+({scale:"Scale",rollout:"Roll out",rollback:"Rollback",request:"Send requests",fail:"Stop replica",pause:"Pause",resume:"Resume",policy:"Autoscale",load:"Load test"}[a])+'</button>').join("")+'</td>':'')+'</tr>').join("")+'</tbody></table></div>'}
function topology(s){if(!s.length)return empty("No active topology. Deploy a service to create real replicas.");const selected=s.find(r=>!r.paused)||s[0];return '<div class="topology"><div class="node gateway">Local HTTP gateway<small>'+esc(location.host)+'</small></div><div class="connector"></div><div class="node router">Round robin router<small>'+esc(selected.name)+'</small></div><div class="connector"></div><div class="children">'+selected.instances.map(r=>'<div class="node '+(r.healthy?"":"bad")+'"><b>'+esc(r.id)+'</b><small>'+esc(r.version)+' · '+(r.healthy?"ready":"unhealthy")+'</small></div>').join("")+'</div></div><p class="sub" style="margin:12px 0 0">'+selected.ready+' / '+selected.replicas+' ready replicas · first service shown</p>'}
function card(title,sub,body){return '<section class="panel"><h2>'+title+'</h2><p class="sub">'+sub+'</p>'+body+'</section>'}
function chart(arr){if(!arr.length)return '<div class="empty">Send requests to collect real latency samples.</div>';const max=Math.max(...arr,1),pts=arr.map((n,i)=>[12+i*496/Math.max(arr.length-1,1),150-n*130/max]);const line=pts.map(p=>p.join(",")).join(" ");return '<svg class="chart" viewBox="0 0 520 176" role="img" aria-label="Measured request latency graph"><defs><linearGradient id="cg"><stop offset="0%" stop-color="#8786b9"/><stop offset="50%" stop-color="#d79683"/><stop offset="100%" stop-color="#81a38a"/></linearGradient><linearGradient id="fill"><stop stop-color="#e9dff5"/><stop offset="50%" stop-color="#fae8d9"/><stop offset="100%" stop-color="#dbeadf"/></linearGradient></defs>'+[20,65,110,155].map(y=>'<line x1="12" y1="'+y+'" x2="508" y2="'+y+'" stroke="#e9e9e5"/>').join("")+'<polygon points="12,155 '+line+' 508,155" fill="url(#fill)"/><polyline points="'+line+'" fill="none" stroke="url(#cg)" stroke-width="2.5"/><text x="12" y="172" font-size="10" fill="#777">Oldest sample</text><text x="508" y="172" text-anchor="end" font-size="10" fill="#777">Latest</text></svg>'}
function events(e){return e.length?'<ul class="events">'+e.map(r=>'<li><span class="event-icon">'+esc(r.action[0].toUpperCase())+'</span><div><b>'+esc(r.action)+' · '+esc(r.service)+'</b><p>'+esc(r.detail)+'</p><small>'+new Date(r.at*1000).toLocaleString()+'</small></div></li>').join("")+'</ul>':'<div class="empty">Controller events will appear after a deployment.</div>'}
function kpis(s,m){const desired=s.reduce((a,r)=>a+(r.paused?0:r.replicas),0),ready=s.reduce((a,r)=>a+r.ready,0);return '<div class="metrics">'+[["DEPLOYMENTS",s.length,"Configured services"],["HEALTHY REPLICAS",ready+" / "+desired,"Live readiness checks"],["REQUESTS / 60S",m.requests,"Observed routed requests"],["P95 LATENCY",fmt(m.p95_ms),"Successful requests, last 60s"]].map(r=>'<div class="metric"><small>'+r[0]+'</small><b>'+r[1]+'</b><span>'+r[2]+'</span></div>').join("")+'</div>'}
function hostBars(){const h=state?.host||{};return '<div class="kpi-list">'+[["Host CPU",h.cpu_percent],["Host memory",h.memory_percent],["Host disk",h.disk_percent]].map(([n,v],i)=>'<div class="kpi-line">'+n+'<b>'+(v==null?"Unavailable":v+"%")+'</b></div><div class="bar '+(i===1?"violet":"")+'"><div style="width:'+(v??0)+'%"></div></div>').join("")+'</div><p class="sub" style="margin-top:12px">Host-wide measurements, not per-replica isolation.</p>'}
function resources(s,m){const desired=s.reduce((a,r)=>a+(r.paused?0:r.replicas),0),ready=s.reduce((a,r)=>a+r.ready,0);return hostBars()+'<div class="kpi-list"><div class="kpi-line">Desired capacity<b>'+desired+' / 12</b></div><div class="bar"><div style="width:'+Math.round(desired/12*100)+'%"></div></div><div class="kpi-line">Ready replicas<b>'+ready+' / '+desired+'</b></div><div class="bar violet"><div style="width:'+(desired?Math.round(ready/desired*100):0)+'%"></div></div><div class="kpi-line">Session recovery count<b>'+m.restarts+'</b></div><div class="kpi-line">Runtime<b>'+(state.runtime==="docker"?"Docker containers":"Local processes")+'</b></div></div><div class="callout">'+(state.runtime==="docker"?"Docker worker containers have bounded resources and loopback ports.":"Process runtime is not container isolation. Docker is available as an optional runtime.")+'</div>'}
function reports(items){if(!items?.length)return '<div class="empty">Run a load test in Services to create a measured report.</div>';return items.slice(0,5).map(r=>'<div class="report"><h3>'+esc(r.service)+' / '+r.requests+' requests / '+r.concurrency+' clients</h3><div class="metrics">'+[["Successful",r.success+" / "+r.requests],["Throughput",r.throughput_rps+" req/s"],["P50",fmt(r.p50_ms)],["P95",fmt(r.p95_ms)]].map(k=>'<div class="metric"><small>'+k[0]+'</small><b>'+k[1]+'</b></div>').join("")+'</div><p class="sub">Observed distribution / '+new Date(r.measured_at*1000).toLocaleString()+'</p>'+Object.entries(r.distribution).map(([n,c])=>'<p class="kpi-line">'+esc(n)+'<b>'+c+' requests</b></p>').join("")+'</div>').join("")}
const loadingMarkup=$("content").innerHTML;
function render(animated=false){
const content=$("content");
if(!state){
    if(connection==="loading"){
        content.setAttribute("aria-busy","true");
        const layout=content.querySelector(".loading-layout");
        if(!layout)content.innerHTML=loadingMarkup;
        content.querySelector(".loading-layout").dataset.layout=view;
    }else{
        content.setAttribute("aria-busy","false");content.innerHTML=offlineCard();
    }
    return;
}
content.setAttribute("aria-busy","false");const s=state.services,m=state.metrics;let html="";
if(view==="overview")html=kpis(s,m)+'<div class="panel-grid">'+card("Service topology","Live managed service routes",topology(s))+card("Cluster resources","Replica capacity · local runtime",resources(s,m))+'</div><div class="panel-grid">'+card("Recent deployments","Desired vs observed state",table(s,false))+card("Request latency","Measured request samples",chart(m.latencies))+'</div>';
if(view==="deployments")html=card("Manage deployments","Deploy, scale, switch versions, and recover replicas.",table(s));
if(view==="services")html=card("Service requests","Requests reach real HTTP processes through the round-robin router.",table(s))+ '<div class="callout">The Send requests action routes ten sequential requests and shows the replica responses.</div><div id="responses"></div>';
if(view==="cluster")html=kpis(s,m)+'<div class="panel-grid">'+card("Live service topology","Ingress → router → supervised workload replicas",topology(s))+card("Runtime capacity","Desired state and observed health",resources(s,m))+'</div>'+card("Replicas","Control the service lifecycle",table(s));
if(view==="observability")html=kpis(s,m)+'<div class="panel-grid">'+card("Request latency","Recent successful requests (milliseconds)",chart(m.latencies))+card("Traffic outcomes","Observed over the last 60 seconds",'<div class="kpi-list"><div class="kpi-line">Successful<b>'+m.success+'</b></div><div class="kpi-line">Failed<b>'+(m.requests-m.success)+'</b></div></div>')+'</div>'+card("Measured load reports","Actual concurrent local HTTP requests",reports(state.reports))+card("Recent controller events","Actual runtime operations",events(state.events.slice(0,10)));
if(view==="activity")html=card("Controller timeline","SQLite-backed deployment and recovery history",events(state.events));
if(view==="settings")html=card("Local runtime","CloudForge runtime edition · development",'<div class="kpi-list"><div class="kpi-line">Runtime<b>'+(state.runtime==="docker"?"Local Docker containers":"Supervised Python processes")+'</b></div><div class="kpi-line">State database<b>SQLite</b></div><div class="kpi-line">Binding<b>127.0.0.1 only</b></div><div class="kpi-line">Replica limit<b>12</b></div></div><div class="callout">Educational local control plane. Do not expose it publicly. '+(state.runtime==="docker"?"Docker runtime active.":"Docker runtime available when the engine is installed.")+'</div>');
const response=$("responses")?.innerHTML;content.innerHTML=html;renderPending=false;if(response&&$("responses"))$("responses").innerHTML=response;if(animated&&!reduceMotion.matches&&!motionTransition){
    content.getAnimations().forEach(a=>a.cancel());
    content.animate([{opacity:.35,transform:"translateY(7px)"},{opacity:1,transform:"translateY(0)"}],{duration:360,easing:"cubic-bezier(.18,.86,.25,1)"});
}}
async function refresh(){
    if(pending||busy||motionTransition)return;
    pending=true;
    try{
        const next=await api("state"),wasOffline=connection!=="online",hadState=!!state;
        const unchanged=JSON.stringify(next)===JSON.stringify(state);
        state=next;connection="online";document.body.dataset.connection="online";
        $("conn").textContent="Control plane online";$("new").disabled=false;
        if(wasOffline)say("");
        $("runtime").textContent=state.runtime==="docker"?"Docker runtime":"Process runtime";
        $("sideRuntime").textContent=$("runtime").textContent;
        $("footerRuntime").textContent=$("runtime").textContent+" / measured data";
        if(wasOffline||!unchanged)renderPending=true;
        if(renderPending&&!$("modal").open&&!motionTransition&&(!hadState||!document.activeElement?.closest("#content")))render(wasOffline);
    }catch(e){
        const changed=connection!=="offline";
        connection="offline";document.body.dataset.connection="offline";$("conn").textContent="Disconnected";$("new").disabled=true;
        if(changed){
            say(state?"Showing last known data. Local control plane disconnected.":"Local control plane disconnected.",true);
            if(!state&&!motionTransition)render();
        }
    }finally{pending=false}
}
function openModal(a,name=""){if(a==="reconnect"){refresh();return}if(connection!=="online"){say("Reconnect to the local control plane before changing a deployment.",true);refresh();return}action=a;target=name;const r=state?.services.find(s=>s.name===name);$("modalTitle").textContent={deploy:"New deployment",scale:"Scale service",rollout:"Roll out version",rollback:"Roll back version",fail:"Stop managed replica",request:"Send test requests",pause:"Pause service",resume:"Resume service",policy:"Autoscaling policy",load:"Run bounded load test"}[a];$("modalText").textContent={deploy:"Launch a bundled HTTP workload using the selected runtime. No arbitrary code.",scale:"Set desired capacity for "+name+".",rollout:"Start replacement replicas before switching to the new version label.",rollback:"Restore the previous version label of "+name+".",fail:"Stop one CloudForge-managed replica. The controller will detect it and restore desired capacity.",request:"Send 10 requests through the local router and display observed results.",pause:"Stop this service and preserve its desired state.",resume:"Restart the saved service with its desired capacity.",policy:"Scale by one replica per decision using measured request rate, a five-second window and a fifteen-second cooldown.",load:"Generate concurrent HTTP requests only against your CloudForge local service. Results are recorded in Observability."}[a];$("nameField").hidden=a!=="deploy";$("versionField").hidden=!["deploy","rollout"].includes(a);$("replicasField").hidden=!["deploy","scale"].includes(a);$("policyFields").hidden=a!=="policy";$("loadFields").hidden=a!=="load";$("auto").checked=!!r?.auto;$("minimum").value=r?.minimum||1;$("maximum").value=r?.maximum||6;$("target").value=r?.target_rps||10;$("name").value="";$("version").value=a==="deploy"?"v1":"";$("replicas").value=r?.replicas||2;$("name").required=a==="deploy";$("version").required=["deploy","rollout"].includes(a);$("replicas").required=["deploy","scale"].includes(a);$("modalError").textContent="";$("submit").textContent={deploy:"Deploy",scale:"Scale",rollout:"Roll out",rollback:"Restore",fail:"Stop replica",request:"Send 10 requests",pause:"Pause",resume:"Resume",policy:"Save policy",load:"Run load test"}[a];$("modal").showModal()}
$("new").onclick=()=>openModal("deploy");$("cancel").onclick=$("cancel2").onclick=()=>$("modal").close();
$("content").addEventListener("click",e=>{const b=e.target.closest("button[data-action]");if(b&&!busy)openModal(b.dataset.action,b.dataset.name)});
$("form").addEventListener("submit",async e=>{e.preventDefault();if(busy)return;busy=true;$("submit").disabled=true;$("modalError").textContent="";const data={name:action==="deploy"?$("name").value:target,version:$("version").value,replicas:Number($("replicas").value),enabled:$("auto").checked,minimum:Number($("minimum").value),maximum:Number($("maximum").value),target:Number($("target").value),count:Number($("count").value),concurrency:Number($("concurrency").value)};try{if(action==="request"){const rows=[];for(let i=0;i<10;i++)rows.push(await api("request",{name:target}));$("modal").close();state=await api("state");location.hash="services";nav("services");$("responses").innerHTML=card("Last request batch","Ten observed HTTP responses",'<div class="table-wrap"><table><thead><tr><th>Replica</th><th>Version</th><th>Latency</th></tr></thead><tbody>'+rows.map(r=>'<tr><td>'+esc(r.replica)+'</td><td>'+esc(r.version)+'</td><td>'+fmt(r.latency_ms)+'</td></tr>').join("")+'</tbody></table></div>');say("10 real requests completed.")}else if(action==="load"){const r=await api("load",data);$("modal").close();state=await api("state");location.hash="observability";nav("observability");say(r.success+"/"+r.requests+" requests succeeded; "+r.throughput_rps+" req/s.")}else{await api(action,data);$("modal").close();state=await api("state");render(true);say(action==="fail"?"Replica stopped. Watching automatic reconciliation.":"Operation completed.")}}catch(e){$("modalError").textContent=e.message;say(e.message,true)}finally{busy=false;$("submit").disabled=false;refresh()}});
nav(location.hash.slice(1)||"overview");refresh();setInterval(refresh,1800);
