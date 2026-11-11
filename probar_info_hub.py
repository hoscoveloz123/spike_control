
import asyncio
import struct
from bleak import BleakScanner, BleakClient

MAC = "74:A5:8C:07:93:96"

RX = "0000fd02-0001-1000-8000-00805f9b34fb"
TX = "0000fd02-0002-1000-8000-00805f9b34fb"

buffer_rx = bytearray()


def cobs_encode(data):
    output = bytearray()
    code_index = 0
    block = 0

    def begin_block():
        nonlocal code_index, block
        code_index = len(output)
        output.append(255)
        block = 1

    begin_block()

    for byte in data:
        if byte > 2:
            output.append(byte)
            block += 1

        if byte <= 2 or block > 84:
            if byte <= 2:
                output[code_index] = byte * 84 + block + 2
            begin_block()

    output[code_index] = block + 2
    return bytes(output)


def encode_frame(data):
    encoded = bytearray(cobs_encode(data))

    for i in range(len(encoded)):
        encoded[i] ^= 0x03

    encoded.append(0x02)
    return bytes(encoded)


def cobs_decode(data):
    if not data:
        raise ValueError("Trama COBS vacía")

    output = bytearray()

    def unescape(code):
        if code == 255:
            return None, 85

        value, block = divmod(code - 2, 84)

        if block == 0:
            block = 84
            value -= 1

        return value, block

    value, block = unescape(data[0])

    for byte in data[1:]:
        block -= 1

        if block > 0:
            output.append(byte)
            continue

        if value is not None:
            output.append(value)

        value, block = unescape(byte)

    return bytes(output)


def decode_frame(frame):
    if frame.startswith(b"\x01"):
        frame = frame[1:]

    if not frame.endswith(b"\x02"):
        raise ValueError("Trama sin delimitador final")

    encoded = bytes(b ^ 0x03 for b in frame[:-1])
    return cobs_decode(encoded)


def mostrar_info(data):
    if not data:
        return

    print("\nMensaje decodificado:", data.hex(" "))

    if data[0] == 0x01:
        formato = "<BBBHBBHHHHH"

        if len(data) < struct.calcsize(formato):
            print("InfoResponse incompleto.")
            return

        valores = struct.unpack_from(formato, data)

        (
            tipo,
            rpc_major,
            rpc_minor,
            rpc_build,
            fw_major,
            fw_minor,
            fw_build,
            max_packet,
            max_message,
            max_chunk,
            product_group
        ) = valores

        print("\n========== INFORMACIÓN DEL HUB ==========")
        print(f"RPC: {rpc_major}.{rpc_minor} build {rpc_build}")
        print(f"Firmware: {fw_major}.{fw_minor} build {fw_build}")
        print("Máximo paquete:", max_packet)
        print("Máximo mensaje:", max_message)
        print("Máximo fragmento:", max_chunk)
        print("Grupo de producto:", product_group)
        print("=========================================")

    else:
        print("Tipo de mensaje recibido:", hex(data[0]))


def recibir_datos(sender, data):
    global buffer_rx

    print("\nNotificación BLE:", data.hex(" "))
    buffer_rx.extend(data)

    while 0x02 in buffer_rx:
        posicion = buffer_rx.index(0x02)

        frame = bytes(buffer_rx[:posicion + 1])
        del buffer_rx[:posicion + 1]

        if not frame:
            continue

        try:
            decoded = decode_frame(frame)
            mostrar_info(decoded)
        except Exception as error:
            print("Error decodificando trama:", error)
            print("Trama:", frame.hex(" "))


async def main():
    print("Buscando SPIKE MARK1...")

    device = await BleakScanner.find_device_by_address(
        MAC,
        timeout=15
    )

    if device is None:
        print("Hub no encontrado.")
        return

    async with BleakClient(device, timeout=15) as client:
        print("Conectado:", client.is_connected)

        await client.start_notify(TX, recibir_datos)

        print("Notificaciones activadas.")

        await asyncio.sleep(0.5)

        solicitud = encode_frame(bytes([0x00]))

        print("Enviando InfoRequest:", solicitud.hex(" "))

        await client.write_gatt_char(
            RX,
            solicitud,
            response=False
        )

        print("Esperando respuesta...")

        await asyncio.sleep(8)

        await client.stop_notify(TX)

    print("\nPrueba terminada.")


if __name__ == "__main__":
    asyncio.run(main())
