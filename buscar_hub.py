
import asyncio
from bleak import BleakScanner

async def main():
    print("Buscando dispositivos Bluetooth BLE...\n")

    devices = await BleakScanner.discover(
        timeout=15,
        return_adv=True
    )

    encontrados = 0

    for device, advertisement in devices.values():
        nombre = advertisement.local_name or device.name or "Sin nombre"
        servicios = advertisement.service_uuids or []

        es_spike = (
            "spike" in nombre.lower()
            or "lego" in nombre.lower()
            or any("fd02" in uuid.lower() for uuid in servicios)
        )

        if es_spike:
            encontrados += 1
            print("----------------------------------")
            print("POSIBLE HUB LEGO SPIKE")
            print("Nombre:", nombre)
            print("MAC:", device.address)
            print("RSSI:", advertisement.rssi)
            print("Servicios:", servicios)

    if encontrados == 0:
        print("No se encontraron dispositivos SPIKE.")
        print("Revisa que el Hub esté encendido y con Bluetooth activo.")

asyncio.run(main())
