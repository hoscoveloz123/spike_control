
import asyncio
from bleak import BleakScanner, BleakClient

MAC = "74:A5:8C:07:93:96"

async def main():
    print("Buscando Hub...")

    device = await BleakScanner.find_device_by_address(
        MAC,
        timeout=15
    )

    if device is None:
        print("No se encontró el Hub.")
        return

    print("Hub encontrado:", device.name)

    async with BleakClient(device, timeout=15) as client:
        print("Conectado:", client.is_connected)

        services = client.services

        for service in services:
            print("\nServicio:", service.uuid)

            for characteristic in service.characteristics:
                print(" Característica:", characteristic.uuid)
                print(" Propiedades:", characteristic.properties)

        print("\nPrueba de conexión finalizada.")

asyncio.run(main())
