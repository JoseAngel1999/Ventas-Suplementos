#!/usr/bin/env python3
"""
Configuración única de autenticación Gmail OAuth2.
Ejecuta este script UNA VEZ para autorizar el acceso a tu Gmail.

Pasos previos:
  1. Ve a https://console.cloud.google.com/
  2. Crea o selecciona un proyecto
  3. Activa la Gmail API (APIs & Services > Library > Gmail API)
  4. Crea credenciales OAuth 2.0 (APIs & Services > Credentials > Create > OAuth client ID)
     - Tipo de aplicación: "Desktop app"
  5. Descarga el JSON y guárdalo como credentials.json en:
     /home/user/Ventas-Suplementos/credentials.json
  6. Ejecuta:  python3 setup_gmail_auth.py
"""

from pathlib import Path

BASE_DIR     = Path("/home/user/Ventas-Suplementos")
CREDENTIALS  = BASE_DIR / "credentials.json"
TOKEN_FILE   = BASE_DIR / "token.json"
SCOPES       = ["https://www.googleapis.com/auth/gmail.compose"]


def main() -> None:
    if not CREDENTIALS.exists():
        print("ERROR: No se encontró credentials.json")
        print(__doc__)
        return

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("ERROR: Instala las dependencias primero:")
        print("  pip install -r requirements.txt")
        return

    print("Abriendo navegador para autenticar con Google…")
    flow  = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS), SCOPES)
    creds = flow.run_local_server(port=0)

    TOKEN_FILE.write_text(creds.to_json())
    print(f"\n✅ Autenticación completada.")
    print(f"   Token guardado en: {TOKEN_FILE}")
    print("\nYa puedes ejecutar generar_reporte.py — creará borradores en Gmail sin interacción.")


if __name__ == "__main__":
    main()
