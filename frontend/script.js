"use strict";
const API = "http://127.0.0.1:5000";
const $ = id => document.getElementById(id);
const params = x => new URLSearchParams(x).toString();
let profiles = [], lists = [], activeId = localStorage.getItem("rewindProfile") || "";
let currentPage = "discover", songsById = new Map();
function element(tag, content, cls){const el=document.createElement(tag); if(content!=null) el.textContent=String(content); if(cls)el.className=cls;return el;}
function message(text, bad=false){$("message").textContent=text;$("message").classList.toggle("error",bad);}
async function api(path, method="GET", body){
  const r=await fetch(API+path,{method,...(body!==undefined?{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{})});
  const data=await r.json(); if(!r.ok)throw new Error(data.error||("API error "+r.status));return data;
}
async function act(fn){try{await fn();}catch(e){message(e.message,true);}}
function user(){if(!activeId)throw new Error("Select or create a profile first.");return activeId;}
function button(label,fn){let b=element("button",label);b.type="button";b.addEventListener("click",()=>act(fn));return b;}
function empty(target,text){target.replaceChildren(element("p",text,"muted"));}
function form(id,fn){$(id).addEventListener("submit",e=>{e.preventDefault();act(fn);});}
function refreshProfile(){const sel=$("users");sel.replaceChildren(new Option("Select a user",""));for(const u of profiles)sel.add(new Option(u.display_name||u.email,u.user_id));if(!profiles.some(u=>u.user_id===activeId))activeId="";sel.value=activeId;const p=profiles.find(u=>u.user_id===activeId);$("rename").value=p?.display_name||"";}
async function loadProfiles(){profiles=await api("/users"); refreshProfile();}
function trackCard(s,mode="discover"){
  if(!s)return element("p","Track information unavailable.","muted");
  songsById.set(s.track_id,s);
  const card=element("article",null,"track"), title=element("div",null,"track-title"); title.append(element("strong",s.track_name||s.track_id),element("small",[s.artists,s.track_genre,s.popularity!=null?"Popularity "+s.popularity:null,s.similarity!=null?"Similarity "+s.similarity:null].filter(Boolean).join(" · ")));
  const actions=element("div",null,"track-actions");
  actions.append(button("Recommend",async()=>{showPage("discover");$("recHeading").textContent="Similar to "+(s.track_name||s.track_id);renderTracks($("recommendations"),await api("/recommend?"+params({track_id:s.track_id})));$("recHeading").scrollIntoView({behavior:"smooth"});}));
  if(mode==="favorite")actions.append(button("Remove favorite",async()=>{await api("/favorites?"+params({user_id:user(),track_id:s.track_id}),"DELETE");await Promise.all([loadLibrary(),loadProfiles()]);message("Favorite removed.");}));
  else actions.append(button("Favorite",async()=>{await api("/favorites","POST",{user_id:user(),track_id:s.track_id});await loadProfiles();message("Added to favorites.");}));
  actions.append(button("Log listen",async()=>{await api("/history","POST",{user_id:user(),track_id:s.track_id});message("Listening event recorded. No audio is played.");}));
  actions.append(button("Add to playlist",async()=>{user();lists=await api("/playlists?"+params({user_id:activeId}));if(!lists.length)throw new Error("Create a playlist under My library first.");const picker=element("select");picker.setAttribute("aria-label","Choose playlist");for(const p of lists)picker.add(new Option(p.playlist_name,p.playlist_id));const add=button("Add",async()=>{await api("/playlists/"+encodeURIComponent(picker.value)+"/songs","PATCH",{track_id:s.track_id,action:"add"});picker.remove();add.remove();message("Added to playlist.");});actions.append(picker,add);}));
  card.append(title,actions);return card;
}
function renderTracks(target, items, mode){target.replaceChildren();if(!items.length){empty(target,"No tracks found.");return;}items.forEach(s=>target.append(trackCard(s,mode)));}
async function browse(){ $("catalogHeading").textContent="Explore tracks";renderTracks($("catalog"),await api("/songs"));}
form("search",async()=>{const q=$("query").value.trim();if(!q)return browse();$("catalogHeading").textContent="Search results for "+q; renderTracks($("catalog"),await api("/search?"+params({q})));});
$("browse").addEventListener("click",()=>act(browse));
function showPage(id){currentPage=id;document.querySelectorAll(".page").forEach(p=>p.hidden=p.id!==id);document.querySelectorAll("[data-page]").forEach(b=>b.classList.toggle("active",b.dataset.page===id));}
document.querySelectorAll("[data-page]").forEach(b=>b.addEventListener("click",()=>{showPage(b.dataset.page);if(currentPage==="library")act(loadLibrary);if(currentPage==="analytics")act(loadViews);}));
$("users").addEventListener("change",()=>{activeId=$("users").value;localStorage.setItem("rewindProfile",activeId);refreshProfile();if(currentPage==="library")act(loadLibrary);});
form("createUser",async()=>{let p=await api("/users","POST",{display_name:$("name").value,email:$("email").value});activeId=p.user_id;localStorage.setItem("rewindProfile",activeId);await loadProfiles();$("createUser").reset();message("Profile created.");});
form("renameUser",async()=>{const p=profiles.find(x=>x.user_id===user());if(!p)throw new Error("Refresh the profiles.");try{await api("/users/"+encodeURIComponent(p.user_id),"PATCH",{display_name:$("rename").value,version:p.version});message("Profile updated.");}finally{await loadProfiles();}});
form("newPlaylist",async()=>{await api("/playlists","POST",{user_id:user(),playlist_name:$("playlistName").value});$("newPlaylist").reset();await loadLibrary();message("Playlist created.");});
async function loadLibrary(){
 if(!activeId){["playlists","favorites","history"].forEach(id=>empty($(id),"Select a profile."));return;}
 const uid=activeId, q=params({user_id:uid}); const [p,f,h]=await Promise.all([api("/playlists?"+q),api("/favorites?"+q),api("/history?"+q)]); if(uid!==activeId)return;
 lists=p;const out=$("playlists");out.replaceChildren();if(!p.length)empty(out,"No playlists yet.");
 for(const pl of p){const box=element("div",null,"listbox"), top=element("div",null,"row");top.append(element("strong",pl.playlist_name),button("Delete playlist",async()=>{if(!confirm("Delete this playlist?"))return;await api("/playlists/"+encodeURIComponent(pl.playlist_id),"DELETE");await loadLibrary();}));box.append(top);for(const tid of pl.songs||[]){const row=element("div",null,"row"); row.append(element("span",songsById.get(tid)?.track_name||tid),button("Remove",async()=>{await api("/playlists/"+encodeURIComponent(pl.playlist_id)+"/songs","PATCH",{track_id:tid,action:"remove"});await loadLibrary();}));box.append(row);}if(!(pl.songs||[]).length)box.append(element("p","Empty playlist. Add tracks from Discover.","muted"));out.append(box);}
 renderTracks($("favorites"),f.map(x=>x.song||{track_id:x.track_id}),"favorite");renderTracks($("history"),h.map(x=>x.song||{track_id:x.track_id}),"history");
}
function table(target,records,keys){target.replaceChildren();if(!records.length){empty(target,"No records.");return;}const wrap=element("div",null,"tablewrap"), t=element("table"), head=element("thead"), tr=element("tr");keys.forEach(k=>tr.append(element("th",k)));head.append(tr);const body=element("tbody");for(const r of records){let row=element("tr");for(const k of keys){const v=r[k];row.append(element("td",v==null?"—":typeof v==="object"?JSON.stringify(v):v));}body.append(row);}t.append(head,body);wrap.append(t);target.append(wrap);}
async function loadViews(){for(const [path,id,keys] of [["popular-songs","popular",["track_name","artists","track_genre","popularity"]],["genre-stats","genres",["_id","totalSongs","averagePopularity"]],["playlist-songs","joined",null]]){try{const r=await api("/views/"+path);table($(id),r,keys||Object.keys(r[0]||{}));}catch(e){empty($(id),e.message);}}}
$("refreshViews").addEventListener("click",()=>act(loadViews));
(async()=>{try{await api("/");$("connection").textContent="API connected";await Promise.all([loadProfiles(),browse()]);}catch(e){$("connection").textContent="API offline";message("Start the Flask backend on port 5000 and connect MongoDB. "+e.message,true);}})();
