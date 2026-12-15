# Despliegue del servidor en Azure (Azure for Students)

Esta guía pone el servidor en una máquina virtual de Azure con IP pública. Así cualquier persona puede abrir el panel desde internet y los sensores pueden conectarse desde cualquier red.

```
Sensor (casa, universidad, celular...)  ── UDP 5005 / TCP 5006 ──▶  VM en Azure (IP pública)
Navegador (cualquier lugar)             ── HTTP 8080 ───────────▶  python3 server.py
```

> **Costo:** Azure for Students da USD 100 de crédito para 12 meses sin tarjeta de crédito. La VM más pequeña gasta una fracción de eso. Si el crédito se acaba, los recursos se detienen en lugar de cobrar. Aun así, **apaguen o borren la VM al terminar la prueba** (paso 8).

> **Seguridad:** el servidor no tiene autenticación. Cualquiera que conozca la IP puede ver el panel y enviar mediciones falsas. Para una prueba de pocas horas está bien, pero no la dejen encendida por semanas.

---

## 1. Activar Azure for Students

1. Entrar a <https://azure.microsoft.com/free/students>.
2. Hacer clic en **Comenzar gratis** (*Start free*) e iniciar sesión con el correo **@unal.edu.co**.
3. Verificar la cuenta con el código que llega al correo o al celular.
4. Al terminar se llega al portal: <https://portal.azure.com>.

## 2. Crear la máquina virtual

En el portal: **Máquinas virtuales** → **Crear** → **Máquina virtual de Azure**.

### Pestaña "Datos básicos" (*Basics*)
| Campo | Valor |
|---|---|
| Suscripción | Azure for Students |
| Grupo de recursos | **Crear nuevo** → `lab3-iot` |
| Nombre de la máquina virtual | `servidor-iot` |
| Región | `East US`, `West US 2` o `Brazil South` (ver nota) |
| Opciones de disponibilidad | No se requiere redundancia de infraestructura |
| Imagen | **Ubuntu Server 24.04 LTS - x64 Gen2** |
| Tamaño | **Standard_B1s** (1 vCPU, 1 GB). Si no aparece, `Standard_B1ls` o `Standard_B2ats_v2` |
| Tipo de autenticación | **Clave pública SSH** |
| Nombre de usuario | `azureuser` |
| Origen de la clave pública SSH | Generar un par de claves nuevo |
| Nombre del par de claves | `servidor-iot_key` |
| Puertos de entrada públicos | Permitir los puertos seleccionados → **SSH (22)** |

> **Nota sobre la región:** las cuentas de estudiante solo permiten algunas regiones. Si al crear sale un error como `RequestDisallowedByAzure` o "el tamaño no está disponible", repitan con otra región de la lista.

### Pestaña "Discos"
- Tipo de disco del SO: **SSD estándar** (más barato que el Premium).

### Pestaña "Redes"
- Dejar los valores por defecto. Debe crear una **IP pública** nueva.
- Grupo de seguridad de red de NIC: **Básico**.
- Marcar **Eliminar la IP pública y la NIC cuando se elimine la VM**.

### Crear
1. **Revisar y crear** → **Crear**.
2. Azure muestra **Descargar clave privada y crear recurso**. Descarguen el archivo `servidor-iot_key.pem` y **guárdenlo**: no se puede volver a descargar.
3. Esperar uno o dos minutos hasta que diga **"Se completó la implementación"** → **Ir al recurso**.
4. En la página de la VM, copiar la **Dirección IP pública** (por ejemplo `20.51.10.25`). En el resto de la guía aparece como `IP_PUBLICA`.

## 3. Abrir los puertos de la aplicación

Por defecto Azure solo deja entrar SSH. Hay que permitir los tres puertos del servidor.

En la página de la VM: **Redes** (*Networking*) → **Configuración de red** → **Crear regla de puerto** → **Regla de puerto de entrada**. Crear estas tres reglas:

| Nombre | Puertos de destino | Protocolo | Acción | Prioridad |
|---|---|---|---|---|
| `IoT-UDP-mediciones` | `5005` | **UDP** | Permitir | 310 |
| `IoT-TCP-alarmas` | `5006` | **TCP** | Permitir | 320 |
| `IoT-HTTP-panel` | `8080` | **TCP** | Permitir | 330 |

En todas: **Origen** = `Any`, **Destino** = `Any`. Fíjense bien en que la de 5005 sea **UDP**: si queda en TCP, las alarmas llegan pero las mediciones no.

> Estas reglas son el firewall de la capa de transporte de Azure (Network Security Group). Filtran por protocolo y número de puerto, igual que se explica en la teoría de capa 4. Ubuntu en Azure no trae otro firewall activo, así que no hay que configurar nada más dentro de la VM.

## 4. Conectarse a la VM por SSH

Desde la terminal de su PC (Linux o macOS):
```bash
cd ~/Descargas                       # carpeta donde quedó el .pem
chmod 400 servidor-iot_key.pem       # SSH exige que la clave no la lean otros usuarios
ssh -i servidor-iot_key.pem azureuser@IP_PUBLICA
```
En Windows funciona igual desde PowerShell (`ssh -i .\servidor-iot_key.pem azureuser@IP_PUBLICA`), sin el `chmod`.

La primera vez pregunta `Are you sure you want to continue connecting?`: escribir `yes`. El prompt cambia a `azureuser@servidor-iot:~$`. A partir de aquí, los comandos se ejecutan **dentro de la VM**.

## 5. Instalar y arrancar el servidor

```bash
git clone https://github.com/Daniel-Calvache/Lab_3.git
cd Lab_3
bash deploy/instalar_azure.sh
```
El script detecta la IP pública, crea el servicio `iot-server` y lo arranca. Debe terminar así:
```
Servidor en ejecución.
  Panel web:  http://IP_PUBLICA:8080/
  Sensor:     python3 sensor.py --demo --tipo temperatura --host IP_PUBLICA
```
Con el servicio, el servidor **sigue corriendo al cerrar la sesión SSH** y arranca solo si la VM se reinicia.

Si el script no detecta la IP, pásenla a mano: `bash deploy/instalar_azure.sh IP_PUBLICA`.

> **Prueba rápida sin servicio:** también se puede ejecutar directamente con `cd server && python3 server.py --ip-publica IP_PUBLICA`, pero se detiene al cerrar SSH o presionar Ctrl+C.

## 6. Conectar sensores y abrir el panel

Desde **cualquier PC con internet** (no hace falta estar en la misma red):
```bash
cd Lab_3/sensor_client
python3 sensor.py --demo --tipo temperatura --host IP_PUBLICA
python3 sensor.py --demo --tipo humedad --host IP_PUBLICA
```
Panel: `http://IP_PUBLICA:8080/` desde cualquier navegador, incluido el celular con datos móviles.

En el panel, el **Origen UDP** y la **Conexión TCP** ahora muestran la **IP pública del router** de cada sensor, no su IP local `192.168.x.x`. Esto pasa por el NAT del router: todos los equipos de una casa salen a internet con la misma IP pública, y el router los distingue por el puerto de origen. Es un buen ejemplo para el informe.

## 7. Comandos útiles dentro de la VM

| Para | Comando |
|---|---|
| Ver el log en vivo (Ctrl+C para salir) | `sudo journalctl -u iot-server -f` |
| Ver si está corriendo | `systemctl status iot-server` |
| Actualizar el código | `cd ~/Lab_3 && git pull && sudo systemctl restart iot-server` |
| Detener el servidor | `sudo systemctl stop iot-server` |
| Ver los puertos abiertos | `ss -tulnp \| grep -E "5005\|5006\|8080"` |
| Capturar tráfico sin interfaz gráfica | `sudo tcpdump -i eth0 -n "udp port 5005 or tcp port 5006"` |

Para Wireshark: `sudo tcpdump -i eth0 -w captura.pcap "udp port 5005 or tcp port 5006"`, y luego descargar el archivo a su PC con `scp -i servidor-iot_key.pem azureuser@IP_PUBLICA:captura.pcap .` y abrirlo en Wireshark.

## 8. Al terminar la prueba

- **Apagar** (se puede volver a encender): en la VM → **Detener**. Mientras está detenida *(desasignada)* no se cobra el cómputo, pero sí un poco el disco. Al encenderla de nuevo **la IP pública puede cambiar**; en ese caso, volver a ejecutar `bash deploy/instalar_azure.sh` para actualizarla.
- **Borrar todo** (recomendado al final del semestre): **Grupos de recursos** → `lab3-iot` → **Eliminar grupo de recursos**. Esto borra la VM, el disco, la IP y las reglas de red.
- El consumo de crédito se revisa en <https://www.microsoftazuresponsor.com/balance> o en el portal → **Cost Management**.

## Problemas comunes

| Síntoma | Causa probable | Solución |
|---|---|---|
| `ssh: connect ... timed out` | La VM no tiene la regla de SSH o está apagada | Revisar que esté en ejecución y que exista la regla del puerto 22 |
| `Permissions ... are too open` al usar SSH | La clave `.pem` tiene permisos amplios | `chmod 400 servidor-iot_key.pem` |
| El panel no abre en `http://IP:8080` | Falta la regla del 8080 o el servicio no corre | Revisar las reglas del paso 3 y `systemctl status iot-server` |
| Llegan alarmas pero no mediciones | La regla del 5005 quedó como TCP | Editar la regla y poner protocolo **UDP** |
| Llegan mediciones pero las alarmas fallan | Falta la regla del 5006/TCP | Crearla (paso 3) |
| Los comandos del panel muestran `10.0.0.x` | El servidor se ejecutó sin `--ip-publica` | Usar `bash deploy/instalar_azure.sh` o agregar `--ip-publica IP_PUBLICA` |
| La red de la universidad no deja enviar | Algunas redes bloquean puertos no estándar de salida | Probar desde otra red o con los datos del celular |
