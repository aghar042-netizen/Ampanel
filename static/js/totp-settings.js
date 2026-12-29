/* Settings tab "Security": optional two-factor login for every panel user (API: totp2fa.py). */
(function (root) {
  function SecuritySettings({ rtl, api, notify }) {
    const R = root.React, h = R.createElement;
    const [st, setSt] = R.useState(null);       // { enabled, recovery_left }
    const [setup, setSetup] = R.useState(null); // { secret, uri, qr }
    const [codes, setCodes] = R.useState(null);
    const [password, setPassword] = R.useState('');
    const [code, setCode] = R.useState('');
    const [busy, setBusy] = R.useState(false);
    const L = (en, fa) => rtl ? fa : en;

    const reset = () => { setSetup(null); setCodes(null); setPassword(''); setCode(''); };
    const load = () => api('/api/2fa').then(setSt).catch(e => notify(e.message, 'error'));
    R.useEffect(() => { let alive = true; api('/api/2fa').then(v => { if (alive) setSt(v); }).catch(e => notify(e.message, 'error')); return () => { alive = false; }; }, []);
    const done = () => { reset(); load(); };
    const run = async (path, body, next) => {
      setBusy(true);
      try { next(await api(path, { method: 'POST', body: JSON.stringify(body) })); }
      catch (e) { notify(e.message, 'error'); }
      finally { setBusy(false); }
    };

    const field = (label, props) => h('div', { className: 'field', style: { marginTop: 12 } }, h('label', null, label), h('input', { dir: 'ltr', ...props }));
    const passwordField = () => field(L('Current password', 'رمز عبور فعلی'), { type: 'password', autoComplete: 'current-password', value: password, onChange: e => setPassword(e.target.value) });
    const codeField = label => field(label, { inputMode: 'text', autoComplete: 'one-time-code', value: code, onChange: e => setCode(e.target.value) });
    const submit = label => h('div', { className: 'modal-foot' }, h('button', { type: 'submit', className: 'btn primary', disabled: busy }, label));
    const form = (onSubmit, ...children) => h('form', { onSubmit: e => { e.preventDefault(); onSubmit(); } }, ...children);
    const mono = { direction: 'ltr', textAlign: 'center', fontFamily: 'ui-monospace,Menlo,Consolas,monospace', overflowWrap: 'anywhere', userSelect: 'all' };

    const body = () => {
      if (!st) return h('div', { className: 'small-muted' }, '…');
      if (codes) return h('div', null,
        h('p', null, L('Save these recovery codes now. Each works once and they are not shown again.', 'این کدهای بازیابی را همین حالا ذخیره کنید. هر کدام یک بار کار می‌کند و دوباره نمایش داده نمی‌شود.')),
        h('pre', { style: { ...mono, lineHeight: 1.9 } }, codes.join('\n')),
        h('div', { className: 'modal-foot' }, h('button', { type: 'button', className: 'btn primary', onClick: done }, L('I saved them', 'ذخیره کردم'))));
      if (st.enabled) return form(
        () => run('/api/2fa/disable', { password, code }, () => { notify(L('Two-factor login disabled', 'ورود دومرحله‌ای غیرفعال شد')); done(); }),
        h('p', null, L('Two-factor login is on. Recovery codes left: ', 'ورود دومرحله‌ای فعال است. کدهای بازیابی باقی‌مانده: ') + st.recovery_left),
        passwordField(), codeField(L('Authenticator or recovery code', 'کد برنامه یا کد بازیابی')),
        submit(L('Disable', 'غیرفعال کردن')));
      if (setup) return form(
        () => run('/api/2fa/enable', { code }, r => setCodes(r.recovery_codes)),
        h('p', null, L('Add this key to your authenticator app, then enter the 6-digit code it shows.', 'این کلید را به برنامهٔ Authenticator اضافه کنید و کد ۶ رقمی آن را وارد کنید.')),
        setup.qr ? h('img', { src: setup.qr, alt: 'QR', style: { display: 'block', width: 200, margin: '10px auto', borderRadius: 8 } }) : null,
        h('div', { style: mono }, setup.secret),
        h('div', { style: { textAlign: 'center', marginTop: 8 } }, h('a', { href: setup.uri }, L('Open in authenticator app', 'باز کردن در برنامهٔ Authenticator'))),
        codeField(L('6-digit code', 'کد ۶ رقمی')),
        submit(L('Enable', 'فعال‌سازی')));
      return form(
        () => run('/api/2fa/setup', { password }, r => { setSetup(r); setPassword(''); }),
        h('p', null, L('Two-factor login is off. It asks for a code from your phone after the password.', 'ورود دومرحله‌ای خاموش است. با فعال کردن آن، بعد از رمز عبور یک کد از گوشی شما خواسته می‌شود.')),
        passwordField(), submit(L('Start setup', 'شروع راه‌اندازی')));
    };

    return h('section', { className: 'card', style: { maxWidth: 560 } },
      h('div', { className: 'card-head' }, h('div', null,
        h('h3', null, L('Two-factor login', 'ورود دومرحله‌ای')),
        h('p', { className: 'small-muted' }, L('Optional extra protection for your account.', 'حفاظت اضافه برای حساب کاربری شما.')))),
      body());
  }

  root.TotpSettings = { SecuritySettings };
})(window);
