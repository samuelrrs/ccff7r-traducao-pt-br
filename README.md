# Tradução PT-BR — Crisis Core: Final Fantasy VII Reunion (PS5, PPSA07809)

**Não inclui o jogo.** Só o `CCFF7R_PS5_PTBR.patch` (os textos que mudam) e o instalador.

## Screenshots

![Diálogo](screenshots/01-dialogo.jpg)
![Controles de batalha](screenshots/02-controles.jpg)

## O que é traduzido

Entram nos paks `pakchunk1-ps5.pak` e `pakchunk2-ps5.pak`:

- os scripts
- os índices que apontam para esse texto
- os textos de `system.bin`

Os arquivos de movimento ficam como estão no dump.
Vozes, música e os outros paks não são alterados. O idioma do jogo continua o inglês:
o português entra no lugar desse texto.

## Requisitos

- Dump `PPSA07809-app0` com `ccff7r\content\paks\pakchunk1-ps5.pak`, `pakchunk2-ps5.pak` e `ampr_emu.index`.
- Cerca de 700 MB livres. O instalador guarda uma cópia dos dois paks originais enquanto a tradução estiver instalada.

## Como instalar

Baixe o zip da release e extraia. Mantenha juntos `aplicar_traducao.exe` e `CCFF7R_PS5_PTBR.patch`.

Dois cliques em `aplicar_traducao.exe` e escolha a pasta do jogo, ou arraste a pasta do jogo em cima do `.exe`.

O instalador confere os paks antes de alterar qualquer coisa. Se o dump for de outra versão ou esses dois paks tiverem outro mod, nada é modificado.

## Como remover

Rode o instalador de novo na mesma pasta. Ele detecta a tradução e oferece remover, devolvendo os dois paks e os tamanhos no `ampr_emu.index`.

## Gerar o executável

O `.exe` é este `aplicar_traducao.py` empacotado com PyInstaller:

```bat
pyinstaller --onefile --console --hidden-import tkinter --hidden-import tkinter.filedialog --name aplicar_traducao aplicar_traducao.py
```

Para refazer o patch, com o dump original e os arquivos em `work\`:

```bat
set CCFF7R_DUMP=C:\caminho\do\dump
python ferramentas\gerar_patch.py
```
