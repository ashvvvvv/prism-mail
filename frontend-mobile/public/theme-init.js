(function () {
  var ed = localStorage.getItem('prism_ui_edition') || 'v2';
  if (ed !== 'v2' && ed !== 'apple' && ed !== 'editorial' && ed !== 'decode') ed = 'v2';
  var m = localStorage.getItem('prism_color_mode') || 'system';
  var dark = m === 'dark' || (m !== 'light' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
  var variants = {
    v2: dark ? 'obsidian' : 'porcelain',
    apple: dark ? 'cupertino-dark' : 'cupertino-light',
    editorial: dark ? 'espresso' : 'paper',
    decode: dark ? 'night' : 'day'
  };
  var colors = {
    obsidian: '#0e0e11',
    porcelain: '#fafaf8',
    'cupertino-dark': '#1c1c1e',
    'cupertino-light': '#ffffff',
    espresso: '#171513',
    paper: '#FAF8F4',
    day: '#ffffff',
    night: '#18191b'
  };
  var theme = variants[ed] || 'obsidian';
  document.documentElement.setAttribute('data-edition', ed);
  document.documentElement.setAttribute('data-theme', theme);
  var meta = document.querySelector('meta[name="theme-color"]');
  if (meta && colors[theme]) meta.setAttribute('content', colors[theme]);
})();
