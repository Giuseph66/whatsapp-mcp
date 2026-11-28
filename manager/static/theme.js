try { document.documentElement.dataset.theme = localStorage.getItem('managerTheme') || 'light'; } catch (_) {}
document.addEventListener('DOMContentLoaded', () => {
  const button = document.getElementById('theme-toggle');
  if (!button) return;
  function label() { button.textContent = document.documentElement.dataset.theme === 'dark' ? '☀  Tema claro' : '◐  Tema escuro'; }
  label();
  button.addEventListener('click', () => {
    const value = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = value;
    try { localStorage.setItem('managerTheme', value); } catch (_) {}
    label();
  });
});
