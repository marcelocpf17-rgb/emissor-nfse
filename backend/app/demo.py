"""
Cria um certificado A1 FICTÍCIO para experimentar o app no modo demonstração:
  python -m app.demo 36565605000177
Gera demo-certificado.pfx (senha: senha-teste). Não serve para o portal real.
"""
import sys
from pathlib import Path

from .motor.simulador import gerar_pfx

if __name__ == "__main__":
    cnpj = sys.argv[1] if len(sys.argv) > 1 else "36565605000177"
    Path("demo-certificado.pfx").write_bytes(gerar_pfx(cnpj))
    print("demo-certificado.pfx criado (senha: senha-teste)")
