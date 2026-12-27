"""
Atualiza a cópia das tabelas de códigos fiscais que vai junto com o Drux (motor/codigos_fiscais.json.gz).

O site já confere as fontes todo dia sozinho; esta cópia só serve de ponto de partida para uma instalação nova.
Uso, na pasta backend:  python ferramentas/gerar_codigos.py
"""
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.codigos_fiscais import EMBUTIDA, montar  # noqa: E402

if __name__ == "__main__":
    t = montar()
    with EMBUTIDA.open("wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as g:
        g.write(json.dumps(t, separators=(",", ":"), ensure_ascii=False).encode())
    for k, v in t["fontes"].items():
        print(f"{k}: versão {v['versao']}, publicada em {v['publicado']}")
    print(f"{len(t['servicos'])} serviços, {len(t['nbs'])} NBS, {len(t['classes'])} cClassTrib, "
          f"{len(t['relacoes'])} subitens, {EMBUTIDA.stat().st_size // 1024} KB")
