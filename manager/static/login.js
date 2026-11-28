(() => {
  const password = document.getElementById('password');
  const error = document.getElementById('login-error');
  const toggle = document.getElementById('password-toggle');

  // O servidor redireciona para /?erro=1 quando usuário ou senha não conferem.
  if (new URLSearchParams(location.search).has('erro')) {
    error.hidden = false;
    password.setAttribute('aria-invalid', 'true');
    password.setAttribute('aria-describedby', 'login-error');
    password.focus();
  }

  password.addEventListener('input', () => password.removeAttribute('aria-invalid'));

  toggle.addEventListener('click', () => {
    const reveal = password.type === 'password';
    password.type = reveal ? 'text' : 'password';
    toggle.textContent = reveal ? 'Ocultar' : 'Mostrar';
  });
})();
