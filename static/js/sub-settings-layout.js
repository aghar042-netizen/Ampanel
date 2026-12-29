/* Settings > Subscription: splits the flat field list into tabs.
   A { tab: id } item in `items` sends every following field to that tab. */
(function (root) {
  const TABS = [
    ['link', 'Link & domain', 'لینک و دامنه'],
    ['page', 'Subscription page', 'صفحهٔ اشتراک'],
    ['app', 'VPN app', 'برنامهٔ VPN'],
    ['advanced', 'Advanced', 'پیشرفته']
  ];

  function group(items) {
    const out = {};
    TABS.forEach(([id]) => { out[id] = []; });
    let current = TABS[0][0];
    items.forEach(it => {
      if (it && it.tab) current = it.tab;
      else if (it) out[current].push(it);
    });
    return out;
  }

  // Status rows: the Title/Announce sync result belongs to the VPN app tab, the rest (SSL, current link) to the link tab.
  function statusFor(tab, rows) {
    return (rows || []).filter(r => (r.key === 'sync' ? 'app' : 'link') === tab);
  }

  function SubSettingsTabs({ rtl, items, status }) {
    const h = root.React.createElement;
    const [tab, setTab] = root.React.useState(TABS[0][0]);
    const fields = group(items)[tab];
    return h('div', { style: { marginTop: 14 } },
      h('div', { className: 'settings-tabs', role: 'tablist' },
        TABS.map(([id, en, fa]) => h('button', { key: id, type: 'button', role: 'tab', 'aria-selected': tab === id, className: 'tc-tab' + (tab === id ? ' on' : ''), onClick: () => setTab(id) }, rtl ? fa : en))),
      h('div', { className: 'form-grid', role: 'tabpanel' }, ...fields),
      h('div', null, statusFor(tab, status)));
  }

  const api = { TABS, group, statusFor, SubSettingsTabs };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SubSettingsLayout = api;
})(typeof window !== 'undefined' ? window : globalThis);
