import asyncio
import json
import subprocess
import sys
from bleak import BleakScanner, BleakClient
import readchar

# Intentar importar rich para la interfaz gráfica moderna en consola
try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.layout import Layout
    from rich.text import Text
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

class SpikeHubController:
    TX_CHAR_UUID = "0000fd02-0001-1000-8000-00805f9b34fb"
    RX_CHAR_UUID = "0000fd02-0002-1000-8000-00805f9b34fb"

    def __init__(self, name_prefix="SPIKE MARK1", mac_address="74:A5:8C:07:93:96"):
        self.name_prefix = name_prefix
        self.mac_address = mac_address
        self.client = None
        self.device = None
        self.running = True
        self.current_status = "Iniciando..."
        self.angle_elevation = 0

    def clear_bluez_cache(self):
        try:
            subprocess.run(["bluetoothctl", "remove", self.mac_address], capture_output=True, text=True)
        except Exception:
            pass

    async def connect_bluetooth(self, retries=3, timeout=8.0):
        self.clear_bluez_cache()

        for attempt in range(1, retries + 1):
            self.current_status = f"Escaneando BLE (Intento {attempt}/{retries})..."
            self.device = await BleakScanner.find_device_by_name(self.name_prefix, timeout=timeout)
            if self.device:
                break

        if not self.device:
            raise RuntimeError(f"No se encontró el Hub '{self.name_prefix}'. Verifica el parpadeo del LED azul.")

        self.current_status = f"Conectando a {self.device.name}..."
        self.client = BleakClient(self.device)
        await self.client.connect()

        try:
            await self.client.start_notify(self.RX_CHAR_UUID, self._on_data_received)
        except Exception:
            pass

        self.current_status = "Conectado y listo."

    def _on_data_received(self, sender, data):
        pass

    async def send_raw_payload(self, payload_dict):
        if not self.client or not self.client.is_connected:
            return
        raw_msg = json.dumps(payload_dict) + "\r\n"
        await self.client.write_gatt_char(self.TX_CHAR_UUID, raw_msg.encode('utf-8'))

    async def execute_code(self, python_code: str):
        """Ejecuta bloques MicroPython con compatibilidad oficial para SPIKE Prime."""
        escaped_code = python_code.replace('"', '\\"').replace('\n', '\\n')
        payload = {
            "m": "eval",
            "p": {"expr": f"exec(\"{escaped_code}\")"}
        }
        await self.send_raw_payload(payload)

    # --- Acciones de los Motores e Interfaz Matriz LED ---

    async def move_elevation(self, degrees: int, speed: int = 50):
        """Mueve Motor A (Elevación/Pitch) usando la API oficial 'spike.Motor'."""
        self.angle_elevation += degrees
        arrow_icon = "ARROW_N" if degrees > 0 else "ARROW_S"
        self.current_status = f"Moviendo Elevación A ({degrees}°) -> Ángulo total: {self.angle_elevation}°"
        
        script = f"""
import spike, hub
hub.display.show(hub.Image.{arrow_icon})
try:
    m_a = spike.Motor('A')
    m_a.run_for_degrees({degrees}, {speed})
except Exception:
    pass
"""
        await self.execute_code(script)

    async def fire_launcher(self, speed: int = 100, degrees: int = 360):
        """Activa Motor E de disparo a máxima velocidad."""
        self.current_status = "¡DISPARANDO LANZADOR! (Motor E)"
        script = f"""
import spike, hub
hub.display.show(hub.Image.TARGET)
try:
    m_e = spike.Motor('E')
    m_e.run_for_degrees({degrees}, {speed})
except Exception:
    pass
"""
        await self.execute_code(script)

    async def stop_all_motors(self):
        """Frena los motores A y E inmediatamente."""
        self.current_status = "Frenando todos los motores..."
        script = """
import spike, hub
hub.display.show(hub.Image.NO)
for p in ['A', 'B', 'C', 'D', 'E', 'F']:
    try:
        m = spike.Motor(p)
        m.stop()
    except Exception:
        pass
"""
        await self.execute_code(script)

    async def disconnect(self):
        if self.client and self.client.is_connected:
            try:
                await self.execute_code("import hub\nhub.display.clear()")
                await self.client.stop_notify(self.RX_CHAR_UUID)
            except Exception:
                pass
            try:
                await self.client.disconnect()
            except Exception:
                pass


# --- Interfaz Gráfica en Terminal ---

def render_ui(console, hub):
    if HAS_RICH:
        console.clear()
        menu_text = (
            "[bold cyan]CONTROLES DEL ROBOT SPIKE PRIME[/bold cyan]\n\n"
            "  [bold yellow]↑  FLECHA ARRIBA[/bold yellow] : Subir Elevación +15° (Motor A)\n"
            "  [bold yellow]↓  FLECHA ABAJO[/bold yellow]  : Bajar Elevación -15° (Motor A)\n"
            "  [bold red]   ESPACIO[/bold red]        : ¡DISPARAR! (Motor E)\n"
            "  [bold green]   S / s[/bold green]          : Frenar Motores\n"
            "  [bold white]   Q / ESC[/bold white]        : Salir y Desconectar"
        )
        status_text = f"[bold green]Estado:[/bold green] {hub.current_status}\n[bold yellow]Ángulo Elevación A:[/bold yellow] {hub.angle_elevation}°"
        
        panel_menu = Panel(menu_text, title="[bold magenta]SPIKE MARK1 - Panel de Control[/bold magenta]", border_style="blue")
        panel_status = Panel(status_text, title="[bold magenta]Telemetría & Estado[/bold magenta]", border_style="green")
        
        console.print(panel_menu)
        console.print(panel_status)
    else:
        sys.stdout.write("\033[H\033[J")
        print("=============================================")
        print("   CONTROL INTERACTIVO - SPIKE PRIME ROBOT   ")
        print("=============================================")
        print(" [ FLECHA ARRIBA ]  : Subir elevación +15° (Motor A)")
        print(" [ FLECHA ABAJO ]   : Bajar elevación -15° (Motor A)")
        print(" [ ESPACIO ]        : DISPARAR (Motor E)")
        print(" [ S / s ]          : Frenar motores")
        print(" [ Q / ESC ]        : Salir y desconectar")
        print("=============================================")
        print(f"Estado: {hub.current_status}")
        print(f"Ángulo Motor A: {hub.angle_elevation}°")


async def keyboard_loop(hub, console):
    loop = asyncio.get_running_loop()

    while hub.running:
        # Captura de teclas en hilo secundario no bloqueante
        key = await loop.run_in_executor(None, readchar.readkey)

        if key == readchar.key.UP:
            await hub.move_elevation(degrees=15, speed=60)
        elif key == readchar.key.DOWN:
            await hub.move_elevation(degrees=-15, speed=60)
        elif key == readchar.key.SPACE:
            await hub.fire_launcher(speed=100, degrees=360)
        elif key.lower() == 's':
            await hub.stop_all_motors()
        elif key.lower() in ('q', 'esc') or key == readchar.key.ESC:
            hub.current_status = "Desconectando..."
            render_ui(console, hub)
            hub.running = False
            break

        render_ui(console, hub)
        await asyncio.sleep(0.02)


async def main():
    console = Console() if HAS_RICH else None
    hub = SpikeHubController(name_prefix="SPIKE MARK1", mac_address="74:A5:8C:07:93:96")

    try:
        render_ui(console, hub)
        await hub.connect_bluetooth(retries=3, timeout=8.0)
        render_ui(console, hub)

        await keyboard_loop(hub, console)

    except Exception as e:
        hub.current_status = f"Error: {e}"
        render_ui(console, hub)
    finally:
        await hub.disconnect()
        print("\nDesconectado del Hub de forma segura.")

if __name__ == "__main__":
    asyncio.run(main())