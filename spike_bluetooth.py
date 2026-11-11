
import asyncio
import threading
from spikeprime import connect

MAC_HUB = "74:A5:8C:07:93:96"


class SpikeBluetooth:

    def __init__(self):
        self.loop = None
        self.hub = None
        self.conectado = False
        self.iniciar_hilo()

    def iniciar_hilo(self):
        self.hilo = threading.Thread(
            target=self._iniciar_asyncio,
            daemon=True
        )
        self.hilo.start()

    def _iniciar_asyncio(self):
        asyncio.run(self._conectar())

    async def _conectar(self):
        self.loop = asyncio.get_running_loop()

        try:
            async with await connect(address=MAC_HUB) as hub:
                self.hub = hub
                self.conectado = True

                print("Bluetooth conectado:", await hub.get_name())
                print("Firmware:", hub.info.firmware_version)

                while self.conectado:
                    await asyncio.sleep(0.1)

        except Exception as error:
            print("Error Bluetooth:", error)

        finally:
            self.hub = None
            self.conectado = False

    def ejecutar_programa(self, codigo):
        if not self.conectado or self.hub is None:
            print("Hub Bluetooth desconectado")
            return None

        return asyncio.run_coroutine_threadsafe(
            self.hub.run(codigo, slot=19),
            self.loop
        )
