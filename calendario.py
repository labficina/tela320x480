"""Mostra o calendário do mês na telinha USB de 3.5" (UsbMonitor, 320x480).

Uso:
  python calendario.py                  desenha e continua ligado, atualizando na virada do dia
  python calendario.py --uma-vez        desenha e sai (a imagem fica na tela)
  python calendario.py --previa x.png   só salva a imagem, sem usar a telinha
Opções: --orientacao retrato|retrato-invertido|paisagem|paisagem-invertida
        --brilho 0..100
"""
import argparse
import calendar
import datetime as dt
import functools
import time

import numpy as np
import serial
from PIL import Image, ImageDraw, ImageFont
from serial.tools.list_ports import comports

ORIENTACOES = {"retrato": 0, "retrato-invertido": 1, "paisagem": 2, "paisagem-invertida": 3}
MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho",
         "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
        "sexta-feira", "sábado", "domingo"]

FUNDO, TEXTO, FRACO = (14, 17, 24), (240, 242, 246), (130, 138, 155)
DESTAQUE, DOMINGO = (255, 140, 40), (255, 105, 105)

CMD_BRILHO, CMD_ORIENTACAO, CMD_IMAGEM = 110, 121, 197


@functools.lru_cache(maxsize=None)
def fonte(tam, negrito=False):
    return ImageFont.truetype("segoeuib.ttf" if negrito else "segoeui.ttf", tam)


def desenhar(hoje, largura, altura, raio=19):
    img = Image.new("RGB", (largura, altura), FUNDO)
    d = ImageDraw.Draw(img)
    paisagem = largura > altura

    if paisagem:
        # data grande à esquerda, mês à direita
        cx = 80
        d.text((cx, 62), DIAS[hoje.weekday()], font=fonte(20), fill=FRACO, anchor="mm")
        d.text((cx, 140), str(hoje.day), font=fonte(110, True), fill=DESTAQUE, anchor="mm")
        d.text((cx, 224), MESES[hoje.month - 1], font=fonte(24, True), fill=TEXTO, anchor="mm")
        d.text((cx, 256), str(hoje.year), font=fonte(20), fill=FRACO, anchor="mm")
        x0, y0, larg_grade, alt_linha = 164, 34, 306, 42
    else:
        d.text((largura // 2, 28), DIAS[hoje.weekday()], font=fonte(22), fill=FRACO, anchor="mm")
        d.text((largura // 2, 92), str(hoje.day), font=fonte(96, True), fill=DESTAQUE, anchor="mm")
        d.text((largura // 2, 160), f"{MESES[hoje.month - 1]} {hoje.year}",
               font=fonte(24, True), fill=TEXTO, anchor="mm")
        x0, y0, larg_grade, alt_linha = 8, 205, 304, 42

    col = larg_grade / 7
    for i, letra in enumerate("DSTQQSS"):
        d.text((x0 + col * (i + 0.5), y0), letra, font=fonte(17, True),
               fill=DOMINGO if i == 0 else FRACO, anchor="mm")

    semanas = calendar.Calendar(firstweekday=6).monthdayscalendar(hoje.year, hoje.month)
    for s, semana in enumerate(semanas):
        for i, dia in enumerate(semana):
            if not dia:
                continue
            x, y = x0 + col * (i + 0.5), y0 + 38 + s * alt_linha
            cor, negrito = (DOMINGO if i == 0 else TEXTO), False
            if dia == hoje.day:
                d.ellipse((x - raio, y - raio, x + raio, y + raio), fill=DESTAQUE)
                cor, negrito = FUNDO, True
            d.text((x, y), str(dia), font=fonte(20, negrito), fill=cor, anchor="mm")
    return img


def achar_porta():
    for p in comports():
        if p.vid == 0x1A86 and p.pid == 0x5722:
            return p.device
    raise RuntimeError("Telinha não encontrada. Confira o cabo USB.")


def comando(cmd, x=0, y=0, ex=0, ey=0):
    return bytes([x >> 2, ((x & 3) << 6) + (y >> 4), ((y & 15) << 4) + (ex >> 6),
                  ((ex & 63) << 2) + (ey >> 8), ey & 255, cmd])


def enviar(img, orientacao, brilho):
    a = np.asarray(img).astype(np.uint16)
    pixels = ((a[..., 0] >> 3) << 11 | (a[..., 1] >> 2) << 5 | a[..., 2] >> 3).astype("<u2").tobytes()
    w, h = img.size
    with serial.Serial(achar_porta(), 115200, timeout=1, write_timeout=10, rtscts=True) as s:
        # pergunta o modelo: só a versão de 3.5" (01 x6) ou a que não responde usa 320x480
        s.write(bytes([69] * 6))
        resposta = s.read(6)
        s.reset_input_buffer()
        if resposta not in (b"", bytes([1] * 6)):
            raise SystemExit(f"Modelo de tela inesperado: {resposta.hex()}")
        s.write(comando(CMD_ORIENTACAO) + bytes([orientacao + 100, w >> 8, w & 255, h >> 8, h & 255])
                + bytes(5))
        s.write(comando(CMD_BRILHO, x=int(255 - brilho / 100 * 255)))
        s.write(comando(CMD_IMAGEM, 0, 0, w - 1, h - 1))
        for i in range(0, len(pixels), w * 8):
            s.write(pixels[i:i + w * 8])
        s.flush()
        time.sleep(0.3)
        return s.port, resposta.hex()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--orientacao", choices=ORIENTACOES, default="paisagem")
    p.add_argument("--brilho", type=int, choices=range(101), default=50, metavar="0..100")
    p.add_argument("--uma-vez", action="store_true")
    p.add_argument("--previa")
    a = p.parse_args()
    tamanho = (480, 320) if a.orientacao.startswith("paisagem") else (320, 480)

    if a.previa:
        desenhar(dt.date.today(), *tamanho).save(a.previa)
        return
    if a.uma_vez:
        print("Enviado:", *enviar(desenhar(dt.date.today(), *tamanho), ORIENTACOES[a.orientacao], a.brilho))
        return

    # Redesenha na virada do dia, quando a telinha é religada, quando o PC volta
    # da suspensão e a cada 30 min (caso ela tenha perdido a imagem).
    mostrado, ultimo_envio, ultima_volta = None, 0.0, time.time()
    while True:
        agora, hoje = time.time(), dt.date.today()
        if agora - ultima_volta > 90:
            mostrado = None
        ultima_volta = agora
        try:
            achar_porta()
            if hoje != mostrado or agora - ultimo_envio > 1800:
                info = enviar(desenhar(hoje, *tamanho), ORIENTACOES[a.orientacao], a.brilho)
                mostrado, ultimo_envio = hoje, agora
                print(hoje, "enviado:", *info, flush=True)
        except (serial.SerialException, RuntimeError) as e:
            mostrado = None
            print("Tentando de novo em 20 s:", e, flush=True)
        time.sleep(20)


if __name__ == "__main__":
    main()
