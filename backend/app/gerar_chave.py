"""Gera a chave do cofre: python -m app.gerar_chave  (guarde-a com segurança; sem ela os certificados não abrem)."""
from cryptography.fernet import Fernet

if __name__ == "__main__":
    print(Fernet.generate_key().decode())
