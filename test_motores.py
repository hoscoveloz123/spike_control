import asyncio
import json
import subprocess
from bleak import BleakScanner, BleakClient

TX_UUID = "0000fd02-0001-1000-8000-00805f9b34fb"
MAC = "74:A5:8C:07:93:96"

async def main():
    # 1. Limpieza de caché de BlueZ en Linux
    subprocess.run(["bluetoothctl", "remove", MAC], capture_output=True)
    
    print("Buscando SPIKE MARK1...")
    device = await BleakScanner.find_device_by_name("SPIKE MARK1", timeout=8.0)
    
    if not device:
        print("No se encontró el Hub.")
        return

    async with BleakClient(device) as client:
        print(f"Conectado a {device.name}")

        # Comandos MicroPython directos y desacoplados para inicializar los motores
        # Fuerza al puerto A y E a calibrar sus posiciones y girar 360 grados
        script_prueba = """
import hub
import utime

# Mostrar carita feliz para confirmar recepción
hub.display.show(hub.Image.HAPPY)

# Acceso directo al driver de bajo nivel del Hub
port_a = getattr(hub.port, 'A', None)
port_e = getattr(hub.port, 'E', None)

if port_a and port_a.motor:
    port_a.motor.run_for_degrees(360, 70)

utime.sleep(1)

if port_e and port_e.motor:
    port_e.motor.run_for_degrees(360, 100)
"""
        
        payload = {
            "m": "eval",
            "p": {"expr": f"exec(\"{script_prueba.replace('\"', '\\\"').replace('\n', '\\n')}\")"}
        }
        
        print("Enviando orden directa de giro a los motores A y E...")
        await client.write_gatt_char(TX_UUID, json.dumps(payload).encode('utf-8') + b"\r\n")
        await asyncio.sleep(3.0)
        print("Prueba finalizada.")

if __name__ == "__main__":
    asyncio.run(main())