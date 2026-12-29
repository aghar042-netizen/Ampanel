/* Settings menu: one list of groups and items, shared by the settings page,
   the sidebar sub-menu and the command palette. */
(function (root) {
  // item: [id, english, persian, icon]
  const GROUPS = [
    { id: 'subscription', en: 'Subscription', fa: 'اشتراک مشتری', items: [
      ['subscription', 'Subscription', 'لینک و صفحهٔ اشتراک', 'qr'],
      ['brand', 'My brand', 'برند من', 'qr'] ] },
    { id: 'access', en: 'Access & security', fa: 'دسترسی و امنیت', items: [
      ['security', 'Login security', 'امنیت ورود', 'shield-check'],
      ['panelAddress', 'Panel address', 'آدرس پنل', 'server'],
      ['rolePermissions', 'Role capabilities', 'قابلیت‌های مدیر و ادمین', 'shield-check'],
      ['api', 'API & bots', 'API و ربات', 'key'] ] },
    { id: 'automation', en: 'Alerts & automation', fa: 'اعلان و خودکارسازی', items: [
      ['notifications', 'Expiry & traffic warnings', 'هشدار انقضا و حجم', 'bell'],
      ['telegram', 'Telegram bot', 'ربات تلگرام', 'bot'],
      ['autoCleanup', 'Auto cleanup', 'حذف خودکار کاربران', 'clean'] ] },
    { id: 'data', en: 'Data & reports', fa: 'داده و گزارش', items: [
      ['backup', 'Backup & restore', 'پشتیبان‌گیری و بازیابی', 'backup'],
      ['logs', 'Activity log', 'گزارش فعالیت', 'audit'] ] },
    { id: 'panel', en: 'Appearance', fa: 'ظاهر و درباره', items: [
      ['theme', 'Theme & language', 'پوسته و زبان', 'palette'],
      ['about', 'About', 'درباره پنل', 'info'] ] }
  ];

  function canSee(id, me) {
    const owner = !!me && me.role === 'owner';
    if (id === 'security') return true;
    if (id === 'brand') return !!me && me.role === 'admin';
    if (owner || id === 'theme') return true;
    return id === 'api' && !!(me && me.permissions && me.permissions.manage_own_api_keys === true);
  }

  // Groups with only the items this user may open, labels already translated.
  function groupsFor(me, rtl) {
    return GROUPS.map(g => ({
      id: g.id,
      label: rtl ? g.fa : g.en,
      items: g.items.filter(([id]) => canSee(id, me)).map(([id, en, fa, icon]) => ({ id, label: rtl ? fa : en, icon }))
    })).filter(g => g.items.length);
  }

  const api = { GROUPS, canSee, groupsFor };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SettingsLayout = api;
})(typeof window !== 'undefined' ? window : globalThis);
