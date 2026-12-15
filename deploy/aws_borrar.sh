#!/usr/bin/env bash
# Borra todo lo que creó deploy/aws_crear.sh: la instancia "lab3-iot" (y su disco),
# el security group "lab3-iot-sg" y el par de claves "lab3-iot-key".
# Se ejecuta en AWS CloudShell:
#
#   bash deploy/aws_borrar.sh
#
# No toca ningún otro recurso de la cuenta.

set -euo pipefail

REGION="${REGION:-us-east-2}"
NOMBRE="lab3-iot"
GRUPO="lab3-iot-sg"
CLAVE="lab3-iot-key"
PEM="$HOME/.ssh/$CLAVE.pem"

a() { aws --region "$REGION" --output text "$@"; }

echo "Se borrará en $REGION: la instancia '$NOMBRE' con su disco, el security group '$GRUPO'"
echo "y el par de claves '$CLAVE'. Los datos del servidor se pierden."
read -r -p "Escriba BORRAR para continuar: " RESPUESTA
[[ "$RESPUESTA" == "BORRAR" ]] || { echo "Cancelado."; exit 0; }

INSTANCIAS="$(a ec2 describe-instances \
    --filters Name=tag:Name,Values="$NOMBRE" Name=instance-state-name,Values=pending,running,stopping,stopped \
    --query 'Reservations[].Instances[].InstanceId')"
if [[ -n "$INSTANCIAS" && "$INSTANCIAS" != "None" ]]; then
    echo "Terminando la instancia: $INSTANCIAS"
    a ec2 terminate-instances --instance-ids $INSTANCIAS >/dev/null
    echo "Esperando a que termine (1 o 2 minutos)..."
    a ec2 wait instance-terminated --instance-ids $INSTANCIAS
    echo "Instancia terminada (el disco se borra con ella)."
else
    echo "No hay instancia $NOMBRE."
fi

SG="$(a ec2 describe-security-groups --filters Name=group-name,Values="$GRUPO" --query 'SecurityGroups[0].GroupId')"
if [[ -n "$SG" && "$SG" != "None" ]]; then
    # La interfaz de red de la instancia tarda unos segundos en liberarse.
    for i in $(seq 1 12); do
        if a ec2 delete-security-group --group-id "$SG" >/dev/null 2>&1; then
            echo "Security group $SG borrado."
            break
        fi
        (( i == 12 )) && { echo "No se pudo borrar $SG. Vuelva a ejecutar el script en un minuto."; exit 1; }
        sleep 10
    done
else
    echo "No hay security group $GRUPO."
fi

if a ec2 describe-key-pairs --key-names "$CLAVE" >/dev/null 2>&1; then
    a ec2 delete-key-pair --key-name "$CLAVE" >/dev/null
    echo "Par de claves $CLAVE borrado."
fi
rm -f "$PEM" "$HOME/.ssh/lab3-iot-known_hosts"

echo
echo "Listo. No queda ningún recurso de $NOMBRE en $REGION."
