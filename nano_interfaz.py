
import asyncio
import threading
import tkinter as tk
from spikeprime import connect


# ============================================================
# CONFIGURACION DEL HUB
# ============================================================

MAC_HUB = "74:A5:8C:07:93:96"
NOMBRE_HUB = "SPIKE MARK1"
SLOT = 19

# B = Traccion derecha
# F = Traccion izquierda
# E = Catapulta
# A = Elevacion (pendiente de confirmar)


# ============================================================
# COMUNICACION BLUETOOTH
# ============================================================

class SpikeBluetooth:

    def __init__(self, on_status=None):

        self.on_status = on_status
        self.loop = None
        self.hub = None

        self.connected = threading.Event()
        self.ready = threading.Event()
        self.closing = threading.Event()

        self.queue = None

        self.thread = threading.Thread(
            target=self._thread_main,
            daemon=True
        )

        self.thread.start()

    def _notify(self, message):

        print(message)

        if self.on_status:
            self.on_status(message)

    def _thread_main(self):

        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)

        try:
            self.loop.run_until_complete(
                self._session()
            )

        except Exception as exc:
            self._notify(
                f"Error Bluetooth: {exc}"
            )

        finally:
            self.connected.clear()
            self.ready.set()
            self.loop.close()

    async def _session(self):

        self._notify(
            f"Buscando {NOMBRE_HUB} por Bluetooth..."
        )

        try:

            async with await connect(
                address=MAC_HUB
            ) as hub:

                self.hub = hub
                self.queue = asyncio.Queue()

                name = await hub.get_name()

                self.connected.set()

                self._notify(
                    f"Conectado a {name} | "
                    f"Firmware: {hub.info.firmware_version}"
                )

                self.ready.set()

                while not self.closing.is_set():

                    try:
                        source = await asyncio.wait_for(
                            self.queue.get(),
                            timeout=0.2
                        )

                    except asyncio.TimeoutError:
                        continue

                    try:

                        await hub.run(
                            source,
                            slot=SLOT
                        )

                        self._notify(
                            "Orden enviada al Hub."
                        )

                    except Exception as exc:

                        self._notify(
                            f"Error enviando orden: {exc}"
                        )

                    finally:
                        self.queue.task_done()

        except Exception as exc:

            self._notify(
                f"No se pudo conectar: {exc}"
            )

        finally:

            self.connected.clear()
            self.hub = None

    def send_program(self, source):

        if not self.connected.is_set():
            self._notify(
                "El Hub todavía no está conectado."
            )
            return

        if self.loop is None or self.queue is None:
            return

        async def put():
            await self.queue.put(source)

        asyncio.run_coroutine_threadsafe(
            put(),
            self.loop
        )

    def close(self):
        self.closing.set()


# ============================================================
# PROGRAMAS PARA EL HUB
# ============================================================

def program_motor_run(port_name, power):

    power = max(-100, min(100, int(power)))
    duty = power * 100

    return f"""
import motor
import runloop
from hub import port

async def main():

    motor.set_duty_cycle(
        port.{port_name},
        {duty}
    )

    while True:
        await runloop.sleep_ms(100)

runloop.run(main())
"""


def program_drive(speed_b, speed_f):

    duty_b = max(-100, min(100, int(speed_b))) * 100
    duty_f = max(-100, min(100, int(speed_f))) * 100

    return f"""
import motor
import runloop
from hub import port

async def main():

    motor.set_duty_cycle(
        port.B,
        {duty_b}
    )

    motor.set_duty_cycle(
        port.F,
        {duty_f}
    )

    while True:
        await runloop.sleep_ms(100)

runloop.run(main())
"""


def program_stop_ports(ports):

    lines = [
        "import motor",
        "from hub import port"
    ]

    for port_name in ports:

        lines.append(
            f"motor.stop(port.{port_name})"
        )

    return "\n".join(lines)


# ============================================================
# INTERFAZ GRAFICA
# ============================================================

class SpikeApp:

    def __init__(self, root):

        self.root = root

        self.root.title(
            "Control LEGO SPIKE PRIME - Bluetooth"
        )

        self.root.geometry("680x850")
        self.root.resizable(True, True)

        # Potencias
        self.potencia_ruedas = tk.IntVar(value=30)
        self.potencia_elevacion = tk.IntVar(value=30)
        self.potencia_disparo = tk.IntVar(value=30)

        # Estados
        self.estado_bluetooth = tk.StringVar(
            value="Iniciando Bluetooth..."
        )

        self.estado_movimiento = tk.StringVar(
            value="Robot detenido"
        )

        self.estado_mecanismos = tk.StringVar(
            value="Listo"
        )

        # Puertos activos
        self.active_ports = None

        # Bluetooth
        self.bluetooth = SpikeBluetooth(
            on_status=lambda msg: self.root.after(
                0,
                self.estado_bluetooth.set,
                msg
            )
        )

        self._build_gui()

        # Soltar el boton detiene el motor activo
        self.root.bind_all(
            "<ButtonRelease-1>",
            self._on_global_release,
            add="+"
        )

        # Escape detiene todos los motores
        self.root.bind(
            "<Escape>",
            lambda event: self.detener_todo()
        )

        self.root.protocol(
            "WM_DELETE_WINDOW",
            self.close
        )

        self.root.after(
            250,
            self.check_connection
        )

    # ========================================================
    # CONSTRUCCION DE LA INTERFAZ
    # ========================================================

    def _build_gui(self):

        tk.Label(
            self.root,
            text="LEGO SPIKE PRIME",
            font=("Arial", 22, "bold")
        ).pack(pady=8)

        tk.Label(
            self.root,
            textvariable=self.estado_bluetooth,
            font=("Arial", 10),
            wraplength=600
        ).pack(pady=5)

        # ----------------------------------------------------
        # SENSORES
        # ----------------------------------------------------

        frame_sensores = tk.LabelFrame(
            self.root,
            text="Sensores",
            padx=10,
            pady=8
        )

        frame_sensores.pack(
            fill="x",
            padx=15,
            pady=7
        )

        tk.Label(
            frame_sensores,
            text="Distancia (D): pendiente de validar"
        ).pack(anchor="w")

        tk.Label(
            frame_sensores,
            text="Color (C): pendiente de validar"
        ).pack(anchor="w")

        # ----------------------------------------------------
        # TRACCION
        # ----------------------------------------------------

        frame_drive = tk.LabelFrame(
            self.root,
            text="Traccion: B derecha / F izquierda",
            padx=10,
            pady=8
        )

        frame_drive.pack(
            fill="x",
            padx=15,
            pady=7
        )

        tk.Scale(
            frame_drive,
            from_=0,
            to=100,
            orient="horizontal",
            variable=self.potencia_ruedas,
            label="Potencia (%)",
            length=300
        ).pack()

        botones = tk.Frame(frame_drive)
        botones.pack(pady=5)

        self.create_hold_button(
            botones,
            "⬆ ADELANTE",
            self.adelante,
            ["B", "F"],
            row=0,
            column=1
        )

        self.create_hold_button(
            botones,
            "⬅ IZQUIERDA",
            self.izquierda,
            ["B", "F"],
            row=1,
            column=0
        )

        tk.Button(
            botones,
            text="■ DETENER",
            width=13,
            bg="#d9534f",
            fg="white",
            command=self.detener
        ).grid(
            row=1,
            column=1,
            padx=3,
            pady=3
        )

        self.create_hold_button(
            botones,
            "DERECHA ➡",
            self.derecha,
            ["B", "F"],
            row=1,
            column=2
        )

        self.create_hold_button(
            botones,
            "⬇ ATRAS",
            self.atras,
            ["B", "F"],
            row=2,
            column=1
        )

        tk.Label(
            frame_drive,
            textvariable=self.estado_movimiento
        ).pack(pady=3)

        # ----------------------------------------------------
        # ELEVACION
        # ----------------------------------------------------

        frame_elev = tk.LabelFrame(
            self.root,
            text="Elevacion - Motor A",
            padx=10,
            pady=8
        )

        frame_elev.pack(
            fill="x",
            padx=15,
            pady=7
        )

        tk.Scale(
            frame_elev,
            from_=0,
            to=100,
            orient="horizontal",
            variable=self.potencia_elevacion,
            label="Potencia (%)",
            length=300
        ).pack()

        self.create_hold_button(
            frame_elev,
            "⬆ SUBIR",
            lambda: self.elevacion(1),
            ["A"],
            side="left"
        )

        self.create_hold_button(
            frame_elev,
            "⬇ BAJAR",
            lambda: self.elevacion(-1),
            ["A"],
            side="left"
        )

        # ----------------------------------------------------
        # CATAPULTA
        # ----------------------------------------------------

        frame_launcher = tk.LabelFrame(
            self.root,
            text="Catapulta - Motor E",
            padx=10,
            pady=8
        )

        frame_launcher.pack(
            fill="x",
            padx=15,
            pady=7
        )

        tk.Scale(
            frame_launcher,
            from_=0,
            to=100,
            orient="horizontal",
            variable=self.potencia_disparo,
            label="Potencia (%)",
            length=300
        ).pack()

        # Giro en el primer sentido
        self.create_hold_button(
            frame_launcher,
            "🚀 GIRAR HACIA ADELANTE",
            self.disparar_adelante,
            ["E"]
        )

        # Giro en sentido contrario
        self.create_hold_button(
            frame_launcher,
            "↩ GIRAR HACIA ATRAS",
            self.disparar_atras,
            ["E"]
        )

        tk.Button(
            frame_launcher,
            text="■ DETENER CATAPULTA",
            bg="#d9534f",
            fg="white",
            command=self.detener_catapulta
        ).pack(pady=5)

        tk.Label(
            frame_launcher,
            textvariable=self.estado_mecanismos
        ).pack(pady=3)

        # ----------------------------------------------------
        # DETENER TODO
        # ----------------------------------------------------

        tk.Button(
            self.root,
            text="DETENER TODOS LOS MOTORES",
            bg="#a00000",
            fg="white",
            font=("Arial", 11, "bold"),
            command=self.detener_todo
        ).pack(pady=10)

        tk.Label(
            self.root,
            text=(
                "Prueba con las ruedas levantadas. "
                "No fuerces los topes mecanicos ni uses "
                "proyectiles durante las pruebas."
            ),
            fg="red",
            wraplength=600
        ).pack(pady=5)

    # ========================================================
    # BOTONES DE PRESION CONTINUA
    # ========================================================

    def create_hold_button(
        self,
        parent,
        text,
        action,
        ports,
        row=None,
        column=None,
        side=None
    ):

        button = tk.Button(
            parent,
            text=text,
            width=24
        )

        if row is not None and column is not None:

            button.grid(
                row=row,
                column=column,
                padx=3,
                pady=3
            )

        elif side is not None:

            button.pack(
                side=side,
                padx=8,
                pady=5
            )

        else:

            button.pack(pady=5)

        button.bind(
            "<ButtonPress-1>",
            lambda event: self.start_hold(
                ports,
                action
            )
        )

        return button

    def start_hold(self, ports, action):

        self.active_ports = list(ports)

        action()

    def _on_global_release(self, event):

        if self.active_ports is not None:

            ports = self.active_ports
            self.active_ports = None

            self.detener_puertos(ports)

    # ========================================================
    # MOVIMIENTO DEL ROBOT
    # ========================================================

    def drive(self, speed_b, speed_f, description):

        self.bluetooth.send_program(
            program_drive(
                speed_b,
                speed_f
            )
        )

        self.estado_movimiento.set(description)

    def adelante(self):

        p = self.potencia_ruedas.get()

        self.drive(
            p,
            -p,
            "Avanzando"
        )

    def atras(self):

        p = self.potencia_ruedas.get()

        self.drive(
            -p,
            p,
            "Retrocediendo"
        )

    def izquierda(self):

        p = self.potencia_ruedas.get()

        self.drive(
            p,
            p,
            "Girando a la izquierda"
        )

    def derecha(self):

        p = self.potencia_ruedas.get()

        self.drive(
            -p,
            -p,
            "Girando a la derecha"
        )

    def detener(self):

        self.active_ports = None

        self.detener_puertos(
            ["B", "F"]
        )

        self.estado_movimiento.set(
            "Robot detenido"
        )

    # ========================================================
    # ELEVACION
    # ========================================================

    def elevacion(self, direction):

        power = self.potencia_elevacion.get()

        if power == 0:
            return

        power = abs(power) * direction

        self.bluetooth.send_program(
            program_motor_run(
                "A",
                power
            )
        )

        if direction > 0:

            self.estado_mecanismos.set(
                "Elevacion subiendo..."
            )

        else:

            self.estado_mecanismos.set(
                "Elevacion bajando..."
            )

    # ========================================================
    # CATAPULTA - DOS SENTIDOS
    # ========================================================

    def disparar_adelante(self):

        power = self.potencia_disparo.get()

        if power == 0:
            return

        self.bluetooth.send_program(
            program_motor_run(
                "E",
                abs(power)
            )
        )

        self.estado_mecanismos.set(
            "Catapulta girando hacia adelante..."
        )

    def disparar_atras(self):

        power = self.potencia_disparo.get()

        if power == 0:
            return

        self.bluetooth.send_program(
            program_motor_run(
                "E",
                -abs(power)
            )
        )

        self.estado_mecanismos.set(
            "Catapulta girando hacia atras..."
        )

    # ========================================================
    # DETENCION DE MOTORES
    # ========================================================

    def detener_puertos(self, ports):

        self.bluetooth.send_program(
            program_stop_ports(ports)
        )

        if "A" in ports or "E" in ports:

            self.estado_mecanismos.set(
                "Mecanismos detenidos."
            )

    def detener_mecanismos(self):

        self.active_ports = None

        self.detener_puertos(
            ["A", "E"]
        )

    def detener_catapulta(self):

        self.active_ports = None

        self.detener_puertos(
            ["E"]
        )

    def detener_todo(self):

        self.active_ports = None

        self.detener_puertos(
            ["A", "B", "E", "F"]
        )

        self.estado_movimiento.set(
            "Robot detenido"
        )

        self.estado_mecanismos.set(
            "Todos los motores detenidos."
        )

    # ========================================================
    # ESTADO Y CIERRE
    # ========================================================

    def check_connection(self):

        if self.bluetooth.connected.is_set():

            if self.estado_bluetooth.get().startswith(
                "Iniciando"
            ):

                self.estado_bluetooth.set(
                    "Bluetooth conectado."
                )

        elif self.bluetooth.ready.is_set():

            if not self.bluetooth.connected.is_set():

                self.estado_bluetooth.set(
                    "No conectado. Revisa el Hub."
                )

        if self.root.winfo_exists():

            self.root.after(
                500,
                self.check_connection
            )

    def close(self):

        self.detener_todo()

        self.root.after(
            500,
            self.finish_close
        )

    def finish_close(self):

        self.bluetooth.close()
        self.root.destroy()


# ============================================================
# INICIO
# ============================================================

if __name__ == "__main__":

    ventana = tk.Tk()

    app = SpikeApp(ventana)

    ventana.mainloop()
