"""Prepara unidades do systemd do usuário; não inicia nem habilita serviços."""
from pathlib import Path

root = Path(__file__).resolve().parents[2]
home = Path.home()
target = home / '.config/systemd/user'
target.mkdir(mode=0o700, parents=True, exist_ok=True)
for template in Path(__file__).parent.glob('*.service.in'):
    destination = target / template.name.removesuffix('.in')
    if destination.exists():
        raise SystemExit(f'Unidade já existe: {destination}; não será sobrescrita.')
    text = template.read_text().replace('@ROOT@', str(root)).replace('@USER_HOME@', str(home))
    destination.write_text(text)
    print(f'Criado: {destination}')
