
import asyncio
from spikeprime import connect

MAC = "74:A5:8C:07:93:96"

PROGRAM = """
import motor
import runloop
from hub import port

async def main():
    print("Prueba de motor B iniciada")

    await motor.run_for_degrees(
        port.B,
        90,
        180
    )

    motor.stop(port.B)

    print("Prueba finalizada")

runloop.run(main())
"""

async def main():
    print("Conectando al SPIKE MARK1...")

    async with await connect(address=MAC) as hub:
        print("Conectado correctamente")
        print("Hub:", await hub.get_name())
        print("Firmware:", hub.info.firmware_version)

        print("Enviando programa de prueba...")

        await hub.run(PROGRAM, slot=19)

        print("Programa enviado y ejecutado.")

asyncio.run(main())
