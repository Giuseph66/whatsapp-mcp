(() => {
  const password = document.getElementById('password');
  const error = document.getElementById('login-error');
  const toggle = document.getElementById('password-toggle');

  // O servidor redireciona para /?erro=1 quando usuário ou senha não conferem.
  const query = new URLSearchParams(location.search);
  if (query.has('erro')) {
    error.hidden = false;
    password.setAttribute('aria-invalid', 'true');
    password.setAttribute('aria-describedby', 'login-error');
    if (query.get('erro') === 'bloqueado') {
      // 5 tentativas erradas: o acesso só volta quando o administrador liberar.
      error.textContent = 'Você não pode acessar. Por favor, converse com o administrador para liberar o seu acesso.';
      for (const field of document.querySelectorAll('form input, form button')) field.disabled = true;
    } else {
      const left = Number(query.get('restam'));
      if (left >= 1 && left <= 4) error.textContent = 'Usuário ou senha incorretos. ' + (left === 1 ? 'Resta 1 tentativa' : 'Restam ' + left + ' tentativas') + ' antes do bloqueio.';
      password.focus();
    }
  }

  password.addEventListener('input', () => password.removeAttribute('aria-invalid'));

  toggle.addEventListener('click', () => {
    const reveal = password.type === 'password';
    password.type = reveal ? 'text' : 'password';
    toggle.textContent = reveal ? 'Ocultar' : 'Mostrar';
  });
})();
