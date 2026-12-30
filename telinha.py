"""Rodízio na telinha USB de 3.5": calendário, hora com temperatura e cidade, logo animada e GIFs.

Todo .gif colocado na pasta gifs entra no rodízio (um por volta).
As opções ficam em config.json e valem poucos segundos depois de salvar.
A temperatura vem do serviço gratuito Open-Meteo, consultado a cada 10 minutos.

  python telinha.py                 roda sem parar
  python telinha.py --segundos 40   roda por esse tempo e mostra as medições
"""
import argparse
import bisect
import ctypes
import datetime as dt
import json
import math
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import serial
from PIL import Image, ImageDraw, ImageSequence

import calendario as cal

PASTA = Path(__file__).parent
L, A, BLOCO = 480, 320, 16
PADRAO = {"cidade": "", "segundos_calendario": 5, "segundos_relogio": 5,
          "segundos_logo": 8, "segundos_gif": 6, "brilho": 50, "girar_180": False}


def registrar(*partes):
    """Anota em telinha.log (no máximo uns 200 KB), já que o rodízio roda sem janela."""
    linha = f"{dt.datetime.now():%d/%m %H:%M:%S} " + " ".join(map(str, partes))
    try:
        print(linha, flush=True)
        arq = PASTA / "telinha.log"
        if arq.exists() and arq.stat().st_size > 200_000:
            arq.write_text(arq.read_text(encoding="utf-8")[-50_000:], encoding="utf-8")
        with arq.open("a", encoding="utf-8") as f:
            f.write(linha + "\n")
    except (OSError, AttributeError):
        pass


class Suspensao:
    """Pede ao Windows para avisar antes de suspender.

    Se o PC dorme no meio de um envio, a telinha trava e só volta tirando o cabo.
    O Windows espera a função abaixo terminar (até uns 2 s) antes de dormir.
    """

    def __init__(self):
        self.dormindo = threading.Event()
        self.porta_livre = threading.Event()
        self.porta_livre.set()
        tipo = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p)

        class Parametros(ctypes.Structure):
            _fields_ = [("funcao", tipo), ("contexto", ctypes.c_void_p)]

        # guardados no objeto: o Windows continua usando esses ponteiros
        self._params = Parametros(tipo(self.aviso), None)
        self._registro = ctypes.c_void_p()
        erro = ctypes.windll.powrprof.PowerRegisterSuspendResumeNotification(
            2, ctypes.byref(self._params), ctypes.byref(self._registro))
        if erro:
            registrar("Sem aviso de suspensão, erro", erro)

    def aviso(self, _contexto, evento, _dados):
        if evento == 4:  # vai suspender
            self.dormindo.set()
            self.porta_livre.wait(1.8)
        elif evento in (7, 18):  # voltou
            self.dormindo.clear()
        return 0


def ler_config(anterior):
    try:
        return {**PADRAO, **json.loads((PASTA / "config.json").read_text(encoding="utf-8-sig"))}
    except (OSError, ValueError) as e:
        print("config.json com problema, mantendo o anterior:", e, flush=True)
        return anterior


class Clima(threading.Thread):
    """Busca a temperatura em segundo plano para nunca travar a animação."""

    def __init__(self):
        super().__init__(daemon=True)
        self.cidade, self.dados, self.acordar = "", None, threading.Event()

    def definir(self, cidade):
        if cidade != self.cidade:
            self.cidade, self.dados = cidade, None
            self.acordar.set()

    @staticmethod
    def _json(url, **params):
        with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(params), timeout=15) as r:
            return json.load(r)

    def buscar(self, cidade):
        # aceita "Cidade" ou "Cidade, Estado"
        nome, _, estado = (p.strip() for p in cidade.partition(","))
        achados = self._json("https://geocoding-api.open-meteo.com/v1/search",
                             name=nome, count=20, language="pt").get("results", [])
        if estado:
            achados = [r for r in achados if r.get("admin1", "").lower() == estado.lower()]
        achados.sort(key=lambda r: r.get("country_code") != "BR")
        if not achados:
            raise ValueError(f"cidade não encontrada: {cidade}")
        c = achados[0]
        atual = self._json("https://api.open-meteo.com/v1/forecast", latitude=c["latitude"],
                           longitude=c["longitude"], current="temperature_2m")["current"]
        return {"nome": c["name"], "graus": round(atual["temperature_2m"]), "hora": time.time()}

    def run(self):
        while True:
            self.acordar.clear()
            cidade, espera = self.cidade, 600
            if cidade:
                try:
                    dados = self.buscar(cidade)
                    if cidade == self.cidade:
                        self.dados = dados
                except Exception as e:
                    registrar("Clima:", e)
                    espera = 60
                    if self.dados and time.time() - self.dados["hora"] > 3600:
                        self.dados = None  # não mostra temperatura velha
            self.acordar.wait(espera)


def para_565(img):
    a = np.asarray(img).astype(np.uint16)
    return (a[..., 0] >> 3) << 11 | (a[..., 1] >> 2) << 5 | a[..., 2] >> 3


def quadro_calendario(t):
    # o destaque do dia pulsa
    return para_565(cal.desenhar(dt.date.today(), L, A, raio=18 + round(2 * math.sin(t * 4))))


def quadro_relogio(clima, cidade):
    img = Image.new("RGB", (L, A), cal.FUNDO)
    d = ImageDraw.Draw(img)
    agora = dt.datetime.now()
    d.text((L // 2 - 34, 100), agora.strftime("%H:%M"), font=cal.fonte(120, True),
           fill=cal.TEXTO, anchor="mm")
    d.text((L - 72, 128), agora.strftime("%S"), font=cal.fonte(44, True), fill=cal.DESTAQUE, anchor="mm")
    # barra dos segundos
    d.rounded_rectangle((40, 188, 440, 194), 3, fill=(40, 46, 60))
    d.rounded_rectangle((40, 188, 46 + int(394 * agora.second / 59), 194), 3, fill=cal.DESTAQUE)
    if clima:
        d.text((40, 252), f"{clima['graus']}°C", font=cal.fonte(60, True), fill=cal.DESTAQUE, anchor="lm")
        nome, tam = clima["nome"], 32
    else:
        nome, tam = (cidade or f"{cal.DIAS[agora.weekday()]}, {agora:%d/%m}"), 32
    limite = 215 if clima else 400
    while cal.fonte(tam).getlength(nome) > limite and tam > 14:
        tam -= 1
    d.text((440, 254) if clima else (L // 2, 254), nome, font=cal.fonte(tam), fill=cal.TEXTO,
           anchor="rm" if clima else "mm")
    return para_565(img)


def blocos_mudados(a, b):
    return (a != b).reshape(A // BLOCO, BLOCO, L // BLOCO, BLOCO).any(axis=(1, 3))


def carregar_gif(caminho):
    """Devolve (quadros, instante final de cada quadro em segundos)."""
    with Image.open(caminho) as g:
        passo = math.ceil(getattr(g, "n_frames", 1) / 150)  # limita a memória
        imagens, fins, fim = [], [], 0.0
        for i, q in enumerate(ImageSequence.Iterator(g)):
            fim += max(q.info.get("duration", 100), 20) / 1000
            if i % passo == 0:
                imagens.append(q.convert("RGBA"))
                fins.append(fim)
            else:
                fins[-1] = fim

    def montar(fator):
        saida = []
        for im in imagens:
            e = min(L / im.width, A / im.height) * fator
            im = im.resize((max(1, round(im.width * e)), max(1, round(im.height * e))), Image.LANCZOS)
            base = Image.new("RGB", (L, A), cal.FUNDO)
            base.paste(im, ((L - im.width) // 2, (A - im.height) // 2), im)
            saida.append(para_565(base))
        return saida

    quadros = montar(1)
    if len(quadros) > 1:
        # GIF em que a imagem toda se mexe não cabe no USB: diminui para ganhar fluidez
        media = np.mean([blocos_mudados(x, y).mean() for x, y in zip(quadros, quadros[1:])])
        if media > 0.17:
            quadros = montar(max(0.6, math.sqrt(0.17 / media)))
    return quadros, fins


class Tela:
    """Envia só os pedaços que mudaram: a tela cheia leva 1,2 s, um pedaço leva milésimos."""

    def __init__(self, girar, brilho):
        self.s = serial.Serial(cal.achar_porta(), 115200, timeout=1, write_timeout=3, rtscts=True)
        try:
            self.s.write(bytes([69] * 6))
            resposta = self.s.read(6)
            self.s.reset_input_buffer()
            if resposta not in (b"", bytes([1] * 6)):
                raise RuntimeError(f"modelo de tela inesperado: {resposta.hex()}")
            self.s.write(cal.comando(cal.CMD_ORIENTACAO)
                         + bytes([103 if girar else 102, L >> 8, L & 255, A >> 8, A & 255]) + bytes(5))
            self.brilho(brilho)
        except BaseException:
            self.s.close()
            raise
        self.atual, self.enviados = None, 0

    def brilho(self, valor):
        valor = min(100, max(0, valor))
        self.s.write(cal.comando(cal.CMD_BRILHO, x=int(255 - valor / 100 * 255)))

    def _bloco(self, q, x0, y0, x1, y1):
        dados = q[y0:y1, x0:x1].astype("<u2").tobytes()
        self.s.write(cal.comando(cal.CMD_IMAGEM, x0, y0, x1 - 1, y1 - 1))
        for i in range(0, len(dados), L * 8):
            self.s.write(dados[i:i + L * 8])
        self.enviados += len(dados)

    def mostrar(self, q):
        if self.atual is None:
            self._bloco(q, 0, 0, L, A)
        else:
            mudou = blocos_mudados(q, self.atual)
            for lin in range(A // BLOCO):
                col = 0
                while col < L // BLOCO:
                    if not mudou[lin, col]:
                        col += 1
                        continue
                    ini = col
                    while col < L // BLOCO and mudou[lin, col]:
                        col += 1
                    self._bloco(q, ini * BLOCO, lin * BLOCO, col * BLOCO, (lin + 1) * BLOCO)
        limite = time.monotonic() + 3
        while self.s.out_waiting:  # o flush() da biblioteca esperaria para sempre
            if time.monotonic() > limite:
                raise serial.SerialTimeoutException("a tela parou de receber")
            time.sleep(0.005)
        self.atual = q.copy()


def rodar(limite=None):
    inicio, conf = time.monotonic(), dict(PADRAO)
    clima = Clima()
    clima.start()
    with np.load(PASTA / "logo.npz") as z:
        logo, fps = z["quadros"], int(z["fps"])
    tela, cena, medidas = None, 0, {}
    nomes = ("calendario", "relogio", "logo", "gif")
    gifs, vez_gif = {}, 0
    ultimo_completo = 0.0
    energia, falhas = Suspensao(), 0

    def fechar():
        nonlocal tela
        try:
            if tela:
                tela.s.close()
        finally:
            tela = None
            energia.porta_livre.set()

    while limite is None or time.monotonic() - inicio < limite:
        nova = ler_config(conf)
        if tela and nova["girar_180"] != conf["girar_180"]:
            fechar()
        brilho_mudou, conf = nova["brilho"] != conf["brilho"], nova
        clima.definir(conf["cidade"].strip())
        if nomes[cena] == "gif":
            achados = sorted((PASTA / "gifs").glob("*.gif"))
            gif = None
            if achados:
                arq = achados[vez_gif % len(achados)]
                vez_gif += 1
                try:
                    chave = (arq, arq.stat().st_mtime)
                    if chave not in gifs:
                        gifs = {chave: carregar_gif(arq)}  # guarda só o último
                    gif = gifs[chave]
                except Exception as e:
                    registrar("GIF com problema:", arq.name, e)
            if not gif:
                cena = 0
        if energia.dormindo.is_set():
            fechar()
            registrar("PC suspendendo, envio parado")
            while energia.dormindo.is_set():
                time.sleep(0.5)
            time.sleep(3)  # dá tempo de o USB voltar
            registrar("PC voltou")
            continue
        try:
            if tela and brilho_mudou:
                tela.brilho(conf["brilho"])
            if tela is None:
                energia.porta_livre.clear()
                tela = Tela(conf["girar_180"], conf["brilho"])
                ultimo_completo = time.time()
                registrar("Telinha conectada")
            elif time.time() - ultimo_completo > 1800:
                tela.atual, ultimo_completo = None, time.time()  # redesenho completo de garantia
            nome, comeco, quadros, bytes_antes = nomes[cena], time.monotonic(), 0, tela.enviados
            antes = time.time()
            while (t := time.monotonic() - comeco) < conf["segundos_" + nome]:
                if energia.dormindo.is_set():
                    break
                if time.time() - antes > 60:  # o PC voltou da suspensão
                    tela.atual = None
                antes = time.time()
                if nome == "calendario":
                    q = quadro_calendario(t)
                elif nome == "relogio":
                    q = quadro_relogio(clima.dados, conf["cidade"].strip())
                elif nome == "gif":
                    q = gif[0][min(bisect.bisect_right(gif[1], t % gif[1][-1]), len(gif[0]) - 1)]
                else:
                    q = logo[min(int(t * fps), len(logo) - 1)]
                tela.mostrar(q)
                quadros, falhas = quadros + 1, 0
                gasto = time.monotonic() - comeco - t
                time.sleep(max(0.005, 1 / (fps if nome in ("logo", "gif") else 10) - gasto))
            medidas.setdefault(nome, []).append(
                (round(quadros / (time.monotonic() - comeco), 1), (tela.enviados - bytes_antes) // 1024))
            cena = (cena + 1) % len(nomes)
        except (serial.SerialException, OSError, RuntimeError) as e:
            fechar()
            falhas += 1
            if falhas in (1, 5) or falhas % 360 == 0:
                registrar("Telinha não responde, tentando a cada 10 s:", e)
            if falhas == 5:
                registrar("Se continuar assim, tire o cabo USB da telinha, espere 5 s e ponha de volta")
            time.sleep(10)
    fechar()
    return medidas


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--segundos", type=float)
    a = p.parse_args()
    m = rodar(a.segundos)
    print("cena: (quadros por segundo, KB enviados)", m)
