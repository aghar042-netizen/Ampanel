
(function(){
  const root=document.getElementById('root');
  const sources={
    react:[
      // Local vendored copy first: the panel keeps working when CDNs are
      // unreachable (filtered networks, offline servers). CDN mirrors stay as
      // automatic fallbacks. Relative URLs keep working under a private
      // PANEL_URI_PATH prefix because they resolve against the page URL.
      'static/vendor/react.production.min.js',
      'https://cdnjs.cloudflare.com/ajax/libs/react/18.3.1/umd/react.production.min.js',
      'https://cdn.jsdelivr.net/npm/react@18.3.1/umd/react.production.min.js',
      'https://unpkg.com/react@18.3.1/umd/react.production.min.js'
    ],
    reactDom:[
      'static/vendor/react-dom.production.min.js',
      'https://cdnjs.cloudflare.com/ajax/libs/react-dom/18.3.1/umd/react-dom.production.min.js',
      'https://cdn.jsdelivr.net/npm/react-dom@18.3.1/umd/react-dom.production.min.js',
      'https://unpkg.com/react-dom@18.3.1/umd/react-dom.production.min.js'
    ]
  };
  function loadOne(url){return new Promise((resolve,reject)=>{
    const script=document.createElement('script');let settled=false;
    const timer=setTimeout(()=>finish(new Error('timeout')),4000);
    function finish(err){if(settled)return;settled=true;clearTimeout(timer);script.onload=script.onerror=null;if(err){script.remove();reject(err)}else resolve()}
    script.src=url;script.crossOrigin='anonymous';script.onload=()=>finish();script.onerror=()=>finish(new Error('load failed'));
    document.head.appendChild(script);
  })}
  async function loadAny(list,label){let lastError;for(const url of list){try{await loadOne(url);return}catch(e){lastError=e;console.warn(label+' source unavailable:',url,e.message)}}throw lastError||new Error(label+' unavailable')}
  function showFailure(error){console.error('AMPanel frontend failed to start:',error);root.innerHTML='<div style="max-width:620px;margin:12vh auto;padding:28px;border:1px solid #36527c;border-radius:18px;background:#101b30;color:#eef4ff;font:14px/2 Vazirmatn,Tahoma,sans-serif;text-align:center"><h2 style="margin:0 0 10px;color:#70a8ff">بارگذاری پنل ناموفق بود</h2><p>فایل‌های لوکال رابط کاربری (static/vendor) و هیچ‌یک از CDNهای پشتیبان در دسترس نبودند. وجود پوشه static/vendor در کنار app.py و اتصال شبکه مرورگر را بررسی کنید و دوباره تلاش کنید.</p><button onclick="location.reload()" style="border:0;border-radius:9px;padding:10px 24px;background:#1769e8;color:white;font:inherit;cursor:pointer">تلاش دوباره</button><div style="margin-top:12px;color:#9eabc2;font-size:11px;direction:ltr">'+String(error&&error.message||error||'Unknown error').replace(/[<>]/g,'')+'</div></div>'}
  Promise.resolve().then(()=>loadAny(sources.react,'React')).then(()=>loadAny(sources.reactDom,'ReactDOM')).then(()=>{
    if(!window.React||!window.ReactDOM||typeof ReactDOM.createRoot!=='function')throw new Error('React 18 runtime did not initialize');
    root.innerHTML='';
    try{
const { useState, useEffect, useMemo, useRef } = React;
(function migrateThemePrefs(){try{
  if(localStorage.getItem('xp-ui-v')==='3')return;
  const old=localStorage.getItem('xp-theme');
  const mode=(old==='premium-white'||old==='pearl')?'light':(localStorage.getItem('xp-mode')==='system'?'system':'dark');
  localStorage.setItem('xp-mode',mode);
  ['xp-style','xp-base','xp-accent','xp-radius'].forEach(k=>localStorage.removeItem(k));
  localStorage.setItem('xp-ui-v','3');
}catch(e){}})();
const amRtl = () => { const a = document.querySelector('.app'); return !!a && a.getAttribute('dir') === 'rtl'; };
const amDialog = (o) => new Promise(resolve => {
    const rtl = amRtl(), fields = o.fields || [], prevFocus = document.activeElement;
    const pick = v => Array.isArray(v) ? (rtl ? v[1] : v[0]) : v;
    const el = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
    const ov = el('div', 'am-dlg-ov'); ov.dir = rtl ? 'rtl' : 'ltr';
    const app = document.querySelector('.app');
    if (app) { const cs = getComputedStyle(app); ['--panel-solid', '--surface', '--surface2', '--line', '--text', '--muted', '--accent', '--accent-fg', '--bg2'].forEach(k => { const v = cs.getPropertyValue(k); if (v) ov.style.setProperty(k, v); }); ov.style.fontFamily = cs.fontFamily; }
    const box = el('div', 'am-dlg' + (o.danger ? ' is-danger' : '')); box.setAttribute('role', 'alertdialog'); box.setAttribute('aria-modal', 'true');
    const head = el('div', 'am-dlg-head');
    head.append(el('span', 'am-dlg-ico', '!'), el('div', 'am-dlg-title', pick(o.title) || (rtl ? 'تأیید عملیات' : 'Please confirm')));
    box.append(head);
    if (o.message) box.append(el('p', 'am-dlg-msg', pick(o.message)));
    const inputs = [];
    fields.forEach(f => {
        const wrap = el('label', 'am-dlg-field'); wrap.append(el('span', null, pick(f.label)));
        const inp = el('input'); inp.type = 'text'; inp.value = f.value == null ? '' : String(f.value); inp.setAttribute('inputmode', f.inputmode || 'text'); inp.autocomplete = 'off'; inp.spellcheck = false;
        if (f.inputmode === 'numeric' || f.inputmode === 'decimal') inp.dir = 'ltr';
        wrap.append(inp); box.append(wrap); inputs.push(inp);
    });
    const err = el('div', 'am-dlg-err'); err.setAttribute('role', 'alert'); box.append(err);
    const bar = el('div', 'am-dlg-actions');
    const cancel = el('button', 'am-btn', pick(o.cancelText) || (rtl ? 'انصراف' : 'Cancel')); cancel.type = 'button';
    const ok = el('button', 'am-btn ' + (o.danger ? 'danger' : 'primary'), pick(o.okText) || (rtl ? 'تأیید' : 'OK')); ok.type = 'button';
    bar.append(cancel, ok); box.append(bar); ov.append(box);
    let closed = false;
    const done = v => { if (closed) return; closed = true; document.removeEventListener('keydown', onKey, true); ov.remove(); try { prevFocus && prevFocus.focus && prevFocus.focus(); } catch (e) { } resolve(v); };
    const submit = () => {
        if (!fields.length) return done(true);
        const out = {};
        for (let i = 0; i < fields.length; i++) {
            const v = inputs[i].value.trim(), f = fields[i], m = f.validate ? f.validate(v) : '';
            if (m) { err.textContent = pick(m); inputs[i].classList.add('bad'); inputs[i].focus(); return; }
            inputs[i].classList.remove('bad'); out[f.key] = v;
        }
        done(out);
    };
    const onKey = e => {
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(fields.length ? null : false); }
        else if (e.key === 'Enter' && e.target.tagName !== 'BUTTON') { e.preventDefault(); submit(); }
        else if (e.key === 'Tab') { const f = [...inputs, cancel, ok]; const i = f.indexOf(document.activeElement); e.preventDefault(); f[(i + (e.shiftKey ? -1 : 1) + f.length) % f.length].focus(); }
    };
    cancel.onclick = () => done(fields.length ? null : false);
    ok.onclick = submit;
    ov.addEventListener('mousedown', e => { if (e.target === ov) done(fields.length ? null : false); });
    document.addEventListener('keydown', onKey, true);
    document.body.appendChild(ov);
    const first = inputs[0] || (o.danger ? cancel : ok); first.focus(); if (inputs[0]) inputs[0].select();
});
const amConfirm = (message, o = {}) => amDialog({ ...o, message });
// Admin password policy (must match password_policy_error in app.py):
// at least 8 characters, 2 uppercase letters, 1 lowercase letter, 1 digit and 1 of ! @ # $
const AM_PW_SPECIALS = '!@#$';
const amPwRules = v => { const s = String(v ?? ''); return [
    { ok: s.length >= 8, fa: 'حداقل ۸ کاراکتر', en: 'At least 8 characters' },
    { ok: (s.match(/[A-Z]/g) || []).length >= 2, fa: 'حداقل ۲ حرف بزرگ انگلیسی', en: 'At least 2 uppercase letters (A–Z)' },
    { ok: /[a-z]/.test(s), fa: 'حداقل ۱ حرف کوچک انگلیسی', en: 'At least 1 lowercase letter' },
    { ok: /[0-9]/.test(s), fa: 'حداقل ۱ عدد', en: 'At least 1 digit' },
    { ok: /[!@#$]/.test(s), fa: 'حداقل یکی از علامت‌های ! @ # $', en: 'At least one of ! @ # $' }
]; };
const amPwOk = v => amPwRules(v).every(r => r.ok);
const amPwMissing = (v, rtl) => amPwRules(v).filter(r => !r.ok).map(r => rtl ? r.fa : r.en).join(rtl ? '، ' : ' · ');
const amGenPassword = () => {
    const rnd = n => { const b = new Uint32Array(n); crypto.getRandomValues(b); return b; };
    const pick = (chars, n) => { const b = rnd(n); return Array.from(b, x => chars[x % chars.length]); };
    const up = 'ABCDEFGHJKLMNPQRSTUVWXYZ', lo = 'abcdefghijkmnpqrstuvwxyz', dg = '23456789';
    const arr = [...pick(up, 3), ...pick(lo, 5), ...pick(dg, 3), ...pick(AM_PW_SPECIALS, 2), ...pick(up + lo + dg, 3)];
    const r = rnd(arr.length);
    for (let i = arr.length - 1; i > 0; i--) { const j = r[i] % (i + 1); [arr[i], arr[j]] = [arr[j], arr[i]]; }
    return arr.join('');
};
const ICON_PATHS = {
    app: 'M4 4h6v6H4z|M14 4h6v6h-6z|M4 14h6v6H4z|M14 14h6v6h-6z',
    bulkTraffic: 'M3 7h18|M5 7l1 13h12l1-13|M9 7V4h6v3|M8 11h8|M8 15h5',
    domains: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z|M9 12l2 2 4-4',
    overview: 'M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0|M12 12l4-4|M12 6.5v.01|M6.5 12h.01|M17.5 12h.01',
    monitoring: 'M22 12h-4l-3 9L9 3l-3 9H2',
    trafficHistory: 'M3 3v18h18|M7 14l4-4 4 3 6-7',
    profit: 'M12 2v20|M17 6.5C17 4.6 14.8 3.5 12 3.5S7 4.9 7 7s2 3 5 3.5 5 1.4 5 3.5-2.2 3.5-5 3.5-5-1.1-5-3',
    forecast: 'M3 20l5-7 4 3 5-8 4 3|M3 4v16h18|M17 5h4v4',
    sales: 'M6 2h12v20l-3-2-3 2-3-2-3 2z|M9 8h6|M9 12h6|M9 16h3',
    myApi: 'M21 2l-2 2|M11.4 11.6a5.5 5.5 0 1 1-7.8 7.8 5.5 5.5 0 0 1 7.8-7.8z|M11.4 11.6L15.5 7.5|M15.5 7.5l3 3L22 7l-3-3',
    finance: 'M3 7h18v13H3z|M3 10h18|M7 15h4|M17 4v3|M7 4v3',
    dataHealth: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z|M8 12h2l1.5-3 2 6 1.5-3h1',
    clients: 'M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2|M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8|M23 21v-2a4 4 0 0 0-3-3.87|M16 3.13a4 4 0 0 1 0 7.75',
    users: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2|M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8|M20 8v6|M23 11h-6',
    admins: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z',
    panels: 'M2 4h20v6H2z|M2 14h20v6H2z|M6 7h.01|M6 17h.01',
    audit: 'M8 6h13|M8 12h13|M8 18h13|M3 6h.01|M3 12h.01|M3 18h.01',
    backup: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4|M7 10l5 5 5-5|M12 15V3',
    key: 'M21 2l-2 2|M15.5 7.5l3 3L22 7l-3-3|M11.4 11.6a5.5 5.5 0 1 1-7.8 7.8 5.5 5.5 0 0 1 7.8-7.8z|M11.4 11.6L15.5 7.5',
    bot: 'M12 8V4H8|M6 8h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z|M2 14h2|M20 14h2|M15 13v2|M9 13v2',
    settings: 'M4 21v-7|M4 10V3|M12 21v-9|M12 8V3|M20 21v-5|M20 12V3|M1 14h6|M9 8h6|M17 16h6',
    more: 'M12 5h.01|M12 12h.01|M12 19h.01',
    logout: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4|M16 17l5-5-5-5|M21 12H9',
    pin: 'M16 3l5 5-4 1-3 3 2 2-1 1-3-3-6 6-1-1 6-6-3-3 1-1 2 2 3-3 1-4z|M5 19l-2 2',
    qr: 'M3 3h7v7H3z|M14 3h7v7h-7z|M3 14h7v7H3z|M14 14h2v2h-2z|M19 14h2|M14 19h2|M19 19h2v2h-2z',
    info: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20|M12 16v-4|M12 8h.01',
    reset: 'M23 4v6h-6|M1 20v-6h6|M3.51 9a9 9 0 0 1 14.85-3.36L23 10|M1 14l4.64 4.36A9 9 0 0 0 20.49 15',
    edit: 'M12 20h9|M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z',
    trash: 'M3 6h18|M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6|M10 11v6|M14 11v6|M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2',
    plus: 'M12 5v14|M5 12h14',
    search: 'M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16|M21 21l-4.35-4.35',
    palette: 'M12 22a10 10 0 1 1 10-10c0 3-2 4-4 4h-2a2 2 0 0 0-1 3.7c.6.5.3 2.3-3 2.3|M7.5 10.5h.01|M12 7.5h.01|M16.5 10.5h.01',
    refresh: 'M23 4v6h-6|M20.49 15a9 9 0 1 1-2.12-9.36L23 10',
    server: 'M4 4h16v6H4z|M4 14h16v6H4z|M7 7h.01|M7 17h.01',
    bell: 'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9|M10 21h4',
    language: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20|M2 12h20|M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z',
    sun: 'M12 3v2|M12 19v2|M3 12h2|M19 12h2|M5.64 5.64l1.42 1.42|M16.94 16.94l1.42 1.42|M5.64 18.36l1.42-1.42|M16.94 7.06l1.42-1.42|M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0z',
    moon: 'M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5 8.7 8.7 0 1 0 20.5 14.5z',
    sidebar: 'M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z|M9 3v18',
    menu: 'M4 6h16|M4 12h16|M4 18h16',
    user: 'M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2|M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8',
    lock: 'M5 11h14v10H5z|M8 11V7a4 4 0 0 1 8 0v4|M12 15v2',
    check: 'M20 6L9 17l-5-5',
    ban: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20|M4.9 4.9l14.2 14.2',
    pause: 'M10 4H6v16h4z|M14 4h4v16h-4z',
    play: 'M6 3l14 9-14 9V3z',
    x: 'M18 6L6 18|M6 6l12 12',
    chevronDown: 'M6 9l6 6 6-6',
    command: 'M18 3a3 3 0 0 0-3 3v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3V6a3 3 0 1 0-3 3h12a3 3 0 1 0 3-3z',
    activity: 'M22 12h-4l-3 9L9 3l-3 9H2',
    gauge: 'M12 15l3.5-3.5|M20.3 18a10 10 0 1 0-16.6 0z',
    inbox: 'M22 12h-6l-2 3h-4l-2-3H2|M5.4 5.6L2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.4-6.4A2 2 0 0 0 16.9 4H7.1a2 2 0 0 0-1.7 1.6z',
    clean: 'M5 7h14|M10 7V5h4v2|M7 7l1 12h8l1-12|M10 11v5|M14 11v5',
    shieldCheck: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z|M9 12l2 2 4-4',
    'shield-check': 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z|M9 12l2 2 4-4',
    cornerDownLeft: 'M20 4v7a4 4 0 0 1-4 4H4|M9 10l-5 5 5 5',
    wifi: 'M5 12.55a11 11 0 0 1 14.08 0|M1.42 9a16 16 0 0 1 21.16 0|M8.53 16.11a6 6 0 0 1 6.95 0|M12 20h.01',
    wifiOff: 'M1 1l22 22|M16.72 11.06A10.94 10.94 0 0 1 19 12.55|M5 12.55a10.94 10.94 0 0 1 5.17-2.39|M10.71 5.05A16 16 0 0 1 22.58 9|M1.42 9a15.91 15.91 0 0 1 4.7-2.88|M8.53 16.11a6 6 0 0 1 6.95 0|M12 20h.01',
    clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20|M12 6v6l4 2',
    hourglass: 'M5 22h14|M5 2h14|M17 22v-4.17a2 2 0 0 0-.59-1.42L12 12l-4.41 4.41A2 2 0 0 0 7 17.83V22|M7 2v4.17a2 2 0 0 0 .59 1.42L12 12l4.41-4.41A2 2 0 0 0 17 6.17V2',
    infinity: 'M12 12c-2-2.67-4-4-6-4a4 4 0 1 0 0 8c2 0 4-1.33 6-4z|M12 12c2 2.67 4 4 6 4a4 4 0 1 0 0-8c-2 0-4 1.33-6 4z',
    database: 'M12 8c4.97 0 9-1.34 9-3s-4.03-3-9-3-9 1.34-9 3 4.03 3 9 3z|M3 5v14c0 1.66 4.03 3 9 3s9-1.34 9-3V5|M3 12c0 1.66 4.03 3 9 3s9-1.34 9-3',
    xCircle: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20|M15 9l-6 6|M9 9l6 6',
    checkCircle: 'M22 11.08V12a10 10 0 1 1-5.93-9.14|M22 4L12 14.01l-3-3',
    power: 'M18.36 6.64a9 9 0 1 1-12.73 0|M12 2v10',
    alertTriangle: 'M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z|M12 9v4|M12 17h.01',
    calendar: 'M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z|M16 2v4|M8 2v4|M3 10h18',
    layers: 'M12 2L2 7l10 5 10-5-10-5z|M2 17l10 5 10-5|M2 12l10 5 10-5',
    usage: 'M4 20V10|M10 20V4|M16 20v-7|M22 20H2'
};
function downloadTextFile(name, text) {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
    const a = document.createElement('a');
    a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const Ico = ({ n, size = 17 }) => React.createElement("svg", { className: "svgico", viewBox: "0 0 24 24", width: size, height: size, fill: "none", stroke: "currentColor", strokeWidth: "1.8", strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": "true" }, (ICON_PATHS[n] || '').split('|').map((d, i) => React.createElement("path", { key: i, d: d })));
function MyApiPanel({ api, notify, rtl, appBasePath }) {
    const h = React.createElement, T = (fa, en) => rtl ? fa : en;
    const [data, setData] = useState(null), [form, setForm] = useState(null), [reveal, setReveal] = useState(null), [logs, setLogs] = useState(null), [busy, setBusy] = useState(false);
    const origin = window.location.origin + appBasePath.replace(/\/$/, ''), v1 = origin + '/api/v1';
    const PERMS = [
        ['clients_read', 'مشاهده کاربران', 'Read clients', 'لیست، جزئیات، لینک و کانفیگ'],
        ['client_management', 'مدیریت کاربران', 'Client management', 'ساخت، تمدید، حذف، فعال/غیرفعال'],
        ['traffic_management', 'مدیریت ترافیک', 'Traffic management', 'مشاهده و ریست ترافیک'],
        ['inbound_read', 'مشاهده اینباندها', 'Inbound read', 'لیست اینباندهای مجاز'],
        ['statistics', 'آمار', 'Statistics', 'آمار کاربران و مصرف خودتان'],
        ['transactions_read', 'تراکنش‌ها', 'Transactions', 'پرداخت‌ها و سفارش‌های خودتان'],
        ['sales_read', 'مشاهده فروش', 'Read sales', 'فهرست فروش‌ها و بدهکاران خودتان'],
        ['sales_write', 'ثبت فروش', 'Write sales', 'ثبت، ویرایش، ابطال و دریافت پرداخت']
    ];
    const label = id => { const p = PERMS.find(x => x[0] === id); return p ? T(p[1], p[2]) : id; };
    const loc = rtl ? 'fa-IR' : 'en-GB';
    const when = ts => ts ? new Date(ts * 1000).toLocaleString(loc) : T('هرگز', 'Never');
    const load = async () => { try { setData(await api('/api/my-api-keys')); } catch (e) { setData({ error: e.message || 'Error' }); } };
    useEffect(() => { load(); }, []);
    const copy = async v => {
        try { await navigator.clipboard.writeText(v); notify(T('کپی شد', 'Copied')); return; } catch (e) { }
        try { const ta = document.createElement('textarea'); ta.value = v; ta.style.cssText = 'position:fixed;opacity:0;top:0'; document.body.appendChild(ta); ta.select(); const ok = document.execCommand('copy'); document.body.removeChild(ta); ok ? notify(T('کپی شد', 'Copied')) : notify(T('کپی ناموفق بود', 'Copy failed'), 'error'); } catch (e) { notify(T('کپی ناموفق بود', 'Copy failed'), 'error'); }
    };
    if (!data) return h('div', { className: 'card' }, h('p', { className: 'small-muted' }, T('در حال بارگذاری…', 'Loading…')));
    if (data.error) return h('div', { className: 'card' }, h('h3', null, T('API من', 'My API')), h('p', { className: 'small-muted' }, data.error));
    const allowed = data.allowed_permissions || [], lim = data.limits || {}, keys = data.keys || [];
    const cap = lim.rate_limit_cap || 10000;
    const preset = ['clients_read', 'client_management', 'traffic_management', 'inbound_read', 'sales_read', 'sales_write'].filter(x => allowed.includes(x));
    const openNew = () => { setReveal(null); setLogs(null); setForm({ id: null, name: '', permissions: preset, expires_at: '', rate_limit: Math.min(120, cap) }); };
    const edit = k => { setReveal(null); setLogs(null); setForm({ id: k.id, name: k.name, permissions: k.permissions || [], expires_at: k.expires_at ? new Date(k.expires_at * 1000).toISOString().slice(0, 10) : '', rate_limit: k.rate_limit }); };
    const save = async () => {
        if (!form.name.trim()) { notify(T('نام کلید را وارد کنید', 'Enter a key name'), 'error'); return; }
        if (!form.permissions.length) { notify(T('حداقل یک مجوز انتخاب کنید', 'Select at least one permission'), 'error'); return; }
        setBusy(true);
        try {
            const expires = form.expires_at ? Math.floor(new Date(form.expires_at + 'T23:59:59').getTime() / 1000) : 0;
            const body = JSON.stringify({ name: form.name.trim(), permissions: form.permissions, expires_at: expires, rate_limit: Number(form.rate_limit) });
            const r = await api('/api/my-api-keys' + (form.id ? '/' + form.id : ''), { method: form.id ? 'PUT' : 'POST', body });
            if (!form.id) setReveal(r.api_key);
            setForm(null); await load(); notify(form.id ? T('ذخیره شد', 'Saved') : T('کلید ساخته شد؛ همین حالا کپی کنید', 'Key created — copy it now'));
        } catch (e) { notify(e.message || 'Error', 'error'); }
        setBusy(false);
    };
    const toggle = async k => { try { await api('/api/my-api-keys/' + k.id, { method: 'PUT', body: JSON.stringify({ is_active: !k.is_active }) }); await load(); } catch (e) { notify(e.message || 'Error', 'error'); } };
    const revoke = async k => { if (!(await amConfirm(T('این کلید فوراً باطل شود؟ رباتی که از آن استفاده می‌کند دیگر وصل نخواهد شد.', 'Revoke this key now? Any bot using it will stop working.'), { title: ['Revoke API key?', 'باطل کردن کلید API؟'], danger: true, okText: ['Revoke', 'باطل شود'] }))) return; try { await api('/api/my-api-keys/' + k.id, { method: 'DELETE' }); await load(); } catch (e) { notify(e.message || 'Error', 'error'); } };
    const deleteKeyPermanently = async k => {
        const message = T('این API به‌صورت دائمی همراه با گزارش درخواست‌هایش حذف می‌شود و قابل بازیابی نیست.', 'This API key and its request logs will be permanently deleted and cannot be recovered.');
        if (!(await amConfirm(message, { title: ['Permanently delete API key?', 'حذف دائمی API؟'], danger: true, okText: ['Delete permanently', 'حذف دائمی'] }))) return;
        try { await api('/api/my-api-keys/' + k.id + '/permanent', { method: 'DELETE' }); await load(); notify(T('API با موفقیت حذف شد', 'API key permanently deleted')); }
        catch (e) { notify(e.message || 'Error', 'error'); }
    };
    const showLogs = async k => { try { setLogs({ key: k, rows: await api('/api/my-api-keys/' + k.id + '/logs') }); } catch (e) { notify(e.message || 'Error', 'error'); } };
    const setPerm = (id, on) => setForm(f => ({ ...f, permissions: on ? Array.from(new Set(f.permissions.concat(id))) : f.permissions.filter(x => x !== id) }));
    const head = h('div', { className: 'card' },
        h('div', { className: 'card-head' }, h('div', null, h('h3', null, T('API من', 'My API')),
            h('p', { className: 'small-muted' }, T('کلیدها فقط به حساب خودتان وصل‌اند و فقط کاربران و فروش‌های خودتان را می‌بینند. برای اتصال ربات استفاده کنید.', 'Keys are bound to your account and only see your own clients and sales. Use them to connect a bot.'))),
            h('button', { className: 'btn primary', onClick: openNew }, T('+ کلید جدید', '+ New key'))),
        h('div', { className: 'apx-copy' }, h('code', null, v1), h('button', { className: 'btn xs secondary', onClick: () => copy(v1) }, T('کپی آدرس', 'Copy URL'))),
        h('div', { className: 'apx-copy' }, h('code', null, 'Authorization: Bearer YOUR_KEY'), h('button', { className: 'btn xs secondary', onClick: () => copy('Authorization: Bearer YOUR_KEY') }, T('کپی هدر', 'Copy header'))),
        h('p', { className: 'small-muted', style: { marginTop: 8 } }, T('نمونه: ', 'Examples: ') + 'GET /clients · POST /clients · GET /sales · POST /sales · POST /sales/{id}/payments'),
        h('p', { className: 'small-muted' }, T('سقف کلید فعال: ', 'Active key limit: ') + (lim.max_api_keys || T('نامحدود', 'unlimited')) + ' · ' + T('سقف درخواست/دقیقه: ', 'Max requests/min: ') + cap));
    const revealBox = reveal ? h('div', { className: 'card apx-reveal' },
        h('div', { className: 'card-head' }, h('div', null, h('h3', null, T('کلید جدید — فقط همین یک‌بار نمایش داده می‌شود', 'New key — shown only once')),
            h('p', { className: 'small-muted' }, T('آن را کپی و در تنظیمات ربات بگذارید.', 'Copy it into your bot settings.'))),
            h('button', { className: 'btn ghost', onClick: () => setReveal(null) }, T('بستن', 'Close'))),
        h('div', { className: 'apx-copy key' }, h('code', null, reveal), h('button', { className: 'btn xs primary', onClick: () => copy(reveal) }, T('کپی کلید', 'Copy key')))) : null;
    const formBox = form ? h('div', { className: 'card apx-form' },
        h('h3', null, form.id ? T('ویرایش کلید', 'Edit key') : T('کلید جدید', 'New key')),
        h('div', { className: 'form-grid' },
            h('div', { className: 'field' }, h('label', { className: 'lbl' }, T('نام', 'Name')), h('input', { className: 'input', value: form.name, maxLength: 60, placeholder: T('مثلاً ربات فروش', 'e.g. sales bot'), onChange: e => setForm(f => ({ ...f, name: e.target.value })) })),
            h('div', { className: 'field' }, h('label', { className: 'lbl' }, T('تاریخ انقضا (اختیاری)', 'Expiry (optional)')), h('input', { className: 'input', type: 'date', value: form.expires_at, onChange: e => setForm(f => ({ ...f, expires_at: e.target.value })) })),
            h('div', { className: 'field' }, h('label', { className: 'lbl' }, T('سقف درخواست در دقیقه', 'Requests per minute')), h('input', { className: 'input', type: 'number', min: 1, max: cap, value: form.rate_limit, onChange: e => setForm(f => ({ ...f, rate_limit: e.target.value })) }))),
        h('div', { className: 'apx-perm-grid' }, PERMS.filter(p => allowed.includes(p[0])).map(([id, fa, en, desc]) => {
            const on = form.permissions.includes(id);
            return h('label', { key: id, className: 'apx-perm' + (on ? ' on' : '') }, h('input', { type: 'checkbox', checked: on, onChange: e => setPerm(id, e.target.checked) }), h('span', null, h('b', null, T(fa, en)), h('small', null, desc)));
        })),
        h('div', { style: { display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 16 } },
            h('button', { className: 'btn ghost', onClick: () => setForm(null) }, T('انصراف', 'Cancel')),
            h('button', { className: 'btn primary', disabled: busy, onClick: save }, form.id ? T('ذخیره تغییرات', 'Save changes') : T('ساخت کلید', 'Create key')))) : null;
    const table = h('div', { className: 'card' }, keys.length ? h('div', { className: 'table-wrap' }, h('table', { className: 'table apx-table' },
        h('thead', null, h('tr', null, [T('نام', 'Name'), T('مجوزها', 'Permissions'), T('وضعیت', 'Status'), T('آخرین استفاده', 'Last used'), T('درخواست‌ها', 'Requests'), ''].map((x, i) => h('th', { key: i }, x)))),
        h('tbody', null, keys.map(k => h('tr', { key: k.id },
            h('td', null, h('b', null, k.name), h('div', { className: 'mono apx-sub' }, k.key_prefix + '…'), k.owner_managed ? h('div', { className: 'small-muted' }, T('مدیریت توسط مالک', 'Managed by owner')) : null),
            h('td', null, h('div', { className: 'apx-chips' }, (k.permissions || []).map(x => h('span', { key: x, className: 'apx-chip' }, label(x))))),
            h('td', null, k.status === 'expired' ? T('منقضی', 'Expired') : (k.is_active ? T('فعال', 'Active') : T('غیرفعال', 'Disabled'))),
            h('td', null, when(k.last_used_at), k.last_used_ip ? h('div', { className: 'mono apx-sub' }, k.last_used_ip) : null),
            h('td', null, String(k.request_count || 0)),
            h('td', null, h('div', { className: 'apx-actions' },
                !k.owner_managed ? h('button', { className: 'btn xs secondary', onClick: () => edit(k) }, T('ویرایش', 'Edit')) : null,
                !k.owner_managed ? h('button', { className: 'btn xs ghost', onClick: () => toggle(k) }, k.is_active ? T('غیرفعال', 'Disable') : T('فعال', 'Enable')) : null,
                h('button', { className: 'btn xs ghost', onClick: () => showLogs(k) }, T('لاگ', 'Logs')),
                !k.owner_managed ? h('button', { className: 'btn xs danger', onClick: () => revoke(k) }, T('ابطال', 'Revoke')) : null,
                !k.owner_managed ? h('button', { className: 'btn xs danger', onClick: () => deleteKeyPermanently(k) }, T('حذف', 'Delete')) : null))))))) : h('p', { className: 'empty' }, T('هنوز کلیدی نساخته‌اید.', 'No keys yet.')));
    const logBox = logs ? h('div', { className: 'card' },
        h('div', { className: 'card-head' }, h('h3', null, T('لاگ درخواست‌ها — ', 'Request log — ') + logs.key.name), h('button', { className: 'btn ghost', onClick: () => setLogs(null) }, T('بستن', 'Close'))),
        (logs.rows || []).length ? h('div', { className: 'table-wrap' }, h('table', { className: 'table' },
            h('thead', null, h('tr', null, [T('زمان', 'Time'), T('متد', 'Method'), T('مسیر', 'Path'), T('کد', 'Status'), 'IP'].map((x, i) => h('th', { key: i }, x)))),
            h('tbody', null, logs.rows.map((r, i) => h('tr', { key: i }, h('td', null, when(r.created_at)), h('td', null, r.method), h('td', { className: 'mono' }, r.path), h('td', null, String(r.status_code)), h('td', { className: 'mono' }, r.ip)))))) : h('p', { className: 'empty' }, T('درخواستی ثبت نشده است.', 'No requests logged.'))) : null;
    return h('div', { className: 'apx' }, head, revealBox, formBox, table, logBox);
}


function StableVpnPage({ rtl, api, notify }) {
    const h = React.createElement;
    const el = (tag, props, ...children) => h(tag, props, ...children);
    const T = (fa, en) => rtl ? fa : en;
    const [data, setData] = useState(null);
    const [stats, setStats] = useState(null);
    const [subs, setSubs] = useState([]);
    const [tab, setTab] = useState('dashboard');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [plan, setPlan] = useState(null);
    const [resourcesByPanel, setResourcesByPanel] = useState({});
    const [loadingInbounds, setLoadingInbounds] = useState(false);
    const [searchText, setSearchText] = useState('');
    const [orderStatus, setOrderStatus] = useState('all');
    const money = v => Number(v || 0).toLocaleString(rtl ? 'fa-IR' : 'en-US') + ' ' + T('تومان','IRR');
    const date = v => v ? new Date(Number(v) * 1000).toLocaleDateString(rtl ? 'fa-IR' : 'en-GB') : '—';
    const load = async () => {
        setError('');
        try {
            const result = await Promise.all([
                api('/api/stablevpn/admin/data'),
                api('/api/stablevpn/admin/stats'),
                api('/api/stablevpn/admin/subscriptions')
            ]);
            setData(result[0]);
            setStats(result[1]);
            setSubs(Array.isArray(result[2]) ? result[2] : []);
        } catch (e) { setError(e.message || 'Could not load App data'); }
    };
    useEffect(() => { load(); }, []);
    useEffect(() => {
        let active = true;
        const ids = [...new Set((plan?.routing || []).map(x => Number(x.panel_id)).filter(Boolean))];
        if (!ids.length) { setResourcesByPanel({}); setLoadingInbounds(false); return () => { active = false; }; }
        setLoadingInbounds(true);
        Promise.all(ids.map(async pid => [pid, await api('/api/stablevpn/admin/inbounds?panel_id=' + encodeURIComponent(pid))]))
            .then(rows => { if (active) setResourcesByPanel(Object.fromEntries(rows.map(([pid, items]) => [pid, Array.isArray(items) ? items : []]))); })
            .catch(e => { if (active) notify(e.message || 'Resource load failed', 'error'); })
            .finally(() => { if (active) setLoadingInbounds(false); });
        return () => { active = false; };
    }, [plan && (plan.routing || []).map(x => Number(x.panel_id)).join(',')]);
    const action = async (url, body, success) => {
        setBusy(true);
        try {
            await api(url, { method: 'POST', body: JSON.stringify(body || {}) });
            notify(success || T('عملیات انجام شد','Operation completed'));
            setPlan(null);
            await load();
        } catch (e) { notify(e.message || 'Request failed', 'error'); }
        finally { setBusy(false); }
    };
    const btn = (label, fn, cls) => el('button', { type:'button', className:'btn '+(cls || 'secondary'), onClick:fn, disabled:busy }, label);
    const table = (headers, rows, empty) => el('div', { className:'table-wrap svpn-table-wrap' },
        el('table', { className:'table svpn-table' },
            el('thead', null, el('tr', null, ...headers.map((x,i) => el('th',{key:i},x)))),
            el('tbody', null, rows.length ? rows : el('tr',null,el('td',{colSpan:headers.length,className:'empty'},empty || T('موردی وجود ندارد','No records found'))))
        )
    );
    const orderRows = (data?.orders || []).map(o => {
        let p = {};
        try { p = JSON.parse(o.plan || '{}'); } catch (_) {}
        const ops = [];
        if (o.status === 'pending' || o.status === 'failed') {
            ops.push(btn(o.status === 'pending' ? T('تأیید و ساخت سرویس','Approve & provision') : T('تلاش مجدد','Retry'),
                () => action('/api/stablevpn/admin/orders/'+o.id+'/approve',{},T('سفارش برای پردازش ارسال شد','Order queued for processing')),'primary'));
        }
        if (o.status === 'pending') {
            ops.push(btn(T('رد سفارش','Reject'), () => {
                const reason = window.prompt(T('دلیل رد سفارش','Rejection reason'));
                if (reason && reason.trim()) action('/api/stablevpn/admin/orders/'+o.id+'/reject',{reason},T('سفارش رد شد','Order rejected'));
            },'danger'));
        }
        return el('tr',{key:o.id},
            el('td',null,'#'+o.id),
            el('td',null,el('bdi',null,(o.username || '—')+' · '+o.uid)),
            el('td',null,o.kind === 'new' ? T('خرید','Purchase') : T('تمدید','Renewal')),
            el('td',null,p.title || '—'),
            el('td',null,money(o.amount)),
            el('td',null,date(o.created)),
            el('td',null,el('span',{className:'svpn-status '+(o.status || '')},o.status || '—')),
            el('td',null,o.receipt ? el('a',{href:(location.pathname.replace(/\/stablevpn\/?$/,'').replace(/\/$/,'') || '')+'/api/stablevpn/admin/orders/'+o.id+'/receipt',target:'_blank',rel:'noopener',className:'svpn-link'},T('مشاهده رسید','View receipt')) : '—'),
            el('td',null,...ops)
        );
    });
    const visibleOrders = orderRows.filter(row => true); // table rows are rendered from the current API result
    const planRows = (data?.plans || []).map(p => {
        const routes=p.routing||[];
        const panelNames=routes.map(r=>data.panels?.find(x=>Number(x.id)===Number(r.panel_id))?.name||'#'+r.panel_id).join('، ');
        const resourceNames=routes.map(r=>'#'+r.panel_id+': '+(r.ids||[]).map(id=>'#'+id).join(', ')).join(' | ');
        return el('tr',{key:p.id},el('td',null,p.title),el('td',null,money(p.price)),
            el('td',null,Number(p.gb)+' GB'),el('td',null,Number(p.days)+' '+T('روز','days')),
            el('td',null,panelNames),el('td',null,resourceNames),el('td',null,p.kind),
            el('td',null,p.active?T('فعال','Active'):T('غیرفعال','Inactive')),
            el('td',null,btn(T('ویرایش','Edit'),()=>setPlan({...p,routing:routes.map(r=>({...r,ids:(r.ids||[]).map(String)}))})),
                btn(T('حذف','Delete'),async()=>{if(!window.confirm(T('این پلن حذف شود؟','Delete this plan?')))return;await action('/api/stablevpn/admin/plans/'+p.id+'/delete',{},T('پلن حذف شد','Plan deleted'));},'danger'))
        );
    });
    const userRows = (data?.users || []).map(u => el('tr',{key:u.id},
        el('td',null,'#'+u.id),el('td',null,u.username || '—'),
        el('td',null,u.active ? T('فعال','Active') : T('مسدود','Blocked')),
        el('td',null,u.client || '—'),el('td',null,u.panel_id ?? '—'),
        el('td',null,u.volume == null ? '—' : Number(u.volume)+' GB'),
        el('td',null,date(u.expiry)),
        el('td',null,btn(u.active ? T('مسدودسازی','Block') : T('فعال‌سازی','Activate'),
            () => action('/api/stablevpn/admin/users/'+u.id+'/status',{active:!u.active},T('وضعیت کاربر تغییر کرد','User status updated'))))
    ));
    const subRows = subs.map((s,i) => el('tr',{key:s.uid || i},
        el('td',null,s.username || s.uid),el('td',null,s.client || '—'),
        el('td',null,s.panel_id),el('td',null,s.inbound),
        el('td',null,s.volume == null ? '—' : Number(s.volume)+' GB'),
        el('td',null,date(s.expiry)),
        el('td',null,s.link ? btn(T('کپی لینک','Copy link'),() => navigator.clipboard.writeText(s.link).then(() => notify(T('کپی شد','Copied')))) : '—')
    ));
    const tabs = [
        ['dashboard',T('نمای کلی','Overview'),'layout-dashboard'],
        ['orders',T('سفارش‌ها و رسیدها','Orders & receipts'),'receipt'],
        ['plans',T('پلن‌ها','Plans'),'layers'],
        ['users',T('کاربران','Users'),'users'],
        ['subscriptions',T('اشتراک‌ها و مصرف','Subscriptions & usage'),'activity'],
        ['settings',T('اطلاعات پرداخت','Payment details'),'credit-card']
    ];
    let content;
    if (error && !data) content = el('div',{className:'card empty'},el('p',null,error),btn(T('تلاش دوباره','Retry'),load,'primary'));
    else if (!data) content = el('div',{className:'card empty'},T('در حال دریافت اطلاعات…','Loading…'));
    else if (tab === 'dashboard') {
        const metrics = [
            [T('کاربران اپلیکیشن','App users'),stats?.users],
            [T('کاربران فعال','Active users'),stats?.active_users],
            [T('سفارش‌های در انتظار','Pending orders'),stats?.orders_pending],
            [T('اشتراک‌ها','Subscriptions'),stats?.subscriptions],
            [T('درآمد امروز','Today revenue'),money(stats?.revenue_today)],
            [T('درآمد این ماه','Revenue this month'),money(stats?.revenue_month)]
        ];
        content = el(React.Fragment,null,
            el('div',{className:'svpn-stats'},...metrics.map((m,i) => el('div',{className:'svpn-stat',key:i},
                el('span',null,m[0]),el('strong',null,m[1] == null ? '—' : m[1])))),
            el('section',{className:'card svpn-panel-card'},
                el('div',{className:'card-head'},el('h3',null,T('آخرین سفارش‌ها','Recent orders')),btn(T('همه سفارش‌ها','All orders'),() => setTab('orders'))),
                table([T('شناسه','ID'),T('کاربر','User'),T('نوع','Type'),T('پلن','Plan'),T('مبلغ','Amount'),T('تاریخ','Date'),T('وضعیت','Status'),T('رسید','Receipt'),T('عملیات','Actions')],orderRows.slice(0,8),T('سفارشی ثبت نشده','No orders yet'))
            )
        );
    } else if (tab === 'orders') {
        const filteredOrders = orderRows.filter((row, i) => { const o=(data?.orders||[])[i] || {}; const q=searchText.trim().toLocaleLowerCase(); const matchText=!q || [o.id,o.username,o.uid,o.amount,o.status].some(v=>String(v??'').toLocaleLowerCase().includes(q)); return matchText && (orderStatus==='all' || o.status===orderStatus); });
        content = el('section',{className:'card svpn-panel-card'},el('div',{className:'svpn-section-head'},el('div',null,el('h3',null,T('مدیریت سفارش‌ها','Order management')),el('p',null,T('جست‌وجو و فیلتر سفارش‌ها بر اساس وضعیت','Search and filter orders by status'))),el('span',{className:'svpn-count'},filteredOrders.length+' / '+orderRows.length)),
            el('div',{className:'svpn-toolbar'},el('label',{className:'svpn-search'},el(Ico,{n:'search',size:17}),el('input',{type:'search',value:searchText,onChange:e=>setSearchText(e.target.value),placeholder:T('جست‌وجوی شناسه، کاربر یا مبلغ…','Search ID, user or amount…')})),el('select',{className:'svpn-select',value:orderStatus,onChange:e=>setOrderStatus(e.target.value)},...['all','pending','provisioning','approved','failed','rejected'].map(v=>el('option',{key:v,value:v},v==='all'?T('همه وضعیت‌ها','All statuses'):v)))),
            table([T('شناسه','ID'),T('کاربر','User'),T('نوع','Type'),T('پلن','Plan'),T('مبلغ','Amount'),T('تاریخ','Date'),T('وضعیت','Status'),T('رسید','Receipt'),T('عملیات','Actions')],filteredOrders));
    } else if (tab === 'plans') {
        content = el('section',{className:'card svpn-panel-card'},
            el('div',{className:'card-head'},el('h3',null,T('پلن‌های فروش','Sales plans')),
                btn(T('افزودن پلن','Add plan'),() => setPlan({title:'',description:'',price:'',gb:'',days:30,kind:'both',routing:[],active:1,sort:0}),'primary')),
            el('div',{className:'svpn-toolbar'},el('label',{className:'svpn-search'},el(Ico,{n:'search',size:17}),el('input',{type:'search',value:searchText,onChange:e=>setSearchText(e.target.value),placeholder:T('جست‌وجوی نام پلن یا پنل…','Search plan or panel…')}))),
            table([T('نام پلن','Plan'),T('قیمت','Price'),T('حجم','Volume'),T('مدت','Duration'),T('پنل','Panel'),T('Inbound','Inbound'),T('نوع','Type'),T('وضعیت','Status'),T('عملیات','Actions')],planRows.filter((row,i)=>{const p=(data?.plans||[])[i]||{};const q=searchText.trim().toLocaleLowerCase();return !q||[p.title,p.kind,(p.routing||[]).map(r=>r.panel_id+':'+(r.ids||[]).join(',')).join(' '),p.panel_id,p.inbound].some(v=>String(v??'').toLocaleLowerCase().includes(q));})),
            plan ? el('form',{className:'svpn-form svpn-plan-form card',onSubmit:e => {
                e.preventDefault();
                const d = new FormData(e.currentTarget);
                action('/api/stablevpn/admin/plans',{
                    id:plan.id || null,title:d.get('title'),description:d.get('description'),
                    price:Number(d.get('price')),gb:Number(d.get('gb')),days:Number(d.get('days')),
                    kind:d.get('kind'),routing:(plan.routing||[]).map(r=>({panel_id:Number(r.panel_id),ids:(r.ids||[]).map(String)})),
                    active:Number(d.get('active')),sort:Number(d.get('sort') || 0)
                },T('پلن ذخیره شد','Plan saved'));
            }},
                el('div',{className:'svpn-plan-form-head'},el('div',null,el('h3',null,plan.id ? T('ویرایش پلن','Edit plan') : T('افزودن پلن','Add plan')),el('p',null,T('مشخصات و شرایط پلن فروش را وارد کنید','Configure the plan details and purchase conditions'))),el('span',{className:'svpn-secure-tag'},el(Ico,{n:'layers',size:14}),T('تنظیمات پلن','Plan setup'))),
                el('div',{className:'svpn-plan-grid'},
                    ...[['title',T('نام پلن','Plan name'),plan.title,'text','مثلاً ۳۰ گیگ ویژه'],['description',T('توضیحات','Description'),plan.description || '','text','توضیح کوتاه برای کاربر'],['price',T('قیمت (تومان)','Price'),plan.price,'number','مثلاً ۱۵۰۰۰۰'],['gb',T('حجم (GB)','Volume'),plan.gb,'number','مثلاً ۳۰'],['days',T('مدت (روز)','Duration'),plan.days,'number','مثلاً ۳۰'],['sort',T('ترتیب نمایش','Display order'),plan.sort || 0,'number','0']].map(x => el('label',{key:x[0],className:'svpn-field'},el('span',null,x[1]),el('span',{className:'svpn-input-wrap'},el(Ico,{n:x[0]==='price'?'wallet':x[0]==='gb'?'database':x[0]==='days'?'calendar-days':x[0]==='title'?'tag':x[0]==='description'?'align-left':'list-ordered',size:17}),el('input',{name:x[0],type:x[3],inputMode:x[3]==='number'?'numeric':undefined,placeholder:x[4],defaultValue:x[2],required:['title','price','gb','days'].includes(x[0]),min:x[3]==='number'?0:undefined})))) ,
                    el('label',{className:'svpn-field'},el('span',null,T('نوع پلن','Plan type')),el('span',{className:'svpn-input-wrap'},el(Ico,{n:'repeat',size:17}),el('select',{name:'kind',defaultValue:plan.kind},el('option',{value:'new'},T('خرید جدید','New')),el('option',{value:'renew'},T('تمدید','Renewal')),el('option',{value:'both'},T('خرید و تمدید','Both'))))),
                    el('div',{className:'svpn-field svpn-route-picker'},el('span',null,T('پنل‌های مقصد (امکان انتخاب چند پنل)','Target panels (select multiple)')),
                        ...(data.panels||[]).map(p=>{
                            const route=(plan.routing||[]).find(x=>Number(x.panel_id)===Number(p.id));
                            const resources=resourcesByPanel[p.id]||[];
                            return el('div',{key:p.id,className:'svpn-route-panel'},
                                el('label',{className:'svpn-route-check'},el('input',{type:'checkbox',checked:!!route,onChange:e=>setPlan(old=>({...old,routing:e.target.checked?[...(old.routing||[]),{panel_id:Number(p.id),rtype:String(p.ptype||'').toLowerCase()==='pasarguard'?'group':'inbound',ids:[]} ]:(old.routing||[]).filter(x=>Number(x.panel_id)!==Number(p.id))}))}),el('strong',null,p.name)),
                                route?el('label',{className:'svpn-field'},el('span',null,T('اینباندها / گروه‌های این پنل','Inbounds / groups for this panel')),
                                    el('select',{multiple:true,size:Math.min(5,Math.max(3,resources.length)),value:(route.ids||[]).map(String),disabled:loadingInbounds||!resources.length,
                                        onChange:e=>{const ids=Array.from(e.target.selectedOptions).map(o=>String(o.value));setPlan(old=>({...old,routing:(old.routing||[]).map(x=>Number(x.panel_id)===Number(p.id)?{...x,ids}:x)}));}},
                                        ...resources.map(x=>el('option',{key:x.id,value:String(x.id)},x.name+' · '+(x.type||x.protocol||'resource')+' · '+(x.port||''))))) : null
                            );
                        })
                    ),
                    el('label',{className:'svpn-field'},el('span',null,T('وضعیت پلن','Plan status')),el('span',{className:'svpn-input-wrap'},el(Ico,{n:'toggle-right',size:17}),el('select',{name:'active',defaultValue:String(plan.active)},el('option',{value:'1'},T('فعال','Active')),el('option',{value:'0'},T('غیرفعال','Inactive')))))
                ),
                el('div',{className:'svpn-form-actions'},el('button',{type:'submit',className:'btn primary svpn-save-btn',disabled:busy || loadingInbounds},el(Ico,{n:'save',size:16}),T('ذخیره پلن','Save plan')),btn(T('انصراف','Cancel'),() => setPlan(null)))
            ) : null
        );
    } else if (tab === 'users') {
        const q=searchText.trim().toLocaleLowerCase(); const filteredUsers=userRows.filter((row,i)=>{const u=(data?.users||[])[i]||{};return !q||[u.id,u.username,u.client,u.panel_id,u.uid].some(v=>String(v??'').toLocaleLowerCase().includes(q));});
        content = el('section',{className:'card svpn-panel-card'},el('div',{className:'svpn-section-head'},el('div',null,el('h3',null,T('کاربران اپلیکیشن','App users')),el('p',null,T('جست‌وجوی سریع بین کاربران ثبت‌شده','Quick search across registered users'))),el('span',{className:'svpn-count'},filteredUsers.length+' / '+userRows.length)),el('div',{className:'svpn-toolbar'},el('label',{className:'svpn-search'},el(Ico,{n:'search',size:17}),el('input',{type:'search',value:searchText,onChange:e=>setSearchText(e.target.value),placeholder:T('نام کاربری، شناسه یا کلاینت…','Username, ID or client…')}))),
            table([T('شناسه','ID'),T('نام کاربری','Username'),T('وضعیت','Status'),T('کلاینت','Client'),T('پنل','Panel'),T('حجم','Volume'),T('انقضا','Expiry'),T('عملیات','Actions')],filteredUsers));
    } else if (tab === 'subscriptions') {
        const q=searchText.trim().toLocaleLowerCase();const filteredSubs=subRows.filter((row,i)=>{const x=subs[i]||{};return !q||[x.username,x.uid,x.client,x.panel_id,x.inbound].some(v=>String(v??'').toLocaleLowerCase().includes(q));});
        content = el('section',{className:'card svpn-panel-card'},el('div',{className:'svpn-section-head'},el('div',null,el('h3',null,T('اشتراک‌ها و مصرف','Subscriptions & usage')),el('p',null,T('جست‌وجوی اشتراک بر اساس کاربر، کلاینت یا پنل','Find subscriptions by user, client or panel'))),el('span',{className:'svpn-count'},filteredSubs.length+' / '+subRows.length)),el('div',{className:'svpn-toolbar'},el('label',{className:'svpn-search'},el(Ico,{n:'search',size:17}),el('input',{type:'search',value:searchText,onChange:e=>setSearchText(e.target.value),placeholder:T('نام کاربر، کلاینت یا پنل…','Username, client or panel…')}))),
            table([T('کاربر','User'),T('کلاینت','Client'),T('پنل','Panel'),T('Inbound','Inbound'),T('حجم','Volume'),T('انقضا','Expiry'),T('لینک','Link')],filteredSubs));
    } else {
        const s = data.settings || {};
        content = el('section',{className:'card svpn-panel-card svpn-payment-card'},el('div',{className:'svpn-section-head'},el('div',null,el('h3',null,T('اطلاعات پرداخت','Payment details')),el('p',null,T('اطلاعاتی که هنگام پرداخت به کاربران نمایش داده می‌شود','Payment information shown to customers'))),el('span',{className:'svpn-secure-tag'},el(Ico,{n:'lock',size:14}),T('ذخیره امن','Secure settings'))),
            el('form',{className:'svpn-payment-form',onSubmit:e => {
                e.preventDefault(); const d = new FormData(e.currentTarget);
                action('/api/stablevpn/admin/settings',{card_number:String(d.get('card_number')||'').trim(),card_holder:String(d.get('card_holder')||'').trim(),bank:String(d.get('bank')||'').trim()},T('اطلاعات ذخیره شد','Settings saved'));
            }},
                el('div',{className:'svpn-payment-grid'},
                    el('label',{className:'svpn-field'},el('span',null,T('شماره کارت','Card number')),el('span',{className:'svpn-input-wrap'},el(Ico,{n:'credit-card',size:18}),el('input',{name:'card_number',type:'text',inputMode:'numeric',dir:'ltr',autoComplete:'off',maxLength:23,placeholder:'0000 0000 0000 0000',defaultValue:s.card_number||''})),el('small',null,T('شماره کارت ۱۶ رقمی را وارد کنید','Enter the 16-digit card number'))),
                    el('label',{className:'svpn-field'},el('span',null,T('نام صاحب کارت','Card holder')),el('span',{className:'svpn-input-wrap'},el(Ico,{n:'user-round',size:18}),el('input',{name:'card_holder',type:'text',autoComplete:'off',placeholder:T('نام و نام خانوادگی','Full name'),defaultValue:s.card_holder||''}))),
                    el('label',{className:'svpn-field'},el('span',null,T('نام بانک','Bank')),el('span',{className:'svpn-input-wrap'},el(Ico,{n:'landmark',size:18}),el('input',{name:'bank',type:'text',placeholder:T('مثلاً بانک ملت','e.g. Bank name'),defaultValue:s.bank||''})))
                ),
                el('div',{className:'svpn-payment-footer'},el('span',null,el(Ico,{n:'info',size:15}),T('پس از ذخیره، اطلاعات جدید در فرایند پرداخت نمایش داده می‌شود.','After saving, the updated details appear in the checkout flow.')),el('button',{type:'submit',className:'btn primary svpn-save-btn',disabled:busy},el(Ico,{n:'save',size:16}),busy?T('در حال ذخیره…','Saving…'):T('ذخیره اطلاعات','Save details')))
            )
        );
    }
    const css = '.svpn-page{display:grid;gap:16px}.svpn-head{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}.svpn-heading{display:flex;align-items:center;gap:12px}.svpn-heading h2{margin:0}.svpn-heading p{margin:4px 0;color:var(--muted);font-size:12px}.svpn-heading-icon{width:44px;height:44px;border-radius:14px;display:grid;place-items:center;background:var(--surface2);color:var(--accent)}.svpn-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.svpn-stat{padding:16px;border:1px solid var(--line);border-radius:15px;background:var(--surface)}.svpn-stat span{color:var(--muted);font-size:12px}.svpn-stat strong{display:block;font-size:23px;margin-top:8px}.svpn-tabs{display:flex;flex-wrap:wrap;gap:7px;padding:6px;border:1px solid var(--line);border-radius:14px;background:var(--surface)}.svpn-tabs .on{background:var(--accent);color:white}.svpn-table-wrap{overflow:auto}.svpn-table{min-width:800px}.svpn-status{padding:4px 8px;border-radius:20px;background:var(--surface2)}.svpn-link{color:var(--accent)}.svpn-form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:16px;padding:18px}.svpn-form h3,.svpn-form-actions{grid-column:1/-1}.svpn-form label{display:grid;gap:6px;font-size:12px;color:var(--muted)}.svpn-form input,.svpn-form select{width:100%;min-width:0}.svpn-form-actions{display:flex;gap:8px;justify-content:flex-end}@media(max-width:720px){.svpn-stats{grid-template-columns:repeat(2,minmax(0,1fr))}.svpn-form{grid-template-columns:1fr}}.svpn-section-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:16px}.svpn-section-head h3{margin:0}.svpn-section-head p{margin:5px 0 0;color:var(--muted);font-size:12px}.svpn-count{border:1px solid var(--line);background:var(--surface2);border-radius:999px;padding:6px 11px;font-size:12px;color:var(--muted)}.svpn-toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:0 0 14px}.svpn-search{display:flex;align-items:center;gap:9px;min-width:min(100%,280px);flex:1;padding:0 12px;border:1px solid var(--line);border-radius:12px;background:var(--surface);color:var(--muted)}.svpn-search input{width:100%;min-width:0;height:42px;border:0!important;outline:0!important;background:transparent!important;color:var(--text)!important;box-shadow:none!important}.svpn-select{min-width:160px;height:44px;padding:0 12px;border:1px solid var(--line);border-radius:12px;background:var(--surface);color:var(--text)}.svpn-payment-card{padding:22px}.svpn-secure-tag{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line);background:var(--surface);border-radius:999px;padding:7px 11px;color:var(--success);font-size:11px}.svpn-payment-form{display:grid;gap:18px}.svpn-payment-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.svpn-field{display:grid;align-content:start;gap:8px;min-width:0;color:var(--text);font-size:13px;font-weight:650}.svpn-field small{font-size:10px;font-weight:400;color:var(--muted)}.svpn-input-wrap{display:flex;align-items:center;gap:10px;min-width:0;height:50px;padding:0 13px;border:1px solid var(--line);border-radius:13px;background:var(--surface);color:var(--muted);transition:border-color .2s,box-shadow .2s,background .2s}.svpn-input-wrap:focus-within{border-color:var(--accent);box-shadow:0 0 0 3px var(--glow);background:var(--surface2)}.svpn-input-wrap input{width:100%;min-width:0;height:100%;padding:0;border:0!important;outline:0!important;background:transparent!important;color:var(--text)!important;box-shadow:none!important;font-size:13px}.svpn-input-wrap input::placeholder{color:var(--muted);opacity:.7}.svpn-payment-footer{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;padding-top:16px;border-top:1px solid var(--line)}.svpn-payment-footer>span{display:flex;align-items:center;gap:7px;color:var(--muted);font-size:11px}.svpn-save-btn{display:inline-flex;align-items:center;gap:8px;min-height:44px;padding-inline:20px}@media(max-width:900px){.svpn-payment-grid{grid-template-columns:1fr 1fr}.svpn-payment-grid .svpn-field:first-child{grid-column:1/-1}}@media(max-width:600px){.svpn-payment-card{padding:16px}.svpn-payment-grid{grid-template-columns:1fr}.svpn-payment-grid .svpn-field:first-child{grid-column:auto}.svpn-payment-footer{align-items:stretch}.svpn-save-btn{justify-content:center;width:100%}.svpn-toolbar{align-items:stretch}.svpn-select{width:100%}}.svpn-plan-form{display:grid;gap:18px}.svpn-plan-form-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;grid-column:1/-1}.svpn-plan-form-head h3{margin:0}.svpn-plan-form-head p{margin:5px 0 0;color:var(--muted);font-size:12px}.svpn-plan-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:15px}.svpn-plan-grid .svpn-field{min-width:0}.svpn-plan-grid .svpn-input-wrap select{width:100%;min-width:0;height:100%;border:0!important;outline:0!important;background:transparent!important;color:var(--text)!important;box-shadow:none!important;font-size:12px;appearance:auto}.svpn-plan-grid .svpn-input-wrap select option{background:var(--panel-solid);color:var(--text)}.svpn-plan-form .svpn-form-actions{padding-top:15px;border-top:1px solid var(--line)}@media(max-width:900px){.svpn-plan-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:600px){.svpn-plan-grid{grid-template-columns:1fr}.svpn-plan-form{padding:15px}.svpn-plan-form .svpn-form-actions{flex-direction:column-reverse}.svpn-plan-form .svpn-form-actions .btn{width:100%;justify-content:center}}';
    return el('div',{className:'page svpn-page'},
        el('style',null,css),
        el('div',{className:'svpn-head'},
            el('div',{className:'svpn-heading'},
                el('div',{className:'svpn-heading-icon'},el(Ico,{n:'app',size:22})),
                el('div',null,el('h2',null,T('مدیریت برنامه StableVPN','StableVPN App')),el('p',null,T('مدیریت کاربران، سفارش‌ها، پلن‌ها و اشتراک‌ها','Manage users, orders, plans and subscriptions')))
            ),
            btn(T('به‌روزرسانی','Refresh'),load)
        ),
        el('nav',{className:'svpn-tabs'},...tabs.map(t => el('button',{key:t[0],type:'button',className:'btn '+(tab===t[0]?'on':'secondary'),onClick:() => setTab(t[0])},el(Ico,{n:t[2],size:15}),t[1]))),
        error && data ? el('div',{className:'alert warning'},error) : null,
        content
    );
}

const HIGH_TRAFFIC_THRESHOLD = 0.80, NEAR_TRAFFIC_THRESHOLD = 0.90;
const navItems = [
    { id: 'overview', icon: '◈', en: 'Dashboard', fa: 'داشبورد', group: 'MAIN' },
    { id: 'monitoring', icon: 'server', en: 'Monitoring', fa: 'مانیتورینگ', group: 'MAIN', perm: 'view_monitoring' },
    { id: 'clients', icon: '◎', en: 'Clients', fa: 'کلاینت‌ها', group: 'MANAGEMENT', perm: 'view_clients' },
    { id: 'app', icon: 'app', en: 'App', fa: 'برنامه', group: 'MANAGEMENT', owner: true },
    { id: 'panels', icon: '▦', en: 'Panels', fa: 'پنل‌ها', group: 'MANAGEMENT', owner: true }, { id: 'admins', icon: 'admins', en: 'Admins', fa: 'مدیران', group: 'MANAGEMENT', owner: true },
    { id: 'trafficHistory', icon: 'activity', en: 'Traffic History', fa: 'تاریخچه ترافیک', group: 'SALES', perm: 'view_reports' },
    { id: 'bulkTraffic', icon: 'package', en: 'Buy Traffic', fa: 'خرید ترافیک', group: 'SALES', perm: ['view_traffic_orders', 'buy_bulk_traffic'] },
    { id: 'sales', icon: 'sales', en: 'Sales Ledger', fa: 'ثبت فروش', group: 'SALES', perm: 'manage_own_sales' },
    { id: 'dataHealth', icon: 'shieldCheck', en: 'Data Health', fa: 'سلامت داده', group: 'MANAGEMENT', owner: true },
    { id: 'settings', icon: '⚙', en: 'Settings', fa: 'تنظیمات', group: 'SETTINGS' }
]
const translations = {
    fa: { app: 'برنامه', myApi: 'API من', sales: 'ثبت فروش', dataHealth: 'سلامت داده', trafficHistory: 'تاریخچه ترافیک', bulkTraffic: 'خرید ترافیک', domains: 'دامنه و SSL', overview: 'داشبورد', monitoring: 'مانیتورینگ', clients: 'کلاینت‌ها', online: 'کلاینت‌های آنلاین', admins: 'ادمین‌ها', panels: 'پنل', audit: 'گزارش فعالیت', backup: 'بکاپ و بازیابی', bot: 'ربات / API', telegram: 'بکاپ تلگرام', settings: 'تنظیمات', subtitle: 'مرکز مدیریت و مانیتورینگ AMPanel', welcome: 'کنترل کامل سرویس‌ها، کاربران و پنل‌ها در یک فضای یکپارچه.', refresh: 'بروزرسانی', newClient: 'کلاینت جدید', totalClients: 'کل کلاینت‌ها', onlineNow: 'آنلاین اکنون', panelsCount: 'پنل‌های متصل', adminsCount: 'ادمین‌ها', quickAccess: 'دسترسی سریع', recentActivity: 'فعالیت اخیر', clientsTitle: 'مدیریت کلاینت‌ها', clientsDesc: 'کلاینت‌های ثبت‌شده، وضعیت آنلاین و مصرف آن‌ها در پنل‌های متصل.', search: 'جستجو...', email: 'شناسه / ایمیل', panel: 'پنل', admin: 'ادمین', volume: 'حجم', used: 'مصرف', expiry: 'انقضا', status: 'وضعیت', actions: 'عملیات', active: 'فعال', disabled: 'غیرفعال', expired: 'منقضی', external: 'خارجی', edit: 'ویرایش', delete: 'حذف', cancel: 'انصراف', save: 'ذخیره تغییرات', create: 'ایجاد', loading: 'در حال بارگذاری...', noData: 'داده‌ای وجود ندارد', noDataDesc: 'هنوز اطلاعاتی برای نمایش در این بخش وجود ندارد.', settingsTitle: 'شخصی‌سازی تجربه کاربری', settingsDesc: 'ظاهر، زبان و افکت‌های پنل را مطابق سلیقه خود تنظیم کنید.', theme: 'تم رابط کاربری', background: 'پس‌زمینه متحرک', language: 'زبان', effects: 'شدت افکت‌ها', animations: 'فعال‌سازی انیمیشن‌ها', reduced: 'کاهش حرکت (دسترسی‌پذیری)', midnight: 'Midnight Neon', aurora: 'Aurora Glass', pearl: 'Pearl Luxury', bgAurora: 'Aurora waves', bgMesh: 'Mesh gradient', bgStars: 'Starfield', bgGrid: 'Animated grid', bgOff: 'خاموش', login: 'ورود به پنل', username: 'نام کاربری', password: 'رمز عبور', signIn: 'ورود امن', loginDesc: 'برای ادامه، اطلاعات حساب خود را وارد کنید.', logout: 'خروج', owner: 'مالک', administrator: 'ادمین', add: 'افزودن', confirmDelete: 'از حذف این مورد مطمئن هستید؟', onlineStatus: 'وضعیت اتصال', lastChecked: 'آخرین بررسی', failedLoad: 'دریافت اطلاعات ناموفق بود', choosePanel: 'انتخاب پنل', name: 'نام', url: 'آدرس پنل', port: 'پورت (اختیاری)', basePath: 'مسیر پایه (اختیاری)', panelUser: 'نام کاربری پنل', panelPass: 'رمز پنل', apiToken: 'API Token (اختیاری)', verifySsl: 'بررسی گواهی SSL', host: 'آدرس هاست کانفیگ', subUrl: 'آدرس ساب 3x-ui', days: 'مدت (روز؛ صفر=بدون انقضا)', inbounds: 'اینباندها', all: 'همه', volumeGb: 'حجم (GB)', enabled: 'فعال', maxClients: 'حداکثر کلاینت‌ها', quota: 'اعتبار مصرفی ادمین (GB)', created: 'ایجاد شده', lastLogin: 'آخرین ورود', test: 'تست اتصال', backupPassword: 'رمز بکاپ (اختیاری)', createBackup: 'ساخت بکاپ', restore: 'بازیابی بکاپ', download: 'دانلود فایل', token: 'توکن ربات', chatId: 'Chat ID', interval: 'فاصله بکاپ', testSend: 'تست ارسال', saveSettings: 'ذخیره تنظیمات', refreshData: 'بروزرسانی اطلاعات', statusOk: 'متصل', statusBad: 'ناموفق', noPermission: 'این بخش فقط برای مالک در دسترس است.', hello: 'خوش آمدید', quickClients: 'مدیریت کلاینت‌ها', quickPanels: 'پنل', quickAdmins: 'مدیریت ادمین‌ها', appearance: 'ظاهر پنل', subLink: 'لینک اشتراک', copy: 'کپی', resetSub: 'تولید لینک جدید', success: 'عملیات با موفقیت انجام شد', unknown: 'نامشخص', totalTraffic: 'مصرف کل ثبت‌شده', onlineDescription: 'وضعیت آنلاین زنده از API پنل‌های 3x-ui دریافت می‌شود.', loginRequired: 'لطفاً دوباره وارد شوید.', save: 'ذخیره', clientCreated: 'کاربر ایجاد شد', clientUpdated: 'کاربر بروزرسانی شد', deleteClient: 'حذف کاربر', newAdmin: 'ادمین جدید', newPanel: 'اتصال جدید', role: 'نقش', traffic: 'ترافیک', details: 'جزئیات', enabledBackup: 'بکاپ خودکار فعال', disableBackup: 'بکاپ خودکار غیرفعال', intervalHours: 'ساعت', restoreWarning: 'بازیابی، اطلاعات فعلی جداول را جایگزین می‌کند. قبل از ادامه بکاپ بگیرید.', uploadJson: 'محتوای فایل بکاپ JSON', showPassword: 'نمایش رمز', hidePassword: 'مخفی کردن', filter: 'فیلتر', refreshHint: 'داده‌ها از API واقعی برنامه خوانده می‌شوند.' },
    en: { app: 'App', myApi: 'My API', sales: 'Sales Ledger', dataHealth: 'Data Health', trafficHistory: 'Traffic History', bulkTraffic: 'Buy Traffic', domains: 'Domains & SSL', overview: 'Dashboard', monitoring: 'Monitoring', clients: 'Clients', online: 'Online clients', admins: 'Admins', panels: 'Panel', audit: 'Audit log', backup: 'Backup & restore', bot: 'Bot API', telegram: 'Telegram backup', settings: 'Settings', subtitle: 'AMPanel control & monitoring', welcome: 'Manage services, clients, and connected panels from one unified workspace.', refresh: 'Refresh', newClient: 'New client', totalClients: 'Total clients', onlineNow: 'Online now', panelsCount: 'Connected panels', adminsCount: 'Admins', quickAccess: 'Quick access', recentActivity: 'Recent activity', clientsTitle: 'Client management', clientsDesc: 'Registered clients and usage across connected panels.', search: 'Search...', email: 'Email / identifier', panel: 'Panel', admin: 'Admin', volume: 'Volume', used: 'Used', expiry: 'Expiry', status: 'Status', actions: 'Actions', active: 'Active', disabled: 'Disabled', expired: 'Expired', external: 'External', edit: 'Edit', delete: 'Delete', cancel: 'Cancel', save: 'Save changes', create: 'Create', loading: 'Loading...', noData: 'Nothing here yet', noDataDesc: 'There is no data to display in this section yet.', settingsTitle: 'Personalize your workspace', settingsDesc: 'Tune the panel theme, language, and visual effects to your preference.', theme: 'Interface theme', background: 'Animated background', language: 'Language', effects: 'Effect intensity', animations: 'Enable animations', reduced: 'Reduce motion (accessibility)', midnight: 'Midnight Neon', aurora: 'Aurora Glass', pearl: 'Pearl Luxury', bgAurora: 'Aurora waves', bgMesh: 'Mesh gradient', bgStars: 'Starfield', bgGrid: 'Animated grid', bgOff: 'Off', login: 'Sign in', username: 'Username', password: 'Password', signIn: 'Secure sign in', loginDesc: 'Enter your account credentials to continue.', logout: 'Sign out', owner: 'Owner', administrator: 'Administrator', add: 'Add', confirmDelete: 'Are you sure you want to delete this item?', onlineStatus: 'Connection status', lastChecked: 'Last checked', failedLoad: 'Could not load data', choosePanel: 'Choose panel', name: 'Name', url: 'Panel URL', port: 'Port (optional)', basePath: 'Base path (optional)', panelUser: 'Panel username', panelPass: 'Panel password', apiToken: 'API Token (optional)', verifySsl: 'Verify SSL certificate', host: 'Config host', subUrl: '3x-ui subscription URL', days: 'Duration (days; 0 = unlimited)', inbounds: 'Inbounds', all: 'All', volumeGb: 'Volume (GB)', enabled: 'Enabled', maxClients: 'Maximum clients', quota: 'Admin traffic credit (GB)', created: 'Created', lastLogin: 'Last login', test: 'Test connection', backupPassword: 'Backup password (optional)', createBackup: 'Create backup', restore: 'Restore backup', download: 'Download file', token: 'Bot token', chatId: 'Chat ID', interval: 'Backup interval', testSend: 'Test delivery', saveSettings: 'Save settings', refreshData: 'Refresh data', statusOk: 'Connected', statusBad: 'Failed', noPermission: 'This section is available to the owner only.', hello: 'Welcome back', quickClients: 'Manage clients', quickPanels: 'Panel', quickAdmins: 'Manage admins', appearance: 'Appearance', subLink: 'Subscription link', copy: 'Copy', resetSub: 'Regenerate link', success: 'Action completed successfully', unknown: 'Unknown', totalTraffic: 'Recorded total usage', onlineDescription: 'Live status is read from connected 3x-ui APIs.', loginRequired: 'Please sign in again.', save: 'Save', clientCreated: 'Client created', clientUpdated: 'Client updated', deleteClient: 'Delete client', newAdmin: 'New administrator', newPanel: 'New connection', role: 'Role', traffic: 'Traffic', details: 'Details', enabledBackup: 'Automatic backup enabled', disableBackup: 'Automatic backup disabled', intervalHours: 'hours', restoreWarning: 'Restore replaces current table data. Create a backup before continuing.', uploadJson: 'Backup JSON contents', showPassword: 'Show password', hidePassword: 'Hide', filter: 'Filter', refreshHint: 'Data is loaded from the real application API.' }
};
/* ===================== Monitoring page (pro) ===================== */
const MonFmt = {
    bytes: (v, d = 1) => { v = Number(v); if (!Number.isFinite(v)) return '—'; const u = ['B', 'KB', 'MB', 'GB', 'TB', 'PB']; let i = 0, a = Math.abs(v); while (a >= 1024 && i < u.length - 1) { a /= 1024; i++; } return (v < 0 ? '-' : '') + a.toFixed(i === 0 ? 0 : d) + ' ' + u[i]; },
    rate: v => { v = Number(v); if (!Number.isFinite(v)) return '—'; const bits = v * 8; if (bits >= 1e9) return (bits / 1e9).toFixed(2) + ' Gbps'; if (bits >= 1e6) return (bits / 1e6).toFixed(1) + ' Mbps'; if (bits >= 1e3) return (bits / 1e3).toFixed(0) + ' Kbps'; return bits.toFixed(0) + ' bps'; },
    pct: (v, d = 1) => v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toFixed(d) + '%',
    dur: (s, fa) => { s = Math.max(0, Math.floor(Number(s) || 0)); const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); const L = fa ? ['روز', 'ساعت', 'دقیقه', 'ثانیه'] : ['d', 'h', 'm', 's']; if (d) return `${d}${fa ? ' ' : ''}${L[0]} ${h}${fa ? ' ' : ''}${L[1]}`; if (h) return `${h}${fa ? ' ' : ''}${L[1]} ${m}${fa ? ' ' : ''}${L[2]}`; if (m) return `${m}${fa ? ' ' : ''}${L[2]}`; return `${s}${fa ? ' ' : ''}${L[3]}`; },
    ago: (ts, fa) => { if (!ts) return '—'; const s = Math.max(0, Math.floor(Date.now() / 1000 - ts)); if (s < 10) return fa ? 'همین الان' : 'just now'; return MonFmt.dur(s, fa) + (fa ? ' پیش' : ' ago'); },
    level: (v, warn = 70, crit = 90) => v == null ? 'na' : v >= crit ? 'crit' : v >= warn ? 'warn' : 'ok'
};
const MON_RANGES = [['live', 'Live', 'زنده'], ['1', '1H', '۱ ساعت'], ['6', '6H', '۶ ساعت'], ['24', '24H', '۲۴ ساعت'], ['168', '7D', '۷ روز'], ['720', '30D', '۳۰ روز']];
const MON_INTERVALS = [3, 5, 10, 30];

/* ===================== Role / account policy editor ===================== */
const POLICY_DEPS = { edit_volume: 'edit_clients', edit_expiry: 'edit_clients', toggle_clients: 'edit_clients' };
const POLICY_PRESETS = [
    { id: 'readonly', fa: 'فقط مشاهده', en: 'Read-only', pick: p => (p.key.startsWith('view_') && !['view_sub_links', 'view_configs'].includes(p.key)) || p.key === 'change_own_password' },
    { id: 'default', fa: 'پیش‌فرض نقش', en: 'Role default', pick: null },
    { id: 'full', fa: 'دسترسی کامل', en: 'Full access', pick: () => true },
    { id: 'none', fa: 'هیچ‌کدام', en: 'Nothing', pick: () => false }
];
function PolicyEditor({ catalog, value, onChange, rtl, role }) {
    const [q, setQ] = useState('');
    const perms = catalog?.permissions || [], groups = catalog?.groups || [], limits = catalog?.limits || [];
    if (!perms.length) return React.createElement('div', { className: 'small-muted' }, rtl ? 'در حال بارگذاری فهرست قابلیت‌ها…' : 'Loading capabilities…');
    const v = value || {}, lim = v.limits || {}, r = role === 'manager' ? 'manager' : 'admin';
    const lbl = p => rtl ? p.fa : p.en, hint = p => rtl ? p.hint_fa : p.hint_en;
    const needle = q.trim().toLowerCase();
    const match = p => !needle || (p.fa + ' ' + p.en + ' ' + p.hint_fa + ' ' + p.hint_en + ' ' + p.key).toLowerCase().includes(needle);
    const setMany = (keys, on) => { const n = { ...v }; keys.forEach(k => { n[k] = on; }); onChange(n); };
    const preset = pr => { const n = { ...v }; perms.forEach(p => { n[p.key] = pr.pick ? !!pr.pick(p) : !!p[r]; }); if (!pr.pick || pr.id === 'default') n.limits = Object.fromEntries(limits.map(l => [l.key, l[r] || 0])); onChange(n); };
    const total = perms.length, on = perms.filter(p => v[p.key]).length;
    const limVisible = limits.filter(l => !needle || (l.fa + ' ' + l.en + ' ' + l.key + ' limit سقف محدودیت').toLowerCase().includes(needle));
    return React.createElement('div', { className: 'perm-editor' },
        React.createElement('div', { className: 'perm-top' },
            React.createElement('div', { className: 'perm-meter' },
                React.createElement('strong', null, (rtl ? 'فعال: ' : 'Enabled: ') + on.toLocaleString(rtl ? 'fa-IR' : 'en-US') + ' / ' + total.toLocaleString(rtl ? 'fa-IR' : 'en-US')),
                React.createElement('div', { className: 'perm-bar' }, React.createElement('span', { style: { width: (on / total * 100) + '%' } }))),
            React.createElement('input', { className: 'perm-search', type: 'search', placeholder: rtl ? 'جست‌وجوی قابلیت…' : 'Search capabilities…', value: q, onChange: e => setQ(e.target.value) })),
        React.createElement('div', { className: 'perm-presets' }, React.createElement('span', { className: 'small-muted' }, rtl ? 'قالب سریع:' : 'Quick preset:'),
            ...POLICY_PRESETS.map(pr => React.createElement('button', { type: 'button', className: 'btn ghost perm-chip', key: pr.id, onClick: () => preset(pr) }, rtl ? pr.fa : pr.en))),
        ...groups.map(g => {
            const items = perms.filter(p => p.group === g.id && match(p));
            if (!items.length) return null;
            const all = perms.filter(p => p.group === g.id), gon = all.filter(p => v[p.key]).length;
            return React.createElement('section', { className: 'perm-group', key: g.id },
                React.createElement('header', { className: 'perm-group-head' },
                    React.createElement('h5', null, rtl ? g.fa : g.en, React.createElement('span', { className: 'perm-count' }, gon + '/' + all.length)),
                    React.createElement('div', { className: 'perm-group-actions' },
                        React.createElement('button', { type: 'button', className: 'perm-mini', onClick: () => setMany(all.map(p => p.key), true) }, rtl ? 'همه' : 'All'),
                        React.createElement('button', { type: 'button', className: 'perm-mini', onClick: () => setMany(all.map(p => p.key), false) }, rtl ? 'هیچ' : 'None'))),
                React.createElement('div', { className: 'perm-grid2' }, ...items.map(p => {
                    const dep = POLICY_DEPS[p.key], depOff = dep && !v[dep];
                    return React.createElement('label', { className: 'perm-row' + (v[p.key] ? ' is-on' : '') + (depOff ? ' is-dep' : ''), key: p.key },
                        React.createElement('span', { className: 'perm-text' }, React.createElement('b', null, lbl(p)), React.createElement('small', null, hint(p) + (depOff ? (rtl ? ' — نیازمند «ویرایش کاربران»' : ' — needs “Edit clients”') : ''))),
                        React.createElement('span', { className: 'sw' }, React.createElement('input', { type: 'checkbox', checked: !!v[p.key], onChange: e => onChange({ ...v, [p.key]: e.target.checked }) }), React.createElement('i', null)));
                })));
        }),
        limVisible.length > 0 && React.createElement('section', { className: 'perm-group' },
            React.createElement('header', { className: 'perm-group-head' }, React.createElement('h5', null, rtl ? 'سقف‌ها و محدودیت‌ها' : 'Limits & quotas'), React.createElement('span', { className: 'small-muted' }, rtl ? '۰ = بدون محدودیت' : '0 = no limit')),
            React.createElement('div', { className: 'perm-grid2' }, ...limVisible.map(l => React.createElement('label', { className: 'perm-row perm-limit', key: l.key },
                React.createElement('span', { className: 'perm-text' }, React.createElement('b', null, rtl ? l.fa : l.en), React.createElement('small', null, rtl ? l.unit_fa : l.unit_en)),
                React.createElement('input', { type: 'number', min: 0, max: l.max, step: 1, value: lim[l.key] ?? 0, onChange: e => onChange({ ...v, limits: { ...lim, [l.key]: Math.max(0, Math.min(l.max, Math.floor(Number(e.target.value) || 0))) } }) }))))),
        !!needle && !perms.some(match) && !limVisible.length && React.createElement('div', { className: 'empty' }, rtl ? 'قابلیتی با این عبارت پیدا نشد' : 'No capability matches'));
}

function MonSpark({ points, color, height = 64, fmt, labelFor, min0 = true, max0 }) {
    const h = React.createElement, ref = useRef(null), [hover, setHover] = useState(null);
    const id = useMemo(() => 'g' + Math.random().toString(36).slice(2, 8), []);
    const vals = points.map(p => p.v);
    if (vals.length < 2) return h('div', { className: 'mon-spark-empty' }, '—');
    const lo = min0 ? 0 : Math.min(...vals), hi = Math.max(max0 || 0, ...vals, lo + 1e-9);
    const X = i => i / (vals.length - 1) * 100, Y = v => 36 - (v - lo) / (hi - lo || 1) * 32;
    const line = vals.map((v, i) => `${X(i).toFixed(2)},${Y(v).toFixed(2)}`).join(' ');
    const move = e => { const r = ref.current.getBoundingClientRect(); const cx = (e.touches ? e.touches[0].clientX : e.clientX); const f = Math.min(1, Math.max(0, (cx - r.left) / r.width)); setHover(Math.round(f * (vals.length - 1))); };
    return h('div', { className: 'mon-spark-wrap', style: { height } },
        h('svg', { ref, viewBox: '0 0 100 38', preserveAspectRatio: 'none', className: 'mon-spark', onMouseMove: move, onTouchMove: move, onMouseLeave: () => setHover(null), onTouchEnd: () => setHover(null) },
            h('defs', null, h('linearGradient', { id, x1: 0, y1: 0, x2: 0, y2: 1 }, h('stop', { offset: '0%', stopColor: color, stopOpacity: .32 }), h('stop', { offset: '100%', stopColor: color, stopOpacity: 0 }))),
            h('polygon', { points: `0,38 ${line} 100,38`, fill: `url(#${id})` }),
            h('polyline', { points: line, fill: 'none', stroke: color, strokeWidth: 1.6, strokeLinecap: 'round', strokeLinejoin: 'round', vectorEffect: 'non-scaling-stroke' }),
            hover != null && h('line', { x1: X(hover), x2: X(hover), y1: 0, y2: 38, stroke: color, strokeOpacity: .5, strokeWidth: 1, vectorEffect: 'non-scaling-stroke', strokeDasharray: '3 3' })),
        hover != null && h('div', { className: 'mon-tip', style: { insetInlineStart: Math.min(78, Math.max(0, X(hover) - 11)) + '%' } },
            h('b', null, fmt(vals[hover])), h('span', null, labelFor ? labelFor(points[hover].t) : '')));
}

function MonGauge({ value, level, size = 74, label }) {
    const h = React.createElement, r = 15.5, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, Number(value) || 0));
    return h('svg', { viewBox: '0 0 40 40', width: size, height: size, className: 'mon-gauge ' + level, role: 'img', 'aria-label': label },
        h('circle', { cx: 20, cy: 20, r, className: 'mon-gauge-bg' }),
        h('circle', { cx: 20, cy: 20, r, className: 'mon-gauge-fg', strokeDasharray: `${c * v / 100} ${c}`, transform: 'rotate(-90 20 20)' }),
        h('text', { x: 20, y: 22.6, textAnchor: 'middle', className: 'mon-gauge-t' }, value == null ? '—' : Math.round(v)));
}

function MonBar({ value, level, thin }) {
    return React.createElement('div', { className: 'mon-bar' + (thin ? ' thin' : '') + ' ' + (level || MonFmt.level(value)) }, React.createElement('span', { style: { width: Math.max(0, Math.min(100, Number(value) || 0)) + '%' } }));
}

/* Update stage: ring progress, step nodes, orbiting motes and a core tile.
   States: idle (preview) · run (progress) · ok · fail. Drawn in pure SVG/CSS. */
function UpdateReactor({ state, pct, step, steps, label }) {
    const h = React.createElement;
    const R = 92, C = 2 * Math.PI * R;
    const n = Math.max(1, steps || 7), cur = Math.min(n, Math.max(0, step || 0));
    const p = Math.max(0, Math.min(100, Number(pct) || 0));
    const indet = state === 'run' && p === 0;
    const off = state === 'ok' ? 0 : C * (1 - p / 100);
    const nodes = Array.from({ length: n }, (_, i) => {
        const a = -Math.PI / 2 + (i / n) * Math.PI * 2;
        const done = state === 'ok' || (state === 'run' && i < cur);
        const now = state === 'run' && i === cur;
        const failed = state === 'fail' && i === cur;
        return h('circle', { key: 'n' + i, className: 'uv-node' + (done ? ' done' : '') + (now ? ' now' : '') + (failed ? ' fail' : ''),
            cx: 120 + R * Math.cos(a), cy: 120 + R * Math.sin(a), r: now ? 4.6 : 3.2 });
    });
    const motes = Array.from({ length: 6 }, (_, i) => {
        const a = (i / 6) * Math.PI * 2;
        return h('circle', { key: 'm' + i, className: 'uv-mote', cx: 120 + 66 * Math.cos(a), cy: 120 + 66 * Math.sin(a), r: 1.5 + (i % 2) * .6 });
    });
    return h('div', { className: 'uv-stage ' + state, role: 'progressbar', 'aria-valuenow': p, 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-label': label },
        h('svg', { viewBox: '0 0 240 240', 'aria-hidden': 'true' },
            h('defs', null,
                h('linearGradient', { id: 'uvTile', x1: '0', y1: '0', x2: '1', y2: '1' },
                    h('stop', { offset: '0%', stopColor: 'var(--accent)' }), h('stop', { offset: '100%', stopColor: 'var(--accent2)' })),
                h('radialGradient', { id: 'uvGlow', cx: '50%', cy: '50%', r: '50%' },
                    h('stop', { offset: '0%', stopColor: 'currentColor', stopOpacity: '.32' }), h('stop', { offset: '100%', stopColor: 'currentColor', stopOpacity: '0' }))),
            h('circle', { className: 'uv-glow', cx: 120, cy: 120, r: 116, fill: 'url(#uvGlow)' }),
            h('circle', { className: 'uv-dots', cx: 120, cy: 120, r: 110 }),
            h('g', { transform: 'rotate(-90 120 120)' },
                h('circle', { className: 'uv-track', cx: 120, cy: 120, r: R }),
                h('circle', { className: 'uv-prog' + (indet ? ' indet' : ''), cx: 120, cy: 120, r: R,
                    strokeDasharray: indet ? undefined : C, strokeDashoffset: indet ? undefined : off })),
            nodes,
            h('g', { className: 'uv-orbit' }, motes),
            h('circle', { className: 'uv-ripple', cx: 120, cy: 120, r: 70 }),
            h('g', { className: 'uv-core' },
                h('rect', { className: 'uv-tile', x: 86, y: 86, width: 68, height: 68, rx: 20, fill: 'url(#uvTile)' }),
                h('rect', { className: 'uv-shine', x: 86, y: 86, width: 68, height: 30, rx: 20 }),
                h('g', { className: 'uv-up' }, h('path', { d: 'M120 114 V138 M110 124 L120 114 L130 124' })),
                h('path', { className: 'uv-ok', d: 'M105 122 L116 133 L136 111' }),
                h('path', { className: 'uv-fail', d: 'M109 109 L131 131 M131 109 L109 131' }))),
        h('div', { className: 'upd-bar' }, h('i', { style: { width: (state === 'ok' ? 100 : state === 'idle' ? 0 : Math.max(4, p)) + '%' } })));
}

// Restore animations: ring (upload), scanning card (check), wave grid (apply), check mark (done).
function RestoreAnim({ rtl, phase, mode, pct }) {
    const h = React.createElement;
    const T = (en, fa) => rtl ? fa : en;
    if (phase === 'upload') {
        const R = 46, C = 2 * Math.PI * R, p = Math.max(0, Math.min(100, pct || 0));
        return h('div', { className: 'ra-stage' },
            h('div', { className: 'ra-ring' },
                h('svg', { viewBox: '0 0 120 120', width: 120, height: 120, 'aria-hidden': 'true' },
                    h('circle', { className: 'ra-ring-dash', cx: 60, cy: 60, r: 56 }),
                    h('circle', { className: 'ra-ring-track', cx: 60, cy: 60, r: R }),
                    h('circle', { className: 'ra-ring-fg', cx: 60, cy: 60, r: R, strokeDasharray: C, strokeDashoffset: C * (1 - p / 100) })),
                h('div', { className: 'ra-ring-num' }, Math.round(p) + '%')),
            h('p', { className: 'ra-msg' }, T('Sending file…', 'در حال ارسال فایل…')));
    }
    if (phase === 'work') {
        if (mode === 'apply') {
            return h('div', { className: 'ra-stage' },
                h('div', { className: 'ra-grid' }, Array.from({ length: 32 }, (_, i) => h('span', { key: i, className: 'ra-cell', style: { '--i': i } }))),
                h('p', { className: 'ra-msg' }, T('Writing data into the database…', 'در حال نوشتن اطلاعات در دیتابیس…')));
        }
        return h('div', { className: 'ra-stage' },
            h('div', { className: 'ra-doc' }, h('span', { className: 'ra-beam' }), h('i'), h('i'), h('i'), h('i')),
            h('p', { className: 'ra-msg' }, T('Checking file structure…', 'در حال بررسی ساختار فایل…')));
    }
    return h('div', { className: 'ra-stage ra-done' },
        h('div', { className: 'ra-check' }, h('svg', { viewBox: '0 0 48 48', width: 56, height: 56, 'aria-hidden': 'true' }, h('path', { d: 'M14 25 L21 32 L35 17' }))),
        h('p', { className: 'ra-msg' }, mode === 'apply' ? T('Restore completed', 'بازیابی انجام شد') : T('File is ready to restore', 'فایل آماده‌ی بازیابی است')));
}

// Update animation: a glowing gradient line with one node per install step, a pulsing current node,
// a big percentage and a status line. Same props as before; state is run | ok | fail.
function UpdateLinear({ state, pct, step, steps, label, rtl }) {
    const h = React.createElement;
    const n = Math.max(2, steps || 7), cur = Math.min(n, Math.max(0, step || 0));
    const p = state === 'ok' ? 100 : Math.max(0, Math.min(100, pct || 0));
    const T = (en, fa) => rtl ? fa : en;
    const status = state === 'ok' ? T('Installed successfully', 'نصب با موفقیت انجام شد')
        : state === 'fail' ? T('Installation failed', 'نصب ناموفق بود')
        : T('Installing…', 'در حال نصب…');
    const nodes = Array.from({ length: n }, (_, i) => {
        const done = state === 'ok' || i < cur;
        const now = state === 'run' && i === cur - 1;
        return h('span', { key: i, className: 'lt2-node' + (done ? ' done' : '') + (now ? ' now' : ''),
            style: { insetInlineStart: (i / (n - 1) * 100) + '%' } });
    });
    return h('div', { className: 'lt2 ' + state, dir: rtl ? 'rtl' : 'ltr' },
        h('div', { className: 'lt2-head' },
            h('span', { className: 'lt2-label' }, label),
            h('b', { className: 'lt2-pct', dir: 'ltr' }, Math.round(p) + '%')),
        h('div', { className: 'lt2-track' },
            h('div', { className: 'lt2-fill', style: { width: p + '%' } }),
            h('div', { className: 'lt2-nodes' }, nodes)),
        h('div', { className: 'lt2-foot' },
            h('span', { className: 'lt2-status' },
                state === 'run' ? h('i', { className: 'lt2-spin', 'aria-hidden': true })
                    : h('i', { 'aria-hidden': true }, state === 'ok' ? '✓' : '✕'),
                status),
            h('span', { className: 'lt2-step', dir: 'ltr' }, (rtl ? 'مرحله ' : 'Step ') + cur + ' / ' + n)));
}

function MonitoringPage({ rtl, notify, api, apiUrl, owner }) {
    const h = React.createElement, fa = rtl;
    const T = (en, faTxt) => fa ? faTxt : en;
    const [range, setRange] = useState(() => { try { return localStorage.getItem('mon-range') || '1'; } catch (e) { return '1'; } });
    const [every, setEvery] = useState(() => { try { return Number(localStorage.getItem('mon-every')) || 5; } catch (e) { return 5; } });
    const [paused, setPaused] = useState(false);
    const [m, setM] = useState(null), [err, setErr] = useState(''), [hist, setHist] = useState([]), [live, setLive] = useState([]);
    const [tick, setTick] = useState(0);
    const [bot, setBot] = useState(null), [botBusy, setBotBusy] = useState(false), [botModal, setBotModal] = useState(null);
    const [job, setJob] = useState(null);
    const logRef = useRef(null), alive = useRef(true), inflight = useRef(false);
    useEffect(() => () => { alive.current = false; }, []);
    useEffect(() => { try { localStorage.setItem('mon-range', range); localStorage.setItem('mon-every', String(every)); } catch (e) { } }, [range, every]);

    const loadNow = useRef(null);
    loadNow.current = () => {
        if (inflight.current) return; inflight.current = true;
        api('/api/server-overview').then(v => {
            if (!alive.current) return; setErr(''); setM(v);
            setLive(a => [...a.slice(-119), { t: v.sampled_at, cpu_percent: v.cpu_percent, ram_percent: v.memory?.percent, disk_percent: (v.disks || [])[0]?.percent, net: (v.network || []).reduce((s, x) => s + (x.download_bps || 0) + (x.upload_bps || 0), 0), down: (v.network || []).reduce((s, x) => s + (x.download_bps || 0), 0), up: (v.network || []).reduce((s, x) => s + (x.upload_bps || 0), 0) }]);
        }).catch(e => { if (alive.current) setErr(e.message || 'Host telemetry unavailable'); }).finally(() => { inflight.current = false; });
    };
    useEffect(() => { loadNow.current(); }, []);
    useEffect(() => { if (paused) return; const id = setInterval(() => loadNow.current(), every * 1000); return () => clearInterval(id); }, [paused, every]);
    useEffect(() => { const id = setInterval(() => setTick(x => x + 1), 1000); return () => clearInterval(id); }, []);
    useEffect(() => {
        if (range === 'live') return; let dead = false;
        const go = () => api('/api/server-overview/history?hours=' + range).then(v => { if (!dead) setHist(Array.isArray(v.samples) ? v.samples : []); }).catch(() => { if (!dead) setHist([]); });
        go(); const id = setInterval(go, 60000); return () => { dead = true; clearInterval(id); };
    }, [range]);

    /* ---------- AMPanel GitHub update ---------- */
    const loadBot = () => api('/api/panel-update').then(v => { if (alive.current) setBot(v); return v; }).catch(e => { if (alive.current) setBot({ ok: false, error: e.message }); });
    useEffect(() => { if (!owner) return; loadBot(false); const id = setInterval(() => { if (!document.hidden) loadBot(false); }, 30000); return () => clearInterval(id); }, [owner]);
    const checkBot = async () => { setBotBusy(true); try { const v = await api('/api/panel-update/check', { method: 'POST', body: JSON.stringify({}) }); if (alive.current) setBot(v); notify(v?.available ? T('New GitHub version available', 'نسخه جدید در گیت‌هاب موجود است') : T('GitHub checked — no new version', 'گیت‌هاب بررسی شد؛ نسخه جدیدی نیست'), v?.available ? 'ok' : 'info'); } catch(e) { notify(e.message || 'GitHub check failed', 'error'); } finally { setBotBusy(false); } };
    const pollJob = useRef(null);
    const stopPoll = () => { if (pollJob.current) { clearInterval(pollJob.current); pollJob.current = null; } };
    useEffect(() => stopPoll, []);
    const reloadAfterUpdate = ok => { if (ok) setTimeout(() => window.location.reload(), 3500); };
    const pollOnce = () => api('/api/panel-update/job?since=0').then(async r => { if (!alive.current) return; if (!r.job) { const v = await loadBot(false); if (v?.last && v.last.state !== 'running') { setJob({ state: v.last.ok ? 'ok' : 'failed', ok: !!v.last.ok, steps: 7, step: 7, progress: v.last.ok ? 100 : 0, lines: [{ m: v.last.recovered ? 'Panel restarted; the update was recovered.' : 'Update process finished.' }] }); stopPoll(); setBotBusy(false);  reloadAfterUpdate(!!v.last.ok); } return; } setJob(r.job); if (r.job.state !== 'running') { stopPoll(); loadBot(false); setBotBusy(false); reloadAfterUpdate(r.job.state === 'ok' || !!r.job.ok); } }).catch(() => { });
    const startBot = async () => {
        if (!(await amConfirm(T('Download and install the latest checked commit from GitHub? The panel service will restart. If the health check fails, previous files are restored.', 'آخرین نسخه بررسی‌شده از گیت‌هاب دریافت و نصب شود؟ سرویس پنل ری‌استارت می‌شود و اگر بررسی سلامت ناموفق باشد، فایل‌های قبلی بازگردانی می‌شوند.'), { title: ['Install update?', 'نصب بروزرسانی؟'], okText: ['Install', 'نصب'] }))) return;
        setBotBusy(true); setJob({ state: 'running', lines: [], step: 0, steps: 7, progress: 0 }); setBotModal('run');
        try { await api('/api/panel-update/run', { method: 'POST', body: JSON.stringify({}) }); stopPoll(); pollJob.current = setInterval(pollOnce, 1200); pollOnce(); }
        catch (e) { setBotBusy(false); setJob(null); setBotModal(null); notify(e.message || 'Error', 'error'); }
    };
    useEffect(() => { if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight; }, [job?.lines?.length]);
    useEffect(() => { // resume watching a job that is already running (page reload)
        if (!owner) return;
        api('/api/panel-update/job?since=0').then(r => { if (alive.current && r.job && r.job.state === 'running') { setJob(r.job); setBotModal('run'); setBotBusy(true); stopPoll(); pollJob.current = setInterval(pollOnce, 1200); } }).catch(() => { });
    }, []);

    /* ---------- derived ---------- */
    const mem = m?.memory || {}, swap = m?.swap || {}, cores = m?.cpu_count_logical || 1;
    const netTot = useMemo(() => (m?.network || []).filter(x => x.name !== 'lo').reduce((a, x) => ({ up: a.up + (x.upload_bps || 0), down: a.down + (x.download_bps || 0), sent: a.sent + (x.bytes_sent || 0), recv: a.recv + (x.bytes_recv || 0) }), { up: 0, down: 0, sent: 0, recv: 0 }), [m]);
    const mainDisk = useMemo(() => { const d = m?.disks || []; return d.find(x => x.mountpoint === '/') || d[0] || null; }, [m]);
    const load = m?.load_average;
    const services = m?.services || [];
    const alerts = useMemo(() => {
        const a = []; if (!m || !m.ok) return a;
        const add = (lvl, en, faT) => a.push({ lvl, text: T(en, faT) });
        if (m.cpu_percent >= 90) add('crit', `CPU at ${m.cpu_percent.toFixed(0)}%`, `مصرف CPU به ${m.cpu_percent.toFixed(0)}٪ رسیده`); else if (m.cpu_percent >= 75) add('warn', `High CPU usage (${m.cpu_percent.toFixed(0)}%)`, `مصرف CPU بالاست (${m.cpu_percent.toFixed(0)}٪)`);
        if (mem.percent >= 92) add('crit', `Memory almost full (${mem.percent.toFixed(0)}%)`, `رم تقریباً پر است (${mem.percent.toFixed(0)}٪)`); else if (mem.percent >= 80) add('warn', `High memory usage (${mem.percent.toFixed(0)}%)`, `مصرف رم بالاست (${mem.percent.toFixed(0)}٪)`);
        if (swap.total && swap.percent >= 60) add('warn', `Swap in use (${swap.percent.toFixed(0)}%)`, `سواپ در حال استفاده است (${swap.percent.toFixed(0)}٪)`);
        (m.disks || []).forEach(d => { if (d.percent >= 95) add('crit', `Disk ${d.mountpoint} is ${d.percent.toFixed(0)}% full`, `دیسک ${d.mountpoint} ${d.percent.toFixed(0)}٪ پر است`); else if (d.percent >= 85) add('warn', `Disk ${d.mountpoint} is ${d.percent.toFixed(0)}% full`, `دیسک ${d.mountpoint} ${d.percent.toFixed(0)}٪ پر است`); });
        if (load && load[0] > cores * 1.5) add('warn', `Load average ${load[0].toFixed(2)} exceeds ${cores} cores`, `لود ${load[0].toFixed(2)} از تعداد هسته‌ها (${cores}) بیشتر است`);
        if (m.cpu_temperature_c >= 85) add('crit', `CPU temperature ${m.cpu_temperature_c.toFixed(0)}°C`, `دمای CPU ${m.cpu_temperature_c.toFixed(0)}°C`);
        services.forEach(s => { if (s.exists && !s.active) add('crit', `Service ${s.name} is ${s.state || 'down'}`, `سرویس ${s.name} متوقف است (${s.state || 'down'})`); else if (s.exists && s.substate === 'running' && s.restarts > 3) add('warn', `Service ${s.name} restarted ${s.restarts} times`, `سرویس ${s.name} ${s.restarts} بار ری‌استارت شده`); });
        return a;
    }, [m]);
    const score = useMemo(() => { if (!m || !m.ok) return null; let s = 100; s -= Math.max(0, (m.cpu_percent || 0) - 60) * .6; s -= Math.max(0, (mem.percent || 0) - 70) * .7; s -= Math.max(0, (mainDisk?.percent || 0) - 75) * .8; if (load) s -= Math.max(0, load[0] / cores - 1) * 12; s -= alerts.filter(a => a.lvl === 'crit').length * 12; return Math.max(0, Math.min(100, Math.round(s))); }, [m, alerts]);
    const scoreLvl = score == null ? 'na' : score >= 80 ? 'ok' : score >= 55 ? 'warn' : 'crit';
    const seriesFor = (key) => {
        const map = { cpu: 'cpu_percent', ram: 'ram_percent', disk: 'disk_percent' };
        if (range === 'live') return live.map(x => ({ t: x.t, v: Number(key === 'net' ? x.net : x[map[key]]) || 0 }));
        return hist.map(x => ({ t: x.sampled_at, v: key === 'net' ? (Number(x.download_bps) || 0) + (Number(x.upload_bps) || 0) : Number(x[map[key]]) || 0 }));
    };
    const stats = (pts) => { if (!pts.length) return null; const v = pts.map(p => p.v); return { avg: v.reduce((a, b) => a + b, 0) / v.length, max: Math.max(...v), min: Math.min(...v) }; };
    const labelFor = ts => ts ? (range === '168' || range === '720' ? new Date(ts * 1000).toLocaleString(fa ? 'fa-IR' : undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : new Date(ts * 1000).toLocaleTimeString(fa ? 'fa-IR' : undefined, { hour: '2-digit', minute: '2-digit', second: range === 'live' ? '2-digit' : undefined })) : '';

    const sampleAge = m?.sampled_at ? Math.max(0, Math.floor(Date.now() / 1000 - m.sampled_at)) : null;
    const stale = !paused && sampleAge != null && sampleAge > every * 3 + 5;
    const kpi = (key, title, value, lvl, sub, color, extra) => {
        const pts = seriesFor(key), st = stats(pts), isNet = key === 'net';
        return h('section', { className: 'card mon-kpi ' + lvl, key },
            h('div', { className: 'mon-kpi-top' },
                h('div', null, h('div', { className: 'mon-kpi-title' }, title), h('div', { className: 'mon-kpi-val' }, value), h('div', { className: 'mon-kpi-sub' }, sub)),
                isNet ? null : h(MonGauge, { value: key === 'cpu' ? m.cpu_percent : key === 'ram' ? mem.percent : mainDisk?.percent, level: lvl, label: title })),
            extra || null,
            h(MonSpark, { points: pts, color, fmt: isNet ? MonFmt.rate : v => v.toFixed(1) + '%', labelFor, max0: isNet ? 0 : 100 }),
            h('div', { className: 'mon-kpi-foot' }, st ? [h('span', { key: 'a' }, 'AVG ', h('b', null, isNet ? MonFmt.rate(st.avg) : st.avg.toFixed(1) + '%')), h('span', { key: 'p' }, 'PEAK ', h('b', null, isNet ? MonFmt.rate(st.max) : st.max.toFixed(1) + '%')), h('span', { key: 'n' }, 'MIN ', h('b', null, isNet ? MonFmt.rate(st.min) : st.min.toFixed(1) + '%'))] : h('span', null, T('Collecting history…', 'در حال جمع‌آوری تاریخچه…'))));
    };
    const repo = bot?.repo || {}, last = bot?.last, jobRunning = job?.state === 'running';
    const botReady = bot?.configured;
    const badge = (lvl, txt) => h('span', { className: 'mon-badge ' + lvl }, txt);
    const fmtSize = b => { b = Number(b); if (!Number.isFinite(b) || b <= 0) return ''; return b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB'; };
    const updRow = (k, v) => h('div', { key: k, className: 'mon-upd-row' }, h('span', null, k), h('b', null, v));
    const upToDate = !!(botReady && bot?.repo?.sha && !bot.available);
    const updLvl = jobRunning ? 'warn' : !botReady ? 'na' : bot?.available ? 'warn' : upToDate ? 'ok' : 'na';
    const updText = jobRunning ? T('Updating…', 'در حال آپدیت…') : !botReady ? T('Not configured', 'تنظیم نشده') : bot?.available ? T('New version', 'نسخه جدید') : upToDate ? T('Up to date', 'به‌روز') : T('Checking…', 'در حال بررسی…');


    /* ---------- render ---------- */
    return h('div', { className: 'page monitoring-page mon-pro' },
        h('div', { className: 'mon-head' },
            h('div', { className: 'mon-head-l' },
                h('div', { className: 'eyebrow' }, 'SERVER MONITORING'),
                h('h3', null, T('Monitoring', 'مانیتورینگ')),
                h('div', { className: 'mon-meta' },
                    h('span', { className: 'mon-live ' + (err || stale ? 'bad' : paused ? 'pause' : 'on') }, h('i', null), err ? T('Offline', 'قطع') : paused ? T('Paused', 'متوقف') : stale ? T('Stale', 'کند') : T('Live', 'زنده')),
                    m && m.ok && h('span', null, `${m.os} ${m.os_release || ''} · ${m.architecture}`),
                    m && m.ok && h('span', null, T('Uptime ', 'آپتایم ') + MonFmt.dur(m.uptime_seconds + (m.sampled_at ? Math.max(0, Date.now() / 1000 - m.sampled_at) : 0), fa)),
                    m?.sampled_at && h('span', null, T('Updated ', 'به‌روزرسانی ') + MonFmt.ago(m.sampled_at, fa)))),
            h('div', { className: 'mon-head-r' },
                h('select', { className: 'mon-select', value: every, onChange: e => setEvery(Number(e.target.value)), 'aria-label': 'refresh' }, MON_INTERVALS.map(x => h('option', { key: x, value: x }, T(`Every ${x}s`, `هر ${x} ثانیه`)))),
                h('button', { className: 'btn', onClick: () => setPaused(p => !p), title: paused ? 'Resume' : 'Pause' }, paused ? '▶ ' + T('Resume', 'ادامه') : '❚❚ ' + T('Pause', 'توقف')),
                h('button', { className: 'btn', onClick: () => loadNow.current() }, h(Ico, { n: 'refresh', size: 14 }), ' ', T('Refresh', 'تازه‌سازی')),
                owner && (bot?.available && !jobRunning
                    ? h('button', { className: 'btn primary mon-botbtn mon-botbtn-new', disabled: botBusy, onClick: startBot, title: T('Install the new version and reload the page', 'نصب نسخه جدید و رفرش صفحه') }, h(Ico, { n: 'server', size: 15 }), ' ', T('New version available · Update', 'نسخه جدید اومد · آپدیت'))
                    : h('button', { className: 'btn primary mon-botbtn', onClick: () => { document.getElementById('mon-bot-card')?.scrollIntoView({ behavior: 'smooth', block: 'center' }); }, title: T('Panel update', 'آپدیت پنل') }, h(Ico, { n: 'server', size: 15 }), ' ', T('Update panel', 'آپدیت پنل'))))),

        err && !m ? h('div', { className: 'card mon-error' }, h('strong', null, T('Monitoring unavailable', 'مانیتورینگ در دسترس نیست')), h('p', { className: 'small-muted' }, err), h('p', { className: 'small-muted' }, T('Install psutil on the server: pip install psutil', 'روی سرور psutil را نصب کنید: pip install psutil')))
            : !m ? h('div', { className: 'card' }, h('div', { className: 'mon-skel' }), T('Waiting for live host metrics…', 'در انتظار دریافت معیارهای واقعی…'))
                : h(React.Fragment, null,
                    err && h('div', { className: 'mon-alert warn' }, '⚠ ', T('Connection problem — showing last known data. ', 'مشکل اتصال — آخرین داده نمایش داده می‌شود. '), err),
                    /* overview strip */
                    h('div', { className: 'card mon-overview' },
                        h('div', { className: 'mon-score' }, h(MonGauge, { value: score, level: scoreLvl, size: 96, label: 'health' }),
                            h('div', null, h('div', { className: 'mon-kpi-title' }, T('Health score', 'سلامت سرور')), h('div', { className: 'mon-score-t ' + scoreLvl }, scoreLvl === 'ok' ? T('Healthy', 'سالم') : scoreLvl === 'warn' ? T('Needs attention', 'نیازمند توجه') : T('Critical', 'بحرانی')))),
                        h('div', { className: 'mon-ov-grid' },
                            [[T('Load avg (1/5/15m)', 'لود (۱/۵/۱۵ دقیقه)'), load ? load.map(x => x.toFixed(2)).join(' · ') : '—'],
                            [T('CPU cores', 'هسته‌های CPU'), `${m.cpu_count_physical || '?'} / ${cores} ${T('logical', 'منطقی')}`],
                            [T('Processes', 'پردازش‌ها'), m.process_count],
                            [T('Connections', 'اتصال‌ها'), m.connections ? `${m.connections.established} ${T('active', 'فعال')} · ${m.connections.listen} ${T('listening', 'listen')}` : '—'],
                            [T('CPU temp', 'دمای CPU'), m.cpu_temperature_c != null ? m.cpu_temperature_c.toFixed(0) + '°C' : '—'],
                            [T('Total traffic', 'ترافیک کل'), `↓ ${MonFmt.bytes(netTot.recv)} · ↑ ${MonFmt.bytes(netTot.sent)}`]].map(([k, v]) => h('div', { key: k, className: 'mon-ov-item' }, h('span', null, k), h('b', null, v))))),
                    alerts.length > 0 && h('div', { className: 'mon-alerts' }, alerts.map((a, i) => h('div', { key: i, className: 'mon-alert ' + a.lvl }, a.lvl === 'crit' ? '⛔ ' : '⚠ ', a.text))),
                    /* range tabs */
                    h('div', { className: 'mon-range', role: 'tablist' }, MON_RANGES.map(([k, en, faT]) => h('button', { key: k, role: 'tab', 'aria-selected': range === k, className: range === k ? 'on' : '', onClick: () => setRange(k) }, fa ? faT : en))),
                    /* KPI grid */
                    h('div', { className: 'mon-kpis' },
                        kpi('cpu', 'CPU', MonFmt.pct(m.cpu_percent), MonFmt.level(m.cpu_percent, 70, 90), `${cores} ${T('cores', 'هسته')}${m.cpu_frequency?.current_mhz ? ' · ' + (m.cpu_frequency.current_mhz / 1000).toFixed(2) + ' GHz' : ''}`, 'var(--accent)'),
                        kpi('ram', 'RAM', MonFmt.pct(mem.percent), MonFmt.level(mem.percent, 75, 90), `${MonFmt.bytes(mem.total - mem.available)} / ${MonFmt.bytes(mem.total)}`, 'var(--accent2)'),
                        kpi('disk', T('Disk', 'دیسک') + (mainDisk ? ` (${mainDisk.mountpoint})` : ''), MonFmt.pct(mainDisk?.percent), MonFmt.level(mainDisk?.percent, 80, 92), mainDisk ? `${MonFmt.bytes(mainDisk.used)} / ${MonFmt.bytes(mainDisk.total)} · ${MonFmt.bytes(mainDisk.free)} ${T('free', 'آزاد')}` : '—', 'var(--warning)'),
                        kpi('net', T('Network', 'شبکه'), h('span', { className: 'mon-net-val' }, '↓ ', MonFmt.rate(netTot.down)), 'ok', `↑ ${MonFmt.rate(netTot.up)}`, 'var(--success)')),
                    /* PANEL UPDATE: GitHub only. Checked every few hours; one click installs and reloads. */
                    owner && h('section', { className: 'card mon-upd' + (bot?.available ? ' is-new' : ''), id: 'mon-bot-card' },
                        h('div', { className: 'mon-upd-head' },
                            h('div', { className: 'mon-bot-ico' }, h(Ico, { n: 'server', size: 22 })),
                            h('div', { className: 'mon-upd-title' }, h('h4', null, T('Panel update', 'به‌روزرسانی پنل')),
                                h('p', { className: 'small-muted' }, T('AMPanel is compared with GitHub every few hours. When a new version appears, one click downloads, installs and reloads this page.', 'AMPanel هر چند ساعت با GitHub مقایسه می‌شود. وقتی نسخه جدید بیاید، با یک کلیک دریافت، نصب و این صفحه رفرش می‌شود.'))),
                            h('span', { className: 'mon-upd-chip ' + updLvl }, h('i', null), updText)),
                        bot?.available && !jobRunning ? h('div', { className: 'mon-alert warn mon-upd-new' }, '🆕 ', T('A new version has arrived on GitHub.', 'نسخه جدید از GitHub آمده است.'), bot?.repo?.short_sha ? h('code', { className: 'mono', dir: 'ltr' }, ' ' + bot.repo.short_sha) : null) : null,
                        h('div', { className: 'mon-upd-grid' },
                            h('div', { className: 'mon-upd-box' },
                                h('div', { className: 'mon-upd-label' }, T('Latest on GitHub', 'آخرین نسخه در GitHub')),
                                h('div', { className: 'mon-upd-file' }, h('span', { className: 'mon-upd-zip' }, 'GIT'), h('code', null, bot?.repo?.short_sha || '—')),
                                h('div', { className: 'mon-upd-meta' }, bot?.repo?.message || T('No commit information yet', 'هنوز اطلاعات کامیتی دریافت نشده')),
                                bot?.repo?.checked_at ? h('div', { className: 'mon-upd-meta' }, T('Last check: ', 'آخرین بررسی: ') + MonFmt.ago(bot.repo.checked_at, fa)) : null,
                                bot?.repo?.check_error ? h('div', { className: 'mon-alert warn' }, '⚠ ', String(bot.repo.check_error).slice(0, 200)) : null),
                            h('div', { className: 'mon-upd-box' },
                                h('div', { className: 'mon-upd-label' }, T('Status', 'وضعیت')),
                                h('div', { className: 'mon-upd-rows' },
                                    updRow(T('Installed', 'نسخه نصب‌شده'), h('code', null, bot?.repo?.installed_short_sha || T('unknown', 'نامشخص'))),
                                    updRow(T('Service', 'سرویس'), bot?.service_state && bot.service_state.exists ? badge(bot.service_state.active ? 'ok' : 'crit', bot.service_state.active ? T('running', 'فعال') : (bot.service_state.state || T('stopped', 'متوقف'))) : badge('na', '—')),
                                    updRow(T('Last update', 'آخرین آپدیت'), last ? h(React.Fragment, null, MonFmt.ago(last.at, fa), ' ', badge(last.state === 'running' ? 'warn' : last.ok ? 'ok' : 'crit', last.state === 'running' ? T('running', 'در حال اجرا') : last.ok ? T('success', 'موفق') : last.rolled_back ? T('rolled back', 'بازگردانی شد') : T('failed', 'ناموفق'))) : '—'),
                                    last && last.by ? updRow(T('By', 'توسط'), last.by) : null,
                                    updRow(T('Safety', 'ایمنی'), T('Backup + auto rollback', 'پشتیبان + بازگردانی خودکار'))))),
                        last && !last.ok && last.state !== 'running' && h('div', { className: 'mon-alert crit' }, '⛔ ', last.rolled_back ? T('Last update failed — previous version was restored.', 'آخرین آپدیت ناموفق بود — نسخهٔ قبلی بازگردانده شد.') : T('Last update failed.', 'آخرین آپدیت ناموفق بود.'), last.error ? h('span', { className: 'mono' }, ' ', String(last.error).slice(0, 200)) : null),
                        h('div', { className: 'mon-upd-foot' },
                            h('div', { className: 'mon-upd-actions' },
                                h('button', { className: 'btn', disabled: botBusy || jobRunning, onClick: checkBot }, h(Ico, { n: 'refresh', size: 14 }), ' ', T('Check GitHub', 'بررسی گیت‌هاب')),
                                jobRunning
                                    ? h('button', { className: 'btn primary', onClick: () => setBotModal('run') }, T('View progress', 'مشاهده پیشرفت'))
                                    : h('button', { className: 'btn primary', disabled: !bot?.available || botBusy || !botReady, onClick: startBot }, bot?.available ? T('Update now & reload', 'آپدیت و رفرش') : T('Up to date', 'به‌روز است'))),
                            h('small', { className: 'small-muted' }, T('The panel restarts during the update; this page reloads automatically when it finishes.', 'در زمان آپدیت پنل ری‌استارت می‌شود؛ پس از اتمام، این صفحه خودکار رفرش می‌شود.')))),
                    /* system info */
                    h('section', { className: 'card' }, h('h4', { className: 'mon-h' }, T('System information', 'اطلاعات سیستم')),
                        h('div', { className: 'mon-info' }, [[T('Hostname', 'نام هاست'), m.hostname], [T('OS', 'سیستم‌عامل'), `${m.os} ${m.os_release || ''}`], [T('Kernel', 'کرنل'), m.kernel], [T('Architecture', 'معماری'), m.architecture], ['CPU', m.cpu_model], [T('Python', 'پایتون'), m.python_version], [T('Boot time', 'زمان بوت'), m.boot_time ? new Date(m.boot_time * 1000).toLocaleString(fa ? 'fa-IR' : undefined) : '—'], [T('Server time', 'زمان سرور'), m.current_time ? new Date(m.current_time).toLocaleString(fa ? 'fa-IR' : undefined) : '—'], [T('Panel process', 'پردازش پنل'), m.app ? `PID ${m.app.pid} · ${MonFmt.bytes(m.app.rss)} · ${m.app.threads} ${T('threads', 'thread')}` : '—']].map(([k, v]) => h('div', { key: k }, h('span', null, k), h('b', null, v || '—')))))),

        /* ---- modals ---- */
        (botModal ? ReactDOM.createPortal(h(React.Fragment, null,
        botModal === 'run' && h('div', { className: 'modal-backdrop', onMouseDown: e => { if (e.target === e.currentTarget && !jobRunning) setBotModal(null); } },
            h('div', { className: 'modal mon-modal upd-modal', role: 'dialog', 'aria-modal': 'true', 'aria-live': 'polite' },
                (() => { const pct = Math.round(Math.max(0, Math.min(100, Number(job?.progress ?? (job?.state === 'ok' ? 100 : 0))))); const state = !job || job.state === 'running' ? 'run' : job.ok ? 'ok' : 'fail';
                    return h(UpdateLinear, { state, pct, step: job?.step || 0, steps: job?.steps || 7, label: T('Installation progress', 'پیشرفت نصب'), rtl }); })(),
                h('button', { className: 'upd-close', disabled: jobRunning, 'aria-label': T('Close', 'بستن'), onClick: () => setBotModal(null) }, h('span', { 'aria-hidden': 'true' }, '×')))),
        false,

        ), document.querySelector('.app') || document.body) : null));
}

function CommandPalette({ rtl, onClose, items, notify }) {
    const h = React.createElement;
    const [q, setQ] = useState('');
    const [idx, setIdx] = useState(0);
    const listRef = useRef(null);
    const inputRef = useRef(null);
    const norm = s => String(s || '').toLowerCase().trim();
    const T = (en, fa) => rtl ? fa : en;
    const filtered = useMemo(() => {
        const nq = norm(q);
        if (!nq) return items.filter(it => !it.hidden);
        return items.filter(it => !it.hidden && (norm(it.label) + ' ' + norm(it.keywords) + ' ' + norm(it.group)).includes(nq));
    }, [q, items]);
    useEffect(() => { setIdx(0); if (inputRef.current) inputRef.current.focus(); }, []);
    useEffect(() => { setIdx(0); }, [q]);
    useEffect(() => {
        const onKey = e => {
            if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onClose(); }
            else if (e.key === 'ArrowDown') { e.preventDefault(); setIdx(i => Math.min(filtered.length - 1, i + 1)); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); setIdx(i => Math.max(0, i - 1)); }
            else if (e.key === 'Enter') { e.preventDefault(); const it = filtered[idx]; if (it) { onClose(); try { it.run(); } catch (err) { notify && notify(err.message || 'Action failed', 'error'); } } }
        };
        document.addEventListener('keydown', onKey, true);
        return () => document.removeEventListener('keydown', onKey, true);
    }, [filtered, idx, onClose]);
    useEffect(() => { const el = listRef.current && listRef.current.querySelector('.cmd-item.active'); if (el && el.scrollIntoView) el.scrollIntoView({ block: 'nearest' }); }, [idx, filtered]);
    let lastGroup = null;
    return h('div', { className: 'cmd-backdrop', onClick: e => { if (e.target === e.currentTarget) onClose(); } },
        h('div', { className: 'cmd-panel', role: 'dialog', 'aria-modal': 'true', 'aria-label': T('Command palette', 'پالت فرمان') },
            h('div', { className: 'cmd-input-row' },
                h(Ico, { n: 'search', size: 17 }),
                h('input', { ref: inputRef, className: 'cmd-input', value: q, placeholder: T('Search pages, clients, actions…', 'جستجوی صفحات، کلاینت‌ها و عملیات…'), onChange: e => setQ(e.target.value), 'aria-label': T('Search', 'جستجو') }),
                h('span', { className: 'cmd-esc' }, 'Esc')),
            h('div', { className: 'cmd-list', ref: listRef, role: 'listbox' },
                filtered.length ? filtered.map((it, i) => {
                    const head = it.group !== lastGroup ? it.group : null;
                    lastGroup = it.group;
                    return React.createElement(React.Fragment, { key: it.key || (it.group + '-' + it.label + '-' + i) },
                        head ? h('div', { className: 'cmd-group' }, head) : null,
                        h('button', {
                            type: 'button', role: 'option', 'aria-selected': i === idx,
                            className: 'cmd-item' + (i === idx ? ' active' : ''),
                            onMouseEnter: () => setIdx(i),
                            onClick: () => { onClose(); try { it.run(); } catch (err) { notify && notify(err.message || 'Action failed', 'error'); } }
                        },
                            h('span', { className: 'cmd-item-ico' }, h(Ico, { n: it.icon || 'overview', size: 16 })),
                            h('span', { className: 'cmd-item-label' }, it.label),
                            it.hint ? h('span', { className: 'cmd-item-hint' }, it.hint) : null,
                            i === idx ? h('span', { className: 'cmd-item-enter' }, h(Ico, { n: 'cornerDownLeft', size: 13 })) : null));
                }) : h('div', { className: 'cmd-noresult' }, T('No matching result', 'نتیجه‌ای یافت نشد'))),
            h('div', { className: 'cmd-foot' },
                h('span', null, h('kbd', null, '↑'), h('kbd', null, '↓'), ' ', T('Navigate', 'حرکت')),
                h('span', null, h('kbd', null, 'Enter'), ' ', T('Select', 'انتخاب')),
                h('span', null, h('kbd', null, 'Esc'), ' ', T('Close', 'بستن')))));
}

/* ---- Error boundary: a crash in one section must never blank the whole panel ---- */
class ErrorBoundary extends React.Component {
    constructor(props) { super(props); this.state = { error: null, stack: '' }; this.retry = this.retry.bind(this); this.copy = this.copy.bind(this); }
    static getDerivedStateFromError(error) { return { error: error || new Error('Unknown error') }; }
    componentDidCatch(error, info) {
        try { console.error('AMPanel UI error in "' + (this.props.label || 'app') + '":', error, info && info.componentStack); } catch (e) { }
        try { this.setState({ stack: info && info.componentStack ? String(info.componentStack).trim().split('\n').slice(0, 6).join('\n') : '' }); } catch (e) { }
    }
    isRtl() { if (typeof this.props.rtl === 'boolean') return this.props.rtl; try { return (localStorage.getItem('xp-lang') || 'fa') === 'fa'; } catch (e) { return true; } }
    details() {
        const e = this.state.error;
        return ['AMPanel UI error', 'section: ' + (this.props.label || 'app'), 'message: ' + String((e && e.message) || e),
            e && e.stack ? String(e.stack).split('\n').slice(0, 6).join('\n') : '', this.state.stack, 'url: ' + location.href, 'time: ' + new Date().toISOString()].filter(Boolean).join('\n');
    }
    retry() { this.setState({ error: null, stack: '' }); if (typeof this.props.onRetry === 'function') this.props.onRetry(); }
    copy(ev) {
        const text = this.details(), btn = ev && ev.currentTarget, fa = this.isRtl();
        const done = () => { if (btn) { btn.textContent = fa ? 'کپی شد ✓' : 'Copied ✓'; } };
        try { navigator.clipboard.writeText(text).then(done, () => { }); } catch (e) { }
    }
    render() {
        if (!this.state.error) return this.props.children;
        const h = React.createElement, fa = this.isRtl(), e = this.state.error;
        const box = h('div', { className: 'card', role: 'alert', style: { maxWidth: 640, margin: this.props.full ? '0 auto' : '0 0 16px', textAlign: 'center', padding: 24 } },
            h('div', { style: { fontSize: 34, marginBottom: 6 } }, '\u26A0\uFE0F'),
            h('h3', { style: { margin: '0 0 8px', fontSize: 16 } }, fa ? (this.props.full ? 'پنل با خطا مواجه شد' : 'این بخش با خطا مواجه شد') : (this.props.full ? 'The panel ran into a problem' : 'This section ran into a problem')),
            h('p', { className: 'small-muted', style: { lineHeight: 2, margin: '0 0 12px' } }, fa ? (this.props.full ? 'صفحه را دوباره بارگذاری کنید. اگر تکرار شد، جزئیات خطا را کپی کرده و برای پشتیبانی بفرستید.' : 'بقیه‌ی پنل سالم است. دوباره تلاش کنید یا به بخش دیگری بروید؛ اگر تکرار شد جزئیات خطا را کپی کنید.') : (this.props.full ? 'Reload the page. If it keeps happening, copy the details and send them to support.' : 'The rest of the panel is fine. Try again or open another section; if it keeps happening, copy the details.')),
            h('pre', { dir: 'ltr', style: { textAlign: 'left', fontSize: 11, maxHeight: 110, overflow: 'auto', margin: '0 0 14px', padding: 10, borderRadius: 10, background: 'rgba(127,127,127,.12)', whiteSpace: 'pre-wrap', wordBreak: 'break-word' } }, String((e && e.message) || e)),
            h('div', { style: { display: 'flex', gap: 8, justifyContent: 'center', flexWrap: 'wrap' } },
                !this.props.full ? h('button', { className: 'btn', onClick: this.retry }, fa ? 'تلاش دوباره' : 'Try again') : null,
                h('button', { className: this.props.full ? 'btn' : 'btn secondary', onClick: () => location.reload() }, fa ? 'بارگذاری مجدد صفحه' : 'Reload page'),
                h('button', { className: 'btn secondary', onClick: this.copy }, fa ? 'کپی جزئیات خطا' : 'Copy details')));
        if (this.props.overlay) return h('div', { className: 'modal-backdrop', onMouseDown: ev => { if (ev.target === ev.currentTarget) this.retry(); } }, box);
        return this.props.full ? h('div', { style: { minHeight: '100vh', display: 'grid', placeItems: 'center', padding: 20 } }, box) : box;
    }
}
const Thrower = ({ error }) => { throw error; };      // re-throws an error caught while building a page so the boundary shows it
const guarded = (fn) => { try { return fn(); } catch (e) { return React.createElement(Thrower, { error: e }); } };

const AM_PANEL_PAGE_IDS = ['overview','monitoring','clients','app','panels','admins','trafficHistory','bulkTraffic','sales','dataHealth','settings'];
const amPanelPageFromLocation = () => {
    const slug = (window.location.pathname || '/').replace(/\/+$/, '').split('/').pop() || 'overview';
    return AM_PANEL_PAGE_IDS.includes(slug) ? slug : 'overview';
};
const amPanelBasePath = () => {
    const parts = (window.location.pathname || '/').split('/').filter(Boolean);
    if (parts.length && AM_PANEL_PAGE_IDS.includes(parts[parts.length - 1])) parts.pop();
    return '/' + (parts.length ? parts.join('/') + '/' : '');
};
function App() {
    const [, bumpUi] = useState(0);
    const [me, setMe] = useState(null), [page, setPageState] = useState(() => amPanelPageFromLocation()), [busy, setBusy] = useState(false), [cmdOpen, setCmdOpen] = useState(false), [bulkInbs, setBulkInbs] = useState({ loading: false, groups: [] }), [adminIbs, setAdminIbs] = useState({ loading: false, byPanel: {} }), [isMobile, setIsMobile] = useState(typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(max-width:760px)').matches : false), [mcMenu, setMcMenu] = useState(null), [loading, setLoading] = useState(false), [cs, setCs] = useState({ loading: true, error: null, panels: [], at: 0, retrying: false }), [toast, setToast] = useState(null), [loginForm, setLoginForm] = useState({ username: '', password: '' });
    const setPage = (nextPage, options = {}) => {
        const target = typeof nextPage === 'function' ? nextPage(page) : nextPage;
        if (!AM_PANEL_PAGE_IDS.includes(target)) return;
        setPageState(target);
        const nextUrl = amPanelBasePath() + (target === 'overview' ? '' : target);
        const currentUrl = window.location.pathname;
        if (nextUrl !== currentUrl) {
            if (options && options.replace) window.history.replaceState({ amPanelPage: target }, '', nextUrl);
            else window.history.pushState({ amPanelPage: target }, '', nextUrl);
        }
    };
    useEffect(() => {
        const onPopState = () => setPageState(amPanelPageFromLocation());
        window.addEventListener('popstate', onPopState);
        return () => window.removeEventListener('popstate', onPopState);
    }, []);
    const [lang, setLang] = useState(localStorage.getItem('xp-lang') || 'fa'), [loginLangOpen, setLoginLangOpen] = useState(false), [bg, setBg] = useState(localStorage.getItem('xp-bg') || 'off'), [animations, setAnimations] = useState(localStorage.getItem('xp-anim') !== 'false'), [intensity, setIntensity] = useState(Number(localStorage.getItem('xp-intensity') || 55)), [reduced, setReduced] = useState(localStorage.getItem('xp-reduced') === 'true'), [compact, setCompact] = useState(localStorage.getItem('xp-compact') === 'true'), [accent, setAccent] = useState(localStorage.getItem('xp-accent') || 'orange'), [themeMode,setThemeMode] = useState(() => { const v = localStorage.getItem('xp-mode') || 'dark'; return v.startsWith('lite-') ? (v === 'lite-light' ? 'light' : 'dark') : v; }), [themeStyle,setThemeStyle] = useState(localStorage.getItem('xp-style') || 'vega'), [baseColor,setBaseColor] = useState(localStorage.getItem('xp-base') || 'slate'), [radius,setRadius] = useState(localStorage.getItem('xp-radius') || 'medium');
    const [sysLight,setSysLight] = useState(()=>{try{return window.matchMedia('(prefers-color-scheme: light)').matches}catch(e){return false}});
    const resolvedMode = themeMode==='system' ? (sysLight?'light':'dark') : (themeMode==='light'?'light':'dark');
    const [customAccent, setCustomAccent] = useState(()=>{ try{ const v=localStorage.getItem('amp-accent-custom')||''; return /^#[0-9a-fA-F]{6}$/.test(v)?v:''; }catch(e){ return ''; } });
    const accentFgFor = hex => { const n=parseInt(hex.slice(1),16), r=(n>>16)&255, g=(n>>8)&255, b=n&255; return (0.299*r+0.587*g+0.114*b)>160 ? '#111111' : '#ffffff'; };
    const customAccentStyle = customAccent ? { '--accent': customAccent, '--accent-fg': accentFgFor(customAccent) } : {};
    const THEME_CYCLE = ['light','dark'];
    const curThemeKey = themeMode==='system' ? resolvedMode : themeMode;
    const nextTheme = THEME_CYCLE[(THEME_CYCLE.indexOf(curThemeKey)+1)%THEME_CYCLE.length];
    const themeLabel = k => ({ light:['سفید','White'], dark:['مشکی','Black'] }[k] || ['',''])[lang==='fa'?0:1];
    const theme = resolvedMode==='light' ? 'premium-white' : 'premium-black';
    const [bulkData, setBulkData] = useState({ price_per_gb: 0, rows: [], pending: 0 }), [bulkLoad, setBulkLoad] = useState({ loading: false, error: null }), [bulkPriceInput, setBulkPriceInput] = useState(''), [bulkVolume, setBulkVolume] = useState('10'), [bulkNote, setBulkNote] = useState(''), [bulkReceipt, setBulkReceipt] = useState(null), [bulkBusy, setBulkBusy] = useState(false), [bulkFileKey, setBulkFileKey] = useState(0);
    const [rolePerms, setRolePerms] = useState({ admin: {}, manager: {} }), [rolePermsBusy, setRolePermsBusy] = useState(false), [permCatalog, setPermCatalog] = useState(null), [roleTab, setRoleTab] = useState('manager'), [rolePermsDirty, setRolePermsDirty] = useState(false);
    const [apiInnerTab, setApiInnerTab] = useState('manage'), [apiKeys, setApiKeys] = useState([]), [apiKeyFormOpen, setApiKeyFormOpen] = useState(false), [apiKeyEditingId, setApiKeyEditingId] = useState(null), [apiKeyForm, setApiKeyForm] = useState({ name: '', owner_admin_id: '0', permissions: ['system_read','clients_read'], expires_at: '', rate_limit: 120 }), [apiKeyReveal, setApiKeyReveal] = useState(null), [apiKeyLogs, setApiKeyLogs] = useState(null), [apiAdmins, setApiAdmins] = useState([]);
    const [apiTest, setApiTest] = useState(null);
    const [settingsTab, setSettingsTab] = useState('theme'), [settingsNavOpen, setSettingsNavOpen] = useState(false), [panelHealth, setPanelHealth] = useState({}), [panelRes, setPanelRes] = useState({}), [panelPing, setPanelPing] = useState({}), [panelBusy, setPanelBusy] = useState({}), [panelFilter, setPanelFilter] = useState('all'), [panelQuery, setPanelQuery] = useState(''), [panelHealthLoading, setPanelHealthLoading] = useState(false), [panelAudit, setPanelAudit] = useState(null), [panelAuditBusy, setPanelAuditBusy] = useState(false), [menuOpen, setMenuOpen] = useState(false), [sidebarCollapsed, setSidebarCollapsed] = useState(localStorage.getItem('amp-sidebar-collapsed') === 'true'), [sbPeek, setSbPeek] = useState(false), sbTimer = useRef(null), [clientFilter, setClientFilter] = useState('all'), [cfSort, setCfSort] = useState('oldest'), [cfPanel, setCfPanel] = useState('all'), [cfAdmin, setCfAdmin] = useState('all'), [cfVol, setCfVol] = useState('all'), [cfExp, setCfExp] = useState('all'), [cfCoef, setCfCoef] = useState('all'), [cfAdv, setCfAdv] = useState(false), [cfDense, setCfDense] = useState(() => { try { return localStorage.getItem('amp-clients-dense') === '1'; } catch (e) { return false; } }), [data, setData] = useState({ clients: [], admins: [], panels: [], online: [], audit: [], status: null, telegram: null, notificationSettings: { expiration_days: 2, traffic_gb: 2 } }),  [domainRows, setDomainRows] = useState([]), [domainForm, setDomainForm] = useState({ domain: '', panel_id: '', is_default: false }), [query, setQuery] = useState(''), [modal, setModal] = useState(null), [form, setForm] = useState({}), [panelPick, setPanelPick] = useState(''), [backupPassword, setBackupPassword] = useState(''), [restoreText, setRestoreText] = useState(''), [restoreFile, setRestoreFile] = useState(null), [restorePw, setRestorePw] = useState(''), [restoreReport, setRestoreReport] = useState(null), [newToken, setNewToken] = useState(null), [tokenName, setTokenName] = useState(''), [telegramForm, setTelegramForm] = useState({}), [panelAddrForm, setPanelAddrForm] = useState({ listen_port: 8080, uri_path: '' }), [panelAddrBusy, setPanelAddrBusy] = useState(false), [showSecrets, setShowSecrets] = useState(false), [sel, setSel] = useState([]);
    const [subForm, setSubForm] = useState({ domain: '', scheme: 'https', port: '', path: '/s/', title: '', announce: '', example: '', encode: true, remark_model: '-ieo', remark_template: '', show_identity: false, dummy_node: false, month_end: false, expired_template: '', depleted_template: '', update_interval: 12, rate_limit: false, rate_per_min: 60, external_ua: '', trusted_proxies: '', timezone: '', brand: '', support_url: '', telegram_url: '', footer: '', show_qr: true, palette: 'default', env_defaults: {}, preview: {} });
    const [notificationForm, setNotificationForm] = useState({ expiration_days: 2, traffic_gb: 2, pg_usage_percent: -1 }), [notificationResult, setNotificationResult] = useState(null), [cleanup, setCleanup] = useState(null), [cleanupForm, setCleanupForm] = useState({ enabled: false, days: 7, expired: true, exhausted: true, include_external: false, max_per_run: 50 });
    const [bulkMenuOpen, setBulkMenuOpen] = useState(false), [bulkResults, setBulkResults] = useState([]), [trafficRange, setTrafficRange] = useState('24h'), [trafficFrom,setTrafficFrom] = useState(''), [trafficTo,setTrafficTo] = useState(''), [trafficData, setTrafficData] = useState(null), [trafficLoading, setTrafficLoading] = useState(false), [trafficTab,setTrafficTab] = useState('traffic'), [trafficAdmin,setTrafficAdmin] = useState('all'), [trafficSearch,setTrafficSearch] = useState(''), [trafficType,setTrafficType] = useState('all'), [trafficPage,setTrafficPage] = useState(1); const [hostMetrics, setHostMetrics] = useState(null), [netHist, setNetHist] = useState([]), [chartHover, setChartHover] = useState(null), [hostHistory,setHostHistory] = useState([]);
    const t = (k) => translations[lang]?.[k] || translations.en[k] || k, rtl = lang === 'fa', owner = me?.role === 'owner';
    const can = (k) => owner || me?.permissions?.[k] !== false;
    const navVisible = n => (!n.owner || owner) && (!n.adminOnly || !owner) && (!n.perm || [].concat(n.perm).some(k => can(k)));
    const notify = (message, type = 'ok') => { setToast({ message, type }); setTimeout(() => setToast(null), 3800); };
    useEffect(() => { document.documentElement.lang = lang; document.documentElement.dir = rtl ? 'rtl' : 'ltr'; localStorage.setItem('xp-lang', lang); }, [lang, rtl]);
    useEffect(() => { if (!loginLangOpen) return; const onPointer = e => { if (!e.target.closest?.('.login-language-wrap')) setLoginLangOpen(false); }; const onKey = e => { if (e.key === 'Escape') setLoginLangOpen(false); }; document.addEventListener('pointerdown', onPointer); document.addEventListener('keydown', onKey); return () => { document.removeEventListener('pointerdown', onPointer); document.removeEventListener('keydown', onKey); }; }, [loginLangOpen]);
    useEffect(() => { try{ if(customAccent) localStorage.setItem('amp-accent-custom',customAccent); else localStorage.removeItem('amp-accent-custom'); }catch(e){} }, [customAccent]);
    useEffect(() => { localStorage.setItem('xp-mode',themeMode); localStorage.setItem('xp-style',themeStyle); localStorage.setItem('xp-base',baseColor); localStorage.setItem('xp-radius',radius); localStorage.setItem('xp-theme', theme); localStorage.setItem('xp-bg', bg); localStorage.setItem('xp-anim', String(animations)); localStorage.setItem('xp-intensity', String(intensity)); localStorage.setItem('xp-reduced', String(reduced)); localStorage.setItem('xp-compact', String(compact)); localStorage.setItem('xp-accent', accent); }, [theme, bg, animations, intensity, reduced, compact, accent,themeMode,themeStyle,baseColor,radius]);
    const [fxCard, setFxCard] = useState(localStorage.getItem('xp-fxcard') || 'glass'), [fxBeam, setFxBeam] = useState(localStorage.getItem('xp-fxbeam') !== 'false'), [fxSpot, setFxSpot] = useState(localStorage.getItem('xp-fxspot') !== 'false'), [fxGlow, setFxGlow] = useState(Number(localStorage.getItem('xp-fxglow') || 60)), [fxSt, setFxSt] = useState(() => { try { return JSON.parse(localStorage.getItem('xp-fxst') || '{}') || {}; } catch (e) { return {}; } });
    useEffect(() => { const h = document.documentElement; h.dataset.fxcard = fxCard; h.dataset.fxbeam = String(fxBeam); h.dataset.fxspot = String(fxSpot); h.style.setProperty('--fxglow', fxGlow); ['online', 'active', 'soon', 'expired'].forEach(k => { if (fxSt[k]) h.style.setProperty('--u-' + k, fxSt[k]); else h.style.removeProperty('--u-' + k); }); try { localStorage.setItem('xp-fxcard', fxCard); localStorage.setItem('xp-fxbeam', String(fxBeam)); localStorage.setItem('xp-fxspot', String(fxSpot)); localStorage.setItem('xp-fxglow', String(fxGlow)); localStorage.setItem('xp-fxst', JSON.stringify(fxSt)); } catch (e) { } }, [fxCard, fxBeam, fxSpot, fxGlow, fxSt]);
    useEffect(() => { if (!fxSpot) return; const mv = e => { const c = e.target && e.target.closest ? e.target.closest('.card,.stat-card,.table-wrap,.hero,.tc-sec,.sidebar') : null; if (!c) return; const r = c.getBoundingClientRect(); c.style.setProperty('--mx', (e.clientX - r.left) + 'px'); c.style.setProperty('--my', (e.clientY - r.top) + 'px'); }; document.addEventListener('mousemove', mv, { passive: true }); return () => document.removeEventListener('mousemove', mv); }, [fxSpot]);
    useEffect(() => { let mq; try{mq=window.matchMedia('(prefers-color-scheme: light)')}catch(e){return} const f=()=>setSysLight(mq.matches); f(); mq.addEventListener?.('change',f); return ()=>mq.removeEventListener?.('change',f); },[]);
    useEffect(() => {
        if (!me) return;
        const onKey = e => { if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === 'k' || e.key === 'K')) { e.preventDefault(); setCmdOpen(o => !o); } };
        document.addEventListener('keydown', onKey);
        return () => document.removeEventListener('keydown', onKey);
    }, [me]);
    useEffect(() => { const r=document.documentElement; r.dataset.mode=resolvedMode; r.style.colorScheme=resolvedMode; const m=document.querySelector('meta[name="theme-color"]'); if(m) m.setAttribute('content',resolvedMode==='light'?'#ffffff':'#1a1c1e'); },[resolvedMode]);
    const [xdata, setXdata] = useState({}), [xdays, setXdays] = useState(30), [xbusy, setXbusy] = useState(false);
    const [adminQuery, setAdminQuery] = useState(''), [adminFilter, setAdminFilter] = useState('all'), [adminSort, setAdminSort] = useState('newest'), [adminLogs, setAdminLogs] = useState({}), [adminOpen, setAdminOpen] = useState({});
    const todayStr = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
    const [sale, setSale] = useState({ period: '30', from: '', to: '', q: '', state: 'active', form: null, editId: null, cfgCost: '', cfgBasis: 'real', cfgDue: '0', pay: 'all', payFor: null, settle: null, tg: null });
    const saleQuery = (sv) => { const iso = dt => dt.getFullYear() + '-' + String(dt.getMonth() + 1).padStart(2, '0') + '-' + String(dt.getDate()).padStart(2, '0'); const now = new Date(); let from = '', to = ''; if (sv.period === 'today') { from = to = iso(now); } else if (sv.period === 'month') { from = iso(new Date(now.getFullYear(), now.getMonth(), 1)); } else if (sv.period === 'custom') { from = sv.from; to = sv.to; } else if (sv.period !== 'all') { from = iso(new Date(now.getTime() - (Number(sv.period) - 1) * 86400000)); } const qs = new URLSearchParams(); if (from) qs.set('from', from); if (to) qs.set('to', to); if (sv.q) qs.set('q', sv.q); qs.set('state', sv.state); if (sv.pay && sv.pay !== 'all') qs.set('pay', sv.pay); return qs.toString(); };
    const loadX = (pg, days) => { const m = { sales: '/api/sales/orders?' + saleQuery(sale), dataHealth: '/api/data-health' }; if (!m[pg]) return Promise.resolve(); return api(m[pg]).then(r => { setXdata(d => ({ ...d, [pg]: r })); if (pg === 'sales' && r && r.config) setSale(v => v.cfgLoaded ? v : { ...v, cfgLoaded: true, cfgCost: String(r.config.cost_per_gb || ''), cfgBasis: r.config.cost_basis, cfgDue: String(r.config.default_due_days || 0) }); if (pg === 'sales') api('/api/sales/telegram').then(t => setSale(v => ({ ...v, tg: t }))).catch(() => {}); }).catch(e => setXdata(d => ({ ...d, [pg]: { error: e.message || 'Request failed' } }))); };
    useEffect(() => { if (!me || !['sales', 'dataHealth'].includes(page)) return; let alive = true; const go = () => { if (alive) loadX(page, xdays); }; go(); const tm = setInterval(go, page === 'dataHealth' ? 20000 : 60000); return () => { alive = false; clearInterval(tm); }; }, [me?.role, page, xdays, sale.period, sale.from, sale.to, sale.q, sale.state, sale.pay]);
    const appBasePath = (() => { const p = window.location.pathname || '/'; return p.endsWith('/') ? p : p.slice(0, p.lastIndexOf('/') + 1); })(); const apiUrl = path => appBasePath + String(path || '').replace(/^\/+/, ''); const api = async (path, opts = {}) => { const ac = new AbortController(); const to = setTimeout(() => ac.abort(), 110000); let r; try { r = await fetch(apiUrl(path), { credentials: 'same-origin', signal: ac.signal, ...opts, headers: { ...((opts.body || (opts.method && opts.method !== 'GET')) ? { 'Content-Type': 'application/json' } : {}), ...(opts.headers || {}) } }); } catch (e) { throw new Error(e && e.name === 'AbortError' ? 'پاسخ سرور بیش از حد طول کشید؛ دوباره تلاش کنید' : (e && e.message) || 'Network error'); } finally { clearTimeout(to); } let j; try {
        j = await r.json();
    }
    catch {
        j = { error: 'Invalid server response' };
    } if (!r.ok) {
        if (r.status === 401) {
            setMe(null);
        }
        throw Object.assign(new Error(j.error || `HTTP ${r.status}`), { code: j.code });
    } return j; };
    const clientsBusy = useRef(false), followT = useRef(null);
    const loadClients = async () => { if (clientsBusy.current)
        return null; clientsBusy.current = true; try {
        const r = await api('/api/clients?meta=1');
        const list = Array.isArray(r) ? r : (Array.isArray(r?.clients) ? r.clients : []);
        const ps = Array.isArray(r?.panels) ? r.panels : [];
        setData(d => ({ ...d, clients: list, notificationSettings: r?.notification_settings || d.notificationSettings }));
        setCs(x => ({ ...x, loading: false, error: null, panels: ps, at: Date.now(), retrying: false }));
        clearTimeout(followT.current);
        if (ps.some(x => x.status === 'pending' || x.refreshing)) {
            followT.current = setTimeout(loadClients, 1500);
        }
        return ps;
    }
    catch (e) {
        if (e.message !== 'نیاز به ورود' && e.message !== 'نشست منقضی شد')
            setCs(x => ({ ...x, loading: false, retrying: false, error: e.message || 'Request failed' }));
        return null;
    }
    finally {
        clientsBusy.current = false;
    } };
    const retryClients = async (panel) => { setCs(x => ({ ...x, retrying: true, error: null })); try {
        const result = await api('/api/clients/refresh', { method: 'POST', body: JSON.stringify(panel ? { panel } : {}) });
        await loadClients();
        await refresh();
        const failed = (result.panels || []).filter(p => p.status !== 'connected');
        if (failed.length) notify((rtl ? 'همگام‌سازی کامل نبود: ' : 'Sync incomplete: ') + failed.map(p => `${p.panel_id}: ${p.error || p.status}`).join(' | '), 'error');
        else notify(rtl ? 'اطلاعات مستقیماً از پنل اصلی دریافت و به‌روز شد.' : 'Data fetched live from the source panel.', 'ok');
    }
    catch (e) {
        setCs(x => ({ ...x, retrying: false, error: e.message }));
        notify(e.message, 'error');
    } };
    const load = async (silent = false) => {
        if (!silent)
            setLoading(true);
        let who;
        try {
            who = await api('/api/me');
            setMe(who);
        }
        catch (e) {
            if (!silent && e.message !== 'نیاز به ورود' && e.message !== 'نشست منقضی شد')
                notify(e.message, 'error');
            setLoading(false);
            return;
        }
        const part = (key, p, fb) => p.then(v => setData(d => ({ ...d, [key]: v === undefined ? fb : v }))).catch(e => { if (!silent || key === 'panels' || key === 'admins')
            notify((rtl ? 'دریافت اطلاعات ناموفق: ' : 'Load failed: ') + (e.message || key), 'error'); });
        const isOwner = who.role === 'owner';
        const canW = k => who.role === 'owner' || who.permissions?.[k] !== false;
  const jobs = [canW('view_clients') ? loadClients() : null, part('panels', isOwner ? api('/api/panels') : api('/api/panels/lite'), []),
            isOwner ? part('admins', api('/api/admins'), []) : null,
            canW('view_online_clients') ? api('/api/online-clients').then(o => setData(d => ({ ...d, online: o?.clients || [], onlineMeta: o }))).catch(e => setData(d => ({ ...d, onlineMeta: { clients: [], panels: [], errors: [{ error: e.message || 'Online status unavailable' }], error: e.message || 'Online status unavailable' } }))) : null,
            (isOwner || canW('view_audit_own')) ? part('audit', api('/api/audit'), []) : null,
            isOwner ? api('/api/telegram-backup').then(t => { setData(d => ({ ...d, telegram: t })); if (t)
                setTelegramForm(prev => ({ ...prev, ...t, token: '', backup_password: '' })); }).catch(() => { }) : null,
            isOwner ? api('/api/status').then(st => setData(d => ({ ...d, status: st }))).catch(e => setData(d => ({ ...d, status: { error: e.message } }))) : null,
            ].filter(Boolean);
        setLoading(false);
        await Promise.allSettled(jobs);
    };
    useEffect(() => { if (!me)
        return; let alive = true, t; const tick = async () => { if (!alive)
        return; if (!document.hidden && can('view_clients'))
        await loadClients(); t = setTimeout(tick, 30000); }; t = setTimeout(tick, 30000); return () => { alive = false; clearTimeout(t); clearTimeout(followT.current); }; }, [me?.role]);
    useEffect(() => { api('/api/me').then(setMe).catch(() => setMe(null)); }, []);
    useEffect(() => { if (me)
        load(true); }, [me?.role]);
    const pullPanelHealth = () => { setPanelHealthLoading(true); return api('/api/panels/sync-status').then(v => setPanelHealth(Object.fromEntries((v.panels || []).map(x => [x.id, x])))).catch(() => { }).finally(() => setPanelHealthLoading(false)); };
    useEffect(() => { if (!me || !owner || page !== 'panels') return; let alive = true; const pull = () => { if (alive && !document.hidden) pullPanelHealth(); }; pull(); const t = setInterval(pull, 30000); return () => { alive = false; clearInterval(t); }; }, [me?.role, page]);
    useEffect(() => { if (me && owner && page === 'settings' && settingsTab === 'subscription')
        api('/api/sub-settings').then(v => setSubForm(f => ({ ...f, ...v, port: v.port || '' }))).catch(e => notify(e.message, 'error')); }, [me?.role, page, settingsTab]);
    useEffect(() => { if (!me || !owner || page !== 'settings' || settingsTab !== 'api') return;
        let alive = true;
        Promise.all([api('/api/api-keys'), api('/api/admins')]).then(([keys, admins]) => {
            if (alive) { setApiKeys(keys || []); setApiAdmins(admins || []); }
        }).catch(e => notify(e.message, 'error'));
        return () => { alive = false; };
    }, [me?.role, page, settingsTab]);
    useEffect(() => { if (!me || !owner) return; api('/api/role-permissions').then(v => { setRolePerms({ admin: v.admin || {}, manager: v.manager || {} }); setRolePermsDirty(false); }).catch(() => {}); api('/api/permission-catalog').then(setPermCatalog).catch(() => {}); }, [me?.role]);
    const applyCleanup = v => { setCleanup(v); if (v && v.settings) setCleanupForm({ enabled: !!v.settings.enabled, days: v.settings.days, expired: !!v.settings.expired, exhausted: !!v.settings.exhausted, include_external: !!v.settings.include_external, max_per_run: v.settings.max_per_run }); };
    useEffect(() => { if (!me || !owner || page !== 'settings' || settingsTab !== 'autoCleanup') return; let alive = true;
        api('/api/auto-cleanup').then(v => { if (alive) applyCleanup(v); }).catch(e => notify(e.message, 'error'));
        return () => { alive = false; };
    }, [me?.role, page, settingsTab]);
    useEffect(() => { if (!me || !owner || page !== 'settings' || settingsTab !== 'notifications') return;
        api('/api/panel-notifications').then(v => setNotificationForm({ expiration_days: Number(v.expiration_days ?? 2), traffic_gb: Number(v.traffic_gb ?? 2), pg_usage_percent: Number(v.pg_usage_percent ?? -1) })).catch(e => notify(e.message, 'error'));
    }, [me?.role, page, settingsTab]);
    useEffect(() => {
        if (!me || !owner || page !== 'settings' || settingsTab !== 'subscription') return;
        if (!(subForm.ssl && subForm.ssl.status === 'running') && !(subForm.sync && subForm.sync.status === 'running')) return;
        const t = setTimeout(() => api('/api/sub-settings').then(v => setSubForm(f => ({ ...f, ssl: v.ssl, sync: v.sync, active: v.active, example: v.example, requested: v.requested }))).catch(() => { }), 2500);
        return () => clearTimeout(t);
    }, [subForm.ssl, subForm.sync, page, settingsTab]);
    useEffect(() => {
        if (!me || !owner || page !== 'settings' || settingsTab !== 'subscription') return;
        let alive = true;
        const t = setTimeout(() => api('/api/sub-settings/preview', { method: 'POST', body: JSON.stringify({ remark_model: subForm.remark_model, remark_template: subForm.remark_template, show_identity: subForm.show_identity, dummy_node: subForm.dummy_node, expired_template: subForm.expired_template, depleted_template: subForm.depleted_template, timezone: subForm.timezone }) })
            .then(r => { if (alive) setSubForm(f => ({ ...f, preview: r.preview, previewError: '' })); })
            .catch(e => { if (alive) setSubForm(f => ({ ...f, previewError: e.message || '' })); }), 350);
        return () => { alive = false; clearTimeout(t); };
    }, [subForm.remark_model, subForm.remark_template, subForm.show_identity, subForm.dummy_node, subForm.expired_template, subForm.depleted_template, subForm.timezone, page, settingsTab]);
    useEffect(() => { if (!me) return; if ((page === 'settings' && ['domain','ssl'].includes(settingsTab)) && owner)
        api('/api/domains').then(v => setDomainRows(Array.isArray(v) ? v : [])).catch(e => notify(e.message, 'error')); if (page === 'bulkTraffic') {
        let alive = true;
        setBulkLoad({ loading: true, error: null });
        api('/api/bulk-traffic').then(r => { if (!r || typeof r !== 'object' || !Array.isArray(r.rows))
            throw new Error(r?.error || 'پاسخ نامعتبر از سرور دریافت شد'); if (!alive)
            return; setBulkData({ price_per_gb: Number(r.price_per_gb) || 0, rows: r.rows, pending: Number(r.pending) || 0 }); setBulkPriceInput(String(r.price_per_gb || '')); }).catch(e => { if (alive)
            setBulkLoad({ loading: false, error: e.message || 'دریافت اطلاعات خرید ناموفق بود' }); }).finally(() => { if (alive)
            setBulkLoad(v => ({ ...v, loading: false })); });
        return () => { alive = false; };
    } }, [page, me?.role, settingsTab]);
    useEffect(() => {
        if (!me || !['overview','trafficHistory'].includes(page)) return;
        let alive = true;
        const loadTraffic = () => {
            const end = new Date();
            const start = new Date(end);
            start.setDate(start.getDate() - (trafficRange === '24h' ? 1 : trafficRange === '7d' ? 6 : trafficRange === '90d' ? 89 : trafficRange === '365d' ? 364 : 29));
            const iso = d => [d.getFullYear(), String(d.getMonth()+1).padStart(2,'0'), String(d.getDate()).padStart(2,'0')].join('-');
            setTrafficLoading(true);
            api((trafficRange === '24h' ? '/api/reports?hours=24' : '/api/reports?from=' + (trafficRange === 'custom' && trafficFrom ? trafficFrom : iso(start)) + '&to=' + (trafficRange === 'custom' && trafficTo ? trafficTo : iso(end))) + (owner && trafficAdmin !== 'all' ? '&admin_id=' + encodeURIComponent(trafficAdmin) : ''))
                .then(r => { if (alive) setTrafficData(r); })
                .catch(e => { if (alive) setTrafficData({ error: e.message || 'Traffic report unavailable' }); })
                .finally(() => { if (alive) setTrafficLoading(false); });
        };
        loadTraffic();
        const timer = ['trafficHistory', 'overview'].includes(page) ? setInterval(loadTraffic, 30000) : null;
        return () => { alive = false; if (timer) clearInterval(timer); };
    }, [me?.role, page, trafficRange, trafficAdmin, trafficFrom, trafficTo]);
    useEffect(() => {
        if (!me || page !== 'overview' || !can('view_monitoring')) return;
        let alive = true;
        const updateHost = () => api('/api/host-metrics')
            .then(v => { if (alive) setHostMetrics(v); })
            .catch(e => { if (alive) setHostMetrics({ error: e.message || 'Host metrics unavailable' }); });
        updateHost();
        const timer = setInterval(updateHost, 15000);
        return () => { alive = false; clearInterval(timer); };
    }, [me?.role, page]);
    useEffect(() => {
        if (!hostMetrics || hostMetrics.error || !hostMetrics.sampled_at) return;
        const pn = v => (v == null || !Number.isFinite(Number(v))) ? null : Number(v);
        setNetHist(hh => hh.length && hh[hh.length - 1].t === hostMetrics.sampled_at ? hh : [...hh, { t: hostMetrics.sampled_at, cpu: pn(hostMetrics.cpu_percent), ram: pn(hostMetrics.ram_percent), up: pn(hostMetrics.network_upload_bps), down: pn(hostMetrics.network_download_bps) }].slice(-40));
    }, [hostMetrics]);
    const onlineBusy = useRef(false);
    useEffect(() => { if (!me)
        return; let alive = true; const tick = async () => { if (onlineBusy.current)
        return; onlineBusy.current = true; try {
        const r = await api('/api/online-clients');
        if (alive)
            setData(d => ({ ...d, online: Array.isArray(r?.clients) ? r.clients : d.online, onlineMeta: r }));
    }
    catch (e) {
        if (alive)
            setData(d => ({ ...d, onlineMeta: { ...(d.onlineMeta || {}), error: e.message || 'Online status unavailable' } }));
    }
    finally {
        onlineBusy.current = false;
    } }; tick(); const timer = setInterval(tick, 3000); return () => { alive = false; clearInterval(timer); }; }, [me?.role]);
    useEffect(() => { const onKey = e => { if (e.key === 'Escape') {
        setMenuOpen(false);
        setModal(null);
    } }; window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey); }, []);
    const [refreshPhase, setRefreshPhase] = useState('idle');
    const refreshLock = useRef(false), refreshReset = useRef(null);
    useEffect(() => () => clearTimeout(refreshReset.current), []);
    const refresh = async () => {
        if (refreshLock.current) return;
        refreshLock.current = true;
        clearTimeout(refreshReset.current);
        setRefreshPhase('loading');
        try {
            await load(false);
            setRefreshPhase('done');
        } catch (e) {
            setRefreshPhase('error');
            notify(e.message, 'error');
        } finally {
            refreshLock.current = false;
            refreshReset.current = setTimeout(() => setRefreshPhase('idle'), 2400);
        }
    };
    const doLogin = async (e) => { e.preventDefault(); setBusy(true); try {
        await api('/api/login', { method: 'POST', body: JSON.stringify(loginForm) });
        setLoginForm(f => ({ ...f, code: undefined }));
        const who = await api('/api/me');
        setMe(who);
        // Keep the page the user asked for in the URL (e.g. /settings opened
        // while logged out, or a reload after the session expired) instead of
        // always dropping them on the Dashboard and losing the deep link.
        setPage(amPanelPageFromLocation(), { replace: true });
        notify(t('success'));
    }
    catch (e) {
        if (String(e.code || '').startsWith('totp_'))
            setLoginForm(f => ({ ...f, code: f.code || '' }));
        notify(e.message, 'error');
    }
    finally {
        setBusy(false);
    } };
    const logout = async () => { try {
        await api('/api/logout', { method: 'POST', body: '{}' });
    }
    catch { } setMe(null); setData({ clients: [], admins: [], panels: [], online: [], audit: [] }); setLoginForm({ username: '', password: '' }); };
    const run = async (fn, success) => { setBusy(true); try {
        const _r = await fn();
        notify((_r && _r.__msg) || success || t('success'), (_r && _r.__type) || 'ok');
        setModal(null);
        load(true).catch(() => { });      // بدون انتظار: دکمه/پنجره بعد از ذخیره گیر نمی‌کند، لیست در پس‌زمینه تازه می‌شود
    }
    catch (e) {
        notify(e.message, 'error');
    }
    finally {
        setBusy(false);
    } };
    const mpPickerSection = () => {
        const h = React.createElement;
        const mpSel = (form.mp_sel || []).map(String);
        const totalPicked = Object.values(form.mp_ids || {}).reduce((a, v) => a + (v || []).length, 0);
        const stOf = (p) => {
            if (p.enabled === false) return { label: rtl ? 'غیرفعال' : 'Disabled', cls: 'neutral' };
            const hv = panelHealth[p.id];
            if (hv?.status === 'connected') return { label: rtl ? 'متصل' : 'Connected', cls: 'ok' };
            if (hv?.status === 'error') return { label: rtl ? 'قطع' : 'Offline', cls: 'bad' };
            if (hv?.status === 'degraded') return { label: rtl ? 'کاهش کیفیت' : 'Degraded', cls: 'warn' };
            return { label: rtl ? 'بررسی' : 'Check', cls: 'neutral' };
        };
        return h("div", { className: "field full mp-section" },
            h("div", { className: "cf-inb-head" },
                h("label", null, "* ", rtl ? 'انتخاب پنل‌ها' : 'Select Panels', " · ",
                    h("span", { dir: 'ltr' }, `${mpSel.length} / ${totalPicked}`), ' ', rtl ? 'پنل / منبع' : 'panels / resources')),
            h("div", { className: "mp-list" },
                (data.panels || []).map(p => {
                    const st = stOf(p);
                    const isSel = mpSel.includes(String(p.id));
                    const res = panelRes[p.id] || { loading: false, error: '', resources: [] };
                    const rtype = (p.ptype === 'pasarguard') ? 'group' : 'inbound';
                    const pickedIds = ((form.mp_ids || {})[p.id] || []).map(String);
                    const sq = String(form.mp_search?.[p.id] || '').toLowerCase();
                    const shown = (res.resources || []).filter(r => `${r.name} ${r.protocol} ${r.port} ${r.rid}`.toLowerCase().includes(sq));
                    return h("div", { key: p.id, className: 'mp-panel' + (isSel ? ' sel' : '') + (p.enabled === false ? ' off' : '') },
                        h("div", { className: "mp-panel-head" },
                            h("label", { className: "mp-panel-title" },
                                h("input", { type: "checkbox", checked: isSel, disabled: p.enabled === false,
                                    onChange: e => toggleMpPanel(p.id, e.target.checked) }),
                                h("strong", null, p.name),
                                h("span", { className: 'mp-ptype' }, p.ptype === 'pasarguard' ? 'PasarGuard' : '3x-ui'),
                                h("span", { className: 'status-chip ' + st.cls }, st.label)),
                            isSel && h("b", { className: "mp-count", dir: 'ltr' }, pickedIds.length)),
                        isSel && h("div", { className: "mp-resources" },
                            res.loading && h("small", { className: "hint" }, t('loading')),
                            res.error && h("div", { className: "mp-error" },
                                h("span", null, res.error),
                                h("button", { type: "button", className: "btn secondary xs", onClick: () => fetchPanelResources(p.id) }, rtl ? 'تلاش مجدد' : 'Retry')),
                            !res.loading && !res.error && h("div", null,
                                (res.resources || []).length > 6 && h("input", { "aria-label": "Search", placeholder: rtl ? 'جستجو...' : 'Search...', value: form.mp_search?.[p.id] || '', onChange: e => setForm(f => ({ ...f, mp_search: { ...(f.mp_search || {}), [p.id]: e.target.value } })) }),
                                h("div", { className: "mp-res-actions" },
                                    h("button", { type: "button", className: "cf-link", onClick: () => setMpAll(p.id, (res.resources || []).map(r => r.rid), true) }, rtl ? 'همه' : 'All'),
                                    h("button", { type: "button", className: "cf-link", onClick: () => setMpAll(p.id, [], false) }, rtl ? 'هیچ' : 'None')),
                                h("div", { className: "cf-chips" }, shown.map(r => {
                                    const on = pickedIds.includes(String(r.rid));
                                    return h("label", { key: r.rid, className: 'cf-chip' + (on ? ' on' : ''), title: `${r.protocol || ''} · ${r.port || ''} · #${r.rid}` },
                                        h("input", { type: "checkbox", checked: on, onChange: e => toggleMpResource(p.id, r.rid, e.target.checked) }),
                                        h("span", null, r.name || (rtype === 'group' ? 'Group' : 'Inbound')),
                                        h("small", null, rtype === 'group' ? `#${r.rid}` : `${r.protocol || ''}:${r.port || ''}`));
                                })),
                                !(res.resources || []).length && h("small", { className: "hint" }, rtl ? 'منبعی در دسترس نیست (اینباند/گروهی یافت نشد).' : 'No inbound/group available.'))));
                })),
            !(data.panels || []).length && h("small", { className: "hint" }, rtl ? 'هیچ پنلی متصل نیست.' : 'No panels connected.'));
    };
    // ---- shared multi-panel selection helpers (client / admin / bulk edit forms)
    const mpKey = (list) => JSON.stringify((list || []).map(a => ({ panel_id: Number(a.panel_id), rtype: a.rtype, ids: [...(a.ids || [])].map(String).sort() })).sort((x, y) => x.panel_id - y.panel_id));
    const mpPtypeOf = (pid) => ((data.panels || []).find(x => String(x.id) === String(pid)) || {}).ptype;
    const mpAssignsOf = (f) => { const out = []; (f.mp_sel || []).forEach(pid => { const ids = ((f.mp_ids || {})[pid] || []).map(String).filter(Boolean); if (ids.length) out.push({ panel_id: Number(pid), rtype: mpPtypeOf(pid) === 'pasarguard' ? 'group' : 'inbound', ids }); }); return out; };
    const mpStateOf = (list) => { const sel = [], ids = {}; (list || []).forEach(a => { const pid = String(a.panel_id); if (!sel.includes(pid)) sel.push(pid); ids[pid] = (a.ids || []).map(String); }); return { mp_sel: sel, mp_ids: ids }; };
    const mpAllowedKeys = (f) => { const keys = []; (f.mp_sel || []).forEach(pid => (((f.mp_ids || {})[pid]) || []).forEach(rid => keys.push(mpPtypeOf(pid) === 'pasarguard' ? `${pid}:g${rid}` : `${pid}:${rid}`))); return [...new Set(keys)]; };
    const mpFromAllowed = (arr) => { const sel = [], ids = {}; (arr || []).forEach(k => { const m = /^(\d+):g?(\d+)$/.exec(String(k)); if (!m) return; if (!sel.includes(m[1])) sel.push(m[1]); (ids[m[1]] = ids[m[1]] || []).push(m[2]); }); return { mp_sel: sel, mp_ids: ids }; };
    const openModal = (kind, item = null) => { const initial = item ? (kind === 'editClient' ? { ...item, new_email: item.email || '', coef: Number(item.coef ?? 1), panel: item.panel_id ?? '', admin_id: String(item.admin_id || 0), enable: item.enable === true, days: Number(item.expiry) > 0 ? Math.max(1, Math.ceil((Number(item.expiry) - Date.now()) / 86400000)) : 0, _days0: Number(item.expiry) > 0 ? Math.max(1, Math.ceil((Number(item.expiry) - Date.now()) / 86400000)) : 0 } : kind === 'adminCredit' ? { mode: item._mode || 'add', amount: '', note: '' } : { ...item }) : kind === 'client' ? { panel: data.panels[0]?.id || '', volume: 0, coef: Number(me?.coef ?? 1), days: '', name: '', traffic_reset: 'never', auto_renew_days: 0, enable: true, mp_sel: [], mp_ids: {}, mp_search: {} } : kind === 'bulkAdd' ? {panel:data.panels[0]?.id||'',prefix:'user',count:10,volume:10,days:30,coef:1,pad:2,inbounds:[],start_after_first_use:false} : kind === 'admin' ? { allowed_mode: 'all', allowed_sel: [], max_clients: 0, volume: 0, coef: 1, can_set_client_coef: false, account_type: 'admin', permissions_inherit: true, permissions: { ...(rolePerms.admin || {}) } } : kind === 'editAdmin' ? { ...item, allowed_mode: Array.isArray(item.allowed) ? 'custom' : 'all', allowed_sel: Array.isArray(item.allowed) ? [...item.allowed] : [], password: '', _passwordChanged: false, coef: Number(item.coef ?? 1), can_set_client_coef: !!item.can_set_client_coef, active: !!item.active, account_type: item.account_type || 'admin', permissions_inherit: !!item.inherits_role, permissions: item.inherits_role ? { ...(rolePerms[item.account_type || 'admin'] || {}) } : { ...(item.effective_permissions || {}), limits: { ...(item.effective_limits || {}) } } } : kind === 'adminCredit' ? { mode: 'add', amount: '', note: '' } : kind === 'panel' ? { verify: true, enabled: true } : {}; if (kind === 'editAdmin') { delete initial.pw; delete initial.password_hash; initial.password = ''; initial._passwordChanged = false; if (Array.isArray(item && item.allowed)) Object.assign(initial, mpFromAllowed(item.allowed)); } if (kind === 'editPanel' && item) { try { const u = new URL(item.url); initial.port = u.port || ''; initial.base_path = u.pathname === '/' ? '' : u.pathname; } catch (_) { initial.port = ''; initial.base_path = ''; } } setForm(initial); setModal({ kind, item }); };
    const field = (key, label, type = 'text', placeholder = '', extra = {}) => React.createElement("div", { className: 'field ' + (extra.full ? 'full' : ''), key: key },
        React.createElement("label", null, label),
        type === 'checkbox' ? React.createElement("label", { className: "checkline" },
            React.createElement("input", { type: "checkbox", checked: !!form[key], onChange: e => setForm({ ...form, [key]: e.target.checked }) }),
            extra.checkLabel || label) : type === 'select' ? React.createElement("select", { value: form[key] ?? extra.defaultValue ?? '', onChange: e => setForm({ ...form, [key]: e.target.value }) }, (extra.options || []).map(o => React.createElement("option", { key: o.value, value: o.value }, o.label))) : React.createElement("input", { type: type, value: form[key] ?? '', placeholder: placeholder, onChange: e => setForm({ ...form, [key]: e.target.value }), ...(extra.attrs || {}) }),
        extra.hint && React.createElement("small", { className: "hint" }, extra.hint));
    const passwordField = (key, label, placeholder = '', editing = false) => {
        const v = String(form[key] ?? ''), show = !!form._showPw, rules = amPwRules(v);
        return React.createElement('div', { className: 'field full', key },
            React.createElement('label', null, label),
            React.createElement('div', { className: 'pw-row' },
                React.createElement('input', { type: show ? 'text' : 'password', autoComplete: 'new-password', spellCheck: false, dir: 'ltr', value: v, placeholder, onChange: e => setForm(f => ({ ...f, [key]: e.target.value, _passwordChanged: true })) }),
                React.createElement('button', { type: 'button', className: 'btn ghost', onClick: () => setForm(f => ({ ...f, [key]: amGenPassword(), _passwordChanged: true, _showPw: true })) }, rtl ? 'تولید رمز' : 'Generate'),
                React.createElement('button', { type: 'button', className: 'btn ghost', onClick: () => setForm(f => ({ ...f, _showPw: !f._showPw })) }, show ? t('hidePassword') : t('showPassword'))),
            (!editing || v) && React.createElement('ul', { className: 'pw-rules', 'aria-label': rtl ? 'شرایط رمز' : 'Password requirements' },
                rules.map(r => React.createElement('li', { key: r.en, className: r.ok ? 'ok' : '' }, (r.ok ? '✓ ' : '• ') + (rtl ? r.fa : r.en)))),
            editing && !v && React.createElement('small', { className: 'hint' }, rtl ? 'اگر خالی بماند رمز فعلی بدون تغییر حفظ می‌شود.' : 'Leave empty to keep the current password.'));
    };
    const clientQuota = c => Number(c.panel_volume ?? c.volume ?? 0), clientUsed = c => Number(c.used || 0);
    const clientEnded = c => { const exp = Number(c.expiry || 0), quota = clientQuota(c), used = clientUsed(c); return (exp > 0 && exp < Date.now()) || (quota > 0 && used >= quota); };
    const clientSoon = c => { if (clientEnded(c)) return false; const exp = Number(c.expiry || 0), now = Date.now(), cfg = data.notificationSettings || {}; const days = Math.max(0, Number(cfg.expiration_days ?? 2)), traffic = Math.max(0, Number(cfg.traffic_gb ?? 2)); const expirySoon = exp > now && exp - now <= days * 86400000; const quota = clientQuota(c), remaining = quota - clientUsed(c); const trafficSoon = quota > 0 && remaining > 0 && remaining <= traffic; return expirySoon || trafficSoon; };
    // Live "which panel is this user connected to right now": the 3s online poll wins,
    // the value from the last list load is used only for panels the poll did not report.
    const liveOnline = useMemo(() => {
        const reported = new Set(), byEmail = new Map(), meta = data.onlineMeta;
        if (meta && !meta.error) {
            (meta.panels || []).forEach(p => { if (p.ok || p.online !== undefined) reported.add(Number(p.id)); });
            (data.online || []).forEach(x => { const em = String(x.email || '').toLowerCase(), pid = Number(x.panel_id); if (!reported.has(pid)) return; if (!byEmail.has(em)) byEmail.set(em, new Map()); byEmail.get(em).set(pid, x.panel); });
        }
        return { reported, byEmail };
    }, [data.online, data.onlineMeta]);
    const onlineOn = c => { const hits = new Map(liveOnline.byEmail.get(String(c.email || '').toLowerCase()) || []); (c.online_panels || []).forEach(p => { if (!liveOnline.reported.has(Number(p.id))) hits.set(Number(p.id), p.name); }); return hits; };
    const onPanels = c => [...onlineOn(c).values()];
    const isOnline = c => onlineOn(c).size > 0;
    const onlineKnown = c => (c.online !== null && c.online !== undefined) || (c.panels || []).some(p => liveOnline.reported.has(Number(p.id)));
    const panelNames = c => (c.panels || []).length ? c.panels.map(p => p.name) : [c.panel].filter(Boolean);
    const filtered = useMemo(() => { const q = query.trim().toLowerCase(); const sortModes=['oldest','newest','updated','recentOnline','emailAsc','emailDesc','traffic','remaining','expiry']; const sm = sortModes.includes(clientFilter) ? clientFilter : cfSort; const extraOk = c => { if (cfPanel !== 'all' && !panelNames(c).includes(cfPanel)) return false; if (cfAdmin !== 'all' && String(c.admin || '') !== cfAdmin) return false; const qt = clientQuota(c); if (cfVol === 'unlimited' && qt !== 0) return false; if (cfVol === 'limited' && qt === 0) return false; const ex = Number(c.expiry || 0); if (cfExp === 'never' && ex !== 0) return false; if (cfExp === 'first' && !(ex < 0)) return false; if (cfExp === 'dated' && !(ex > 0)) return false; if (cfExp === '7d' && !(ex > Date.now() && ex - Date.now() <= 7 * 864e5)) return false; const cf = Number(c.coef ?? 1); if (cfCoef === 'custom' && cf === 1) return false; if (cfCoef === 'default' && cf !== 1) return false; return true; }; const rows=data.clients.filter(c => { const expired = clientEnded(c), soon = clientSoon(c); const online = isOnline(c); const quota = clientQuota(c), used = clientUsed(c), ratio = quota > 0 ? used / quota : 0; const ok = clientFilter === 'all' || sortModes.includes(clientFilter) || (clientFilter === 'online' && online) || (clientFilter === 'offline' && onlineKnown(c) && !online) || (clientFilter === 'soon' && soon) || (clientFilter === 'expired' && expired) || (clientFilter === 'high' && quota > 0 && ratio >= HIGH_TRAFFIC_THRESHOLD && ratio < NEAR_TRAFFIC_THRESHOLD) || (clientFilter === 'near' && quota > 0 && ratio >= NEAR_TRAFFIC_THRESHOLD) || (clientFilter === 'disabled' && c.enable === false) || (clientFilter === 'enabled' && c.enable === true); return ok && extraOk(c) && (!q || [c.email, c.admin, ...panelNames(c), (c.inbound_names || []).join(' ')].join(' ').toLowerCase().includes(q)); }); const num=(v)=>Number(v||0); const byEmail=(a,b)=>String(a.email||'').localeCompare(String(b.email||''),undefined,{sensitivity:'base'}); const pctOf=(c)=>{const qt=clientQuota(c);return qt>0?num(c.used)/qt:0;}; rows.sort((a,b)=>{switch(sm){case 'expiry':{const ka=num(a.expiry)>0?num(a.expiry):Infinity,kb=num(b.expiry)>0?num(b.expiry):Infinity;return ka===kb?0:ka-kb;}case 'oldest':return num(a.created)-num(b.created);case 'newest':return (num(b.created)-num(a.created))||(num(b.seq)-num(a.seq));case 'updated':return num(b.updated||b.updated_at||b.modified)-num(a.updated||a.updated_at||a.modified);case 'recentOnline':return num(b.last_online||b.online_at||b.last_seen)-num(a.last_online||a.online_at||a.last_seen);case 'emailAsc':return byEmail(a,b);case 'emailDesc':return byEmail(b,a);case 'traffic':return num(b.used)-num(a.used);case 'remaining':return (clientQuota(b)-num(b.used))-(clientQuota(a)-num(a.used));default:return 0;}}); return rows; }, [data.clients, liveOnline, data.notificationSettings, query, clientFilter, cfSort, cfPanel, cfAdmin, cfVol, cfExp, cfCoef]);
    const stat = (icon, label, value, foot, pct, extra) => React.createElement("div", { className: "stat-inner", key: label },
        React.createElement("div", { className: "stat-top" },
            React.createElement("span", null, label),
            React.createElement("span", { className: "stat-icon" }, icon)),
        React.createElement("div", { className: "stat-value" }, value),
        React.createElement("div", { className: "stat-foot" }, foot),
        (pct !== null && pct !== undefined) && React.createElement("div", { className: "stat-meter" }, React.createElement("i", { style: { width: Math.max(2, Math.min(100, pct)) + '%' } })),
        extra || null);
    const statusChip = (text, kind = 'ok') => React.createElement("span", { className: 'status-chip ' + (kind === 'bad' ? 'bad' : kind === 'warn' ? 'warn' : kind === 'neutral' ? 'neutral' : ('st-' + kind)) }, text);
    const clientState = c => { if (c.offline) return 'offline'; if (clientEnded(c)) return 'expired'; if (isOnline(c)) return 'online'; if (c.enable === false || !c.enable) return 'off'; if (clientSoon(c)) return 'soon'; return 'active'; };
    const clientChip = (st) => {
        const M = {
            online:  ['wifi',        rtl ? 'آنلاین' : 'Online',            'st-online'],
            active:  ['checkCircle', t('active'),                           'st-active'],
            soon:    ['hourglass',   rtl ? 'نزدیک انقضا' : 'Expiring',     'st-soon'],
            expired: ['xCircle',     rtl ? 'منقضی' : 'Expired',            'st-expired'],
            off:     ['power',       t('disabled'),                         'st-off'],
            offline: ['wifiOff',     t('statusBad'),                        'st-expired']
        };
        const m = M[st] || M.active;
        return React.createElement("span", { className: 'status-chip cu-chip ' + m[2] + ' cu-' + st, role: 'status', title: m[1] },
            React.createElement("span", { className: 'cu-chip-ico' }, React.createElement(Ico, { n: m[0], size: 14 })),
            React.createElement("span", { className: 'cu-chip-txt' }, m[1]));
    };
    const cuHue = (str) => [...String(str || '')].reduce((a, ch) => (a * 31 + ch.charCodeAt(0)) % 360, 7);
    const pageTitle = t(page);
    const cycleTheme = () => { setThemeMode(nextTheme); try{ notify((rtl ? 'تم: ' : 'Theme: ') + themeLabel(nextTheme)); }catch(e){} };
    const rnd = (n = 10) => { const a = 'abcdefghijklmnopqrstuvwxyz0123456789'; let o = ''; const b = new Uint8Array(n); crypto.getRandomValues(b); b.forEach(x => o += a[x % a.length]); return o; };
    const uuid4 = () => crypto.randomUUID ? crypto.randomUUID() : 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => { const r = Math.random() * 16 | 0; return (c === 'x' ? r : (r & 3 | 8)).toString(16); });
    const clientForm = () => {
        const h = React.createElement;
        const sf = (k, v) => setForm(f => ({ ...f, [k]: v }));
        const adv = !!form.adv;
        const inbs = data.inbounds || [];
        const picked = (form.inbounds || []).map(Number);
        const q = String(form.inboundSearch || '').toLowerCase();
        const shownInbs = inbs.filter(i => `${i.remark || ''} ${i.protocol || ''} ${i.port || ''} ${i.id}`.toLowerCase().includes(q));
        const toggleInb = (id, on) => setForm(f => { const cur = (f.inbounds || []).map(Number); return { ...f, inbounds: on ? [...new Set([...cur, Number(id)])] : cur.filter(x => x !== Number(id)) }; });
        // "Select Panels": one independent resource group per connected panel
        // (3x-ui -> inbounds, PasarGuard -> groups). Only healthy, enabled panels
        // expose resources; a disconnected panel shows its API error + a retry.
        return h("div", { className: "cf" },
            h("div", { className: "form-grid" },
                h("div", { className: "field full" },
                    h("label", null, "* ", t('email')),
                    h("div", { className: "cf-row" },
                        h("input", { value: form.name ?? '', onChange: e => sf('name', e.target.value), placeholder: "client-001", autoCapitalize: 'none', autoCorrect: 'off', spellCheck: false }),
                        h("button", { type: "button", className: "btn secondary cf-icon", title: rtl ? 'نام تصادفی' : 'Random name', "aria-label": rtl ? 'نام تصادفی' : 'Random name', onClick: () => sf('name', rnd(10)) }, "↻"))),
                field('volume', rtl ? 'حجم (GB)' : 'Traffic (GB)', 'number', '0', { hint: rtl ? 'صفر = نامحدود' : '0 = unlimited', attrs: { inputMode: 'decimal', min: '0', step: 'any' } }),
                h("div", { className: "field" },
                    h("label", null, form.start_after_first_use ? (rtl ? 'مدت (روز)' : 'Duration (days)') : (rtl ? 'انقضا' : 'Expiry')),
                    form.start_after_first_use
                        ? h("input", { type: "number", inputMode: 'numeric', min: "0", value: form.days ?? '', onChange: e => sf('days', e.target.value) })
                        : h("input", { type: "date", value: form.expiry_date || '', min: new Date().toISOString().slice(0, 10), onChange: e => sf('expiry_date', e.target.value) }),
                    h("small", { className: "hint" }, rtl ? 'خالی/صفر = بدون انقضا' : 'Empty/0 = never expires')),
                h("div", { className: "field cf-switches" },
                    h("label", { className: "cf-switch" },
                        h("span", { className: "sw" }, h("input", { type: "checkbox", checked: !!form.start_after_first_use, onChange: e => sf('start_after_first_use', e.target.checked) }), h("i", null)),
                        h("span", null, rtl ? 'شروع مدت از اولین اتصال' : 'Start after first use')),
                    h("label", { className: "cf-switch" },
                        h("span", { className: "sw" }, h("input", { type: "checkbox", checked: form.enable !== false, onChange: e => sf('enable', e.target.checked) }), h("i", null)),
                        h("span", null, rtl ? 'فعال' : 'Enabled'))),
                mpPickerSection()),
            h("button", { type: "button", className: "cf-adv-toggle" + (adv ? " open" : ""), "aria-expanded": adv, onClick: () => sf('adv', !adv) },
                h("span", null, rtl ? 'تنظیمات پیشرفته' : 'Advanced options'),
                h("small", null, rtl ? 'ضریب، محدودیت‌ها، ریست، UUID…' : 'Coefficient, limits, reset, UUID…'),
                h("i", { "aria-hidden": true }, "⌄")),
            adv && h("div", { className: "form-grid cf-adv" },
                (owner || me?.can_set_client_coef) && field('coef', rtl ? 'ضریب مصرف' : 'Usage coefficient', 'number', String(form.coef ?? me?.coef ?? 1), { attrs: { min: '0.000001', max: '1000', step: 'any', inputMode: 'decimal' }, hint: rtl ? 'اگر خالی بماند ضریب ادمین اعمال می‌شود.' : 'Otherwise the admin coefficient applies.' }),
                field('limit_ip', rtl ? 'محدودیت IP' : 'IP limit', 'number', '0'),
                field('hwid_limit', rtl ? 'محدودیت HWID' : 'HWID limit', 'number', '0'),
                h("div", { className: "field" },
                    h("label", null, rtl ? 'ریست ترافیک' : 'Traffic reset'),
                    h("select", { value: form.traffic_reset || 'never', onChange: e => sf('traffic_reset', e.target.value) }, [['never', rtl ? 'هرگز' : 'Never'], ['hourly', rtl ? 'ساعتی' : 'Hourly'], ['daily', rtl ? 'روزانه' : 'Daily'], ['weekly', rtl ? 'هفتگی' : 'Weekly'], ['monthly', rtl ? 'ماهانه' : 'Monthly']].map(([v, l]) => h("option", { key: v, value: v }, l)))),
                h("div", { className: "field" },
                    h("label", null, rtl ? 'تمدید خودکار' : 'Auto renewal'),
                    h("select", { value: form.auto_renew_days || 0, onChange: e => sf('auto_renew_days', Number(e.target.value)) }, [[0, rtl ? 'غیرفعال' : 'Disabled'], [7, '7 d'], [30, '30 d'], [60, '60 d'], [90, '90 d'], [180, '180 d'], [365, '365 d']].map(([v, l]) => h("option", { key: v, value: v }, l)))),
                field('group', rtl ? 'گروه' : 'Group', 'text', 'e.g. customer-a'),
                field('tg_id', rtl ? 'آیدی تلگرام' : 'Telegram user ID', 'number', '0'),
                field('comment', rtl ? 'توضیحات' : 'Comment', 'text', '', { full: true }),
                h("div", { className: "field full" },
                    h("label", null, "UUID"),
                    h("div", { className: "cf-row" },
                        h("input", { value: form.uuid ?? '', dir: 'ltr', onChange: e => sf('uuid', e.target.value), placeholder: rtl ? 'خالی = ساخت خودکار' : 'Empty = auto-generated' }),
                        h("button", { type: "button", className: "btn secondary cf-icon", "aria-label": "Generate UUID", onClick: () => sf('uuid', uuid4()) }, "↻"))),
                h("div", { className: "field full" },
                    h("label", null, "Sub ID"),
                    h("div", { className: "cf-row" },
                        h("input", { value: form.sub_id ?? '', dir: 'ltr', onChange: e => sf('sub_id', e.target.value), placeholder: rtl ? 'خالی = ساخت خودکار' : 'Empty = auto-generated' }),
                        h("button", { type: "button", className: "btn secondary cf-icon", "aria-label": "Generate Sub ID", onClick: () => sf('sub_id', rnd(16)) }, "↻")),
                    h("small", { className: "hint" }, rtl ? 'رمز Trojan/Shadowsocks همیشه خودکار ساخته می‌شود.' : 'Trojan / Shadowsocks passwords are always auto-generated.'))));
    };
    const fetchInbounds = async (pid) => { try {
        const a = await api('/api/inbounds?panel=' + encodeURIComponent(pid));
        setData(d => ({ ...d, inbounds: a }));
        setForm(f => { const valid = new Set(a.map(x => Number(x.id))); const keep = (f.inbounds || []).map(Number).filter(x => valid.has(x)); return { ...f, panel: pid, inbound: f.inbound || (a[0] ? String(a[0].id) : ''), inbounds: keep.length ? keep : (a[0] ? [Number(a[0].id)] : []) }; });
    }
    catch (e) {
        notify(e.message, 'error');
    } };
    // Multi-provider: normalized inbound/group list of one panel for the client form.
    const fetchPanelResources = async (pid) => {
        setPanelRes(m => ({ ...m, [pid]: { ...(m[pid] || {}), loading: true, error: '', resources: m[pid]?.resources || [] } }));
        try {
            const list = await api('/api/panels/' + encodeURIComponent(pid) + '/resources');
            setPanelRes(m => ({ ...m, [pid]: { loading: false, error: '', resources: Array.isArray(list) ? list : [] } }));
        } catch (e) {
            setPanelRes(m => ({ ...m, [pid]: { loading: false, error: e.message || (rtl ? 'خطا در دریافت منابع' : 'Failed to load resources'), resources: [] } }));
        }
    };
    const toggleMpPanel = (pid, on) => {
        setForm(f => {
            const sel = (f.mp_sel || []).filter(x => String(x) !== String(pid));
            const ids = { ...(f.mp_ids || {}) };
            if (on) {
                sel.push(pid);
                if (!ids[pid] || !(ids[pid] || []).length) ids[pid] = [];
                fetchPanelResources(pid);
            }
            else {
                delete ids[pid];
            }
            return { ...f, mp_sel: sel, mp_ids: ids };
        });
    };
    const toggleMpResource = (pid, rid, on) => setForm(f => {
        const cur = (f.mp_ids?.[pid] || []).map(String);
        const next = on ? [...new Set([...cur, String(rid)])] : cur.filter(x => String(x) !== String(rid));
        return { ...f, mp_ids: { ...(f.mp_ids || {}), [pid]: next } };
    });
    const setMpAll = (pid, rids, on) => setForm(f => ({ ...f, mp_ids: { ...(f.mp_ids || {}), [pid]: on ? rids.map(String) : [] } }));
    useEffect(() => {
        if (modal?.kind !== 'admin' && modal?.kind !== 'editAdmin') return;
        let dead = false;
        setAdminIbs({ loading: true, byPanel: {} });
        Promise.all((data.panels || []).map(async pn => { try { const l = await api('/api/inbounds?all=1&panel=' + encodeURIComponent(pn.id)); return [pn.id, Array.isArray(l) ? l : [], true]; } catch (e) { return [pn.id, [], false]; } }))
            .then(rows => { if (!dead) setAdminIbs({ loading: false, byPanel: Object.fromEntries(rows.map(r => [r[0], r[1]])), failed: rows.filter(r => !r[2]).map(r => r[0]) }); });
        return () => { dead = true; };
    }, [modal?.kind]);
    useEffect(() => {
        if (modal?.kind !== 'admin' && modal?.kind !== 'editAdmin') return;
        (form.mp_sel || []).forEach(pid => { if (!panelRes[pid]) fetchPanelResources(pid); });
    }, [modal?.kind]);
    useEffect(() => {
        if (modal?.kind !== 'editClient' || !modal.item) return;
        let dead = false;
        const em = modal.item.email;
        api('/api/clients/' + encodeURIComponent(em) + '/assignments')
            .then(r => {
                if (dead) return;
                const list = Array.isArray(r?.panels) ? r.panels : [];
                list.forEach(a => fetchPanelResources(a.panel_id));
                const st = mpStateOf(list);
                setForm(f => ({ ...f, ...st, _mp0: mpKey(mpAssignsOf(st)) }));
            })
            .catch(e => notify(e.message, 'error'));
        return () => { dead = true; };
    }, [modal?.kind, modal?.item?.email]);
    useEffect(() => { if ((modal?.kind === 'client' || modal?.kind === 'bulkAdd') && form.panel)
        fetchInbounds(form.panel); }, [modal?.kind, form.panel]);
    const openBulkInbounds = () => {
        const items = data.clients.filter(c => sel.includes(ckey(c)));
        if (!items.length) { notify(rtl ? 'ابتدا کاربرها را انتخاب کنید' : 'Select clients first', 'error'); return; }
        setPanelRes({});
        setForm({ bulk_inbound_action: 'add', mp_sel: [], mp_ids: {}, mp_search: {} });
        setModal({ kind: 'bulkInbounds', item: null });
    };
    const panelValue = () => { const v = (form.panel !== undefined && form.panel !== null && form.panel !== '') ? form.panel : (data.panels[0]?.id ?? ''); return /^\d+$/.test(String(v)) ? Number(v) : v; };
    const submitModal = async () => { if (!modal || busy)
        return; const k = modal.kind; let payload = { ...form }; if (k === 'bulkInbounds') {
        const items = data.clients.filter(c => sel.includes(ckey(c)));
        const asg = mpAssignsOf(form);
        const action = form.bulk_inbound_action || 'add';
        if (!items.length) { notify(rtl ? 'ابتدا کاربرها را انتخاب کنید' : 'Select clients first', 'error'); return; }
        if (!asg.length) { notify(rtl ? 'حداقل یک پنل با یک Inbound یا Group انتخاب کنید' : 'Select at least one panel with an inbound or group', 'error'); return; }
        if (!(await amConfirm((rtl ? 'اعمال تغییر پنل/منبع روی ' : 'Apply panel/resource changes to ') + items.length + (rtl ? ' کاربر؟' : ' clients?'), { title: ['Edit panels', 'ویرایش پنل‌ها'], okText: ['Apply', 'اعمال'] }))) return;
        setBusy(true);
        try {
            const r = await api('/api/clients/bulk-assignments', { method: 'POST', body: JSON.stringify({ action, clients: items.map(c => ({ email: c.email })), assignments: asg }) });
            await load(true);
            const rejected = Array.isArray(r.rejected) ? r.rejected : [];
            notify((r.updated || 0) + (rtl ? ' کاربر موفق؛ ' : ' updated; ') + rejected.length + (rtl ? ' ناموفق' : ' failed') + (rejected[0] ? ' · ' + rejected[0].email + ': ' + rejected[0].error : ''), rejected.length ? 'error' : 'ok');
            if (!rejected.length) { setSel([]); setModal(null); }
        } catch (e) { notify(e.message, 'error'); }
        finally { setBusy(false); }
        return;
    } if (k === 'bulkAdd') {
        const panel = data.panels.find(p => String(p.id) === String(form.panel));
        const count = Number(form.count), volume = Number(form.volume), days = Number(form.days), coef = Number(form.coef);
        const inboundIds = [...new Set((form.inbounds || []).map(Number).filter(n => Number.isInteger(n) && n > 0))];
        const panelInboundIds = new Set((data.inbounds || []).map(i => Number(i.id)));
        if(!panel || !inboundIds.length || inboundIds.some(id => !panelInboundIds.has(id)) || !String(form.prefix||'').trim() || !Number.isInteger(count) || count<1 || count>100 || !Number.isFinite(volume) || volume<0 || !Number.isInteger(days) || days<1 || days>36500 || !Number.isFinite(coef) || coef<=0 || coef>1000){notify(rtl?'اطلاعات ساخت گروهی نامعتبر است؛ اینباندها و ضریب را بررسی کنید':'Please validate bulk fields, selected inbounds, and coefficient (> 0)','error');return;}
        setBusy(true); const results=[]; try { for(let i=1;i<=count;i++){const username=String(form.prefix).trim()+'_'+String(i).padStart(Number(form.pad||2),'0');try{const cr=await api('/api/clients',{method:'POST',body:JSON.stringify({name:username,panel:panel.id,volume,days,coef,inbounds:inboundIds,start_after_first_use:!!form.start_after_first_use})}); results.push({name:username,link:cr.link||'',success:true,coefError:''});}catch(err){results.push({name:username,error:err.message,success:false});}}
        setBulkResults(results); setModal(m=>({...m,results})); await load(true); notify(`${results.filter(x=>x.success).length}/${count} ${rtl?'کاربر ساخته شد':'clients created'}`,results.some(x=>!x.success)?'error':'ok');
        } finally {setBusy(false);} return;
    } if (k === 'client') {
        payload.name = String(form.name || '').trim();
        // Multi-panel selection: one entry per panel with its own resource ids.
        // A single 3x-ui panel keeps the legacy payload shape (panel + inbounds).
        const mpSel = (form.mp_sel || []).map(String);
        const assigns = mpSel.map(pid => {
            const p = (data.panels || []).find(x => String(x.id) === String(pid));
            const rtype = (p?.ptype === 'pasarguard') ? 'group' : 'inbound';
            return { panel_id: Number(pid), rtype, ids: ((form.mp_ids || {})[pid] || []).map(String).filter(Boolean) };
        }).filter(a => a.ids.length);
        const multi = assigns.length > 1 || (assigns.length === 1 && assigns[0].rtype === 'group');
        if (!assigns.length) {
            notify(rtl ? 'حداقل یک پنل و یک Inbound/Group انتخاب کنید' : 'Select at least one panel with one inbound/group', 'error');
            return;
        }
        if (multi) {
            payload.assignments = assigns;
            delete payload.inbounds;
            delete payload.panel;
        } else {
            payload.panel = assigns[0].panel_id;
            payload.inbounds = assigns[0].ids.map(Number).filter(Boolean);
        }
        payload.volume = Number(form.volume || 0);
        payload.coef = Number(form.coef ?? 1);
        if (!Number.isFinite(payload.coef) || payload.coef <= 0 || payload.coef > 1000) {
            notify(rtl ? 'ضریب باید بیشتر از صفر و حداکثر ۱۰۰۰ باشد' : 'Coefficient must be > 0 and ≤ 1000', 'error');
            return;
        }
        let dd = 0;
        if (form.start_after_first_use) {
            dd = Number(form.days || 0);
        }
        else if (form.expiry_date) {
            dd = Math.max(1, Math.ceil((new Date(form.expiry_date + 'T23:59:59').getTime() - Date.now()) / 86400000));
        }
        payload.days = dd;
        payload.start_after_first_use = !!form.start_after_first_use && dd > 0;
        payload.enable = form.enable !== false;
        ['tab', 'adv', 'inboundSearch', 'expiry_date', 'mp_sel', 'mp_ids', 'mp_search'].forEach(x => delete payload[x]);
        if (!payload.uuid)
            delete payload.uuid;
        if (!payload.sub_id)
            delete payload.sub_id;
        if (!payload.name) {
            notify(rtl ? 'ایمیل/نام را وارد کنید' : 'Email is required', 'error');
            return;
        }
        await run(async () => { const res = await api('/api/clients', { method: 'POST', body: JSON.stringify(payload) }); if (res?.pending) return { __msg: rtl ? 'کاربر ثبت شد؛ ساخت روی پنل‌های کند در پس‌زمینه ادامه می‌یابد.' : 'Client saved. Slow panels will finish creating it in the background.' }; return res; }, t('clientCreated'));
        return;
    } if (k === 'editClient') {
        const vol = Number(form.volume);
        if (String(form.volume).trim() === '' || !isFinite(vol) || vol < 0) {
            notify(rtl ? 'حجم نامعتبر است (صفر = نامحدود)' : 'Invalid volume (0 = unlimited)', 'error');
            return;
        }
        const coef = Number(form.coef ?? modal.item.coef ?? 1);
        if (String(form.coef ?? '').trim() === '' || !Number.isFinite(coef) || coef <= 0 || coef > 1000) {
            notify(rtl ? 'ضریب باید بیشتر از صفر و حداکثر ۱۰۰۰ باشد' : 'Coefficient must be > 0 and ≤ 1000', 'error');
            return;
        }
        const ep = { panel: modal.item.panel_id, volume: vol, coef, enable: form.enable === true };
        if (owner) ep.admin_id = Math.max(0, Number.parseInt(String(form.admin_id ?? modal.item.admin_id ?? 0), 10) || 0);
        ['limit_ip', 'hwid_limit', 'tg_id'].forEach(x => { if (String(form[x] ?? '').trim() !== '')
            ep[x] = Number(form[x]); });
        ['comment', 'group'].forEach(x => { if (String(form[x] ?? '').trim() !== '')
            ep[x] = String(form[x]); });
        if (String(form.days ?? '') !== String(form._days0 ?? '')) {
            const dv = Number(form.days);
            if (String(form.days ?? '').trim() === '' || !isFinite(dv) || dv < 0) {
                notify(rtl ? 'تعداد روز نامعتبر است' : 'Invalid days', 'error');
                return;
            }
            ep.days = dv;
        }
        if ((form.mp_sel || []).some(pid => !((form.mp_ids || {})[pid] || []).length)) { notify(rtl ? 'برای هر پنل انتخاب‌شده حداقل یک Inbound یا Group انتخاب کنید (یا پنل را از انتخاب خارج کنید)' : 'Pick at least one inbound/group for every selected panel (or unselect the panel)', 'error'); return; }
        const newName = String(form.new_email ?? modal.item.email ?? '').trim();
        if (!newName) { notify(rtl ? 'نام کاربر نمی‌تواند خالی باشد' : 'Client name cannot be empty', 'error'); return; }
        await run(async () => { let curEmail = modal.item.email; if (newName !== curEmail) { await api('/api/clients/' + encodeURIComponent(curEmail) + '/rename', { method: 'POST', body: JSON.stringify({ panel: modal.item.panel_id, name: newName }) }); curEmail = newName; } const result = await api('/api/clients/' + encodeURIComponent(curEmail), { method: 'PUT', body: JSON.stringify(ep) }); const asg = mpAssignsOf(form); if (form._mp0 !== undefined && form._mp0 !== mpKey(asg)) { const ar = await api('/api/clients/' + encodeURIComponent(curEmail) + '/assignments', { method: 'PUT', body: JSON.stringify({ assignments: asg }) }); if (!ar?.ok) throw new Error(((ar?.results || []).filter(x => !x.ok).map(x => 'پنل ' + x.panel_id + ': ' + (x.error || '')).join(' · ')) || 'ویرایش پنل‌ها ناموفق بود'); } if (owner && Number(result?.admin_id) !== ep.admin_id) throw new Error(rtl ? 'تغییر ادمین در سرور تأیید نشد؛ دوباره تلاش کنید.' : 'The server did not confirm the administrator change. Please try again.'); if (result?.pending) return { __msg: rtl ? 'ویرایش ارسال شد؛ پنل اصلی کند است و تغییر تا چند لحظه‌ی دیگر اعمال می‌شود.' : 'Edit sent. The main panel is slow; the change will be applied in a few moments.' }; }, t('clientUpdated'));
        return;
    } if (k === 'admin') {
        if (!amPwOk(form.password)) { notify((rtl ? 'رمز شرایط لازم را ندارد: ' : 'Password does not meet the requirements: ') + amPwMissing(form.password, rtl), 'error'); return; }
        payload.max_clients = Number(form.max_clients || 0);
        payload.volume = Number(form.volume || 0);
        payload.coef = Number(form.coef || 1);
        payload.can_set_client_coef = !!form.can_set_client_coef;
        payload.account_type = form.account_type || 'admin'; payload.permissions = form.permissions_inherit === false ? (form.permissions || {}) : {};
        if (form.allowed_mode === 'custom') {
            if (!mpAllowedKeys(form).length) { notify(rtl ? 'حداقل یک اینباند برای ادمین انتخاب کنید یا گزینهٔ «همه اینباندها» را بزنید' : 'Select at least one inbound, or choose “All inbounds”', 'error'); return; }
            payload.allowed = mpAllowedKeys(form); if (!payload.allowed.length) { notify(rtl ? 'اینباندهای انتخاب‌شده دیگر در پنل وجود ندارند؛ حداقل یک اینباند موجود انتخاب کنید' : 'The selected inbounds no longer exist on the panel; pick at least one existing inbound', 'error'); return; }
        } else payload.allowed = null;
        await run(() => api('/api/admins', { method: 'POST', body: JSON.stringify(payload) }));
        return;
    } if (k === 'adminCredit') {
        const amt = Number(String(form.amount || '').replace(/,/g, ''));
        if (!Number.isFinite(amt) || amt < 0 || (form.mode !== 'set' && amt <= 0)) { notify(rtl ? 'مقدار حجم را درست وارد کنید' : 'Enter a valid amount', 'error'); return; }
        await run(async () => { const r = await api('/api/admins/' + modal.item.id + '/credit', { method: 'POST', body: JSON.stringify({ mode: form.mode, amount_gb: amt, note: form.note || '' }) }); setAdminLogs(v => { const n = { ...v }; delete n[modal.item.id]; return n; }); return r; },
            rtl ? 'حجم ادمین بروزرسانی شد' : 'Admin credit updated');
        return;
    } if (k === 'editAdmin') {
        const newPw = String(form.password || '').trim();
        if (form._passwordChanged && newPw && !amPwOk(newPw)) { notify((rtl ? 'رمز شرایط لازم را ندارد: ' : 'Password does not meet the requirements: ') + amPwMissing(newPw, rtl), 'error'); return; }
        const newCredit = form.volume === '' || form.volume == null ? null : Number(form.volume);
        if (newCredit !== null && (!Number.isFinite(newCredit) || newCredit < 0)) { notify(rtl ? 'اعتبار حجمی باید صفر یا عدد مثبت باشد' : 'Credit must be zero or a positive number', 'error'); return; }
        const creditChanged = newCredit !== null && Math.abs(newCredit - Number(modal.item.volume ?? 0)) > 1e-9;
        payload = { max_clients: Number(form.max_clients), coef: Number(form.coef ?? modal.item.coef ?? 1), can_set_client_coef: !!form.can_set_client_coef, active: !!form.active, account_type: form.account_type || 'admin', permissions: form.permissions_inherit === false ? (form.permissions || {}) : {} };
        if (form.allowed_mode === 'custom') {
            if (!mpAllowedKeys(form).length) { notify(rtl ? 'حداقل یک اینباند برای ادمین انتخاب کنید یا گزینهٔ «همه اینباندها» را بزنید' : 'Select at least one inbound, or choose “All inbounds”', 'error'); return; }
            payload.allowed = mpAllowedKeys(form); if (!payload.allowed.length) { notify(rtl ? 'اینباندهای انتخاب‌شده دیگر در پنل وجود ندارند؛ حداقل یک اینباند موجود انتخاب کنید' : 'The selected inbounds no longer exist on the panel; pick at least one existing inbound', 'error'); return; }
        } else payload.allowed = null;
        if (form._passwordChanged && String(form.password || '').trim()) payload.password = String(form.password).trim();
        payload.max_clients = Number(form.max_clients);
        payload.coef = Number(form.coef ?? modal.item.coef ?? 1);
        await run(async () => {
            if (creditChanged) await api('/api/admins/' + modal.item.id + '/credit', { method: 'POST', body: JSON.stringify({ mode: 'set', amount_gb: newCredit, note: rtl ? 'ویرایش از فرم ادمین' : 'Edited in admin form' }) });
            const r = await api('/api/admins/' + modal.item.id, { method: 'PUT', body: JSON.stringify(payload) });
            const sync = r && r.inbound_sync;
            if (sync && typeof sync === 'object') {
                const summary = rtl
                    ? `تنظیمات ذخیره شد؛ اینباند انتخابی: ${sync.selected_inbound_count ?? '—'}، اتصال تأییدشده: ${sync.verified_inbound_assignments ?? '—'}، کاربران تغییرکرده: ${sync.updated}، بدون تغییر: ${sync.skipped}، خطا: ${sync.failed}`
                    : `Saved; selected inbounds: ${sync.selected_inbound_count ?? '—'}, verified assignments: ${sync.verified_inbound_assignments ?? '—'}, updated: ${sync.updated}, unchanged: ${sync.skipped}, failed: ${sync.failed}`;
                const firstError = sync.errors && sync.errors.length ? ` — ${sync.errors[0].email || ('پنل ' + sync.errors[0].panel_id)}: ${sync.errors[0].error}` : '';
                return { __msg: summary + firstError, __type: sync.failed ? 'error' : 'success' };
            }
            return r;
        });
        return;
    } if (k === 'panel') {
        payload.verify = !!form.verify;
        payload.ptype = form.ptype === 'pasarguard' ? 'pasarguard' : 'xui';
        payload.enabled = form.enabled !== false;
        await run(() => api('/api/panels', { method: 'POST', body: JSON.stringify(payload) }));
        return;
    } if (k === 'editPanel') {
        payload.verify = !!form.verify;
        payload.ptype = form.ptype || modal.item.ptype || 'xui';
        await run(() => api('/api/panels/' + modal.item.id, { method: 'PUT', body: JSON.stringify(payload) }));
        return;
    } };
    const remove = async (kind, item) => { const who = kind === 'client' ? item.email : kind === 'admin' ? (item.username || item.name || item.id) : (item.name || item.id);
        const ttl = kind === 'client' ? ['Delete client ' + who + '?', 'حذف کلاینت ' + who + '؟'] : kind === 'admin' ? ['Delete admin ' + who + '?', 'حذف ادمین ' + who + '؟'] : ['Delete panel ' + who + '?', 'حذف پنل ' + who + '؟'];
        const msg = kind === 'client' ? ['This removes the client from all of its panels and drops its traffic record. This cannot be undone.', 'کلاینت از همه پنل‌هایش حذف می‌شود و سابقه ترافیک آن پاک می‌شود. این کار قابل بازگشت نیست.'] : kind === 'admin' ? ['This administrator will be deleted. Their clients move to the owner, and the admin’s remaining credit is kept on record. This cannot be undone.', 'این ادمین حذف می‌شود. کاربرانش به مالک منتقل می‌شوند و اعتبار مصرف‌نشده‌ی او در تاریخچه ثبت می‌ماند. این کار قابل بازگشت نیست.'] : ['This will be permanently deleted. This cannot be undone.', 'این مورد برای همیشه حذف می‌شود. این کار قابل بازگشت نیست.'];
        if (!(await amConfirm(msg, { title: ttl, danger: true, okText: ['Delete', 'حذف'] })))
        return; const path = kind === 'client' ? ('/api/clients/' + encodeURIComponent(item.email) + (item.online_only ? '?panel=' + encodeURIComponent(item.panel_id) : '')) : kind === 'admin' ? '/api/admins/' + item.id : '/api/panels/' + item.id; await run(async () => { const res = await api(path, { method: 'DELETE' }); const bad = kind === 'client' ? (res?.panels || []).filter(p => !p.ok) : []; if (kind === 'admin' && res && typeof res.moved === 'number') { const pf = res.panel_failed || []; return { __msg: (rtl ? `ادمین حذف شد؛ ${res.moved} کاربر به مالک منتقل شد` : `Administrator deleted; ${res.moved} clients moved to the owner`) + (pf.length ? (rtl ? ` (گروه‌بندی ${pf.length} کاربر روی پنل اصلاح نشد)` : ` (panel group not updated for ${pf.length} clients)`) : ''), __type: pf.length ? 'error' : 'success' }; } return bad.length ? { __msg: (rtl ? 'حذف شد، اما روی این پنل‌ها ناموفق بود: ' : 'Deleted, but failed on: ') + bad.map(p => p.name + ' (' + p.error + ')').join('، '), __type: 'error' } : res; }, t('success')); };
    useEffect(()=>{const valid=new Set(data.clients.map(c=>c.email+'@'+c.panel_id));setSel(v=>v.filter(k=>valid.has(k)));},[data.clients]);
    useEffect(()=>{if(!bulkMenuOpen)return;const closeOnEsc=e=>{if(e.key==='Escape')setBulkMenuOpen(false);};const closeOutside=e=>{if(!e.target.closest('.bulk-menu-wrap'))setBulkMenuOpen(false);};document.addEventListener('keydown',closeOnEsc);document.addEventListener('pointerdown',closeOutside);return()=>{document.removeEventListener('keydown',closeOnEsc);document.removeEventListener('pointerdown',closeOutside);};},[bulkMenuOpen]);
    useEffect(() => { const mq = window.matchMedia('(max-width:760px)'); const h = () => setIsMobile(mq.matches); h(); if (mq.addEventListener) mq.addEventListener('change', h); else mq.addListener(h); return () => { if (mq.removeEventListener) mq.removeEventListener('change', h); else mq.removeListener(h); }; }, []);
    useEffect(() => { if (!mcMenu) return; const h = e => { if (!e.target.closest || !e.target.closest('.mc-kebab-wrap')) setMcMenu(null); }; document.addEventListener('click', h); return () => document.removeEventListener('click', h); }, [mcMenu]);
    useEffect(() => { localStorage.setItem('xp-lang', lang); }, [lang]);
    const ckey = (c) => c.email + '@' + c.panel_id;
    const bulk = async (action) => { const items = data.clients.filter(c => sel.includes(ckey(c))); if (!items.length || busy)
        return; if (action === 'delete' && !(await amConfirm(['This removes the selected clients from every attached inbound and drops their traffic records. This cannot be undone.', 'کلاینت‌های انتخاب‌شده از همه اینباندها حذف می‌شوند و سابقه ترافیکشان پاک می‌شود. این کار قابل بازگشت نیست.'], { title: ['Delete ' + items.length + ' clients?', 'حذف ' + items.length + ' کلاینت؟'], danger: true, okText: ['Delete', 'حذف'] })))
        return; let renewPayload = null; if (action === 'renew') {
        const rr = await amDialog({ title: ['Renew ' + items.length + ' clients', 'تمدید ' + items.length + ' کلاینت'], okText: ['Renew', 'تمدید'], fields: [
            { key: 'days', label: ['New subscription duration in days', 'مدت جدید اشتراک (روز)'], value: '30', inputmode: 'numeric', validate: v => { const n = Number(v); return (v !== '' && Number.isFinite(n) && n >= 1 && n <= 36500) ? '' : ['Enter a number of days from 1 to 36500', 'عددی بین ۱ تا ۳۶۵۰۰ روز وارد کنید']; } },
            { key: 'volume', label: ['New volume in GB (blank keeps current, 0 = unlimited)', 'حجم جدید به GB (خالی = حفظ حجم فعلی، صفر = نامحدود)'], value: '', inputmode: 'decimal', validate: v => (v === '' || (Number.isFinite(Number(v)) && Number(v) >= 0)) ? '' : ['Enter 0 or a positive number', 'عدد صفر یا بزرگ‌تر وارد کنید'] }] });
        if (!rr) return;
        const days = Number(rr.days);
        renewPayload = { days };
        if (rr.volume !== '') renewPayload.volume = Number(rr.volume);
    } setBusy(true); let ok = 0; const fail = []; for (const c of items) {
        try {
            if (action === 'delete')
                await api('/api/clients/' + encodeURIComponent(c.email) + ((c.external || c.online_only) ? '?panel=' + encodeURIComponent(c.panel_id) : ''), { method: 'DELETE' });
            else if (action === 'renew')
                await api('/api/clients/' + encodeURIComponent(c.email), { method: 'PUT', body: JSON.stringify({ panel: c.panel_id, ...renewPayload }) });
            else
                await api('/api/clients/' + encodeURIComponent(c.email), { method: 'PUT', body: JSON.stringify({ panel: c.panel_id, enable: action === 'enable' }) });
            ok++;
        }
        catch (e) {
            fail.push(c.email + ': ' + e.message);
        }
    } setBusy(false); setSel([]); notify(fail.length ? `${ok}/${items.length} OK · ${fail[0]}` : (rtl ? `${ok} مورد انجام شد` : `${ok} done`), fail.length ? 'error' : 'ok'); await load(true); };
    const copy = async (value) => { try {
        await navigator.clipboard.writeText(value);
        notify(t('success'));
    }
    catch {
        notify(value, 'error');
    } };
    const openConfigs = async (c) => { try {
        const r = await api('/api/clients/' + encodeURIComponent(c.email) + '/configs?panel=' + c.panel_id);
        setModal({ kind: 'configs', item: c, configs: r.configs || [] });
    }
    catch (e) {
        notify(e.message, 'error');
    } };
    const openUsage = async (c) => { try {
        const r = await api('/api/clients/' + encodeURIComponent(c.email) + '/usage');
        setModal({ kind: 'usage', item: c, usage: r });
    }
    catch (e) {
        notify(e.message, 'error');
    } };
    const toggleClient = async (c) => { try {
        await api('/api/clients/' + encodeURIComponent(c.email), { method: 'PUT', body: JSON.stringify({ panel: c.panel_id, enable: !c.enable }) });
        notify(rtl ? 'وضعیت تغییر کرد' : 'Status updated');
        load(true);
    }
    catch (e) {
        notify(e.message, 'error');
    } };
    const resetTraffic = async (c) => { try {
        await api('/api/clients/' + encodeURIComponent(c.email) + '/traffic/reset', { method: 'POST', body: JSON.stringify({ panel: c.panel_id }) });
        notify(rtl ? 'ترافیک کاربر صفر شد' : 'Client traffic reset to zero');
        load(true);
    }
    catch (e) {
        notify(e.message, 'error');
    } };
    const confirmResetTraffic = (c) => amConfirm(rtl ? 'ترافیک مصرف‌شده‌ی این کاربر صفر شود؟ چیزی از اعتبار ادمین کم نمی‌شود.' : "Reset this client's used traffic to zero? Nothing is deducted from the admin's credit.", { title: ['Reset traffic?', 'ریست ترافیک؟'], danger: true, okText: ['Reset', 'ریست'] }).then(ok => { if (ok) resetTraffic(c); });
    const subLink = async (c, reset = false) => { try {
        const r = reset ? await api('/api/clients/' + encodeURIComponent(c.email) + '/sub/reset', { method: 'POST', body: JSON.stringify({ panel: c.panel_id }) }) : await api('/api/clients/' + encodeURIComponent(c.email) + '/sub?panel=' + c.panel_id);
        setModal({ kind: 'sub', item: c, result: r });
    }
    catch (e) {
        notify(e.message, 'error');
    } };
    const saveBackup = async () => { await run(async () => { const res = await fetch(apiUrl('/api/backup'), { method: 'POST', body: '{}', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin' }); if (!res.ok) { const j = await res.json().catch(() => ({})); if (res.status === 401) setMe(null); throw new Error(j.error || `HTTP ${res.status}`); } const blob = await res.blob(); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = ((res.headers.get('Content-Disposition') || '').match(/filename="?([^";]+)/) || [])[1] || 'ampanel-backup.db'; a.click(); URL.revokeObjectURL(a.href); }, t('success')); };
    const [restoreProgress, setRestoreProgress] = useState(null);
    const [restoreAllowPartial, setRestoreAllowPartial] = useState(false);
    // Real upload progress via XHR (fetch has no upload events). The server then validates the file.
    const sendRestore = (f, dry, onProgress) => new Promise((resolve, reject) => {
        const fd = new FormData(); fd.append('file', f); fd.append('password', restorePw); if (dry) fd.append('dry', '1'); if (!dry && restoreAllowPartial) fd.append('allow_partial', '1');
        const xhr = new XMLHttpRequest(); xhr.open('POST', apiUrl('/api/restore/upload'));
        xhr.upload.onprogress = e => { if (e.lengthComputable && onProgress) onProgress(Math.round(e.loaded / e.total * 100)); };
        xhr.onload = () => { let j; try { j = JSON.parse(xhr.responseText); } catch (err) { j = { error: rtl ? 'پاسخ نامعتبر از سرور' : 'Invalid server response' }; }
            if (xhr.status >= 200 && xhr.status < 300 && !j.error) resolve(j);
            else { if (xhr.status === 401) setMe(null); reject(new Error(j.error || `HTTP ${xhr.status}`)); } };
        xhr.onerror = () => reject(new Error(rtl ? 'ارتباط با سرور قطع شد' : 'Connection to the server failed'));
        xhr.send(fd);
    });
    const pickRestore = async (f) => { setRestoreFile(f); setRestoreReport(null); setRestoreProgress(null); setRestoreAllowPartial(false);
        if (!f) return;
        setBusy(true); setRestoreProgress({ stage: 'upload', pct: 0, mode: 'check' });
        try {
            const r = await sendRestore(f, true, pct => setRestoreProgress(prev => ({ ...prev, stage: pct >= 100 ? 'mid' : 'upload', pct })));
            setRestoreProgress(prev => ({ ...prev, stage: 'ready' }));
            setRestoreReport(r);
        }
        catch (e) {
            setRestoreProgress(null);
            setRestoreReport({ error: e.message });
        }
        finally { setBusy(false); } };
    const restoreBackup = async () => { if (!restoreFile || busy) return; const hm = restoreReport?.kind === 'hmpanel'; const msg = hm ? (rtl ? 'اطلاعات این بکاپ به پنل فعلی اضافه می‌شود (موارد تکراری نادیده گرفته می‌شوند). ادامه می‌دهید؟' : 'This backup will be added to the current panel (duplicates are skipped). Continue?') : (restoreAllowPartial && restoreReport?.unknown?.length ? (rtl ? ' جدول‌های ناشناخته بازیابی نمی‌شوند و فایل کامل بکاپ نگه داشته می‌شود.' : ' Unknown tables will not be restored; the full backup file is kept.') : '');
        if (!(await amConfirm(msg, { title: ['Restore backup?', 'بازگردانی بکاپ؟'], danger: true, okText: ['Restore', 'بازگردانی'] }))) return;
        setBusy(true); setRestoreProgress({ stage: 'upload', pct: 0, mode: 'apply' });
        try {
            const applied = await sendRestore(restoreFile, false, pct => setRestoreProgress(prev => ({ ...prev, stage: pct >= 100 ? 'mid' : 'upload', pct })));
            setRestoreProgress(prev => ({ ...prev, stage: 'ready' }));
            setRestoreReport({ kind: restoreReport?.kind, source: restoreReport?.source, done: true, archive: applied.archive, unknown: applied.unknown || [] });
            setRestoreFile(null);
            notify(t('success'));
            await load(true);
        }
        catch (e) {
            setRestoreProgress(null);
            setRestoreReport({ error: e.message });
            notify(e.message, 'error');
        }
        finally { setBusy(false); } };
    const renderRestoreProgress = () => { const p = restoreProgress; if (!p) return null;
        const phase = p.stage === 'upload' ? 'upload' : p.stage === 'mid' ? 'work' : 'done';
        return React.createElement('div', { className: 'ra-wrap' }, React.createElement(RestoreAnim, { rtl, phase, mode: p.mode, pct: p.pct })); };
    const renderPartialConsent = () => { const r = restoreReport; if (!r || r.error || r.done || !r.unknown?.length) return null;
        return React.createElement('div', { className: 'rs-partial', dir: rtl ? 'rtl' : 'ltr', style: { margin: '12px 0', padding: '12px 14px', borderRadius: 12, border: '1px solid var(--line)', background: 'color-mix(in srgb, var(--wr,#f59e0b) 8%, transparent)' } },
            React.createElement('p', { className: 'small-muted', style: { lineHeight: 1.8, margin: '0 0 6px' } }, rtl ? 'این بکاپ جدول‌هایی دارد که این نسخه‌ی برنامه نمی‌شناسد:' : 'This backup has tables this build does not know:'),
            React.createElement('code', { style: { direction: 'ltr', display: 'block', fontSize: 12, marginBottom: 10, overflowWrap: 'anywhere' } }, r.unknown.join(', ')),
            React.createElement('label', { style: { display: 'flex', gap: 8, alignItems: 'flex-start', cursor: 'pointer', lineHeight: 1.8 } },
                React.createElement('input', { type: 'checkbox', checked: restoreAllowPartial, onChange: e => setRestoreAllowPartial(e.target.checked), style: { marginTop: 7 } }),
                React.createElement('span', null, rtl ? 'بقیه‌ی اطلاعات را همین الان بازیابی کن و فایل کامل بکاپ را برای بعد نگه دار. این جدول‌ها فعلاً بازیابی نمی‌شوند.' : 'Restore the rest now and keep the full backup file for later. These tables are not restored for now.'))); };
    const renderArchiveNote = () => { const r = restoreReport; if (!r || !r.done || !r.archive) return null;
        return React.createElement('p', { className: 'small-muted', style: { lineHeight: 1.8, margin: '8px 0 0' } }, (rtl ? 'فایل کامل بکاپ ذخیره شد: ' : 'Full backup kept: ') + 'restore-archive/' + r.archive + (rtl ? ' — بعد از نصب نسخه‌ی مربوط، همین فایل را دوباره بازیابی کنید.' : ' — after installing the matching build, restore this file again.')); };
    const renderRestoreReport = () => { const r = restoreReport; if (!r)
        return null; if (r.error)
        return React.createElement("div", { style: { margin: '12px 0' } }, statusChip(r.error, 'bad')); const hm = r.kind === 'hmpanel', src = r.source || {}; const head = hm ? (rtl ? `بکاپ HMPanel${src.version ? ' v' + src.version : ''}${src.domain ? ' · ' + src.domain : ''} — به پنل فعلی اضافه می‌شود` : `HMPanel backup${src.version ? ' v' + src.version : ''}${src.domain ? ' · ' + src.domain : ''} — will be merged`) : (rtl ? 'بکاپ AMPanel — جایگزین اطلاعات فعلی می‌شود' : 'AMPanel backup — replaces current data'); const rows = []; return React.createElement("div", { style: { margin: '14px 0' } },
        React.createElement("div", { style: { marginBottom: 8 } }, statusChip(r.done ? (rtl ? 'انجام شد' : 'Done') : (rtl ? 'آماده‌ی بازیابی' : 'Ready'), r.done ? 'ok' : 'warn')),
        React.createElement("p", { className: "small-muted", style: { lineHeight: 1.9, marginBottom: 6 } }, head),
        rows.map(([k, v]) => React.createElement("div", { className: "activity-row", key: k },
            React.createElement("span", { className: "small-muted" }, k),
            React.createElement("span", { style: { marginInlineStart: 'auto' } }, v))),
        r.safety && React.createElement("p", { className: "small-muted", style: { marginTop: 8, overflowWrap: 'anywhere' } },
            rtl ? 'نسخه‌ی ایمنی قبل از تغییر: ' : 'Safety copy: ',
            r.safety),
        (r.warnings || []).map((w, i) => React.createElement("p", { key: i, className: "small-muted", style: { marginTop: 6, lineHeight: 1.8 } },
            "\u26A0 ",
            w))); };
    const ownerOnly = owner || ['overview', 'clients', 'settings'].includes(page);
    const creditCard = () => { if (owner || !me)
        return null; const rem = Math.max(0, Number(me.volume || 0)), u = Math.max(0, Number(me.consumed ?? me.sold ?? 0)), q = u + rem, left = rem, pc = q > 0 ? Math.min(100, u / q * 100) : 0; return React.createElement("div", { className: "card credit-card" },
        React.createElement("div", { className: "card-head" },
            React.createElement("div", null,
                React.createElement("h3", null, rtl ? 'اعتبار شما' : 'Your credit'),
                React.createElement("p", null, rtl ? 'مصرف واقعی کاربران در ضریب همان کاربر ضرب می‌شود و به همان اندازه از اعتبار شما کم می‌شود' : 'Real client traffic is multiplied by that client\u2019s coefficient and deducted from your credit'))),
        React.createElement("div", { className: "credit-grid" },
            React.createElement("div", null,
                React.createElement("small", null, rtl ? 'اعتبار حجم' : 'Volume credit'),
                React.createElement("b", null, q > 0 ? q.toFixed(2) + ' GB' : (rtl ? 'نامحدود' : 'Unlimited'))),
            React.createElement("div", null,
                React.createElement("small", null, rtl ? 'مصرف‌شده (تخصیص‌یافته)' : 'Allocated'),
                React.createElement("b", null,
                    u.toFixed(2),
                    " GB")),
            React.createElement("div", null,
                React.createElement("small", null, rtl ? 'باقی‌مانده' : 'Remaining'),
                React.createElement("b", null, q > 0 ? left.toFixed(2) + ' GB' : '∞')),
            React.createElement("div", null,
                React.createElement("small", null, rtl ? 'تعداد کاربر' : 'Clients'),
                React.createElement("b", null,
                    me.n || 0,
                    Number(me.max_clients) > 0 ? ' / ' + me.max_clients : ''))),
        q > 0 && React.createElement("div", { className: "progress", style: { marginTop: 12 } },
            React.createElement("span", { style: { width: pc + '%', background: pc > 90 ? 'var(--danger)' : pc > 75 ? 'var(--warning)' : 'var(--accent)' } }))); };
    const renderOverview = () => {
        const h = React.createElement;
        const L = (en, fa) => rtl ? fa : en;
        const m = hostMetrics || {};
        const panelRows = Array.isArray(data.panels) ? data.panels : [];
        const clientRows = Array.isArray(data.clients) ? data.clients : [];
        const adminRows = Array.isArray(data.admins) ? data.admins : [];
        const nowMs = Date.now();
        const isExpired = c => Number(c.expiry) > 0 && Number(c.expiry) < nowMs;
        const onlinePanels = panelRows.filter(p => p.status === 'connected').length;
        const offlinePanels = Math.max(0, panelRows.length - onlinePanels);
        const expiredClients = clientRows.filter(isExpired).length;
        const expiringSoon = clientRows.filter(c => { const e = Number(c.expiry); return c.enable === true && e > nowMs && e - nowMs <= 3 * 86400000; }).length;
        const nearQuota = clientRows.filter(c => clientQuota(c) > 0 && Number(c.used || 0) / clientQuota(c) >= 0.9 && !isExpired(c)).length;
        const activeAdmins = adminRows.filter(a => !!Number(a.active)).length;
        const activeClients = clientRows.filter(c => c.enable === true && !isExpired(c)).length;
        const onlineCount = Array.isArray(data.online) ? data.online.length : 0;
        const pct = v => v == null || !Number.isFinite(Number(v)) ? null : Math.max(0, Math.min(100, Number(v)));
        const tone = p => p == null ? 'idle' : p >= 90 ? 'bad' : p >= 75 ? 'warn' : 'good';
        const nf = v => Number(v || 0).toLocaleString();

        /* ---------- formatters ---------- */
        const iso = x => '\u2066' + x + '\u2069';
        const fmtRaw = (v, d) => {
            v = Number(v) || 0; const U = ['B', 'KB', 'MB', 'GB', 'TB', 'PB']; let i = 0, x = Math.abs(v);
            while (x >= 1024 && i < U.length - 1) { x /= 1024; i++; }
            const dec = d != null ? d : (x >= 100 ? 0 : x >= 10 ? 1 : 2);
            return (v < 0 ? '-' : '') + x.toFixed(i === 0 ? 0 : dec) + ' ' + U[i];
        };
        const fmtB = (v, d) => iso(fmtRaw(v, d));
        const fmtRate = v => v == null || !Number.isFinite(Number(v)) ? '—' : iso(fmtRaw(v) + '/s');
        const fmtUp = s => {
            s = Number(s); if (!Number.isFinite(s) || s <= 0) return '—';
            const d = Math.floor(s / 86400), hh = Math.floor(s % 86400 / 3600), mm = Math.floor(s % 3600 / 60);
            return rtl ? (d ? d + ' روز ' : '') + hh + ' ساعت' + (d ? '' : ' ' + mm + ' دقیقه') : (d ? d + 'd ' : '') + hh + 'h' + (d ? '' : ' ' + mm + 'm');
        };

        /* ---------- tiny SVG helpers ---------- */
        const I = d => h('svg', { viewBox: '0 0 24 24', width: 18, height: 18, fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': 'true' }, d.split('|').map((p, i) => h('path', { key: i, d: p })));
        const ICONS = {
            panels: 'M4 6h16v5H4z|M4 13h16v5H4z|M8 8.5h.01|M8 15.5h.01',
            admins: 'M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6z|M9 12l2 2 4-4',
            clients: 'M16 19v-1.5a3.5 3.5 0 0 0-3.5-3.5h-3A3.5 3.5 0 0 0 6 17.5V19|M11 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6|M18 19v-1a3 3 0 0 0-2-2.8|M15.5 5.2a3 3 0 0 1 0 5.6',
            online: 'M3 12h4l2-6 4 12 2-6h6',
            clean: 'M5 7h14|M10 7V5h4v2|M7 7l1 12h8l1-12|M10 11v5|M14 11v5',
            today: 'M13 3L5 13h6l-1 8 8-10h-6z',
            month: 'M5 5h14v15H5z|M5 10h14|M9 3v4|M15 3v4',
            net: 'M8 4v14|M4 14l4 4 4-4|M16 20V6|M12 10l4-4 4 4'
        };
        const spark = (vals, fixedMax) => {
            if (!vals || vals.length < 2) return h('div', { className: 'dm-spark empty' });
            const mx = fixedMax || Math.max(...vals, 0.0001);
            const d = vals.map((v, i) => (i ? 'L' : 'M') + (i * 100 / (vals.length - 1)).toFixed(1) + ' ' + (22 - (Math.min(v, mx) / mx) * 20).toFixed(1)).join(' ');
            return h('svg', { className: 'dm-spark', viewBox: '0 0 100 24', preserveAspectRatio: 'none' },
                h('path', { d: d + ' L100 24 L0 24 Z', className: 'dm-spark-fill' }),
                h('path', { d, className: 'dm-spark-line' }));
        };
        const netSpark = () => {
            const hs = netHist.filter(x => x.up != null && x.down != null);
            if (hs.length < 2) return h('div', { className: 'dm-spark empty' });
            const mx = Math.max(1, ...hs.map(x => Math.max(x.up, x.down)));
            const path = k => hs.map((x, i) => (i ? 'L' : 'M') + (i * 100 / (hs.length - 1)).toFixed(1) + ' ' + (22 - (x[k] / mx) * 20).toFixed(1)).join(' ');
            return h('svg', { className: 'dm-spark', viewBox: '0 0 100 24', preserveAspectRatio: 'none' },
                h('path', { d: path('down'), className: 'dm-sl down' }),
                h('path', { d: path('up'), className: 'dm-sl up' }));
        };
        const gauge = (label, val, sub, key) => {
            const p = pct(val), t = tone(p);
            const hist = key ? netHist.map(x => x[key]).filter(x => x != null) : [];
            return h('div', { className: 'dm-gauge t-' + t },
                h('div', { className: 'dm-ring' },
                    h('svg', { viewBox: '0 0 100 100' },
                        h('circle', { className: 'dm-ring-bg', cx: 50, cy: 50, r: 42, pathLength: 100 }),
                        p != null && h('circle', { className: 'dm-ring-fg', cx: 50, cy: 50, r: 42, pathLength: 100, strokeDasharray: p + ' 100' })),
                    h('b', null, p == null ? '—' : Math.round(p) + '%')),
                h('div', { className: 'dm-gauge-info' },
                    h('span', null, label),
                    h('small', { title: sub || '' }, sub || '—'),
                    key ? spark(hist, 100) : null));
        };

        /* ---------- alerts (derived only from real data) ---------- */
        const alerts = [];
        if (panelRows.length === 0) alerts.push({ lvl: 'warn', t: L('No panels are configured yet', 'هنوز هیچ پنلی پیکربندی نشده است'), go: 'panels', cta: L('Add panel', 'افزودن پنل') });
        panelRows.filter(p => p.status === 'error' || p.status === 'degraded').forEach(p => alerts.push({
            lvl: p.status === 'degraded' ? 'warn' : 'bad',
            t: rtl ? 'پنل «' + (p.name || '#' + p.id) + '» ' + (p.status === 'degraded' ? 'با اختلال کار می‌کند' : 'در دسترس نیست') : 'Panel “' + (p.name || '#' + p.id) + '” ' + (p.status === 'degraded' ? 'is degraded' : 'is unreachable'),
            go: 'panels', cta: L('Inspect', 'بررسی')
        }));
        [['CPU', m.cpu_percent], ['RAM', m.ram_percent], [L('Disk', 'دیسک'), m.disk_percent]].forEach(([nm, v]) => {
            const p = pct(v);
            if (p != null && p >= 85) alerts.push({ lvl: p >= 95 ? 'bad' : 'warn', t: rtl ? 'مصرف ' + nm + ' سرور ' + Math.round(p) + '٪ است' : nm + ' usage is at ' + Math.round(p) + '%' });
        });
        if (cs.error) alerts.push({ lvl: 'bad', t: String(cs.error) });
        if (data.onlineMeta?.error) alerts.push({ lvl: 'warn', t: String(data.onlineMeta.error) });
        if (m.error) alerts.push({ lvl: 'bad', t: String(m.error) });
        if (nearQuota > 0) alerts.push({ lvl: 'warn', t: rtl ? nf(nearQuota) + ' کاربر بیش از ۹۰٪ حجم خود را مصرف کرده‌اند' : nf(nearQuota) + ' clients have used over 90% of their quota', go: 'clients', cta: L('Review', 'مشاهده') });
        if (expiringSoon > 0) alerts.push({ lvl: 'warn', t: rtl ? nf(expiringSoon) + ' کاربر تا ۳ روز دیگر منقضی می‌شوند' : nf(expiringSoon) + ' clients expire within 3 days', go: 'clients', cta: L('Review', 'مشاهده') });
        if (expiredClients > 0) alerts.push({ lvl: 'info', t: rtl ? nf(expiredClients) + ' کاربر منقضی‌شده آماده پاک‌سازی هستند' : nf(expiredClients) + ' expired clients are ready for cleanup', go: 'clients', cta: L('Clean up', 'پاک‌سازی') });
        const order = { bad: 0, warn: 1, info: 2 };
        alerts.sort((a, b) => order[a.lvl] - order[b.lvl]);
        const badN = alerts.filter(a => a.lvl === 'bad').length, warnN = alerts.filter(a => a.lvl === 'warn').length;
        const overall = badN ? 'bad' : warnN ? 'warn' : 'good';

        const liveState = m.error ? 'bad' : (m.warming || m.health === 'partial') ? 'warn' : m.sampled_at ? 'good' : 'idle';
        const liveLabel = liveState === 'bad' ? L('Offline', 'قطع') : liveState === 'warn' ? L('Warming up', 'در حال آماده‌سازی') : liveState === 'good' ? L('Live', 'زنده') : L('Connecting', 'در حال اتصال');
        const sampledAt = m.sampled_at ? iso(new Date(m.sampled_at * 1000).toLocaleTimeString()) : '—';

        /* ---------- traffic buckets ---------- */
        const isH = trafficRange === '24h';
        const pad2 = x => String(x).padStart(2, '0');
        const keyOf = d => d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
        const parseKey = s => { const mt = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/.exec(String(s || '')); return mt ? new Date(+mt[1], +mt[2] - 1, +mt[3], +(mt[4] || 0), +(mt[5] || 0), 0, 0) : null; };
        const tOk = !!trafficData && !trafficData.error;
        const rawDaily = tOk && Array.isArray(trafficData.daily) ? trafficData.daily : [];
        const byKey = new Map(rawDaily.map(x => [String(x.date), x]));
        const buckets = [];
        if (tOk) {
            const endD = parseKey(trafficData.range?.to), startD = parseKey(trafficData.range?.from);
            const push = (k, label) => { const r = byKey.get(k); buckets.push({ key: k, label, bytes: Number(r?.bytes) || 0, events: Number(r?.events) || 0 }); };
            if (isH && endD) {
                endD.setMinutes(0, 0, 0);
                for (let i = 23; i >= 0; i--) { const d = new Date(endD.getTime() - i * 3600000); push(keyOf(d) + ' ' + pad2(d.getHours()) + ':00', pad2(d.getHours()) + ':00'); }
            } else if (!isH && startD && endD) {
                startD.setHours(0, 0, 0, 0); const cur = new Date(startD); let guard = 0;
                while (cur <= endD && guard++ < 400) { const k = keyOf(cur); push(k, k.slice(5)); cur.setDate(cur.getDate() + 1); }
            } else rawDaily.forEach(r => push(String(r.date), String(r.date).slice(isH ? 11 : 5)));
        }
        const vals = buckets.map(b => b.bytes), n = buckets.length;
        const totalB = tOk ? (Number(trafficData.total?.bytes) || vals.reduce((a, b) => a + b, 0)) : 0;
        const upB = Number(trafficData?.total?.upload_bytes) || 0, dnB = Number(trafficData?.total?.download_bytes) || 0;
        const maxV = Math.max(0, ...vals);
        const peakIdx = maxV > 0 ? vals.indexOf(maxV) : -1;
        const avgB = n ? totalB / n : 0;
        const uIdx = maxV >= Math.pow(1024, 4) ? 4 : maxV >= Math.pow(1024, 3) ? 3 : maxV >= Math.pow(1024, 2) ? 2 : maxV >= 1024 ? 1 : 0;
        const div = Math.pow(1024, uIdx), uName = ['B', 'KB', 'MB', 'GB', 'TB'][uIdx];
        const niceCeil = x => { if (x <= 0) return 1; const e = Math.pow(10, Math.floor(Math.log10(x))), f = x / e; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * e; };
        const topU = niceCeil(Math.max(maxV, 1) / div * 1.08), yMax = topU * div;
        const fmtTick = v => String(parseFloat(v >= 100 ? v.toFixed(0) : v >= 10 ? v.toFixed(1) : v.toFixed(2)));
        const X = i => n < 2 ? 500 : i * 1000 / (n - 1);
        const Y = v => 290 - (Math.min(v, yMax) / yMax) * 280;
        const clampY = y => Math.max(10, Math.min(290, y));
        const pts = vals.map((v, i) => [X(i), Y(v)]);
        const smooth = P => {
            if (P.length < 2) return '';
            let d = 'M' + P[0][0].toFixed(1) + ' ' + P[0][1].toFixed(1);
            for (let i = 0; i < P.length - 1; i++) {
                const p0 = P[i - 1] || P[i], p1 = P[i], p2 = P[i + 1], p3 = P[i + 2] || p2, t = 0.17;
                d += ' C' + (p1[0] + (p2[0] - p0[0]) * t).toFixed(1) + ' ' + clampY(p1[1] + (p2[1] - p0[1]) * t).toFixed(1) + ',' + (p2[0] - (p3[0] - p1[0]) * t).toFixed(1) + ' ' + clampY(p2[1] - (p3[1] - p1[1]) * t).toFixed(1) + ',' + p2[0].toFixed(1) + ' ' + p2[1].toFixed(1);
            }
            return d;
        };
        const linePath = smooth(pts), areaPath = pts.length > 1 ? linePath + ' L1000 290 L0 290 Z' : '';
        const xp = i => n < 2 ? 50 : i / (n - 1) * 100;
        const yp = v => Y(v) / 300 * 100;
        const hi = chartHover != null && chartHover < n ? chartHover : null, hb = hi != null ? buckets[hi] : null;
        const xTicks = n ? [...new Set(Array.from({ length: Math.min(6, n) }, (_, k) => Math.round(k * (n - 1) / ((Math.min(6, n) - 1) || 1))))] : [];
        const hitMove = e => {
            const r = e.currentTarget.getBoundingClientRect(), cx = e.touches && e.touches[0] ? e.touches[0].clientX : e.clientX;
            const ratio = r.width ? Math.min(1, Math.max(0, (cx - r.left) / r.width)) : 0, idx = n < 2 ? 0 : Math.round(ratio * (n - 1));
            if (idx !== chartHover) setChartHover(idx);
        };
        const tipSide = hi == null ? 'c' : xp(hi) > 76 ? 'r' : xp(hi) < 24 ? 'l' : 'c';

        const chart = !tOk
            ? (!trafficData ? h('div', { className: 'dm-skel' }) : h('div', { className: 'dm-chart-msg' }, trafficData.error))
            : h('div', { className: 'dm-chart' },
                h('div', { className: 'dm-plot' },
                    [0, 1, 2, 3, 4].map(k => h('span', { key: 'y' + k, className: 'dm-yl', style: { top: ((10 + k * 70) / 300 * 100) + '%' } }, k === 4 ? '0' : fmtTick(topU * (4 - k) / 4) + ' ' + uName)),
                    h('svg', { viewBox: '0 0 1000 300', preserveAspectRatio: 'none', role: 'img', 'aria-label': L('Traffic usage chart', 'نمودار مصرف ترافیک') },
                        h('defs', null, h('linearGradient', { id: 'dmFill', x1: 0, y1: 0, x2: 0, y2: 1 },
                            h('stop', { offset: '0%', style: { stopColor: 'var(--accent)', stopOpacity: 0.34 } }),
                            h('stop', { offset: '100%', style: { stopColor: 'var(--accent)', stopOpacity: 0 } }))),
                        [0, 1, 2, 3, 4].map(k => h('line', { key: 'g' + k, className: 'dm-grid', x1: 0, x2: 1000, y1: 10 + k * 70, y2: 10 + k * 70 })),
                        areaPath && h('path', { d: areaPath, fill: 'url(#dmFill)' }),
                        totalB > 0 && h('line', { className: 'dm-avg', x1: 0, x2: 1000, y1: Y(avgB), y2: Y(avgB) }),
                        linePath && h('path', { d: linePath, className: 'dm-line' })),
                    peakIdx >= 0 && hi == null && h('span', { className: 'dm-peak', style: { left: xp(peakIdx) + '%', top: yp(vals[peakIdx]) + '%' }, title: L('Peak', 'اوج مصرف') }),
                    totalB > 0 && h('span', { className: 'dm-avg-tag', style: { top: yp(avgB) + '%' } }, L('avg ', 'میانگین ') + fmtB(avgB)),
                    hb && h('span', { className: 'dm-cross', style: { left: xp(hi) + '%' } }),
                    hb && h('span', { className: 'dm-dot', style: { left: xp(hi) + '%', top: yp(hb.bytes) + '%' } }),
                    hb && h('div', { className: 'dm-tip ' + tipSide, style: { left: xp(hi) + '%', direction: rtl ? 'rtl' : 'ltr' } },
                        h('small', null, iso(hb.key)),
                        h('b', null, fmtB(hb.bytes)),
                        h('span', null, (totalB > 0 ? (hb.bytes / totalB * 100).toFixed(1) : '0.0') + '% ' + L('of period', 'از کل بازه') + ' · ' + nf(hb.events) + ' ' + L('samples', 'نمونه'))),
                    totalB === 0 && h('div', { className: 'dm-empty' }, L('No traffic recorded in this period', 'در این بازه ترافیکی ثبت نشده است')),
                    h('div', { className: 'dm-hit', onMouseMove: hitMove, onTouchStart: hitMove, onTouchMove: hitMove, onMouseLeave: () => setChartHover(null), onTouchEnd: () => setChartHover(null) })),
                h('div', { className: 'dm-xl' }, xTicks.map((i, k) => h('span', { key: 'x' + i, className: k === 0 ? 'first' : k === xTicks.length - 1 ? 'last' : '', style: { left: xp(i) + '%' } }, buckets[i].label))));

        /* ---------- live network chart (host card) ---------- */
        const nh = netHist.filter(x => x.up != null && x.down != null);
        const nmx = Math.max(1, ...nh.map(x => Math.max(x.up, x.down))) * 1.1;
        const nPath = k => nh.map((x, i) => (i ? 'L' : 'M') + (i * 200 / (nh.length - 1)).toFixed(1) + ' ' + (56 - (x[k] / nmx) * 52).toFixed(1)).join(' ');
        const netChart = h('div', { className: 'dm-netchart' },
            h('div', { className: 'dm-netchart-head' },
                h('b', null, L('Network throughput', 'نرخ انتقال شبکه')),
                h('span', { className: 'dm-legend' }, h('i', { className: 'dn' }), L('Download ', 'دریافت ') + fmtRate(m.network_download_bps), h('i', { className: 'up' }), L('Upload ', 'ارسال ') + fmtRate(m.network_upload_bps))),
            nh.length > 1
                ? h('div', { className: 'dm-netchart-body' },
                    h('svg', { viewBox: '0 0 200 60', preserveAspectRatio: 'none' },
                        h('defs', null, h('linearGradient', { id: 'dmNetFill', x1: 0, y1: 0, x2: 0, y2: 1 }, h('stop', { offset: '0%', style: { stopColor: 'var(--chart2,var(--accent))', stopOpacity: 0.32 } }), h('stop', { offset: '100%', style: { stopColor: 'var(--chart2,var(--accent))', stopOpacity: 0 } }))),
                        [4, 30, 56].map(y => h('line', { key: y, className: 'dm-grid', x1: 0, x2: 200, y1: y, y2: y })),
                        h('path', { d: nPath('down') + ' L200 56 L0 56 Z', fill: 'url(#dmNetFill)' }),
                        h('path', { d: nPath('down'), className: 'dm-sl down' }),
                        h('path', { d: nPath('up'), className: 'dm-sl up' })),
                    h('span', { className: 'dm-netchart-max' }, L('peak ', 'اوج ') + fmtRate(nmx / 1.1)))
                : h('div', { className: 'dm-list-empty' }, m.monitoring_available === false ? L('Install psutil on the server for live network stats', 'برای نمایش شبکه، psutil را روی سرور نصب کنید') : L('Collecting samples…', 'در حال جمع‌آوری نمونه‌ها…')));

        /* ---------- stat cards ---------- */
        const stat = o => h('div', { className: 'dm-stat' + (o.tone ? ' t-' + o.tone : '') + (o.cls ? ' ' + o.cls : '') },
            h('div', { className: 'dm-stat-top' }, h('span', { className: 'dm-ico' }, I(ICONS[o.icon])), h('span', { className: 'dm-stat-label' }, o.label)),
            h('strong', { className: 'dm-stat-value' }, o.value),
            o.sub && h('div', { className: 'dm-stat-sub' }, o.sub),
            o.bar != null && h('div', { className: 'dm-bar' }, h('i', { style: { width: Math.max(0, Math.min(100, o.bar)) + '%' } })),
            o.extra);
        const subPair = (a, b) => h(React.Fragment, null, h('b', { className: 'g' }, a), h('b', { className: 'r' }, b));
        const splitSub = t => t && !trafficData?.error && (Number(t.upload_bytes) + Number(t.download_bytes)) > 0 ? iso('↑ ' + fmtRaw(t.upload_bytes) + '  ·  ↓ ' + fmtRaw(t.download_bytes)) : (t ? nf(t.events || 0) + ' ' + L('samples', 'نمونه ثبت‌شده') : null);
        const netOk = m.monitoring_available !== false && (m.network_upload_bps != null || m.network_download_bps != null);
        const netTotal = netOk ? (Number(m.network_upload_bps) || 0) + (Number(m.network_download_bps) || 0) : null;

        const stats = [
            stat({ icon: 'panels', label: L('Panels', 'پنل‌ها'), value: nf(panelRows.length), sub: subPair(onlinePanels + L(' online', ' آنلاین'), offlinePanels + L(' offline', ' آفلاین')), bar: panelRows.length ? onlinePanels / panelRows.length * 100 : 0, tone: panelRows.length === 0 ? '' : offlinePanels ? 'warn' : 'good' }),
            stat({ icon: 'admins', label: L('Admins', 'مدیران'), value: owner ? nf(adminRows.length) : '—', sub: owner ? subPair(activeAdmins + L(' active', ' فعال'), (adminRows.length - activeAdmins) + L(' disabled', ' غیرفعال')) : null, bar: owner && adminRows.length ? activeAdmins / adminRows.length * 100 : 0, tone: 'good' }),
            stat({ icon: 'clients', label: L('Clients', 'کاربران'), value: nf(clientRows.length), sub: subPair(activeClients + L(' active', ' فعال'), expiredClients + L(' expired', ' منقضی')), bar: clientRows.length ? activeClients / clientRows.length * 100 : 0, tone: 'good' }),
            stat({ icon: 'online', label: L('Online users', 'کاربران آنلاین'), value: nf(onlineCount), sub: clientRows.length ? L('of ', 'از ') + nf(activeClients) + L(' active clients', ' کاربر فعال') : L('Currently connected', 'اتصال‌های فعال در لحظه'), bar: activeClients ? onlineCount / activeClients * 100 : 0, tone: 'good' }),
            stat({
                icon: 'clean', label: L('Cleanup ready', 'آماده پاک‌سازی'), value: nf(expiredClients), sub: L('Clients whose subscription has ended', 'کاربرانی که مهلت اشتراک آن‌ها تمام شده'), tone: expiredClients ? 'warn' : '',
                extra: h('button', { type: 'button', className: 'dm-link', onClick: () => setPage('clients') }, L('Review clients', 'مشاهده و مدیریت کاربران'), h(Ico, { n: 'arrow-left', size: 14 }))
            }),
            stat({ icon: 'today', label: L("Today's usage", 'مصرف امروز'), value: !trafficData ? '…' : tOk ? fmtB(trafficData.today?.bytes ?? 0) : '—', sub: tOk ? splitSub(trafficData.today) : null }),
            stat({ icon: 'month', label: L('Monthly usage', 'مصرف ماهانه'), value: !trafficData ? '…' : tOk ? fmtB(trafficData.month?.bytes ?? 0) : '—', sub: tOk ? splitSub(trafficData.month) : null }),
            stat({
                icon: 'net', label: L('Live network', 'ترافیک زنده شبکه'), cls: 'dm-net-card', tone: netOk ? 'good' : '',
                value: netOk ? fmtRate(netTotal) : '—',
                extra: h('div', { className: 'dm-net' },
                    h('div', { className: 'dm-net-row down' }, h('span', null, '↓ ' + L('Download', 'دریافت')), h('b', null, fmtRate(m.network_download_bps))),
                    h('div', { className: 'dm-net-row up' }, h('span', null, '↑ ' + L('Upload', 'ارسال')), h('b', null, fmtRate(m.network_upload_bps))),
                    netOk ? netSpark() : h('small', { className: 'dm-net-note' }, L('Install psutil on the server to enable live network stats.', 'برای نمایش شبکه، psutil را روی سرور نصب کنید.')))
            })
        ];

        /* ---------- top lists ---------- */
        const share = (b, t) => t > 0 ? Math.min(100, b / t * 100) : 0;
        const rankRow = (i, name, sub, bytes, total) => h('div', { className: 'dm-rank', key: i + '-' + name },
            h('span', { className: 'dm-rank-n' }, i + 1),
            h('div', { className: 'dm-rank-main' },
                h('div', { className: 'dm-rank-name' }, h('span', { title: name }, name), h('b', null, fmtB(bytes))),
                h('div', { className: 'dm-bar thin' }, h('i', { style: { width: Math.max(2, share(bytes, total)) + '%' } })),
                sub && h('small', null, sub)),
            h('em', null, share(bytes, total).toFixed(0) + '%'));
        const emptyList = L('No usage recorded yet', 'هنوز مصرفی ثبت نشده است');
        const byClient = tOk && Array.isArray(trafficData.by_client) ? trafficData.by_client.slice(0, 6) : [];
        const byAdmin = tOk && owner && Array.isArray(trafficData.by_admin) ? trafficData.by_admin.slice(0, 6) : [];
        const statusLbl = s => s === 'connected' ? L('Online', 'آنلاین') : s === 'degraded' ? L('Degraded', 'دچار اختلال') : s === 'error' ? L('Offline', 'آفلاین') : L('Pending', 'در انتظار');
        const statusTone = s => s === 'connected' ? 'good' : s === 'degraded' ? 'warn' : s === 'error' ? 'bad' : 'idle';

        return h('div', { className: 'page dm-dashboard' },
            h('div', { className: 'dm-header' },
                h('div', null, h('h2', null, L('Dashboard', 'داشبورد مدیریتی')), h('p', null, L('Real-time monitoring of panels, resellers, clients and server health.', 'پایش لحظه‌ای پنل‌ها، نمایندگان، کاربران و سلامت سرور'))),
                h('div', { className: 'dm-actions' },
                    h('span', { className: 'dm-pill t-' + liveState }, h('i'), liveLabel, h('small', null, sampledAt)),
                    h('button', { className: 'dm-btn', type: 'button', onClick: () => { refresh(); api('/api/host-metrics').then(setHostMetrics).catch(e => setHostMetrics({ error: e.message })); } }, '↻ ' + L('Refresh', 'تازه‌سازی')))),

            h('div', { className: 'dm-top' },
                h('section', { className: 'card dm-card dm-host' },
                    h('div', { className: 'dm-card-head' }, h('div', null, h('h3', null, h(Ico, { n: 'server', size: 17 }), L('Host health', 'سلامت سرور')), h('p', null, L('Live resource telemetry of the AMPanel host', 'پایش لحظه‌ای منابع سرور AMPanel')))),
                    h('div', { className: 'dm-gauges' },
                        gauge('CPU', m.cpu_percent, Array.isArray(m.load_average) ? iso('Load ' + m.load_average.map(x => Number(x).toFixed(2)).join(' · ')) : (m.monitoring_available === false ? L('needs psutil', 'نیازمند psutil') : '—'), 'cpu'),
                        gauge('RAM', m.ram_percent, m.ram_total ? iso(fmtRaw(m.ram_used) + ' / ' + fmtRaw(m.ram_total)) : '—', 'ram'),
                        gauge(L('Disk', 'دیسک'), m.disk_percent, m.disk_total ? iso(fmtRaw(m.disk_total - m.disk_free) + ' / ' + fmtRaw(m.disk_total)) : '—', null)),
                    netChart,
                    h('div', { className: 'dm-host-foot' },
                        h('span', null, h('em', null, L('Uptime', 'آپتایم')), h('b', null, fmtUp(m.uptime_seconds))),
                        h('span', null, h('em', null, '↓'), h('b', null, fmtRate(m.network_download_bps))),
                        h('span', null, h('em', null, '↑'), h('b', null, fmtRate(m.network_upload_bps))),
                        h('span', null, h('em', null, L('Free disk', 'فضای آزاد')), h('b', null, m.disk_free != null ? fmtB(m.disk_free) : '—')))),
                h('section', { className: 'card dm-card dm-alerts' },
                    h('div', { className: 'dm-card-head' },
                        h('div', null, h('h3', null, h(Ico, { n: 'bell', size: 17 }), L('System alerts', 'هشدارهای سیستم')), h('p', null, L('Derived from live panel, sync and host data', 'بر اساس داده زنده پنل‌ها، همگام‌سازی و سرور'))),
                        h('span', { className: 'dm-pill t-' + overall }, h('i'), overall === 'good' ? L('Healthy', 'سالم') : overall === 'warn' ? warnN + L(' warning', ' هشدار') : badN + L(' critical', ' بحرانی'))),
                    alerts.length === 0
                        ? h('div', { className: 'dm-ok' }, h('span', null, I('M5 12l4 4 10-10')), h('div', null, h('b', null, L('All systems operational', 'همه سامانه‌ها در وضعیت عادی هستند')), h('small', null, L('No issues detected across panels, sync and host resources.', 'مشکلی در پنل‌ها، همگام‌سازی و منابع سرور شناسایی نشد.'))))
                        : h('div', { className: 'dm-alert-list' },
                            alerts.slice(0, 6).map((a, i) => h('div', { className: 'dm-alert t-' + a.lvl, key: i }, h('i'), h('span', null, a.t), a.go && h('button', { type: 'button', onClick: () => setPage(a.go) }, a.cta))),
                            alerts.length > 6 && h('small', { className: 'dm-more' }, '+' + (alerts.length - 6) + L(' more', ' مورد دیگر'))))),

            h('div', { className: 'dm-section' }, h('h3', null, L('Business & usage analytics', 'آمار کسب‌وکار و میزان استفاده')), h('p', null, L('Platform statistics derived from the local database.', 'آمار پلتفرم بر اساس داده‌های پایگاه‌داده محلی'))),
            h('div', { className: 'dm-stats' }, ...stats),

            h('section', { className: 'card dm-card dm-traffic' },
                h('div', { className: 'dm-tr-head' },
                    h('div', null, h('h3', null, L('Traffic volume', 'نمودار ترافیک')), h('p', null, L('Measured usage from the admin usage ledger', 'مصرف اندازه‌گیری‌شده از دفتر ثبت مصرف ادمین‌ها'))),
                    h('div', { className: 'dm-ranges', role: 'tablist' }, [['24h', L('24h', '۲۴ ساعت')], ['7d', L('7 days', '۷ روز')], ['30d', L('30 days', '۳۰ روز')], ['90d', L('90 days', '۹۰ روز')]].map(([v, l]) => h('button', { key: v, type: 'button', role: 'tab', 'aria-selected': trafficRange === v, className: trafficRange === v ? 'active' : '', onClick: () => { setChartHover(null); setTrafficRange(v); } }, l)))),
                h('div', { className: 'dm-kpis' },
                    h('div', { className: 'dm-kpi main' }, h('em', null, L('Total in period', 'مجموع بازه')), h('strong', null, tOk ? fmtB(totalB) : '—'), h('small', null, tOk && trafficData.range ? iso(trafficData.range.from + ' → ' + trafficData.range.to) : '')),
                    h('div', { className: 'dm-kpi' }, h('em', null, L('Peak', 'اوج مصرف')), h('strong', null, peakIdx >= 0 ? fmtB(maxV) : '—'), h('small', null, peakIdx >= 0 ? iso(buckets[peakIdx].key) : '')),
                    h('div', { className: 'dm-kpi' }, h('em', null, isH ? L('Avg / hour', 'میانگین ساعتی') : L('Avg / day', 'میانگین روزانه')), h('strong', null, tOk ? fmtB(avgB) : '—'), h('small', null, tOk ? nf(trafficData.total?.events || 0) + ' ' + L('samples', 'نمونه') : '')),
                    h('div', { className: 'dm-kpi' }, h('em', null, L('Upload / Download', 'ارسال / دریافت')),
                        (upB + dnB) > 0
                            ? h(React.Fragment, null, h('div', { className: 'dm-split' }, h('i', { style: { width: share(upB, upB + dnB) + '%' } }), h('i', { className: 'dn', style: { width: share(dnB, upB + dnB) + '%' } })), h('small', null, iso('↑ ' + fmtRaw(upB) + '   ↓ ' + fmtRaw(dnB))))
                            : h(React.Fragment, null, h('strong', null, '—'), h('small', null, L('Split unavailable for legacy records', 'تفکیک برای رکوردهای قدیمی موجود نیست'))))),
                chart,
                h('div', { className: 'dm-tr-foot' }, h('span', null, L('Auto-refresh every 30s', 'بروزرسانی خودکار هر ۳۰ ثانیه')), h('span', null, L('Hover the chart for details', 'برای جزئیات روی نمودار حرکت کنید')))),

            h('div', { className: 'dm-lists' },
                h('section', { className: 'card dm-card' },
                    h('div', { className: 'dm-card-head' }, h('div', null, h('h3', null, L('Top clients', 'پرمصرف‌ترین کاربران')), h('p', null, L('By measured usage in the selected period', 'بر اساس مصرف اندازه‌گیری‌شده در بازه انتخابی')))),
                    byClient.length ? byClient.map((r, i) => rankRow(i, r.email || '—', r.admin, r.bytes, totalB)) : h('div', { className: 'dm-list-empty' }, emptyList)),
                owner && h('section', { className: 'card dm-card' },
                    h('div', { className: 'dm-card-head' }, h('div', null, h('h3', null, L('Top admins', 'پرمصرف‌ترین ادمین‌ها')), h('p', null, L('Usage and client count per admin', 'مصرف و تعداد کاربر هر ادمین')))),
                    byAdmin.length ? byAdmin.map((r, i) => rankRow(i, r.admin || '—', nf(r.clients) + L(' clients', ' کاربر'), r.bytes, totalB)) : h('div', { className: 'dm-list-empty' }, emptyList)),
                h('section', { className: 'card dm-card' },
                    h('div', { className: 'dm-card-head' }, h('div', null, h('h3', null, L('Panel status', 'وضعیت پنل‌ها')), h('p', null, L('Connection state of every 3x-ui panel', 'وضعیت اتصال همه پنل‌های 3x-ui')))),
                    panelRows.length ? panelRows.slice(0, 8).map(p => h('div', { className: 'dm-panel-row', key: p.id },
                        h('i', { className: 't-' + statusTone(p.status) }),
                        h('div', null, h('b', null, p.name || '#' + p.id), h('small', null, nf(p.n || 0) + L(' clients', ' کاربر'))),
                        h('span', { className: 'dm-tag t-' + statusTone(p.status) }, statusLbl(p.status)))) : h('div', { className: 'dm-list-empty' }, L('No panels connected', 'هیچ پنلی متصل نیست'))))
        );
    };
    const renderTrafficHistory = () => {
        const nf = (v, dg = 0) => Number.isFinite(Number(v)) ? Number(v).toLocaleString(rtl ? 'fa-IR' : 'en-US', { maximumFractionDigits: dg }) : '0';
        const allRows=Array.isArray(trafficData?.details)?trafficData.details:[];
        const admins=data.admins||[]; const selectedAdmin=trafficAdmin==='all'?null:Number(trafficAdmin);
        const rows=allRows.filter(r=>(!selectedAdmin||Number(r.admin_id)===selectedAdmin)&&(!trafficSearch||[r.email,r.admin,r.reason,r.panel_name].some(v=>String(v??'').toLowerCase().includes(trafficSearch.toLowerCase())))&&(trafficType==='all'||trafficType==='usage'));
        const gb=v=>v==null?'—':Number(v).toFixed(3)+' GB'; const fmtBytes=v=>{v=Number(v)||0;const a=Math.abs(v);return a<1024?`${v.toFixed(0)} B`:a<1048576?`${(v/1024).toFixed(1)} KB`:a<1073741824?`${(v/1048576).toFixed(2)} MB`:`${(v/1073741824).toFixed(3)} GB`;};
        const periodBytes = Number(trafficData?.total?.bytes || 0);
        const periodUpload = Number(trafficData?.total?.upload_bytes || 0);
        const periodDownload = Number(trafficData?.total?.download_bytes || 0);
        const periodEvents = Number(trafficData?.total?.events || 0);
        const pageSize=25, pageCount=Math.max(1,Math.ceil(rows.length/pageSize)), shown=rows.slice((trafficPage-1)*pageSize,trafficPage*pageSize);
        const adminName=(id)=>admins.find(a=>Number(a.id)===Number(id))?.username||'—';
        const exportCsv=()=>{const cols=['timestamp','source','panel','admin','client','delta_bytes','upload_bytes','download_bytes','reason'];const esc=v=>'"'+String(v??'').replaceAll('"','""')+'"';const csv=[cols.join(','),...rows.map(r=>[r.ts?new Date(Number(r.ts)*1000).toISOString():'',r.source||'',r.panel_name||'',r.admin||adminName(r.admin_id),r.email,r.delta_bytes,r.up_bytes,r.down_bytes,r.reason].map(esc).join(','))].join('\r\n');const blob=new Blob(['\uFEFF'+csv],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='ampanel-traffic-history.csv';document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);};
        const refresh=()=>{setTrafficLoading(true);const end=new Date(),start=new Date(end);start.setDate(start.getDate()-(trafficRange==='24h'?1:trafficRange==='7d'?6:trafficRange==='365d'?364:trafficRange==='90d'?89:29));const iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');const base=trafficRange==='24h'?'/api/reports?hours=24':'/api/reports?from='+(trafficRange==='custom'&&trafficFrom?trafficFrom:iso(start))+'&to='+(trafficRange==='custom'&&trafficTo?trafficTo:iso(end));api(base+(owner&&selectedAdmin?'&admin_id='+selectedAdmin:'')).then(setTrafficData).catch(e=>setTrafficData({error:e.message||'Traffic history unavailable'})).finally(()=>setTrafficLoading(false));};
        const auditRows=Array.isArray(data.audit)?data.audit:[];
        return React.createElement('div',{className:'page traffic-history-page'},
            React.createElement('div',{className:'page-head'},React.createElement('div',null,React.createElement('h2',null,rtl?'تاریخچه ترافیک':'Traffic History'),React.createElement('p',{className:'muted'},rtl?'مصرف این صفحه از اختلاف شمارنده‌های واقعی 3x-ui محاسبه می‌شود؛ داده کل پنل ممکن است کلاینت‌های حذف‌شده را هم شامل شود.':'Usage is calculated from real 3x-ui counter deltas; panel totals can include deleted clients.')),owner?React.createElement('select',{className:'selectbtn',value:trafficAdmin,onChange:e=>{setTrafficAdmin(e.target.value);setTrafficPage(1);}},React.createElement('option',{value:'all'},rtl?'همه ادمین‌ها':'All admins'),admins.map(a=>React.createElement('option',{key:a.id,value:String(a.id)},a.username))):React.createElement('span',{className:'selectbtn',style:{pointerEvents:'none'}},rtl?'تاریخچه ادمین من':'My admin traffic history')),
            React.createElement('div',{className:'traffic-tabs'},React.createElement('button',{className:trafficTab==='traffic'?'active':'',onClick:()=>setTrafficTab('traffic')},rtl?'ترافیک':'Traffic'),React.createElement('button',{className:trafficTab==='actions'?'active':'',onClick:()=>setTrafficTab('actions')},rtl?'گزارش عملیات':'Action Log')),
            trafficTab==='traffic'?React.createElement(React.Fragment,null,
                React.createElement('div',{className:'grid traffic-kpis'},React.createElement('div',{className:'traffic-kpi'},React.createElement('span',null,rtl?'مصرف واقعی در بازه انتخابی':'Measured traffic in selected range'),React.createElement('b',null,fmtBytes(periodBytes)),React.createElement('small',{className:'small-muted'},rtl?`${nf(periodEvents,0)} نمونه ثبت‌شده`:`${nf(periodEvents,0)} measured samples`)),React.createElement('div',{className:'traffic-kpi'},React.createElement('span',null,rtl?'آپلود واقعی':'Measured upload'),React.createElement('b',null,fmtBytes(periodUpload)),React.createElement('small',{className:'small-muted'},rtl?'ارسال ثبت‌شده در همین بازه':'Uploaded bytes in this range')),React.createElement('div',{className:'traffic-kpi'},React.createElement('span',null,rtl?'دانلود واقعی':'Measured download'),React.createElement('b',null,fmtBytes(periodDownload)),React.createElement('small',{className:'small-muted'},rtl?'دریافت ثبت‌شده در همین بازه':'Downloaded bytes in this range'))),
                React.createElement('div',{className:'traffic-tools'},React.createElement('input',{placeholder:rtl?'جستجو در توضیحات یا کلاینت':'Search Description or Client',value:trafficSearch,onChange:e=>{setTrafficSearch(e.target.value);setTrafficPage(1);}}),React.createElement('select',{value:trafficType,onChange:e=>setTrafficType(e.target.value)},React.createElement('option',{value:'all'},rtl?'همه نوع‌ها':'All Types'),React.createElement('option',{value:'usage'},rtl?'مصرف':'Usage'),),React.createElement('select',{value:trafficRange,onChange:e=>setTrafficRange(e.target.value)},React.createElement('option',{value:'24h'},rtl?'روزانه / ۲۴ ساعت':'Daily / 24 hours'),React.createElement('option',{value:'7d'},rtl?'هفتگی / ۷ روز':'Weekly / 7 days'),React.createElement('option',{value:'30d'},rtl?'ماهانه / ۳۰ روز':'Monthly / 30 days'),React.createElement('option',{value:'90d'},rtl?'۹۰ روز':'Quarterly / 90 days'),React.createElement('option',{value:'365d'},rtl?'سالانه / ۳۶۵ روز':'Yearly / 365 days'),React.createElement('option',{value:'custom'},rtl?'بازه دلخواه':'Custom range')),trafficRange==='custom'?React.createElement(React.Fragment,null,React.createElement('input',{type:'date',value:trafficFrom,onChange:e=>setTrafficFrom(e.target.value),'aria-label':'From date'}),React.createElement('input',{type:'date',value:trafficTo,onChange:e=>setTrafficTo(e.target.value),'aria-label':'To date'})):null,React.createElement('button',{className:'btn secondary',onClick:refresh,disabled:trafficLoading||(trafficRange==='custom'&&(!trafficFrom||!trafficTo))},rtl?'بروزرسانی':'Refresh'),React.createElement('button',{className:'btn secondary',onClick:exportCsv,disabled:!rows.length},rtl?'خروجی CSV':'Export CSV')),
                !trafficData?.breakdown_complete ? React.createElement('div',{className:'card traffic-source-note'},rtl?'از زمان شروع ثبت شمارنده‌های واقعی 3x-ui، مجموع ترافیک دقیقاً از خود پنل خوانده می‌شود. تفکیک کلاینت و ادمین برای این بخش از داده‌های پنل قابل استخراج نیست و فقط سوابق قدیمی دفتر مصرف جداگانه نمایش داده می‌شوند.':'Since real 3x-ui counter tracking began, the total is read from panel counters. Those counters cannot be attributed to individual clients or admins; the breakdown below is limited to the older usage ledger.') : null,
                React.createElement('div',{className:'grid',style:{gridTemplateColumns:'repeat(auto-fit,minmax(260px,1fr))',gap:12,marginBottom:14}},React.createElement('section',{className:'card'},React.createElement('h3',null,rtl?'مصرف به تفکیک کلاینت':'Usage by client'),(trafficData?.by_client||[]).slice(0,8).map((r,i)=>React.createElement('div',{className:'activity-row',key:r.email+'-'+r.panel_id},React.createElement('span',{className:'small-muted',style:{maxWidth:'65%',overflowWrap:'anywhere'}},r.email),React.createElement('strong',{style:{marginInlineStart:'auto'}},fmtBytes(r.bytes)))),!(trafficData?.by_client||[]).length?React.createElement('p',{className:'small-muted'},rtl?'برای این بازه تفکیک کلاینتی موجود نیست.':'No client-level breakdown is available for this range.'):null),React.createElement('section',{className:'card'},React.createElement('h3',null,rtl?'مصرف به تفکیک ادمین':'Usage by admin'),(trafficData?.by_admin||[]).slice(0,8).map(r=>React.createElement('div',{className:'activity-row',key:r.admin_id},React.createElement('span',{className:'small-muted'},r.admin),React.createElement('strong',{style:{marginInlineStart:'auto'}},fmtBytes(r.bytes)))),!(trafficData?.by_admin||[]).length?React.createElement('p',{className:'small-muted'},rtl?'برای این بازه تفکیک ادمینی موجود نیست.':'No admin-level breakdown is available for this range.'):null)),
                trafficData?.error?React.createElement('div',{className:'card',style:{color:'var(--danger)'}},trafficData.error):null,
                React.createElement('div',{className:'card'},
                    React.createElement('div',{className:'table-wrap'},
                        React.createElement('table',{className:'traffic-table'},
                            React.createElement('thead',null,React.createElement('tr',null,...['TYPE','AMOUNT','BALANCE','ADMIN','DESCRIPTION','CLIENT','DATE'].map(h=>React.createElement('th',{key:h},rtl?({'TYPE':'نوع','AMOUNT':'مقدار','BALANCE':'مانده','ADMIN':'ادمین','DESCRIPTION':'توضیحات','CLIENT':'کلاینت','DATE':'تاریخ'}[h]||h):h)))),
                            React.createElement('tbody',null,
                                ...shown.map((r,i)=>React.createElement('tr',{key:r.ts+'-'+i},
                                    React.createElement('td',null,React.createElement('span',{className:'traffic-type usage'},r.source==='panel_ledger'?(rtl?'↓ کل پنل':'↓ Panel total'):(rtl?'↓ مصرف':'↓ Usage'))),
                                    React.createElement('td',null,React.createElement('strong',{style:{color:'var(--success)'}},'− '+fmtBytes(Number(r.delta_bytes||0))),React.createElement('small',{className:'small-muted',style:{display:'block'}},(Number(r.up_bytes||0)+Number(r.down_bytes||0))>0?`↑ ${fmtBytes(Number(r.up_bytes))} · ↓ ${fmtBytes(Number(r.down_bytes))}`:(rtl?'تفکیک ارسال/دریافت در رکورد قدیمی موجود نیست':'Directional split unavailable for legacy record'))),
                                    React.createElement('td',null,'—'),React.createElement('td',null,r.source==='panel_ledger'?(r.panel_name||'—'):(r.admin||adminName(r.admin_id))),
                                    React.createElement('td',null,r.source==='panel_ledger'?(rtl?'شمارنده واقعی 3x-ui · '+(r.panel_name||'پنل'):'Real 3x-ui inbound counters · '+(r.panel_name||'panel')):(r.reason||(rtl?'مصرف اندازه‌گیری‌شده ترافیک':'Measured traffic usage'))),React.createElement('td',null,r.source==='panel_ledger'?(rtl?'کلاینت‌های پنل؛ شامل حذف‌شده‌ها':'All panel clients, including deleted clients'):(r.email||'—')),React.createElement('td',null,fmtTs(r.ts)))),
                                !shown.length?React.createElement('tr',null,React.createElement('td',{colSpan:7,className:'small-muted'},rtl?'رکوردی برای این فیلتر وجود ندارد.':'No records match the current filters.')):null))),
                    React.createElement('div',{className:'traffic-pagination'},React.createElement('small',{className:'small-muted'},(rtl?`${rows.length} رکورد · صفحه ${trafficPage} از ${pageCount}`:`${rows.length} records · Page ${trafficPage} / ${pageCount}`)),React.createElement('div',null,
                        React.createElement('button',{className:'btn secondary',disabled:trafficPage<=1,onClick:()=>setTrafficPage(v=>Math.max(1,v-1))},rtl?'قبلی':'Previous'),
                        React.createElement('button',{className:'btn secondary',style:{marginInlineStart:6},disabled:trafficPage>=pageCount,onClick:()=>setTrafficPage(v=>Math.min(pageCount,v+1))},rtl?'بعدی':'Next')))),
                React.createElement('p',{className:'small-muted'},rtl?(trafficData?.note||'فقط اختلاف شمارنده‌های واقعی ثبت‌شده نمایش داده می‌شود؛ قبل از اولین نمونه‌برداری تاریخچه‌ای وجود ندارد.'):'Only recorded real counter deltas are shown; no historical counter data exists before the first sample.')):
                React.createElement('div',{className:'card'},React.createElement('h3',null,rtl?'گزارش عملیات':'Action Log'),auditRows.length?React.createElement('div',{className:'activity'},auditRows.map((a,i)=>React.createElement('div',{className:'activity-row',key:a.id||i},React.createElement('div',null,React.createElement('strong',null,a.action||'Activity'),React.createElement('small',null,[a.actor,a.target,a.ts?new Date(a.ts*1000).toLocaleString():'',a.outcome===0?(rtl?'ناموفق':'Failed'):(a.outcome===1?(rtl?'موفق':'Success'): '')].filter(Boolean).join(' · ')),a.detail?React.createElement('pre',{className:'small-muted',style:{whiteSpace:'pre-wrap',overflowWrap:'anywhere',fontSize:11,maxHeight:150,overflow:'auto',marginTop:6}},a.detail):null)))):React.createElement('p',{className:'small-muted'},rtl?'گزارش فعالیتی برای نمایش موجود نیست.':'No action log entries are available.')));
    };
    const mobileClientList = () => {
        const allSel = filtered.length > 0 && filtered.every(c => sel.includes(ckey(c)));
        const expText = c => { const exp = Number(c.expiry || 0); if (exp < 0) { const dd = Math.round(Math.abs(exp) / 86400000); return [rtl ? dd + ' روز پس از اولین استفاده' : dd + 'd after first use', '']; } if (!exp) return [rtl ? 'بدون انقضا' : 'Never expires', '']; const ms = exp - Date.now(); const d = Math.ceil(Math.abs(ms) / 86400000); if (ms < 0) return [rtl ? d + ' روز از انقضا گذشته' : 'Expired ' + d + 'd ago', 'bad']; if (d <= 3) return [rtl ? d + ' روز تا انقضا' : d + 'd left', 'warn']; return [rtl ? d + ' روز تا انقضا' : d + 'd left', '']; };
        return React.createElement('div', { className: 'mc-list' },
            React.createElement('label', { className: 'mc-selectall' },
                React.createElement('input', { type: 'checkbox', className: 'cb', checked: allSel, onChange: e => setSel(v => e.target.checked ? [...new Set([...v, ...filtered.map(ckey)])] : v.filter(k => !filtered.some(c => ckey(c) === k))) }),
                React.createElement('span', null, rtl ? 'انتخاب همه' : 'Select all'),
                React.createElement('small', null, filtered.length)),
            filtered.map((c, i) => {
                const k = ckey(c); const quota = clientQuota(c); const unlimited = quota === 0;
                const pct = unlimited ? 0 : Math.min(100, Number(c.used || 0) / quota * 100);
                const pending = c.data_state === 'pending' || c.data_state === 'error';
                const exp = Number(c.expiry || 0); const expired = exp > 0 && exp < Date.now();
                const dot = c.offline ? 'bad' : !c.enable ? 'off' : expired ? 'warn' : isOnline(c) ? 'on' : 'idle';
                const et = expText(c); const open = mcMenu === k;
                const act = fn => e => { e.stopPropagation(); setMcMenu(null); fn(); };
                return React.createElement('div', { key: k, className: 'mc-item' + (sel.includes(k) ? ' selected' : '') + (open ? ' menu-open' : ''), style: { animationDelay: Math.min(i, 14) * 28 + 'ms' }, onClick: e => { if (e.target.closest('input,button,label,a,.mc-menu')) return; openModal('editClient', c); } },
                    React.createElement('div', { className: 'mc-top' },
                        React.createElement('input', { type: 'checkbox', className: 'cb', checked: sel.includes(k), onChange: e => setSel(v => e.target.checked ? [...new Set([...v, k])] : v.filter(x => x !== k)) }),
                        React.createElement('i', { className: 'mc-dot ' + dot }),
                        React.createElement('div', { className: 'mc-name' },
                            React.createElement('strong', { title: c.email }, c.email),
                            React.createElement('small', null, panelCount(c))),
                        can('view_configs') && React.createElement('button', { type: 'button', className: 'mc-icon-btn', title: rtl ? 'کانفیگ‌ها' : 'Configs', onClick: () => openConfigs(c) }, React.createElement(Ico, { n: 'info', size: 16 })),
                        can('view_configs') && React.createElement('button', { type: 'button', className: 'mc-icon-btn', title: rtl ? 'مصرف تفکیکی' : 'Usage breakdown', onClick: () => openUsage(c) }, React.createElement(Ico, { n: 'usage', size: 16 })),
                        React.createElement('label', { className: 'sw', title: c.enable ? t('active') : t('disabled') },
                            React.createElement('input', { type: 'checkbox', checked: !!c.enable, onChange: () => toggleClient(c), disabled: !(can('toggle_clients') && can('edit_clients')) }),
                            React.createElement('i', null)),
                        React.createElement('div', { className: 'mc-kebab-wrap' },
                            React.createElement('button', { type: 'button', className: 'mc-icon-btn', 'aria-haspopup': 'menu', 'aria-expanded': open, onClick: e => { e.stopPropagation(); setMcMenu(v => v === k ? null : k); } }, React.createElement(Ico, { n: 'more', size: 16 })),
                            open && React.createElement('div', { className: 'mc-menu', role: 'menu' },
                                can('view_sub_links') && React.createElement('button', { type: 'button', role: 'menuitem', onClick: act(() => subLink(c)) }, React.createElement(Ico, { n: 'qr', size: 16 }), rtl ? 'QR و لینک اشتراک' : 'QR code / sub link'),
                                (owner || can('reset_sub_link')) && React.createElement('button', { type: 'button', role: 'menuitem', onClick: act(() => { confirmResetTraffic(c); }) }, React.createElement(Ico, { n: 'reset', size: 16 }), rtl ? 'ریست ترافیک' : 'Reset traffic'),
                                can('edit_clients') && React.createElement('button', { type: 'button', role: 'menuitem', onClick: act(() => openModal('editClient', c)) }, React.createElement(Ico, { n: 'edit', size: 16 }), t('edit')),
                                can('delete_clients') && React.createElement('button', { type: 'button', role: 'menuitem', className: 'danger', onClick: act(() => remove('client', c)) }, React.createElement(Ico, { n: 'trash', size: 16 }), t('delete'))))),
                    React.createElement('div', { className: 'mc-use' },
                        React.createElement('span', { className: 'mc-use-txt', dir: 'ltr' }, pending ? '—' : Number(c.used || 0).toFixed(2) + (unlimited ? ' GB' : ' / ' + quota.toFixed(2) + ' GB')),
                        React.createElement('div', { className: 'progress ' + (unlimited ? 'unlimited' : pct >= 90 ? 'critical' : pct >= 70 ? 'warning' : 'healthy') }, React.createElement('span', { style: { width: (unlimited ? 100 : pct) + '%' } })),
                        React.createElement('b', { className: 'mc-use-pct' }, unlimited ? '\u221E' : pct.toFixed(0) + '%')),
                    React.createElement('div', { className: 'mc-meta' },
                        React.createElement('span', { className: 'mc-chip ' + et[1] }, et[0]),
                        Number(c.coef ?? 1) !== 1 && React.createElement('span', { className: 'mc-chip' }, '\u00D7' + Number(c.coef).toFixed(2)),
                        c.admin && React.createElement('span', { className: 'mc-chip' }, c.admin),
                        isOnline(c) && React.createElement('span', { className: 'mc-chip ok' }, rtl ? 'آنلاین' : 'Online')),
                    panelChips(c, 99));
            }));
    };


    const panelsOf = c => Array.isArray(c.panels) ? c.panels : [];
    const panelCount = c => panelsOf(c).length + ' ' + (rtl ? 'پنل' : panelsOf(c).length === 1 ? 'panel' : 'panels');
    const panelChips = (c, max = 3) => {
        const h = React.createElement, L = (en, fa) => rtl ? fa : en, on = onlineOn(c);
        const TXT = { ok: L('Connected', 'وصل'), online: L('Online on this panel now', 'همین الان روی این پنل آنلاین است'), pending: L('Being created on this panel', 'در حال ساخت روی این پنل'), error: L('Last sync to this panel failed', 'آخرین ارسال به این پنل ناموفق بود'), missing: L('Registered, but the user is not on the panel', 'ثبت شده، ولی کاربر روی پنل وجود ندارد'), unreachable: L('Panel unreachable', 'پنل در دسترس نیست') };
        const rank = p => on.has(Number(p.id)) ? 0 : (p.state === 'error' || p.state === 'missing') ? 1 : 2;
        const list = panelsOf(c).slice().sort((a, b) => rank(a) - rank(b));
        if (!list.length) return h('span', { className: 'cl-dash' }, '\u2014');
        const stateOf = p => on.has(Number(p.id)) ? 'online' : (p.state || 'ok');
        const tip = p => p.name + ': ' + TXT[stateOf(p)];
        return h('div', { className: 'cl-panels' },
            list.slice(0, max).map(p => h('span', { key: p.id, className: 'cl-pn is-' + stateOf(p), title: tip(p), 'aria-label': tip(p) }, h('i', null), h('bdi', null, p.name))),
            list.length > max && h('span', { className: 'cl-pn is-more', title: list.slice(max).map(tip).join('\n') }, '+' + (list.length - max)));
    };
    // One-click panel filter with the number of users and how many are online on each panel.
    const panelStrip = () => {
        const h = React.createElement, L = (en, fa) => rtl ? fa : en, map = new Map();
        data.clients.forEach(c => { const on = onlineOn(c); panelsOf(c).forEach(p => { const v = map.get(p.name) || { n: 0, on: 0 }; v.n++; if (on.has(Number(p.id))) v.on++; map.set(p.name, v); }); });
        if (map.size < 2) return null;
        const chip = (key, label, n, on) => h('button', { key, type: 'button', className: 'cl-strip-btn' + (cfPanel === key ? ' on' : ''), 'aria-pressed': cfPanel === key, onClick: () => setCfPanel(cfPanel === key ? 'all' : key) },
            h('bdi', null, label), h('b', null, n), on > 0 && h('em', null, on + ' ' + L('online', 'آنلاین')));
        return h('div', { className: 'cl-strip', role: 'group', 'aria-label': L('Filter by panel', 'فیلتر بر اساس پنل') },
            chip('all', L('All panels', 'همه پنل‌ها'), data.clients.length, 0),
            [...map].sort((a, b) => a[0].localeCompare(b[0])).map(([name, v]) => chip(name, name, v.n, v.on)));
    };

    const clientsDesktopTable = () => {
        const h = React.createElement, L = (en, fa) => rtl ? fa : en, DAY = 86400000;
        const lowGb = Math.max(0, Number((data.notificationSettings || {}).traffic_gb ?? 2));
        const canToggle = can('toggle_clients') && can('edit_clients');
        const stOf = c => { if (clientEnded(c)) return 'ended'; if (!c.enable) return 'disabled'; if (clientSoon(c)) return 'depleting'; if (cfIsOnline(c)) return 'online'; return 'offline'; };
        const CH = { online: L('Online', 'آنلاین'), offline: L('Offline', 'آفلاین'), depleting: L('Depleting', 'در حال اتمام'), ended: L('Ended', 'پایان‌یافته'), disabled: L('Disabled', 'غیرفعال') };
        const dayStart = t => { const d = new Date(t); d.setHours(0, 0, 0, 0); return d.getTime(); };
        const durOf = c => {
            const exp = Number(c.expiry || 0);
            if (exp < 0) { const dd = Math.round(Math.abs(exp) / DAY); return ['info', L(dd + 'd after first use', dd + ' روز پس از اولین استفاده')]; }
            if (!exp) return ['unl', '\u221E'];
            const now = Date.now();
            if (exp < now) { const n = Math.max(1, Math.round((dayStart(now) - dayStart(exp)) / DAY)); return ['bad', L(n + ' day' + (n === 1 ? '' : 's') + ' ago', n + ' روز پیش')]; }
            const n = Math.round((dayStart(exp) - dayStart(now)) / DAY);
            if (n <= 0) return ['warn', L('today', 'امروز')];
            if (n === 1) return ['warn', L('tomorrow', 'فردا')];
            return ['ok', L('in ' + n + ' days', n + ' روز دیگر')];
        };
        const subIdOf = c => { const p = String(c.sub || '').split('?')[0].split('#')[0].split('/').filter(Boolean); return p.length ? p[p.length - 1] : ''; };
        const groupOf = c => { const g = String(c.admin || '').trim(); return (!g || g === 'مالک' || g === 'پنل اصلی') ? '' : g; };
        const allSel = filtered.length > 0 && filtered.every(c => sel.includes(ckey(c)));
        const rows = filtered.map(c => {
            const k = ckey(c), st = stOf(c);
            const quota = clientQuota(c), used = clientUsed(c), unl = quota === 0;
            const pend = c.data_state === 'pending' || c.data_state === 'error';
            const pct = unl ? 100 : Math.min(100, used / quota * 100), remain = Math.max(0, quota - used);
            const tone = unl ? 'unl' : st === 'ended' ? 'ended' : (remain > 0 && remain <= lowGb) ? 'warn' : 'ok';
            const names = Array.isArray(c.inbound_names) ? c.inbound_names : [];
            const cnt = Number(c.inbound_count ?? names.length ?? 0);
            const dur = durOf(c), sid = subIdOf(c), grp = groupOf(c);
            return h('tr', { key: k, className: 'cl-row st-' + st + (sel.includes(k) ? ' row-selected' : ''), onClick: e => { if (e.target.closest('input,button,label,a,select,textarea,.cl-actions,.cl-cb,.cl-tg')) return; if (window.getSelection && String(window.getSelection()).length) return; openModal('editClient', c); } },
                h('td', { className: 'cl-cb' }, h('input', { type: 'checkbox', className: 'cb', checked: sel.includes(k), onChange: e => setSel(v => e.target.checked ? [...new Set([...v, k])] : v.filter(x => x !== k)) })),
                h('td', null, h('div', { className: 'cl-who' },
                    h('span', { className: 'cl-av' + (isOnline(c) ? ' on' : ''), 'aria-hidden': true }, String(c.email || '?').slice(0, 1).toUpperCase()),
                    h('div', { className: 'cl-client', title: c.email },
                        h('b', null, h('bdi', null, c.email), showClientCoef && Number(c.coef ?? 1) !== 1 && h('span', { className: 'cl-coef' }, '\u00D7' + Number(c.coef).toFixed(2))),
                        sid && h('small', null, sid)))),
                h('td', null, h('span', { className: 'cl-chip ' + st }, st === 'online' && h('i', { className: 'cl-dot' }), CH[st])),
                h('td', null, panelChips(c)),
                h('td', null, h('div', { className: 'cl-tr', dir: 'ltr' },
                    h('span', { className: 'cl-tr-used' }, pend ? '\u2014' : used.toFixed(2) + ' GB', c.data_state === 'stale' && h('small', { className: 'cu-stale', title: L('Panel unreachable; usage is from the last sync', 'پنل در دسترس نیست؛ مصرف از آخرین همگام‌سازی است') }, h(Ico, { n: 'alertTriangle', size: 12 }))),
                    h('div', { className: 'cl-bar ' + tone }, h('i', { style: { width: (pend ? 0 : pct) + '%' } })),
                    h('span', { className: 'cl-tr-tot' }, unl ? '\u221E' : quota.toFixed(2) + ' GB'))),
                h('td', null, pend ? h('span', { className: 'cl-pill neutral' }, '\u2014') : unl ? h('span', { className: 'cl-pill unl' }, '\u221E') : remain <= 0 ? h('span', { className: 'cl-pill bad' }, '0') : h('span', { className: 'cl-pill ok', dir: 'ltr' }, remain.toFixed(2) + ' GB')),
                h('td', null, h('span', { className: 'cl-pill ' + dur[0] }, dur[1])),
                h('td', null, grp ? h('span', { className: 'cl-grp' }, grp) : h('span', { className: 'cl-dash' }, '\u2014')),
                h('td', null, h('label', { className: 'cl-tg', title: c.enable ? t('active') : t('disabled') }, h('input', { type: 'checkbox', checked: !!c.enable, onChange: () => toggleClient(c), disabled: !canToggle }), h('i', null))),
                h('td', null, h('div', { className: 'cl-actions' },
                    can('view_sub_links') && h('button', { type: 'button', className: 'cl-ib', title: t('subLink'), onClick: () => subLink(c) }, h(Ico, { n: 'qr', size: 16 })),
                    can('view_configs') && h('button', { type: 'button', className: 'cl-ib', title: L('Configs', 'کانفیگ‌ها'), onClick: () => openConfigs(c) }, h(Ico, { n: 'info', size: 16 })),
                    can('view_configs') && h('button', { type: 'button', className: 'cl-ib', title: L('Usage breakdown', 'مصرف تفکیکی'), onClick: () => openUsage(c) }, h(Ico, { n: 'usage', size: 16 })),
                    (owner || can('reset_sub_link')) && h('button', { type: 'button', className: 'cl-ib', title: L('Reset traffic', 'ریست ترافیک'), onClick: () => { confirmResetTraffic(c); } }, h(Ico, { n: 'reset', size: 16 })),
                    can('edit_clients') && h('button', { type: 'button', className: 'cl-ib', title: t('edit'), onClick: () => openModal('editClient', c) }, h(Ico, { n: 'edit', size: 16 })),
                    can('delete_clients') && h('button', { type: 'button', className: 'cl-ib danger', title: t('delete'), onClick: () => remove('client', c) }, h(Ico, { n: 'trash', size: 16 })))));
        });
        return h('div', { className: 'cl3x-wrap' },
            h('table', { className: 'cl3x' },
                h('thead', null, h('tr', null,
                        React.createElement("th", { style: { width: 34 } },
                            React.createElement("input", { type: "checkbox", className: "cb clients-select-all", "aria-label": rtl ? 'انتخاب همه کلاینت‌های فیلترشده' : "Select all filtered clients", checked: filtered.length > 0 && filtered.every(c => sel.includes(ckey(c))), ref: el => { if(el) el.indeterminate=filtered.some(c=>sel.includes(ckey(c)))&&!filtered.every(c=>sel.includes(ckey(c))); }, onChange: e => setSel(v => e.target.checked ? [...new Set([...v,...filtered.map(ckey)])] : v.filter(k=>!filtered.some(c=>ckey(c)===k))) })),
                    h('th', null, L('Client', 'کلاینت')),
                    h('th', null, L('Status', 'وضعیت')),
                    h('th', null, L('Connected panels', 'پنل‌های متصل')),
                    h('th', null, L('Traffic', 'ترافیک')),
                    h('th', null, L('Remaining', 'باقی‌مانده')),
                    h('th', null, L('Duration', 'مدت')),
                    h('th', null, L('Group', 'گروه')),
                    h('th', null, L('Enabled', 'فعال')),
                    h('th', null, L('Actions', 'عملیات')))),
                h('tbody', null, rows)));
    };

    const cfSearchRef = useRef(null);
    useEffect(() => { if (page !== 'clients') return; const onKey = e => { if (e.key === '/' && !e.ctrlKey && !e.metaKey && !/^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || '')) { e.preventDefault(); cfSearchRef.current && cfSearchRef.current.focus(); } }; window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey); }, [page]);
    const cfIsOnline = isOnline;
    const cfClearAll = () => { setClientFilter('all'); setCfSort('oldest'); setCfPanel('all'); setCfAdmin('all'); setCfVol('all'); setCfExp('all'); setCfCoef('all'); setQuery(''); };
    const cfToggleDense = () => setCfDense(v => { const n = !v; try { localStorage.setItem('amp-clients-dense', n ? '1' : '0'); } catch (e) {} return n; });
    const cfExportCsv = () => {
        const esc = v => '"' + String(v ?? '').replaceAll('"', '""') + '"';
        const cols = ['email', 'panel', 'admin', 'volume_gb', 'used_gb', ...(showClientCoef ? ['coefficient'] : []), 'expiry', 'status'];
        const rows = filtered.map(c => { const ex = Number(c.expiry || 0); return [c.email, panelNames(c).join(' + '), c.admin, clientQuota(c) || 'unlimited', clientUsed(c).toFixed(3), ...(showClientCoef ? [Number(c.coef ?? 1)] : []), ex > 0 ? new Date(ex).toISOString() : (ex < 0 ? Math.round(Math.abs(ex) / 864e5) + 'd after first use' : 'never'), clientState(c)].map(esc).join(','); });
        const blob = new Blob(['' + [cols.join(','), ...rows].join('\r\n')], { type: 'text/csv;charset=utf-8' });
        const url = URL.createObjectURL(blob), a = document.createElement('a');
        a.href = url; a.download = 'clients-' + new Date().toISOString().slice(0, 10) + '.csv'; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
        notify(rtl ? filtered.length + ' کلاینت خروجی گرفته شد' : filtered.length + ' clients exported', 'success');
    };
    const renderClientFilters = () => {
        const E = React.createElement;
        const counts = { all: data.clients.length, online: 0, offline: 0, enabled: 0, soon: 0, expired: 0, disabled: 0, high: 0, near: 0 };
        data.clients.forEach(c => { if (cfIsOnline(c)) counts.online++; else if (onlineKnown(c)) counts.offline++; if (clientSoon(c)) counts.soon++; if (clientEnded(c)) counts.expired++; if (c.enable === false) counts.disabled++; if (c.enable === true) counts.enabled++; const q = clientQuota(c); if (q > 0) { const r = clientUsed(c) / q; if (r >= NEAR_TRAFFIC_THRESHOLD) counts.near++; else if (r >= HIGH_TRAFFIC_THRESHOLD) counts.high++; } });
        const chips = [['all', 'layers', rtl ? 'همه' : 'All'], ['online', 'wifi', rtl ? 'آنلاین' : 'Online'], ['offline', 'wifiOff', rtl ? 'آفلاین' : 'Offline'], ['enabled', 'checkCircle', rtl ? 'فعال' : 'Enabled'], ['soon', 'hourglass', rtl ? 'نزدیک انقضا' : 'Expiring soon'], ['expired', 'xCircle', rtl ? 'پایان‌یافته' : 'Ended'], ['disabled', 'power', rtl ? 'غیرفعال' : 'Disabled'], ['high', 'gauge', rtl ? 'مصرف بالا ۸۰٪+' : 'High usage 80%+'], ['near', 'alertTriangle', rtl ? 'نزدیک سقف ۹۰٪+' : 'Near limit 90%+']];
        const activeFilter = ['all', 'online', 'offline', 'enabled', 'soon', 'expired', 'disabled', 'high', 'near'].includes(clientFilter) ? clientFilter : 'all';
        const panels = [...new Set(data.clients.flatMap(panelNames))].sort();
        const adminsL = [...new Set(data.clients.map(c => c.admin).filter(Boolean))].sort();
        const advN = [cfPanel, cfAdmin, cfVol, cfExp, cfCoef].filter(v => v !== 'all').length;
        const totalActive = advN + (activeFilter !== 'all' ? 1 : 0) + (cfSort !== 'oldest' ? 1 : 0) + (query.trim() ? 1 : 0);
        const sel = (icon, label, value, onChange, opts) => E('label', { className: 'cf-select' + (value !== 'all' && value !== 'default' && !(icon === 'sidebar' && value === 'oldest') ? ' is-set' : ''), title: label },
            E(Ico, { n: icon, size: 14 }),
            E('span', { className: 'cf-select-l' }, label),
            E('select', { value, onChange: e => onChange(e.target.value), 'aria-label': label }, opts.map(([v, l]) => E('option', { key: v, value: v }, l))),
            E(Ico, { n: 'chevronDown', size: 13 }));
        return E('section', { className: 'cf-panel', 'aria-label': rtl ? 'جستجو و فیلتر کلاینت‌ها' : 'Search and filter clients' },
            E('div', { className: 'cf-row cf-row-main' },
                E('label', { className: 'searchbox cf-search' },
                    E(Ico, { n: 'search', size: 16 }),
                    E('input', { ref: cfSearchRef, value: query, onChange: e => setQuery(e.target.value), placeholder: rtl ? 'جستجو ایمیل، ادمین، پنل یا اینباند…' : 'Search email, admin, panel or inbound…', 'aria-label': t('search'), onKeyDown: e => { if (e.key === 'Escape') { setQuery(''); e.target.blur(); } } }),
                    query ? E('button', { type: 'button', className: 'cf-clear', title: rtl ? 'پاک کردن' : 'Clear', 'aria-label': rtl ? 'پاک کردن جستجو' : 'Clear search', onClick: () => { setQuery(''); cfSearchRef.current && cfSearchRef.current.focus(); } }, E(Ico, { n: 'x', size: 14 })) : E('kbd', { className: 'cf-kbd' }, '/')),
                sel('sidebar', rtl ? 'مرتب‌سازی' : 'Sort', cfSort, setCfSort, [['oldest', rtl ? 'قدیمی‌ترین' : 'Oldest first'], ['newest', rtl ? 'جدیدترین' : 'Newest first'], ['updated', rtl ? 'اخیراً به‌روزرسانی' : 'Recently updated'], ['recentOnline', rtl ? 'اخیراً آنلاین' : 'Recently online'], ['emailAsc', 'Email A→Z'], ['emailDesc', 'Email Z→A'], ['traffic', rtl ? 'بیشترین مصرف' : 'Most traffic'], ['remaining', rtl ? 'بیشترین حجم باقی‌مانده' : 'Highest remaining'], ['expiry', rtl ? 'نزدیک‌ترین انقضا' : 'Expiring soonest']]),
                E('div', { className: 'cf-tools' },
                    E('button', { type: 'button', className: 'cf-tool' + (cfAdv || advN ? ' is-on' : ''), onClick: () => setCfAdv(v => !v), 'aria-expanded': cfAdv, title: rtl ? 'فیلترهای پیشرفته' : 'Advanced filters' }, E(Ico, { n: 'settings', size: 15 }), E('span', { className: 'cf-tool-l' }, rtl ? 'فیلترها' : 'Filters'), advN > 0 && E('b', { className: 'cf-badge' }, advN)),
                    E('button', { type: 'button', className: 'cf-tool' + (cfDense ? ' is-on' : ''), onClick: cfToggleDense, 'aria-pressed': cfDense, title: rtl ? 'نمایش فشرده' : 'Compact rows' }, E(Ico, { n: 'menu', size: 15 })),
                    E('button', { type: 'button', className: 'cf-tool', onClick: cfExportCsv, disabled: !filtered.length, title: rtl ? 'خروجی CSV از نتایج' : 'Export results as CSV' }, E(Ico, { n: 'backup', size: 15 })),
                    E('button', { type: 'button', className: 'cf-tool', onClick: () => refresh(), title: t('refresh'), 'aria-label': t('refresh') }, E(Ico, { n: 'refresh', size: 15 })))),
            cfAdv && E('div', { className: 'cf-row cf-row-adv' },
                sel('server', rtl ? 'پنل' : 'Panel', cfPanel, setCfPanel, [['all', rtl ? 'همه پنل‌ها' : 'All panels'], ...panels.map(x => [x, x])]),
                sel('user', rtl ? 'ادمین' : 'Admin', cfAdmin, setCfAdmin, [['all', rtl ? 'همه ادمین‌ها' : 'All admins'], ...adminsL.map(x => [x, x])]),
                sel('database', rtl ? 'حجم' : 'Volume', cfVol, setCfVol, [['all', rtl ? 'همه' : 'Any volume'], ['limited', rtl ? 'دارای سقف حجم' : 'Limited'], ['unlimited', rtl ? 'نامحدود' : 'Unlimited']]),
                sel('calendar', rtl ? 'انقضا' : 'Expiry', cfExp, setCfExp, [['all', rtl ? 'همه' : 'Any expiry'], ['7d', rtl ? 'تا ۷ روز آینده' : 'Within 7 days'], ['dated', rtl ? 'دارای تاریخ' : 'Has date'], ['first', rtl ? 'پس از اولین استفاده' : 'After first use'], ['never', rtl ? 'بدون انقضا' : 'Never expires']]),
                showClientCoef && sel('layers', rtl ? 'ضریب' : 'Coefficient', cfCoef, setCfCoef, [['all', rtl ? 'همه' : 'Any'], ['default', rtl ? 'ضریب ۱' : '×1.00 only'], ['custom', rtl ? 'ضریب ویژه' : 'Custom ×']])),
            E('div', { className: 'cf-foot' },
                E('span', { className: 'cf-count' }, E('b', null, filtered.length), rtl ? ' از ' : ' of ', data.clients.length, rtl ? ' کلاینت' : ' clients'),
                totalActive > 0 && E('button', { type: 'button', className: 'cf-reset', onClick: cfClearAll }, E(Ico, { n: 'x', size: 13 }), rtl ? 'پاک کردن همه فیلترها' : 'Clear all filters', E('b', { className: 'cf-badge' }, totalActive))));
    };
    const showClientCoef = owner || !!me?.can_set_client_coef;
    const renderClients = () => React.createElement("div", { className: "page" + (cfDense ? " cf-dense" : "") },
        (() => { const now = Date.now(), total = data.clients.length, onErr = !!(data.onlineMeta?.errors?.length || data.onlineMeta?.error), onN = data.clients.filter(cfIsOnline).length, soonN = data.clients.filter(clientSoon).length, expN = data.clients.filter(clientEnded).length, disN = data.clients.filter(c => c.enable === false).length, pc = n => total ? n / total * 100 : 0;
            const sv = d => React.createElement('svg', { width: 20, height: 20, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true }, React.createElement('path', { d }));
            const ICN = { total: 'M17 20v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2 M10 10a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M21 20v-2a4 4 0 0 0-3-3.9 M16 2.1a4 4 0 0 1 0 7.8', online: 'M5 12.5a10 10 0 0 1 14 0 M8.5 16a5 5 0 0 1 7 0 M12 19.5h.01', soon: 'M12 6v6l4 2 M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z', expired: 'M12 9v4 M12 17h.01 M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z', disabled: 'M18.36 6.64a9 9 0 1 1-12.73 0 M12 2v10' };
            const tile = (k, flt, label, val, foot, pct, extra) => React.createElement("button", { type: "button", key: k, className: "stat-card stat-action stat-k-" + k + (clientFilter === flt ? ' is-sel' : ''), onClick: () => setClientFilter(clientFilter === flt && flt !== 'all' ? 'all' : flt) }, stat(sv(ICN[k]), label, val, foot, pct, extra));
            const stack = onN ? React.createElement("div", { className: "online-stack" }, data.clients.filter(cfIsOnline).slice(0, 4).map((o, i) => React.createElement("span", { key: i, className: "ou-av", title: o.email + (onPanels(o).length ? ' \u00B7 ' + onPanels(o).join('، ') : ''), style: { '--i': i } }, String(o.email || '?').charAt(0).toUpperCase())), onN > 4 && React.createElement("span", { className: "ou-av more" }, '+' + (onN - 4))) : null;
            return React.createElement("div", { className: "grid stats-grid clients-stats" },
                tile('total', 'all', rtl ? 'کل کلاینت‌ها' : 'Total Clients', total, rtl ? 'نمایش همه' : 'Show all', 100),
                tile('online', 'online', rtl ? 'کلاینت‌های آنلاین' : 'Online Clients', onErr && !onN ? '—' : onN, onErr ? (rtl ? 'بعضی پنل‌ها آمار آنلاین ندادند' : 'Some panels did not report') : (rtl ? 'نمایش آنلاین‌ها' : 'Filter online'), onErr && !onN ? null : pc(onN), stack),
                tile('soon', 'soon', rtl ? 'نزدیک انقضا' : 'Expiring Soon', soonN, rtl ? 'طبق آستانه اعلان‌ها' : 'Notification thresholds', pc(soonN)),
                tile('expired', 'expired', rtl ? 'پایان‌یافته' : 'Ended Clients', expN, rtl ? 'نمایش پایان‌یافته‌ها' : 'Filter ended', pc(expN)),
                tile('disabled', 'disabled', rtl ? 'غیرفعال' : 'Disabled Clients', disN, rtl ? 'نمایش غیرفعال‌ها' : 'Filter disabled', pc(disN))); })(),
        React.createElement("div", { className: "toolbar clients-toolbar" },
            React.createElement("div", { className: "clients-heading" },
                React.createElement("div", { className: "clients-title-line" },
                    React.createElement("h3", { style: { margin: 0, fontSize: 19 } }, t('clientsTitle'))),
                React.createElement("div", { className: "small-muted" }, t('clientsDesc'))),
            React.createElement("div", { className: "clients-actions" },
                React.createElement("div", { className: "bulk-menu-wrap" },
                    React.createElement("button", { className: "btn secondary clients-more", onClick: () => setBulkMenuOpen(v => !v), "aria-expanded": bulkMenuOpen, "aria-haspopup": "menu" }, React.createElement(Ico, { n: "more", size: 15 }), rtl ? 'بیشتر' : 'More'),
                    bulkMenuOpen && React.createElement("div", { className: "bulk-menu-pop", role: "menu" },
                        can('create_clients') && React.createElement("button", { className: "bulk-menu-item", role: "menuitem", onClick: () => { setBulkMenuOpen(false); setBulkResults([]); openModal('bulkAdd'); } }, React.createElement(Ico, { n: "plus", size: 14 }), rtl ? 'ساخت گروهی (Add Bulk)' : 'Add Bulk'),
                        React.createElement("button", { className: "bulk-menu-item", role: "menuitem", disabled: !filtered.length, onClick: () => { setBulkMenuOpen(false); cfExportCsv(); } }, React.createElement(Ico, { n: "backup", size: 14 }), rtl ? 'خروجی CSV نتایج' : 'Export results (CSV)'),
                        React.createElement("button", { className: "bulk-menu-item", role: "menuitem", disabled: !filtered.length, onClick: () => { setBulkMenuOpen(false); setSel(v => [...new Set([...v, ...filtered.map(ckey)])]); } }, React.createElement(Ico, { n: "checkCircle", size: 14 }), rtl ? 'انتخاب همه نتایج' : 'Select all results'),
                        React.createElement("button", { className: "bulk-menu-item", role: "menuitem", disabled: !sel.length, onClick: () => { setBulkMenuOpen(false); setSel([]); } }, React.createElement(Ico, { n: "x", size: 14 }), rtl ? 'لغو انتخاب‌ها' : 'Clear selection'),
                        React.createElement("button", { className: "bulk-menu-item", role: "menuitem", onClick: () => { setBulkMenuOpen(false); cfClearAll(); } }, React.createElement(Ico, { n: "reset", size: 14 }), rtl ? 'ریست فیلترها' : 'Reset filters'))),
                can('create_clients') && React.createElement("button", { className: "btn primary", onClick: () => openModal('client') },
                    React.createElement(Ico, { n: "plus", size: 15 }),
                    " ",
                    t('newClient')))),
        cs.error && React.createElement("div", { className: "card", style: { borderColor: 'color-mix(in srgb,var(--danger) 45%,var(--line))', marginBottom: 12 } },
            React.createElement("div", { className: "card-head" },
                React.createElement("div", null,
                    React.createElement("h3", null, "⚠ ", rtl ? 'دریافت لیست کلاینت‌ها ناموفق بود' : 'Could not load the client list'),
                    React.createElement("p", { className: "small-muted" }, cs.error, data.clients.length ? (rtl ? ' — لیست قبلی نمایش داده می‌شود.' : ' — showing the previous list.') : '')),
                React.createElement("button", { className: "btn secondary", disabled: cs.retrying, onClick: () => retryClients() }, "↻ ", rtl ? 'تلاش مجدد' : 'Retry'))),
        renderClientFilters(),
        panelStrip(),
        sel.length > 0 && React.createElement("div", { className: "bulkbar" },
            React.createElement("strong", null,
                sel.length,
                " ",
                rtl ? 'انتخاب‌شده' : 'selected'),
            (can('toggle_clients') && can('edit_clients')) && React.createElement("button", { className: "btn secondary", disabled: busy, onClick: () => bulk('enable') }, rtl ? 'فعال‌سازی' : 'Enable'),
            (can('toggle_clients') && can('edit_clients')) && React.createElement("button", { className: "btn secondary", disabled: busy, onClick: () => bulk('disable') }, rtl ? 'غیرفعال‌سازی' : 'Disable'),
            (can('edit_expiry') && can('edit_clients')) && React.createElement("button", { className: "btn secondary", disabled: busy, onClick: () => bulk('renew') }, rtl ? 'تمدید گروهی' : 'Bulk renew'),
            owner && React.createElement("button", { className: "btn secondary", disabled: busy, onClick: async () => {
                    if (!(await amConfirm(rtl ? 'همه کاربرهای همه پنل‌ها یکی شوند و همه اینباندها و گروه‌ها را بگیرند؟ کاربرهای هم‌نام یک نفر حساب می‌شوند و حجم بین پنل‌ها مشترک می‌شود.' : 'Merge all users across all panels and give them every inbound/group? Same names are treated as one user and quota is shared.', { title: ['Merge panels', 'یکی‌سازی پنل‌ها'], okText: ['Start', 'شروع'] }))) return;
                    try {
                        let r = await api('/api/clients/merge-all', { method: 'POST', body: '{}' });
                        notify(rtl ? 'یکی‌سازی شروع شد' : 'Merge started', 'ok');
                        while (r.running) { await new Promise(done => setTimeout(done, 5000)); r = await api('/api/clients/merge-all'); }
                        await load(true);
                        window.alert((rtl ? 'موفق: ' : 'OK: ') + r.ok + ' / ' + r.total + '\n\n' + [...r.skipped, ...r.errors].slice(0, 15).join('\n\n'));
                    } catch (e) { notify(e.message, 'error'); }
                } }, rtl ? 'یکی‌سازی همه پنل‌ها' : 'Merge all panels'),
            can('bulk_change_inbounds') && React.createElement("button", { className: "btn secondary", disabled: busy, onClick: () => openBulkInbounds() }, rtl ? 'ویرایش اینباندها' : 'Edit inbounds'),
            (can('edit_advanced') && can('edit_clients')) && React.createElement("button", { className: "btn secondary", disabled: busy, onClick: async () => {
                const items = data.clients.filter(c => sel.includes(ckey(c)));
                const ir = await amDialog({ title: ['IP limit for ' + items.length + ' clients', 'محدودیت IP برای ' + items.length + ' کاربر'], okText: ['Apply', 'اعمال'], fields: [{ key: 'v', label: ['IP limit (0 = unlimited)', 'محدودیت IP (۰ = بدون محدودیت)'], value: '1', inputmode: 'numeric', validate: v => (/^\d+$/.test(v) && Number(v) <= 100000) ? '' : ['Must be a whole number from 0 to 100000', 'باید عدد صحیح بین ۰ تا ۱۰۰۰۰۰ باشد'] }] });
                if (!ir) return;
                const limit = Number(ir.v);
                setBusy(true); let ok = 0; const fail = [];
                for (const c of items) { try { await api('/api/clients/' + encodeURIComponent(c.email), { method: 'PUT', body: JSON.stringify({ panel: c.panel_id, limit_ip: limit }) }); ok++; } catch (e) { fail.push(c.email + ': ' + e.message); } }
                await load(true); setBusy(false);
                notify(ok + (rtl ? ' موفق؛ ' : ' updated; ') + fail.length + (rtl ? ' ناموفق' : ' failed') + (fail[0] ? ' · ' + fail[0] : ''), fail.length ? 'error' : 'ok');
                if (!fail.length) setSel([]);
            } }, rtl ? 'محدودیت IP' : 'IP limit'),
            can('bulk_change_coef') && React.createElement("button", { className: "btn secondary", disabled: busy, onClick: async () => {
                const targets = data.clients.filter(c => sel.includes(ckey(c)));
                if (!targets.length) { notify(rtl ? 'کاربر معتبری برای تغییر ضریب انتخاب نشده است' : 'No eligible clients are selected', 'error'); return; }
                const cr = await amDialog({ title: ['Bulk coefficient for ' + targets.length + ' clients', 'ضریب گروهی برای ' + targets.length + ' کاربر'], okText: ['Apply', 'اعمال'], fields: [{ key: 'v', label: ['New coefficient (greater than 0, max 1000)', 'ضریب جدید (بزرگ‌تر از صفر، حداکثر ۱۰۰۰)'], value: '1', inputmode: 'decimal', validate: v => { const n = Number(v); return (v !== '' && Number.isFinite(n) && n > 0 && n <= 1000) ? '' : ['Coefficient must be > 0 and ≤ 1000', 'ضریب باید بیشتر از صفر و حداکثر ۱۰۰۰ باشد']; } }] });
                if (!cr) return;
                const coef = Number(cr.v);
                setBusy(true);
                try {
                    const r = await api('/api/clients/bulk-coef', { method: 'POST', body: JSON.stringify({ clients: targets.map(c => ({ email: c.email, panel_id: c.panel_id, external: !!c.external })), coef }) });
                    const rejected = Array.isArray(r.rejected) ? r.rejected : [];
                    const updated = Number(r.updated || 0);
                    await load(true);
                    if (r.ok === 1 && updated === targets.length && rejected.length === 0) {
                        notify(updated + (rtl ? ' کاربر با ضریب ' + coef + ' به‌روزرسانی شد' : ' clients updated with coefficient ' + coef), 'ok');
                        setSel([]);
                    } else if (updated > 0) {
                        notify((rtl ? updated + ' کاربر موفق؛ ' + rejected.length + ' کاربر ناموفق: ' : updated + ' updated; ' + rejected.length + ' rejected: ') + rejected.slice(0, 5).map(x => typeof x === 'string' ? x : (x.email + ': ' + (x.error || 'failed'))).join(', '), 'error');
                    } else {
                        notify((rtl ? 'هیچ کاربری به‌روزرسانی نشد: ' : 'No clients were updated: ') + rejected.slice(0, 8).map(x => typeof x === 'string' ? x : (x.email + ': ' + (x.error || 'failed'))).join(', '), 'error');
                    }
                } catch (e) { notify(e.message, 'error'); }
                finally { setBusy(false); }
            } }, rtl ? 'ضریب گروهی' : 'Bulk coefficient'),
            can('delete_clients') && React.createElement("button", { className: "btn danger", disabled: busy, onClick: () => bulk('delete') }, rtl ? 'حذف' : 'Delete'),
            React.createElement("button", { className: "btn ghost", onClick: () => setSel([]) }, rtl ? 'لغو انتخاب' : 'Clear')),
        React.createElement("div", { className: "card", style: { padding: 0, overflow: 'hidden' } }, (loading || cs.loading || (!data.clients.length && (cs.panels || []).some(x => x.status === 'pending'))) ? React.createElement("div", { style: { padding: 20 } },
            React.createElement("div", { className: "skeleton", style: { width: '40%', marginBottom: 14 } }),
            React.createElement("div", { className: "skeleton", style: { width: '100%', marginBottom: 10 } }),
            React.createElement("div", { className: "skeleton", style: { width: '88%' } })) : filtered.length ? (isMobile ? mobileClientList() : null) || clientsDesktopTable() : React.createElement("div", { className: "empty" },
            React.createElement("div", { className: "big" }, "\u25CE"),
            (cs.panels || []).some(x => x.status === 'error') ? React.createElement(React.Fragment, null,
                React.createElement("strong", null, rtl ? 'کاربری دریافت نشد؛ اتصال حداقل یک پنل خطا دارد' : 'No users loaded — at least one panel has a connection error'),
                React.createElement("p", null, rtl ? 'وضعیت هر پنل را در بالای همین صفحه ببینید و «تلاش مجدد» بزنید.' : 'See each panel\'s status above and press Retry.')) : React.createElement(React.Fragment, null,
                React.createElement("strong", null, t('noData')),
                React.createElement("p", null, t('noDataDesc'))))));
    const renderServerOverview = () => React.createElement(MonitoringPage, { rtl, notify, api, apiUrl, owner });

    const renderPanels = () => {
        const h = React.createElement, L = (en, fa) => rtl ? fa : en;
        const nf = v => Number(v || 0).toLocaleString();
        const list = Array.isArray(data.panels) ? data.panels : [];
        const hp = id => panelHealth[id] || null;
        const stOf = p => (hp(p.id) && hp(p.id).status) || 'pending';
        const tone = st => st === 'connected' ? 'good' : st === 'degraded' ? 'warn' : st === 'error' ? 'bad' : 'idle';
        const lbl = st => st === 'connected' ? L('Online', 'آنلاین') : st === 'degraded' ? L('Degraded', 'دچار اختلال') : st === 'error' ? L('Offline', 'آفلاین') : L('Checking…', 'در حال بررسی');
        const hostOf = u => { try { return new URL(/^[a-z]+:\/\//i.test(u) ? u : 'https://' + u).host; } catch (e) { return u; } };
        const latOf = p => { const pg = panelPing[p.id]; if (pg && pg.ok && Number.isFinite(Number(pg.ms))) return Math.round(Number(pg.ms)); const r = hp(p.id) && hp(p.id).response_time; return r != null && Number.isFinite(Number(r)) ? Math.round(Number(r)) : null; };
        const latTone = v => v == null ? 'idle' : v < 300 ? 'good' : v < 800 ? 'warn' : 'bad';
        const ageTxt = p => { const a = hp(p.id) && hp(p.id).age_seconds; if (a == null) return '—'; const u = a < 60 ? [a, L('s', 'ثانیه')] : a < 3600 ? [Math.floor(a / 60), L('m', 'دقیقه')] : a < 86400 ? [Math.floor(a / 3600), L('h', 'ساعت')] : [Math.floor(a / 86400), L('d', 'روز')]; return rtl ? u[0] + ' ' + u[1] + ' پیش' : u[0] + u[1] + ' ago'; };
        const busyOf = (p, k) => !!(panelBusy[p.id] && panelBusy[p.id] === k);
        const withBusy = async (p, k, fn) => { setPanelBusy(v => ({ ...v, [p.id]: k })); try { await fn(); } catch (e) { notify(e.message || String(e), 'error'); } finally { setPanelBusy(v => { const n = { ...v }; delete n[p.id]; return n; }); } };
        const doPing = p => withBusy(p, 'ping', async () => { const r = await api('/api/panels/' + p.id + '/ping', { method: 'POST', body: '{}' }); setPanelPing(v => ({ ...v, [p.id]: { ok: !!r.ok, ms: r.latency_ms, at: Date.now() } })); notify(r.ok ? `${L('Ping OK', 'پینگ موفق')} · ${r.latency_ms} ms` : (r.error || L('Ping failed', 'پینگ ناموفق')), r.ok ? 'ok' : 'error'); });
        const doTest = p => withBusy(p, 'test', async () => { await api('/api/panels/' + p.id + '/test', { method: 'POST', body: '{}' }); notify(`${p.name}: ${L('API connection OK', 'اتصال API برقرار است')} ✓`); pullPanelHealth(); });
        const doSync = p => withBusy(p, 'sync', async () => { const r = await api('/api/clients/refresh', { method: 'POST', body: JSON.stringify({ panel: p.id }) }); const x = (r.panels || [])[0] || {}; notify(r.ok ? `${p.name}: ${L('Synced', 'همگام شد')} · ${nf(x.clients_count)} ${L('clients', 'کاربر')}` : `${p.name}: ${x.error || L('Sync incomplete', 'همگام‌سازی کامل نبود')}`, r.ok ? 'ok' : 'error'); await pullPanelHealth(); await load(true); });
        const doToggle = async p => {
            const turnOn = p.enabled === false;
            const msg = turnOn
                ? L('Enable this panel? Users that were disabled by turning it off will be enabled again and its configs return to subscription links.', 'این پنل روشن شود؟ کاربرانی که با خاموش کردن پنل غیرفعال شده بودند دوباره فعال می‌شوند و کانفیگ‌های پنل به لینک ساب برمی‌گردد.')
                : L('Disable this panel? All its users will be disabled on the panel and its configs will be removed from subscription links.', 'این پنل خاموش شود؟ همه کاربران این پنل روی خود پنل غیرفعال می‌شوند و کانفیگ‌های آن از لینک ساب حذف می‌شود.');
            if (!(await amConfirm(msg, { title: [turnOn ? 'Enable panel' : 'Disable panel', turnOn ? 'روشن کردن پنل' : 'خاموش کردن پنل'], okText: [turnOn ? 'Enable' : 'Disable', turnOn ? 'روشن کن' : 'خاموش کن'] }))) return;
            await withBusy(p, 'toggle', async () => {
                await api('/api/panels/' + p.id + '/toggle', { method: 'POST', body: JSON.stringify({ enabled: turnOn }) });
                notify(turnOn ? L('Enabling users in the background…', 'در حال فعال‌سازی کاربران در پس‌زمینه…') : L('Disabling users in the background…', 'در حال غیرفعال‌سازی کاربران در پس‌زمینه…'), 'ok');
                await load(true);
            });
        };
        // while a toggle job runs, refresh the list so the progress counter moves
        if (list.some(p => p.toggle && p.toggle.running) && !window.__ampToggleTimer) { window.__ampToggleTimer = setTimeout(() => { window.__ampToggleTimer = null; load(true); }, 2500); }
        const syncAll = async () => { setPanelHealthLoading(true); try { const r = await api('/api/clients/refresh', { method: 'POST', body: '{}' }); notify(r.ok ? L('All panels synced', 'همه پنل‌ها همگام شدند') : L('Some panels failed to sync', 'همگام‌سازی بعضی پنل‌ها ناموفق بود'), r.ok ? 'ok' : 'error'); await pullPanelHealth(); await load(true); } catch (e) { notify(e.message, 'error'); setPanelHealthLoading(false); } };
        const auditPanelUsers = async () => { setPanelAuditBusy(true); try { const r = await api('/api/panels/reconcile-preview'); setPanelAudit(r); notify(L('Read-only user comparison completed', 'مقایسهٔ فقط‌خواندنی کاربران انجام شد'), 'ok'); } catch (e) { notify(e.message || String(e), 'error'); } finally { setPanelAuditBusy(false); } };
        const copyUrl = u => { try { navigator.clipboard.writeText(u).then(() => notify(L('Address copied', 'آدرس کپی شد')), () => notify(L('Copy failed', 'کپی ناموفق بود'), 'error')); } catch (e) { notify(L('Copy failed', 'کپی ناموفق بود'), 'error'); } };

        const online = list.filter(p => stOf(p) === 'connected').length;
        const issues = list.filter(p => ['error', 'degraded'].includes(stOf(p))).length;
        const totalClients = list.reduce((a, p) => a + (Number(p.n) || 0), 0);
        const lats = list.map(latOf).filter(v => v != null);
        const avgLat = lats.length ? Math.round(lats.reduce((a, b) => a + b, 0) / lats.length) : null;
        const q = panelQuery.trim().toLowerCase();
        const shown = list.filter(p => (panelFilter === 'all' || (panelFilter === 'online' ? stOf(p) === 'connected' : ['error', 'degraded'].includes(stOf(p)))) && (!q || (p.name || '').toLowerCase().includes(q) || (p.url || '').toLowerCase().includes(q)));

        const kpi = (cls, ico, label, value, sub) => h('div', { className: 'pn-kpi ' + cls }, h('span', { className: 'pn-kpi-ico' }, h(Ico, { n: ico, size: 18 })), h('div', null, h('small', null, label), h('b', null, h('bdi', { dir: 'ltr' }, value)), sub && h('em', null, sub)));
        const metric = (label, value, cls, dir) => h('div', { className: 'pn-metric' }, h('small', null, label), h('b', Object.assign({ className: cls || '' }, dir ? { dir } : {}), value));
        const tag = (txt, cls) => h('span', { className: 'pn-tag ' + (cls || '') }, txt);

        const card = p => {
            const st = stOf(p), t = tone(st), lat = latOf(p), hv = hp(p.id), err = hv && hv.error;
            const pg = panelPing[p.id];
            return h('article', { className: 'pn-card t-' + t, key: p.id },
                h('div', { className: 'pn-card-top' },
                    h('span', { className: 'pn-ico' }, h(Ico, { n: 'server', size: 20 })),
                    h('div', { className: 'pn-title' }, h('h3', { title: p.name }, p.name), h('small', { dir: 'ltr' }, hostOf(p.url))),
                    h('span', { className: 'pn-pill t-' + t }, h('i', null), lbl(st))),
                (st === 'error' || st === 'degraded') && h('div', { className: 'pn-alert t-' + t },
                    h('b', null, st === 'degraded' ? L('Panel is degraded', 'پنل با اختلال کار می‌کند') : L('Panel is unreachable', 'پنل در دسترس نیست')),
                    err && h('span', { dir: 'auto' }, String(err).slice(0, 180))),
                pg && !pg.ok && h('div', { className: 'pn-alert t-bad' }, h('b', null, L('Last ping failed', 'آخرین تست پینگ ناموفق بود'))),
                h('div', { className: 'pn-metrics' },
                    metric(L('Clients', 'کاربران'), nf(p.n), '', 'ltr'),
                    metric(L('Latency', 'تأخیر'), lat == null ? '—' : lat + ' ms', 'lat-' + latTone(lat), 'ltr'),
                    metric(L('Last sync', 'آخرین همگام‌سازی'), ageTxt(p))),
                h('div', { className: 'pn-url' },
                    h('span', { className: 'pn-url-label' }, L('Connection address', 'آدرس اتصال')),
                    h('div', { className: 'pn-url-row' },
                        h('a', { href: p.url, target: '_blank', rel: 'noreferrer', dir: 'ltr', title: p.url }, p.url),
                        h('button', { type: 'button', className: 'pn-icon-btn', title: L('Copy address', 'کپی آدرس'), 'aria-label': L('Copy address', 'کپی آدرس'), onClick: () => copyUrl(p.url) }, '⧉'))),
                h('div', { className: 'pn-tags' },
                    tag(p.ptype === 'pasarguard' ? 'PasarGuard' : '3x-ui', 'type'),
                    p.enabled === false && tag(L('Disabled', 'غیرفعال'), 'warn'),
                    p.toggle && p.toggle.running && tag((p.toggle.mode === 'on' ? L('Enabling users', 'فعال‌سازی کاربران') : L('Disabling users', 'غیرفعال‌سازی کاربران')) + ' ' + nf(p.toggle.done) + '/' + nf(p.toggle.total), 'warn'),
                    p.toggle && !p.toggle.running && p.toggle.failed > 0 && tag(nf(p.toggle.failed) + ' ' + L('users failed — press the button again', 'کاربر ناموفق — دوباره دکمه را بزنید'), 'warn'),
                    tag(p.token ? L('API token', 'توکن API') : L('Username / password', 'نام کاربری / رمز'), 'auth'),
                    tag(p.verify ? L('TLS verified', 'TLS تأییدشده') : L('TLS unverified', 'TLS بدون تأیید'), p.verify ? 'ok' : 'warn'),
                    p.host && tag(p.host, 'host'),
                    hv && hv.data_state === 'stale' && tag(L('Stale data', 'داده قدیمی'), 'warn')),
                h('div', { className: 'pn-actions' },
                    h('button', { className: 'pn-btn primary', disabled: !!panelBusy[p.id], onClick: () => doSync(p) }, busyOf(p, 'sync') ? h('span', { className: 'pn-spin' }) : h(Ico, { n: 'refresh', size: 14 }), L('Sync', 'همگام‌سازی')),
                    h('button', { className: 'pn-btn', disabled: !!panelBusy[p.id], onClick: () => doPing(p), title: L('Network ping', 'تست پینگ شبکه') }, busyOf(p, 'ping') ? h('span', { className: 'pn-spin' }) : '⌁', L('Ping', 'پینگ')),
                    h('button', { className: 'pn-btn', disabled: !!panelBusy[p.id], onClick: () => doTest(p), title: L('Test API login', 'تست ورود API') }, busyOf(p, 'test') ? h('span', { className: 'pn-spin' }) : h(Ico, { n: 'lock', size: 14 }), 'API'),
                    h('button', { className: 'pn-btn' + (p.enabled === false ? ' primary' : ''), disabled: !!panelBusy[p.id] || !!(p.toggle && p.toggle.running), onClick: () => doToggle(p), title: p.enabled === false ? L('Enable panel', 'روشن کردن پنل') : L('Disable panel', 'خاموش کردن پنل') }, busyOf(p, 'toggle') ? h('span', { className: 'pn-spin' }) : '⏻', p.enabled === false ? L('Enable', 'فعال') : L('Disable', 'غیرفعال')),
                    h('span', { className: 'pn-spacer' }),
                    h('button', { className: 'pn-icon-btn', title: t_('edit'), 'aria-label': t_('edit'), onClick: () => openModal('editPanel', p) }, h(Ico, { n: 'edit', size: 15 })),
                    h('button', { className: 'pn-icon-btn danger', title: L('Delete', 'حذف'), 'aria-label': L('Delete', 'حذف'), onClick: () => remove('panel', p) }, h(Ico, { n: 'trash', size: 15 }))));
        };
        const t_ = k => t(k);

        const chips = [['all', L('All', 'همه'), list.length], ['online', L('Online', 'آنلاین'), online], ['issues', L('Issues', 'دارای مشکل'), issues]];
        return h('div', { className: 'page panels-page pn-page' },
            h('header', { className: 'pn-head' },
                h('div', { className: 'pn-head-copy' },
                    h('div', { className: 'eyebrow' }, 'INFRASTRUCTURE'),
                    h('h2', null, t('panels')),
                    h('p', null, L('Secure connections to your 3x-ui servers — live status, latency and sync health.', 'اتصال امن به سرورهای 3x-ui — وضعیت زنده، تأخیر و سلامت همگام‌سازی.'))),
                h('div', { className: 'pn-head-actions' },
                    h('button', { className: 'pn-btn', onClick: auditPanelUsers, disabled: panelAuditBusy || !list.length }, panelAuditBusy ? h('span', { className: 'pn-spin' }) : h(Ico, { n: 'clipboard-check', size: 14 }), L('Check user distribution', 'بررسی وضعیت کاربران')),
                    h('button', { className: 'pn-btn', onClick: syncAll, disabled: panelHealthLoading || !list.length }, panelHealthLoading ? h('span', { className: 'pn-spin' }) : h(Ico, { n: 'refresh', size: 14 }), L('Sync all', 'همگام‌سازی همه')),
                    h('button', { className: 'pn-btn primary', onClick: () => openModal('panel') }, h(Ico, { n: 'plus', size: 14 }), t('newPanel')))),
            panelAudit && h('section', { className: 'pn-audit-card' },
                h('div', { className: 'pn-audit-head' }, h('div', null, h('strong', null, L('User distribution audit (read-only)', 'گزارش تطبیق کاربران (فقط‌خواندنی)')), h('small', null, L('No users are created, deleted or moved by this check.', 'این بررسی هیچ کاربری را ایجاد، حذف یا جابه‌جا نمی‌کند.'))),
                    h('button', { className: 'pn-icon-btn', onClick: () => setPanelAudit(null), title: L('Close', 'بستن') }, '×')),
                h('div', { className: 'pn-audit-summary' }, h('b', null, nf(panelAudit.local_unique_count)), h('span', null, L('unique AMPanel users', 'کاربر یکتای AMPanel')), h('span', null, L('Remote duplicate usernames: ', 'نام‌کاربری تکراری روی چند پنل: ') + nf((panelAudit.remote_duplicate_emails || []).length))),
                h('div', { className: 'pn-audit-grid' }, (panelAudit.panels || []).map(x => h('article', { key: x.panel_id, className: 'pn-audit-panel' + (x.ok ? ' ok' : ' bad') },
                    h('div', { className: 'pn-audit-panel-head' }, h('strong', null, x.panel_name || ('Panel ' + x.panel_id)), h('span', null, x.ok ? L('Matched', 'تطبیق‌شده') : L('Needs review', 'نیازمند بررسی'))),
                    h('div', { className: 'pn-audit-counts' }, h('span', null, L('AMPanel expected: ', 'مورد انتظار: ') + nf(x.local_expected_count)), h('span', null, L('Remote: ', 'پنل واقعی: ') + (x.remote_count == null ? '—' : nf(x.remote_count)))),
                    x.error && h('p', { className: 'pn-audit-error' }, x.error),
                    (x.missing_remote || []).length > 0 && h('details', null, h('summary', null, L('Missing remotely: ', 'در پنل واقعی نیست: ') + x.missing_remote.length), h('code', null, x.missing_remote.join(', '))),
                    (x.untracked_remote || []).length > 0 && h('details', null, h('summary', null, L('Not registered in AMPanel: ', 'در AMPanel ثبت نیست: ') + x.untracked_remote.length), h('code', null, x.untracked_remote.join(', '))),
                    (x.orphan_bindings || []).length > 0 && h('details', null, h('summary', null, L('Orphan bindings: ', 'اتصال بدون کاربر اصلی: ') + x.orphan_bindings.length), h('code', null, x.orphan_bindings.join(', '))),
                    (x.binding_errors || []).length > 0 && h('details', null, h('summary', null, L('Binding errors: ', 'اتصال‌های خطادار: ') + x.binding_errors.length), h('code', null, x.binding_errors.map(y => y.email + ': ' + (y.error || y.status)).join(' | ')))))),
                (panelAudit.remote_duplicate_emails || []).length > 0 && h('details', { className: 'pn-audit-duplicates' }, h('summary', null, L('Users found on multiple remote panels', 'کاربران موجود در چند پنل')), h('code', null, panelAudit.remote_duplicate_emails.map(x => x.email + ' → ' + x.panel_ids.join(', ')).join(' | ')))),
            list.length > 0 && h('div', { className: 'pn-kpis' },
                kpi('', 'server', L('Panels', 'پنل‌ها'), nf(list.length), L('connected servers', 'سرور متصل')),
                kpi('good', 'monitoring', L('Online', 'آنلاین'), nf(online) + ' / ' + nf(list.length), issues ? nf(issues) + L(' need attention', ' مورد نیازمند بررسی') : L('All healthy', 'همه سالم')),
                kpi('', 'users', L('Clients', 'کاربران'), nf(totalClients), L('across all panels', 'در همه پنل‌ها')),
                kpi(latTone(avgLat), 'refresh', L('Avg latency', 'میانگین تأخیر'), avgLat == null ? '—' : avgLat + ' ms', L('last measured', 'آخرین اندازه‌گیری'))),
            list.length > 0 && h('div', { className: 'pn-tools' },
                h('label', { className: 'pn-search' }, h(Ico, { n: 'search', size: 15 }), h('input', { value: panelQuery, onChange: e => setPanelQuery(e.target.value), placeholder: L('Search by name or address…', 'جستجو بر اساس نام یا آدرس…'), 'aria-label': L('Search panels', 'جستجوی پنل') })),
                h('div', { className: 'pn-chips', role: 'tablist' }, chips.map(([id, label, n]) => h('button', { key: id, type: 'button', role: 'tab', 'aria-selected': panelFilter === id, className: 'pn-chip' + (panelFilter === id ? ' on' : ''), onClick: () => setPanelFilter(id) }, label, h('em', null, n))))),
            shown.length > 0 && h('div', { className: 'pn-grid' }, shown.map(card)),
            list.length > 0 && shown.length === 0 && h('div', { className: 'pn-empty small' }, h('strong', null, L('No panels match your filter', 'پنلی با این فیلتر پیدا نشد')), h('button', { className: 'pn-btn', onClick: () => { setPanelQuery(''); setPanelFilter('all'); } }, L('Clear filters', 'پاک کردن فیلترها'))),
            list.length === 0 && h('div', { className: 'pn-empty' },
                h('span', { className: 'pn-empty-ico' }, h(Ico, { n: 'server', size: 30 })),
                h('strong', null, L('No panel connected yet', 'هنوز پنلی متصل نشده است')),
                h('p', null, L('Add your first 3x-ui server to start syncing clients and traffic.', 'اولین سرور 3x-ui را اضافه کنید تا همگام‌سازی کاربران و ترافیک شروع شود.')),
                h('button', { className: 'pn-btn primary', onClick: () => openModal('panel') }, h(Ico, { n: 'plus', size: 14 }), t('newPanel'))));
    };
    const renderAudit = () => React.createElement("div", { className: "page" },
        React.createElement("div", { className: "toolbar" },
            React.createElement("div", null,
                React.createElement("div", { className: "eyebrow" }, "SECURITY & COMPLIANCE"),
                React.createElement("h3", { style: { margin: '0 0 5px', fontSize: 19 } }, t('audit')),
                React.createElement("div", { className: "small-muted" }, "Latest 200 recorded actions.")),
            React.createElement("button", { className: "btn secondary", onClick: refresh },
                "\u21BB ",
                t('refresh'))),
        React.createElement("div", { className: "card", style: { padding: 0 } },
            React.createElement("div", { className: "table-wrap", style: { border: 0 } },
                React.createElement("table", { className: "table" },
                    React.createElement("thead", null,
                        React.createElement("tr", null,
                            React.createElement("th", null, "Timestamp"),
                            React.createElement("th", null, "Actor"),
                            React.createElement("th", null, "Action"),
                            React.createElement("th", null, "Target"),
                            React.createElement("th", null, "IP"),
                            React.createElement("th", null, "Details / نتیجه"))),
                    React.createElement("tbody", null, data.audit.map((a, i) => React.createElement("tr", { key: a.id || i },
                        React.createElement("td", null, a.ts ? new Date(a.ts * 1000).toLocaleString() : '—'),
                        React.createElement("td", null, a.actor),
                        React.createElement("td", null, statusChip(a.action, 'neutral')),
                        React.createElement("td", null, a.target || '—'),
                        React.createElement("td", { className: "mono" }, a.ip || '—'),
                        React.createElement("td", { style: { minWidth: 260, maxWidth: 520, whiteSpace: 'normal' } },
                            React.createElement("details", null,
                                React.createElement("summary", { style: { cursor: 'pointer', color: a.outcome === 0 ? 'var(--danger, #dc5252)' : 'var(--muted, #777)' } },
                                    a.outcome === 0 ? 'Failed — show details' : (a.detail ? 'Show details' : '—')),
                                a.detail ? React.createElement("pre", { style: { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: 11, maxWidth: 480, maxHeight: 260, overflow: 'auto', padding: 8, marginTop: 6, borderRadius: 8, background: 'var(--surface-2, rgba(127,127,127,.08))' } }, (() => { try { return JSON.stringify(JSON.parse(a.detail), null, 2); } catch (_) { return String(a.detail); } })()) : null,
                                a.request_id ? React.createElement("div", { className: "small-muted" }, 'Request ID: ', a.request_id) : null))))))),
            !data.audit.length && React.createElement("div", { className: "empty" },
                React.createElement("strong", null, t('noData')))));
    const renderBackup = () => React.createElement("div", { className: "page" },
        React.createElement("div", { className: "eyebrow" }, "DATA PROTECTION"),
        React.createElement("h3", { style: { fontSize: 20, margin: '0 0 6px' } }, t('backup')),
        React.createElement("p", { className: "small-muted", style: { marginBottom: 20 } }, "Export or restore AMPanel data. Backups may contain sensitive account and panel credentials."),
        React.createElement("div", { className: "grid columns" },
            React.createElement("div", { className: "card" },
                React.createElement("div", { className: "card-head" },
                    React.createElement("div", null,
                        React.createElement("h3", null,
                            "\u2B21 ",
                            t('createBackup')),
                        React.createElement("p", null, rtl ? 'خروجی دیتابیس با فرمت ‎.db' : 'Database export as a .db file.'))),
                React.createElement("p", { className: "small-muted", style: { lineHeight: 1.8, margin: '12px 0 18px' } }, rtl ? 'فایل ‎.db رمزنگاری نمی‌شود؛ آن را جای امن نگه دارید.' : 'The .db file is not encrypted. Keep it private.'),
                React.createElement("button", { className: "btn primary", disabled: busy, onClick: saveBackup },
                    "\u2193 ",
                    t('createBackup'))),
            React.createElement("div", { className: "card" },
                React.createElement("div", { className: "card-head" },
                    React.createElement("div", null,
                        React.createElement("h3", null,
                            "\u21BB ",
                            t('restore')),
                        React.createElement("p", null, rtl ? 'فایل بکاپ را انتخاب کنید: بکاپ AMPanel (‎.db یا ‎.json) یا بکاپ HMPanel (‎.tar.gz)' : 'Choose a backup file: AMPanel (.db یا .json) or HMPanel (.tar.gz)'))),
                React.createElement("div", { className: "field" },
                    React.createElement("label", null, rtl ? 'فایل بکاپ' : 'Backup file'),
                    React.createElement("input", { type: "file", accept: ".db,.json,.gz,.tgz,.sql,application/json,application/gzip,application/x-gzip", onChange: e => pickRestore(e.target.files?.[0] || null) })),
                React.createElement("div", { className: "field", style: { marginTop: 12 } },
                    React.createElement("label", null, rtl ? 'رمز بکاپ (فقط اگر رمزدار است)' : 'Backup password (only if encrypted)'),
                    React.createElement("input", { type: "password", value: restorePw, onChange: e => setRestorePw(e.target.value), onBlur: () => restoreFile && pickRestore(restoreFile), autoComplete: "off" })),
                renderRestoreProgress(),
                renderPartialConsent(),
                renderRestoreReport(),
                renderArchiveNote(),
                React.createElement("p", { className: "small-muted", style: { lineHeight: 1.8, margin: '10px 0 15px' } }, t('restoreWarning')),
                React.createElement("button", { className: "btn danger", disabled: !restoreFile || busy || !!restoreReport?.error || (!!restoreReport?.unknown?.length && !restoreAllowPartial), onClick: restoreBackup },
                    "\u21BB ",
                    t('restore')))),
        );
    const copyText = async (v) => { try {
        await navigator.clipboard.writeText(v);
        notify(rtl ? 'کپی شد' : 'Copied');
    }
    catch {
        notify(rtl ? 'کپی نشد؛ دستی کپی کنید' : 'Copy failed', 'error');
    } };
    const fmtTs = (x) => x ? new Date(x * 1000).toLocaleString() : '—';
    const renderBulkTraffic = () => {
        const refreshBulk = async () => { setBulkLoad({ loading: true, error: null }); try {
            const r = await api('/api/bulk-traffic');
            if (!r || typeof r !== 'object' || !Array.isArray(r.rows))
                throw new Error(r?.error || 'پاسخ نامعتبر از سرور دریافت شد');
            setBulkData({ price_per_gb: Number(r.price_per_gb) || 0, rows: r.rows, pending: Number(r.pending) || 0 });
            setBulkPriceInput(String(r.price_per_gb || ''));
            setBulkLoad({ loading: false, error: null });
            return r;
        }
        catch (e) {
            setBulkLoad({ loading: false, error: e.message || 'دریافت اطلاعات خرید ناموفق بود' });
            throw e;
        } };
        const saveBulkPrice = async () => { setBulkBusy(true); try {
            await api('/api/bulk-traffic/price', { method: 'POST', body: JSON.stringify({ price_per_gb: bulkPriceInput }) });
            await refreshBulk();
            notify(rtl ? 'قیمت عمده ذخیره شد' : 'Wholesale price saved');
        }
        catch (e) {
            notify(e.message, 'error');
        }
        finally {
            setBulkBusy(false);
        } };
        const submitBulk = async () => { if (!bulkReceipt) {
            notify(rtl ? 'رسید پرداخت را انتخاب کن' : 'Choose a payment receipt', 'error');
            return;
        } if (bulkReceipt.size > 8 * 1024 * 1024) {
            notify(rtl ? 'حجم رسید باید کمتر از ۸ مگابایت باشد' : 'Receipt must be smaller than 8 MB', 'error');
            return;
        } const fd = new FormData(); fd.append('volume_gb', bulkVolume); fd.append('note', bulkNote); fd.append('receipt', bulkReceipt); setBulkBusy(true); try {
            const r = await fetch(apiUrl('/api/bulk-traffic'), { method: 'POST', credentials: 'same-origin', body: fd });
            let j = {};
            try {
                j = await r.json();
            }
            catch { }
            if (r.status === 401) {
                setMe(null);
                throw new Error(rtl ? 'نشست منقضی شد؛ دوباره وارد شوید' : 'Session expired; please sign in again');
            }
            if (r.status === 413)
                throw new Error(rtl ? 'حجم فایل برای سرور زیاد است؛ در Nginx مقدار client_max_body_size را حداقل 10m بگذارید' : 'File too large for the server; set Nginx client_max_body_size to at least 10m');
            if (!r.ok)
                throw new Error(j.error || ('HTTP ' + r.status));
            if (j.telegram_sent === false)
                notify((rtl ? 'درخواست ثبت شد اما ارسال به تلگرام ناموفق بود: ' : 'Request saved, but Telegram delivery failed: ') + (j.telegram_error || ''), 'error');
            else
                notify(rtl ? 'درخواست ارسال شد و برای مالک گزارش شد' : 'Request sent to owner on Telegram');
            setBulkReceipt(null);
            setBulkNote('');
            setBulkFileKey(k => k + 1);
            await refreshBulk();
        }
        catch (e) {
            notify(e.message, 'error');
        }
        finally {
            setBulkBusy(false);
        } };
        const resendBulk = async (id) => { setBulkBusy(true); try {
            await api(`/api/bulk-traffic/${id}/resend`, { method: 'POST', body: JSON.stringify({}) });
            notify(rtl ? 'رسید دوباره به تلگرام ارسال شد' : 'Receipt re-sent to Telegram');
            await refreshBulk();
        }
        catch (e) {
            notify(e.message, 'error');
            try {
                await refreshBulk();
            }
            catch { }
        }
        finally {
            setBulkBusy(false);
        } };
        const reviewBulk = async (id, action) => { let reason = ''; if (action === 'reject') {
            const rv = await amDialog({ title: ['Reject this request?', 'درخواست رد شود؟'], danger: true, okText: ['Reject', 'رد شود'], fields: [{ key: 'reason', label: ['Reason for rejection (optional)', 'دلیل رد درخواست (اختیاری)'], value: '' }] });
            if (!rv) return;
            reason = rv.reason;
        }
        else if (!(await amConfirm(rtl ? 'رسید بررسی شده و حجم به سهمیه ادمین اضافه شود؟' : 'Confirm receipt and add traffic to this admin quota?', { title: ['Approve this request?', 'تأیید درخواست؟'], okText: ['Confirm', 'تأیید'] })))
            return; setBulkBusy(true); try {
            await api(`/api/bulk-traffic/${id}/review`, { method: 'POST', body: JSON.stringify({ action, reason }) });
            await refreshBulk();
            await load(true);
            notify(rtl ? 'درخواست بررسی شد' : 'Request reviewed');
        }
        catch (e) {
            notify(e.message, 'error');
        }
        finally {
            setBulkBusy(false);
        } };
        const toman = n => Number(n || 0).toLocaleString(rtl ? 'fa-IR' : 'en-US') + ' ' + (rtl ? 'تومان' : 'Toman');
        const price = Number(bulkData.price_per_gb || 0), total = Math.round(Math.max(0, Number(bulkVolume) || 0) * price);
        return React.createElement("div", { className: "page" },
            React.createElement("div", { className: "eyebrow" }, rtl ? "مدیریت خرید و تأمین ترافیک" : "TRAFFIC WHOLESALE"),
            React.createElement("div", { className: "toolbar" },
                React.createElement("div", null,
                    React.createElement("h3", { style: { margin: '0 0 5px', fontSize: 20 } }, rtl ? 'خرید ترافیک' : 'Buy Traffic'),
                    React.createElement("p", { className: "small-muted" }, rtl ? 'سفارش حجم موردنیاز، ثبت رسید پرداخت و پیگیری شفاف وضعیت تأیید توسط مالک' : 'Order the capacity you need, submit payment proof, and track owner approval.')),
                React.createElement("button", { className: "btn secondary", onClick: () => refreshBulk().catch(e => notify(e.message, 'error')), disabled: bulkBusy || bulkLoad.loading }, rtl ? 'به‌روزرسانی اطلاعات' : 'Refresh')),
            bulkLoad.loading && React.createElement("section", { className: "card", role: "status" }, rtl ? 'در حال دریافت اطلاعات خرید ترافیک…' : 'Loading traffic purchase data…'),
            bulkLoad.error && React.createElement("section", { className: "card", role: "alert" },
                React.createElement("strong", null, rtl ? 'دریافت اطلاعات خرید ناموفق بود' : 'Could not load traffic purchase data'),
                React.createElement("p", { className: "small-muted" }, bulkLoad.error),
                React.createElement("button", { className: "btn secondary", onClick: () => refreshBulk().catch(e => notify(e.message, 'error')), disabled: bulkLoad.loading }, rtl ? 'تلاش مجدد' : 'Retry')),
            owner && React.createElement("section", { className: "card", style: { marginBottom: 18 } },
                React.createElement("div", { className: "card-head" },
                    React.createElement("div", null,
                        React.createElement("h3", null, rtl ? 'تعرفه‌گذاری و مدیریت قیمت' : 'Wholesale pricing'),
                        React.createElement("p", null, rtl ? 'نرخ پایه هر گیگابایت را تعیین کنید؛ قیمت سفارش‌های ثبت‌شده پس از تغییر تعرفه ثابت باقی می‌ماند.' : 'Set the base price per GB. Existing orders keep their original price.')),
                    React.createElement("span", { className: "status-chip neutral" }, rtl ? 'دسترسی مالک' : 'OWNER ONLY')),
                React.createElement("div", { className: "sales-form-grid" },
                    React.createElement("div", { className: "field" },
                        React.createElement("label", null, rtl ? 'قیمت هر گیگ (تومان)' : 'Price per GB (Toman)'),
                        React.createElement("input", { type: "number", min: "1", step: "1000", value: bulkPriceInput, onChange: e => setBulkPriceInput(e.target.value), placeholder: "\u0645\u062B\u0644\u0627\u064B 25000" })),
                    React.createElement("div", { className: "field", style: { alignSelf: 'end' } },
                        React.createElement("button", { className: "btn primary", disabled: bulkBusy, onClick: saveBulkPrice }, rtl ? 'ثبت و ذخیره تعرفه' : 'Save price')))),
            !owner && React.createElement("section", { className: "card", style: { marginBottom: 18 } },
                React.createElement("div", { className: "card-head" },
                    React.createElement("div", null,
                        React.createElement("h3", null, rtl ? 'ثبت سفارش جدید ترافیک' : 'Submit a purchase request'),
                        React.createElement("p", null, rtl ? 'پس از ثبت سفارش، تصویر رسید و جزئیات پرداخت برای مالک ارسال می‌شود. حجم خریداری‌شده فقط پس از بررسی و تأیید نهایی به سهمیه شما اضافه خواهد شد.' : 'Your receipt and payment details are sent to the owner. Purchased traffic is added only after approval.')),
                    React.createElement("span", { className: "status-chip neutral" }, price > 0 ? toman(price) + ' / GB' : (rtl ? 'تعرفه هنوز تعیین نشده' : 'Price not configured'))),
                price <= 0 && React.createElement("p", { className: "small-muted" }, rtl ? 'هنوز تعرفه‌ای از سوی مالک ثبت نشده است. پس از تعیین قیمت هر گیگابایت، امکان ثبت و ارسال سفارش فعال می‌شود.' : 'The owner has not set a price yet. Ordering will be enabled once the rate is configured.'),
                React.createElement(React.Fragment, null,
                    React.createElement("div", { className: "sales-form-grid" },
                        React.createElement("div", { className: "field" },
                            React.createElement("label", null, rtl ? 'حجم درخواستی (گیگابایت)' : 'Traffic volume (GB)'),
                            React.createElement("input", { type: "number", min: "1", max: "100000", step: "0.001", value: bulkVolume, onChange: e => setBulkVolume(e.target.value) })),
                        React.createElement("div", { className: "field" },
                            React.createElement("label", null, rtl ? 'مبلغ نهایی سفارش' : 'Amount due'),
                            React.createElement("input", { readOnly: true, value: new Intl.NumberFormat(rtl ? 'fa-IR' : 'en-US').format(total) + ' ' + (rtl ? 'تومان' : 'Toman') })),
                        React.createElement("div", { className: "field full" },
                            React.createElement("label", null, rtl ? 'رسید پرداخت (JPG، PNG، WEBP یا PDF، حداکثر ۸ مگابایت)' : 'Payment receipt (JPG, PNG, WEBP or PDF, max 8 MB)'),
                            React.createElement("input", { key: bulkFileKey, type: "file", accept: ".jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf", onChange: e => setBulkReceipt(e.target.files?.[0] || null) })),
                        React.createElement("div", { className: "field full" },
                            React.createElement("label", null, rtl ? 'شناسه یا توضیحات پرداخت (اختیاری)' : 'Payment note / reference (optional)'),
                            React.createElement("input", { maxLength: "300", value: bulkNote, onChange: e => setBulkNote(e.target.value), placeholder: rtl ? 'شماره پیگیری یا توضیح کوتاه پرداخت' : 'Payment reference' }))),
                    React.createElement("div", { className: "sales-form-footer" },
                        React.createElement("span", { className: "small-muted" }, rtl ? 'توجه: ثبت سفارش به‌تنهایی به معنی تأیید پرداخت نیست؛ تخصیص حجم پس از تأیید مالک انجام می‌شود.' : 'Submitting a request does not verify payment; traffic is assigned after owner approval.'),
                        React.createElement("button", { className: "btn primary", disabled: bulkBusy || !bulkReceipt || total < 1, onClick: submitBulk }, bulkBusy ? (rtl ? 'در حال ارسال…' : 'Submitting…') : (rtl ? 'ثبت سفارش و ارسال رسید' : 'Submit receipt to owner'))))),
            React.createElement("section", { className: "card" },
                React.createElement("div", { className: "card-head" },
                    React.createElement("div", null,
                        React.createElement("h3", null, rtl ? 'سوابق سفارش و خرید ترافیک' : 'Traffic purchase requests'),
                        React.createElement("p", null, owner ? `${bulkData.pending || 0} ${rtl ? 'سفارش در صف بررسی' : 'pending review'}` : (rtl ? 'پیگیری وضعیت سفارش‌های ثبت‌شده' : 'Track your submitted orders')))),
                React.createElement("div", { className: "sales-table-wrap" },
                    React.createElement("table", { className: "sales-table" },
                        React.createElement("thead", null,
                            React.createElement("tr", null, [rtl ? 'شماره' : 'ID', ...(owner ? [rtl ? 'ادمین' : 'Admin'] : []), rtl ? 'حجم' : 'Volume', rtl ? 'قیمت هر گیگ' : 'Unit price', rtl ? 'مبلغ کل' : 'Total', rtl ? 'تاریخ' : 'Date', rtl ? 'وضعیت' : 'Status', rtl ? 'رسید' : 'Receipt', ...(owner ? [rtl ? 'عملیات' : 'Actions'] : [])].map(x => React.createElement("th", { key: x }, x)))),
                        React.createElement("tbody", null,
                            (bulkData.rows || []).map(x => React.createElement("tr", { key: x.id },
                                React.createElement("td", null,
                                    "#",
                                    x.id),
                                owner && React.createElement("td", null, x.admin_name),
                                React.createElement("td", null,
                                    Number(x.volume_gb).toLocaleString(),
                                    " GB"),
                                React.createElement("td", null, toman(x.unit_price_toman)),
                                React.createElement("td", { className: "money-cell" }, toman(x.total_toman)),
                                React.createElement("td", null, new Date(x.created_at * 1000).toLocaleDateString(rtl ? 'fa-IR' : 'en-GB')),
                                React.createElement("td", null,
                                    React.createElement("span", { className: 'sales-kind ' + (x.status === 'approved' ? 'sale' : x.status === 'pending' ? 'refund' : '') }, ({ pending: rtl ? 'در انتظار' : 'Pending', approved: rtl ? 'تأیید شده' : 'Approved', rejected: rtl ? 'رد شده' : 'Rejected', notification_failed: rtl ? 'خطای ارسال تلگرام' : 'Telegram failed' })[x.status] || x.status),
                                    x.reject_reason && React.createElement("div", { className: "small-muted" }, x.reject_reason),
                                    x.status === 'pending' && x.telegram_error && React.createElement("div", { className: "small-muted", style: { color: 'var(--danger,#e5484d)', marginTop: 4 } },
                                        "\u26A0 ",
                                        rtl ? 'ارسال به تلگرام ناموفق' : 'Telegram delivery failed',
                                        ": ",
                                        x.telegram_error,
                                        React.createElement("div", { style: { marginTop: 6 } },
                                            React.createElement("button", { className: "btn secondary", disabled: bulkBusy, onClick: () => resendBulk(x.id) }, rtl ? 'ارسال مجدد به تلگرام' : 'Resend to Telegram')))),
                                React.createElement("td", null,
                                    React.createElement("a", { href: '/api/bulk-traffic/' + x.id + '/receipt', target: "_blank", rel: "noreferrer" }, rtl ? 'مشاهده' : 'View')),
                                owner && React.createElement("td", null, x.status === 'pending' ? React.createElement("div", { className: "row-actions" },
                                    React.createElement("button", { className: "btn primary", disabled: bulkBusy, onClick: () => reviewBulk(x.id, 'approve') }, rtl ? 'تأیید' : 'Approve'),
                                    React.createElement("button", { className: "btn danger", disabled: bulkBusy, onClick: () => reviewBulk(x.id, 'reject') }, rtl ? 'رد' : 'Reject')) : '—'))),
                            !(bulkData.rows || []).length && React.createElement("tr", null,
                                React.createElement("td", { colSpan: owner ? 9 : 7, className: "empty-cell" }, rtl ? 'درخواستی ثبت نشده' : 'No requests yet')))))));
    };
    useEffect(() => { if (!owner || settingsTab !== 'panelAddress') return; api('/api/panel-address').then(v => setPanelAddrForm({ listen_port: v.listen_port || 8080, uri_path: v.uri_path || '' })).catch(e => notify(e.message || 'Address settings unavailable', 'error')); }, [owner, settingsTab]);
    const savePanelAddress = async () => {
        setPanelAddrBusy(true);
        try {
            const r = await api('/api/panel-address', { method: 'POST', body: JSON.stringify(panelAddrForm) });
            const nextPath = r.panel_url_path || panelAddrForm.uri_path;
            const nextUrl = new URL(nextPath, (r.public_url || window.location.origin)).href;
            notify(r.note || (rtl ? 'ذخیره شد؛ در حال انتقال به آدرس جدید…' : 'Saved; moving to the new panel URL…'));
            // The worker performs the server-side TLS/HTTP health check and
            // rolls back on failure. For a same-origin path-only change we can
            // wait for the new address to answer before moving.
            const moved = await waitForNewAddress(nextUrl);
            if (!moved) {
                // A changed public port is a different origin: credentialed
                // cross-origin probes are rejected by browsers, so fall back
                // to a timed redirect after the server-side change window.
                window.setTimeout(() => window.location.replace(nextUrl), 4500);
            }
        } catch (e) {
            notify(e.message || (rtl ? 'ذخیره ناموفق بود' : 'Save failed'), 'error');
        } finally {
            setPanelAddrBusy(false);
        }
    };
    const waitForNewAddress = async (nextUrl, timeoutMs = 30000, stepMs = 700) => {
        // Same-origin (path-only) move: poll the new private path until the
        // reloaded service answers, then replace the URL without adding a
        // history entry. A changed port is a different origin and browsers
        // reject credentialed cross-origin probes, so callers fall back to a
        // timed redirect. A rollback keeps the old path alive: after the
        // timeout we stay on the still-working old address.
        let sameOrigin = false;
        try { sameOrigin = new URL(nextUrl).origin === window.location.origin; } catch (_) { return false; }
        if (!sameOrigin) return false;
        const deadline = Date.now() + timeoutMs;
        while (Date.now() < deadline) {
            try {
                const probe = await fetch(nextUrl, { cache: 'no-store', credentials: 'same-origin' });
                if (probe.ok) { window.location.replace(nextUrl); return true; }
            } catch (_) { /* service or reverse proxy not answering on the new path yet */ }
            await new Promise(res => setTimeout(res, stepMs));
        }
        return false;
    };
    const renderPanelAddress = () => React.createElement("div", { className: "page" },
        React.createElement("div", { className: "eyebrow" }, "PANEL ACCESS SECURITY"),
        React.createElement("h3", { style: { fontSize: 20, margin: '0 0 6px' } }, rtl ? 'آدرس پنل' : 'Panel address'),
        React.createElement("p", { className: "small-muted", style: { marginBottom: 20 } }, rtl ? 'پورت عمومی HTTPS در Nginx و مسیر محرمانه ورود را تنظیم کنید. پورت داخلی سرویس تغییر نمی‌کند. پس از ذخیره، تنظیمات وب‌سرور بررسی و اعمال می‌شود و مرورگر به آدرس جدید منتقل خواهد شد.' : 'Set the public HTTPS Nginx port and secret URL path. The private application port remains unchanged. Nginx is validated before applying, then the browser moves to the new address.'),
        React.createElement("div", { className: "card" },
            React.createElement("div", { className: "form-grid" },
                React.createElement("div", { className: "field" }, React.createElement("label", null, "Public HTTPS Port"), React.createElement("input", { type: "number", min: 1024, max: 65535, value: panelAddrForm.listen_port || '', onChange: e => setPanelAddrForm(v => ({ ...v, listen_port: Number(e.target.value) })) }), React.createElement("small", { className: "hint" }, "Public HTTPS port for the panel address. Allow this TCP port in your server firewall.")),
                React.createElement("div", { className: "field" }, React.createElement("label", null, "URI Path"), React.createElement("input", { dir: "ltr", value: panelAddrForm.uri_path || '', placeholder: "/Ityv0o9X8IJ0WDIIcV/", onChange: e => setPanelAddrForm(v => ({ ...v, uri_path: e.target.value })) }), React.createElement("small", { className: "hint" }, "Must begin and end with /. Use a long random path."))),
            React.createElement("p", { className: "small-muted", style: { lineHeight: 1.8 } }, rtl ? 'پس از فعال‌سازی، آدرس ریشه دامنه دیگر پنل را نمایش نمی‌دهد. مسیر جدید را نگهداری کنید؛ در صورت فراموشی باید از طریق SSH فایل .env اصلاح شود.' : 'The domain root will no longer show the panel. Keep the path safe; recovery is possible through SSH by editing .env.'),
            React.createElement("button", { className: "btn primary", disabled: panelAddrBusy, onClick: savePanelAddress }, panelAddrBusy ? 'Saving...' : (rtl ? 'ذخیره و راه‌اندازی مجدد' : 'Save & restart'))));
    const renderTelegram = () => {
        const L = (en, fa) => rtl ? fa : en;
        const tg = (key, val) => setTelegramForm(f => ({ ...f, [key]: val }));
        const card = (title, hint, ...body) => React.createElement("div", { className: "card" },
            React.createElement("div", { className: "card-head" }, React.createElement("div", null, React.createElement("h3", null, title), React.createElement("p", null, hint))),
            React.createElement("div", { className: "form-grid" }, ...body));
        const num = (key, label, max, def) => React.createElement("div", { className: "field" }, React.createElement("label", null, label), React.createElement("input", { type: "number", min: 1, max, value: telegramForm[key] || def, onChange: e => tg(key, Number(e.target.value)) }));
        const check = (key, label) => React.createElement("label", { className: "checkline full" }, React.createElement("input", { type: "checkbox", checked: !!telegramForm[key], onChange: e => tg(key, e.target.checked) }), label);
        const eventNames = { nodes_down: L('Node down', 'قطع شدن نود'), nodes_up: L('Node recovered', 'وصل شدن دوبارهٔ نود'), outbound_down: L('Outbound down', 'قطع Outbound'), outbound_up: L('Outbound up', 'وصل Outbound'), xray_crash: L('Xray core crash', 'کرش هستهٔ Xray'), cpu_high: L('CPU high', 'مصرف بالای CPU'), memory_high: L('Memory high', 'مصرف بالای حافظه') };
        return React.createElement("div", { className: "page" },
            React.createElement("h3", { style: { fontSize: 20, margin: '0 0 6px' } }, L('Telegram bot', 'ربات تلگرام')),
            React.createElement("p", { className: "small-muted", style: { marginBottom: 20 } }, L('Connect the bot, then choose what it sends: backups, reports and alerts.', 'اول ربات را وصل کنید، بعد مشخص کنید چه چیزی بفرستد: بکاپ، گزارش و هشدار.')),
            card(L('Bot connection', 'اتصال ربات'), L('The saved token is never shown again.', 'توکن ذخیره‌شده دوباره نمایش داده نمی‌شود.'),
                React.createElement("div", { className: "field full" }, React.createElement("label", null, t('token')),
                    React.createElement("input", { type: "password", value: telegramForm.token || '', placeholder: data.telegram?.token_set ? L('Token already saved — enter only to replace', 'توکن ذخیره شده؛ فقط برای تغییر وارد کنید') : '123456:ABC…', onChange: e => tg('token', e.target.value) })),
                React.createElement("div", { className: "field" }, React.createElement("label", null, t('chatId')),
                    React.createElement("input", { value: telegramForm.chat_id || '', placeholder: "-100\u2026", onChange: e => tg('chat_id', e.target.value) }))),
            card(L('Automatic backup', 'بکاپ خودکار'), data.telegram?.enabled ? t('enabledBackup') : t('disableBackup'),
                check('enabled', L('Send database backups to Telegram', 'ارسال بکاپ دیتابیس به تلگرام')),
                React.createElement("div", { className: "field" }, React.createElement("label", null, t('interval')),
                    React.createElement("select", { value: telegramForm.interval || 6, onChange: e => tg('interval', Number(e.target.value)) }, [1, 3, 6, 12, 24].map(n => React.createElement("option", { key: n, value: n }, n, " ", t('intervalHours')))))),
            card(L('Periodic report', 'گزارش دوره‌ای'), L('A summary sent on a schedule.', 'خلاصهٔ وضعیت که طبق زمان‌بندی ارسال می‌شود.'),
                check('report_enabled', L('Periodic Telegram reports', 'ارسال گزارش دوره‌ای')),
                React.createElement("div", { className: "field full" }, React.createElement("label", null, L('Report schedule', 'زمان‌بندی گزارش')),
                    React.createElement("input", { dir: "ltr", value: telegramForm.report_schedule || '@every 1h', placeholder: '@every 1h  /  0 */6 * * *', onChange: e => tg('report_schedule', e.target.value) }),
                    React.createElement("small", { className: "hint" }, L('Use @every 1h or a five-field crontab expression.', 'مثال: @every 1h یا عبارت پنج‌فیلدی crontab')))),
            card(L('Alerts', 'هشدارها'), L('Which events send a message, and when.', 'کدام رویدادها پیام بفرستند و با چه حدی.'),
                React.createElement("div", { className: "field full" }, React.createElement("label", null, L('Events', 'رویدادها')),
                    ['nodes_down', 'nodes_up', 'outbound_down', 'outbound_up', 'xray_crash', 'cpu_high', 'memory_high'].map(eventKey => React.createElement("label", { key: eventKey, className: "checkline", style: { display: 'inline-flex', margin: '8px 14px 4px 0' } },
                        React.createElement("input", { type: "checkbox", checked: !!telegramForm.events?.[eventKey], onChange: e => setTelegramForm(f => ({ ...f, events: { ...(f.events || {}), [eventKey]: e.target.checked } })) }),
                        eventNames[eventKey]))),
                num('cpu_threshold', L('CPU high (%)', 'آستانهٔ CPU (٪)'), 100, 80),
                num('memory_threshold', L('Memory high (%)', 'آستانهٔ حافظه (٪)'), 100, 80),
                num('failed_checks', L('Failed checks in a row', 'تعداد بررسی ناموفق پشت سر هم'), 20, 1)),
                React.createElement("div", { style: { display: 'flex', gap: 8, marginTop: 18, flexWrap: 'wrap' } },
                    React.createElement("button", { className: "btn primary", disabled: busy, onClick: () => run(async () => { const r = await api('/api/telegram-backup', { method: 'POST', body: JSON.stringify({ ...telegramForm, interval: Number(telegramForm.interval || 6), enabled: !!telegramForm.enabled }) }); setData(d => ({ ...d, telegram: r.settings })); setTelegramForm(f => ({ ...f, token: '', backup_password: '' })); }, t('saveSettings')) }, t('saveSettings')),
                    React.createElement("button", { className: "btn secondary", disabled: busy, onClick: () => run(() => api('/api/telegram-backup/test', { method: 'POST', body: '{}' }), t('testSend')) },
                        "\u2708 ",
                        t('testSend')),
                    React.createElement("button", { className: "btn secondary", disabled: busy, onClick: () => run(() => api('/api/telegram/test-message', { method: 'POST', body: '{}' }), rtl ? 'پیام تست در تلگرام ارسال شد ✓' : 'Test message delivered to Telegram ✓') },
                        "\u2709 ",
                        rtl ? 'تست اتصال (پیام ساده)' : 'Connection test (message)')),
            React.createElement("div", { className: "card" },
                React.createElement("div", { className: "card-head" },
                    React.createElement("div", null,
                        React.createElement("h3", null, '\u25F7 ' + L('Schedule status', 'وضعیت ارسال')),
                        React.createElement("p", null, L('Reported by the backend scheduler.', 'گزارش زمان‌بند سرور.')))),
                [[L('Status', 'وضعیت'), data.telegram?.status || 'unknown'], [L('Last success', 'آخرین ارسال موفق'), data.telegram?.last_success ? new Date(data.telegram.last_success * 1000).toLocaleString() : '—'], [L('Next run', 'ارسال بعدی'), data.telegram?.next_run ? new Date(data.telegram.next_run * 1000).toLocaleString() : '—'], [L('Last error', 'آخرین خطا'), data.telegram?.last_error || '—']].map(([k, v]) => React.createElement("div", { className: "activity-row", key: k },
                    React.createElement("span", { className: "small-muted" }, k),
                    React.createElement("span", { style: { marginInlineStart: 'auto', fontSize: 11, maxWidth: '65%', overflowWrap: 'anywhere', textAlign: 'end' } }, v)))));
    };
    const renderDomains = () => {
        const refresh = () => api('/api/domains').then(v=>setDomainRows(Array.isArray(v)?v:[])).catch(e=>notify(e.message,'error'));
        const addDomain = async () => { if(!domainForm.domain.trim()){notify(rtl?'دامنه را وارد کنید':'Enter a domain','error');return;} setBusy(true); try{await api('/api/domains',{method:'POST',body:JSON.stringify(domainForm)});setDomainForm({domain:'',panel_id:'',is_default:false});await refresh();notify(rtl?'دامنه ثبت شد':'Domain added');}catch(e){notify(e.message,'error')}finally{setBusy(false)} };
        const check = async id => {setBusy(true);try{const r=await api('/api/domains/'+id+'/check',{method:'POST',body:JSON.stringify({})});await refresh();notify(r.check?.error || (rtl?'بررسی انجام شد':'Check completed'),r.check?.error?'error':'ok')}catch(e){notify(e.message,'error')}finally{setBusy(false)}};
        const remove = async id => {if(!(await amConfirm(rtl?'دامنه حذف شود؟':'Delete this domain?', { title: ['Delete domain?', 'حذف دامنه؟'], danger: true, okText: ['Delete', 'حذف'] })))return;try{await api('/api/domains/'+id,{method:'DELETE'});await refresh();notify(rtl?'حذف شد':'Deleted')}catch(e){notify(e.message,'error')}};
        return React.createElement('div',{className:'page'},
            React.createElement('div',{className:'card'},React.createElement('div',{className:'card-head'},React.createElement('div',null,React.createElement('h3',null,settingsTab==='ssl'?'SSL':(rtl?'مدیریت دامنه‌ها':'Domains')),React.createElement('p',{className:'small-muted'},rtl?'وضعیت DNS و گواهی SSL دامنه‌های ثبت‌شده را بررسی کنید.':'Manage domains and inspect their live DNS and TLS certificate status.'))),
            React.createElement('div',{className:'form-grid'},React.createElement('div',{className:'field'},React.createElement('label',null,rtl?'دامنه':'Domain'),React.createElement('input',{value:domainForm.domain,onChange:e=>setDomainForm(v=>({...v,domain:e.target.value})),placeholder:'vpn.example.com'})),React.createElement('div',{className:'field'},React.createElement('label',null,t('panel')),React.createElement('select',{value:domainForm.panel_id,onChange:e=>setDomainForm(v=>({...v,panel_id:e.target.value}))},React.createElement('option',{value:''},rtl?'بدون پنل':'No panel'),(data.panels||[]).map(x=>React.createElement('option',{key:x.id,value:x.id},x.name)))),React.createElement('label',{className:'checkline'},React.createElement('input',{type:'checkbox',checked:domainForm.is_default,onChange:e=>setDomainForm(v=>({...v,is_default:e.target.checked}))}),rtl?'دامنه پیش‌فرض':'Default domain'),React.createElement('div',{className:'field'},React.createElement('button',{className:'btn primary',disabled:busy,onClick:addDomain},rtl?'افزودن دامنه':'Add domain')))),
            React.createElement('div',{className:'card'},React.createElement('div',{className:'card-head'},React.createElement('h3',null,rtl?'دامنه‌های ثبت‌شده':'Registered domains'),React.createElement('button',{className:'btn secondary',onClick:refresh},rtl?'بروزرسانی':'Refresh')),
            domainRows.length?React.createElement('div',{className:'table-wrap'},React.createElement('table',null,React.createElement('thead',null,React.createElement('tr',null,...[rtl?'دامنه':'Domain',rtl?'پنل':'Panel','DNS','SSL',rtl?'انقضا':'Expiry',rtl?'عملیات':'Actions'].map(x=>React.createElement('th',{key:x},x)))),React.createElement('tbody',null,domainRows.map(d=>React.createElement('tr',{key:d.id},React.createElement('td',null,React.createElement('strong',null,d.domain),d.is_default?React.createElement('small',{className:'small-muted'},' · Default'):null),React.createElement('td',null,(data.panels||[]).find(x=>String(x.id)===String(d.panel_id))?.name||'—'),React.createElement('td',null,React.createElement('span',{className:'domain-status'},d.dns_ok?'✓ DNS':'DNS —')),React.createElement('td',null,React.createElement('span',{className:'domain-status'},d.ssl_ok?'✓ SSL':'SSL —')),React.createElement('td',null,d.ssl_expiry?new Date(d.ssl_expiry*1000).toLocaleDateString():'—'),React.createElement('td',null,React.createElement('button',{className:'btn secondary',disabled:busy,onClick:()=>check(d.id)},rtl?'بررسی':'Check'),React.createElement('button',{className:'btn danger',style:{marginInlineStart:6},onClick:()=>remove(d.id)},rtl?'حذف':'Delete'))))))):React.createElement('p',{className:'small-muted'},rtl?'هنوز دامنه‌ای ثبت نشده است.':'No domains have been registered yet.')));
    };
    const TC_ICONS = {
        sun:[{t:'circle',a:{cx:12,cy:12,r:4}},'M12 2v2','M12 20v2','M4.93 4.93l1.41 1.41','M17.66 17.66l1.41 1.41','M2 12h2','M20 12h2','M6.34 17.66l-1.41 1.41','M19.07 4.93l-1.41 1.41'],
        moon:['M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z'],
        monitor:[{t:'rect',a:{x:2,y:3,width:20,height:14,rx:2}},'M8 21h8','M12 17v4'],
        sunmoon:['M12 8a2.83 2.83 0 0 0 4 4 4 4 0 1 1-4-4','M12 2v2','M12 20v2','m4.9 4.9 1.4 1.4','m17.7 17.7 1.4 1.4','M2 12h2','M20 12h2','m6.3 17.7-1.4 1.4','m19.1 4.9-1.4 1.4'],
        brush:['m9.06 11.9 8.07-8.06a2.85 2.85 0 1 1 4.03 4.03l-8.06 8.08','M7.07 14.94c-1.66 0-3 1.35-3 3.02 0 1.33-2.5 1.52-2 2.02 1.08 1.1 2.49 2.02 4 2.02 2.2 0 4-1.8 4-4.04a3.01 3.01 0 0 0-3-3.02z'],
        swatch:['M11 17a4 4 0 0 1-8 0V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2Z','M16.7 13H19a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2H7','M7 17h.01','m11 8 2.3-2.3a2.4 2.4 0 0 1 3.404.004L18.6 7.6a2.4 2.4 0 0 1 .026 3.434L9.9 19.8'],
        palette:[{t:'circle',a:{cx:13.5,cy:6.5,r:.5}},{t:'circle',a:{cx:17.5,cy:10.5,r:.5}},{t:'circle',a:{cx:8.5,cy:7.5,r:.5}},{t:'circle',a:{cx:6.5,cy:12.5,r:.5}},'M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z'],
        check:['M20 6 9 17l-5-5'],
        sliders:['M4 21v-7','M4 10V3','M12 21v-9','M12 8V3','M20 21v-5','M20 12V3','M1 14h6','M9 8h6','M17 16h6']
    };
    const TcIcon = (name, cls) => React.createElement('svg', { className: cls, viewBox: '0 0 24 24', width: 16, height: 16, fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true },
        (TC_ICONS[name] || []).map((d, i) => typeof d === 'string' ? React.createElement('path', { key: i, d }) : React.createElement(d.t, Object.assign({ key: i }, d.a))));
    const renderGeneralSettings = () => {
        const sec = (icon, title, desc, body) => React.createElement('section', { className: 'tc-sec' }, React.createElement('h4', null, TcIcon(icon), title), React.createElement('p', null, desc), body);
        const pill = (cur, set, id, label, color) => React.createElement('button', { key: id, type: 'button', role: 'radio', 'aria-checked': cur === id, className: 'tc-pill' + (cur === id ? ' on' : ''), onClick: () => set(id) }, React.createElement('i', { className: 'tc-dot', style: { background: color } }), label);
        const BASES = [['default','Default','#4f6d8c'],['zinc','Zinc','#71717a'],['slate','Slate','#64748b'],['stone','Stone','#78716c'],['gray','Gray','#6b7280'],['mauve','Mauve','#8b7d9a'],['olive','Olive','#7d8a6f'],['mist','Mist','#6b8a9a']];
        const ACCENTS = [['default','Default','#64748b'],['inverse','Inverse',resolvedMode === 'light' ? '#18181b' : '#ffffff'],['red','Red','#dc2626'],['rose','Rose','#e11d48'],['pink','Pink','#e836a6'],['orange','Orange','#ea580c'],['amber','Amber','#f59e0b'],['yellow','Yellow','#facc15'],['green','Green','#22c55e'],['teal','Teal','#14b8a6'],['cyan','Cyan','#07cbed'],['blue','Blue','#3b82f6'],['indigo','Indigo','#5162f5'],['violet','Violet','#6d28d9']];
        const STYLES = [['vega','Vega','Classic look and balanced spacing.'],['nova','Nova','Compact padding for dense layouts.'],['maia','Maia','Soft, rounded, and more spacious.'],['lyra','Lyra','Boxy and sharp, with square corners.'],['mobile','Mobile Black','Black theme · minimal effects · optimized for phones.']];
        const RADII = [['none','None',0,0],['small','Small',6,4],['medium','Medium',10,'50%'],['large','Large',14,'50%'],['xl','Extra large',20,'50%']];
        const MODES = [['light',rtl?'سفید':'White','sun'],['dark',rtl?'مشکی':'Black','moon']];
        const L = (en, fa) => rtl ? fa : en;
        return React.createElement('div', { className: 'tc' },
            sec('sliders', L('Language & layout', 'زبان و چیدمان'), L('Saved in this browser and applied immediately.', 'در همین مرورگر ذخیره و فوراً اعمال می‌شود.'),
                React.createElement('div', { className: 'tc-prefs' },
                    React.createElement('div', { className: 'field' }, React.createElement('label', null, t('language')),
                        React.createElement('select', { value: lang, onChange: e => setLang(e.target.value) }, React.createElement('option', { value: 'fa' }, '\u0641\u0627\u0631\u0633\u06CC \u00B7 Persian'), React.createElement('option', { value: 'en' }, 'English'))),
                    React.createElement('label', { className: 'checkline full' }, React.createElement('input', { type: 'checkbox', checked: compact, onChange: e => setCompact(e.target.checked) }), L('Compact table layout', 'حالت فشرده جدول‌ها')))),
            sec('sunmoon', L('Mode', 'حالت نمایش'), L('Choose how the interface should appear.', 'پنل روشن باشد یا تیره.'),
                React.createElement('div', { className: 'tc-seg', role: 'radiogroup', 'aria-label': 'Mode' }, MODES.map(([v, l, ic]) => React.createElement('button', { key: v, type: 'button', role: 'radio', 'aria-checked': themeMode === v, className: themeMode === v ? 'on' : '', onClick: () => setThemeMode(v) }, TcIcon(ic), l)))),
            sec('brush', L('Style', 'سبک'), L('Overall layout feel.', 'حس کلی چیدمان پنل.'),
                React.createElement('div', { className: 'tc-cards c4', role: 'radiogroup', 'aria-label': 'Style' }, STYLES.map(([v, l, d]) => React.createElement('button', { key: v, type: 'button', role: 'radio', 'aria-checked': themeStyle === v, className: 'tc-card tc-style' + (themeStyle === v ? ' on' : ''), onClick: () => setThemeStyle(v) }, React.createElement('strong', null, l), React.createElement('small', null, d), themeStyle === v ? TcIcon('check', 'tc-check') : null)))),
            sec('swatch', L('Base color', 'رنگ پایه'), L('Neutral foundation for backgrounds, borders, and muted surfaces.', 'رنگ خنثای پس‌زمینه و کادرها.'),
                React.createElement('div', { className: 'tc-pills', role: 'radiogroup', 'aria-label': 'Base color' }, BASES.map(([v, l, c]) => pill(baseColor, setBaseColor, v, l, c)))),
            sec('palette', rtl ? 'رنگ دکمه‌ها' : 'Button color', rtl ? 'رنگ دکمه‌ها و تاکیدها را انتخاب کنید.' : 'Primary accent layered on top of the base color.',
                React.createElement('div', { className: 'tc-pills', role: 'radiogroup', 'aria-label': 'Theme' }, ACCENTS.map(([v, l, c]) => pill(customAccent ? '' : accent, v2 => { setAccent(v2); setCustomAccent(''); }, v, l, c)), React.createElement('label', { className: 'tc-pill amp-color-pick' + (customAccent ? ' on' : ''), title: rtl ? 'انتخاب رنگ دلخواه' : 'Custom color' }, React.createElement('input', { type: 'color', value: customAccent || '#ea580c', onChange: e => setCustomAccent(e.target.value) }), rtl ? 'رنگ دلخواه' : 'Custom'))),
            sec('brush', L('Corner radius', 'گردی گوشه‌ها'), L('Adjust the roundness of UI elements.', 'میزان گرد بودن گوشهٔ اجزای پنل.'),
                React.createElement('div', { className: 'tc-cards c5', role: 'radiogroup', 'aria-label': 'Border radius' }, RADII.map(([v, l, tr, ir]) => React.createElement('button', { key: v, type: 'button', role: 'radio', 'aria-checked': radius === v, className: 'tc-card tc-rad' + (radius === v ? ' on' : ''), onClick: () => setRadius(v) }, React.createElement('span', { className: 'tc-tile', style: { borderRadius: tr } }, React.createElement('i', { style: { borderRadius: ir } })), l)))),
            sec('brush', L('Effects & motion', 'افکت و حرکت'), L('Background, animations, card style and status colors.', 'پس‌زمینه، انیمیشن، استایل کارت و رنگ وضعیت‌ها.'),
                React.createElement('div', { className: 'tc-prefs' },
                    React.createElement('div', { className: 'field' }, React.createElement('label', null, t('background')),
                        React.createElement('select', { value: bg, onChange: e => setBg(e.target.value) },
                            React.createElement('option', { value: 'aurora' }, t('bgAurora')), React.createElement('option', { value: 'mesh' }, t('bgMesh')), React.createElement('option', { value: 'stars' }, t('bgStars')), React.createElement('option', { value: 'grid' }, t('bgGrid')), React.createElement('option', { value: 'orbs' }, 'Orbs'), React.createElement('option', { value: 'waves' }, 'Waves'), React.createElement('option', { value: 'off' }, t('bgOff')))),
                    React.createElement('div', { className: 'field full' }, React.createElement('label', null, t('effects') + ' \u00B7 ' + intensity + '%'), React.createElement('input', { className: 'range', type: 'range', min: '0', max: '100', value: intensity, onChange: e => setIntensity(Number(e.target.value)) })),
                    React.createElement('label', { className: 'checkline' }, React.createElement('input', { type: 'checkbox', checked: animations, onChange: e => setAnimations(e.target.checked) }), t('animations')),
                    React.createElement('label', { className: 'checkline' }, React.createElement('input', { type: 'checkbox', checked: reduced, onChange: e => setReduced(e.target.checked) }), t('reduced')),
                    React.createElement('div', { className: 'field full' }, React.createElement('label', null, 'Card style'), React.createElement('div', { className: 'tc-pills', role: 'radiogroup', 'aria-label': 'Card style' }, [['glass', 'Glass', '#38bdf8'], ['solid', 'Solid', '#94a3b8'], ['neon', 'Neon', '#e879f9']].map(([v, l, c]) => pill(fxCard, setFxCard, v, l, c)))),
                    React.createElement('div', { className: 'field full' }, React.createElement('label', null, 'Glow \u00B7 ' + fxGlow + '%'), React.createElement('input', { className: 'range', type: 'range', min: '0', max: '100', value: fxGlow, onChange: e => setFxGlow(Number(e.target.value)) })),
                    React.createElement('label', { className: 'checkline' }, React.createElement('input', { type: 'checkbox', checked: fxBeam, onChange: e => setFxBeam(e.target.checked) }), 'Animated border beam'),
                    React.createElement('label', { className: 'checkline' }, React.createElement('input', { type: 'checkbox', checked: fxSpot, onChange: e => setFxSpot(e.target.checked) }), 'Cursor spotlight on cards'),
                    React.createElement('div', { className: 'field full' }, React.createElement('label', null, 'Status colors'),
                        React.createElement('div', { className: 'fx-status-pick' }, [['online', 'Online', '#12e3a0'], ['active', 'Active', '#4f9bff'], ['soon', 'Expiring soon', '#ffb52e'], ['expired', 'Expired', '#ff4f6d']].map(([k, l, d]) => React.createElement('label', { key: k, className: 'fx-sp' }, React.createElement('input', { type: 'color', value: fxSt[k] || d, onChange: e => setFxSt(v => ({ ...v, [k]: e.target.value })) }), l))),
                        React.createElement('button', { type: 'button', className: 'btn secondary', onClick: () => setFxSt({}) }, 'Reset status colors')))));
    };
    const renderSubscriptionSettings = () => {
        const upd = (k, v) => setSubForm(f => ({ ...f, [k]: v }));
        const normPath = p => { let x = String(p || '').trim() || '/s/'; if (!x.startsWith('/')) x = '/' + x; if (!x.endsWith('/')) x += '/'; return x; };
        const preview = (() => {
            const dom = String(subForm.domain || '').trim().replace(/^https?:\/\//i, '').split('/')[0];
            const port = Number(subForm.port) || 0, def = subForm.scheme === 'http' ? 80 : 443;
            const host = dom ? (subForm.scheme + '://' + dom + (port && port !== def ? ':' + port : '')) : (rtl ? '(دامنه اصلی پنل)' : '(panel public URL)');
            return host + normPath(subForm.path) + 'SUB_ID';
        })();
        const save = async () => {
            setBusy(true);
            try {
                const r = await api('/api/sub-settings', { method: 'POST', body: JSON.stringify({ domain: subForm.domain, scheme: subForm.scheme, port: subForm.port, path: subForm.path, title: subForm.title, announce: subForm.announce, encode: !!subForm.encode, remark_model: subForm.remark_model, remark_template: subForm.remark_template, show_identity: !!subForm.show_identity, dummy_node: !!subForm.dummy_node, month_end: !!subForm.month_end, expired_template: subForm.expired_template, depleted_template: subForm.depleted_template, update_interval: subForm.update_interval, rate_limit: !!subForm.rate_limit, rate_per_min: subForm.rate_per_min, external_ua: subForm.external_ua, trusted_proxies: subForm.trusted_proxies, timezone: subForm.timezone, brand: subForm.brand, support_url: subForm.support_url, telegram_url: subForm.telegram_url, footer: subForm.footer, show_qr: subForm.show_qr !== false, palette: subForm.palette || 'default' }) });
                setSubForm(f => ({ ...f, ...r.settings, port: r.settings.port || '' }));
                notify(r.settings.ssl && r.settings.ssl.status === 'running' ? (rtl ? 'ذخیره شد؛ دریافت SSL و تایید دامنه شروع شد' : 'Saved — SSL setup and verification started') : (rtl ? 'تنظیمات سابسکریپشن ذخیره شد' : 'Subscription settings saved'));
                loadClients && loadClients();
            } catch (e) { notify(e.message || 'Save failed', 'error'); }
            finally { setBusy(false); }
        };
        const ssl = subForm.ssl || { status: 'none', steps: [] }, running = ssl.status === 'running';
        const act = async (url, okMsg) => {
            setBusy(true);
            try { const r = await api(url, { method: 'POST', body: JSON.stringify({}) }); setSubForm(f => ({ ...f, ...r.settings, port: r.settings.port || '' })); notify(okMsg); }
            catch (e) { notify(e.message || 'Failed', 'error'); }
            finally { setBusy(false); }
        };
        const mono = { fontFamily: 'ui-monospace,Menlo,Consolas,monospace', fontSize: 11, direction: 'ltr', textAlign: 'left', overflowWrap: 'anywhere', whiteSpace: 'pre-wrap' };
        const statusBlock = () => {
            const rows = [];
            if (subForm.domain && ssl.status !== 'none') {
                const col = ssl.status === 'ok' ? 'var(--success)' : ssl.status === 'rejected' ? 'var(--danger)' : 'var(--muted)';
                const label = ssl.status === 'ok' ? (rtl ? '✓ تایید شد — لینک‌ها با این دامنه ساخته می‌شوند' : '✓ Verified — links use this domain')
                    : ssl.status === 'rejected' ? (rtl ? '✗ رد شد — این دامنه برای لینک‌ها استفاده نمی‌شود' : '✗ Rejected — this domain is not used for links')
                    : (rtl ? '⏳ در حال راه‌اندازی nginx و دریافت SSL (ممکن است تا ۲ دقیقه طول بکشد)…' : '⏳ Setting up nginx and SSL (can take up to 2 minutes)…');
                rows.push(React.createElement('div', { key: 'ssl', style: { padding: '12px 14px', border: '1px solid var(--line)', borderInlineStart: '3px solid ' + col, borderRadius: 12, marginTop: 14 } },
                    React.createElement('strong', { style: { color: col, fontSize: 12 } }, label),
                    ssl.expiry ? React.createElement('div', { className: 'small-muted', style: { marginTop: 4 } }, (rtl ? 'انقضای SSL: ' : 'SSL expires: ') + new Date(ssl.expiry * 1000).toLocaleDateString()) : null,
                    ssl.error ? React.createElement('div', { style: { ...mono, color: 'var(--danger)', marginTop: 8 } }, ssl.error) : null,
                    (ssl.steps || []).length ? React.createElement('div', { style: { marginTop: 8, display: 'grid', gap: 3 } }, ssl.steps.map((st, i) => React.createElement('div', { key: i, style: mono }, (st.ok ? '✓ ' : '✗ ') + st.step + (st.msg ? ' — ' + st.msg : '')))) : null));
            }
            if (subForm.example) rows.push(React.createElement('div', { key: 'cur', className: 'small-muted', style: { marginTop: 10 } }, (rtl ? 'لینکی که الان برای مشتری‌ها ساخته می‌شود: ' : 'Link currently given to customers: '), React.createElement('span', { style: mono }, subForm.example)));
            const sy = subForm.sync;
            if (sy && (sy.status === 'running' || (sy.results || []).length)) rows.push(React.createElement('div', { key: 'sync', style: { padding: '12px 14px', border: '1px solid var(--line)', borderRadius: 12, marginTop: 12 } },
                React.createElement('strong', { style: { fontSize: 12 } }, sy.status === 'running' ? (rtl ? '⏳ در حال ارسال Title/Announce به پنل‌های 3x-ui…' : '⏳ Sending Title/Announce to 3x-ui panels…') : (rtl ? 'نتیجه ارسال Title/Announce به 3x-ui' : 'Title/Announce delivery to 3x-ui')),
                (sy.results || []).map((r, i) => React.createElement('div', { key: i, style: { ...mono, marginTop: 6, color: r.ok ? 'var(--success)' : 'var(--danger)' } }, (r.ok ? '✓ ' : '✗ ') + r.panel + ' — ' + r.msg))));
            return rows;
        };
        const tokens = ['{{EMAIL}}', '{{ID}}', '{{SHORT_ID}}', '{{SUB_ID}}', '{{TELEGRAM_ID}}'];
        const tokHint = rtl ? 'پشتیبانی از توکن‌های هویت کلاینت: ' : 'Supports client identity tokens: ';
        const iso = t => typeof t === 'string' ? t.replace(/\{\{[A-Z_]+\}\}/g, m => '\u2066' + m + '\u2069') : t;
        const field = (label, node, hint, full) => React.createElement('div', { className: 'field' + (full ? ' full' : '') }, React.createElement('label', null, label), node, hint ? React.createElement('small', { className: 'hint' }, iso(hint)) : null);
        const L = (en, fa) => rtl ? fa : en;
        const pv = subForm.preview || {};
        const tplTokens = ['{{INBOUND}}', '{{EMAIL}}', '{{USERNAME}}', '{{TRAFFIC_LEFT}}', '{{TRAFFIC_USED}}', '{{TRAFFIC_TOTAL}}', '{{DAYS_LEFT}}', '{{EXPIRE_DATE}}', '{{SUB_ID}}'];
        const insertToken = (key, id, tok) => {
            const el = document.getElementById(id), cur = String(subForm[key] || '');
            const a = el && el.selectionStart != null ? el.selectionStart : cur.length, b = el && el.selectionEnd != null ? el.selectionEnd : cur.length;
            upd(key, cur.slice(0, a) + tok + cur.slice(b));
            setTimeout(() => { const e2 = document.getElementById(id); if (e2) { e2.focus(); const pos = a + tok.length; try { e2.setSelectionRange(pos, pos); } catch (e) { } } }, 0);
        };
        const tokenBar = (key, id) => React.createElement('div', { style: { display: 'flex', flexWrap: 'wrap', gap: 5, marginTop: 2 } },
            tplTokens.map(tk => React.createElement('button', { key: tk, type: 'button', className: 'btn secondary', title: L('Insert at cursor', 'درج در محل نشانگر'), onClick: () => insertToken(key, id, tk), style: { padding: '3px 8px', minHeight: 0, fontSize: 10, fontFamily: 'ui-monospace,Menlo,Consolas,monospace', direction: 'ltr' } }, tk)));
        const previewLine = (label, text) => React.createElement('div', { className: 'small-muted', style: { marginTop: 4, display: 'flex', gap: 8, alignItems: 'baseline', flexWrap: 'wrap' } }, React.createElement('span', null, label + ':'),
            React.createElement('bdi', { style: { ...mono, display: 'inline-block', unicodeBidi: 'isolate', whiteSpace: 'pre-wrap', color: 'var(--text)', padding: '3px 8px', borderRadius: 8, background: 'var(--surface)', border: '1px solid var(--line)' } }, text || '—'));
        const chk = (key, title, hint) => React.createElement('label', { className: 'checkline field full', style: { display: 'flex', flexDirection: 'row', alignItems: 'flex-start', gap: 10 } },
            React.createElement('input', { type: 'checkbox', checked: !!subForm[key], onChange: e => upd(key, e.target.checked) }),
            React.createElement('span', null, React.createElement('strong', null, title), React.createElement('small', { className: 'hint', style: { display: 'block', marginTop: 3 } }, iso(hint))));
        const heading = (title, hint) => React.createElement('div', { className: 'field full', style: { borderTop: '1px solid var(--line)', paddingTop: 14, marginTop: 6 } },
            React.createElement('strong', { style: { fontSize: 13 } }, title), hint ? React.createElement('small', { className: 'hint' }, hint) : null);
        const model = String(subForm.remark_model || '-ieo'), mSep = model.charAt(0) || '-', mOrder = model.slice(1);
        const seps = ['-', '_', '@', ':', '.', '|', ' '];
        const zones = ['UTC', 'Asia/Tehran', 'Asia/Dubai', 'Asia/Istanbul', 'Europe/Berlin', 'Europe/London', 'Europe/Moscow', 'America/New_York'];
        const extraFields = [
            { tab: 'app' },
            heading(L('Output format', 'قالب خروجی ساب'), L('How the content of the subscription link looks to VPN clients.', 'محتوای لینک ساب در برنامه VPN مشتری چه شکلی باشد.')),
            chk('encode', L('Encode', 'کدگذاری Base64'), L('The returned content of subscription service will be Base64 encoded.', 'محتوای برگشتی سرویس ساب به‌صورت Base64 کد می‌شود. (در آدرس می‌توانید ?plain=1 یا ?b64=1 برای همان لحظه بدهید.)')),
            field(L('Remark Model', 'مدل نام کانفیگ'),
                React.createElement('div', { style: { display: 'flex', gap: 8 } },
                    React.createElement('select', { value: mSep, onChange: e => upd('remark_model', e.target.value + mOrder), style: { maxWidth: 120 }, 'aria-label': L('Separator', 'جداکننده') }, seps.map(c => React.createElement('option', { key: c, value: c }, c === ' ' ? L('(space)', '(فاصله)') : c))),
                    React.createElement('input', { value: mOrder, maxLength: 3, onChange: e => upd('remark_model', mSep + e.target.value.toLowerCase().replace(/[^ieo]/g, '')), placeholder: 'ieo', dir: 'ltr' })),
                L('Order of the parts of a config name: i = inbound remark, e = client email, o = other. Only used when the Remark Template below is empty.', 'ترتیب بخش‌های نام کانفیگ: i = نام اینباند، e = ایمیل کلاینت، o = سایر. فقط وقتی «Remark Template» خالی باشد استفاده می‌شود.') + ' ' + L('Result', 'نتیجه') + ': ' + (pv.model || '—'), true),
            field(L('Remark Template', 'قالب نام کانفیگ'),
                React.createElement('div', { style: { display: 'grid', gap: 8 } },
                    React.createElement('input', { id: 'sub-remark-tpl', value: subForm.remark_template || '', onChange: e => upd('remark_template', e.target.value), placeholder: '{{INBOUND}}-{{EMAIL}}|📊{{TRAFFIC_LEFT}}|⏳{{DAYS_LEFT}}D', dir: 'auto' }),
                    tokenBar('remark_template', 'sub-remark-tpl'),
                    previewLine(L('Preview', 'پیش‌نمایش'), subForm.remark_template ? pv.remark : ''),
                    subForm.remark_template && !subForm.show_identity ? previewLine(L('Other links', 'لینک‌های بعدی'), pv.remark_other) : null,
                    subForm.remark_template ? null : React.createElement('div', null, React.createElement('button', { type: 'button', className: 'btn secondary', style: { padding: '4px 10px', minHeight: 0, fontSize: 11 }, onClick: () => upd('remark_template', '{{INBOUND}}-{{EMAIL}}|📊{{TRAFFIC_LEFT}}|⏳{{DAYS_LEFT}}D') }, L('Use example', 'استفاده از نمونه')))),
                L('When set, this replaces the remark model for every subscription link — write your own format with the variable tokens (use the buttons to insert them). Leave empty to use the model above. Text between | signs disappears together with its separator when its values are empty.', 'اگر پر باشد، جای مدل ریمارک را برای همهٔ لینک‌های ساب می‌گیرد؛ قالب دلخواه را با توکن‌ها بنویسید (با دکمه‌ها درج کنید). خالی = استفاده از مدل بالا. بخشی که بین دو | است و مقدارش خالی شود، همراه جداکننده‌اش حذف می‌شود. توکن‌های مصرف فقط روی لینک اول می‌آیند.'), true),
            chk('show_identity', L('Show identity on every link', 'نمایش هویت روی همهٔ لینک‌ها'), L('When enabled, {{EMAIL}} and {{USERNAME}} stay on every subscription-body remark. Usage tokens still appear on the first link only.', 'اگر روشن باشد، {{EMAIL}} و {{USERNAME}} روی ریمارک همهٔ لینک‌های ساب می‌مانند. توکن‌های مصرف همچنان فقط روی لینک اول هستند.')),
            chk('dummy_node', L('Separate Info Config / Dummy Node', 'کانفیگ اطلاعات جدا / نود Dummy'), L('When enabled, remarks and remaining traffic/days are served as a separate dummy SOCKS config at the top, and expired/depleted subscriptions return only the status config.', 'اگر روشن باشد، ریمارک و حجم/روز باقی‌مانده به‌صورت یک کانفیگ SOCKS ساختگی جدا در بالای لیست می‌آید، و ساب منقضی‌شده یا اتمام‌حجم فقط همان کانفیگ وضعیت را برمی‌گرداند.') + (subForm.dummy_node ? ' ' + L('Info config', 'کانفیگ اطلاعات') + ': ' + (pv.dummy || '—') : '')),
            chk('month_end', L('Month-end subscription expiry display', 'نمایش انقضای ساب در آخر ماه'), L('Default off. For clients renewing on day 1 with a midnight cutoff in the panel timezone, report the previous month\u2019s last second in subscription expiry headers. Actual cutoff and renewals are unchanged. Clients use their own timezone and may consider the subscription expired one second early.', 'پیش‌فرض خاموش. برای کلاینت‌هایی که روز اول ماه و ساعت ۰۰:۰۰ (به وقت منطقهٔ زمانی پنل) تمدید می‌شوند، در هدر انقضای ساب «آخرین ثانیهٔ ماه قبل» اعلام می‌شود. زمان واقعی قطع و تمدید تغییری نمی‌کند. برنامه‌ها با منطقهٔ زمانی خودشان حساب می‌کنند و ممکن است ساب را یک ثانیه زودتر منقضی بدانند.')),
            field(L('Expired Template', 'قالب اشتراک منقضی'),
                React.createElement('div', { style: { display: 'grid', gap: 8 } },
                    React.createElement('input', { id: 'sub-expired-tpl', value: subForm.expired_template || '', onChange: e => upd('expired_template', e.target.value), placeholder: (subForm.defaults || {}).expired_template || '⛔ {{EMAIL}} | Expired: {{EXPIRE_DATE}}', dir: 'auto' }),
                    tokenBar('expired_template', 'sub-expired-tpl'), previewLine(L('Preview', 'پیش‌نمایش'), pv.expired)),
                L('Template for the dummy config when the subscriber account has expired.', 'قالب کانفیگ ساختگی وقتی اشتراک مشتری منقضی شده است (نیاز به روشن بودن نود Dummy).'), true),
            field(L('Traffic Depleted Template', 'قالب اتمام حجم'),
                React.createElement('div', { style: { display: 'grid', gap: 8 } },
                    React.createElement('input', { id: 'sub-depleted-tpl', value: subForm.depleted_template || '', onChange: e => upd('depleted_template', e.target.value), placeholder: (subForm.defaults || {}).depleted_template || '🚫 {{EMAIL}} | Traffic Depleted | {{TRAFFIC_USED}}/{{TRAFFIC_TOTAL}}', dir: 'auto' }),
                    tokenBar('depleted_template', 'sub-depleted-tpl'), previewLine(L('Preview', 'پیش‌نمایش'), pv.depleted)),
                L('Template for the dummy config when subscriber traffic quota is exhausted.', 'قالب کانفیگ ساختگی وقتی حجم مشتری تمام شده است (نیاز به روشن بودن نود Dummy).'), true),
            subForm.previewError ? React.createElement('div', { key: 'perr', className: 'field full', style: { ...mono, color: 'var(--danger)' } }, subForm.previewError) : null,
            { tab: 'advanced' },
            heading(L('Client apps & limits', 'برنامه‌های مشتری و محدودیت‌ها')),
            field(L('Update Intervals', 'فاصلهٔ به‌روزرسانی (ساعت)'),
                React.createElement('input', { type: 'number', min: 1, max: 720, value: subForm.update_interval ?? '', onChange: e => upd('update_interval', e.target.value), placeholder: '12', dir: 'ltr' }),
                L('The update intervals of the subscription URL in the client apps. (unit: hour) Default: 12.', 'هر چند ساعت یک‌بار برنامهٔ مشتری لینک ساب را به‌روز کند (هدر Profile-Update-Interval). پیش‌فرض: ۱۲.')),
            field(L('External subscription User-Agent', 'User-Agent ساب خارجی'),
                React.createElement('input', { value: subForm.external_ua || '', onChange: e => upd('external_ua', e.target.value), placeholder: (subForm.defaults || {}).external_ua || 'v2rayNG/1.8.5', dir: 'ltr' }),
                L('User-Agent header sent when the panel fetches a client external subscription URL. Leave blank to use the default (v2rayNG/1.8.5). Some providers reject unknown clients.', 'هدر User-Agent که پنل هنگام دریافت لینک ساب خارجی (ساب 3x-ui) می‌فرستد. خالی = پیش‌فرض (v2rayNG/1.8.5). بعضی سرویس‌دهنده‌ها کلاینت ناشناس را رد می‌کنند.')),
            chk('rate_limit', L('Subscription rate limit', 'محدودیت تعداد درخواست ساب'), L('Limit how often each client IP may fetch subscription URLs. Requests over the limit get HTTP 429 with a Retry-After hint. Trusted proxy CIDRs (General settings) decide which address a client is counted by.', 'تعداد دفعاتی که هر IP می‌تواند لینک ساب را بگیرد محدود می‌شود. درخواست اضافه HTTP 429 همراه Retry-After می‌گیرد. «Trusted proxy CIDRs» (پایین) مشخص می‌کند هر کاربر با کدام IP شمرده شود.')),
            field(L('Requests per minute', 'تعداد درخواست در دقیقه'),
                React.createElement('input', { type: 'number', min: 1, max: 100000, value: subForm.rate_per_min ?? '', onChange: e => upd('rate_per_min', e.target.value), placeholder: '60', disabled: !subForm.rate_limit, dir: 'ltr' }),
                L('The maximum number of subscription fetches per client IP and minute while the rate limit is on. Default: 60.', 'حداکثر تعداد دریافت ساب برای هر IP در هر دقیقه، وقتی محدودیت روشن است. پیش‌فرض: ۶۰.')),
            heading(L('General', 'عمومی (مشترک با کل پنل)')),
            field(L('Trusted proxy CIDRs', 'پروکسی‌های مورد اعتماد'),
                React.createElement('textarea', { rows: 3, value: subForm.trusted_proxies || '', onChange: e => upd('trusted_proxies', e.target.value), placeholder: '173.245.48.0/20\n2400:cb00::/32', dir: 'ltr' }),
                L('Reverse proxies / CDNs (one CIDR per line) whose X-Forwarded-For header is believed. Loopback (the local Nginx) is always trusted. Needed behind Cloudflare, otherwise every user is counted as the CDN address.', 'پراکسی/CDNهایی (هر خط یک CIDR) که هدر X-Forwarded-For‌شان معتبر شمرده می‌شود. loopback (همان Nginx روی سرور) همیشه مورد اعتماد است. پشت Cloudflare لازم است، وگرنه همهٔ کاربران با IP خود CDN شمرده می‌شوند.'), true),
            field(L('Panel timezone', 'منطقهٔ زمانی پنل'),
                React.createElement('div', null, React.createElement('input', { list: 'sub-tz-list', value: subForm.timezone || '', onChange: e => upd('timezone', e.target.value.trim()), placeholder: subForm.tz_effective || 'Asia/Tehran', dir: 'ltr' }),
                    React.createElement('datalist', { id: 'sub-tz-list' }, zones.map(z => React.createElement('option', { key: z, value: z })))),
                L('IANA name, e.g. Asia/Tehran. Used for dates in the templates and for the month-end expiry. Empty = server timezone', 'نام IANA مثل Asia/Tehran؛ برای تاریخ داخل قالب‌ها و انقضای آخر ماه. خالی = منطقهٔ زمانی سرور') + ' (' + (subForm.tz_effective || '—') + ').')
        ].filter(Boolean);
        return React.createElement('div', { className: 'card' },
            React.createElement('div', { className: 'card-head' }, React.createElement('div', null,
                React.createElement('h3', null, rtl ? 'سابسکریپشن' : 'Subscription'),
                React.createElement('p', { className: 'small-muted' }, rtl ? 'دامنه، پورت و مسیر لینک اشتراک مشتری‌ها و متن‌هایی که در برنامه VPN نمایش داده می‌شود.' : 'Domain, port and path of customer subscription links, plus the texts shown inside the VPN client.'))),
            React.createElement(window.SubSettingsLayout.SubSettingsTabs, { rtl, status: statusBlock(), items: [
            { tab: 'link' },
                field(rtl ? 'دامنه سابسکریپشن' : 'Subscription Domain',
                    React.createElement('input', { value: subForm.domain || '', onChange: e => upd('domain', e.target.value), placeholder: 'sub.example.com', dir: 'ltr' }),
                    rtl ? 'بعد از ذخیره، خود پنل روی سرور nginx و گواهی SSL (Let\u2019s Encrypt) این دامنه را می‌سازد و آن را تایید یا رد می‌کند. DNS باید به IP همین سرور اشاره کند و پورت ۸۰ باز باشد. اگر خالی باشد آدرس اصلی پنل استفاده می‌شود.' : 'After saving, the panel sets up nginx and a Let\u2019s Encrypt certificate for this domain on the server, then accepts or rejects it. DNS must point to this server and port 80 must be open. If empty, the panel public URL is used.'),
                field(rtl ? 'پروتکل' : 'Protocol',
                    React.createElement('select', { value: subForm.scheme || 'https', onChange: e => upd('scheme', e.target.value) }, React.createElement('option', { value: 'https' }, 'HTTPS'), React.createElement('option', { value: 'http' }, 'HTTP'))),
                field(L('Listen Port', 'پورت'),
                    React.createElement('input', { type: 'number', min: 1, max: 65535, value: subForm.port || '', onChange: e => upd('port', e.target.value), placeholder: rtl ? 'پیش‌فرض' : 'Default', dir: 'ltr' }),
                    rtl ? 'شماره پورت سرویس ساب (باید پورت آزاد باشد). از همین پورت برای ساخت لینک/QR داخل پنل استفاده می‌شود. اگر خالی باشد پورت پیش‌فرض (۴۴۳ / ۸۰) در لینک نمی‌آید.' : 'The port number for the subscription service (must be an unused port). Also used to build the subscription link/QR shown in the panel. Leave empty for the default port.'),
                field(L('URI Path', 'مسیر'),
                    React.createElement('input', { value: subForm.path || '', onChange: e => upd('path', e.target.value), placeholder: '/s/', dir: 'ltr' }),
                    rtl ? 'مسیر سرویس ساب؛ با «/» شروع و با «/» تمام می‌شود (مثلاً /sub/). مسیر قبلی /s/ همیشه هم کار می‌کند.' : "The URI path for the subscription service. (begins with '/' and concludes with '/'). The legacy /s/ path keeps working."),
                field(rtl ? 'پیش‌نمایش لینک' : 'Link preview',
                    React.createElement('input', { readOnly: true, value: preview, dir: 'ltr', onClick: e => e.target.select() }), null, true),
                { tab: 'app' },
                field(L('Subscription Title', 'عنوان اشتراک'),
                    React.createElement('input', { value: subForm.title || '', onChange: e => upd('title', e.target.value), placeholder: '{{EMAIL}}', dir: 'auto' }),
                    (rtl ? 'عنوانی که در برنامه VPN نمایش داده می‌شود. ' : 'Title shown in VPN client. ') + tokHint + tokens.join(', ') + (rtl ? '. اگر خالی باشد نام کلاینت نمایش داده می‌شود.' : '. Empty = client email.'), true),
                field(L('Announce', 'اطلاعیه'),
                    React.createElement('textarea', { rows: 4, value: subForm.announce || '', onChange: e => upd('announce', e.target.value), dir: 'auto' }),
                    (rtl ? 'متن اطلاعیه که در برنامه VPN نمایش داده می‌شود. ' : 'The announcement text displayed in the VPN client. ') + tokHint + tokens.join(', ') + '.', true),
                { tab: 'page' },
                field(L('Page brand name', 'نام برند صفحه'),
                    React.createElement('input', { value: subForm.brand || '', onChange: e => upd('brand', e.target.value), placeholder: (subForm.env_defaults && subForm.env_defaults.brand) || 'Stable VPN', dir: 'auto', maxLength: 80 }),
                    L('Shown on the subscription page. Empty = SUB_BRAND from the environment.', 'روی صفحهٔ اشتراک نمایش داده می‌شود. خالی = مقدار SUB_BRAND از env.')),
                field(L('Support URL', 'آدرس پشتیبانی'),
                    React.createElement('input', { value: subForm.support_url || '', onChange: e => upd('support_url', e.target.value), placeholder: (subForm.env_defaults && subForm.env_defaults.support) || 'https://t.me/support', dir: 'ltr', maxLength: 300 }),
                    L('http(s):// or tg:// link. Empty = SUB_SUPPORT_URL from the environment.', 'لینک http(s):// یا tg://. خالی = مقدار SUB_SUPPORT_URL از env.')),
                field(L('Telegram URL', 'آدرس تلگرام'),
                    React.createElement('input', { value: subForm.telegram_url || '', onChange: e => upd('telegram_url', e.target.value), placeholder: (subForm.env_defaults && subForm.env_defaults.telegram) || 'https://t.me/channel', dir: 'ltr', maxLength: 300 }),
                    L('Empty = SUB_TELEGRAM_URL from the environment.', 'خالی = مقدار SUB_TELEGRAM_URL از env.')),
                field(L('Footer text', 'متن فوتر'),
                    React.createElement('textarea', { rows: 2, value: subForm.footer || '', onChange: e => upd('footer', e.target.value), dir: 'auto', maxLength: 300 }),
                    L('Plain text under the page credit. Empty = hidden.', 'متن ساده زیر خط credit صفحه. خالی = نمایش داده نمی‌شود.'), true),
                field(L('Page color theme', 'تم رنگی صفحه'),
                    React.createElement('select', { value: subForm.palette || 'default', onChange: e => upd('palette', e.target.value) },
                        [['default', L('Default (violet)', 'پیش‌فرض (بنفش)')], ['ocean', L('Ocean', 'اقیانوس')], ['sunset', L('Sunset', 'غروب')], ['emerald', L('Emerald', 'زمرد')]].map(([v, t]) => React.createElement('option', { key: v, value: v }, t))),
                    L('Accent and background colors of the subscription page. Dark / Light toggle keeps working.', 'رنگ تأکید و پس‌زمینهٔ صفحهٔ اشتراک. دکمهٔ تیره/روشن مثل قبل کار می‌کند.')),
                chk('show_qr', L('Show QR button', 'نمایش دکمهٔ QR'), L('Hide the QR button on the subscription page when disabled.', 'اگر خاموش باشد دکمهٔ QR از صفحهٔ اشتراک حذف می‌شود.')),
                ...extraFields] }),
            React.createElement('div', { style: { display: 'flex', justifyContent: 'flex-end', gap: 8, flexWrap: 'wrap', marginTop: 16 } },
                subForm.title || subForm.announce ? React.createElement('button', { type: 'button', className: 'btn secondary', disabled: busy || (subForm.sync && subForm.sync.status === 'running'), onClick: () => act('/api/sub-settings/sync', rtl ? 'ارسال Title/Announce به 3x-ui شروع شد' : 'Sending Title/Announce to 3x-ui') }, rtl ? 'ارسال Title/Announce به 3x-ui' : 'Send Title/Announce to 3x-ui') : null,
                subForm.domain ? React.createElement('button', { type: 'button', className: 'btn secondary', disabled: busy || running, onClick: () => act('/api/sub-settings/verify', rtl ? 'بررسی دامنه و SSL شروع شد' : 'Domain & SSL check started') }, rtl ? 'بررسی دوباره / دریافت SSL' : 'Re-check / get SSL') : null,
                React.createElement('button', { type: 'button', className: 'btn primary', disabled: busy || running, onClick: save }, rtl ? 'ذخیره تنظیمات' : 'Save settings')));
    };
    const renderPanelNotifications = () => {
        const save = async () => {
            setBusy(true); setNotificationResult(null);
            try {
                const r = await api('/api/panel-notifications', { method: 'POST', body: JSON.stringify({ expiration_days: Number(notificationForm.expiration_days || 0), traffic_gb: Number(notificationForm.traffic_gb || 0), pg_usage_percent: (notificationForm.pg_usage_percent === '' || notificationForm.pg_usage_percent == null) ? -1 : Number(notificationForm.pg_usage_percent) }) });
                setNotificationResult(r);
                setData(d => ({ ...d, notificationSettings: { expiration_days: r.expiration_days, traffic_gb: r.traffic_gb } }));
                notify((r.synced + (r.skipped || 0)) === r.total ? (rtl ? 'تنظیمات روی همه پنل‌ها اعمال شد' : 'Notification thresholds synced to all panels') : (rtl ? `ذخیره شد؛ ${r.synced} از ${r.total} پنل همگام شد` : `Saved; synced ${r.synced} of ${r.total} panels`), (r.synced + (r.skipped || 0)) === r.total ? 'ok' : 'error');
            } catch (e) { notify(e.message || 'Save failed', 'error'); }
            finally { setBusy(false); }
        };
        return React.createElement('div', { className: 'card' },
            React.createElement('div', { className: 'card-head' }, React.createElement('div', null,
                React.createElement('h3', null, 'Panel Notifications'),
                React.createElement('p', { className: 'small-muted' }, rtl ? 'این مقادیر در AMPanel (وضعیت «نزدیک انقضا») اعمال می‌شوند و روی تنظیمات پنل‌های 3x-ui و پاسارگارد هم نوشته می‌شوند تا اعلان‌های خود آن پنل‌ها را کنترل کنند.' : 'These thresholds drive the “Expiring soon” state in AMPanel and are also written to 3x-ui and PasarGuard settings to control those panels’ own notifications.'))),
            React.createElement('div', { className: 'form-grid' },
                React.createElement('div', { className: 'field' }, React.createElement('label', null, 'Expiration Date Notification'),
                    React.createElement('small', { className: 'hint' }, 'Get notified about expiration date when reaching this threshold. (unit: day)'),
                    React.createElement('input', { type: 'number', min: 0, max: 365, step: 1, value: notificationForm.expiration_days, onChange: e => setNotificationForm(v => ({ ...v, expiration_days: e.target.value })) })),
                React.createElement('div', { className: 'field' }, React.createElement('label', null, 'Traffic Cap Notification'),
                    React.createElement('small', { className: 'hint' }, 'Get notified about traffic cap when reaching this threshold. (unit: GB)'),
                    React.createElement('input', { type: 'number', min: 0, max: 100000, step: 1, value: notificationForm.traffic_gb, onChange: e => setNotificationForm(v => ({ ...v, traffic_gb: e.target.value })) })),
                React.createElement('div', { className: 'field' }, React.createElement('label', null, rtl ? 'پاسارگارد: هشدار درصد مصرف' : 'PasarGuard: usage alert (%)'),
                    React.createElement('small', { className: 'hint' }, rtl ? 'پاسارگارد حجم را با درصد می‌سنجد، نه گیگابایت. خالی/منفی = بدون تغییر، ۰ = غیرفعال، مثلاً ۸۰.' : 'PasarGuard measures usage in percent, not GB. Blank/negative = leave unchanged, 0 = off, e.g. 80.'),
                    React.createElement('input', { type: 'number', min: -1, max: 100, step: 1, value: notificationForm.pg_usage_percent ?? -1, onChange: e => setNotificationForm(v => ({ ...v, pg_usage_percent: e.target.value })) }))),
            React.createElement('div', { className: 'small-muted', style: { marginTop: 12 } }, rtl ? 'مقدار پیش‌فرض هر دو گزینه ۲ است. برای غیرفعال کردن هشدار، مقدار صفر وارد کنید.' : 'Both defaults are 2. Set a value to 0 to disable that threshold.'),
            notificationResult && React.createElement('div', { className: 'card', style: { marginTop: 14, padding: 12 } },
                React.createElement('strong', null, `${notificationResult.synced}/${notificationResult.total} panels synced` + (notificationResult.skipped ? ` · ${notificationResult.skipped} skipped` : '')),
                (notificationResult.results || []).map((x, i) => React.createElement('div', { key: i, className: 'small-muted', style: { marginTop: 5 } }, (x.ok ? '✓ ' : x.skipped ? '⚠ ' : '✕ ') + x.panel + (x.error ? ': ' + x.error : '')))),
            React.createElement('div', { style: { display: 'flex', justifyContent: 'flex-end', marginTop: 16 } }, React.createElement('button', { type: 'button', className: 'btn primary', disabled: busy, onClick: save }, rtl ? 'ذخیره و اعمال روی پنل‌ها' : 'Save & apply to panels')));
    };

    const renderAutoCleanup = () => {
        const f = cleanupForm, set = patch => setCleanupForm(v => ({ ...v, ...patch }));
        const fa = rtl, loc = fa ? 'fa-IR' : undefined;
        const fmt = ts => ts ? new Date(ts * 1000).toLocaleString(loc, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';
        const left = ts => { const d = ts - (cleanup?.now || Date.now() / 1000); if (d <= 0) return fa ? 'در نوبت حذف' : 'Due now'; const days = Math.floor(d / 86400), hrs = Math.floor(d % 86400 / 3600); return days ? (fa ? `${days.toLocaleString(loc)} روز و ${hrs.toLocaleString(loc)} ساعت` : `${days}d ${hrs}h`) : (fa ? `${hrs.toLocaleString(loc)} ساعت` : `${hrs}h`); };
        const reasonLabel = r => r.split('+').map(x => x === 'expired' ? (fa ? 'پایان تاریخ' : 'Expired') : (fa ? 'اتمام حجم' : 'Traffic used up')).join(' + ');
        const daysOk = Number.isInteger(Number(f.days)) && Number(f.days) >= 1 && Number(f.days) <= 365;
        const capOk = Number.isInteger(Number(f.max_per_run)) && Number(f.max_per_run) >= 1 && Number(f.max_per_run) <= 500;
        const needCond = f.enabled && !(f.expired || f.exhausted);
        const dirty = cleanup && cleanup.settings && JSON.stringify([cleanup.settings.enabled, cleanup.settings.days, cleanup.settings.expired, cleanup.settings.exhausted, cleanup.settings.include_external, cleanup.settings.max_per_run]) !== JSON.stringify([f.enabled, Number(f.days), f.expired, f.exhausted, f.include_external, Number(f.max_per_run)]);
        const save = async () => {
            if (f.enabled && !(cleanup?.settings?.enabled) && !(await amConfirm(fa ? `با فعال‌سازی، کاربرانِ پایان‌یافته پس از ${f.days} روز برای همیشه از پنل اصلی و AMPanel حذف می‌شوند و بازگشت ندارد. ادامه می‌دهید؟` : `Once enabled, ended clients are permanently deleted from 3x-ui and AMPanel after ${f.days} day(s). This cannot be undone. Continue?`, { title: ['Enable auto cleanup?', 'فعال‌سازی حذف خودکار؟'], danger: true, okText: ['Enable', 'فعال شود'] }))) return;
            setBusy(true);
            try { const r = await api('/api/auto-cleanup', { method: 'POST', body: JSON.stringify({ ...f, days: Number(f.days), max_per_run: Number(f.max_per_run) }) }); applyCleanup(r); notify(fa ? 'تنظیمات حذف خودکار ذخیره شد' : 'Auto cleanup settings saved', 'ok'); }
            catch (e) { notify(e.message || 'Save failed', 'error'); }
            finally { setBusy(false); }
        };
        const runNow = async () => {
            const n = cleanup?.due_total || 0;
            if (!(await amConfirm(fa ? `${n.toLocaleString(loc)} کاربر که مهلتشان تمام شده الان برای همیشه حذف می‌شوند. ادامه می‌دهید؟` : `${n} client(s) past their grace period will be permanently deleted now. Continue?`, { title: ['Delete ended clients now?', 'حذف کلاینت‌های پایان‌یافته؟'], danger: true, okText: ['Delete now', 'حذف شود'] }))) return;
            setBusy(true);
            try { const r = await api('/api/auto-cleanup/run', { method: 'POST', body: JSON.stringify({ confirm: true }) }); applyCleanup(r); notify(fa ? `${(r.result.deleted).toLocaleString(loc)} کاربر حذف شد` + (r.result.failed ? ` · ${r.result.failed.toLocaleString(loc)} ناموفق` : '') : `${r.result.deleted} deleted` + (r.result.failed ? `, ${r.result.failed} failed` : ''), r.result.failed ? 'error' : 'ok'); }
            catch (e) { notify(e.message || 'Run failed', 'error'); }
            finally { setBusy(false); }
        };
        const refreshPreview = () => api('/api/auto-cleanup').then(applyCleanup).catch(e => notify(e.message, 'error'));
        const last = cleanup?.last_run, st = cleanup?.settings;
        const rows = cleanup?.preview || [];
        const chk = (key, title, hint) => React.createElement('label', { className: 'checkline field full', style: { display: 'flex', flexDirection: 'row', alignItems: 'flex-start', gap: 10 } },
            React.createElement('input', { type: 'checkbox', checked: !!f[key], onChange: e => set({ [key]: e.target.checked }) }),
            React.createElement('span', null, React.createElement('strong', null, title), React.createElement('small', { className: 'hint', style: { display: 'block', marginTop: 3 } }, hint)));
        return React.createElement(React.Fragment, null,
            React.createElement('div', { className: 'card' },
                React.createElement('div', { className: 'card-head' }, React.createElement('div', null,
                    React.createElement('h3', null, fa ? 'حذف خودکار کاربران پایان‌یافته' : 'Automatic cleanup of ended clients'),
                    React.createElement('p', { className: 'small-muted' }, fa ? 'کاربرانی که تاریخ‌شان گذشته یا حجم‌شان تمام شده، بعد از تعداد روز مشخص‌شده به‌صورت خودکار از پنل اصلی (3x-ui) و AMPanel حذف می‌شوند.' : 'Clients whose date has passed or whose traffic is used up are removed from 3x-ui and AMPanel automatically after the number of days you choose.')),
                    st && React.createElement('span', { className: 'status-chip ' + (st.enabled ? '' : 'neutral'), style: { alignSelf: 'flex-start' } }, st.enabled ? (fa ? 'فعال' : 'Active') : (fa ? 'غیرفعال' : 'Off'))),
                React.createElement('div', { className: 'form-grid' },
                    chk('enabled', fa ? 'فعال‌سازی حذف خودکار' : 'Enable automatic cleanup', fa ? `بررسی هر ${cleanup?.interval_minutes || 15} دقیقه انجام می‌شود.` : `Checked every ${cleanup?.interval_minutes || 15} minutes.`),
                    React.createElement('div', { className: 'field' }, React.createElement('label', null, fa ? 'حذف بعد از (روز)' : 'Delete after (days)'),
                        React.createElement('input', { type: 'number', min: 1, max: 365, step: 1, value: f.days, onChange: e => set({ days: e.target.value }), 'aria-invalid': !daysOk }),
                        React.createElement('small', { className: 'hint' }, fa ? 'تعداد روز از لحظه‌ی پایان‌یافتن (۱ تا ۳۶۵).' : 'Days counted from the moment the client ended (1–365).')),
                    React.createElement('div', { className: 'field' }, React.createElement('label', null, fa ? 'سقف حذف در هر بررسی' : 'Max deletions per check'),
                        React.createElement('input', { type: 'number', min: 1, max: 500, step: 1, value: f.max_per_run, onChange: e => set({ max_per_run: e.target.value }), 'aria-invalid': !capOk }),
                        React.createElement('small', { className: 'hint' }, fa ? 'ایمنی در برابر حذف انبوه؛ بقیه در بررسی بعدی حذف می‌شوند.' : 'Safety cap against mass deletion; the rest follow on the next check.')),
                    chk('expired', fa ? 'کاربران با تاریخ انقضای گذشته' : 'Clients with a passed expiry date', fa ? 'شمارش روزها از تاریخ انقضا شروع می‌شود.' : 'The countdown starts at the expiry date.'),
                    chk('exhausted', fa ? 'کاربران با حجم تمام‌شده' : 'Clients whose traffic is used up', fa ? 'شمارش روزها از اولین بررسی‌ای شروع می‌شود که اتمام حجم را دیده است.' : 'The countdown starts at the first check that sees the quota used up.'),
                    chk('include_external', fa ? 'کاربران ساخته‌شده مستقیم در پنل اصلی هم حذف شوند' : 'Also delete clients created directly in 3x-ui', fa ? 'به‌طور پیش‌فرض فقط کاربران ثبت‌شده در AMPanel حذف می‌شوند.' : 'By default only clients registered in AMPanel are deleted.')),
                React.createElement('div', { className: 'small-muted', style: { marginTop: 12, lineHeight: 1.9 } },
                    fa ? 'قواعد ایمنی: اگر کاربر قبل از موعد تمدید شود یا حجم بگیرد، شمارش لغو می‌شود. پنلی که همگام‌سازی سالم ندارد هرگز بررسی نمی‌شود. برای کاربرانی که همین حالا هم پایان‌یافته‌اند، شمارش از لحظه‌ی فعال‌سازی شروع می‌شود. حذف‌ها در گزارش‌ها ثبت می‌شوند و بازگشت‌پذیر نیستند.' : 'Safety rules: a client renewed or topped up before the deadline is spared. Panels without a healthy sync are never evaluated. For clients that are already ended, the countdown starts when you enable this. Every deletion is written to the audit log and cannot be undone.'),
                needCond && React.createElement('div', { className: 'err', style: { marginTop: 10, color: 'var(--danger)' } }, fa ? 'حداقل یکی از دو شرط را فعال کنید.' : 'Enable at least one condition.'),
                React.createElement('div', { style: { display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 16, flexWrap: 'wrap' } },
                    React.createElement('button', { type: 'button', className: 'btn primary', disabled: busy || !daysOk || !capOk || needCond || (!dirty && !!cleanup), onClick: save }, fa ? 'ذخیره تنظیمات' : 'Save settings'))),
            React.createElement('div', { className: 'card', style: { marginTop: 14 } },
                React.createElement('div', { className: 'card-head' }, React.createElement('div', null,
                    React.createElement('h3', null, fa ? 'صف حذف' : 'Deletion queue'),
                    React.createElement('p', { className: 'small-muted' }, fa ? `${(cleanup?.preview_total || 0).toLocaleString(loc)} کاربر پایان‌یافته · ${(cleanup?.due_total || 0).toLocaleString(loc)} مورد در نوبت حذف` : `${cleanup?.preview_total || 0} ended client(s) · ${cleanup?.due_total || 0} due now`)),
                    React.createElement('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap' } },
                        React.createElement('button', { type: 'button', className: 'btn secondary', disabled: busy, onClick: refreshPreview }, fa ? 'بازخوانی' : 'Refresh'),
                        React.createElement('button', { type: 'button', className: 'btn danger', disabled: busy || dirty || !st?.enabled || !(cleanup?.due_total), onClick: runNow, title: dirty ? (fa ? 'ابتدا تنظیمات را ذخیره کنید' : 'Save settings first') : '' }, fa ? 'اجرای همین حالا' : 'Run now'))),
                (cleanup?.skipped_panels || []).length > 0 && React.createElement('div', { className: 'small-muted', style: { margin: '8px 0', color: 'var(--warning)' } }, (fa ? 'همگام‌سازی سالم نیست و بررسی نمی‌شود: ' : 'No healthy sync, skipped: ') + cleanup.skipped_panels.join('، ')),
                rows.length ? React.createElement('div', { className: 'table-wrap' }, React.createElement('table', { className: 'table' },
                    React.createElement('thead', null, React.createElement('tr', null, ['کاربر|Client', 'پنل|Panel', 'علت|Reason', 'پایان|Ended', 'زمان حذف|Deletes in'].map(h => React.createElement('th', { key: h }, h.split('|')[fa ? 0 : 1])))),
                    React.createElement('tbody', null, rows.map(r => React.createElement('tr', { key: r.panel_id + ':' + r.email },
                        React.createElement('td', null, React.createElement('span', { className: 'mono' }, r.email), r.external && React.createElement('div', { className: 'cell-sub' }, fa ? 'ساخته‌شده در پنل اصلی' : 'Created in 3x-ui')),
                        React.createElement('td', null, r.panel),
                        React.createElement('td', null, reasonLabel(r.reason)),
                        React.createElement('td', null, fmt(r.ended_at)),
                        React.createElement('td', { className: r.due ? 'expiry-expired' : '' }, left(r.delete_at), React.createElement('div', { className: 'cell-sub' }, fmt(r.delete_at)))))))) :
                    React.createElement('div', { className: 'empty' }, React.createElement('strong', null, fa ? 'کاربر پایان‌یافته‌ای وجود ندارد' : 'No ended clients'), React.createElement('p', null, fa ? 'با توجه به شرط‌های بالا موردی برای حذف نیست.' : 'Nothing matches the conditions above.')),
                (cleanup?.preview_total || 0) > rows.length && React.createElement('div', { className: 'small-muted', style: { marginTop: 8 } }, fa ? `فقط ${rows.length.toLocaleString(loc)} مورد اول نمایش داده شد.` : `Showing the first ${rows.length}.`),
                last && React.createElement('div', { className: 'small-muted', style: { marginTop: 12, lineHeight: 1.9 } },
                    (fa ? 'آخرین اجرا: ' : 'Last run: ') + fmt(last.at) + (last.manual ? (fa ? ' (دستی)' : ' (manual)') : '') + ' · ' + (fa ? `حذف‌شده: ${last.deleted.toLocaleString(loc)}` : `deleted: ${last.deleted}`) + (last.failed ? (fa ? ` · ناموفق: ${last.failed.toLocaleString(loc)}` : ` · failed: ${last.failed}`) : '') + (last.skipped_panels ? (fa ? ` · پنل ردشده: ${last.skipped_panels.toLocaleString(loc)}` : ` · panels skipped: ${last.skipped_panels}`) : ''),
                    (last.errors || []).map((x, i) => React.createElement('div', { key: i, style: { color: 'var(--danger)' } }, x)))));
    };

    const factoryPolicy = role => { const c = permCatalog || { permissions: [], limits: [] }; return { ...Object.fromEntries(c.permissions.map(p => [p.key, !!p[role]])), limits: Object.fromEntries(c.limits.map(l => [l.key, l[role] || 0])) }; };
    const renderRolePermissions = () => {
        const roles = [['manager', rtl ? 'مدیر' : 'Manager'], ['admin', rtl ? 'ادمین' : 'Administrator']];
        const other = roleTab === 'manager' ? 'admin' : 'manager';
        const setCur = nv => { setRolePerms(v => ({ ...v, [roleTab]: nv })); setRolePermsDirty(true); };
        return React.createElement('div', { className: 'card role-permissions-card' },
            React.createElement('div', { className: 'card-head' }, React.createElement('div', null,
                React.createElement('h3', null, rtl ? 'سطح دسترسی مدیر و ادمین' : 'Manager & administrator access'),
                React.createElement('p', { className: 'small-muted' }, rtl ? 'تعیین کنید هر نقش دقیقاً چه کارهایی را می‌تواند انجام دهد. حساب‌هایی که «پیروی از نقش» هستند بلافاصله تغییر می‌کنند؛ حساب‌های سفارشی دست‌نخورده می‌مانند. همه‌ی قوانین سمت سرور اعمال می‌شود.' : 'Decide exactly what each role can do. Accounts set to “follow role” update immediately; custom accounts are left untouched. Every rule is enforced server-side.'))),
            React.createElement('div', { className: 'perm-role-tabs', role: 'tablist' }, ...roles.map(([id, label]) => React.createElement('button', { type: 'button', key: id, role: 'tab', 'aria-selected': roleTab === id, className: 'perm-role-tab' + (roleTab === id ? ' on' : ''), onClick: () => setRoleTab(id) }, label))),
            React.createElement(PolicyEditor, { key: roleTab, catalog: permCatalog, value: rolePerms[roleTab] || {}, role: roleTab, rtl, onChange: setCur }),
            React.createElement('div', { className: 'role-permission-footer perm-footer' },
                rolePermsDirty && React.createElement('span', { className: 'perm-dirty' }, rtl ? 'تغییرات ذخیره‌نشده' : 'Unsaved changes'),
                React.createElement('button', { type: 'button', className: 'btn ghost', onClick: () => setCur({ ...(rolePerms[other] || {}), limits: { ...((rolePerms[other] || {}).limits || {}) } }) }, rtl ? 'کپی از ' + (other === 'admin' ? 'ادمین' : 'مدیر') : 'Copy from ' + other),
                React.createElement('button', { type: 'button', className: 'btn ghost', onClick: () => { amConfirm(rtl ? 'دسترسی‌های این نقش به مقدار کارخانه برگردد؟' : 'Reset this role to factory defaults?', { title: ['Reset role?', 'بازنشانی نقش؟'], okText: ['Reset', 'بازنشانی'] }).then(ok => { if (ok) setCur(factoryPolicy(roleTab)); }); } }, rtl ? 'بازگشت به پیش‌فرض' : 'Factory reset'),
                React.createElement('button', { className: 'btn primary', disabled: rolePermsBusy || !rolePermsDirty, onClick: async () => {
                    setRolePermsBusy(true);
                    try { const result = await api('/api/role-permissions', { method: 'PUT', body: JSON.stringify(rolePerms) }); setRolePerms(result.permissions || rolePerms); setRolePermsDirty(false); notify(rtl ? 'دسترسی‌های نقش‌ها ذخیره شد' : 'Role capabilities saved'); }
                    catch (e) { notify(e.message, 'error'); }
                    finally { setRolePermsBusy(false); }
                } }, rtl ? 'ذخیره قابلیت‌ها' : 'Save capabilities')));
    };
    const pruneAllowed = sel0 => { const failed = new Set((adminIbs.failed || []).map(String)); const ok = new Set(); (data.panels || []).forEach(pn => { if (!failed.has(String(pn.id)) && !adminIbs.loading) (adminIbs.byPanel[pn.id] || []).forEach(i => ok.add(pn.id + ':' + i.id)); }); const loadedPanels = new Set((data.panels || []).filter(pn => !failed.has(String(pn.id)) && (adminIbs.byPanel[pn.id] || []).length).map(pn => String(pn.id))); return [...new Set(sel0)].filter(k => ok.has(k) || !loadedPanels.has(String(k).split(':')[0])); };
    const adminInboundBlock = () => {
        const h = React.createElement, L = (en, fa) => rtl ? fa : en;
        const sel = new Set(form.allowed_sel || []);
        const custom = form.allowed_mode === 'custom';
        const setSel = fn => setForm(f => { const cur = new Set(f.allowed_sel || []); fn(cur); return { ...f, allowed_sel: [...cur] }; });
        const q = String(form.allowedSearch || '').trim().toLowerCase();
        const total = Object.values(adminIbs.byPanel || {}).reduce((n, l) => n + l.length, 0);
        const knownKeys = new Set(); (data.panels || []).forEach(pn => (adminIbs.byPanel[pn.id] || []).forEach(i => knownKeys.add(pn.id + ':' + i.id)));
        const existingSel = [...sel].filter(k => knownKeys.has(k)).length, staleSel = adminIbs.loading ? 0 : sel.size - existingSel;
        return h('div', { className: 'field full admin-inbounds' },
            h('label', null, L('Allowed inbounds', 'اینباندهای مجاز ادمین') + (custom ? ' · ' + mpAllowedKeys(form).length + ' ' + L('selected', 'انتخاب‌شده') : '')),
            h('div', { className: 'ad2-seg', role: 'tablist' },
                [['all', L('All inbounds', 'همه اینباندها')], ['custom', L('Selected only', 'فقط انتخابی')]].map(([id, label]) =>
                    h('button', { key: id, type: 'button', role: 'tab', 'aria-selected': form.allowed_mode === id, className: form.allowed_mode === id ? 'on' : '', onClick: () => setForm(f => ({ ...f, allowed_mode: id })) }, label))),
            custom && h('input', { value: form.allowedSearch || '', placeholder: L('Search inbounds…', 'جستجوی اینباند…'), onChange: e => setForm(f => ({ ...f, allowedSearch: e.target.value })) }),
            custom && mpPickerSection(),
            h('small', { className: 'hint' }, custom
                ? L('The admin can only use these inbounds when creating/editing clients. Changing this list also adds/removes these inbounds on the admin\'s existing clients.', 'ادمین موقع ساخت و ویرایش کاربر فقط همین اینباندها را می‌بیند. با تغییر این لیست، اینباندهای اضافه‌شده/حذف‌شده روی کاربران فعلی همین ادمین هم اعمال می‌شود.')
                : L('No restriction: the admin can use every inbound.', 'بدون محدودیت: ادمین به همه اینباندها دسترسی دارد.')));
    };
    const accountPolicyBlock = () => React.createElement('div', { className: 'field full account-policy' },
        React.createElement('label', { className: 'checkline perm-inherit' },
            React.createElement('input', { type: 'checkbox', checked: form.permissions_inherit !== false, onChange: e => setForm(f => e.target.checked ? { ...f, permissions_inherit: true } : { ...f, permissions_inherit: false, permissions: (f.permissions && Object.keys(f.permissions).length ? f.permissions : { ...(rolePerms[f.account_type || 'admin'] || {}) }) }) }),
            rtl ? 'پیروی از قابلیت‌های پیش‌فرض این نقش (با تغییر تنظیمات نقش، این حساب هم خودکار تغییر می‌کند)' : 'Follow the role defaults (changes in Settings apply automatically)'),
        form.permissions_inherit === false && React.createElement(PolicyEditor, { catalog: permCatalog, value: form.permissions || {}, role: form.account_type || 'admin', rtl, onChange: nv => setForm(f => ({ ...f, permissions: nv })) }));

    const loadApiKeys = async () => {
        try { const [keys, admins] = await Promise.all([api('/api/api-keys'), api('/api/admins')]); setApiKeys(keys || []); setApiAdmins(admins || []); }
        catch (e) { notify(e.message, 'error'); }
    };
    const apiPermissionChoices = [
        ['system_read', rtl ? 'اطلاعات سیستم' : 'System read'],
        ['statistics', rtl ? 'آمار' : 'Statistics'],
        ['clients_read', rtl ? 'مشاهده کاربران' : 'Read clients'],
        ['client_management', rtl ? 'مدیریت کاربران' : 'Client management'],
        ['traffic_management', rtl ? 'مدیریت ترافیک' : 'Traffic management'],
        ['inbound_read', rtl ? 'مشاهده اینباندها' : 'Inbound read'],
        ['admin_read', rtl ? 'مشاهده ادمین‌ها' : 'Admin read'],
        ['logs_read', rtl ? 'گزارش‌ها' : 'Logs'],
        ['transactions_read', rtl ? 'تراکنش‌ها' : 'Transactions'],
        ['full_access', rtl ? 'دسترسی کامل' : 'Full access']
    ];

    const renderApiSettings = () => {
        const h = React.createElement, T = (fa, en) => rtl ? fa : en;
        const origin = window.location.origin + appBasePath.replace(/\/$/, '');
        const v1Base = origin + '/api/v1';
        const refresh = () => loadApiKeys();
        const loc = rtl ? 'fa-IR' : 'en-GB';
        const fmtDate = ts => ts ? new Date(ts * 1000).toLocaleDateString(loc) : '—';
        const fmtTime = ts => ts ? new Date(ts * 1000).toLocaleString(loc) : T('هرگز', 'Never');
        const ago = ts => {
            if (!ts) return T('هرگز', 'Never');
            const s = Math.max(0, Math.floor(Date.now() / 1000 - ts));
            if (s < 60) return T('همین الان', 'just now');
            if (s < 3600) return Math.floor(s / 60) + T(' دقیقه پیش', ' min ago');
            if (s < 86400) return Math.floor(s / 3600) + T(' ساعت پیش', ' h ago');
            return Math.floor(s / 86400) + T(' روز پیش', ' d ago');
        };
        const copy = async v => {
            try { await navigator.clipboard.writeText(v); notify(T('کپی شد', 'Copied')); return; } catch (e) { /* http / no permission: fallback below */ }
            try {
                const ta = document.createElement('textarea'); ta.value = v; ta.style.cssText = 'position:fixed;opacity:0;top:0';
                document.body.appendChild(ta); ta.select(); const ok = document.execCommand('copy'); document.body.removeChild(ta);
                ok ? notify(T('کپی شد', 'Copied')) : notify(T('کپی ناموفق بود', 'Copy failed'), 'error');
            } catch (e) { notify(T('کپی ناموفق بود', 'Copy failed'), 'error'); }
        };
        const PERMS = [
            ['system_read', 'اطلاعات سیستم', 'System read', 'وضعیت سیستم و فهرست پنل‌ها'],
            ['statistics', 'آمار', 'Statistics', 'آمار کلی و مصرف'],
            ['clients_read', 'مشاهده کاربران', 'Read clients', 'لیست، جزئیات، لینک و کانفیگ کاربران'],
            ['client_management', 'مدیریت کاربران', 'Client management', 'ساخت، تمدید، حذف، فعال/غیرفعال'],
            ['traffic_management', 'مدیریت ترافیک', 'Traffic management', 'مشاهده و ریست ترافیک'],
            ['inbound_read', 'مشاهده اینباندها', 'Inbound read', 'لیست و جزئیات اینباندها'],
            ['admin_read', 'مشاهده ادمین‌ها', 'Admin read', 'لیست ادمین‌ها و مصرف آن‌ها'],
            ['logs_read', 'گزارش‌ها', 'Logs', 'گزارش فعالیت‌ها'],
            ['transactions_read', 'تراکنش‌ها', 'Transactions', 'سفارش‌ها و تراکنش‌ها'],
            ['sales_read', 'مشاهده فروش', 'Read sales', 'فروش‌ها و بدهکاران دفتر فروش همین حساب'],
            ['sales_write', 'ثبت فروش', 'Write sales', 'ثبت، ویرایش، ابطال و دریافت پرداخت'],
            ['full_access', 'دسترسی کامل', 'Full access', 'همهٔ مجوزها؛ فقط برای سرویس کاملاً مورد اعتماد']
        ];
        const PRESETS = [
            ['bot', T('ربات فروش (پیشنهادی)', 'Sales bot (recommended)'), ['system_read', 'clients_read', 'client_management', 'traffic_management', 'inbound_read']],
            ['ro', T('فقط‌خواندنی', 'Read-only'), ['system_read', 'statistics', 'clients_read', 'inbound_read']],
            ['full', T('دسترسی کامل', 'Full access'), ['full_access']]
        ];
        const permLabel = id => { const p = PERMS.find(x => x[0] === id); return p ? T(p[1], p[2]) : id; };
        const create = async () => {
            try {
                if (!apiKeyForm.name.trim()) { notify(T('نام کلید را وارد کنید', 'Enter a key name'), 'error'); return; }
                if (!apiKeyForm.permissions.length) { notify(T('حداقل یک مجوز انتخاب کنید', 'Select at least one permission'), 'error'); return; }
                const expires = apiKeyForm.expires_at ? Math.floor(new Date(apiKeyForm.expires_at + 'T23:59:59').getTime() / 1000) : 0;
                const payload = { ...apiKeyForm, owner_admin_id: Number(apiKeyForm.owner_admin_id), expires_at: expires, rate_limit: Number(apiKeyForm.rate_limit) };
                const editing = !!apiKeyEditingId;
                const r = await api('/api/api-keys' + (editing ? '/' + apiKeyEditingId : ''), { method: editing ? 'PUT' : 'POST', body: JSON.stringify(payload) });
                if (!editing) { setApiKeyReveal(r.api_key); setApiTest(null); }
                setApiKeyEditingId(null); setApiKeyFormOpen(false);
                setApiKeyForm({ name: '', owner_admin_id: '0', permissions: PRESETS[0][2].slice(), expires_at: '', rate_limit: 120 });
                await refresh(); notify(editing ? T('API ویرایش شد', 'API updated') : T('کلید ساخته شد؛ همین حالا کپی کنید', 'Key created — copy it now'));
            } catch (e) { notify(e.message, 'error'); }
        };
        const openNew = () => {
            setApiKeyEditingId(null); setApiKeyReveal(null);
            setApiKeyForm({ name: '', owner_admin_id: '0', permissions: PRESETS[0][2].slice(), expires_at: '', rate_limit: 120 });
            setApiKeyFormOpen(true);
        };
        const toggle = async k => { try { await api('/api/api-keys/' + k.id, { method: 'PUT', body: JSON.stringify({ is_active: !k.is_active }) }); await refresh(); } catch (e) { notify(e.message, 'error'); } };
        const editKey = k => {
            setApiKeyEditingId(k.id);
            setApiKeyForm({ name: k.name, owner_admin_id: String(k.owner_admin_id || 0), permissions: k.permissions || [], expires_at: k.expires_at ? new Date(k.expires_at * 1000).toISOString().slice(0, 10) : '', rate_limit: k.rate_limit || 120 });
            setApiKeyFormOpen(true); setApiKeyReveal(null);
        };
        const remove = async k => { if (!(await amConfirm(T('این کلید فوراً باطل شود؟ رباتی که از آن استفاده می‌کند دیگر وصل نخواهد شد.', 'Revoke this key immediately? Any bot using it will stop working.'), { title: ['Revoke API key?', 'باطل کردن کلید API؟'], danger: true, okText: ['Revoke', 'باطل شود'] }))) return; try { await api('/api/api-keys/' + k.id, { method: 'DELETE' }); await refresh(); } catch (e) { notify(e.message, 'error'); } };
        const deleteKeyPermanently = async k => {
            const message = T('این API به‌صورت دائمی همراه با گزارش درخواست‌هایش حذف می‌شود و قابل بازیابی نیست. ابتدا مطمئن شوید دیگر به آن نیاز ندارید.', 'This API key and its request logs will be permanently deleted and cannot be recovered. Make sure it is no longer needed.');
            if (!(await amConfirm(message, { title: ['Permanently delete API key?', 'حذف دائمی API؟'], danger: true, okText: ['Delete permanently', 'حذف دائمی'] }))) return;
            try { await api('/api/api-keys/' + k.id + '/permanent', { method: 'DELETE' }); await refresh(); notify(T('API با موفقیت حذف شد', 'API key permanently deleted')); }
            catch (e) { notify(e.message, 'error'); }
        };
        const logs = async k => { try { setApiKeyLogs({ key: k, logs: await api('/api/api-keys/' + k.id + '/logs') }); } catch (e) { notify(e.message, 'error'); } };
        const setPerms = list => setApiKeyForm(f => ({ ...f, permissions: list.slice() }));
        const togglePermission = (key, checked) => setApiKeyForm(f => {
            let p = f.permissions.filter(x => x !== 'full_access');
            if (key === 'full_access') p = checked ? ['full_access'] : [];
            else if (checked) p.push(key);
            else p = p.filter(x => x !== key);
            return { ...f, permissions: p };
        });
        const testKey = async key => {
            setApiTest({ busy: true });
            const t0 = performance.now();
            try {
                const r = await fetch(apiUrl('api/bot/ping'), { headers: { 'X-API-Key': key }, credentials: 'omit' });
                const j = await r.json().catch(() => ({}));
                setApiTest({ ok: r.ok, status: r.status, ms: Math.round(performance.now() - t0), data: j });
            } catch (e) { setApiTest({ ok: false, status: 0, ms: 0, data: { error: e.message } }); }
        };
        const field = (label, value) => h('div', { className: 'apx-copy' },
            h('span', { className: 'lbl' }, label), h('code', null, value),
            h('button', { type: 'button', className: 'btn xs secondary', onClick: () => copy(value) }, T('کپی', 'Copy')));
        const badge = (kind, text) => h('span', { className: 'apx-badge ' + kind }, text);
        const method = m => h('span', { className: 'apx-method ' + m.toLowerCase() }, m);

        // ---- summary ----
        const active = apiKeys.filter(k => k.status === 'active').length;
        const totalReq = apiKeys.reduce((a, k) => a + (k.request_count || 0), 0);
        const lastUse = apiKeys.reduce((a, k) => Math.max(a, k.last_used_at || 0), 0);
        const stats = h('div', { className: 'apx-stats' },
            [[T('کل کلیدها', 'Total keys'), apiKeys.length], [T('کلیدهای فعال', 'Active keys'), active], [T('درخواست‌های ثبت‌شده', 'Requests logged'), totalReq.toLocaleString('en-US')], [T('آخرین استفاده', 'Last used'), ago(lastUse)]]
                .map(([l, v]) => h('div', { key: l, className: 'apx-stat' }, h('small', null, l), h('b', null, String(v)))));

        // ---- connection card ----
        const connect = h('div', { className: 'card apx-connect' },
            h('div', { className: 'card-head' }, h('div', null,
                h('h3', null, T('اتصال ربات و سرویس‌های خارجی', 'Connect a bot or external service')),
                h('p', { className: 'small-muted' }, T('ربات با «کلید API» به پنل وصل می‌شود؛ نام‌کاربری و رمز پنل برای API استفاده نمی‌شوند.', 'Bots authenticate with an API key — panel username/password are not used for the API.')))),
            h('ol', { className: 'apx-steps' },
                h('li', null, h('b', null, T('۱. ساخت کلید', '1. Create a key')), h('span', null, T('با پریست «ربات فروش» یک کلید بسازید.', 'Create a key with the “Sales bot” preset.'))),
                h('li', null, h('b', null, T('۲. کپی کلید', '2. Copy the key')), h('span', null, T('کلید فقط یک‌بار نمایش داده می‌شود؛ همان‌جا کپی کنید.', 'It is shown only once — copy it right away.'))),
                h('li', null, h('b', null, T('۳. تنظیم ربات', '3. Configure the bot')), h('span', null, T('آدرس پنل و کلید را در فیلد API Key/Token ربات بگذارید.', 'Put the panel URL and the key in the bot’s API Key/Token field.')))),
            h('div', { className: 'apx-copies' },
                field(T('آدرس پنل', 'Panel URL'), origin),
                field(T('آدرس API v1', 'API v1 URL'), v1Base),
                field(T('هدر احراز هویت', 'Auth header'), 'X-API-Key: YOUR_API_KEY'),
                field(T('یا (Bearer)', 'or (Bearer)'), 'Authorization: Bearer YOUR_API_KEY')),
            h('div', { className: 'apx-warn' }, T('اگر ربات پیام «احراز هویت پنل ناموفق بود (کد 401)؛ نام کاربری و رمز را بررسی کنید» داد، یعنی کلید API ارسال نمی‌شود یا نامعتبر است. بخش «مستندات و عیب‌یابی» را ببینید.', 'If the bot reports a 401 “panel authentication failed”, the API key is missing or invalid. See “Docs & troubleshooting”.')));

        // ---- create / edit form ----
        const form = apiKeyFormOpen ? h('div', { className: 'card apx-form' },
            h('div', { className: 'card-head' }, h('h3', null, apiKeyEditingId ? T('ویرایش کلید API', 'Edit API key') : T('ساخت کلید API', 'Create API key'))),
            h('div', { className: 'form-grid' },
                h('label', { className: 'field' }, T('نام کلید', 'Key name'), h('input', { className: 'input', value: apiKeyForm.name, maxLength: 60, onChange: e => setApiKeyForm(f => ({ ...f, name: e.target.value })), placeholder: 'Stable VPN Bot' })),
                h('label', { className: 'field' }, T('حساب مربوط به کلید', 'Acts as account'), h('select', { className: 'input', value: apiKeyForm.owner_admin_id, onChange: e => setApiKeyForm(f => ({ ...f, owner_admin_id: e.target.value })) },
                    h('option', { value: '0' }, T('مالک', 'Owner')), ...apiAdmins.map(a => h('option', { key: a.id, value: String(a.id) }, a.username)))),
                h('label', { className: 'field' }, T('تاریخ انقضا (اختیاری)', 'Expiry (optional)'), h('input', { className: 'input', type: 'date', value: apiKeyForm.expires_at, onChange: e => setApiKeyForm(f => ({ ...f, expires_at: e.target.value })) })),
                h('label', { className: 'field' }, T('سقف درخواست در دقیقه', 'Requests per minute'), h('input', { className: 'input', type: 'number', min: 1, max: 10000, value: apiKeyForm.rate_limit, onChange: e => setApiKeyForm(f => ({ ...f, rate_limit: e.target.value })) }))),
            h('div', { style: { marginTop: 14 } },
                h('div', { className: 'apx-presets' }, h('strong', null, T('پریست سریع:', 'Quick preset:')),
                    PRESETS.map(([id, label, list]) => h('button', { key: id, type: 'button', className: 'btn xs secondary', onClick: () => setPerms(list) }, label))),
                h('div', { className: 'apx-perm-grid', style: { marginTop: 10 } }, PERMS.map(([id, fa, en, desc]) => {
                    const on = apiKeyForm.permissions.includes(id), locked = id !== 'full_access' && apiKeyForm.permissions.includes('full_access');
                    return h('label', { key: id, className: 'apx-perm' + (on ? ' on' : '') + (locked ? ' dim' : '') },
                        h('input', { type: 'checkbox', checked: on, onChange: e => togglePermission(id, e.target.checked) }),
                        h('span', null, h('b', null, T(fa, en)), h('small', null, T(desc, id))));
                }))),
            h('div', { style: { display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 16 } },
                h('button', { className: 'btn ghost', onClick: () => setApiKeyFormOpen(false) }, T('انصراف', 'Cancel')),
                h('button', { className: 'btn primary', onClick: create }, apiKeyEditingId ? T('ذخیره تغییرات', 'Save changes') : T('ساخت کلید', 'Create key')))) : null;

        // ---- one-time reveal ----
        const reveal = apiKeyReveal ? h('div', { className: 'card apx-reveal' },
            h('div', { className: 'card-head' }, h('div', null,
                h('h3', null, T('کلید جدید — فقط همین یک‌بار نمایش داده می‌شود', 'New key — shown only once')),
                h('p', { className: 'small-muted' }, T('آن را کپی و در تنظیمات ربات بگذارید. بعد از بستن این کادر دیگر قابل مشاهده نیست.', 'Copy it into your bot settings. It cannot be shown again after closing this box.'))),
                h('button', { className: 'btn ghost', onClick: () => { setApiKeyReveal(null); setApiTest(null); } }, T('بستن', 'Close'))),
            h('div', { className: 'apx-copy key' }, h('code', null, apiKeyReveal), h('button', { className: 'btn xs primary', onClick: () => copy(apiKeyReveal) }, T('کپی کلید', 'Copy key'))),
            h('div', { style: { display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginTop: 10 } },
                h('button', { className: 'btn secondary', disabled: apiTest && apiTest.busy, onClick: () => testKey(apiKeyReveal) }, apiTest && apiTest.busy ? T('در حال تست…', 'Testing…') : T('تست اتصال با این کلید', 'Test connection with this key')),
                h('button', { className: 'btn ghost', onClick: () => copy('PANEL_URL=' + origin + '\nPANEL_API_KEY=' + apiKeyReveal) }, T('کپی تنظیمات آماده (.env)', 'Copy ready config (.env)')),
                apiTest && !apiTest.busy ? h('span', { className: 'apx-badge ' + (apiTest.ok ? 'ok' : 'err') },
                    apiTest.ok ? T('اتصال موفق', 'Connected') + ' · ' + apiTest.ms + 'ms' + (apiTest.data && apiTest.data.panels ? ' · ' + apiTest.data.panels.length + T(' پنل', ' panel(s)') : '')
                        : 'HTTP ' + apiTest.status + ' · ' + ((apiTest.data && (apiTest.data.error || apiTest.data.code)) || T('ناموفق', 'failed'))) : null)) : null;

        // ---- keys table ----
        const statusBadge = k => k.status === 'expired' ? badge('warn', T('منقضی', 'Expired')) : (k.is_active ? badge('ok', T('فعال', 'Active')) : badge('off', T('غیرفعال/باطل', 'Disabled')));
        const permChips = k => {
            const p = k.permissions || [];
            if (p.includes('full_access')) return h('span', { className: 'apx-chip full' }, T('دسترسی کامل', 'Full access'));
            return h('div', { className: 'apx-chips' }, p.slice(0, 3).map(x => h('span', { key: x, className: 'apx-chip' }, permLabel(x))), p.length > 3 ? h('span', { className: 'apx-chip more', title: p.slice(3).map(permLabel).join('، ') }, '+' + (p.length - 3)) : null);
        };
        const rows = apiKeys.map(k => h('tr', { key: k.id },
            h('td', null, h('b', null, k.name), h('div', { className: 'mono apx-sub' }, k.key_prefix + '…')),
            h('td', null, k.owner_name || '—'),
            h('td', null, permChips(k)),
            h('td', null, statusBadge(k), h('div', { className: 'apx-sub' }, k.expires_at ? T('انقضا: ', 'Expires: ') + fmtDate(k.expires_at) : T('بدون انقضا', 'No expiry'))),
            h('td', null, String(k.request_count || 0), h('div', { className: 'apx-sub' }, (k.rate_limit || 120) + T('/دقیقه', '/min'))),
            h('td', { title: fmtTime(k.last_used_at) }, ago(k.last_used_at), k.last_used_ip ? h('div', { className: 'mono apx-sub' }, k.last_used_ip) : null),
            h('td', null, h('div', { className: 'apx-actions' },
                h('button', { className: 'btn xs secondary', onClick: () => toggle(k) }, k.is_active ? T('غیرفعال', 'Disable') : T('فعال', 'Enable')),
                h('button', { className: 'btn xs ghost', onClick: () => editKey(k) }, T('ویرایش', 'Edit')),
                h('button', { className: 'btn xs ghost', onClick: () => logs(k) }, T('گزارش', 'Logs')),
                h('button', { className: 'btn xs danger', onClick: () => remove(k) }, T('ابطال', 'Revoke')),
                h('button', { className: 'btn xs danger', onClick: () => deleteKeyPermanently(k) }, T('حذف', 'Delete'))))));
        if (!rows.length) rows.push(h('tr', { key: 'empty' }, h('td', { colSpan: 7, className: 'empty' }, T('هنوز کلیدی ساخته نشده است. برای اتصال ربات، «ساخت کلید جدید» را بزنید.', 'No keys yet. Click “New key” to connect a bot.'))));
        const manage = h(React.Fragment, null,
            stats, connect, reveal, form,
            h('div', { className: 'card' },
                h('div', { className: 'card-head' },
                    h('div', null, h('h3', null, T('کلیدهای دسترسی', 'Access keys')), h('p', { className: 'small-muted' }, T('هر ربات یک کلید جدا داشته باشد تا در صورت نشت، فقط همان باطل شود.', 'Use one key per bot so a leaked key can be revoked on its own.'))),
                    h('div', { style: { display: 'flex', gap: 8 } },
                        h('button', { className: 'btn secondary', onClick: refresh }, T('بروزرسانی', 'Refresh')),
                        h('button', { className: 'btn primary', onClick: openNew }, T('ساخت کلید جدید', 'New key')))),
                h('div', { className: 'table-wrap' }, h('table', { className: 'table apx-table' },
                    h('thead', null, h('tr', null, [T('نام', 'Name'), T('حساب', 'Account'), T('مجوزها', 'Permissions'), T('وضعیت', 'Status'), T('درخواست‌ها', 'Requests'), T('آخرین استفاده', 'Last used'), T('عملیات', 'Actions')].map(x => h('th', { key: x }, x)))),
                    h('tbody', null, ...rows)))),
            apiKeyLogs ? h('div', { className: 'card' },
                h('div', { className: 'card-head' }, h('h3', null, T('گزارش درخواست‌ها: ', 'Request log: ') + apiKeyLogs.key.name), h('button', { className: 'btn ghost', onClick: () => setApiKeyLogs(null) }, T('بستن', 'Close'))),
                h('div', { className: 'table-wrap' }, h('table', { className: 'table apx-table' },
                    h('thead', null, h('tr', null, [T('زمان', 'Time'), T('متد', 'Method'), T('مسیر', 'Path'), T('کد', 'Status'), 'IP', T('مدت', 'Time')].map(x => h('th', { key: x }, x)))),
                    h('tbody', null, apiKeyLogs.logs.length ? apiKeyLogs.logs.map((l, i) => h('tr', { key: i },
                        h('td', null, fmtTime(l.created_at)), h('td', null, method(l.method)), h('td', { className: 'mono' }, l.path),
                        h('td', null, h('span', { className: 'apx-code ' + (l.status_code < 300 ? 'ok' : (l.status_code < 500 ? 'warn' : 'err')) }, l.status_code)),
                        h('td', { className: 'mono' }, l.ip || '—'), h('td', null, l.duration_ms + 'ms'))) : h('tr', null, h('td', { colSpan: 6, className: 'empty' }, T('هنوز درخواستی ثبت نشده است', 'No requests logged yet'))))))) : null);

        // ---- docs & troubleshooting ----
        const code = txt => h('pre', { className: 'code-block', dir: 'ltr' }, txt);
        const table = (head, body) => h('div', { className: 'table-wrap' }, h('table', { className: 'table apx-table' }, h('thead', null, h('tr', null, head.map(x => h('th', { key: x }, x)))), h('tbody', null, body)));
        const BOT_EP = [['GET', '/api/bot/ping', T('تست اتصال و کلید', 'Connection / key test')], ['GET', '/api/panels/lite', T('فهرست پنل‌ها', 'List panels')], ['GET', '/api/inbounds?panel=ID', T('اینباندهای یک پنل', 'Inbounds of a panel')], ['POST', '/api/clients', T('ساخت کاربر + لینک اشتراک', 'Create client + subscription link')], ['PUT', '/api/clients/{email}', T('تمدید / تغییر حجم / فعال‌سازی', 'Renew / change quota / enable')], ['DELETE', '/api/clients/{email}', T('حذف کاربر', 'Delete client')], ['GET', '/api/clients/{email}/sub?panel=ID', T('لینک اشتراک', 'Subscription link')], ['POST', '/api/clients/{email}/sub/reset', T('لینک اشتراک جدید', 'Reset subscription link')], ['GET', '/api/online-clients', T('کاربران آنلاین', 'Online clients')], ['GET', '/api/admin-usage?admin_id=ID', T('مصرف ادمین', 'Admin usage')]];
        const V1_EP = [['GET', '/system/info', 'system_read'], ['GET', '/system/stats', 'statistics'], ['GET', '/clients', 'clients_read'], ['GET', '/clients/{email}', 'clients_read'], ['POST', '/clients', 'client_management'], ['PUT', '/clients/{email}', 'client_management'], ['DELETE', '/clients/{email}', 'client_management'], ['POST', '/clients/{email}/enable', 'client_management'], ['POST', '/clients/{email}/disable', 'client_management'], ['GET', '/clients/{email}/traffic', 'traffic_management'], ['POST', '/clients/{email}/reset-traffic', 'traffic_management'], ['GET', '/clients/{email}/configs', 'clients_read'], ['GET', '/inbounds', 'inbound_read'], ['GET', '/inbounds/{id}?panel_id=ID', 'inbound_read'], ['GET', '/admins', 'admin_read'], ['GET', '/admins/{id}', 'admin_read'], ['GET', '/logs', 'logs_read'], ['GET', '/transactions', 'transactions_read']];
        const ERR = [['401', 'auth_required', T('کلید ارسال نشده (یا ربات با نام‌کاربری/رمز وصل شده)', 'No key sent (or the bot used username/password)')], ['401', 'api_key_invalid', T('کلید اشتباه است: فاصله/خط اضافه، یا کلید از نصب دیگری', 'Wrong key: stray whitespace, or a key from another install')], ['401', 'api_key_revoked / api_key_expired', T('کلید باطل یا منقضی شده است', 'Key revoked or expired')], ['403', 'permission_denied', T('کلید مجوز این عملیات را ندارد', 'The key lacks the permission for this call')], ['429', 'rate_limited', T('از سقف درخواست در دقیقهٔ کلید گذشته‌اید', 'Per-minute rate limit exceeded')]];
        const docs = h('div', { className: 'apx' },
            h('div', { className: 'card' },
                h('div', { className: 'card-head' }, h('div', null, h('h3', null, T('عیب‌یابی خطای ۴۰۱ در ربات', 'Troubleshooting bot 401 errors')),
                    h('p', { className: 'small-muted' }, T('«احراز هویت پنل ناموفق بود (کد 401)؛ نام کاربری و رمز را بررسی کنید»', '“Panel authentication failed (401)”')))),
                h('ol', { className: 'apx-list' },
                    h('li', null, T('ربات باید با «کلید API» وصل شود، نه نام‌کاربری/رمز پنل. در تنظیمات ربات فیلد API Key / Token را با کلید ساخته‌شده در همین صفحه پر کنید.', 'The bot must use an API key, not the panel username/password. Fill the bot’s API Key / Token field with a key created on this page.')),
                    h('li', null, T('کلید را فقط در هدر X-API-Key یا Authorization: Bearer بفرستید؛ بدون فاصله، گیومه یا خط اضافه.', 'Send the key only via X-API-Key or Authorization: Bearer — no spaces, quotes or line breaks.')),
                    h('li', null, T('آدرس پنل باید دقیقاً همین باشد (http/https و مسیر پایه درست): ', 'The panel URL must be exactly this (correct http/https and base path): ') + origin),
                    h('li', null, T('کلید باید «فعال» و منقضی‌نشده باشد و مجوز لازم (مثلاً مدیریت کاربران برای ساخت کاربر) را داشته باشد.', 'The key must be active, not expired, and have the needed permission (e.g. Client management to create clients).')),
                    h('li', null, T('با دستور زیر از سرور ربات تست کنید؛ پاسخ باید ok:1 باشد:', 'Test from the bot’s server with the command below; the answer should contain ok:1:'))),
                code('curl -i ' + origin + '/api/bot/ping \\\n  -H "X-API-Key: YOUR_API_KEY"')),
            h('div', { className: 'card' },
                h('h3', null, T('احراز هویت', 'Authentication')),
                h('p', { className: 'small-muted' }, T('هر کلید با پیشوند amp_ شروع می‌شود و هم روی endpointهای ربات و هم روی API نسخه ۱ کار می‌کند.', 'Keys start with amp_ and work on both the bot endpoints and API v1.')),
                code('X-API-Key: YOUR_API_KEY\n# or\nAuthorization: Bearer YOUR_API_KEY\nContent-Type: application/json   # required for POST/PUT/DELETE')),
            h('div', { className: 'card' }, h('h3', null, T('Endpointهای ربات فروش', 'Sales-bot endpoints')), h('p', { className: 'small-muted' }, T('Base URL: ', 'Base URL: ') + origin),
                table([T('متد', 'Method'), T('مسیر', 'Path'), T('توضیح', 'Description')], BOT_EP.map(([m, p, d]) => h('tr', { key: m + p }, h('td', null, method(m)), h('td', { className: 'mono' }, p), h('td', null, d))))),
            h('div', { className: 'card' }, h('h3', null, T('API نسخه ۱', 'API v1')), h('p', { className: 'small-muted' }, 'Base URL: ' + v1Base),
                table([T('متد', 'Method'), T('مسیر', 'Path'), T('مجوز لازم', 'Required permission')], V1_EP.map(([m, p, perm]) => h('tr', { key: m + p }, h('td', null, method(m)), h('td', { className: 'mono' }, p), h('td', null, h('span', { className: 'apx-chip' }, perm)))))),
            h('div', { className: 'card' }, h('h3', null, T('کدهای خطا', 'Error codes')),
                table([T('وضعیت', 'HTTP'), T('کد', 'Code'), T('معنی', 'Meaning')], ERR.map(([s, c, d]) => h('tr', { key: c }, h('td', null, h('span', { className: 'apx-code ' + (s === '401' || s === '403' ? 'warn' : 'err') }, s)), h('td', { className: 'mono' }, c), h('td', null, d))))),
            h('div', { className: 'card' }, h('h3', null, T('نمونه‌ها', 'Examples')),
                h('h4', null, T('ساخت کاربر (curl)', 'Create a client (curl)')),
                code('curl -X POST ' + origin + '/api/clients \\\n  -H "X-API-Key: YOUR_API_KEY" -H "Content-Type: application/json" \\\n  -d \'{"name":"user1","panel":"main","volume":10,"days":30,"inbounds":[1]}\''),
                h('h4', null, 'Python'),
                code("import requests\nBASE = '" + origin + "'\nH = {'X-API-Key': 'YOUR_API_KEY'}\nr = requests.get(f'{BASE}/api/bot/ping', headers=H, timeout=20)\nr.raise_for_status()\nprint(r.json())")));
        const tabs = [['manage', T('مدیریت کلیدها', 'Keys')], ['docs', T('مستندات و عیب‌یابی', 'Docs & troubleshooting')]];
        return h('div', { className: 'apx' },
            h('div', { className: 'settings-tabs', role: 'tablist' }, tabs.map(([id, label]) => h('button', { key: id, type: 'button', role: 'tab', className: 'tc-tab' + (apiInnerTab === id ? ' on' : ''), onClick: () => setApiInnerTab(id) }, label))),
            apiInnerTab === 'docs' ? docs : manage);
    };
    const renderSettings = () => {
        const groups = window.SettingsLayout.groupsFor(me, rtl);
        const activeGroup = groups.find(g => g.items.some(it => it.id === settingsTab)) || groups[0];
        let content;
        if (settingsTab === 'security') content = React.createElement(window.TotpSettings.SecuritySettings, { rtl, api, notify });
        else if (!owner && settingsTab === 'api' && me?.permissions?.manage_own_api_keys === true) content = React.createElement(MyApiPanel, { api, notify, rtl, appBasePath });
        else if (!owner && settingsTab === 'brand') content = React.createElement(window.MyBranding.BrandSettings, { rtl, api, notify });
        else if (!owner && settingsTab !== 'theme') content = React.createElement('div',{className:'card empty'},t('noPermission'));
        else if (settingsTab === 'theme') content = renderGeneralSettings();
        else if (settingsTab === 'subscription') content = renderSubscriptionSettings();
        else if (settingsTab === 'notifications') content = renderPanelNotifications();
        else if (settingsTab === 'autoCleanup') content = renderAutoCleanup();
        else if (settingsTab === 'backup') content = renderBackup();
        else if (settingsTab === 'telegram') content = renderTelegram();
        else if (settingsTab === 'panelAddress') content = renderPanelAddress();
        else if (settingsTab === 'logs') content = renderAudit();
        else if (settingsTab === 'rolePermissions') content = renderRolePermissions();
        else if (settingsTab === 'api') content = renderApiSettings();
        else content = React.createElement('div',{className:'card'},React.createElement('h3',null,'AMPanel'),React.createElement('p',{className:'small-muted'},'AMPanel · Stable VPN'),React.createElement('p',{className:'small-muted'},'Version information is not exposed by the current backend.'));
        return React.createElement('div',{className:'page'},
            React.createElement('div',{className:'eyebrow'},'SYSTEM CONFIGURATION'),
            React.createElement('h3',{style:{margin:'0 0 14px'}},rtl?'تنظیمات':'Settings'),
            React.createElement('div',{className:'settings-tabs settings-groups',role:'tablist','aria-label':rtl?'دسته‌های تنظیمات':'Settings categories'},
                groups.map(g=>React.createElement('button',{key:g.id,type:'button',className:'tc-tab'+(g===activeGroup?' on':''),role:'tab','aria-selected':g===activeGroup,onClick:()=>{ if (g!==activeGroup) setSettingsTab(g.items[0].id); }},g.label))),
            activeGroup.items.length>1 ? React.createElement('div',{className:'settings-tabs settings-items',role:'tablist','aria-label':activeGroup.label},
                activeGroup.items.map(it=>React.createElement('button',{key:it.id,type:'button',className:'tc-tab'+(settingsTab===it.id?' on':''),role:'tab','aria-selected':settingsTab===it.id,onClick:()=>setSettingsTab(it.id)},React.createElement(Ico,{n:it.icon,size:15}),it.label))) : null,
            content);
    };
    const renderModal = () => {
        if (!modal)
            return null;
        let title = '', body = null;
        const kind = modal.kind;
        if (kind === 'client') {
            title = t('newClient');
            body = clientForm();
        }
        if (kind === 'bulkAdd') {
            title = rtl ? 'ساخت گروهی کاربران' : 'Add Bulk Clients';
            const inbs = data.inbounds || [];
            body = modal.results ? React.createElement('div',{className:'bulk-results'},
                React.createElement('div',{className:'bulk-result-summary',style:{display:'flex',alignItems:'center',justifyContent:'space-between',gap:10,flexWrap:'wrap'}},
                    React.createElement('span',null,`${modal.results.filter(x=>x.success).length} / ${modal.results.length} ${rtl?'ساخته‌شده':'created'}`),
                    React.createElement('button',{type:'button',className:'btn secondary',disabled:!modal.results.some(x=>x.success&&String(x.link||'').trim()),onClick:()=>copy(modal.results.filter(x=>x.success&&String(x.link||'').trim()).map(x=>String(x.link).trim()).join('\n'))},React.createElement(Ico,{n:'copy',size:14}),rtl?'کپی همه لینک‌ها':'Copy all links')),
                modal.results.map((r,i)=>React.createElement('div',{className:'bulk-result-row',key:i},React.createElement('div',null,React.createElement('strong',null,r.name),r.error&&React.createElement('small',{className:'error-text'},r.error),r.coefError&&React.createElement('small',{className:'error-text'},(rtl?'خطای ضریب: ':'Coefficient error: ')+r.coefError)),r.success&&r.link?React.createElement('div',{className:'bulk-link-actions'},React.createElement('input',{readOnly:true,value:r.link}),React.createElement('button',{className:'btn secondary',onClick:()=>copy(r.link)},rtl?'کپی':'Copy')):null))) : React.createElement('div',{className:'form-grid'},
                field('prefix',rtl?'پیشوند نام کاربران':'Username prefix','text','user'),
                field('count',rtl?'تعداد کاربران (حداکثر ۱۰۰)':'Number of clients (max 100)','number','10',{attrs:{min:1,max:100}}),
                field('panel',rtl?'پنل':'Panel','select','',{options:data.panels.map(p=>({value:p.id,label:p.name})),defaultValue:data.panels[0]?.id}),
                React.createElement('div',{className:'field full bulk-inbound-field'},React.createElement('label',null,(rtl?'اینباندها':'Attached inbounds')+' · '+(form.inbounds||[]).length+' '+(rtl?'انتخاب‌شده':'selected')),React.createElement('div',{className:'bulk-inbound-actions'},React.createElement('button',{type:'button',className:'btn secondary',onClick:()=>setForm(f=>({...f,inbounds:inbs.map(i=>Number(i.id))}))},rtl?'انتخاب همه':'Select all'),React.createElement('button',{type:'button',className:'btn ghost',onClick:()=>setForm(f=>({...f,inbounds:[]}))},rtl?'پاک کردن همه':'Clear all')),React.createElement('div',{className:'inbound-checklist bulk-inbound-list'},inbs.map(i=>{const id=Number(i.id),picked=(form.inbounds||[]).map(Number).includes(id);return React.createElement('label',{key:id,className:'inbound-option '+(picked?'selected':'')},React.createElement('input',{type:'checkbox',checked:picked,onChange:e=>setForm(f=>({...f,inbounds:e.target.checked?[...new Set([...(f.inbounds||[]).map(Number),id])]: (f.inbounds||[]).filter(x=>Number(x)!==id)}))}),React.createElement('span',null,React.createElement('strong',null,i.remark||i.tag||i.protocol||'Inbound'),React.createElement('small',null,`${i.protocol||''} · ${i.port||''} · ID ${id}`)))})),!inbs.length&&React.createElement('small',{className:'hint'},rtl?'برای پنل انتخاب‌شده اینباندی در دسترس نیست.':'No inbounds available for this panel.')),
                field('volume',rtl?'حجم هر کاربر (GB)':'Quota per client (GB)','number','10',{attrs:{min:0,step:'any'}}),
                field('days',rtl?'مدت اشتراک (روز)':'Subscription duration (days)','number','30',{attrs:{min:1}}),
                field('start_after_first_use',rtl?'شروع مدت از اولین اتصال':'Start duration on first connection','checkbox','',{full:true,checkLabel:rtl?'فعال‌سازی شروع پس از اولین اتصال':'Enable start after first connection',hint:rtl?'با فعال‌کردن این گزینه، شمارش مدت اشتراک هر کاربر از اولین اتصال او آغاز می‌شود.':'When enabled, each client’s subscription countdown begins on its first connection.'}),
                field('coef',rtl?'ضریب مصرف':'Usage coefficient','number','1',{attrs:{min:0,max:1000,step:'any'}}),
                field('pad',rtl?'تعداد رقم شماره':'Number padding','number','2',{attrs:{min:1,max:6}}),
                React.createElement('div',{className:'field full bulk-preview'},rtl?'نمونه نام‌ها: user_01، user_02، user_03 ...':'Names preview: user_01, user_02, user_03 ...'));
        }
        if (kind === 'bulkInbounds') {
            title = rtl ? 'ویرایش گروهی پنل‌ها و منابع' : 'Bulk panel & resource editor';
            body = React.createElement('div', { className: 'form-grid' },
                React.createElement('div', { className: 'field full' },
                    React.createElement('label', null, rtl ? 'عملیات' : 'Action'),
                    React.createElement('select', { value: form.bulk_inbound_action || 'add', onChange: e => setForm(f => ({ ...f, bulk_inbound_action: e.target.value })) },
                        [['add', rtl ? 'افزودن به کاربران (بدون حذف)' : 'Add to clients'], ['remove', rtl ? 'حذف از کاربران' : 'Remove from clients'], ['replace', rtl ? 'جایگزینی روی پنل‌های انتخابی' : 'Replace on selected panels']].map(([v, l]) => React.createElement('option', { key: v, value: v }, l)))),
                mpPickerSection(),
                React.createElement('small', { className: 'hint field full' }, rtl ? 'فقط روی پنل‌های انتخاب‌شده تغییر اعمال می‌شود؛ پنل‌های دیگر هر کاربر دست نمی‌خورند.' : 'Changes apply only to the selected panels; other panels of each client stay untouched.'));
        }
        if (kind === 'editClient') {
            title = t('edit') + ' · ' + modal.item.email;
            body = React.createElement("div", { className: "form-grid" },
                (() => { const pg = (modal.item.panels || []).filter(p => p.pg).map(p => p.name);
                    return field('new_email', rtl ? 'نام کاربر' : 'Client name', 'text', '', { full: true, attrs: { disabled: pg.length > 0 }, hint: pg.length ? (rtl ? 'نام قابل تغییر نیست، چون کاربر روی پاسارگارد است: ' : 'The name cannot be changed: the client is on PasarGuard: ') + pg.join('، ') : (rtl ? 'با ذخیره، نام روی همه پنل‌های این کاربر تغییر می‌کند.' : 'Saving renames the client on all of its panels.') }); })(),
                mpPickerSection(),
                field('volume', t('volumeGb'), 'number', String(form.volume ?? 0), { hint: rtl ? 'صفر یعنی نامحدود' : 'Zero means unlimited' }),
                (owner || me?.can_set_client_coef) && field('coef', rtl ? 'ضریب مصرف' : 'Usage coefficient', 'number', String(form.coef ?? me?.coef ?? 1), { attrs: { min: '0.000001', max: '1000', step: 'any' }, hint: rtl ? 'ضریب اختصاصی کلاینت؛ در غیر این صورت ضریب ادمین اعمال می‌شود.' : 'Client override; otherwise the admin coefficient is applied.' }),
                owner &&                 owner && React.createElement("div", { className: "field full" },
                    React.createElement("label", null, rtl ? 'ادمین مسئول کلاینت' : 'Responsible administrator'),
                    React.createElement("select", { value: String(form.admin_id ?? modal.item.admin_id ?? 0), onChange: e => setForm(f => ({ ...f, admin_id: String(e.target.value) })) },
                        React.createElement("option", { value: "0" }, rtl ? 'بدون ادمین' : 'Unassigned'),
                        data.admins.filter(a => a.active !== false).map(a => React.createElement("option", { key: String(a.id), value: String(a.id) }, a.username))),
                    React.createElement("small", { className: "hint" }, rtl ? 'با ذخیره، مالکیت کلاینت و گروه متناظر پنل همگام می‌شود。' : 'Saving also transfers ownership and synchronizes the matching panel group.')),
                field('days', t('days'), 'number', String(form.days ?? 0), { hint: rtl ? 'صفر یعنی بدون انقضا' : 'Zero means no expiry' }),
                field('limit_ip', rtl ? 'محدودیت IP' : 'IP Limit', 'number', rtl ? 'خالی = بدون تغییر' : 'empty = keep'),
                field('hwid_limit', rtl ? 'محدودیت HWID' : 'HWID Limit', 'number', rtl ? 'خالی = بدون تغییر' : 'empty = keep'),
                field('comment', rtl ? 'توضیحات' : 'Comment', 'text', rtl ? 'خالی = بدون تغییر' : 'empty = keep'),
                field('group', rtl ? 'گروه' : 'Group', 'text', rtl ? 'خالی = بدون تغییر' : 'empty = keep'),
                field('tg_id', rtl ? 'آیدی تلگرام' : 'Telegram user ID', 'number', rtl ? 'خالی = بدون تغییر' : 'empty = keep'),
                field('enable', t('enabled'), 'checkbox', '', { checkLabel: t('active') }));
        }
        if (kind === 'admin') {
            title = t('newAdmin');
            body = React.createElement("div", { className: "form-grid" },
                field('username', t('username')),
                passwordField('password', t('password'), rtl ? 'رمز قوی وارد کنید' : 'Enter a strong password'),
                field('max_clients', t('maxClients'), 'number', '0'),
                field('volume', t('quota'), 'number', '0', { full: true }),
                field('coef', rtl ? 'ضریب مصرف ادمین' : 'Admin usage coefficient', 'number', '1', { attrs: { min: '0.000001', max: '1000', step: 'any' } }),
                React.createElement('div', { className: 'field full' }, React.createElement('label', null, rtl ? 'نوع حساب' : 'Account type'), React.createElement('select', { value: form.account_type || 'admin', onChange: e => setForm(f => ({ ...f, account_type: e.target.value, permissions: { ...(rolePerms[e.target.value] || {}) } })) }, React.createElement('option', { value: 'admin' }, rtl ? 'ادمین' : 'Administrator'), React.createElement('option', { value: 'manager' }, rtl ? 'مدیر' : 'Manager'))),
                accountPolicyBlock(),
                adminInboundBlock(),
                field('can_set_client_coef', rtl ? 'اجازه تعیین ضریب جداگانه برای کاربران' : 'Allow per-client coefficient', 'checkbox', '', { checkLabel: rtl ? 'ادمین بتواند برای هر کاربر ضریب جداگانه تعیین کند' : 'Admin may set a separate coefficient per client' }),
                );
        }
        if (kind === 'adminCredit') {
            const h = React.createElement, L = (en, fa) => rtl ? fa : en;
            const live = (data.admins || []).find(x => Number(x.id) === Number(modal.item.id)) || modal.item;
            const before = Math.max(0, Number(live.remaining_gb ?? live.volume) || 0);
            const amt = Number(String(form.amount || '').replace(/,/g, '')) || 0;
            const mode = form.mode || 'add';
            const after = mode === 'add' ? before + amt : mode === 'sub' ? before - amt : amt;
            const bad = mode === 'sub' && amt > before + 1e-9;
            const modes = [['add', L('Add', 'افزودن'), '+'], ['sub', L('Subtract', 'کسر'), '−'], ['set', L('Set exact', 'تعیین مقدار'), '=']];
            title = L('Adjust credit', 'تنظیم حجم') + ' · ' + modal.item.username;
            body = h('div', { className: 'ad2-credit' },
                h('div', { className: 'ad2-seg', role: 'tablist' }, modes.map(([id, label, sym]) => h('button', { key: id, type: 'button', role: 'tab', 'aria-selected': mode === id, className: mode === id ? 'on ' + id : id, onClick: () => setForm(f => ({ ...f, mode: id })) }, h('i', null, sym), label))),
                h('div', { className: 'field' },
                    h('label', null, mode === 'set' ? L('New balance (GB)', 'موجودی جدید (GB)') : L('Amount (GB)', 'مقدار (GB)')),
                    h('input', { type: 'number', inputMode: 'decimal', min: 0, step: 'any', autoFocus: true, dir: 'ltr', value: form.amount ?? '', placeholder: '0', onChange: e => setForm(f => ({ ...f, amount: e.target.value })) })),
                mode !== 'set' && h('div', { className: 'ad2-quick' }, [10, 50, 100, 500, 1000].map(v => h('button', { key: v, type: 'button', className: 'ad2-quick-btn', onClick: () => setForm(f => ({ ...f, amount: String((Number(f.amount) || 0) + v) })) }, '+' + v))),
                h('div', { className: 'ad2-preview' + (bad ? ' bad' : '') },
                    h('div', null, h('small', null, L('Now', 'فعلی')), h('b', { dir: 'ltr' }, before.toFixed(2) + ' GB')),
                    h('span', { className: 'ad2-arrow', 'aria-hidden': true }, rtl ? '←' : '→'),
                    h('div', null, h('small', null, L('After', 'بعد از اعمال')), h('b', { dir: 'ltr' }, bad ? '—' : Math.max(0, after).toFixed(2) + ' GB'))),
                bad && h('div', { className: 'ad2-warn' }, L('The amount is larger than the remaining credit.', 'مقدار از اعتبار باقی‌مانده بیشتر است.')),
                h('div', { className: 'field' },
                    h('label', null, L('Note (optional)', 'یادداشت (اختیاری)')),
                    h('input', { maxLength: 200, value: form.note || '', placeholder: L('e.g. cash payment, correction…', 'مثلاً پرداخت نقدی، اصلاح…'), onChange: e => setForm(f => ({ ...f, note: e.target.value })) })),
                h('small', { className: 'hint' }, L('Every change is saved in the credit log and the audit log.', 'هر تغییر در تاریخچهٔ حجم و گزارش فعالیت ثبت می‌شود.')));
        }
        if (kind === 'editAdmin') {
            title = t('edit') + ' · ' + modal.item.username;
            body = React.createElement("div", { className: "form-grid" },
                field('max_clients', t('maxClients'), 'number'),
                React.createElement('div', { className: 'field' }, React.createElement('label', null, rtl ? 'اعتبار حجمی (GB)' : 'Traffic credit (GB)'),
                    React.createElement('input', { type: 'number', min: 0, step: 'any', inputMode: 'decimal', dir: 'ltr', value: form.volume ?? '', onChange: e => setForm(f => ({ ...f, volume: e.target.value })) }),
                    React.createElement('small', { className: 'hint' }, rtl ? 'مقدار جدید در تاریخچه‌ی اعتبار ثبت می‌شود. با صفر شدن اعتبار، کاربران فعال این ادمین روی پنل غیرفعال می‌شوند.' : 'The new amount is recorded in the credit history. At zero credit, this admin’s clients are disabled on the panels.')),
                field('coef', rtl ? 'ضریب مصرف ادمین' : 'Admin usage coefficient', 'number', String(form.coef ?? modal.item.coef ?? 1), { attrs: { min: '0.000001', max: '1000', step: 'any' } }),
                React.createElement('div', { className: 'field full' }, React.createElement('label', null, rtl ? 'نوع حساب' : 'Account type'), React.createElement('select', { value: form.account_type || 'admin', onChange: e => setForm(f => ({ ...f, account_type: e.target.value })) }, React.createElement('option', { value: 'admin' }, rtl ? 'ادمین' : 'Administrator'), React.createElement('option', { value: 'manager' }, rtl ? 'مدیر' : 'Manager'))),
                accountPolicyBlock(),
                adminInboundBlock(),
                field('can_set_client_coef', rtl ? 'اجازه تعیین ضریب جداگانه برای کاربران' : 'Allow per-client coefficient', 'checkbox', '', { checkLabel: rtl ? 'ادمین بتواند برای هر کاربر ضریب جداگانه تعیین کند' : 'Admin may set a separate coefficient per client' }),
                passwordField('password', t('password'), rtl ? 'فقط برای تغییر رمز وارد کنید' : 'Enter only to change password', true),
                field('active', t('enabled'), 'checkbox', '', { checkLabel: t('active') }),
                );
        }
        if (kind === 'panel') {
            title = t('newPanel');
            const isPg = form.ptype === 'pasarguard';
            body = React.createElement("div", { className: "form-grid" },
                field('name', t('name'), 'text', 'Production node'),
                React.createElement("div", { className: "field" },
                    React.createElement("label", null, rtl ? 'نوع پنل' : 'Panel type'),
                    React.createElement("select", { value: form.ptype || 'xui', onChange: e => setForm(f => ({ ...f, ptype: e.target.value })) },
                        React.createElement("option", { value: "xui" }, '3x-ui'),
                        React.createElement("option", { value: "pasarguard" }, 'PasarGuard')),
                    React.createElement("small", { className: "hint" }, rtl ? 'نوع API پنل مقصد؛ بعد از ثبت کاربر، نوع قابل تغییر نیست.' : 'Destination panel API type; locked once users are attached.')),
                field('enabled', rtl ? 'وضعیت' : 'State', 'checkbox', '', { checkLabel: rtl ? 'پنل فعال باشد' : 'Panel enabled', hint: rtl ? 'پنل غیرفعال در انتخاب پنل‌ها هنگام ساخت کاربر دیده نمی‌شود.' : 'Disabled panels are excluded from the client form.' }),
                field('url', isPg ? (rtl ? 'آدرس پنل پاسارگارد' : 'PasarGuard panel URL') : t('url'), 'text', isPg ? 'https://pg.example.com:8000' : 'https://example.com:2053', isPg ? { full: true, hint: rtl ? 'فقط آدرس و پورت پنل (بدون /dashboard). مثال: https://pg.example.com:8000' : 'Address and port only (no /dashboard). e.g. https://pg.example.com:8000' } : undefined),
                ...(isPg ? [] : [field('port', t('port'), 'number', ''), field('base_path', t('basePath'), 'text', '/base')]),
                field('username', isPg ? (rtl ? 'نام کاربری ادمین پاسارگارد' : 'PasarGuard admin username') : t('panelUser')),
                field('password', isPg ? (rtl ? 'رمز ادمین پاسارگارد' : 'PasarGuard admin password') : t('panelPass'), 'password'),
                field('api_token', isPg ? (rtl ? 'کلید API (اختیاری؛ جایگزین رمز)' : 'API key (optional; instead of password)') : t('apiToken'), 'password', '', { full: true }),
                ...(isPg ? [] : [field('host', t('host'), 'text', 'node.example.com'), field('sub_url', t('subUrl'), 'text', 'https://example.com/sub/')]),
                field('verify', t('verifySsl'), 'checkbox', '', { full: true, checkLabel: t('verifySsl') }),
                React.createElement("div", { className: "field full" },
                    React.createElement("small", { className: "hint" }, rtl ? 'پاسارگارد: توکن JWT خودکار از /api/admin/token گرفته می‌شود یا کلید API با هدر X-API-Key استفاده می‌شود. رمزها رمزنگاری‌شده ذخیره می‌شوند و هرگز به فرانت برنمی‌گردند.' : 'PasarGuard: a JWT is fetched from /api/admin/token automatically, or use an API key (X-API-Key header). Secrets are stored encrypted and never sent back to the UI.')));
        }
        if (kind === 'editPanel') {
            title = t('edit') + ' · ' + modal.item.name;
            const isPgE = (form.ptype || modal.item.ptype || 'xui') === 'pasarguard';
            body = React.createElement("div", { className: "form-grid" },
                field('name', t('name')),
                React.createElement("div", { className: "field" },
                    React.createElement("label", null, rtl ? 'نوع پنل' : 'Panel type'),
                    React.createElement("select", { value: form.ptype || modal.item.ptype || 'xui', onChange: e => setForm(f => ({ ...f, ptype: e.target.value })) },
                        React.createElement("option", { value: "xui" }, '3x-ui'),
                        React.createElement("option", { value: "pasarguard" }, 'PasarGuard')),
                    React.createElement("small", { className: "hint" }, rtl ? 'تغییر نوع فقط وقتی کاربری به این پنل وصل نباشد پذیرفته می‌شود.' : 'The type can only change while no user is attached to this panel.')),
                field('url', isPgE ? (rtl ? 'آدرس پنل پاسارگارد' : 'PasarGuard panel URL') : t('url'), 'text', '', isPgE ? { full: true } : undefined),
                ...(isPgE ? [] : [field('port', t('port'), 'number', ''), field('base_path', t('basePath'), 'text', '/base')]),
                field('username', isPgE ? (rtl ? 'نام کاربری ادمین پاسارگارد' : 'PasarGuard admin username') : t('panelUser')),
                field('password', isPgE ? (rtl ? 'رمز ادمین پاسارگارد' : 'PasarGuard admin password') : t('panelPass'), 'password', 'Leave blank to keep current'),
                field('api_token', isPgE ? (rtl ? 'کلید API (اختیاری)' : 'API key (optional)') : t('apiToken'), 'password', 'Leave blank to keep current'),
                ...(isPgE ? [] : [field('host', t('host')), field('sub_url', t('subUrl'))]),
                field('verify', t('verifySsl'), 'checkbox', '', { full: true, checkLabel: t('verifySsl') }));
        }
        if (kind === 'usage') {
            const u = modal.usage || {};
            const pct = u.quota_bytes > 0 ? Math.min(100, Math.round((u.used_bytes || 0) / u.quota_bytes * 100)) : 0;
            const gb = b => (b || 0) / (1024 * 1024 * 1024);
            const fmt = b => u.quota_bytes > 0 ? gb(b).toFixed(2) + ' GB' : '∞';
            const th = (txt) => React.createElement("th", { key: txt }, txt);
            const heads = [rtl ? 'پنل' : 'Panel', rtl ? 'نوع' : 'Type', rtl ? 'مصرف' : 'Used',
                rtl ? 'سهمیه پنل' : 'Panel quota', rtl ? 'وضعیت' : 'Status', rtl ? 'آخرین همگام‌سازی' : 'Last sync'].map(th);
            const row = (pp) => {
                const cells = [
                    React.createElement("td", { key: 'n' }, pp.name),
                    React.createElement("td", { key: 't' }, pp.ptype === 'pasarguard' ? 'PasarGuard' : '3x-ui'),
                    React.createElement("td", { key: 'u', className: "mono" }, fmt(pp.used_bytes)),
                    React.createElement("td", { key: 'q', className: "mono" }, pp.total_bytes > 0 ? fmt(pp.total_bytes) : (rtl ? 'نامحدود' : '∞')),
                    React.createElement("td", { key: 's' }, pp.reachable
                        ? React.createElement("span", { className: "tag ok" }, rtl ? 'متصل' : 'online')
                        : React.createElement("span", { className: "tag er", title: pp.error || '' }, rtl ? 'قطع' : 'down')),
                    React.createElement("td", { key: 'ts', className: "muted" },
                        pp.synced_at ? new Date(pp.synced_at * 1000).toLocaleString(rtl ? 'fa-IR' : undefined) : '—'),
                ];
                return React.createElement("tr", { key: pp.panel_id }, cells);
            };
            title = (rtl ? 'مصرف تفکیک‌شده' : 'Usage breakdown') + ' · ' + modal.item.email;
            const agg = React.createElement("div", { className: "usage-agg" },
                React.createElement("div", { className: "usage-line" },
                    React.createElement("strong", null, rtl ? 'مصرف کل: ' : 'Total used: '),
                    fmt(u.used_bytes),
                    React.createElement("span", { className: "muted" },
                        ' / ' + (u.quota_bytes > 0 ? fmt(u.quota_bytes) : (rtl ? 'نامحدود' : 'Unlimited')))),
                u.quota_bytes > 0 ? React.createElement("div", { className: "progress", style: { margin: '8px 0' } },
                    React.createElement("span", { className: pct >= 90 ? 'critical' : pct >= 70 ? 'warning' : '', style: { width: pct + '%' } })) : null,
                React.createElement("div", { className: "usage-line" },
                    React.createElement("strong", null, rtl ? 'باقی‌مانده مشترک: ' : 'Shared remaining: '),
                    u.quota_bytes > 0 ? fmt(u.remaining_bytes) : (rtl ? 'نامحدود' : 'Unlimited'),
                    React.createElement("span", { className: "muted" },
                        ' · ' + (rtl ? 'مدل همگام‌سازی: ' : 'Sync mode: ') + (u.shared_mode || 'strict'))));
            const errs = (u.panel_errors || []).length ? React.createElement("div", { className: "usage-err" },
                u.panel_errors.map((pe, i) => React.createElement("div", { key: i, className: "err-row" },
                    (pe.name || ('#' + pe.panel_id)) + ': ' + (pe.error || (rtl ? 'در دسترس نیست' : 'unreachable'))))) : null;
            const table = React.createElement("table", { className: "usage-table" },
                React.createElement("thead", null, React.createElement("tr", null, heads)),
                React.createElement("tbody", null, (u.panels || []).map(row)));
            body = React.createElement("div", null, agg, errs, table);
        }
        if (kind === 'configs') {
            title = (rtl ? 'کانفیگ‌های اتصال' : 'Connection configurations') + ' · ' + modal.item.email;
            body = React.createElement("div", null, modal.configs?.length ? modal.configs.map((c, i) => React.createElement("div", { className: "config-card", key: c.link || i },
                React.createElement("div", { className: "card-head" },
                    React.createElement("div", null,
                        React.createElement("h3", null, c.name || ('Configuration ' + (i + 1))),
                        React.createElement("p", { className: "mono", style: { overflowWrap: 'anywhere' } }, c.link))),
                React.createElement("button", { className: "btn secondary", onClick: () => copy(c.link) }, rtl ? 'کپی کانفیگ' : 'Copy configuration'))) : React.createElement("div", { className: "empty" },
                React.createElement("strong", null, rtl ? 'کانفیگی از سرور دریافت نشد' : 'No configurations returned by the server')));
        }
        if (kind === 'sub') {
            title = t('subLink') + ' · ' + modal.item.email;
            body = React.createElement("div", { className: "subscription-content" },
                modal.result?.local_warning && React.createElement("p", { className: "small-muted", style: { color: 'var(--warning)' } }, "\u26A0 PUBLIC_URL is not configured; this link may not be reachable externally."),
                React.createElement("div", { className: "field" },
                    React.createElement("label", null, t('subLink')),
                    React.createElement("input", { readOnly: true, value: modal.result?.link || '' })),
                modal.result?.qr && React.createElement("div", { style: { display: 'grid', placeItems: 'center', padding: 18 } },
                    React.createElement("img", { src: modal.result.qr, alt: "QR", style: { width: 200, maxWidth: '100%', background: '#fff', padding: 8, borderRadius: 12 } })),
                modal.result?.wireguard?.length > 0 && React.createElement("div", { className: "wg-configs" },
                    React.createElement("h4", null, "WireGuard"),
                    modal.result.wireguard.map((w, i) => React.createElement("div", { key: i, className: "wg-config", style: { padding: '10px 0', borderTop: '1px solid var(--line)' } },
                        React.createElement("div", { className: "small-muted" }, (w.remark || ('#' + w.inbound_id)) + (w.enabled ? '' : (rtl ? ' · غیرفعال' : ' · disabled'))),
                        w.enabled && w.conf ? React.createElement(React.Fragment, null,
                            w.qr && React.createElement("div", { style: { display: 'grid', placeItems: 'center', padding: 12 } },
                                React.createElement("img", { src: w.qr, alt: "WireGuard QR", style: { width: 200, maxWidth: '100%', background: '#fff', padding: 8, borderRadius: 12 } })),
                            React.createElement("div", { className: "subscription-actions" },
                                React.createElement("button", { className: "btn primary", onClick: () => downloadTextFile(('wg-' + (w.remark || w.inbound_id) + '-' + modal.item.email).replace(/[^A-Za-z0-9._-]+/g, '_') + '.conf', w.conf) },
                                    rtl ? 'دانلود .conf' : 'Download .conf'),
                                React.createElement("button", { className: "btn secondary", onClick: () => copy(w.conf) }, t('copy')))) : null))),
                React.createElement("div", { className: "subscription-actions" },
                    React.createElement("button", { className: "btn primary", onClick: () => window.open(modal.result?.link, '_blank', 'noopener,noreferrer') },
                        "\u2197 ",
                        rtl ? 'باز کردن صفحه اشتراک' : 'Open subscription page'),
                    React.createElement("button", { className: "btn secondary", onClick: () => copy(modal.result?.link || '') },
                        "\u25A3 ",
                        t('copy')),
                    React.createElement("button", { className: "btn secondary", onClick: () => confirmResetTraffic(modal.item) }, rtl ? 'ریست ترافیک' : 'Reset traffic')));
        }
        return React.createElement("div", { className: "modal-backdrop", onMouseDown: e => { if (e.target === e.currentTarget)
                setModal(null); } },
            React.createElement("div", { className: kind === 'sub' ? "modal subscription-modal" : "modal", role: "dialog", "aria-modal": "true" },
                React.createElement("div", { className: "modal-head" },
                    React.createElement("h3", null, title),
                    React.createElement("button", { className: "iconbtn", onClick: () => setModal(null) }, "\u2715")),
                body,
                busy && React.createElement("div", { className: "save-progress", role: "progressbar", "aria-label": rtl ? 'در حال ذخیره' : 'Saving' }, React.createElement("i", null)),
                React.createElement("div", { className: "modal-foot", style: kind === 'sub' ? { display: 'none' } : undefined },
                    React.createElement("button", { className: "btn secondary", onClick: () => setModal(null) }, t('cancel')),
                    !['sub', 'configs', 'usage'].includes(kind) && !(kind==='bulkAdd' && modal.results) && React.createElement("button", { className: "btn primary", disabled: busy, onClick: submitModal }, busy ? React.createElement(React.Fragment, null, React.createElement("span", { className: "save-spinner", "aria-hidden": true }), t('loading')) : kind === 'bulkAdd' ? (rtl?'ساخت کاربران':'Create clients') : kind === 'client' || kind === 'admin' || kind === 'panel' ? t('create') : kind === 'adminCredit' ? (rtl ? 'اعمال تغییر' : 'Apply') : t('save')))));
    };
    if (!me)
        return React.createElement("div", { className: "app login-page", dir: rtl ? 'rtl' : 'ltr', "data-theme": theme, "data-bg": animations ? bg : 'off', "data-mode":resolvedMode, "data-style":themeStyle, "data-base":baseColor, "data-accent":accent, "data-radius":radius, style: Object.assign({ '--fx': intensity / 100 }, customAccentStyle) },
            React.createElement("div", { className: "ambient login-ambient" },
                React.createElement("div", { className: "orb" }),
                React.createElement("div", { className: "orb two" }),
                React.createElement("div", { className: "gridfx" }),
                React.createElement("div", { className: "particles" })),
            React.createElement("div", { className: "login-controls" },
                React.createElement("div", { className: "login-language-wrap" },
                    React.createElement("button", { type: "button", className: "login-icon-button login-lang", "aria-label": rtl ? 'تغییر زبان' : 'Change language', title: rtl ? 'تغییر زبان' : 'Change language', "aria-haspopup": "menu", "aria-expanded": loginLangOpen, onClick: () => setLoginLangOpen(v => !v) },
                        React.createElement(Ico, { n: "language", size: 19 })),
                    loginLangOpen && React.createElement("div", { className: "login-language-menu", role: "menu" },
                        React.createElement("button", { type: "button", role: "menuitemradio", "aria-checked": lang === 'fa', className: "login-language-option " + (lang === 'fa' ? 'active' : ''), onClick: () => { setLang('fa'); localStorage.setItem('xp-lang','fa'); setLoginLangOpen(false); } }, "فارسی", lang === 'fa' && React.createElement("span", { className: "login-language-check" }, "✓")),
                        React.createElement("button", { type: "button", role: "menuitemradio", "aria-checked": lang === 'en', className: "login-language-option " + (lang === 'en' ? 'active' : ''), onClick: () => { setLang('en'); localStorage.setItem('xp-lang','en'); setLoginLangOpen(false); } }, "English", lang === 'en' && React.createElement("span", { className: "login-language-check" }, "✓")))),
                React.createElement("button", { type: "button", className: "login-icon-button login-theme", "aria-label": rtl ? 'تغییر تم' : 'Switch theme', title: (rtl ? 'تغییر تم' : 'Switch theme') + ' · ' + themeLabel(nextTheme), onClick: cycleTheme },
                    React.createElement(Ico, { n: resolvedMode === 'dark' ? 'sun' : 'moon', size: 18 }))),
            React.createElement("div", { className: "login-wrap" },
                React.createElement("form", { className: "login-card", onSubmit: doLogin },
                    React.createElement("div", { className: "login-brand" },
                        React.createElement("div", { className: "brandmark" }, "AM"),
                        React.createElement("div", null,
                            React.createElement("h1", null,
                                "AMPanel ",
                                React.createElement("span", { style: { color: 'var(--accent2)' } }, "Premium")),
                            React.createElement("p", null, "STABLE VPN \u00B7 MANAGEMENT SYSTEM"))),
                    React.createElement("h2", null, rtl ? 'خوش آمدید' : 'Welcome'),
                    React.createElement("p", { className: "sub" }, t('loginDesc')),
                    React.createElement("div", { className: "field" },
                        React.createElement("label", null, React.createElement(Ico, { n: "user", size: 15 }), t('username')),
                        React.createElement("input", { autoComplete: "username", placeholder: rtl ? 'نام کاربری' : 'Username', value: loginForm.username, onChange: e => setLoginForm({ ...loginForm, username: e.target.value }), required: true })),
                    React.createElement("div", { className: "field" },
                        React.createElement("label", null, React.createElement(Ico, { n: "lock", size: 15 }), t('password')),
                        React.createElement("input", { type: showSecrets ? 'text' : 'password', autoComplete: "current-password", placeholder: rtl ? 'رمز عبور' : 'Password', value: loginForm.password, onChange: e => setLoginForm({ ...loginForm, password: e.target.value }), required: true }),
                        React.createElement("button", { type: "button", className: "password-toggle", "aria-label": showSecrets ? (rtl ? 'مخفی کردن رمز' : 'Hide password') : (rtl ? 'نمایش رمز' : 'Show password'), onClick: () => setShowSecrets(v => !v) }, showSecrets ? (rtl ? 'مخفی' : 'Hide') : (rtl ? 'نمایش' : 'Show'))),
                    loginForm.code !== undefined && React.createElement("div", { className: "field" },
                        React.createElement("label", null, rtl ? 'کد ۶ رقمی یا کد بازیابی' : '6-digit or recovery code'),
                        React.createElement("input", { autoFocus: true, dir: 'ltr', autoComplete: "one-time-code", value: loginForm.code, onChange: e => setLoginForm({ ...loginForm, code: e.target.value }) })),
                    React.createElement("button", { className: "btn primary login-submit", disabled: busy }, busy ? React.createElement(React.Fragment, null, React.createElement("span", { className: "login-spinner" }), t('loading')) : t('signIn')),
                    React.createElement("div", { className: "login-note" }, "Secure session \u00B7 Role-based access \u00B7 Stable VPN"))),
            toast && React.createElement("div", { className: "toast-stack" },
                React.createElement("div", { className: 'toast ' + toast.type },
                    React.createElement("span", { className: 'toast-ico ' + toast.type }, React.createElement(Ico, { n: toast.type === 'ok' ? 'check' : 'bell', size: 14 })),
                    " ",
                    toast.message)));
    const renderXPages = (kind) => {
        const h = React.createElement, d = xdata[kind], L = (en, fa) => rtl ? fa : en;
        const nf = (v, dg = 1) => v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString(rtl ? 'fa-IR' : 'en-US', { maximumFractionDigits: dg });
        const tm = v => v == null ? '—' : nf(v, 0) + L(' T', ' تومان');
        const gbs = v => v == null ? '—' : nf(v, 2) + ' GB';
        const fb = v => { v = Number(v); if (!Number.isFinite(v)) return '—'; const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0, a = Math.abs(v); while (a >= 1024 && i < 4) { a /= 1024; i++; } return nf(v < 0 ? -a : a, i > 2 ? 2 : 1) + ' ' + u[i]; };
        const kpi = (lab, val, sub, tone) => h('div', { className: 'xp-kpi' + (tone ? ' ' + tone : '') }, h('span', null, lab), h('strong', null, val), sub ? h('small', null, sub) : null);
        const badge = (txt, tone) => h('span', { className: 'xp-badge ' + tone }, txt);
        const head = (title, sub, extra) => h('div', { className: 'xp-head' }, h('div', null, h('h2', null, title), h('p', null, sub)), extra || null);
        if (!d) return h('div', { className: 'card', style: { padding: 24 } }, h('div', { className: 'skeleton', style: { width: '60%' } }));
        if (d.error) return h('div', { className: 'card', style: { padding: 24 } }, h('strong', null, L('Could not load', 'بارگذاری ناموفق بود')), h('p', { className: 'small-muted' }, d.error), h('button', { className: 'btn secondary', onClick: () => loadX(kind, xdays) }, L('Retry', 'تلاش دوباره')));
        const refreshBtn = h('button', { className: 'btn secondary', disabled: xbusy, onClick: async () => { setXbusy(true); await loadX(kind, xdays); setXbusy(false); } }, L('Refresh', 'بروزرسانی'));

        if (kind === 'sales') {
            const S = d.summary || {}, rows = d.rows || [], cfg = d.config || {}, F = sale.form, R = d.receivables || {};
            const pn = v => { const x = parseFloat(String(v == null ? '' : v).replace(/[۰-۹]/g, c => '۰۱۲۳۴۵۶۷۸۹'.indexOf(c)).replace(/[٠-٩]/g, c => '٠١٢٣٤٥٦٧٨٩'.indexOf(c)).replace(/[,٬،\s]/g, '').replace('٫', '.')); return Number.isFinite(x) ? x : NaN; };
            const clean = v => { const x = pn(v); return Number.isFinite(x) ? String(x) : ''; };
            const setF = patch => setSale(v => ({ ...v, form: { ...v.form, ...patch } }));
            const blank = () => ({ customer: '', volume_gb: '', months: '1', coef: '1', price_toman: '', date: todayStr(), cost_per_gb: String(cfg.cost_per_gb || 0), note: '', pay_status: 'paid', paid_toman: '', due_date: '', pay_method: 'card' });
            const fdate = ts => new Date(ts * 1000).toLocaleDateString(rtl ? 'fa-IR' : undefined, { year: 'numeric', month: 'short', day: 'numeric' });
            const mdate = k => { const p = String(k).split('-'); const dt = new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2] || 1)); return dt.toLocaleDateString(rtl ? 'fa-IR' : undefined, p.length === 2 ? { year: '2-digit', month: 'short' } : { month: 'short', day: 'numeric' }); };
            const basis = F && F.editId ? (rows.find(r => r.id === F.editId) || {}).cost_basis || cfg.cost_basis : cfg.cost_basis;
            // live preview, same formula as the server
            let pv = null;
            if (F) { const vol = pn(F.volume_gb), co = pn(F.coef), pr = pn(F.price_toman), cg = pn(F.cost_per_gb === '' ? 0 : F.cost_per_gb); if (vol > 0 && co > 0 && pr >= 0 && cg >= 0) { const bill = basis === 'sold' ? vol : vol / co, cost = Math.round(bill * cg); pv = { bill, cost, profit: pr - cost, margin: pr > 0 ? (pr - cost) / pr * 100 : null, perGb: pr / vol }; } }
            const submit = async (again) => {
                setXbusy(true);
                try {
                    const body = JSON.stringify({ customer: F.customer, volume_gb: clean(F.volume_gb), months: clean(F.months), coef: clean(F.coef), price_toman: clean(F.price_toman), cost_per_gb: clean(F.cost_per_gb), date: F.date, note: F.note, ...(F.editId ? { due_date: F.due_date || '' } : { pay_status: F.pay_status, paid_toman: F.pay_status === 'partial' ? clean(F.paid_toman) : undefined, pay_method: F.pay_method, ...(F.due_date ? { due_date: F.due_date } : {}) }) });
                    if (F.editId) await api('/api/sales/orders/' + F.editId, { method: 'PUT', body }); else await api('/api/sales/orders', { method: 'POST', body });
                    notify(L('Sale saved', 'فروش ثبت شد'));
                    setSale(v => ({ ...v, form: again ? { ...blank(), customer: '' } : null }));
                    await loadX('sales', xdays);
                } catch (e) { notify(e.message || 'Error', 'error'); }
                setXbusy(false);
            };
            const voidRow = async (r, flag) => { if (flag && !(await amConfirm(L('Void this sale? It can be restored later.', 'این فروش ابطال شود؟ بعداً قابل بازگردانی است.'), { title: ['Void this sale?', 'ابطال فروش؟'], okText: ['Void', 'ابطال'] }))) return; try { await api('/api/sales/orders/' + r.id + '/void', { method: 'POST', body: JSON.stringify({ voided: flag }) }); notify(flag ? L('Voided', 'ابطال شد') : L('Restored', 'بازگردانی شد')); await loadX('sales', xdays); } catch (e) { notify(e.message || 'Error', 'error'); } };
            const saveCfg = async () => { setXbusy(true); try { await api('/api/sales/config', { method: 'POST', body: JSON.stringify({ cost_per_gb: clean(sale.cfgCost) || 0, cost_basis: sale.cfgBasis, default_due_days: clean(sale.cfgDue) || 0 }) }); notify(L('Cost settings saved', 'تنظیمات هزینه ذخیره شد')); await loadX('sales', xdays); } catch (e) { notify(e.message || 'Error', 'error'); } setXbusy(false); };
            const csvUrl = apiUrl('/api/sales/orders.csv?' + saleQuery(sale));
            const fld = (label, node, hint) => h('label', { className: 'sl-f' }, h('span', null, label), node, hint ? h('small', null, hint) : null);
            const inp = (key, props) => h('input', { value: F[key], onChange: e => setF({ [key]: e.target.value }), ...props });
            const series = d.series || [], maxRev = Math.max(1, ...series.map(x => x.revenue));
            const mini = (title, list, label) => h('div', { className: 'card xp-card sl-mini' }, h('h4', null, title),
                list && list.length ? list.map((x, i) => h('div', { key: i, className: 'sl-row' }, h('span', null, label(x)), h('b', { className: x.profit < 0 ? 'xp-neg' : 'xp-pos' }, nf(x.profit, 0)), h('small', null, nf(x.count, 0) + L(' sales', ' فروش')))) : h('p', { className: 'small-muted' }, '—'));
            const periods = [['today', L('Today', 'امروز')], ['7', L('7 days', '۷ روز')], ['30', L('30 days', '۳۰ روز')], ['month', L('This month', 'این ماه')], ['90', L('90 days', '۹۰ روز')], ['all', L('All', 'همه')], ['custom', L('Custom', 'بازه دلخواه')]];

            const ymd = ts => { const x = new Date(ts * 1000); return x.getFullYear() + '-' + String(x.getMonth() + 1).padStart(2, '0') + '-' + String(x.getDate()).padStart(2, '0'); };
            const payLabel = { paid: L('Paid', 'پرداخت‌شده'), unpaid: L('Credit', 'نسیه'), partial: L('Partial', 'بخشی') }, payTone = { paid: 'ok', unpaid: 'bad', partial: 'warn' };
            const methods = [['card', L('Card transfer', 'کارت‌به‌کارت')], ['cash', L('Cash', 'نقد')], ['crypto', L('Crypto', 'ارز دیجیتال')], ['other', L('Other', 'سایر')]];
            const methodLabel = m => (methods.find(x => x[0] === m) || [0, '—'])[1];
            const methodSel = (val, on) => h('select', { value: val, onChange: e => on(e.target.value) }, methods.map(([v, l]) => h('option', { key: v, value: v }, l)));
            const pr0 = F ? pn(F.price_toman) : NaN;
            const payOk = !F || F.editId || F.pay_status !== 'partial' || (pn(F.paid_toman) > 0 && pn(F.paid_toman) < pr0);
            const owedPv = F && !F.editId && pv ? (F.pay_status === 'paid' ? 0 : F.pay_status === 'unpaid' ? pr0 : pr0 - (pn(F.paid_toman) || 0)) : null;
            const reload = () => loadX('sales', xdays);
            const loadHist = id => api('/api/sales/orders/' + id + '/payments').then(j => setSale(v => v.payFor && v.payFor.id === id ? { ...v, payFor: { ...v.payFor, history: j.rows, remaining: j.remaining } } : v)).catch(() => { });
            const openPay = r => { setSale(v => ({ ...v, settle: null, payFor: { id: r.id, customer: r.customer, remaining: r.remaining, amount: String(r.remaining), date: todayStr(), method: 'card', note: '', history: [] } })); loadHist(r.id); };
            const P = sale.payFor, setP = patch => setSale(v => ({ ...v, payFor: { ...v.payFor, ...patch } }));
            const submitPay = async () => { setXbusy(true); try { await api('/api/sales/orders/' + P.id + '/payments', { method: 'POST', body: JSON.stringify({ amount_toman: clean(P.amount), date: P.date, method: P.method, note: P.note }) }); notify(L('Payment recorded', 'پرداخت ثبت شد')); setSale(v => ({ ...v, payFor: null })); await reload(); } catch (e) { notify(e.message || 'Error', 'error'); } setXbusy(false); };
            const voidPay = async p => { try { await api('/api/sales/orders/' + P.id + '/payments/' + p.id + '/void', { method: 'POST', body: JSON.stringify({ voided: !p.voided }) }); await loadHist(P.id); await reload(); } catch (e) { notify(e.message || 'Error', 'error'); } };
            const Z = sale.settle, setZ = patch => setSale(v => ({ ...v, settle: { ...v.settle, ...patch } }));
            const submitSettle = async () => { setXbusy(true); try { const j = await api('/api/sales/receivables/settle', { method: 'POST', body: JSON.stringify({ customer: Z.customer, amount_toman: clean(Z.amount), date: Z.date, method: Z.method, note: Z.note }) }); notify(L('Settled. Still owed: ', 'ثبت شد. مانده بدهی: ') + tm(j.remaining)); setSale(v => ({ ...v, settle: null })); await reload(); } catch (e) { notify(e.message || 'Error', 'error'); } setXbusy(false); };
            const T = sale.tg;
            const saveTg = async patch => { try { const j = await api('/api/sales/telegram', { method: 'POST', body: JSON.stringify(patch) }); setSale(v => ({ ...v, tg: j })); notify(L('Saved', 'ذخیره شد')); } catch (e) { notify(e.message || 'Error', 'error'); } };
            const testTg = async kind => { setXbusy(true); try { await api('/api/sales/telegram/test', { method: 'POST', body: JSON.stringify({ kind }) }); notify(L('Sent to Telegram', 'به تلگرام ارسال شد')); } catch (e) { notify(e.message || 'Error', 'error'); } setXbusy(false); };
            const chk = (label, key, hint) => h('label', { className: 'sl-check' }, h('input', { type: 'checkbox', checked: !!T[key], onChange: e => saveTg({ [key]: e.target.checked }) }), h('span', null, label), hint ? h('small', null, hint) : null);
            const hourSel = (key) => h('select', { value: T[key], onChange: e => saveTg({ [key]: Number(e.target.value) }) }, Array.from({ length: 24 }, (_, i) => h('option', { key: i, value: i }, String(i).padStart(2, '0') + ':00')));
            const wdays = [[5, L('Saturday', 'شنبه')], [6, L('Sunday', 'یکشنبه')], [0, L('Monday', 'دوشنبه')], [1, L('Tuesday', 'سه‌شنبه')], [2, L('Wednesday', 'چهارشنبه')], [3, L('Thursday', 'پنجشنبه')], [4, L('Friday', 'جمعه')]];
            const tgCard = T ? h('div', { className: 'card xp-card sl-tg' },
                h('h4', { style: { margin: '0 0 6px' } }, L('Telegram reports & alerts', 'گزارش و اعلان تلگرام')),
                h('p', { className: 'small-muted' }, L('Sent with the bot from “Telegram backup”. Messages go to the owner chat only.', 'با همان ربات «بکاپ تلگرام» ارسال می‌شود و فقط به چت مالک می‌رود.')),
                !T.configured ? h('p', { className: 'xp-neg' }, L('Telegram bot is not configured yet: save the token and Chat ID in “Telegram backup”.', 'ربات تلگرام هنوز تنظیم نشده؛ توکن و Chat ID را در «بکاپ تلگرام» ذخیره کنید.')) : null,
                h('div', { className: 'sl-checks' }, chk(L('Message on every new sale', 'پیام برای هر فروش جدید'), 'events'), chk(L('Message when a payment is received', 'پیام هنگام دریافت پرداخت'), 'pay_events'), chk(L('Daily reminder of overdue debts', 'یادآوری روزانهٔ بدهی‌های سررسیدگذشته'), 'overdue')),
                h('div', { className: 'xp-inline', style: { marginTop: 12 } },
                    h('label', null, L('Sales report', 'گزارش فروش')),
                    h('select', { value: T.report, onChange: e => saveTg({ report: e.target.value }) }, [['off', L('Off', 'خاموش')], ['daily', L('Every night', 'هر شب')], ['weekly', L('Every week', 'هر هفته')]].map(([v, l]) => h('option', { key: v, value: v }, l))),
                    T.report === 'weekly' ? h('select', { value: T.weekday, onChange: e => saveTg({ weekday: Number(e.target.value) }) }, wdays.map(([v, l]) => h('option', { key: v, value: v }, l))) : null,
                    T.report !== 'off' ? [h('label', { key: 'l' }, L('at', 'ساعت')), h('span', { key: 's' }, hourSel('hour'))] : null,
                    T.overdue ? [h('label', { key: 'l2' }, L('Overdue reminder at', 'یادآوری بدهی ساعت')), h('span', { key: 's2' }, hourSel('overdue_hour'))] : null),
                h('div', { className: 'xp-inline', style: { marginTop: 12 } },
                    h('button', { className: 'btn secondary', disabled: xbusy || !T.configured, onClick: () => testTg('daily') }, L('Send today’s report now', 'ارسال گزارش امروز')),
                    h('button', { className: 'btn secondary', disabled: xbusy || !T.configured, onClick: () => testTg('weekly') }, L('Send weekly report now', 'ارسال گزارش هفتگی')),
                    h('button', { className: 'btn secondary', disabled: xbusy || !T.configured, onClick: () => testTg('overdue') }, L('Send overdue reminder', 'ارسال یادآوری بدهی'))),
                T.last_status ? h('p', { className: 'small-muted' }, (T.last_status === 'ok' ? L('Last scheduled message sent: ', 'آخرین ارسال زمان‌بندی‌شده موفق: ') : L('Last scheduled message FAILED: ', 'آخرین ارسال زمان‌بندی‌شده ناموفق: ')) + new Date(T.last_ts * 1000).toLocaleString(rtl ? 'fa-IR' : undefined)) : null) : null;
            const payFields = !F ? [] : F.editId ? [fld(L('Due date', 'سررسید پرداخت'), inp('due_date', { type: 'date' }), L('empty = no deadline', 'خالی = بدون مهلت'))] : [
                fld(L('Payment', 'وضعیت پرداخت'), h('select', { value: F.pay_status, onChange: e => setF({ pay_status: e.target.value }) }, [['paid', L('Paid in full', 'پرداخت‌شده')], ['unpaid', L('Credit — pays later', 'نسیه (بعداً پرداخت می‌کند)')], ['partial', L('Partially paid', 'بخشی پرداخت شده')]].map(([v, l]) => h('option', { key: v, value: v }, l)))),
                F.pay_status === 'partial' ? fld(L('Paid so far (Toman)', 'مبلغ پرداخت‌شده (تومان)'), inp('paid_toman', { inputMode: 'numeric', placeholder: '30000' })) : null,
                F.pay_status !== 'unpaid' ? fld(L('Payment method', 'روش پرداخت'), methodSel(F.pay_method, v => setF({ pay_method: v }))) : null,
                F.pay_status !== 'paid' ? fld(L('Due date', 'سررسید پرداخت'), inp('due_date', { type: 'date', min: todayStr() }), cfg.default_due_days ? L('empty = in ' + cfg.default_due_days + ' days', 'خالی = ' + nf(cfg.default_due_days, 0) + ' روز بعد') : L('optional', 'اختیاری')) : null];
            return h('div', { className: 'xp-page' },
                head(L('Sales Ledger', 'ثبت فروش'), L('Record each sale: volume, duration, multiplier and price. Profit = price − your real cost.', 'هر فروش را با حجم، مدت، ضریب و مبلغ ثبت کنید. سود = مبلغ فروش − هزینهٔ واقعی شما'),
                    h('div', { className: 'xp-tools' }, h('button', { className: 'btn primary', onClick: () => setSale(v => ({ ...v, editId: null, form: blank() })) }, '+ ' + L('New sale', 'ثبت فروش جدید')), h('a', { className: 'btn secondary', href: csvUrl, download: true }, L('Export CSV', 'خروجی اکسل')), refreshBtn)),
                F ? h('div', { className: 'card xp-card sl-form' },
                    h('h3', { style: { margin: '0 0 12px' } }, F.editId ? L('Edit sale #', 'ویرایش فروش شمارهٔ ') + F.editId : L('New sale', 'فروش جدید')),
                    h('div', { className: 'sl-grid' },
                        fld(L('Customer / config', 'مشتری / کانفیگ'), h('input', { value: F.customer, list: 'sl-customers', placeholder: L('name or email', 'نام یا ایمیل کلاینت'), onChange: e => setF({ customer: e.target.value }) })),
                        fld(L('Volume (GB)', 'حجم (گیگ)'), inp('volume_gb', { inputMode: 'decimal', placeholder: '10', autoFocus: true })),
                        fld(L('Duration (months)', 'مدت (ماه)'), h('div', { className: 'sl-chips' }, inp('months', { inputMode: 'decimal' }), [1, 2, 3, 6, 12].map(m => h('button', { key: m, type: 'button', className: 'sl-chip' + (pn(F.months) === m ? ' on' : ''), onClick: () => setF({ months: String(m) }) }, nf(m, 0))))),
                        fld(L('Multiplier', 'ضریب'), inp('coef', { inputMode: 'decimal', placeholder: '1' })),
                        fld(L('Price (Toman)', 'مبلغ فروش (تومان)'), inp('price_toman', { inputMode: 'numeric', placeholder: '60000' })),
                        fld(L('Cost per GB (this sale)', 'هزینهٔ هر گیگ (این فروش)'), inp('cost_per_gb', { inputMode: 'numeric', placeholder: '0' }), L('0 is fine — profit equals the price', 'صفر هم مجاز است؛ سود برابر کل مبلغ می‌شود')),
                        fld(L('Date', 'تاریخ'), inp('date', { type: 'date', max: todayStr() })),
                        fld(L('Note', 'توضیحات'), inp('note', { placeholder: L('optional', 'اختیاری') })), payFields),
                    h('datalist', { id: 'sl-customers' }, [...new Set([...(R.customers || []).map(x => x.customer), ...(data.clients || []).slice(0, 300).map(c => c.email)])].filter(Boolean).map(v => h('option', { key: v, value: v }))),
                    h('div', { className: 'xp-kpis small' },
                        kpi(L('Real traffic', 'ترافیک واقعی'), pv ? gbs(pv.bill) : '—', basis === 'sold' ? L('cost on sold volume', 'هزینه روی حجم فروخته‌شده') : L('volume ÷ multiplier', 'حجم ÷ ضریب')),
                        kpi(L('Your cost', 'هزینهٔ شما'), pv ? tm(pv.cost) : '—'),
                        kpi(L('Profit', 'سود'), pv ? tm(pv.profit) : '—', pv && pv.margin != null ? L('Margin ', 'حاشیه ') + nf(pv.margin) + '%' : '', pv ? (pv.profit < 0 ? 'bad' : 'good') : ''),
                        kpi(L('Price / GB', 'قیمت هر گیگ'), pv ? tm(pv.perGb) : '—'), owedPv != null ? kpi(L('Owed by customer', 'بدهی مشتری'), tm(Math.max(0, owedPv)), owedPv > 0 ? L('credit sale', 'فروش نسیه') : L('settled', 'تسویه‌شده'), owedPv > 0 ? 'bad' : 'good') : null),
                    h('div', { className: 'xp-inline', style: { marginTop: 14 } },
                        h('button', { className: 'btn primary', disabled: xbusy || !pv || !payOk, onClick: () => submit(false) }, L('Save', 'ذخیره')),
                        !F.editId ? h('button', { className: 'btn secondary', disabled: xbusy || !pv || !payOk, onClick: () => submit(true) }, L('Save & new', 'ذخیره و فروش بعدی')) : null,
                        h('button', { className: 'btn secondary', onClick: () => setSale(v => ({ ...v, form: null })) }, L('Cancel', 'انصراف')))) : null,
                P ? h('div', { className: 'card xp-card sl-form' },
                    h('h3', { style: { margin: '0 0 6px' } }, L('Receive payment — sale #', 'دریافت پرداخت — فروش شمارهٔ ') + P.id + ' · ' + (P.customer || '—')),
                    h('p', { className: 'small-muted', style: { margin: '0 0 12px' } }, L('Remaining: ', 'باقی‌ماندهٔ بدهی: ') + tm(P.remaining)),
                    h('div', { className: 'sl-grid' },
                        fld(L('Amount (Toman)', 'مبلغ دریافتی (تومان)'), h('input', { value: P.amount, inputMode: 'numeric', autoFocus: true, onChange: e => setP({ amount: e.target.value }) })),
                        fld(L('Date', 'تاریخ'), h('input', { type: 'date', max: todayStr(), value: P.date, onChange: e => setP({ date: e.target.value }) })),
                        fld(L('Payment method', 'روش پرداخت'), methodSel(P.method, v => setP({ method: v }))),
                        fld(L('Note', 'توضیحات'), h('input', { value: P.note, placeholder: L('optional', 'اختیاری'), onChange: e => setP({ note: e.target.value }) }))),
                    P.history && P.history.length ? h('div', { className: 'sl-hist' }, h('small', { className: 'small-muted' }, L('Payment history', 'سابقهٔ پرداخت‌ها')), P.history.map(p => h('div', { key: p.id, className: 'sl-row' + (p.voided ? ' sl-voided' : '') }, h('span', null, fdate(p.ts) + ' · ' + methodLabel(p.method) + (p.note ? ' · ' + p.note : '')), h('b', null, tm(p.amount_toman)), h('button', { className: 'btn secondary sl-btn', onClick: () => voidPay(p) }, p.voided ? L('Restore', 'بازگردانی') : L('Void', 'ابطال'))))) : null,
                    h('div', { className: 'xp-inline', style: { marginTop: 14 } },
                        h('button', { className: 'btn primary', disabled: xbusy || !(pn(P.amount) > 0), onClick: submitPay }, L('Record payment', 'ثبت پرداخت')),
                        h('button', { className: 'btn secondary', onClick: () => setP({ amount: String(P.remaining) }) }, L('Fill remaining', 'کل باقی‌مانده')),
                        h('button', { className: 'btn secondary', onClick: () => setSale(v => ({ ...v, payFor: null })) }, L('Close', 'بستن')))) : null,
                Z ? h('div', { className: 'card xp-card sl-form' },
                    h('h3', { style: { margin: '0 0 6px' } }, L('Settle debt — ', 'تسویهٔ بدهی — ') + Z.customer),
                    h('p', { className: 'small-muted', style: { margin: '0 0 12px' } }, L('Total owed: ', 'کل بدهی: ') + tm(Z.owed) + L('. The amount is applied to the oldest unpaid sales first.', '. مبلغ از قدیمی‌ترین فروش‌های پرداخت‌نشده کم می‌شود.')),
                    h('div', { className: 'sl-grid' },
                        fld(L('Amount (Toman)', 'مبلغ دریافتی (تومان)'), h('input', { value: Z.amount, inputMode: 'numeric', autoFocus: true, onChange: e => setZ({ amount: e.target.value }) })),
                        fld(L('Date', 'تاریخ'), h('input', { type: 'date', max: todayStr(), value: Z.date, onChange: e => setZ({ date: e.target.value }) })),
                        fld(L('Payment method', 'روش پرداخت'), methodSel(Z.method, v => setZ({ method: v }))),
                        fld(L('Note', 'توضیحات'), h('input', { value: Z.note, placeholder: L('optional', 'اختیاری'), onChange: e => setZ({ note: e.target.value }) }))),
                    h('div', { className: 'xp-inline', style: { marginTop: 14 } },
                        h('button', { className: 'btn primary', disabled: xbusy || !(pn(Z.amount) > 0), onClick: submitSettle }, L('Record payment', 'ثبت پرداخت')),
                        h('button', { className: 'btn secondary', onClick: () => setZ({ amount: String(Z.owed) }) }, L('Pay everything', 'تسویهٔ کامل')),
                        h('button', { className: 'btn secondary', onClick: () => setSale(v => ({ ...v, settle: null })) }, L('Close', 'بستن')))) : null,
                h('div', { className: 'xp-tools' },
                    h('div', { className: 'sl-chips' }, periods.map(([v, l]) => h('button', { key: v, className: 'sl-chip' + (sale.period === v ? ' on' : ''), onClick: () => setSale(x => ({ ...x, period: v })) }, l))),
                    sale.period === 'custom' ? h('span', { className: 'xp-inline' }, h('input', { type: 'date', value: sale.from, className: 'sl-date', onChange: e => setSale(x => ({ ...x, from: e.target.value })) }), '→', h('input', { type: 'date', value: sale.to, className: 'sl-date', onChange: e => setSale(x => ({ ...x, to: e.target.value })) })) : null,
                    h('input', { className: 'sl-search', value: sale.q, placeholder: L('Search customer / note', 'جستجوی مشتری یا توضیحات'), onChange: e => setSale(x => ({ ...x, q: e.target.value })) }),
                    h('select', { value: sale.state, onChange: e => setSale(x => ({ ...x, state: e.target.value })) }, [['active', L('Active', 'فعال')], ['voided', L('Voided', 'ابطال‌شده')], ['all', L('All', 'همه')]].map(([v, l]) => h('option', { key: v, value: v }, l))),
                    h('select', { value: sale.pay, onChange: e => setSale(x => ({ ...x, pay: e.target.value })) }, [['all', L('Any payment status', 'همهٔ وضعیت‌های پرداخت')], ['open', L('Open balance', 'طلب باز')], ['unpaid', L('Credit (unpaid)', 'نسیه')], ['partial', L('Partially paid', 'بخشی')], ['overdue', L('Overdue', 'سررسیدگذشته')], ['paid', L('Paid', 'پرداخت‌شده')]].map(([v, l]) => h('option', { key: v, value: v }, l)))),
                h('div', { className: 'xp-kpis' },
                    kpi(L('Revenue', 'فروش کل'), tm(S.revenue), nf(S.count, 0) + L(' sales', ' فروش')),
                    kpi(L('Your cost', 'هزینهٔ شما'), tm(S.cost), gbs(S.billable_gb) + L(' real traffic', ' ترافیک واقعی')),
                    kpi(L('Net profit', 'سود خالص'), tm(S.profit), S.margin != null ? L('Margin ', 'حاشیه ') + nf(S.margin) + '%' : '', (S.profit || 0) < 0 ? 'bad' : 'good'),
                    kpi(L('GB sold', 'گیگ فروخته‌شده'), gbs(S.volume_gb), S.price_per_gb ? L('Avg ', 'میانگین ') + tm(S.price_per_gb) + L(' / GB', ' هر گیگ') : ''),
                    kpi(L('Avg per sale', 'میانگین هر فروش'), tm(S.avg_price), S.avg_profit != null ? L('profit ', 'سود ') + tm(S.avg_profit) : ''),
                    kpi(L('Collected', 'وصول‌شده'), tm(S.collected), (S.outstanding > 0 ? L('open in this period: ', 'باز در این بازه: ') + tm(S.outstanding) : L('all settled', 'همه تسویه‌شده'))),
                    kpi(L('Receivables (all time)', 'طلب باز (کل زمان)'), tm(R.total || 0), R.count ? nf(R.customers_count, 0) + L(' customers', ' مشتری') + (R.overdue_count ? ' · ' + L('overdue ', 'سررسیدگذشته ') + tm(R.overdue_total) : '') : L('no debts', 'بدون بدهی'), R.overdue_count ? 'bad' : (R.total ? 'warn' : 'good'))),
                R.count > 0 ? h('div', { className: 'card xp-card' },
                    h('div', { className: 'xp-inline', style: { justifyContent: 'space-between' } }, h('h4', { style: { margin: 0 } }, L('Who owes you', 'بدهکاران')), h('small', { className: 'small-muted' }, nf(R.count, 0) + L(' open sales', ' فروش باز'))),
                    h('div', { className: 'table-wrap', style: { marginTop: 10 } }, h('table', { className: 'table' },
                        h('thead', null, h('tr', null, [L('Customer', 'مشتری'), L('Open sales', 'فروش باز'), L('Oldest', 'قدیمی‌ترین'), L('Owes', 'بدهی'), ''].map((x, i) => h('th', { key: i }, x)))),
                        h('tbody', null, (R.customers || []).map((c, i) => h('tr', { key: i },
                            h('td', null, h('strong', null, c.customer || L('(no name)', '(بدون نام)')), c.overdue_amount > 0 ? [' ', badge(L('Overdue ', 'سررسیدگذشته ') + tm(c.overdue_amount), 'bad')] : null),
                            h('td', null, nf(c.orders, 0)), h('td', null, nf(c.oldest_days, 0) + L(' days', ' روز')), h('td', { className: 'xp-neg' }, h('strong', null, tm(c.remaining))),
                            h('td', { className: 'sl-act' },
                                c.customer ? h('button', { className: 'btn sl-btn', onClick: () => setSale(v => ({ ...v, payFor: null, settle: { customer: c.customer, owed: c.remaining, amount: String(c.remaining), date: todayStr(), method: 'card', note: '' } })) }, L('Settle', 'تسویه')) : null,
                                h('button', { className: 'btn secondary sl-btn', onClick: () => setSale(v => ({ ...v, q: c.customer, pay: 'open', period: 'all' })) }, L('Sales', 'فروش‌ها')))))))),
                    R.customers_count > (R.customers || []).length ? h('p', { className: 'small-muted' }, L('Showing the top ' + (R.customers || []).length + ' of ' + R.customers_count + ' debtors.', 'بزرگ‌ترین ' + nf((R.customers || []).length, 0) + ' بدهکار از ' + nf(R.customers_count, 0) + ' نفر نمایش داده شد.')) : null) : null,
                series.length ? h('div', { className: 'card xp-card' },
                    h('div', { className: 'xp-inline', style: { justifyContent: 'space-between' } }, h('h4', { style: { margin: 0 } }, d.granularity === 'month' ? L('Monthly sales & profit', 'فروش و سود ماهانه') : L('Daily sales & profit', 'فروش و سود روزانه')),
                        h('span', { className: 'sl-legend' }, h('i', { className: 'rev' }), L('Revenue', 'فروش'), h('i', { className: 'pro' }), L('Profit', 'سود'))),
                    h('div', { className: 'sl-bars' }, series.map(x => h('div', { key: x.key, className: 'sl-bar', title: mdate(x.key) + ' — ' + tm(x.revenue) + ' / ' + tm(x.profit) },
                        h('div', { className: 'sl-col' }, h('i', { className: 'rev', style: { height: Math.max(3, x.revenue / maxRev * 100) + '%' } }), h('i', { className: 'pro', style: { height: Math.max(0, x.profit / maxRev * 100) + '%' } })),
                        h('small', null, mdate(x.key)))))) : null,
                h('div', { className: 'sl-minis' },
                    mini(L('By duration', 'بر اساس مدت'), d.by_months, x => nf(x.key, 2) + L(' mo', ' ماهه')),
                    mini(L('By multiplier', 'بر اساس ضریب'), d.by_coef, x => '× ' + nf(x.key, 2)),
                    mini(L('Top customers', 'بهترین مشتری‌ها'), d.top_customers, x => x.key)),
                h('div', { className: 'table-wrap' }, h('table', { className: 'table' },
                    h('thead', null, h('tr', null, [L('Date', 'تاریخ'), L('Customer', 'مشتری'), L('Plan', 'پلن'), L('Price', 'مبلغ'), L('Cost', 'هزینه'), L('Profit', 'سود'), L('Margin', 'حاشیه'), L('Payment', 'پرداخت'), ''].map((x, i) => h('th', { key: i }, x)))),
                    h('tbody', null, rows.length ? rows.map(r => h('tr', { key: r.id, className: r.voided ? 'sl-voided' : '' },
                        h('td', null, fdate(r.ts)), h('td', null, h('strong', null, r.customer || '—'), r.note ? h('small', { className: 'small-muted', style: { display: 'block' } }, r.note) : null),
                        h('td', null, h('span', { className: 'xp-badge mute' }, nf(r.volume_gb, 2) + ' GB'), ' ', h('span', { className: 'xp-badge mute' }, nf(r.months, 2) + L(' mo', ' ماه')), ' ', h('span', { className: 'xp-badge mute' }, '× ' + nf(r.coef, 2))),
                        h('td', null, tm(r.price_toman), r.price_per_gb ? h('small', { className: 'small-muted', style: { display: 'block' } }, tm(r.price_per_gb) + L(' / GB', ' هر گیگ')) : null),
                        h('td', null, tm(r.cost_toman), h('small', { className: 'small-muted', style: { display: 'block' } }, gbs(r.billable_gb) + ' × ' + nf(r.cost_per_gb, 0))),
                        h('td', { className: r.profit_toman < 0 ? 'xp-neg' : 'xp-pos' }, h('strong', null, tm(r.profit_toman))), h('td', null, r.margin != null ? nf(r.margin) + '%' : '—'),
                        h('td', null, r.voided ? '—' : [badge(payLabel[r.pay_status] || r.pay_status, payTone[r.pay_status] || 'mute'),
                            r.remaining > 0 ? h('small', { key: 'rem', className: 'small-muted', style: { display: 'block' } }, L('Owes ', 'مانده ') + tm(r.remaining)) : null,
                            r.remaining > 0 && r.due_date ? h('small', { key: 'due', className: r.overdue ? 'xp-neg' : 'small-muted', style: { display: 'block' } }, (r.overdue ? L('Overdue since ', 'سررسیدگذشته از ') : L('Due ', 'سررسید ')) + fdate(r.due_date)) : null]),
                        h('td', { className: 'sl-act' }, r.voided ? badge(L('Voided', 'ابطال'), 'bad') : null,
                            !r.voided && r.remaining > 0 ? h('button', { className: 'btn sl-btn', onClick: () => openPay(r) }, L('Receive', 'دریافت')) : null,
                            !r.voided ? h('button', { className: 'btn secondary sl-btn', onClick: () => setSale(v => ({ ...v, editId: r.id, form: { editId: r.id, customer: r.customer, volume_gb: String(r.volume_gb), months: String(r.months), coef: String(r.coef), price_toman: String(r.price_toman), cost_per_gb: String(r.cost_per_gb), date: new Date(r.ts * 1000).getFullYear() + '-' + String(new Date(r.ts * 1000).getMonth() + 1).padStart(2, '0') + '-' + String(new Date(r.ts * 1000).getDate()).padStart(2, '0'), note: r.note || '', due_date: r.due_date ? ymd(r.due_date) : '' } })) }, L('Edit', 'ویرایش')) : null,
                            h('button', { className: 'btn secondary sl-btn', onClick: () => voidRow(r, !r.voided) }, r.voided ? L('Restore', 'بازگردانی') : L('Void', 'ابطال'))))) :
                        h('tr', null, h('td', { colSpan: 9, className: 'small-muted', style: { padding: 24, textAlign: 'center' } }, L('No sales in this period. Press “New sale” to record one.', 'در این بازه فروشی ثبت نشده. با «ثبت فروش جدید» شروع کنید.')))))),
                h('div', { className: 'card xp-card' },
                    h('h4', { style: { margin: '0 0 10px' } }, L('Cost settings', 'تنظیمات هزینه')),
                    h('div', { className: 'xp-inline' },
                        h('label', null, L('Your cost per GB (Toman)', 'هزینهٔ هر گیگ برای شما (تومان)')), h('input', { inputMode: 'numeric', value: sale.cfgCost, placeholder: '0', onChange: e => setSale(v => ({ ...v, cfgCost: e.target.value })) }),
                        h('select', { value: sale.cfgBasis, onChange: e => setSale(v => ({ ...v, cfgBasis: e.target.value })) }, [['real', L('Real traffic (volume ÷ multiplier)', 'ترافیک واقعی (حجم ÷ ضریب)')], ['sold', L('Sold volume', 'حجم فروخته‌شده')]].map(([v, l]) => h('option', { key: v, value: v }, l))),
                        h('label', null, L('Default credit period (days)', 'مهلت پیش‌فرض نسیه (روز)')), h('input', { inputMode: 'numeric', value: sale.cfgDue, placeholder: '0', style: { width: 80 }, onChange: e => setSale(v => ({ ...v, cfgDue: e.target.value })) }),
                        h('button', { className: 'btn', disabled: xbusy, onClick: saveCfg }, L('Save', 'ذخیره'))),
                    h('p', { className: 'small-muted' }, L('Each sale keeps the cost that was active when it was recorded, so changing this never rewrites old profits.', 'هر فروش هزینهٔ همان لحظه را نگه می‌دارد؛ تغییر این مقدار سود فروش‌های قبلی را عوض نمی‌کند.'))), tgCard);
        }

        // dataHealth
        const tone = d.score >= 85 ? 'good' : d.score >= 60 ? 'warn' : 'bad', lv = { crit: ['⛔', 'bad'], warn: ['⚠️', 'warn'], info: ['ℹ️', 'mute'] };
        return h('div', { className: 'xp-page' },
            head(L('Data Health', 'سلامت داده'), L('Checks whether 3x-ui and AMPanel records match. Informational items do not always mean an error.', 'بررسی می‌کند اطلاعات 3x-ui و AMPanel با هم هماهنگ هستند یا نه؛ موارد اطلاعاتی لزوماً خطا نیستند.'), h('div', { className: 'xp-tools' }, refreshBtn)),
            h('div', { className: 'xp-kpis' },
                kpi(L('Estimated score', 'امتیاز تخمینی'), nf(d.score, 0) + ' / 100', L('A rough indicator, not a definitive diagnosis', 'فقط یک شاخص تقریبی، نه تشخیص قطعی'), tone),
                kpi(L('Items to review', 'موارد قابل بررسی'), nf((d.issues || []).length, 0)),
                kpi(L('Panel traffic history since', 'شروع تاریخچه ترافیک پنل'), d.tracking_since ? new Date(d.tracking_since * 1000).toLocaleDateString(rtl ? 'fa-IR' : undefined) : '—', nf(d.panel_ledger?.events, 0) + L(' samples', ' نمونه')),
                kpi(L('Admin usage records', 'تعداد ثبت‌های مصرف ادمین‌ها'), nf(d.admin_ledger?.events, 0))),
            h('div', { className: 'card xp-card' }, h('p', { className: 'small-muted' }, L('Red = service problem; yellow = mismatch to review; blue = information only. The score ignores information-only items.', 'قرمز = مشکل سرویس؛ زرد = مغایرت برای بررسی؛ آبی = صرفاً اطلاع‌رسانی. موارد آبی امتیاز را کاهش نمی‌دهند.')), (d.issues || []).length ? (d.issues || []).map((i, k) => h('div', { key: k, className: 'xp-issue ' + (lv[i.level] || lv.info)[1] }, h('span', null, (lv[i.level] || lv.info)[0]), h('p', null, i.text))) : h('p', null, '✅ ' + L('No problems found.', 'مشکلی پیدا نشد.'))),
            (d.panels || []).map(p => h('div', { key: p.panel_id, className: 'card xp-card' },
                h('div', { className: 'xp-inline' }, h('h3', { style: { margin: 0 } }, p.name), badge(p.status === 'error' ? L('Error', 'خطا') : p.status === 'pending' ? L('Pending', 'در انتظار') : L('Connected', 'متصل'), p.status === 'error' ? 'bad' : p.status === 'pending' ? 'mute' : 'ok'),
                    p.age_seconds != null ? h('small', { className: 'small-muted' }, L('synced ', 'همگام‌سازی ') + nf(p.age_seconds, 0) + L('s ago', ' ثانیه پیش')) : null),
                h('div', { className: 'xp-kpis small' },
                    kpi(L('3x-ui total', 'مجموع پنل اصلی'), fb(p.panel_total_bytes)), kpi(L('Current clients', 'مجموع کلاینت‌های فعلی'), fb(p.client_bytes)),
                    kpi(L('Unmatched traffic', 'ترافیک تطبیق‌داده‌نشده'), fb(p.gap_bytes), L('May include deleted clients or counter differences', 'ممکن است شامل کلاینت حذف‌شده یا اختلاف شمارنده‌ها باشد'), p.gap_bytes > 0 ? 'warn' : ''),
                    kpi(L('Clients on panel', 'کلاینت در پنل'), nf(p.panel_clients, 0), L('registered ', 'ثبت‌شده در AMPanel ') + nf(p.registered_clients, 0)),
                    kpi(L('Not linked to an admin', 'وصل‌نشده به ادمین'), nf(p.external_clients, 0), L('Exists in 3x-ui but is not registered in AMPanel', 'در 3x-ui وجود دارد ولی در AMPanel به ادمین وصل نیست')), kpi(L('Missing from 3x-ui', 'پیدا نشد در 3x-ui'), nf(p.missing_clients, 0), L('Registered in AMPanel but not found on the panel', 'در AMPanel ثبت شده ولی در پنل پیدا نشده'), p.missing_clients ? 'bad' : '')),
                (p.top_external || []).length ? h('div', { className: 'table-wrap', style: { marginTop: 12 } }, h('table', { className: 'table' },
                    h('thead', null, h('tr', null, h('th', null, L('Top clients without admin', 'پرمصرف‌ترین کلاینت‌های بدون ادمین')), h('th', null, L('Used', 'مصرف')), h('th', null, L('State', 'وضعیت')))),
                    h('tbody', null, p.top_external.map(x => h('tr', { key: x.email }, h('td', null, x.email), h('td', null, fb(x.bytes)), h('td', null, x.enable ? badge(L('Active', 'فعال'), 'ok') : badge(L('Disabled', 'غیرفعال'), 'mute'))))))) : null)));
    };
    
    const renderAdmins = () => {
        const h = React.createElement;
        const L = (en, fa) => rtl ? fa : en;
        const loc = rtl ? 'fa-IR' : 'en-US';
        const num = v => { const x = Number(v); return Number.isFinite(x) ? x : 0; };
        const cnt = v => num(v).toLocaleString(loc);
        const fmtGb = v => num(v).toLocaleString(loc, { maximumFractionDigits: 2 }) + ' GB';
        const fmtDate = ts => num(ts) > 0 ? new Date(num(ts) * 1000).toLocaleDateString(loc) : L('Never', 'هرگز');
        const fmtWhen = ts => num(ts) > 0 ? new Date(num(ts) * 1000).toLocaleString(loc, { dateStyle: 'medium', timeStyle: 'short' }) : L('Never', 'هرگز');
        const rows = Array.isArray(data.admins) ? data.admins : [];

        // Field names follow GET /api/admins: active, account_type, remaining_gb, used_gb, n, coef, ...
        const enriched = rows.map(a => {
            const credit = Math.max(0, num(a.remaining_gb ?? a.volume));
            const total = num(a.total_gb);
            const on = !!Number(a.active);
            const remainPct = total > 0 ? Math.min(100, credit / total * 100) : 0;
            const level = !on ? 'off' : total <= 0 ? 'none' : credit <= 0 ? 'empty' : remainPct < 20 ? 'low' : 'ok';
            return { a, on, credit, total, remainPct, level, used: num(a.used_gb), unfunded: num(a.unfunded_gb), clients: num(a.n ?? a.client_count), isManager: a.account_type === 'manager' };
        });

        const counts = { all: enriched.length, active: 0, disabled: 0, attention: 0, managers: 0 };
        enriched.forEach(x => {
            x.on ? counts.active++ : counts.disabled++;
            if (x.level === 'low' || x.level === 'empty') counts.attention++;
            if (x.isManager) counts.managers++;
        });
        const totals = enriched.reduce((s, x) => ({ credit: s.credit + x.credit, used: s.used + x.used, unfunded: s.unfunded + x.unfunded, clients: s.clients + x.clients }), { credit: 0, used: 0, unfunded: 0, clients: 0 });

        const q = adminQuery.trim().toLowerCase();
        const passes = x =>
            (adminFilter === 'all'
                || (adminFilter === 'active' && x.on)
                || (adminFilter === 'disabled' && !x.on)
                || (adminFilter === 'attention' && (x.level === 'low' || x.level === 'empty'))
                || (adminFilter === 'managers' && x.isManager))
            && (!q || String(x.a.username || '').toLowerCase().includes(q));
        const sorters = {
            newest: (x, y) => num(y.a.id) - num(x.a.id),
            credit: (x, y) => y.credit - x.credit,
            usage: (x, y) => y.used - x.used,
            clients: (x, y) => y.clients - x.clients,
            name: (x, y) => String(x.a.username || '').localeCompare(String(y.a.username || ''), undefined, { sensitivity: 'base' })
        };
        const list = enriched.filter(passes).sort(sorters[adminSort] || sorters.newest);

        const openAddAdmin = () => openModal('admin');
        const openEditAdmin = a => openModal('editAdmin', a);
        const openCreditAdmin = a => openModal('adminCredit', a);
        const refreshAdmins = async () => {
            try {
                const list2 = await api('/api/admins');
                setData(d => ({ ...d, admins: Array.isArray(list2) ? list2 : [] }));
                notify(L('Administrators refreshed', 'لیست ادمین‌ها به‌روزرسانی شد'));
            } catch (e) { notify(e.message || 'Error', 'error'); }
        };

        const exportAdminsCsv = () => {
            const cols = ['username', 'role', 'status', 'remaining_gb', 'used_gb', 'charged_gb', 'unfunded_gb', 'clients', 'coefficient', 'max_clients', 'inbounds', 'created_at', 'last_login'];
            const esc = v => '"' + String(v ?? '').replaceAll('"', '""') + '"';
            const iso = ts => num(ts) > 0 ? new Date(num(ts) * 1000).toISOString() : '';
            const body = rows.map(a => [a.username, a.account_type === 'manager' ? 'manager' : 'admin', Number(a.active) ? 'active' : 'disabled',
                num(a.remaining_gb ?? a.volume), num(a.used_gb), num(a.charged_gb), num(a.unfunded_gb), num(a.n), num(a.coef || 1), num(a.max_clients),
                a.inbound_count == null ? 'all' : a.inbound_count, iso(a.created_at), iso(a.last_login)].map(esc).join(','));
            const blob = new Blob(['\uFEFF' + [cols.join(','), ...body].join('\r\n')], { type: 'text/csv;charset=utf-8' });
            const url = URL.createObjectURL(blob), link = document.createElement('a');
            link.href = url; link.download = 'ampanel-admins.csv'; document.body.appendChild(link); link.click(); link.remove(); URL.revokeObjectURL(url);
        };
        const kpi = (icon, label, value, sub, warn) => h('div', { className: 'ad2-kpi' + (warn ? ' warn' : '') },
            h('span', { className: 'ad2-kpi-ico', 'aria-hidden': true }, h(Ico, { n: icon, size: 17 })),
            h('div', null, h('small', null, label), h('b', null, value), h('em', null, sub)));

        const chip = (id, label, n) => h('button', {
            type: 'button', className: 'ad2-chip' + (adminFilter === id ? ' on' : ''),
            'aria-pressed': adminFilter === id, onClick: () => setAdminFilter(id)
        }, label, h('em', null, cnt(n)));

        const stat = (label, value, title) => h('div', { className: 'ad2-stat', title: title || undefined },
            h('small', null, label), h('b', { dir: 'ltr' }, value));

        const levelText = { ok: L('Healthy', 'اعتبار کافی'), low: L('Low credit', 'اعتبار کم'), empty: L('Depleted', 'اعتبار تمام‌شده'), none: L('No credit', 'بدون اعتبار'), off: L('Disabled', 'غیرفعال') };

        const toggleAdmin = id => setAdminOpen(v => ({ ...v, [id]: !v[id] }));
        const membersOf = a => (data.clients || []).filter(c => Number(c.admin_id) === Number(a.id));
        const clientState = c => clientEnded(c) ? L('Ended', 'پایان‌یافته') : !c.enable ? L('Disabled', 'غیرفعال') : isOnline(c) ? L('Online', 'آنلاین') : L('Offline', 'آفلاین');
        const clientTone = c => clientEnded(c) ? 'bad' : !c.enable ? 'mute' : isOnline(c) ? 'ok' : 'mute';
        const clientExp = c => { const ex = Number(c.expiry || 0); return ex > 0 ? new Date(ex).toLocaleDateString(loc) : ex < 0 ? L('After first use', 'بعد از اولین استفاده') : L('Never', 'هرگز'); };

        const adminRow = x => {
            const a = x.a, open = !!adminOpen[a.id], members = membersOf(a);
            const pillCls = x.level === 'ok' ? '' : (x.level === 'off' ? 'st-none' : 'st-' + x.level);
            const coef = num(a.coef || 1);
            const initial = String(a.username || '?').charAt(0).toUpperCase();
            const barCls = x.level === 'ok' ? '' : 'st-' + (x.level === 'off' ? 'none' : x.level);
            const memUsed = members.reduce((s, c) => s + clientUsed(c), 0);
            const memActive = members.filter(c => c.enable && !clientEnded(c)).length;
            const act = (title, icon, fn, cls) => h('button', { type: 'button', className: 'cl-ib' + (cls ? ' ' + cls : ''), title, 'aria-label': title, onClick: fn }, h(Ico, { n: icon, size: 16 }));
            return [
                h('tr', { key: 'a' + a.id, className: 'ad3-row' + (x.on ? '' : ' is-off') + (open ? ' is-open' : '') },
                    h('td', { 'data-label': L('Administrator', 'ادمین') }, h('div', { className: 'ad3-who' },
                        h('span', { className: 'ad3-av ' + (x.on ? 'on' : 'off'), 'aria-hidden': true }, initial),
                        h('div', { className: 'ad3-name' },
                            h('strong', { title: a.username || '' }, h('bdi', null, a.username || ('#' + a.id))),
                            h('small', null, x.isManager ? L('Manager', 'مدیر') : L('Administrator', 'ادمین'), ' · ×' + coef.toLocaleString(loc, { maximumFractionDigits: 6 }))))),
                    h('td', { 'data-label': L('Status', 'وضعیت') }, h('span', { className: 'ad2-pill ' + pillCls }, levelText[x.level])),
                    h('td', { className: 'ad3-credit' + (barCls ? ' ' + barCls : ''), 'data-label': L('Remaining credit', 'اعتبار باقی‌مانده') },
                        h('div', { className: 'ad3-credit-top' },
                            h('b', { dir: 'ltr' }, fmtGb(x.credit)),
                            h('small', null, x.total > 0 ? L('of ', 'از ') + fmtGb(x.total) : L('no credit issued', 'اعتباری ثبت نشده'))),
                        h('div', { className: 'ad2-track' }, h('span', { style: { width: x.remainPct.toFixed(1) + '%' } }))),
                    h('td', { 'data-label': L('Used', 'مصرف‌شده') }, h('span', { dir: 'ltr', className: 'ad3-num' }, fmtGb(x.used))),
                    h('td', { 'data-label': L('Users', 'کاربران') }, h('button', { type: 'button', className: 'ad3-usercount' + (open ? ' on' : ''), 'aria-expanded': open, title: open ? L('Hide users', 'بستن کاربران') : L('Show users', 'نمایش کاربران'), onClick: () => toggleAdmin(a.id) }, cnt(x.clients), h('span', { className: 'ad3-chev', 'aria-hidden': true }, '▾'))),
                    h('td', { className: 'ad3-muted', 'data-label': L('Last login', 'آخرین ورود') }, fmtDate(a.last_login)),
                    h('td', { className: 'ad3-actions-cell', 'data-label': L('Actions', 'عملیات') }, h('div', { className: 'cl-actions' },
                        act(L('Credit', 'اعتبار'), 'finance', () => openCreditAdmin(a)),
                        act(L('Edit', 'ویرایش'), 'edit', () => openEditAdmin(a)),
                        act(L('Delete administrator', 'حذف ادمین'), 'trash', () => remove('admin', a), 'danger')))),
                open && h('tr', { key: 's' + a.id, className: 'ad3-sub' },
                    h('td', { colSpan: 7 },
                        open && (members.length
                            ? h('div', { className: 'ad3-panel' },
                                h('div', { className: 'ad3-panel-head' },
                                    h('strong', null, L('Users of ', 'کاربران ') + (a.username || '#' + a.id)),
                                    h('div', { className: 'ad3-chips' },
                                        h('span', null, L('Active ', 'فعال: ') + cnt(memActive)),
                                        h('span', null, L('Used ', 'مصرف: ') + fmtGb(memUsed)))),
                                h('table', { className: 'ad3-inner' },
                                    h('thead', null, h('tr', null, [L('User', 'کاربر'), L('Status', 'وضعیت'), L('Usage', 'مصرف'), L('Volume', 'حجم'), L('Expiry', 'انقضا')].map(s => h('th', { key: s }, s)))),
                                    h('tbody', null, members.map(c => {
                                        const q = clientQuota(c), u = clientUsed(c), pct = q > 0 ? Math.min(100, u / q * 100) : 0;
                                        return h('tr', { key: c.email + '@' + c.panel_id },
                                            h('td', null, h('bdi', { dir: 'ltr' }, c.email)),
                                            h('td', null, h('span', { className: 'ad3-dot ' + clientTone(c) }, clientState(c))),
                                            h('td', { style: { minWidth: 120 } }, h('div', { className: 'ad2-client-bar' }, h('span', { style: { width: pct.toFixed(1) + '%' } }))),
                                            h('td', null, h('span', { dir: 'ltr' }, q > 0 ? q.toFixed(2) + ' GB' : '∞')),
                                            h('td', { className: 'ad3-muted' }, clientExp(c)));
                                    }))))
                            : h('div', { className: 'ad3-panel ad3-panel-empty' }, L('This administrator has no users yet.', 'این ادمین هنوز کاربری ندارد.'))))),
            ];
        };

        const head = h('div', { className: 'ad2-top' },
            h('div', null,
                h('h2', null, L('Administrators', 'مدیریت ادمین‌ها')),
                h('p', null, L('Create administrators, manage their prepaid traffic credit, usage coefficient and client limits.',
                    'ساخت ادمین‌ها، مدیریت اعتبار حجمی پیش‌پرداخت، ضریب مصرف و سقف کاربران هر ادمین.'))),
            h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap' } },
                h('button', { type: 'button', className: 'btn secondary', onClick: exportAdminsCsv, disabled: !rows.length }, L('Export CSV', 'خروجی CSV')),
                h('button', { type: 'button', className: 'btn secondary', onClick: refreshAdmins }, L('Refresh', 'به‌روزرسانی')),
                h('button', { type: 'button', className: 'btn primary', onClick: openAddAdmin }, L('+ New administrator', '+ ادمین جدید'))));

        const kpis = h('div', { className: 'ad2-kpis' },
            kpi('admins', L('Administrators', 'ادمین‌ها'), cnt(counts.all),
                L(cnt(counts.active) + ' active · ' + cnt(counts.disabled) + ' disabled', cnt(counts.active) + ' فعال · ' + cnt(counts.disabled) + ' غیرفعال')),
            kpi('finance', L('Remaining credit', 'اعتبار باقی‌مانده'), fmtGb(totals.credit),
                L('Total prepaid credit left', 'مجموع اعتبار پیش‌پرداخت باقی‌مانده')),
            kpi('forecast', L('Total usage', 'مجموع مصرف'), fmtGb(totals.used),
                L(cnt(totals.clients) + ' clients', cnt(totals.clients) + ' کاربر')),
            kpi('dataHealth', L('Needs attention', 'نیازمند بررسی'), cnt(counts.attention),
                totals.unfunded > 0
                    ? L('Usage beyond credit: ', 'مصرف بیش از اعتبار: ') + fmtGb(totals.unfunded)
                    : L('Low or depleted credit', 'اعتبار کم یا تمام‌شده'),
                counts.attention > 0 || totals.unfunded > 0));

        const sortOptions = [
            ['newest', L('Newest', 'جدیدترین')],
            ['credit', L('Most credit', 'بیشترین اعتبار')],
            ['usage', L('Most usage', 'بیشترین مصرف')],
            ['clients', L('Most clients', 'بیشترین کاربر')],
            ['name', L('Name', 'نام کاربری')]
        ];
        const tools = h('div', { className: 'ad2-tools' },
            h('label', { className: 'ad2-search' },
                h('input', {
                    type: 'search', value: adminQuery, placeholder: L('Search by username…', 'جستجوی نام کاربری…'),
                    'aria-label': L('Search administrators', 'جستجوی ادمین‌ها'),
                    onChange: e => setAdminQuery(e.target.value)
                }),
                adminQuery && h('button', { type: 'button', className: 'ad3-clear', 'aria-label': L('Clear search', 'پاک کردن جستجو'), onClick: () => setAdminQuery('') }, '×')),
            h('div', { className: 'ad2-chips', role: 'group', 'aria-label': L('Filter administrators', 'فیلتر ادمین‌ها') },
                chip('all', L('All', 'همه'), counts.all),
                chip('active', L('Active', 'فعال'), counts.active),
                chip('disabled', L('Disabled', 'غیرفعال'), counts.disabled),
                chip('attention', L('Needs attention', 'نیازمند بررسی'), counts.attention),
                chip('managers', L('Managers', 'مدیران'), counts.managers)),
            h('span', { className: 'ad3-result' }, L('Showing ', 'نمایش ') + cnt(list.length) + L(' of ', ' از ') + cnt(rows.length)),
            h('select', { className: 'ad2-sort', value: adminSort, 'aria-label': L('Sort', 'مرتب‌سازی'), onChange: e => setAdminSort(e.target.value) },
                sortOptions.map(([v, label]) => h('option', { key: v, value: v }, label))));

        let body;
        if (!rows.length) {
            body = h('div', { className: 'card ad2-empty' },
                h(Ico, { n: 'admins', size: 34 }),
                h('strong', null, L('No administrators yet', 'هنوز ادمینی ساخته نشده است')),
                h('p', { className: 'muted' }, L('Create the first administrator and assign prepaid traffic credit.', 'اولین ادمین را بسازید و برایش اعتبار حجمی تعیین کنید.')),
                h('button', { type: 'button', className: 'btn primary', onClick: openAddAdmin }, L('+ New administrator', '+ ادمین جدید')));
        } else if (!list.length) {
            body = h('div', { className: 'card ad2-empty' },
                h('strong', null, L('No administrators match this filter', 'ادمینی با این فیلتر پیدا نشد')),
                h('button', { type: 'button', className: 'btn secondary', onClick: () => { setAdminQuery(''); setAdminFilter('all'); } }, L('Clear filters', 'پاک کردن فیلترها')));
        } else {
            body = h('div', { className: 'ad3-table-wrap' }, h('table', { className: 'ad3-table' },
                h('thead', null, h('tr', null, [L('Administrator', 'ادمین'), L('Status', 'وضعیت'), L('Remaining credit', 'اعتبار باقی‌مانده'), L('Used', 'مصرف‌شده'), L('Users', 'کاربران'), L('Last login', 'آخرین ورود'), L('Actions', 'عملیات')].map(s => h('th', { key: s }, s)))),
                h('tbody', null, list.flatMap(adminRow))));
        }

        return h('div', { className: 'page-admins ad2-page' }, head, kpis, tools, body);
    };

    const pageMap = { app: () => React.createElement(StableVpnPage, { rtl, api, notify, appBasePath }), myApi: () => React.createElement(MyApiPanel, { api, notify, rtl, appBasePath }), sales: () => renderXPages('sales'), dataHealth: () => renderXPages('dataHealth'), overview: renderOverview, monitoring: renderServerOverview, clients: renderClients, bulkTraffic: renderBulkTraffic, trafficHistory: renderTrafficHistory, panels: renderPanels, admins: renderAdmins, settings: renderSettings };
    const settingsGroups = window.SettingsLayout.groupsFor(me, rtl);
    const settingsSubItems = settingsGroups.flatMap(g => g.items.map(it => [it.id, it.label, it.icon]));
    const cmdItems = (() => {
        const navGroup = rtl ? 'ناوبری' : 'Navigation', actGroup = rtl ? 'عملیات' : 'Actions', stGroup = rtl ? 'تنظیمات' : 'Settings';
        const items = [];
        navItems.filter(navVisible).forEach(n => items.push({ label: t(n.id), group: navGroup, icon: n.id, keywords: (n.fa || '') + ' ' + (n.en || ''), run: () => { if (n.href) { window.location.assign(new URL(n.href, window.location.href).href); return; } setPage(n.id); setMenuOpen(false); } }));
        settingsSubItems.forEach(([id, label, icon]) => items.push({ label, group: stGroup, icon, keywords: id, run: () => { setSettingsTab(id); setPage('settings'); setMenuOpen(false); } }));
        (data.clients || []).slice(0, 80).forEach(c => c.email && items.push({ label: c.email, group: rtl ? 'کلاینت‌ها' : 'Clients', icon: 'user', keywords: c.email + ' client ' + (c.panel || ''), hint: c.panel || '', run: () => { setQuery(c.email); setClientFilter('all'); setPage('clients'); setMenuOpen(false); } }));
        items.push({ label: t('newClient'), group: actGroup, icon: 'plus', keywords: 'new client create ' + (rtl ? 'کلاینت جدید' : ''), run: () => { setPage('clients'); setMenuOpen(false); setTimeout(() => openModal('client'), 0); } });
        owner && items.push({ label: t('newPanel'), group: actGroup, icon: 'plus', keywords: 'new panel connect ' + (rtl ? 'پنل جدید' : ''), run: () => { setPage('panels'); setMenuOpen(false); setTimeout(() => openModal('panel'), 0); } });
        items.push({ label: t('refreshData'), group: actGroup, icon: 'refresh', keywords: 'refresh reload ' + (rtl ? 'بروزرسانی' : ''), run: () => { load(true).then(() => loadClients()); notify(rtl ? 'اطلاعات بروزرسانی شد.' : 'Data refreshed.', 'ok'); } });
        items.push({ label: rtl ? 'تغییر زبان' : 'Switch language', group: actGroup, icon: 'language', keywords: 'language fa en فارسی english زبان', run: () => { const next = rtl ? 'en' : 'fa'; setLang(next); localStorage.setItem('xp-lang', next); } });
        items.push({ label: rtl ? 'تغییر تم' : 'Switch theme', group: actGroup, icon: 'palette', keywords: 'theme dark light mode تم', run: cycleTheme });
        items.push({ label: t('logout'), group: actGroup, icon: 'logout', keywords: 'logout exit خروج', run: () => logout() });
        return items;
    })();
    const isMobileNav = () => window.matchMedia && window.matchMedia('(max-width:760px)').matches;
    const navButton = n => n.id === 'settings' ? React.createElement('div', { key: n.id, className: 'settings-nav-wrap' + (settingsNavOpen ? ' is-open' : '') },
        React.createElement('button', { className: page === n.id ? 'active' : '', title: t(n.id), 'aria-label': t(n.id), 'aria-expanded': settingsNavOpen, onClick: () => { setPage(n.id); if (isMobileNav()) { setSettingsNavOpen(v => !v); } else { setMenuOpen(false); } } },
            React.createElement('span', { className: 'ico' }, React.createElement(Ico, { n: n.id })),
            React.createElement('span', { className: 'nav-text' }, t(n.id))),
        React.createElement('div', { className: 'settings-nav-flyout' },
            React.createElement('div', { className: 'settings-sub-inner' },
                settingsGroups.map(g => React.createElement(React.Fragment, { key: g.id },
                    React.createElement('div', { className: 'settings-sub-label' }, g.label),
                    g.items.map(({ id, label, icon }) => React.createElement('button', { key: id, type: 'button', title: label, 'aria-label': label, className: settingsTab === id && page === 'settings' ? 'active' : '', onClick: () => { setSettingsTab(id); setPage('settings'); setMenuOpen(false); setSettingsNavOpen(false); } },
                        React.createElement('span', { className: 'ico' }, React.createElement(Ico, { n: icon, size: 16 })),
                        React.createElement('span', { className: 'nav-text' }, label)))))))) :
        React.createElement('button', { key: n.id, className: page === n.id ? 'active' : '', title: t(n.id), 'aria-label': t(n.id), onClick: () => { setPage(n.id); setMenuOpen(false); } },
            React.createElement('span', { className: 'ico' }, React.createElement(Ico, { n: n.id })),
            React.createElement('span', { className: 'nav-text' }, t(n.id)));
    return React.createElement("div", { className: "app", "data-theme": theme, "data-bg": animations ? bg : 'off', "data-compact": compact, "data-anim": animations ? 'true' : 'false', "data-reduced": reduced ? 'true' : 'false', "data-mode":resolvedMode, "data-style":themeStyle, "data-base":baseColor, "data-accent":accent, "data-radius":radius, dir: rtl ? 'rtl' : 'ltr', style: Object.assign({ '--fx': intensity / 100 }, customAccentStyle) },
        React.createElement("div", { className: "ambient", style: { opacity: .35 + intensity / 150 } },
            React.createElement("div", { className: "orb", style: { opacity: .06 + intensity / 700 } }),
            React.createElement("div", { className: "orb two", style: { opacity: .05 + intensity / 900 } }),
            React.createElement("div", { className: "gridfx", style: { opacity: bg === 'grid' ? .28 : .08 } }),
            React.createElement("div", { className: "particles", style: { opacity: bg === 'stars' ? .3 : .1 } })),
        React.createElement("div", { className: 'layout ' + (sidebarCollapsed && !sbPeek ? 'sidebar-collapsed' : '') + (sidebarCollapsed && sbPeek ? ' sidebar-peek' : '') },
            menuOpen && React.createElement("button", { "aria-label": "Close navigation", className: "sidebar-backdrop", onClick: () => setMenuOpen(false) }),
            React.createElement("aside", { className: 'sidebar ' + (menuOpen ? 'open' : ''),
                onMouseEnter: () => { if (!sidebarCollapsed || !window.matchMedia('(hover: hover) and (min-width: 761px)').matches) return; clearTimeout(sbTimer.current); sbTimer.current = setTimeout(() => setSbPeek(true), 90); },
                onMouseLeave: () => { clearTimeout(sbTimer.current); sbTimer.current = setTimeout(() => setSbPeek(false), 160); } },
                React.createElement("div", { className: "brand" },
                    React.createElement("div", { className: "brandmark" }, "AM"),
                    React.createElement("div", { className: "brand-copy" },
                        React.createElement("h1", null, "AMPanel"),
                        React.createElement("small", null, "Stable VPN \u00B7 Premium")),
                    React.createElement("button", { type: "button", className: "iconbtn pin-toggle " + (!sidebarCollapsed ? 'is-pinned' : ''), title: sidebarCollapsed ? (rtl ? 'ثابت‌کردن و باز نگه‌داشتن منو' : 'Pin and keep sidebar open') : (rtl ? 'برداشتن پین و نمایش فقط آیکون‌ها' : 'Unpin and show icons only'), "aria-pressed": !sidebarCollapsed, onClick: () => { setSbPeek(false); setSidebarCollapsed(v => { localStorage.setItem('amp-sidebar-collapsed', String(!v)); return !v; }); } },
                        React.createElement(Ico, { n: "pin", size: 19 }))),
                React.createElement("div", null,
                    React.createElement("div", { className: "nav-label" }, t('MAIN')),
                    React.createElement("div", { className: "nav" }, navItems.filter(n => n.group === 'MAIN' && navVisible(n)).map(navButton))),
                ['MANAGEMENT', 'SALES', 'TOOLS', 'SETTINGS'].map(group => React.createElement("div", { key: group },
                    React.createElement("div", { className: "nav-label" }, ({MANAGEMENT: rtl ? 'مدیریت' : 'MANAGEMENT', SALES: rtl ? 'فروش' : 'SALES', TOOLS: rtl ? 'ابزارها' : 'TOOLS', SETTINGS: rtl ? 'تنظیمات' : 'SETTINGS'})[group]),
                    React.createElement("div", { className: "nav" }, navItems.filter(n => n.group === group && navVisible(n)).map(navButton)))),
                React.createElement("div", { className: "sidebar-bottom" },
                                        (() => {
                        // Admins see their own prepaid credit: lifetime charged usage + current balance.
                        // Owner/manager keeps the existing panel-wide traffic display unchanged.
                        if (!owner) {
                            const used = Math.max(0, Number(me?.consumed ?? me?.sold ?? 0));   // مصرف کاربران ادمین، با ضریب هر کاربر
                            const remaining = Math.max(0, Number(me?.volume || 0));
                            const total = used + remaining;
                            const pc = total > 0 ? Math.min(100, used / total * 100) : 0;
                            const fmt = v => (v >= 100 ? v.toFixed(0) : v.toFixed(2)).replace(/\.00$/, '');
                            return React.createElement("div", { className: "side-traffic", title: rtl ? 'مصرف‌شده: ' + fmt(used) + ' گیگابایت؛ باقی‌مانده: ' + fmt(remaining) + ' گیگابایت؛ کل اعتبار: ' + fmt(total) + ' گیگابایت' : 'Used: ' + fmt(used) + ' GB; remaining: ' + fmt(remaining) + ' GB; total credit: ' + fmt(total) + ' GB' },
                                React.createElement("div", { className: "side-traffic-top" },
                                    React.createElement("span", { className: "side-traffic-ico" }, React.createElement(Ico, { n: "monitoring", size: 15 })),
                                    React.createElement("small", null, rtl ? 'اعتبار مصرف‌شده' : 'Credit used')),
                                React.createElement("b", { dir: "ltr" }, fmt(used) + ' / ' + fmt(total) + ' GB'),
                                React.createElement("div", { className: "side-traffic-top", style: { justifyContent: 'space-between', marginTop: 5 } },
                                    React.createElement("small", null, rtl ? 'باقی‌مانده' : 'Remaining'),
                                    React.createElement("small", { dir: "ltr", style: { color: 'var(--success)', fontWeight: 800 } }, fmt(remaining) + ' GB')),
                                total > 0 && React.createElement("div", { className: "side-traffic-bar" }, React.createElement("span", { style: { width: pc + '%' } })));
                        }
                        const clientTot = (data.clients || []).reduce((a, c) => a + Number(c.used || 0), 0), liveOf = x => (x.live_traffic_bytes != null ? (Number(x.live_traffic_bytes) || 0) : (Number(x.client_traffic_bytes) || 0)), panelBytes = (cs.panels || []).reduce((a, x) => a + liveOf(x), 0), perPanel = (cs.panels || []).map(x => (x.name || x.panel_id) + ': ' + (liveOf(x) / 1073741824).toFixed(3) + ' GB').join('\\n'), cumBytes = (cs.panels || []).reduce((a, x) => a + (x.traffic_bytes != null ? (Number(x.traffic_bytes) || 0) : liveOf(x)), 0) / 1073741824, rawClients = (cs.panels || []).reduce((a, x) => a + (Number(x.client_traffic_bytes) || 0), 0) / 1073741824, tot = panelBytes / 1073741824, cap = (data.clients || []).reduce((a, c) => a + clientQuota(c), 0), pc = cap > 0 ? Math.min(100, tot / cap * 100) : 0, txt = tot >= 1024 ? (tot / 1024).toFixed(3) + ' TB' : tot.toFixed(3) + ' GB'; return React.createElement("div", { className: "side-traffic", title: (rtl ? 'مصرف فعلی هر پنل (بدون ضریب):\\n' : 'Current live usage per panel (without coefficient):\\n') + perPanel + (rtl ? '\\n— جمع مصرف فعلی پنل‌ها: ' : '\\n— Current live usage total (matches the headline): ') + tot.toFixed(3) + ' GB' + (rtl ? '\\n— شمارندهٔ تجمعی مستقل (با حذف اینباند کم نمی‌شود): ' : '\\n— Independent cumulative counter (does not decrease when an inbound is deleted): ') + cumBytes.toFixed(3) + ' GB' },
                        React.createElement("div", { className: "side-traffic-top" },
                            React.createElement("span", { className: "side-traffic-ico" },
                                React.createElement(Ico, { n: "monitoring", size: 15 })),
                            React.createElement("small", null, rtl ? 'ترافیک مصرفی کل' : 'Total traffic used')),
                        React.createElement("b", { dir: "ltr" }, txt),
                        cap > 0 && React.createElement("div", { className: "side-traffic-bar" },
                            React.createElement("span", { style: { width: pc + '%' } }))); })(),
                    React.createElement("button", { className: "cmd-open-btn", type: "button", title: rtl ? 'جستجوی سریع (Ctrl+K)' : 'Quick search (Ctrl+K)', "aria-label": rtl ? 'جستجوی سریع' : 'Quick search', "aria-keyshortcuts": "Control+K", onClick: () => setCmdOpen(true) },
                        React.createElement(Ico, { n: "search", size: 15 }),
                        React.createElement("span", { className: "nav-text" }, rtl ? 'جستجوی سریع…' : 'Quick search…'),
                        React.createElement("kbd", { className: "cmd-kbd" }, "Ctrl K")),
                    React.createElement("div", { className: "side-tools" },
                        React.createElement("button", { className: "logout-btn", title: t('logout'), "aria-label": t('logout'), onClick: logout },
                            React.createElement("span", { className: "logout-ico" },
                                React.createElement(Ico, { n: "logout", size: 15 })),
                            React.createElement("span", { className: "nav-text" }, t('logout'))),
                        React.createElement("button", { className: "side-chip", type: "button", title: lang === 'fa' ? 'تغییر زبان به انگلیسی' : 'Switch language to Persian', "aria-label": lang === 'fa' ? 'تغییر زبان به انگلیسی' : 'Switch language to Persian', onClick: () => { const next = lang === 'fa' ? 'en' : 'fa'; setLang(next); localStorage.setItem('xp-lang', next); } },
                            React.createElement(Ico, { n: "language", size: 15 })),
                        React.createElement("button", { className: "side-chip", title: rtl ? 'تغییر تم' : 'Switch theme', "aria-label": rtl ? 'تغییر تم' : 'Switch theme', onClick: cycleTheme },
                            React.createElement(Ico, { n: "palette", size: 15 }))))),
            React.createElement("main", { className: "main" },
                React.createElement("header", { className: "topbar" },
                    React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: 12 } },
                        React.createElement("button", { className: "iconbtn big mobile-menu", "aria-label": "Menu", onClick: () => setMenuOpen(!menuOpen) },
                            React.createElement(Ico, { n: "menu", size: 24 })),
                        React.createElement("div", { className: "heading" },
                            React.createElement("h2", null, pageTitle),
                            React.createElement("p", null, t('subtitle')))),
                    React.createElement('button', { type: 'button', className: 'panel-refresh phase-' + refreshPhase, disabled: refreshPhase === 'loading', onClick: refresh, 'aria-label': rtl ? 'به‌روزرسانی اطلاعات' : 'Refresh data', 'aria-busy': refreshPhase === 'loading' },
                        React.createElement('span', { className: 'refresh-orbit', 'aria-hidden': true }, React.createElement(Ico, { n: refreshPhase === 'done' ? 'check' : refreshPhase === 'error' ? 'x' : 'refresh', size: 17 })),
                        React.createElement('span', { role: 'status', 'aria-live': 'polite' }, refreshPhase === 'loading' ? (rtl ? 'در حال همگام‌سازی…' : 'Syncing…') : refreshPhase === 'done' ? (rtl ? 'به‌روز شد' : 'Updated') : refreshPhase === 'error' ? (rtl ? 'تلاش دوباره' : 'Try again') : (rtl ? 'به‌روزرسانی' : 'Refresh')))), 
                pageMap[page] && !(['panels'].includes(page) && !owner) ? React.createElement(ErrorBoundary, { key: page, rtl, label: String(page), onRetry: () => bumpUi(n => n + 1) }, guarded(pageMap[page])) : React.createElement("div", { className: "card empty" },
                    React.createElement("div", { className: "big" }, "\uD83D\uDD12"),
                    React.createElement("strong", null, t('noPermission'))),
                React.createElement("footer", { style: { display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', padding: '22px 3px 0', color: 'var(--muted)', fontSize: 10 } },
                    React.createElement("span", null, "\u25C8 AMPanel \u00B7 Stable VPN"),
                    React.createElement("span", null,
                        "Protected session \u00B7 ",
                        new Date().getFullYear())))),
        cmdOpen && me && React.createElement(CommandPalette, { rtl, onClose: () => setCmdOpen(false), items: cmdItems, notify }),
        modal && React.createElement(ErrorBoundary, { key: 'modal-' + (modal.kind || modal.type || ''), rtl, overlay: true, label: 'modal', onRetry: () => setModal(null) }, guarded(renderModal)),
        toast && React.createElement("div", { className: "toast-stack" },
            React.createElement("div", { className: 'toast ' + toast.type },
                React.createElement("span", { className: 'toast-ico ' + toast.type }, React.createElement(Ico, { n: toast.type === 'ok' ? 'check' : 'bell', size: 14 })),
                toast.message)));
}
ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(ErrorBoundary, { full: true, label: 'app' }, React.createElement(App, null)));

    }catch(error){showFailure(error)}
  }).catch(showFailure);
})();
