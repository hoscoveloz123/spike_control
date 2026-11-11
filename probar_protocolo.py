
import asyncio
from bleak import BleakScanner, BleakClient

MAC = "74:A5:8C:07:93:96"

# Perspectiva del Hub
RX = "0000fd02-0001-1000-8000-00805f9b34fb"
TX = "0000fd02-0002-1000-8000-00805f9b34fb"


def recibir_datos(sender, data):
    print("\n[HUB] Datos recibidos")
    print("UUID:", sender)
    print("HEX:", data.hex(" "))
    print("Bytes:", list(data))


async def main():
    print("Buscando SPIKE MARK1...")

    device = await BleakScanner.find_device_by_address(
        MAC,
        timeout=15
    )

    if device is None:
        print("No se encontró el Hub.")
        return

    async with BleakClient(device, timeout=15) as client:
        print("\nConectado:", client.is_connected)

        print("\nActivando notificaciones TX...")

        await client.start_notify(
            TX,
            recibir_datos
        )

        print("¡Notificaciones activadas correctamente!")

        print("\nEsperando datos del Hub durante 10 segundos...")

        await asyncio.sleep(10)

        await client.stop_notify(TX)

        print("\nPrueba finalizada.")


asyncio.run(main())
