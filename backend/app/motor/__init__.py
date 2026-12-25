"""
Motor de emissão: tudo o que fala com a Sefin Nacional.

- dps.py          dados da DPS e montagem do XML por versão de leiaute
- assinatura.py   assinatura XMLDSig (DPS e eventos)
- certificado.py  leitura do A1 (.pfx) e PEMs temporários para mTLS
- sefin.py        cliente HTTP com retentativa segura (E999, timeout)
- erros.py        tradução das rejeições para linguagem simples
- danfse.py       PDF da nota (NT 008 v1.03.01)
"""
