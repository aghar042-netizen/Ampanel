/* Admin "My brand" settings tab: own brand / support / Telegram shown on their clients' sub pages. */
(function (root) {
  function BrandSettings({ rtl, api, notify }) {
    const R = root.React, h = R.createElement;
    const [form, setForm] = R.useState(null);
    const [inherited, setInherited] = R.useState({});
    const [busy, setBusy] = R.useState(false);
    const L = (en, fa) => rtl ? fa : en;
    const apply = r => { setForm(r.values); setInherited(r.inherited); };

    R.useEffect(() => {
      let alive = true;
      api('/api/my-branding').then(r => { if (alive) apply(r); }).catch(e => notify(e.message, 'error'));
      return () => { alive = false; };
    }, []);

    const save = async e => {
      e.preventDefault(); setBusy(true);
      try { apply(await api('/api/my-branding', { method: 'POST', body: JSON.stringify(form) })); notify(L('Saved', 'ذخیره شد')); }
      catch (err) { notify(err.message, 'error'); }
      finally { setBusy(false); }
    };
    const field = (key, label, max, dir) => h('div', { className: 'field', style: { marginTop: 12 } }, h('label', null, label),
      h('input', { dir, maxLength: max, value: form[key], placeholder: inherited[key] || '', onChange: e => setForm({ ...form, [key]: e.target.value }) }));

    return h('section', { className: 'card', style: { maxWidth: 560 } },
      h('div', { className: 'card-head' }, h('div', null,
        h('h3', null, L('My brand', 'برند من')),
        h('p', { className: 'small-muted' }, L("Shown on your clients' subscription page. An empty field uses the owner's value.", 'در صفحهٔ اشتراک مشتری‌های شما نمایش داده می‌شود. هر فیلد خالی، مقدار مالک را می‌گیرد.')))),
      form ? h('form', { onSubmit: save },
        field('brand', L('Brand name', 'نام برند'), 80, 'auto'),
        field('support_url', L('Support URL', 'آدرس پشتیبانی'), 300, 'ltr'),
        field('telegram_url', L('Telegram URL', 'آدرس تلگرام'), 300, 'ltr'),
        h('div', { className: 'modal-foot' }, h('button', { type: 'submit', className: 'btn primary', disabled: busy }, L('Save', 'ذخیره'))))
        : h('div', { className: 'small-muted' }, '…'));
  }

  root.MyBranding = { BrandSettings };
})(window);
