# Monitor OLED + BH1750 para Raspberry Pi

Monitor en tiempo real para Raspberry Pi con pantalla OLED SSD1306 (128x64, I2C) y sensor de luz BH1750.

Muestra:
- Usuario y hostname
- IP local
- Temperatura CPU
- Lux actual y grafica de tendencia
- Alerta de baja iluminacion

## Hardware

- Raspberry Pi (probado en Raspberry Pi 5)
- OLED SSD1306 I2C (direccion habitual: 0x3C)
- BH1750 I2C (direccion habitual: 0x23)

Conexion tipica en GPIO:
- VCC -> 3.3V
- GND -> GND
- SDA -> GPIO2 (pin 3)
- SCL -> GPIO3 (pin 5)

## 1) Habilitar I2C

```bash
sudo raspi-config nonint do_i2c 0
```

Opcional para verificar dispositivos:

```bash
i2cdetect -y 1
```

Debes ver normalmente `23` y `3c`.

## 2) Entorno virtual e instalacion

```bash
cd ~
python3 -m venv screen_sensor --system-site-packages
source screen_sensor/bin/activate
pip install --upgrade pip
pip install luma.oled smbus2 pillow
```

## 3) Ejecucion manual

```bash
cd ~
source screen_sensor/bin/activate
python3 rpi_lux_monitor_bh1750_oled.py
```

## 4) Servicio systemd (arranque automatico)

Crear archivo:

```bash
sudo nano /etc/systemd/system/rpi_lux_monitor_bh1750_oled.service
```

Contenido:

```ini
[Unit]
Description=Rpi Lux Monitor BH1750 OLED service
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=rvx
WorkingDirectory=/home/rvx
ExecStart=/home/rvx/screen_sensor/bin/python /home/rvx/rpi_lux_monitor_bh1750_oled.py
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

Activar:

```bash
sudo systemctl daemon-reload
sudo systemctl enable rpi_lux_monitor_bh1750_oled.service
sudo systemctl restart rpi_lux_monitor_bh1750_oled.service
```

## 5) Operacion y diagnostico

```bash
sudo systemctl status rpi_lux_monitor_bh1750_oled.service
sudo journalctl -u rpi_lux_monitor_bh1750_oled.service -f
```

## 6) Debugging

Si algo no funciona, revisa estas tres cosas en este orden.

### Estado del servicio

```bash
systemctl is-active rpi_lux_monitor_bh1750_oled.service
systemctl is-enabled rpi_lux_monitor_bh1750_oled.service
```

Resultado esperado:
- `active`: el monitor esta corriendo ahora mismo.
- `enabled`: el monitor arrancara automaticamente al encender la Raspberry Pi.

Si no ves esos valores, reinicia el servicio:

```bash
sudo systemctl restart rpi_lux_monitor_bh1750_oled.service
```

### Logs del servicio

```bash
sudo journalctl -u rpi_lux_monitor_bh1750_oled.service -n 50 --no-pager
```

Que debes ver:
- `Started rpi_lux_monitor_bh1750_oled.service`
- `OLED monitor iniciado.`

Si aparecen errores como `Error inicializando hardware`, el problema suele estar en I2C, cableado, direccion de dispositivo o permisos.

### Dispositivos I2C detectados

```bash
i2cdetect -y 1
```

Resultado esperado:
- `23` para el sensor BH1750
- `3c` para la pantalla OLED SSD1306

Interpretacion rapida:
- Si faltan `23` o `3c`, revisa cableado, alimentacion y que I2C este habilitado.
- Si ambos aparecen, el bus I2C esta bien y el problema probablemente esta en la configuracion del servicio o en el script.

## Mejoras aplicadas en el codigo

- Eliminado `shell=True` en llamadas a comandos.
- Lectura de temperatura optimizada desde `/sys/class/thermal/thermal_zone0/temp`.
- Cache de telemetria de sistema (IP/temperatura) para reducir carga de CPU.
- Manejo robusto de errores de sensor (muestra `SENSOR ERROR` en OLED).
- Cierre limpio con `SIGINT` y `SIGTERM`.

## Ajustes rapidos en rpi_lux_monitor_bh1750_oled.py

Parametros utiles:
- `REFRESH_SECONDS`: refresco de pantalla.
- `SYSINFO_REFRESH_SECONDS`: frecuencia de actualizacion de IP/temperatura.
- `LOW_LUX_THRESHOLD`: umbral de alerta de baja luz.
- `NIGHT_LUX_THRESHOLD`: umbral de contraste nocturno.
- `MIN_CONTRAST` / `MAX_CONTRAST`: contraste OLED.
