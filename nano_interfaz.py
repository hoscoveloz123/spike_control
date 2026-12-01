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

# Puertos confirmados
MOTOR_DERECHO = "B"
MOTOR_IZQUIERDO = "F"
MOTOR_CATAPULTA = "E"
MOTOR_TENSION = "A"
SENSOR_COLOR = "C"
SENSOR_DISTANCIA = "D"

# ============================================================
# CONFIGURACION DEL MODO AUTONOMO
# ============================================================

DISTANCIA_OBJETIVO_MM = 300

# Valores de duty cycle: 10000 = 100 %
POTENCIA_CATAPULTA_AUTO = 10000  # 100 % de potencia
TIEMPO_DISPARO_MS = 10000

# Parámetros PD adaptados a escala duty cycle (-10000 a 10000)
UMBRAL_REFLEXION = 21.7
KP_PD = 120.0
KD_PD = 250.0
VEL_RECTA_AUTO = 4500
VEL_CURVA_AUTO = 2200
FACTOR_VELOCIDAD_PD = 140.0
LIMITE_GIRO_INICIAL_PD = 1600
TIEMPO_GIRO_INICIAL_MS = 400


# ============================================================
# COMUNICACION BLUETOOTH
# ============================================================

class SpikeBluetooth:
    """Mantiene BLE en un hilo y envía programas mediante una cola."""

    def __init__(self, on_status=None):
        self.on_status = on_status
        self.loop = None
        self.hub = None
        self.queue = None

        self.connected = threading.Event()
        self.ready = threading.Event()
        self.closing = threading.Event()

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
            self.loop.run_until_complete(self._session())
        except Exception as exc:
            self._notify(f"Error en el hilo Bluetooth: {exc}")
        finally:
            self.connected.clear()
            self.ready.set()
            if self.loop and not self.loop.is_closed():
                self.loop.close()

    async def _session(self):
        self._notify(f"Buscando {NOMBRE_HUB} por Bluetooth...")

        try:
            async with await connect(
                address=MAC_HUB
            ) as hub:
                self.hub = hub
                self.queue = asyncio.Queue()

                name = await hub.get_name()
                self.connected.set()
                self.ready.set()

                self._notify(
                    f"Conectado a {name} | "
                    f"Firmware: {hub.info.firmware_version}"
                )

                while not self.closing.is_set():
                    try:
                        source = await asyncio.wait_for(
                            self.queue.get(),
                            timeout=0.2
                        )
                    except asyncio.TimeoutError:
                        continue

                    try:
                        await hub.run(source, slot=SLOT)
                        self._notify("Orden enviada al Hub.")
                    except Exception as exc:
                        self._notify(f"Error enviando orden: {exc}")
                    finally:
                        self.queue.task_done()

        except Exception as exc:
            self._notify(f"No se pudo conectar al Hub: {exc}")
        finally:
            self.connected.clear()
            self.hub = None

    def send_program(self, source):
        if not self.connected.is_set():
            self._notify("El Hub todavía no está conectado.")
            return

        if self.loop is None or self.queue is None or self.loop.is_closed():
            self._notify("La comunicación Bluetooth no está lista.")
            return

        async def put():
            await self.queue.put(source)

        asyncio.run_coroutine_threadsafe(put(), self.loop)

    def close(self):
        self.closing.set()


# ============================================================
# PROGRAMAS MANUALES QUE SE EJECUTAN EN EL HUB
# ============================================================

def program_drive(speed_b, speed_f):
    """Recibe potencias en porcentaje y las convierte a duty cycle."""
    duty_b = max(-100, min(100, int(speed_b))) * 100
    duty_f = max(-100, min(100, int(speed_f))) * 100

    return f"""
import motor
import runloop
from hub import port

async def main():
    motor.set_duty_cycle(port.B, {duty_b})
    motor.set_duty_cycle(port.F, {duty_f})

    # Mantener el programa activo mientras el boton siga pulsado.
    while True:
        await runloop.sleep_ms(100)

runloop.run(main())
"""


def program_motor_run(port_name, power):
    power = max(-100, min(100, int(power))) * 100

    return f"""
import motor
import runloop
from hub import port

async def main():
    motor.set_duty_cycle(port.{port_name}, {power})

    # Mantener el motor activo hasta recibir el programa de parada.
    while True:
        await runloop.sleep_ms(100)

runloop.run(main())
"""


def program_stop_ports(ports):
    lines = ["import motor", "from hub import port"]
    for port_name in ports:
        lines.append(f"motor.stop(port.{port_name})")
    return "\n".join(lines)


# ============================================================
# PROGRAMA AUTONOMO 1: SOLO SEGUIMIENTO DE LINEA (PD CONTINUO)
# ============================================================

PROGRAMA_AUTONOMO_LINEA = f"""
import motor
import color_sensor
import color
import runloop
import time
from hub import port

PUERTO_DERECHO = port.{MOTOR_DERECHO}
PUERTO_IZQUIERDO = port.{MOTOR_IZQUIERDO}
PUERTO_CATAPULTA = port.{MOTOR_CATAPULTA}
PUERTO_TENSION = port.{MOTOR_TENSION}
PUERTO_COLOR = port.{SENSOR_COLOR}

UMBRAL = {UMBRAL_REFLEXION}
KP = {KP_PD}
KD = {KD_PD}
VEL_RECTA = {VEL_RECTA_AUTO}
VEL_CURVA = {VEL_CURVA_AUTO}
FACTOR_VELOCIDAD = {FACTOR_VELOCIDAD_PD}
LIMITE_GIRO_INICIAL = {LIMITE_GIRO_INICIAL_PD}
TIEMPO_GIRO_INICIAL = {TIEMPO_GIRO_INICIAL_MS}


def detener_ruedas():
    motor.stop(PUERTO_DERECHO)
    motor.stop(PUERTO_IZQUIERDO)


def conducir_pd(velocidad, giro):
    # En este chasis: avance recto = +B y -F.
    pot_der = velocidad - giro
    pot_izq = -(velocidad + giro)

    pot_der = max(-10000, min(10000, int(pot_der)))
    pot_izq = max(-10000, min(10000, int(pot_izq)))

    motor.set_duty_cycle(PUERTO_DERECHO, pot_der)
    motor.set_duty_cycle(PUERTO_IZQUIERDO, pot_izq)


async def main():
    error_anterior = 0.0
    derivada = 0.0
    inicio_ms = time.ticks_ms()

    while True:
        # Frena al detectar rojo o magenta en el puerto C
        if color_sensor.color(PUERTO_COLOR) in (color.RED, color.MAGENTA):
            detener_ruedas()
            break

        # Lectura continua en tiempo real de reflexión (0-100) en puerto C
        luz = float(color_sensor.reflection(PUERTO_COLOR))
        error = luz - UMBRAL

        # Filtro derivativo suavizado para amortiguar irregularidades de pista
        cambio_instantaneo = error - error_anterior
        derivada = (0.75 * derivada) + (0.25 * cambio_instantaneo)
        error_anterior = error

        giro = (error * KP) + (derivada * KD)

        # Limita el giro en los primeros 400 ms para salir estable
        if time.ticks_diff(time.ticks_ms(), inicio_ms) < TIEMPO_GIRO_INICIAL:
            giro = max(-LIMITE_GIRO_INICIAL, min(LIMITE_GIRO_INICIAL, giro))

        velocidad = VEL_RECTA - (abs(error) * FACTOR_VELOCIDAD)
        velocidad = max(VEL_CURVA, velocidad)

        conducir_pd(velocidad, giro)
        await runloop.sleep_ms(10)

    motor.stop(PUERTO_DERECHO)
    motor.stop(PUERTO_IZQUIERDO)
    motor.stop(PUERTO_CATAPULTA)
    motor.stop(PUERTO_TENSION)


runloop.run(main())
"""


# ============================================================
# PROGRAMA AUTONOMO 2: SOLO DISPARO DE CATAPULTA
# ============================================================

PROGRAMA_AUTONOMO_DISPARO = f"""
import motor
import distance_sensor
import runloop
from hub import port

PUERTO_DERECHO = port.{MOTOR_DERECHO}
PUERTO_IZQUIERDO = port.{MOTOR_IZQUIERDO}
PUERTO_CATAPULTA = port.{MOTOR_CATAPULTA}
PUERTO_DISTANCIA = port.{SENSOR_DISTANCIA}

DISTANCIA_OBJETIVO = {DISTANCIA_OBJETIVO_MM}
POTENCIA_CATAPULTA = {POTENCIA_CATAPULTA_AUTO}
TIEMPO_DISPARO = {TIEMPO_DISPARO_MS}


async def main():
    # Asegurar que el robot esté completamente detenido antes de disparar
    motor.stop(PUERTO_DERECHO)
    motor.stop(PUERTO_IZQUIERDO)

    # Esperar a detectar el objetivo dentro del rango configurado
    while True:
        distancia = distance_sensor.distance(PUERTO_DISTANCIA)
        if 0 <= distancia <= DISTANCIA_OBJETIVO:
            motor.set_duty_cycle(PUERTO_CATAPULTA, POTENCIA_CATAPULTA)
            await runloop.sleep_ms(TIEMPO_DISPARO)
            motor.stop(PUERTO_CATAPULTA)
            break
        await runloop.sleep_ms(20)


runloop.run(main())
"""


# ============================================================
# INTERFAZ TKINTER CON BARRA DE DESPLAZAMIENTO
# ============================================================

class SpikeApp:

    def __init__(self, root):
        self.root = root
        self.modo = "MANUAL"
        self.active_ports = None
        self.closing = False

        self.potencia_ruedas = tk.IntVar(value=50)
        self.potencia_catapulta = tk.IntVar(value=100)
        self.potencia_tension = tk.IntVar(value=50)

        self.estado_bluetooth = tk.StringVar(
            value="Iniciando Bluetooth..."
        )
        self.estado_modo = tk.StringVar(value="MODO MANUAL")
        self.estado_robot = tk.StringVar(value="Esperando conexión...")

        self.bluetooth = SpikeBluetooth(
            on_status=lambda msg: self.root.after(
                0, self._actualizar_estado_bluetooth, msg
            )
        )

        self.root.title("LEGO SPIKE PRIME - Control Bluetooth")
        self.root.geometry("740x750")
        self.root.resizable(True, True)

        self._build_gui()

        # Soltar el botón detiene el motor incluso si el puntero
        # termina fuera del botón.
        self.root.bind_all(
            "<ButtonRelease-1>",
            self._on_global_release,
            add="+"
        )
        self.root.bind("<Escape>", lambda event: self.detener_todo())
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.root.after(300, self.check_connection)

    def _actualizar_estado_bluetooth(self, message):
        if not self.closing:
            self.estado_bluetooth.set(message)

    def _on_mousewheel(self, event):
        if event.num == 4:
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self.canvas.yview_scroll(1, "units")
        elif event.delta:
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _build_gui(self):
        # Contenedor principal con Canvas y Scrollbar vertical
        container = tk.Frame(self.root)
        container.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(container, highlightthickness=0)
        scrollbar = tk.Scrollbar(
            container, orient="vertical", command=self.canvas.yview
        )
        self.scrollable_frame = tk.Frame(self.canvas)

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(
                scrollregion=self.canvas.bbox("all")
            )
        )

        self.canvas_window = self.canvas.create_window(
            (0, 0), window=self.scrollable_frame, anchor="nw"
        )

        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfig(
                self.canvas_window, width=e.width
            )
        )

        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Soporte rueda del ratón / touchpad (Linux X11/Wayland y Windows/macOS)
        self.root.bind_all("<Button-4>", self._on_mousewheel)
        self.root.bind_all("<Button-5>", self._on_mousewheel)
        self.root.bind_all("<MouseWheel>", self._on_mousewheel)

        # Contenido dentro de self.scrollable_frame
        tk.Label(
            self.scrollable_frame,
            text="LEGO SPIKE PRIME",
            font=("Arial", 23, "bold")
        ).pack(pady=8)

        tk.Label(
            self.scrollable_frame,
            textvariable=self.estado_bluetooth,
            wraplength=630
        ).pack(pady=4)

        tk.Label(
            self.scrollable_frame,
            textvariable=self.estado_modo,
            font=("Arial", 16, "bold"),
            fg="blue"
        ).pack(pady=6)

        # Selección de modo (3 botones separados)
        frame_modos = tk.LabelFrame(
            self.scrollable_frame, text="MODOS DE FUNCIONAMIENTO",
            padx=10, pady=10
        )
        frame_modos.pack(fill="x", padx=15, pady=7)

        tk.Button(
            frame_modos,
            text="MODO MANUAL",
            width=18,
            height=2,
            command=self.activar_manual
        ).pack(side="left", padx=6, expand=True)

        tk.Button(
            frame_modos,
            text="AUTONOMO:\nSEGUIR LINEA",
            width=18,
            height=2,
            bg="#2e8b57",
            fg="white",
            command=self.activar_automatico_linea
        ).pack(side="left", padx=6, expand=True)

        tk.Button(
            frame_modos,
            text="AUTONOMO:\nDISPARAR",
            width=18,
            height=2,
            bg="#d97706",
            fg="white",
            command=self.activar_automatico_disparo
        ).pack(side="left", padx=6, expand=True)

        # Sensores
        frame_sensores = tk.LabelFrame(
            self.scrollable_frame, text="SENSORES", padx=10, pady=8
        )
        frame_sensores.pack(fill="x", padx=15, pady=6)

        tk.Label(
            frame_sensores,
            text="Sensor de color (puerto C): detiene línea en rojo/magenta"
        ).pack(anchor="w")
        tk.Label(
            frame_sensores,
            text=f"Sensor de distancia (puerto D): dispara a {DISTANCIA_OBJETIVO_MM} mm o menos"
        ).pack(anchor="w")

        # Tracción manual
        frame_drive = tk.LabelFrame(
            self.scrollable_frame,
            text="TRACCION MANUAL - B derecha / F izquierda",
            padx=10, pady=8
        )
        frame_drive.pack(fill="x", padx=15, pady=7)

        tk.Scale(
            frame_drive,
            from_=10,
            to=100,
            orient="horizontal",
            variable=self.potencia_ruedas,
            label="Potencia de las ruedas (%)",
            length=380
        ).pack()

        controles = tk.Frame(frame_drive)
        controles.pack(pady=5)

        self._create_hold_button(
            controles, "⬆ ADELANTE", self.adelante,
            ["B", "F"], row=0, column=1
        )
        self._create_hold_button(
            controles, "⬅ IZQUIERDA", self.izquierda,
            ["B", "F"], row=1, column=0
        )
        self._create_hold_button(
            controles, "DERECHA ➡", self.derecha,
            ["B", "F"], row=1, column=2
        )
        self._create_hold_button(
            controles, "⬇ ATRAS", self.atras,
            ["B", "F"], row=2, column=1
        )

        # Catapulta manual
        frame_catapulta = tk.LabelFrame(
            self.scrollable_frame,
            text="CATAPULTA MANUAL - MOTOR E",
            padx=10, pady=8
        )
        frame_catapulta.pack(fill="x", padx=15, pady=7)

        tk.Scale(
            frame_catapulta,
            from_=10,
            to=100,
            orient="horizontal",
            variable=self.potencia_catapulta,
            label="Potencia de la catapulta (%)",
            length=380
        ).pack()

        botones_catapulta = tk.Frame(frame_catapulta)
        botones_catapulta.pack(pady=6)

        self._create_hold_button(
            botones_catapulta,
            "GIRAR ADELANTE",
            self.catapulta_adelante,
            ["E"],
            side="left"
        )
        self._create_hold_button(
            botones_catapulta,
            "GIRAR ATRAS",
            self.catapulta_atras,
            ["E"],
            side="left"
        )

        # Control manual de tension - motor A
        frame_tension = tk.LabelFrame(
            self.scrollable_frame,
            text="AJUSTE DE TENSION - MOTOR A",
            padx=10, pady=8
        )
        frame_tension.pack(fill="x", padx=15, pady=7)

        tk.Scale(
            frame_tension,
            from_=10,
            to=100,
            orient="horizontal",
            variable=self.potencia_tension,
            label="Potencia para ajustar la tension (%)",
            length=380
        ).pack()

        botones_tension = tk.Frame(frame_tension)
        botones_tension.pack(pady=6)

        self._create_hold_button(
            botones_tension,
            "AUMENTAR TENSION",
            self.aumentar_tension,
            [MOTOR_TENSION],
            side="left"
        )
        self._create_hold_button(
            botones_tension,
            "DISMINUIR TENSION",
            self.disminuir_tension,
            [MOTOR_TENSION],
            side="left"
        )

        # Parada general y estado
        tk.Button(
            self.scrollable_frame,
            text="PARADA DE EMERGENCIA",
            font=("Arial", 14, "bold"),
            bg="red",
            fg="white",
            height=2,
            command=self.detener_todo
        ).pack(fill="x", padx=25, pady=12)

        tk.Label(
            self.scrollable_frame,
            textvariable=self.estado_robot,
            font=("Arial", 10),
            wraplength=620
        ).pack(pady=4)

        tk.Label(
            self.scrollable_frame,
            text=(
                "Los controles manuales funcionan mientras mantienes "
                "pulsado el botón. Suéltalo para detener el motor. "
                "Prueba sin proyectiles y sin forzar los topes mecánicos."
            ),
            fg="red",
            wraplength=620
        ).pack(pady=8)

    # ========================================================
    # BOTONES DE PULSACION CONTINUA
    # ========================================================

    def _create_hold_button(
        self, parent, text, action, ports,
        row=None, column=None, side=None
    ):
        button = tk.Button(parent, text=text, width=17, height=2)

        button.bind(
            "<ButtonPress-1>",
            lambda event: self._start_hold(ports, action)
        )

        if row is not None and column is not None:
            button.grid(row=row, column=column, padx=4, pady=4)
        elif side is not None:
            button.pack(side=side, padx=5, pady=4)
        else:
            button.pack(pady=4)

        return button

    def _start_hold(self, ports, action):
        if self.modo != "MANUAL":
            self.estado_robot.set(
                "Activa el modo manual para utilizar los controles."
            )
            return

        self.active_ports = list(ports)
        action()

    def _on_global_release(self, event):
        if self.active_ports is not None:
            ports = self.active_ports
            self.active_ports = None
            self.detener_puertos(ports)

    # ========================================================
    # CAMBIO DE MODO
    # ========================================================

    def activar_manual(self):
        self.active_ports = None
        self.modo = "MANUAL"
        self.bluetooth.send_program(
            program_stop_ports(["A", "B", "F", "E"])
        )
        self.estado_modo.set("MODO MANUAL")
        self.estado_robot.set("Control manual habilitado.")

    def activar_automatico_linea(self):
        self.active_ports = None
        self.modo = "AUTONOMO_LINEA"

        self.bluetooth.send_program(
            program_stop_ports(["A", "B", "F", "E"])
        )
        self.bluetooth.send_program(PROGRAMA_AUTONOMO_LINEA)

        self.estado_modo.set("MODO AUTONOMO: SEGUIR LINEA")
        self.estado_robot.set(
            "Siguiendo línea con PD (sin disparo automático)..."
        )

    def activar_automatico_disparo(self):
        self.active_ports = None
        self.modo = "AUTONOMO_DISPARO"

        self.bluetooth.send_program(
            program_stop_ports(["A", "B", "F", "E"])
        )
        self.bluetooth.send_program(PROGRAMA_AUTONOMO_DISPARO)

        self.estado_modo.set("MODO AUTONOMO: DISPARAR")
        self.estado_robot.set(
            f"Esperando objetivo a <= {DISTANCIA_OBJETIVO_MM} mm para disparar..."
        )

    # ========================================================
    # MOVIMIENTO MANUAL DE LAS RUEDAS
    # ========================================================

    def _drive(self, speed_b, speed_f, description):
        if self.modo != "MANUAL":
            return

        self.bluetooth.send_program(
            program_drive(speed_b, speed_f)
        )
        self.estado_robot.set(description)

    def adelante(self):
        p = self.potencia_ruedas.get()
        self._drive(p, -p, "Avanzando...")

    def atras(self):
        p = self.potencia_ruedas.get()
        self._drive(-p, p, "Retrocediendo...")

    def izquierda(self):
        p = self.potencia_ruedas.get()
        self._drive(p, p, "Girando a la izquierda...")

    def derecha(self):
        p = self.potencia_ruedas.get()
        self._drive(-p, -p, "Girando a la derecha...")

    # ========================================================
    # CATAPULTA MANUAL
    # ========================================================

    def catapulta_adelante(self):
        if self.modo != "MANUAL":
            return
        potencia = self.potencia_catapulta.get()
        self.bluetooth.send_program(
            program_motor_run("E", potencia)
        )
        self.estado_robot.set(
            f"Catapulta girando hacia adelante al {potencia} %."
        )

    def catapulta_atras(self):
        if self.modo != "MANUAL":
            return
        potencia = self.potencia_catapulta.get()
        self.bluetooth.send_program(
            program_motor_run("E", -potencia)
        )
        self.estado_robot.set(
            f"Catapulta girando hacia atrás al {potencia} %."
        )

    # ========================================================
    # AJUSTE MANUAL DE TENSION - MOTOR A
    # ========================================================

    def aumentar_tension(self):
        if self.modo != "MANUAL":
            return
        potencia = self.potencia_tension.get()
        self.bluetooth.send_program(
            program_motor_run(MOTOR_TENSION, potencia)
        )
        self.estado_robot.set(
            f"Aumentando tension al {potencia} % (motor {MOTOR_TENSION})."
        )

    def disminuir_tension(self):
        if self.modo != "MANUAL":
            return
        potencia = self.potencia_tension.get()
        self.bluetooth.send_program(
            program_motor_run(MOTOR_TENSION, -potencia)
        )
        self.estado_robot.set(
            f"Disminuyendo tension al {potencia} % (motor {MOTOR_TENSION})."
        )

    # ========================================================
    # DETENCION
    # ========================================================

    def detener_puertos(self, ports):
        self.bluetooth.send_program(program_stop_ports(ports))

    def detener_todo(self):
        self.active_ports = None
        self.modo = "DETENIDO"
        self.bluetooth.send_program(
            program_stop_ports(["A", "B", "F", "E"])
        )
        self.estado_modo.set("ROBOT DETENIDO")
        self.estado_robot.set("Todos los motores detenidos.")

    # ========================================================
    # ESTADO Y CIERRE
    # ========================================================

    def check_connection(self):
        if self.closing:
            return

        if self.bluetooth.connected.is_set():
            if not self.estado_bluetooth.get().startswith("Conectado"):
                self.estado_bluetooth.set("Bluetooth conectado.")
        elif self.bluetooth.ready.is_set():
            self.estado_bluetooth.set(
                "No conectado. Revisa el Hub y la dirección Bluetooth."
            )

        self.root.after(500, self.check_connection)

    def close(self):
        if self.closing:
            return

        self.closing = True
        self.active_ports = None
        self.bluetooth.send_program(
            program_stop_ports(["A", "B", "F", "E"])
        )
        self.root.after(300, self._finish_close)

    def _finish_close(self):
        self.bluetooth.close()
        self.root.destroy()


# ============================================================
# INICIO
# ============================================================

if __name__ == "__main__":
    ventana = tk.Tk()
    app = SpikeApp(ventana)
    ventana.mainloop()