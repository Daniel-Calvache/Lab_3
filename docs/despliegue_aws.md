# Despliegue del servidor en AWS (EC2 + CloudShell)

Esta guía pone el servidor en una instancia EC2 con IP pública, en la región **us-east-2 (Ohio)**. Así cualquier persona puede abrir el panel desde internet y los sensores pueden conectarse desde cualquier red.

```
Sensor (casa, universidad, celular...)  ── UDP 5005 / TCP 5006 ──▶  EC2 "lab3-iot" (IP pública)
Navegador (cualquier lugar)             ── HTTP 8080 ───────────▶  servicio iot-server
```

Todo se hace desde **AWS CloudShell**, una terminal que se abre dentro de la consola web de AWS. Ya tiene la sesión de su cuenta iniciada, así que no hay que instalar nada ni crear claves de acceso.

> **Costo:** la instancia `t3.micro`, su disco y su IP pública gastan créditos del plan Free de AWS mientras están encendidos. Es poco frente al crédito del plan, pero **borren todo al terminar** (paso 7).

> **Seguridad:** el servidor no tiene autenticación. Cualquiera que conozca la IP puede ver el panel y enviar mediciones falsas. Para una prueba está bien; no lo dejen encendido por semanas.

---

## 1. Descargar el proyecto

El repositorio es privado, así que la instancia no puede descargarlo sola. El script copia el código desde CloudShell.

1. En GitHub, entrar a `Daniel-Calvache/Lab_3` con su sesión iniciada.
2. Botón verde **Code** → **Download ZIP**. Se descarga `Lab_3-main.zip`.

## 2. Abrir CloudShell en la región correcta

1. Entrar a la consola de AWS con la cuenta del proyecto.
2. Arriba a la derecha, en el selector de región, elegir **US East (Ohio) us-east-2**.
3. Abrir CloudShell: el ícono **`>_`** de la barra superior, o buscar "CloudShell" en el buscador de la consola. La primera vez tarda uno o dos minutos en prepararse.

## 3. Subir el ZIP y ejecutar el despliegue

1. En CloudShell: **Actions** (*Acciones*) → **Upload file** (*Cargar archivo*) → elegir `Lab_3-main.zip`.
2. Pegar estos comandos:
   ```bash
   unzip -q Lab_3-main.zip
   cd Lab_3-main
   bash deploy/aws_crear.sh
   ```
3. Esperar de 3 a 5 minutos. El script muestra cada paso:
   - crea el security group `lab3-iot-sg` con **5005/UDP**, **5006/TCP** y **8080/TCP** abiertos, y SSH abierto solo para CloudShell;
   - crea el par de claves `lab3-iot-key` y guarda la clave en CloudShell (`~/.ssh/lab3-iot-key.pem`);
   - lanza la instancia `lab3-iot` con Ubuntu 24.04;
   - copia el código, lo instala como servicio (arranca solo al encender la instancia) y verifica que el panel responda.
4. Al final imprime algo así (con su IP real):
   ```
     Panel web (cualquier navegador):  http://3.15.20.25:8080/

     Sensores (desde cualquier PC, en la carpeta sensor_client):
       python3 sensor.py --demo --tipo temperatura --host 3.15.20.25
       python3 sensor.py --demo --tipo humedad --host 3.15.20.25
   ```

Si el script falla, se detiene con un mensaje `ERROR:` que indica qué pasó. Lo pueden ejecutar otra vez sin problema: reutiliza lo que ya se creó.

## 4. Conectar sensores y abrir el panel

Desde **cualquier PC con internet** (no hace falta estar en la misma red), en su copia del proyecto:
```bash
cd sensor_client
python3 sensor.py --demo --tipo temperatura --host IP_PUBLICA
python3 sensor.py --demo --tipo humedad --host IP_PUBLICA
```
El panel queda en `http://IP_PUBLICA:8080/`, también desde el celular con datos móviles.

En el panel, el **Origen UDP** y la **Conexión TCP** ahora muestran la **IP pública del router** de cada sensor, no su IP local `192.168.x.x`. Esto pasa por el NAT del router: todos los equipos de una casa salen a internet con la misma IP pública, y el router los distingue por el puerto de origen. Es un buen ejemplo para el informe.

> Los security groups de AWS son el firewall de la capa de transporte: dejan pasar o bloquean el tráfico por protocolo (UDP o TCP) y número de puerto, igual que en la teoría de capa 4.

## 5. Ver el log y capturar tráfico

Desde CloudShell (el comando exacto con su IP aparece al final del despliegue):
```bash
ssh -i ~/.ssh/lab3-iot-key.pem -o UserKnownHostsFile=~/.ssh/lab3-iot-known_hosts ubuntu@IP_PUBLICA
```
Dentro de la instancia:

| Para | Comando |
|---|---|
| Ver el log en vivo (Ctrl+C para salir) | `sudo journalctl -u iot-server -f` |
| Ver si está corriendo | `systemctl status iot-server` |
| Ver los puertos abiertos | `ss -tulnp \| grep -E "5005\|5006\|8080"` |
| Capturar tráfico para Wireshark | `sudo tcpdump -i any -n -w captura.pcap "udp port 5005 or tcp port 5006"` (Ctrl+C para terminar) |

Para abrir la captura en Wireshark:
1. Salir de la instancia (`exit`) y, en CloudShell, traer el archivo:
   ```bash
   scp -i ~/.ssh/lab3-iot-key.pem -o UserKnownHostsFile=~/.ssh/lab3-iot-known_hosts ubuntu@IP_PUBLICA:captura.pcap .
   ```
2. **Actions** → **Download file** → escribir `captura.pcap`. Se descarga a su PC y se abre con Wireshark.

## 6. Actualizar el código

Si cambian algo del servidor: descargar de nuevo el ZIP de GitHub, subirlo a CloudShell y ejecutar:
```bash
cd ~ && rm -rf Lab_3-main && unzip -q Lab_3-main.zip && cd Lab_3-main
bash deploy/aws_crear.sh
```
Como la instancia ya existe, solo copia el código nuevo y reinicia el servidor. Se pierden las mediciones guardadas en memoria.

## 7. Al terminar la prueba

**Borrar todo** (recomendado):
```bash
cd ~/Lab_3-main
bash deploy/aws_borrar.sh
```
Pide escribir `BORRAR` para confirmar. Elimina la instancia con su disco, el security group y el par de claves. No toca nada más de la cuenta.

**Solo apagar** (para volver a usarla otro día): consola de EC2 → **Instancias** → `lab3-iot` → **Estado de la instancia** → **Detener**. Mientras está detenida no se cobra el cómputo ni la IP pública, pero sí un poco el disco. Para encenderla otra vez basta con ejecutar `bash deploy/aws_crear.sh`. **La IP pública cambia** al encenderla; el script imprime la nueva y el servidor la detecta solo.

## Problemas comunes

| Síntoma | Causa probable | Solución |
|---|---|---|
| `ERROR: ... AccessDenied` o `UnauthorizedOperation` | La cuenta del proyecto ("nueva experiencia de AWS") no permite esa acción o esa región | Confirmar que la región es us-east-2. Si sigue, enviar el mensaje completo para revisarlo |
| `La cuenta no tiene VPC por defecto` | El proyecto no tiene la red por defecto | En la consola de VPC: **Acciones** → **Crear VPC predeterminada**, y repetir |
| `No se pudo conectar por SSH` | CloudShell cambió de IP (pasa al abrir una sesión nueva) | Ejecutar `bash deploy/aws_crear.sh` otra vez: agrega la IP nueva a la regla de SSH |
| `InsufficientInstanceCapacity` o el tipo no está disponible | No hay `t3.micro` en esa zona en ese momento | `TIPO=t3.small bash deploy/aws_crear.sh` o probar más tarde |
| El panel abre pero no llegan mediciones | Los sensores apuntan a otra IP, o la red bloquea UDP de salida | Revisar `--host`; probar desde otra red o con los datos del celular |
| Llegan mediciones pero las alarmas fallan | La red bloquea TCP 5006 de salida | Probar desde otra red o con los datos del celular |
| `unzip: cannot find ... Lab_3-main.zip` | El archivo se subió con otro nombre | Ver el nombre con `ls` y usar ese |
