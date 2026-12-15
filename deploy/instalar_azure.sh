#!/usr/bin/env bash
# Instala el servidor IoT como servicio de systemd en una VM Ubuntu (Azure u otra nube).
#
# Uso (dentro de la VM, desde la carpeta Lab_3):
#   bash deploy/instalar_azure.sh                # detecta la IP pública automáticamente
#   bash deploy/instalar_azure.sh 20.51.10.25    # o se indica a mano
#
# Qué hace:
#   1. Verifica que python3 esté instalado (Ubuntu ya lo trae).
#   2. Averigua la IP pública de la VM.
#   3. Crea el servicio "iot-server", que arranca el servidor al encender la VM
#      y lo reinicia si se cae. Sigue corriendo aunque se cierre la sesión SSH.

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVIDOR_DIR="$REPO_DIR/server"
USUARIO="$(id -un)"
SERVICIO="/etc/systemd/system/iot-server.service"

if [[ ! -f "$SERVIDOR_DIR/server.py" ]]; then
    echo "No se encontró $SERVIDOR_DIR/server.py. Ejecute el script desde el repositorio Lab_3." >&2
    exit 1
fi

if ! command -v python3 >/dev/null; then
    echo "Instalando python3..."
    sudo apt-get update -q && sudo apt-get install -y -q python3
fi
PYTHON="$(command -v python3)"

IP_PUBLICA="${1:-}"
if [[ -z "$IP_PUBLICA" ]]; then
    IP_PUBLICA="$(curl -s --max-time 5 https://api.ipify.org || true)"
fi
if [[ ! "$IP_PUBLICA" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "No se pudo detectar la IP pública. Indíquela a mano:" >&2
    echo "  bash deploy/instalar_azure.sh IP_PUBLICA" >&2
    exit 1
fi

echo "Creando el servicio iot-server (usuario $USUARIO, IP pública $IP_PUBLICA)..."
sudo tee "$SERVICIO" >/dev/null <<EOF
[Unit]
Description=Servidor IoT Lab 3 (UDP 5005, TCP 5006, HTTP 8080)
After=network-online.target
Wants=network-online.target

[Service]
User=$USUARIO
WorkingDirectory=$SERVIDOR_DIR
ExecStart=$PYTHON -u server.py --ip-publica $IP_PUBLICA
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable iot-server >/dev/null 2>&1
sudo systemctl restart iot-server
sleep 2

if systemctl is-active --quiet iot-server; then
    echo
    echo "Servidor en ejecución."
    echo "  Panel web:  http://$IP_PUBLICA:8080/"
    echo "  Sensor:     python3 sensor.py --demo --tipo temperatura --host $IP_PUBLICA"
    echo
    echo "Comandos útiles:"
    echo "  sudo journalctl -u iot-server -f     ver el log en vivo (Ctrl+C para salir)"
    echo "  sudo systemctl restart iot-server    reiniciar (por ejemplo después de git pull)"
    echo "  sudo systemctl stop iot-server       detener"
    echo "  sudo systemctl disable iot-server    no arrancar al encender la VM"
else
    echo "El servicio no arrancó. Revise el error con:" >&2
    echo "  sudo journalctl -u iot-server -n 30 --no-pager" >&2
    exit 1
fi
