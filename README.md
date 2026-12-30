# Tela USB 3.5" (320x480)

Programa em Python que transforma uma telinha USB de 3,5 polegadas, daquelas que mostram a temperatura do PC, em um painel com:

1. **Calendário** do mês, com o dia de hoje em destaque
2. **Relógio** com a temperatura da sua cidade
3. **Logo animada**
4. **GIFs** que você escolher

| Calendário | Relógio e clima | Logo |
|---|---|---|
| ![Calendário](imagens/calendario.png) | ![Relógio](imagens/relogio.png) | ![Logo](imagens/logo.png) |

## O que precisa

- Windows (o programa usa a fonte Segoe UI)
- Python 3
- Tela USB de 3,5" e 320x480 que aparece no PC como VID `1A86` e PID `5722`

## Como usar

```
pip install -r requirements.txt
python telinha.py
```

Feche antes o programa que veio com a tela, porque só um pode usar a porta USB por vez.

## Ajustes

Edite o `config.json`. As mudanças valem poucos segundos depois de salvar.

| Opção | Para que serve |
|---|---|
| `cidade` | Cidade do clima, como `"São Paulo, São Paulo"` (cidade, estado) |
| `segundos_calendario`, `segundos_relogio`, `segundos_logo`, `segundos_gif` | Tempo de cada parte |
| `brilho` | De 0 a 100 |
| `girar_180` | `true` se a imagem estiver de cabeça para baixo |

**GIFs:** coloque os arquivos `.gif` na pasta `gifs`. Se ela não tiver nenhum, essa parte é pulada.

**Sua logo:** instale o OpenCV (`pip install opencv-python`) e rode `python preparar_logo.py video_da_logo.mp4`. O recorte foi feito para um vídeo de 1920x1080; ajuste os números no arquivo se o seu for diferente.

## Como funciona

O PC desenha cada imagem com o Pillow, converte para RGB565 (2 bytes por ponto) e envia pela porta serial USB. A tela cheia leva cerca de 1,2 s para enviar, então o programa manda só os blocos de 16x16 que mudaram. Nada é gravado na tela.

O clima vem do [Open-Meteo](https://open-meteo.com), sem precisar de chave.

## Se a tela travar

Se o PC suspender no meio do envio de uma imagem, a tela para de responder. Por isso o programa pede ao Windows para ser avisado, solta a tela antes da suspensão e reconecta alguns segundos depois que o PC volta. O que acontece com a conexão fica anotado em `telinha.log`.

Se mesmo assim ela parar, tire o cabo USB, espere 5 segundos e ponha de volta. O programa reconecta sozinho.
