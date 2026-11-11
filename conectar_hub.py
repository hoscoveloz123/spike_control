import asyncio
import json
from bleak import BleakScanner, BleakClient

class SpikeHub:
    # UUID de la característica de transmisión/recepción de LEGO/Nordic
    TX_CHAR_UUID = "0000fd02-0001-1000-8000-00805f9b34fb"

    def __init__(self, name_prefix="SPIKE MARK1"):
        self.name_prefix = name_prefix
        self.client = None
        self.device = None
        self.latest_telemetry = {}

    async def connect(self, timeout=10.0):
        print(f"Buscando Hub SPIKE ({self.name_prefix})...")
        
        # Búsqueda directa por BLEDevice para evitar conflictos de transporte en BlueZ/Linux
        self.device = await BleakScanner.find_device_by_name(self.name_prefix, timeout=timeout)

        if not self.device:
            raise RuntimeError(f"No se encontró el Hub '{self.name_prefix}'. Verifica que esté en modo parpadeo azul.")

        print(f"Conectando a {self.device.name} [{self.device.address}]...")
        
        self.client = BleakClient(self.device)
        await self.client.connect()
        
        try:
            await self.client.start_notify(self.TX_CHAR_UUID, self._on_data_received)
            print("¡Conexión lista!")
        except Exception as e:
            print(f"Advertencia al iniciar suscripción de notificaciones: {e}")

    def _on_data_received(self, sender, data):
        try:
            texto = data.decode('utf-8', errors='ignore').strip()
            if not texto:
                return
            
            # Intenta parsear telemetría en formato JSON enviada desde el Hub
            if texto.startswith("{") and texto.endswith("}"):
                try:
                    parsed = json.loads(texto)
                    if "telemetry" in parsed:
                        self.latest_telemetry = parsed["telemetry"]
                        print(f"[Telemetría] {self.latest_telemetry}")
                        return
                except json.JSONDecodeError:
                    pass
            
            print(f"[Hub Output] {texto}")
        except Exception:
            print(f"[Raw Data] {data}")

    async def send_raw_payload(self, payload_dict):
        """Envía un diccionario formateado como JSON al Hub."""
        if not self.client or not self.client.is_connected:
            raise RuntimeError("El Hub no está conectado.")
            
        raw_msg = json.dumps(payload_dict) + "\r\n"
        await self.client.write_gatt_char(self.TX_CHAR_UUID, raw_msg.encode('utf-8'))

    async def execute_code(self, python_code: str):
        """Ejecuta una cadena de código MicroPython en el Hub."""
        escaped_code = python_code.replace('"', '\\"').replace('\n', '\\n')
        payload = {
            "m": "eval",
            "p": {"expr": f"exec(\"{escaped_code}\")"}
        }
        await self.send_raw_payload(payload)

    async def run_file(self, filepath: str):
        """Lee un archivo .py local y lo envía a ejecutar en el SPIKE Prime."""
        print(f"Cargando archivo {filepath}...")
        with open(filepath, "r", encoding="utf-8") as f:
            code = f.read()
        print("Enviando código al Hub...")
        await self.execute_code(code)

    # --- Control de Motores ---

    async def run_motor_degrees(self, port: str, degrees: int, speed: int = 50):
        """Mueve un motor un número determinado de grados (-100 a 100 de velocidad)."""
        script = f"""
import hub
motor = getattr(hub.port, '{port.upper()}').motor
if motor:
    motor.run_for_degrees({degrees}, {speed})
"""
        await self.execute_code(script)

    async def start_motor_speed(self, port: str, speed: int = 50):
        """Inicia la rotación continua de un motor a una velocidad fija (-100 a 100)."""
        script = f"""
import hub
motor = getattr(hub.port, '{port.upper()}').motor
if motor:
    motor.run_at_speed({speed})
"""
        await self.execute_code(script)

    async def stop_motor(self, port: str, action: str = "brake"):
        """Detiene un motor ('coast', 'brake', u 'hold')."""
        action_code = 0 if action == "coast" else (1 if action == "brake" else 2)
        script = f"""
import hub
motor = getattr(hub.port, '{port.upper()}').motor
if motor:
    motor.stop({action_code})
"""
        await self.execute_code(script)

    async def fire_trigger(self, port: str = "E", speed: int = 100, degrees: int = 360):
        """Rutina directa para activar el motor de disparo o lanzador (puerto E)."""
        print(f"Disparando mecanismo en puerto {port}...")
        await self.run_motor_degrees(port=port, degrees=degrees, speed=speed)

    # --- Telemetría y Desconexión ---

    async def start_telemetry_stream(self, ports=('A', 'B', 'C', 'D', 'E', 'F'), interval_ms=100):
        """Inicia el streaming continuo de telemetría desde el Hub hacia la PC."""
        script = f"""
import hub, utime, json

ports = {list(ports)}
while True:
    data = {{'yaw': hub.motion.yaw_pitch_roll()[0]}}
    for p in ports:
        port_obj = getattr(hub.port, p, None)
        if port_obj and port_obj.device:
            try:
                data[p] = port_obj.device.get()[0]
            except Exception:
                pass
    print(json.dumps({{'telemetry': data}}))
    utime.sleep_ms({interval_ms})
"""
        print(f"Iniciando flujo de telemetría (intervalo: {interval_ms}ms)...")
        await self.execute_code(script)

    async def disconnect(self):
        """Desconexión segura protegida contra errores de sesión en BlueZ."""
        if self.client and self.client.is_connected:
            try:
                await self.client.stop_notify(self.TX_CHAR_UUID)
            except Exception:
                pass  # Previene BleakDBusError si la sesión de notificación no se abrió
            
            try:
                await self.client.disconnect()
                print("Desconectado del Hub de forma segura.")
            except Exception as e:
                print(f"Aviso durante la desconexión: {e}")


# --- Flujo Principal de Ejecución ---
async def main():
    hub = SpikeHub(name_prefix="SPIKE MARK1")
    
    try:
        await hub.connect()

        # 1. Mostrar un icono en la matriz de LEDs
        print("Mostrando icono en el display...")
        await hub.execute_code("import hub\nhub.display.show(hub.Image.HAPPY)")
        await asyncio.sleep(2.0)

        # 2. Probar movimiento en Motor A (Ajuste de elevación)
        print("Moviendo Motor A (Elevación)...")
        await hub.run_motor_degrees(port="A", degrees=180, speed=50)
        await asyncio.sleep(2.0)

        # 3. Probar disparo en Motor E
        print("Disparando Motor E...")
        await hub.fire_trigger(port="E", speed=100, degrees=360)
        await asyncio.sleep(1.5)

    except Exception as e:
        print(f"Error durante la ejecución: {e}")
    finally:
        await hub.disconnect()

if __name__ == "__main__":
    asyncio.run(main())