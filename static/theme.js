(() => {
  'use strict';
  const key = 'aka-panel-theme';
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  const icons = {system:'◐', light:'☀︎', dark:'☾'};
  const labels = {system:'Sistem', light:'Açık', dark:'Koyu'};
  let choice = 'system';
  function read() {
    try {
      const stored = localStorage.getItem(key);
      choice = stored === 'light' || stored === 'dark' ? stored : 'system';
    } catch { choice = 'system'; }
  }
  function apply() {
    document.documentElement.dataset.theme = choice === 'system' ? (system.matches ? 'dark' : 'light') : choice;
    document.querySelectorAll('.theme-picker').forEach(picker => {
      const summary = picker.querySelector('summary');
      summary.title = 'Görünüm · ' + labels[choice];
      summary.setAttribute('aria-label', summary.title);
      picker.querySelector('[data-theme-icon]').textContent = icons[choice];
      picker.querySelectorAll('[data-theme-choice]').forEach(option =>
        option.setAttribute('aria-pressed', String(option.dataset.themeChoice === choice)));
    });
  }
  read(); apply();
  system.addEventListener('change', apply);
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) { read(); apply(); }
  });
  document.addEventListener('DOMContentLoaded', apply);
  document.addEventListener('click', event => {
    const picker = document.querySelector('.theme-picker'), option = event.target.closest('[data-theme-choice]');
    if (!picker) return;
    if (option) {
      choice = option.dataset.themeChoice;
      try {
        if (choice === 'system') localStorage.removeItem(key);
        else localStorage.setItem(key, choice);
      } catch { /* The choice still works in this tab. */ }
      apply(); picker.open = false; picker.querySelector('summary').focus();
    } else if (!picker.contains(event.target)) picker.open = false;
  });
  document.addEventListener('keydown', event => {
    const picker = document.querySelector('.theme-picker[open]');
    if (event.key === 'Escape' && picker) { picker.open = false; picker.querySelector('summary').focus(); }
  });
})();
