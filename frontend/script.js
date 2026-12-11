/* =====================================================================
   script.js  -  shared by index.html and login.html
   >>> CHANGE THIS if your backend runs somewhere else <<<
   ===================================================================== */
const API_BASE = 'http://127.0.0.1:5000';

/* ================= Helpers ================= */
const TOKEN_KEY = 'farmer_token';
const EMAIL_KEY = 'farmer_email';
const GUEST_KEY = 'farmer_guest';

/* "Keep me logged in" ticked  -> token in localStorage   (survives closing the browser)
   unticked                    -> token in sessionStorage (gone when the browser closes) */
function getToken(){
  try{ return localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY); }catch(e){ return null; }
}
function clearSession(){
  try{ localStorage.removeItem(TOKEN_KEY); sessionStorage.removeItem(TOKEN_KEY); }catch(e){}
}
function saveSession(token, remember){
  try{
    clearSession();
    (remember ? localStorage : sessionStorage).setItem(TOKEN_KEY, token);
    sessionStorage.removeItem(GUEST_KEY);
  }catch(e){}
}
function rememberEmail(email, remember){
  try{ if(remember) localStorage.setItem(EMAIL_KEY, email); else localStorage.removeItem(EMAIL_KEY); }catch(e){}
}
function isGuest(){ try{ return sessionStorage.getItem(GUEST_KEY) === '1'; }catch(e){ return false; } }

/* page navigation in one place (window.__navigate is only a hook for automated tests) */
function goTo(url){ (window.__navigate || (u => { location.href = u; }))(url); }

/* escape text before putting it in innerHTML (names etc. come from users) */
function esc(v){
  return String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

/* one place that talks to Flask: adds the login token, parses JSON, throws readable errors */
async function apiFetch(path, {method='GET', body=null, form=null} = {}){
  const headers = {};
  const token = getToken();
  if(token) headers['Authorization'] = 'Bearer ' + token;
  let payload;
  if(form){ payload = form; }
  else if(body){ headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  let res;
  try{
    res = await fetch(API_BASE + path, {method, headers, body: payload});
  }catch(e){
    const err = new Error('Cannot reach the server. Is the backend running? (cd backend → python app.py)');
    err.network = true; throw err;
  }
  const data = await res.json().catch(()=>({}));
  if(!res.ok){
    const err = new Error(data.error || ('Server error ' + res.status));
    err.status = res.status; throw err;
  }
  return data;
}

/* ================= State ================= */
let currentUser = null;
let farmProfile = {crop:"Tomato", stage:"Vegetative", size:1.2, soil:"Loamy"};
let lastDiagnosis = null;

/* ================= Nav ================= */
function setView(name){
  document.querySelectorAll('.view').forEach(v=>v.classList.remove('active'));
  document.getElementById('view-'+name).classList.add('active');
  document.querySelectorAll('#mainNav button').forEach(b=>b.classList.toggle('active', b.dataset.view===name));
  if(name==='dashboard'){ renderDashboard(); loadHistory(); }
  if(name==='market') renderMarket();
  if(name==='schemes') renderSchemes();
  window.scrollTo({top:0,behavior:'smooth'});
}
document.querySelectorAll('#mainNav button').forEach(b=>b.addEventListener('click', ()=>setView(b.dataset.view)));

/* ================= Auth (Flask + SQLite) ================= */
/* --- used by login.html --- */
function authTab(which){
  document.getElementById('tabLogin').classList.toggle('active', which==='login');
  document.getElementById('tabRegister').classList.toggle('active', which==='register');
  document.getElementById('loginForm').classList.toggle('hidden', which!=='login');
  document.getElementById('registerForm').classList.toggle('hidden', which!=='register');
  document.getElementById('authMsg').innerHTML='';
}
function showAuthMsg(msg){ document.getElementById('authMsg').innerHTML = '<div class="msg-error">' + esc(msg) + '</div>'; }

async function doLogin(e){
  e.preventDefault();
  const btn = e.target.querySelector('button[type=submit]'); btn.disabled = true;
  try{
    const email = document.getElementById('loginEmail').value.trim();
    const remember = document.getElementById('loginRemember').checked;
    const data = await apiFetch('/api/login', {method:'POST', body:{
      email, password: document.getElementById('loginPass').value, remember
    }});
    saveSession(data.token, remember);
    rememberEmail(email, remember);
    goTo('index.html?view=dashboard');
  }catch(err){ showAuthMsg(err.message); btn.disabled = false; }
  return false;
}
async function doRegister(e){
  e.preventDefault();
  const btn = e.target.querySelector('button[type=submit]'); btn.disabled = true;
  try{
    const email = document.getElementById('regEmail').value.trim();
    const remember = document.getElementById('regRemember').checked;
    const data = await apiFetch('/api/register', {method:'POST', body:{
      name: document.getElementById('regName').value.trim(),
      email,
      password: document.getElementById('regPass').value,
      location: document.getElementById('regLocation').value.trim(),
      remember
    }});
    saveSession(data.token, remember);
    rememberEmail(email, remember);
    goTo('index.html?view=dashboard');
  }catch(err){ showAuthMsg(err.message); btn.disabled = false; }
  return false;
}

function togglePass(id, link){
  const el = document.getElementById(id);
  el.type = el.type === 'password' ? 'text' : 'password';
  link.textContent = el.type === 'password' ? 'Show password' : 'Hide password';
}
function initLoginPage(){
  try{ const saved = localStorage.getItem(EMAIL_KEY); if(saved) document.getElementById('loginEmail').value = saved; }catch(e){}
  const q = new URLSearchParams(location.search);
  if(q.get('expired')) showAuthMsg('Your session ended. Please log in again.');
  if(getToken()){            // already logged in on this device -> skip the form
    apiFetch('/api/me').then(()=>goTo('index.html?view=dashboard'))
                       .catch(err=>{ if(err.status === 401) clearSession(); });
  }
}

/* --- used by index.html --- */
function logout(){
  clearSession();
  try{ sessionStorage.removeItem(GUEST_KEY); }catch(e){}
  goTo('login.html');
}

function applyUser(user, profile){
  currentUser = user;
  const first = (user.name || 'Farmer').split(' ')[0];
  document.getElementById('navAuth').innerHTML =
    `<div style="display:flex;align-items:center;gap:10px;">
       <div class="profile-chip"><div class="avatar">${esc(first.charAt(0).toUpperCase())}</div>${esc(first)}</div>
       <button class="btn btn-outline" style="padding:8px 14px;font-size:13px;border-color:var(--line);color:var(--canopy);" onclick="logout()">Log out</button>
     </div>`;
  const city = (user.location || '').split(',')[0].trim();
  if(city) document.getElementById('weatherLoc').value = city;
  if(profile){
    farmProfile = {crop: profile.crop, stage: profile.stage, size: profile.size, soil: profile.soil};
    const set = (id, v) => { const el = document.getElementById(id); if(el) el.value = v; };
    set('farmCrop', farmProfile.crop);  set('farmStage', farmProfile.stage);
    set('farmSize', farmProfile.size);  set('farmSoil', farmProfile.soil);
    set('fertCrop', farmProfile.crop);  set('fertStage', farmProfile.stage);
    set('schemeSize', farmProfile.size);
  }
  renderDashboard();
}

async function initSession(){
  if(getToken()){
    try{
      const {user, profile} = await apiFetch('/api/me');
      applyUser(user, profile);
      loadHistory();
    }catch(err){
      if(err.status === 401){                    // token expired or invalid
        clearSession();
        if(!isGuest()){ goTo('login.html?expired=1'); return; }
      }
    }
  }
  const v = new URLSearchParams(location.search).get('view');
  if(v && document.getElementById('view-' + v)) setView(v);
}

async function loadHistory(){
  const box = document.getElementById('historyList');
  if(!box) return;
  if(!getToken()){
    box.innerHTML = 'Log in to save your scans and see your history here. <a href="login.html" style="color:var(--sky);font-weight:600;">Log in →</a>';
    return;
  }
  try{
    const {scans} = await apiFetch('/api/history');
    if(!scans.length){ box.textContent = 'No scans saved yet — run a disease scan and it will appear here.'; return; }
    box.innerHTML = scans.map(s => `
      <div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:10px 0;border-bottom:1px solid var(--line);">
        <div><span class="tag ${s.is_healthy?'tag-good':'tag-bad'}" style="margin-right:8px;">${s.is_healthy?'Healthy':'Disease'}</span><strong>${esc(s.crop)}</strong> — ${esc(s.disease)}</div>
        <div class="mono">${esc(s.confidence)}% · ${esc(new Date(s.created_at).toLocaleString())}</div>
      </div>`).join('');
    if(!lastDiagnosis){
      const s = scans[0];
      lastDiagnosis = {crop:s.crop, disease:s.disease, confidence:s.confidence, treatment:s.treatment};
      renderDashboard();
    }
  }catch(err){
    box.textContent = 'Could not load history: ' + err.message;
  }
}

/* ================= Dashboard ================= */
function saveFarmProfile(){
  farmProfile = {
    crop: document.getElementById('farmCrop').value,
    stage: document.getElementById('farmStage').value,
    size: parseFloat(document.getElementById('farmSize').value)||0,
    soil: document.getElementById('farmSoil').value
  };
  document.getElementById('fertCrop').value = farmProfile.crop;
  document.getElementById('fertStage').value = farmProfile.stage;
  document.getElementById('schemeSize').value = farmProfile.size;
  const note = document.getElementById('profileSaved');
  if(getToken()){
    apiFetch('/api/profile', {method:'PUT', body:farmProfile})
      .then(()=>{ note.textContent = 'Profile saved to your account ✓'; })
      .catch(e=>{ note.textContent = 'Could not save: ' + e.message; });
  }else{
    note.textContent = 'Applied for this session — log in to save it to your account.';
  }
  setTimeout(()=>note.textContent='',3500);
  renderDashboard();
}
function renderDashboard(){
  document.getElementById('dashGreeting').textContent = 'Welcome back' + (currentUser? ', '+currentUser.name.split(' ')[0]:'');
  document.getElementById('dashLocation').textContent = '📍 ' + (currentUser?.location || farmProfile.soil+' soil farm');
  document.getElementById('kpiDisease').textContent = lastDiagnosis ? `${lastDiagnosis.crop} — ${lastDiagnosis.disease}` : 'No scan yet';
  document.getElementById('kpiWeather').textContent = window._lastWeatherAlert || 'Not checked yet';
  document.getElementById('kpiMarket').textContent = 'Tap Market tab';
  document.getElementById('kpiSchemes').textContent = matchSchemes(farmProfile.size, document.getElementById('schemeCategory')?.value||'Small / marginal').length + ' matched';
  updateDecisionEngine();
}
function updateDecisionEngine(){
  const el = document.getElementById('decisionEngineOut');
  if(!lastDiagnosis){ return; }
  const risk = window._lastWeatherAlert && window._lastWeatherAlert.includes('risk');
  el.innerHTML = `
    <div class="tag ${lastDiagnosis.confidence>70?'tag-good':'tag-warn'}" style="margin-bottom:10px;">${lastDiagnosis.crop} · ${lastDiagnosis.disease}</div>
    <p style="margin:0 0 8px;"><strong>Treatment:</strong> ${lastDiagnosis.treatment}</p>
    ${risk? `<p style="margin:0 0 8px;color:var(--danger);"><strong>Weather flag:</strong> ${window._lastWeatherAlert} — treat and monitor promptly.</p>`:''}
    <p style="margin:0;">Sync fertilizer plan and check matched government schemes for input-cost support.</p>
  `;
}

/* ================= Disease detection ================= */
const dropZone = document.getElementById('fileInput');
document.getElementById('dropZone')?.addEventListener('dragover', e=>{e.preventDefault(); e.currentTarget.classList.add('drag');});
document.getElementById('dropZone')?.addEventListener('dragleave', e=>e.currentTarget.classList.remove('drag'));
document.getElementById('dropZone')?.addEventListener('drop', e=>{
  e.preventDefault(); e.currentTarget.classList.remove('drag');
  if(e.dataTransfer.files.length) handleImage(e.dataTransfer.files[0]);
});
document.getElementById('fileInput')?.addEventListener('change', e=>{
  if(e.target.files.length) handleImage(e.target.files[0]);
});
let currentImageData = null;
let currentFile = null;
function handleImage(file){
  currentFile = file;
  const reader = new FileReader();
  reader.onload = ev=>{
    document.getElementById('previewArea').innerHTML = `<div class="preview-wrap"><img src="${ev.target.result}" id="previewImg"></div>`;
    document.getElementById('analyzeBtn').classList.remove('hidden');
    document.getElementById('resultBody').classList.add('hidden');
    document.getElementById('resultEmpty').classList.remove('hidden');
    document.getElementById('resultEmpty').textContent = 'Image loaded. Click "Run AI analysis" to classify.';
    currentImageData = ev.target.result;
  };
  reader.readAsDataURL(file);
}

const DISEASE_KB = [
  {match:'healthy', crop:'Tomato', disease:'Healthy', treatment:'No treatment needed. Continue routine monitoring and balanced NPK feeding.'},
  {match:'blight', crop:'Tomato', disease:'Early Blight', treatment:'Remove infected lower leaves, apply a copper-based or chlorothalonil fungicide, improve air circulation, avoid overhead watering.'},
  {match:'rust', crop:'Wheat', disease:'Leaf Rust', treatment:'Apply a triazole fungicide (e.g. propiconazole) at first sign, use rust-resistant seed varieties next season.'},
  {match:'lateblight', crop:'Potato', disease:'Late Blight', treatment:'Apply metalaxyl or mancozeb-based fungicide immediately, destroy severely infected plants, avoid irrigation in the evening.'},
  {match:'bacterial', crop:'Rice', disease:'Bacterial Leaf Blight', treatment:'Use copper-based bactericide, drain standing water temporarily, avoid excess nitrogen application.'},
  {match:'commonrust', crop:'Maize', disease:'Common Rust', treatment:'Apply a strobilurin fungicide, rotate crops next season, monitor humidity closely.'}
];

function analyzeImageFeatures(img){
  const canvas = document.createElement('canvas');
  const size = 96;
  canvas.width=size; canvas.height=size;
  const ctx = canvas.getContext('2d');
  ctx.drawImage(img,0,0,size,size);
  const data = ctx.getImageData(0,0,size,size).data;
  let green=0, brown=0, yellow=0, dark=0, total=size*size;
  let lumVals=[];
  for(let i=0;i<data.length;i+=4){
    const r=data[i], g=data[i+1], b=data[i+2];
    const lum = 0.299*r+0.587*g+0.114*b;
    lumVals.push(lum);
    if(g>r && g>b && g>60) green++;
    else if(r>100 && g>60 && b<70 && r>g) brown++;
    else if(r>150 && g>130 && b<110) yellow++;
    else if(lum<60) dark++;
  }
  const mean = lumVals.reduce((a,b)=>a+b,0)/lumVals.length;
  const variance = lumVals.reduce((a,b)=>a+(b-mean)*(b-mean),0)/lumVals.length;
  return {
    greenRatio:green/total, brownRatio:brown/total, yellowRatio:yellow/total, darkRatio:dark/total,
    variance: variance
  };
}

/* ---- Disease prediction via Flask ---- */
async function predictWithServer(file){
  const fd = new FormData();
  fd.append('image', file);
  try{
    return await apiFetch('/api/predict', {method:'POST', form: fd});
  }catch(err){
    err.canFallback = !!err.network || err.status === 503 || (err.status >= 500);
    throw err;
  }
}

/* Offline fallback: the old colour-feature heuristic (NOT a real diagnosis) */
function demoPredict(img){
  const f = analyzeImageFeatures(img);
  let pick, confidence;
  if(f.brownRatio > 0.16 && f.darkRatio > 0.05){ pick = DISEASE_KB.find(d=>d.match==='lateblight'); confidence = 68 + Math.min(20, f.brownRatio*60); }
  else if(f.yellowRatio > 0.22 && f.variance > 900){ pick = DISEASE_KB.find(d=>d.match==='rust'); confidence = 62 + Math.min(22, f.yellowRatio*50); }
  else if(f.brownRatio > 0.10){ pick = DISEASE_KB.find(d=>d.match==='blight'); confidence = 60 + Math.min(25, f.brownRatio*80); }
  else if(f.darkRatio > 0.12){ pick = DISEASE_KB.find(d=>d.match==='bacterial'); confidence = 55 + Math.min(20, f.darkRatio*70); }
  else if(f.greenRatio > 0.55 && f.variance < 700){ pick = DISEASE_KB.find(d=>d.match==='healthy'); confidence = 78 + Math.min(18, f.greenRatio*20); }
  else { pick = DISEASE_KB.find(d=>d.match==='blight'); confidence = 42 + Math.random()*15; }
  return {
    crop: pick.crop, disease: pick.disease, confidence: Math.min(96, Math.round(confidence)),
    is_healthy: pick.match==='healthy', treatment: pick.treatment,
    low_confidence: confidence < 55, top3: [], model_version: 'browser-demo-heuristic'
  };
}

function showDiagnosis(r, notice){
  lastDiagnosis = {crop: r.crop, disease: r.disease, confidence: r.confidence, treatment: r.treatment};
  const conf = r.confidence;
  document.getElementById('resultEmpty').classList.add('hidden');
  document.getElementById('resultBody').classList.remove('hidden');
  document.getElementById('resCrop').textContent = r.crop;
  document.getElementById('resDisease').textContent = r.disease;
  document.getElementById('resConfNum').textContent = conf + '%';
  const bar = document.getElementById('resConfBar');
  bar.style.width = conf + '%';
  bar.style.background = conf>70 ? 'var(--good)' : conf>50 ? 'var(--wheat)' : 'var(--danger)';
  const tag = document.getElementById('resTag');
  tag.textContent = r.is_healthy ? 'Healthy' : 'Disease detected';
  tag.className = 'tag ' + (r.is_healthy ? 'tag-good' : 'tag-bad');
  document.getElementById('resTreatment').textContent = r.treatment;
  document.getElementById('resModelVersion').textContent = r.model_version || '—';
  document.getElementById('lowConfWarning').classList.toggle('hidden', !r.low_confidence);

  const n = document.getElementById('modelNotice');
  n.textContent = notice || '';
  n.classList.toggle('hidden', !notice);

  const top = document.getElementById('resTop3');
  top.innerHTML = (r.top3 && r.top3.length > 1)
    ? '<div style="margin-bottom:4px;">OTHER POSSIBILITIES</div>' +
      r.top3.slice(1).map(t=>`<div class="mono">${t.crop} — ${t.disease} · ${t.confidence}%</div>`).join('')
    : '';

  document.getElementById('fertDisease').value = r.is_healthy ? '' : r.disease;
  const known = Array.from(document.getElementById('farmCrop').options).map(o=>o.value);
  if(known.includes(r.crop)){
    document.getElementById('farmCrop').value = r.crop;
    document.getElementById('fertCrop').value = r.crop;
    farmProfile.crop = r.crop;
  }
  renderDashboard();
}

async function runDiseaseAnalysis(){
  const btn = document.getElementById('analyzeBtn');
  btn.innerHTML = '<span class="spinner"></span> Analyzing…';
  btn.disabled = true;
  try{
    const r = await predictWithServer(currentFile);
    showDiagnosis(r, '');
    if(r.saved) loadHistory();
  }catch(err){
    if(err.canFallback){
      const r = demoPredict(document.getElementById('previewImg'));
      showDiagnosis(r, err.message + ' Showing a rough colour-based DEMO estimate instead — this is not a real diagnosis. Start the Flask backend (python app.py) and make sure the model is trained.');
    }else{
      document.getElementById('resultEmpty').classList.remove('hidden');
      document.getElementById('resultBody').classList.add('hidden');
      document.getElementById('resultEmpty').innerHTML = '<div class="msg-error">' + err.message + '</div>';
    }
  }finally{
    btn.innerHTML = 'Run AI analysis'; btn.disabled = false;
  }
}

/* Show whether the backend model is online */
async function checkBackend(){
  const badge = document.getElementById('modelBadge');
  try{
    const h = await (await fetch(API_BASE + '/api/health')).json();
    if(h.model_loaded){ badge.textContent = 'AI model online · ' + h.model_version; badge.className = 'tag tag-good'; }
    else { badge.textContent = 'Server up · model not trained yet'; badge.className = 'tag tag-warn'; }
  }catch(e){
    badge.textContent = 'Backend offline · demo mode'; badge.className = 'tag tag-warn';
  }
}

/* ================= Fertilizer engine ================= */
const CROP_BASELINE = {
  Tomato:{N:120,P:60,K:60}, Potato:{N:150,P:80,K:120}, Wheat:{N:120,P:60,K:40},
  Rice:{N:100,P:50,K:50}, Cotton:{N:100,P:50,K:50}, Maize:{N:150,P:75,K:60}, Grape:{N:80,P:40,K:120}
};
const STAGE_FACTOR = {Seedling:0.3, Vegetative:0.6, Flowering:0.85, Fruiting:1.0, Maturity:0.4};

function runFertilizerEngine(){
  const crop=document.getElementById('fertCrop').value;
  const stage=document.getElementById('fertStage').value;
  const ph=parseFloat(document.getElementById('fertPh').value);
  const disease=document.getElementById('fertDisease').value.trim();
  const N=parseFloat(document.getElementById('fertN').value)||0;
  const P=parseFloat(document.getElementById('fertP').value)||0;
  const K=parseFloat(document.getElementById('fertK').value)||0;

  const base = CROP_BASELINE[crop];
  const factor = STAGE_FACTOR[stage] ?? 0.6;
  const needN = Math.round(base.N*factor - N);
  const needP = Math.round(base.P*factor - P);
  const needK = Math.round(base.K*factor - K);

  let notes = [];
  if(ph<6.0) notes.push('Soil is acidic (pH < 6.0) — consider agricultural lime before top-dressing fertilizer.');
  if(ph>7.5) notes.push('Soil is alkaline (pH > 7.5) — phosphorus uptake may be reduced; consider a foliar micronutrient spray.');
  if(disease.toLowerCase().includes('blight') || disease.toLowerCase().includes('rust')){
    notes.push('Reduce excess nitrogen while disease is active — high N can encourage soft, disease-prone new growth.');
  }
  if(needK>0 && (disease||'').length){
    notes.push('Adequate potassium improves disease resistance — prioritise the K top-up below.');
  }

  const fmt=(v,label)=> v>0 ? `<li>Apply <strong>${v} kg/ha</strong> additional ${label}</li>` : `<li>${label} levels are already adequate for this stage — no top-up needed</li>`;

  document.getElementById('fertOut').innerHTML = `
    <div class="tag tag-info" style="margin-bottom:10px;">${crop} · ${stage} stage</div>
    <ul style="padding-left:18px; margin:0 0 14px; font-size:14px; line-height:1.7;">
      ${fmt(needN,'Nitrogen (as Urea/DAP blend)')}
      ${fmt(needP,'Phosphorus (as SSP/DAP)')}
      ${fmt(needK,'Potassium (as MOP)')}
    </ul>
    ${notes.length? `<div class="divider" style="margin:14px 0;"></div><div class="small" style="line-height:1.7;">${notes.map(n=>'⚠ '+n).join('<br>')}</div>`:''}
    <p class="small" style="margin-top:14px;color:#5B6350;">This is decision support based on generic crop-stage baselines, not a certified agronomic prescription. Validate against local Soil Health Card data before large-scale application.</p>
  `;
}

/* ================= Weather ================= */
async function fetchWeather(){
  const loc = document.getElementById('weatherLoc').value.trim();
  const status = document.getElementById('weatherStatus');
  const out = document.getElementById('weatherOut');
  if(!loc){ status.textContent='Enter a location first.'; return; }
  status.textContent = 'Looking up "'+loc+'"…';
  out.innerHTML='';
  try{
    const geoRes = await fetch(`https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(loc)}&count=1`);
    const geo = await geoRes.json();
    if(!geo.results || !geo.results.length){ status.textContent='Location not found — try a nearby major town.'; return; }
    const {latitude, longitude, name, country} = geo.results[0];
    const wxRes = await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${latitude}&longitude=${longitude}&current=temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,relative_humidity_2m_max&timezone=auto&forecast_days=5`);
    const wx = await wxRes.json();
    status.textContent = `Forecast source: Open-Meteo · fetched just now`;
    renderWeather(wx, `${name}, ${country}`);
  }catch(err){
    status.textContent = 'Could not reach the weather service from this browser (check your internet connection). Live weather requires network access when the page is actually deployed.';
  }
}
function renderWeather(wx, placeName){
  const cur = wx.current;
  const humidity = cur.relative_humidity_2m;
  const rainProb = wx.daily.precipitation_probability_max[0];
  let alert = null;
  if(humidity>80 && rainProb>50) alert = '⚠ High fungal-disease risk — humidity & rain both elevated';
  else if(rainProb>70) alert = '🌧 Heavy rain expected — delay fertilizer application';
  else if(humidity<30) alert = '☀ Low humidity — monitor irrigation needs';
  window._lastWeatherAlert = alert || 'Conditions normal';

  const days = wx.daily.time.map((d,i)=>({
    date:d, max:wx.daily.temperature_2m_max[i], min:wx.daily.temperature_2m_min[i], rain:wx.daily.precipitation_probability_max[i]
  }));

  document.getElementById('weatherOut').innerHTML = `
    <div class="weather-hero" style="margin-bottom:18px;">
      <div class="small" style="color:#D9E7F0;">${placeName} · updated now</div>
      <div style="display:flex; align-items:baseline; gap:10px; margin-top:6px;">
        <div class="mono" style="font-size:44px; font-weight:600;">${Math.round(cur.temperature_2m)}°C</div>
        <div class="small" style="color:#D9E7F0;">Humidity ${humidity}% · Wind ${cur.wind_speed_10m} km/h · Precip ${cur.precipitation} mm</div>
      </div>
      ${alert ? `<div class="tag tag-bad" style="margin-top:14px; background:rgba(255,255,255,0.92);">${alert}</div>` : `<div class="tag tag-good" style="margin-top:14px; background:rgba(255,255,255,0.92);">✓ No agricultural alert today</div>`}
    </div>
    <h3 style="margin-bottom:10px; font-size:16px;">5-day outlook</h3>
    <div class="forecast-row">
      ${days.map(d=>`<div class="forecast-day"><div class="small">${new Date(d.date).toLocaleDateString(undefined,{weekday:'short'})}</div><div class="mono" style="font-weight:600; margin:6px 0;">${Math.round(d.max)}° / ${Math.round(d.min)}°</div><div class="small">🌧 ${d.rain}%</div></div>`).join('')}
    </div>
  `;
  renderDashboard();
}

/* ================= Market ================= */
const MARKET_DATA = {
  Tomato:[{market:'Nashik Mandi', price:1450, unit:'₹/quintal'},{market:'Pune Market Yard', price:1620, unit:'₹/quintal'},{market:'Lasalgaon APMC', price:1380, unit:'₹/quintal'}],
  Potato:[{market:'Nashik Mandi', price:1120, unit:'₹/quintal'},{market:'Agra Mandi', price:980, unit:'₹/quintal'},{market:'Pune Market Yard', price:1050, unit:'₹/quintal'}],
  Wheat:[{market:'Indore Mandi', price:2280, unit:'₹/quintal'},{market:'Ludhiana Grain Market', price:2350, unit:'₹/quintal'},{market:'Nashik Mandi', price:2260, unit:'₹/quintal'}],
  Rice:[{market:'Karnal Mandi', price:2050, unit:'₹/quintal'},{market:'Thanjavur Market', price:1980, unit:'₹/quintal'},{market:'Nashik Mandi', price:2010, unit:'₹/quintal'}],
  Cotton:[{market:'Akola Mandi', price:7200, unit:'₹/quintal'},{market:'Guntur Market', price:7350, unit:'₹/quintal'},{market:'Rajkot APMC', price:7100, unit:'₹/quintal'}],
  Onion:[{market:'Lasalgaon APMC', price:1600, unit:'₹/quintal'},{market:'Pune Market Yard', price:1550, unit:'₹/quintal'},{market:'Nashik Mandi', price:1580, unit:'₹/quintal'}]
};
function renderMarket(){
  const crop = document.getElementById('marketCrop').value;
  const rows = MARKET_DATA[crop];
  const maxPrice = Math.max(...rows.map(r=>r.price));
  const today = new Date().toLocaleDateString();
  document.getElementById('marketTableWrap').innerHTML = `
    <table style="margin-top:16px;">
      <thead><tr><th>Market</th><th>Price</th><th>Unit</th><th>Date</th></tr></thead>
      <tbody>
        ${rows.map(r=>`<tr class="${r.price===maxPrice?'best':''}"><td>${r.market}${r.price===maxPrice?' <span class="tag tag-good" style="margin-left:6px;">Best price</span>':''}</td><td class="mono">₹${r.price.toLocaleString()}</td><td>${r.unit}</td><td class="mono">${today}</td></tr>`).join('')}
      </tbody>
    </table>
    <p class="small" style="margin-top:14px;">Demo figures only. Production build should source live prices from <span class="mono">Agmarknet</span> or <span class="mono">e-NAM</span> APIs.</p>
  `;
}

/* ================= Government schemes ================= */
const SCHEMES = [
  {name:'PM-KISAN', benefit:'₹6,000/year direct income support in 3 installments', eligibility:'All landholding farmer families (subject to exclusion criteria)', url:'https://pmkisan.gov.in', maxSize:Infinity, category:['Small / marginal','Large landholding']},
  {name:'Pradhan Mantri Fasal Bima Yojana (PMFBY)', benefit:'Crop insurance against yield loss from natural calamities, pests and disease', eligibility:'Farmers growing notified crops, including tenant/sharecroppers', url:'https://pmfby.gov.in', maxSize:Infinity, category:['Small / marginal','Large landholding','Tenant farmer']},
  {name:'Soil Health Card Scheme', benefit:'Free soil testing with crop-wise nutrient & fertilizer-dose recommendations', eligibility:'All farmers; especially useful for &lt; 2 ha holdings', url:'https://soilhealth.dac.gov.in', maxSize:Infinity, category:['Small / marginal','Large landholding','Tenant farmer']},
  {name:'Kisan Credit Card (KCC)', benefit:'Short-term credit for crop, fertilizer and input costs at subsidised interest', eligibility:'Farmers, tenant farmers, oral lessees and sharecroppers', url:'https://www.jansamarth.in', maxSize:Infinity, category:['Small / marginal','Tenant farmer']},
  {name:'PM Krishi Sinchayee Yojana (PMKSY)', benefit:'Support for micro-irrigation (drip/sprinkler) to improve water-use efficiency', eligibility:'Farmers investing in irrigation infrastructure, priority to small/marginal', url:'https://pmksy.gov.in', maxSize:4, category:['Small / marginal','Tenant farmer']},
  {name:'e-NAM (National Agriculture Market)', benefit:'Online trading platform for transparent price discovery across mandis', eligibility:'All farmers registered with a participating APMC mandi', url:'https://enam.gov.in', maxSize:Infinity, category:['Small / marginal','Large landholding','Tenant farmer']}
];
function matchSchemes(size, category){
  return SCHEMES.filter(s=> size<=s.maxSize && s.category.includes(category));
}
function renderSchemes(){
  const size = parseFloat(document.getElementById('schemeSize').value)||0;
  const category = document.getElementById('schemeCategory').value;
  const matched = matchSchemes(size, category);
  document.getElementById('schemesOut').innerHTML = matched.map(s=>`
    <div class="card scheme-card">
      <div style="display:flex; justify-content:space-between; align-items:start;">
        <h3 style="font-size:16px;">${s.name}</h3>
        <span class="tag tag-good">Matched</span>
      </div>
      <p class="small" style="margin:8px 0;"><strong>Benefit:</strong> ${s.benefit}</p>
      <p class="small" style="margin:0 0 12px;"><strong>Eligibility:</strong> ${s.eligibility}</p>
      <a href="${s.url}" target="_blank" rel="noopener" class="small" style="color:var(--sky); font-weight:600;">Official portal →</a>
    </div>
  `).join('') || '<p class="small">No schemes matched — widen the farm-size or category filter.</p>';
  renderDashboard();
}

/* Init */
if(document.getElementById('loginForm')){            // login.html
  initLoginPage();
}else if(document.getElementById('view-home')){      // index.html
  if(!getToken()){
    goTo('login.html');                              // login is required before accessing the app
  }else{
    renderMarket();
    checkBackend();
    initSession();
  }
}
