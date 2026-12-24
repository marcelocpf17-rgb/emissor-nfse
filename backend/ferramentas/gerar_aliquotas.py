"""
Atualiza a tabela de alíquotas do ISS guardada no Drux.

Fonte oficial: https://www.gov.br/nfse/pt-br/biblioteca/aliquotas (arquivo ZIP com um TXT de todas as cidades).
Uso, na pasta backend:  python ferramentas/gerar_aliquotas.py CAMINHO/aliquotas-municipios-AAAAMMDD.txt

Formato gerado (JSON compactado): para cada cidade, uma lista de vigências [alíquota, início, fim] e um texto
com um caractere por código de serviço, na ordem de "codigos" ("0" = sem alíquota; "1" = primeira vigência...).
"""
import csv
import gzip
import json
import re
import sys
from pathlib import Path

DESTINO = Path(__file__).resolve().parents[1] / "app" / "motor" / "aliquotas_iss.json.gz"


def gerar(origem: Path) -> dict:
    data = re.search(r"(\d{4})(\d{2})(\d{2})", origem.name)
    publicado = "-".join(data.groups())
    cidades: dict[str, dict] = {}
    with origem.open(encoding="latin-1", newline="") as f:
        for r in csv.DictReader(f, delimiter=";"):
            cod = r["codigo_servico"]
            fim = (r["dt_fim"] or "")[:10]
            # só o código nacional puro, com alíquota e ainda em vigor na data do arquivo
            if not r["aliquota"] or not cod.endswith(".000") or (fim and fim < publicado):
                continue
            nova = (r["aliquota"].replace(",", "."), r["dt_ini"][:10], fim)
            cidades.setdefault(r["codigo_ibge"], {}).setdefault(cod[:8].replace(".", ""), set()).add(nova)
    codigos = sorted({c for v in cidades.values() for c in v})
    saida = {}
    for ibge, servicos in sorted(cidades.items()):
        vig: list = []
        marcas = []
        for c in codigos:
            opcoes = servicos.get(c, ())
            if len(opcoes) != 1:      # sem alíquota, ou mais de uma: melhor não sugerir
                marcas.append("0")
                continue
            v = next(iter(opcoes))
            if v not in vig:
                vig.append(v)
            marcas.append(chr(ord("0") + vig.index(v) + 1))
        saida[ibge] = [vig, "".join(marcas)]
    return {"publicado": publicado, "codigos": codigos, "cidades": saida}


if __name__ == "__main__":
    tabela = gerar(Path(sys.argv[1]))
    with DESTINO.open("wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as g:
        g.write(json.dumps(tabela, separators=(",", ":")).encode())
    print(f"{len(tabela['cidades'])} cidades, {len(tabela['codigos'])} serviços, {DESTINO.stat().st_size / 1e6:.1f} MB")
