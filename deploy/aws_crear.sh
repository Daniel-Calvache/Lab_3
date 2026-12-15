#!/usr/bin/env bash
# Despliega el servidor IoT en una instancia EC2 de AWS.
# Se ejecuta en AWS CloudShell, desde la carpeta raíz del proyecto:
#
#   bash deploy/aws_crear.sh
#
# Qué hace (si algo ya existe, lo reutiliza; se puede ejecutar varias veces):
#   1. Crea el security group "lab3-iot-sg" con 5005/UDP, 5006/TCP y 8080/TCP abiertos,
#      y SSH (22) abierto solo para la IP de esta sesión de CloudShell.
#   2. Crea el par de claves "lab3-iot-key" y guarda la clave en ~/.ssh/lab3-iot-key.pem.
#   3. Lanza una instancia Ubuntu 24.04 (t3.micro) llamada "lab3-iot".
#   4. Copia la carpeta server/ a la instancia por SSH y la instala como servicio
#      de systemd, que arranca solo al encender la instancia.
#   5. Verifica que el panel responda e imprime la IP pública.
#
# Al ejecutarlo otra vez, vuelve a copiar el código y reinicia el servidor
# (sirve para actualizar después de cambiar el código).
#
# Variables opcionales: REGION (por defecto us-east-2), TIPO (por defecto t3.micro).

set -euo pipefail

REGION="${REGION:-us-east-2}"
TIPO="${TIPO:-t3.micro}"
NOMBRE="lab3-iot"
GRUPO="lab3-iot-sg"
CLAVE="lab3-iot-key"
PEM="$HOME/.ssh/$CLAVE.pem"
KNOWN_HOSTS="$HOME/.ssh/lab3-iot-known_hosts"
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

a() { aws --region "$REGION" --output text "$@"; }
paso() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
falla() { printf '\n\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

[[ -f "$RAIZ/server/server.py" ]] || falla "No se encontró server/server.py. Ejecute el script desde la carpeta del proyecto."
command -v aws >/dev/null || falla "No se encontró el comando aws. Este script está pensado para AWS CloudShell."

# --------------------------------------------------------------------- cuenta
paso "Verificando la cuenta de AWS (región $REGION)"
CUENTA="$(a sts get-caller-identity --query Account)" || falla "No hay credenciales de AWS. Abra CloudShell desde la consola."
echo "Cuenta: $CUENTA"

MI_IP="$(curl -s --max-time 10 https://checkip.amazonaws.com | tr -d '[:space:]')"
[[ "$MI_IP" =~ ^[0-9.]+$ ]] || falla "No se pudo averiguar la IP de CloudShell."
echo "IP de esta sesión de CloudShell: $MI_IP (solo ella podrá entrar por SSH)"

# ------------------------------------------------------------------------ red
paso "Buscando la VPC y la subred por defecto"
VPC="$(a ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId')"
[[ "$VPC" != "None" && -n "$VPC" ]] || falla "La cuenta no tiene VPC por defecto en $REGION."
SUBRED="$(a ec2 describe-subnets --filters Name=vpc-id,Values="$VPC" Name=default-for-az,Values=true \
          --query 'sort_by(Subnets,&AvailabilityZone)[0].SubnetId')"
[[ "$SUBRED" != "None" && -n "$SUBRED" ]] || falla "No se encontró una subred por defecto en la VPC $VPC."
echo "VPC $VPC, subred $SUBRED"

# ------------------------------------------------------------- security group
paso "Configurando el security group $GRUPO"
SG="$(a ec2 describe-security-groups --filters Name=vpc-id,Values="$VPC" Name=group-name,Values="$GRUPO" \
      --query 'SecurityGroups[0].GroupId')"
if [[ "$SG" == "None" || -z "$SG" ]]; then
    SG="$(a ec2 create-security-group --vpc-id "$VPC" --group-name "$GRUPO" \
          --description "Lab 3 IoT: UDP 5005, TCP 5006, HTTP 8080" \
          --tag-specifications "ResourceType=security-group,Tags=[{Key=Name,Value=$GRUPO},{Key=Proyecto,Value=$NOMBRE}]" \
          --query GroupId)"
    echo "Creado $SG"
else
    echo "Ya existe $SG"
fi

permitir() {  # protocolo puerto cidr descripcion
    local salida
    if salida="$(aws --region "$REGION" ec2 authorize-security-group-ingress --group-id "$SG" \
        --ip-permissions "[{\"IpProtocol\":\"$1\",\"FromPort\":$2,\"ToPort\":$2,\"IpRanges\":[{\"CidrIp\":\"$3\",\"Description\":\"$4\"}]}]" 2>&1)"; then
        echo "  Abierto $2/$1 desde $3 ($4)"
    elif grep -q "InvalidPermission.Duplicate" <<<"$salida"; then
        echo "  Ya estaba abierto $2/$1 desde $3"
    else
        falla "No se pudo abrir $2/$1: $salida"
    fi
}
permitir udp 5005 0.0.0.0/0 "Mediciones UDP"
permitir tcp 5006 0.0.0.0/0 "Alarmas TCP"
permitir tcp 8080 0.0.0.0/0 "Panel web HTTP"
permitir tcp 22 "$MI_IP/32" "SSH desde CloudShell"

# ------------------------------------------------------------- par de claves
paso "Configurando el par de claves $CLAVE"
mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
if a ec2 describe-key-pairs --key-names "$CLAVE" >/dev/null 2>&1; then
    [[ -f "$PEM" ]] || falla "El par de claves $CLAVE existe en AWS pero falta $PEM. Ejecute 'bash deploy/aws_borrar.sh' y vuelva a empezar."
    echo "Ya existe; clave en $PEM"
else
    a ec2 create-key-pair --key-name "$CLAVE" --key-type ed25519 \
        --tag-specifications "ResourceType=key-pair,Tags=[{Key=Proyecto,Value=$NOMBRE}]" \
        --query KeyMaterial > "$PEM"
    chmod 400 "$PEM"
    echo "Creado; clave guardada en $PEM"
fi

# ------------------------------------------------------------------ instancia
paso "Configurando la instancia $NOMBRE"
read -r INSTANCIA ESTADO < <(a ec2 describe-instances \
    --filters Name=tag:Name,Values="$NOMBRE" Name=instance-state-name,Values=pending,running,stopping,stopped \
    --query 'Reservations[0].Instances[0].[InstanceId,State.Name]')
NUEVA=0
if [[ "$INSTANCIA" == "None" || -z "$INSTANCIA" ]]; then
    AMI="$(a ssm get-parameter --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id \
           --query Parameter.Value 2>/dev/null || true)"
    if [[ ! "$AMI" =~ ^ami- ]]; then
        AMI="$(a ec2 describe-images --owners 099720109477 \
               --filters 'Name=name,Values=ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*' Name=state,Values=available \
               --query 'sort_by(Images,&CreationDate)[-1].ImageId')"
    fi
    [[ "$AMI" =~ ^ami- ]] || falla "No se encontró la imagen de Ubuntu 24.04 en $REGION."
    echo "Imagen Ubuntu 24.04: $AMI"
    INSTANCIA="$(a ec2 run-instances --image-id "$AMI" --instance-type "$TIPO" --key-name "$CLAVE" \
        --network-interfaces "DeviceIndex=0,SubnetId=$SUBRED,Groups=$SG,AssociatePublicIpAddress=true" \
        --metadata-options "HttpTokens=required,HttpEndpoint=enabled" \
        --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$NOMBRE},{Key=Proyecto,Value=$NOMBRE}]" \
                             "ResourceType=volume,Tags=[{Key=Name,Value=$NOMBRE},{Key=Proyecto,Value=$NOMBRE}]" \
        --query 'Instances[0].InstanceId')"
    NUEVA=1
    echo "Lanzada $INSTANCIA ($TIPO)"
elif [[ "$ESTADO" == "stopped" || "$ESTADO" == "stopping" ]]; then
    a ec2 wait instance-stopped --instance-ids "$INSTANCIA"
    a ec2 start-instances --instance-ids "$INSTANCIA" >/dev/null
    echo "Encendiendo $INSTANCIA (estaba detenida)"
else
    echo "Ya existe $INSTANCIA ($ESTADO)"
fi

echo "Esperando a que esté en ejecución..."
a ec2 wait instance-running --instance-ids "$INSTANCIA"
IP="$(a ec2 describe-instances --instance-ids "$INSTANCIA" --query 'Reservations[0].Instances[0].PublicIpAddress')"
[[ "$IP" =~ ^[0-9.]+$ ]] || falla "La instancia no tiene IP pública."
echo "IP pública: $IP"

# ------------------------------------------------------------------------ ssh
SSH=(ssh -i "$PEM" -o UserKnownHostsFile="$KNOWN_HOSTS" -o StrictHostKeyChecking=accept-new
     -o ConnectTimeout=5 -o BatchMode=yes "ubuntu@$IP")
(( NUEVA )) && ssh-keygen -f "$KNOWN_HOSTS" -R "$IP" >/dev/null 2>&1 || true

paso "Esperando a que la instancia acepte SSH (puede tardar 1 o 2 minutos)"
for i in $(seq 1 40); do
    if "${SSH[@]}" true 2>/dev/null; then echo "Conectado."; break; fi
    (( i == 40 )) && falla "No se pudo conectar por SSH a $IP. Revise la regla del puerto 22 en $GRUPO."
    sleep 5
done

# --------------------------------------------------------------- instalación
paso "Copiando el código del servidor"
tar czf - -C "$RAIZ" --exclude=__pycache__ server | "${SSH[@]}" \
    'sudo rm -rf /opt/lab3-iot && sudo mkdir -p /opt/lab3-iot && sudo tar xzf - -C /opt/lab3-iot && sudo chown -R ubuntu:ubuntu /opt/lab3-iot'
echo "Código en /opt/lab3-iot/server"

paso "Instalando el servicio iot-server"
"${SSH[@]}" 'sudo bash -s' <<'REMOTO'
set -euo pipefail
command -v python3 >/dev/null || { apt-get update -q && apt-get install -y -q python3; }

# Arranque: averigua la IP pública en cada inicio (cambia si la instancia se
# detiene y se vuelve a encender) y se la pasa al servidor con --ip-publica.
cat > /usr/local/bin/iot-server-start <<'EOF'
#!/usr/bin/env bash
TOKEN="$(curl -s -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 300' http://169.254.169.254/latest/api/token)"
IP="$(curl -s -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4)"
cd /opt/lab3-iot/server
if [[ "$IP" =~ ^[0-9.]+$ ]]; then
    exec python3 -u server.py --ip-publica "$IP"
else
    exec python3 -u server.py
fi
EOF
chmod 755 /usr/local/bin/iot-server-start

cat > /etc/systemd/system/iot-server.service <<'EOF'
[Unit]
Description=Servidor IoT Lab 3 (UDP 5005, TCP 5006, HTTP 8080)
After=network-online.target
Wants=network-online.target

[Service]
User=ubuntu
ExecStart=/usr/local/bin/iot-server-start
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable iot-server >/dev/null 2>&1
systemctl restart iot-server
sleep 2
systemctl is-active --quiet iot-server || { journalctl -u iot-server -n 30 --no-pager; exit 1; }
REMOTO
echo "Servicio en ejecución."

# -------------------------------------------------------------- verificación
paso "Verificando el panel desde internet"
for i in $(seq 1 10); do
    if curl -s --max-time 5 "http://$IP:8080/api/estado" | grep -q '"servidor"'; then
        echo "El panel responde en http://$IP:8080/"
        break
    fi
    (( i == 10 )) && falla "El servicio corre pero el panel no responde desde afuera. Revise la regla 8080/TCP en $GRUPO."
    sleep 3
done

cat <<EOF

========================================================================
  Servidor IoT desplegado en AWS
========================================================================
  Panel web (cualquier navegador):  http://$IP:8080/

  Sensores (desde cualquier PC, en la carpeta sensor_client):
    python3 sensor.py --demo --tipo temperatura --host $IP
    python3 sensor.py --demo --tipo humedad --host $IP

  Entrar a la instancia (desde CloudShell):
    ssh -i $PEM -o UserKnownHostsFile=$KNOWN_HOSTS ubuntu@$IP

  Ver el log del servidor en vivo:
    ssh -i $PEM -o UserKnownHostsFile=$KNOWN_HOSTS ubuntu@$IP sudo journalctl -u iot-server -f

  Al terminar la prueba, borrar todo:
    bash deploy/aws_borrar.sh
========================================================================
EOF
