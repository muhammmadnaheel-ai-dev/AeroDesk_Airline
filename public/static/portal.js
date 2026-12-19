"use strict";
const $ = id => document.getElementById(id);
const content = $("content");
let account, flights=[], section, version=0;
const passengerView = () => ["passenger","guest"].includes(account.role);
function el(tag,text,parent,cls){const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;if(parent)parent.append(node);return node}
function btn(text,parent,fn,cls){const b=el("button",text,parent,cls);b.type="button";b.onclick=fn;return b}
function link(text,url,parent){const a=el("a",text,parent);a.href=url;return a}
async function api(path,body){const response=await fetch(path,body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});const result=await response.json();if(!response.ok)throw Error(result.error||"Unable to complete your request.");return result}
function money(value){return value==null?"—":"PKR "+Number(value).toLocaleString("en-PK")}
function date(value){return new Date(value).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"})}
function notice(text,error=false,target=$("message")){target.textContent=text;target.className=text?"notice"+(error?" error":""):""}
function table(parent,headers,rows){const wrap=el("div",null,parent,"tablewrap"),t=el("table",null,wrap),head=el("tr",null,el("thead",null,t)),body=el("tbody",null,t);headers.forEach(h=>el("th",h,head));rows.forEach(values=>{const tr=el("tr",null,body);values.forEach(value=>{const td=el("td",null,tr);if(value instanceof Node)td.append(value);else td.textContent=value??"—"})});return t}
function setupDialog(title,submit,build,action){$("dialog-title").textContent=title;$("submit").textContent=submit;$("fields").replaceChildren();notice("",false,$("dialog-message"));build($("fields"));$("form").onsubmit=async e=>{e.preventDefault();$("submit").disabled=true;try{await action(Object.fromEntries(new FormData(e.target)));$("dialog").close();if(submit!=="Close"){notice("Changes saved successfully.");await render()}}catch(error){notice(error.message,true,$("dialog-message"))}finally{$("submit").disabled=false}};$("dialog").showModal()}
function field(parent,label,name,options,value){const l=el("label",label,parent);let input;if(options){input=el("select",null,l);options.forEach(v=>{const o=el("option",v,input);o.value=v});}else input=el("input",null,l);input.name=name;input.required=true;if(value!=null)input.value=value;return input}
function available(f,cabin){const k=cabin.toLowerCase();return Math.max(0,f[k+"Capacity"]-f[k+"Reserved"])}
function weather(city){setupDialog("Weather · "+city,"Close",p=>{const status=el("p","Loading current conditions…",p);api("/api/weather?city="+encodeURIComponent(city)).then(({weather:w})=>{status.textContent=w.location+" · "+w.condition+" · "+w.temperature+"°C · Wind "+w.wind+" km/h";w.days.forEach(d=>el("p",d.date+" · "+d.condition+" · "+d.low+"–"+d.high+"°C · Rain "+d.precipitation+"%",p));el("p","Weather is informational. Check the flight status for operational decisions.",p,"muted")}).catch(e=>status.textContent=e.message)},async()=>{})}
async function reserve(f,cabin){
 try{const seats=await api("/api/portal/seats/"+f.id);let selected="";
 setupDialog("Reserve "+cabin+" · Flight #"+f.id,"Reserve seat",p=>{el("p",f.origin+" → "+f.destination+" · "+money(f[cabin.toLowerCase()+"Fare"]),p);el("p","Select an available seat. Payment is recorded separately.",p);const hidden=el("input",null,p);hidden.type="hidden";hidden.name="seat";const grid=el("div",null,p,"seat-grid");seats.filter(s=>s.cabin===cabin).forEach(s=>{const b=btn(s.seat,grid,()=>{grid.querySelectorAll(".selected").forEach(x=>x.classList.remove("selected"));b.classList.add("selected");selected=s.seat;hidden.value=selected});b.disabled=!s.available})},async()=>{if(!selected)throw Error("Select a seat first.");await api("/api/guest-booking",{flight:String(f.id),cabin,seat:selected});section="My bookings"})
 }catch(e){notice(e.message,true)}
}
function flightCards(parent,list){const grid=el("div",null,parent,"grid");if(!list.length)el("p","No flights match your search.",grid);list.forEach(f=>{const c=el("article",null,grid,"card");el("span","Flight #"+f.id+" · "+f.airline,c,"muted");el("div",f.origin+" → "+f.destination,c,"route");el("span",f.status,c,"pill"+(!f.bookable||f.status==="Delayed"?" bad":""));el("p",date(f.departure)+" → "+date(f.arrival),c);if(f.note)el("p",f.note,c,"notice");const classes=el("div",null,c,"cabins");["Economy","Business"].forEach(cabin=>{const k=cabin.toLowerCase(),n=available(f,cabin),box=el("div",null,classes);el("span",cabin,box,"muted");el("strong",n?n+" / "+f[k+"Capacity"]+" available":f[k+"Capacity"]?"Full":"Unavailable",box);el("span",money(f[k+"Fare"]),box,"muted");if(passengerView()){const b=btn("Book "+cabin,box,()=>account.role==="guest"?location.assign("/login"):reserve(f,cabin),"primary");b.disabled=!f.bookable||!n}});const actions=el("div",null,c,"actions");btn("Weather · "+f.origin,actions,()=>weather(f.origin));if(account.role==="admin")link("Edit schedules and status ↗","/dashboard#Flight",actions)})}
function listFlights(){
  const traveling=passengerView();
  if(traveling){
    const hero=el("div",null,content,"hero travel-hero");
    const copy=el("div",null,hero,"hero-copy");
    el("span","YOUR NEXT JOURNEY",copy,"hero-kicker");
    el("h2","Where would you like to fly?",copy);
    el("p","Explore destinations, choose your cabin and reserve the right seat for your journey.",copy);
  }
  const filters=el("div",null,content,"panel flight-filters");
  const form=el("form",null,filters,"search-form");
  const from=field(form,"From","from",["Any departure",...new Set(flights.map(f=>f.origin))]);
  const to=field(form,"To","to",["Any destination",...new Set(flights.map(f=>f.destination))]);
  const when=field(form,"Departure date","date");when.type="date";when.required=false;
  const airline=field(form,"Airline","airline",["All airlines",...new Set(flights.map(f=>f.airline))]);
  const submit=el("button","Search flights",form,"primary");submit.type="submit";
  const label=el("h2",traveling?"Available flights":"Flight schedule",content,"section-title");
  const results=el("div",null,content);
  const update=()=>{
    results.replaceChildren();
    const matches=flights.filter(f=>
      (!traveling||f.bookable||f.status==="Cancelled")&&
      (from.selectedIndex===0||f.origin===from.value)&&
      (to.selectedIndex===0||f.destination===to.value)&&
      (!when.value||f.departure.slice(0,10)===when.value)&&
      (airline.selectedIndex===0||f.airline===airline.value));
    label.textContent=(traveling?"Flights":"Flight schedule")+" · "+matches.length+" results";
    flightCards(results,matches);
  };
  form.onsubmit=e=>{e.preventDefault();update()};
  update();
}
function weatherPage(){
  const panel=el("div",null,content,"panel");
  el("h2","Destination weather",panel);
  el("p","Check the current conditions and three-day forecast before travelling.",panel);
  const form=el("form",null,panel,"weather-form"),city=field(form,"City","city");
  city.placeholder="e.g. Islamabad";const submit=el("button","Check forecast",form,"primary");submit.type="submit";
  form.onsubmit=e=>{e.preventDefault();weather(city.value.trim())};
}
function travelAssistant(){
  const dlg=$("dialog");$("dialog-title").textContent="AeroDesk travel assistant";$("submit").textContent="Send";
  $("fields").replaceChildren();notice("",false,$("dialog-message"));
  const transcript=el("div",null,$("fields"),"chat-transcript");
  const messages=[];
  el("p","Hello! Ask about booking a flight, flight statuses or weather in your destination.",transcript,"chat-reply");
  const query=field($("fields"),"Your question","message");query.placeholder="Ask about your journey…";
  $("form").onsubmit=async e=>{
    e.preventDefault();const text=query.value.trim();if(!text)return;
    const next=[...messages,{role:"user",content:text}].slice(-9);
    $("submit").disabled=true;notice("",false,$("dialog-message"));
    try{
      const result=await api("/api/chat",{messages:next});
      let answer=result.reply||result.content||result.message||"Weather forecast received.";
      if(result.weather){
        const w=result.weather;
        answer+="\n"+w.condition+" · "+w.temperature+"°C · Wind "+w.wind+" km/h\n"+
          w.days.map(d=>d.date+" · "+d.condition+" · "+d.low+"–"+d.high+"°C · Rain "+d.precipitation+"%").join("\n");
      }
      messages.push({role:"user",content:text},{role:"assistant",content:answer});
      el("p",text,transcript,"chat-user");el("p",answer,transcript,"chat-reply");query.value="";
      transcript.scrollTop=transcript.scrollHeight;
    }catch(error){notice(error.message,true,$("dialog-message"))}
    finally{$("submit").disabled=false}
  };dlg.showModal();
}
async function bookings(){const {bookings:rows}=await api("/api/my-bookings",{});const grid=el("div",null,content,"grid");if(!rows.length)el("p","Your bookings and tickets will appear here.",grid);rows.forEach(b=>{const c=el("article",null,grid,"card");el("span","Reservation #"+b.id+" · Flight #"+b.flight,c,"muted");el("h3",b.from+" → "+b.to,c);el("span",b.status,c,"pill");el("p",b.airline+" · "+date(b.departure),c);el("p",b.cabin+" · Seat "+(b.seat||b.requestedSeat||"Not assigned")+" · "+money(b.amount||b.fare),c);el("p","Flight: "+b.flightStatus+(b.statusNote?" · "+b.statusNote:""),c);el("p","Payment: "+(b.paymentStatus||"Not submitted")+" · Ticket: "+(b.ticketId?"#"+b.ticketId:"Awaiting issuance"),c);const a=el("div",null,c,"actions");if(!b.paymentStatus&&b.status==="Pending")btn("Submit payment",a,()=>setupDialog("Demo payment","Submit for approval",p=>{el("p","Amount "+money(b.fare)+" — university simulation. No real payment or card details.",p);field(p,"Payment method","method",["Cash","Card","Bank Transfer"])},v=>api("/api/portal/payment/"+b.id,v)),"primary");if(b.canCancel)btn("Cancel booking",a,()=>setupDialog("Cancel reservation","Cancel reservation",p=>el("p","Release the seat for reservation #"+b.id+"?",p),()=>api("/api/my-bookings/"+b.id+"/cancel",{})));if(b.ticketId)btn("View ticket",a,()=>{setupDialog("Electronic ticket #"+b.ticketId,"Close",p=>{[b.airline,b.from+" → "+b.to,date(b.departure),b.cabin+" · Seat "+b.seat,"Reservation "+b.id,"Payment "+b.paymentStatus].forEach(t=>el("p",t,p));btn("Print ticket",p,()=>window.print())},async()=>{})})})}
async function admin(){const data=await api("/api/portal/admin");const stats=el("div",null,content,"grid");[["Flights",flights.length],["Pending bookings",data.bookings.filter(b=>b.status==="Pending").length],["Pending payments",data.bookings.filter(b=>b.payment==="Pending").length],["Issued tickets",data.bookings.filter(b=>b.ticket).length]].forEach(([label,n])=>{const c=el("div",null,stats,"stat");el("strong",n,c);el("span",label,c)});const panel=el("div",null,content,"panel");el("h2","Reservation and payment queue",panel);table(panel,["Booking","Passenger","Flight","Cabin","Seat","Status","Payment","Ticket","Action"],data.bookings.map(b=>{const a=el("div",null,null,"actions");if(!b.ticket&&b.status!=="Cancelled"&&["Pending","Paid"].includes(b.payment))btn("Confirm & issue",a,()=>setupDialog("Confirm reservation #"+b.id,"Confirm payment & issue ticket",p=>{el("p","Review the payment "+money(b.amount)+" and assign the seat.",p);const seat=field(p,"Seat number","seat",null,b.requestedSeat||"");seat.pattern="[1-9][0-9]{0,3}[A-F]"},v=>api("/api/portal/confirm/"+b.id,v)),"primary");return ["#"+b.id,b.name,"#"+b.flight,b.cabin,b.seat||b.requestedSeat,b.status,b.payment?b.payment+" · "+money(b.amount):"Not submitted",b.ticket||"—",a]}));const manage=el("div",null,content,"panel");el("h2","Manage airline records",manage);const actions=el("div",null,manage,"actions");["Flight","Aircraft","Airline","Airport","Passenger","Booking","Ticket","Payment","Employee"].forEach(t=>link(t+" ↗","/dashboard#"+t,actions));link("Account & sign-in history ↗","/dashboard?admin=1",actions);const employee=el("div",null,content,"panel");el("h2","Employee accounts",employee);table(employee,["Employee","Email","Job","Portal access"],data.employees.map(e=>{const a=btn(e[4]?"Reset password":"Create account",null,()=>setupDialog("Employee portal · "+e[1],"Save employee access",p=>{const input=field(p,"Password","password");input.type="password";input.minLength=8},v=>api("/api/portal/employee/"+e[0],v)));return [e[1],e[2],e[3],a]}))}
const menus={
  passenger:[["Find flights","✈"],["My bookings","▤"],["Weather","☀"]],
  guest:[["Find flights","✈"],["Weather","☀"]],
  employee:[["Flight schedule","✈"],["Weather","☀"]],
  admin:[["Operations","◈"],["Flight schedule","✈"],["Weather","☀"]]
};
const roleNames={passenger:"Passenger portal",guest:"Air travel",employee:"Employee portal",admin:"Administrator portal"};
const descriptions={
  "Find flights":"Search routes, compare Economy and Business fares, and plan your trip.",
  "My bookings":"Your personal reservations, payment status and electronic tickets.",
  "Weather":"Current weather and forecasts for your destination.",
  "Operations":"Monitor reservations, payments, tickets and airline operations.",
  "Flight schedule":"Review flight schedules, cabin availability and operational notices."
};
async function render(){
  const v=++version;
  content.replaceChildren(el("p","Loading…"));
  try{
    flights=await api("/api/portal/flights");if(v!==version)return;
    content.replaceChildren();
    $("nav").querySelectorAll("button").forEach(b=>{
      const active=b.dataset.section===section;
      b.classList.toggle("active",active);
      if(active)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");
    });
    $("title").textContent=section;
    $("subtitle").textContent=descriptions[section];
    if(section==="My bookings")await bookings();
    else if(section==="Operations")await admin();
    else if(section==="Weather")weatherPage();
    else listFlights();
  }catch(e){if(v===version)notice(e.message,true)}
}
$("close").onclick=()=>$("dialog").close();
$("refresh").onclick=()=>render();
$("assistant").onclick=travelAssistant;
$("logout").onclick=async()=>{
  if(account.role==="guest"){location.href="/login";return;}
  await api("/api/auth/logout",{});location.href="/login";
};
(async()=>{
  try{
    ({account}=await api("/api/access"));
    if(!account){
      if(location.pathname!=="/flights"){location.href="/login";return;}
      account={role:"guest"};
    }
    document.body.className="portal-"+account.role;
    document.title="AeroDesk | "+roleNames[account.role];
    $("role").textContent=roleNames[account.role];
    $("brand-description").textContent=roleNames[account.role];
    if(account.role==="guest"){
      $("profile").textContent="Welcome, traveller";
      $("logout").textContent="Sign in";
    }else{
      el("strong",account.name||"Administrator",$("profile"));
      el("small",account.email,$("profile"));
    }
    section=menus[account.role][0][0];
    menus[account.role].forEach(([name,icon])=>{
      const b=btn(null,$("nav"),()=>{section=name;notice("");render()});
      b.dataset.section=name;el("span",icon,b,"nav-icon");el("span",name,b);
    });
    if(account.role==="admin"){
      el("div","Management",$("nav"),"nav-group");
      [["Flight records","Flight"],["Bookings","Booking"],["Tickets","Ticket"],["Payments","Payment"],["Airlines","Airline"],["Airports","Airport"],["Aircraft","Aircraft"],["Passengers","Passenger"],["Employees","Employee"]].forEach(([name,key])=>link(name,"/dashboard#"+key,$("nav")));
      link("Account & sign-in history","/dashboard?admin=1",$("nav"));
    }
    await render();
  }catch(e){notice(e.message,true)}
})();
