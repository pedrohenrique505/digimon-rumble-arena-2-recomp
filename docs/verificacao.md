# Verificação de fidelidade

## Comandos

```bash
make -j4 check                               # hashes, linter de desvio, testes de instrução
DRA2_ISO=... DRA2_BIOS=... make oracle       # compara o recompilado com o PCSX2, quadro a quadro
python3 tools/oracle/lockstep.py --frames 5 --dump 1   # palavras diferentes no quadro 1
python3 tools/audit/check_no_drift.py --stamp          # depois de regenerar generated/
python3 tests/isa/fpu.py --record --bios ...           # regrava a referência do PCSX2
```

Requisitos: `tools/requirements.txt` em `.cache/venv` (`uv venv .cache/venv && VIRTUAL_ENV=$PWD/.cache/venv uv pip install -r tools/requirements.txt`), gdb, Xvfb, PCSX2 em AppImage e um BIOS de PS2.

## CI local

`make hooks` instala o `pre-push` de `tools/hooks/`. A cada `git push` ele roda:

- `make ci`: arquivos proibidos no git, sintaxe dos scripts, série de patches aplicada e `make check`;
- `make ci-full`, se o push muda `runtime/`, `patches/`, `CMakeLists.txt`, `tools/oracle/` ou `docs/ram-map.json`: também compila e roda `make oracle`.

Os caminhos da ISO e do BIOS ficam em `local.mk`, fora do git:

```make
DRA2_ISO ?= /caminho/disco.iso
DRA2_BIOS ?= /caminho/bios.bin
```

O hook testa a árvore de trabalho, por isso recusa o push com alterações sem commit. `git push --no-verify` pula o CI.

## Fontes da verdade

| O que | Oráculo |
| --- | --- |
| Instruções inteiras | Unicorn (MIPS64) |
| `add/sub/mul/div/sqrt/rsqrt.s` | PS2 real ([ps2autotests](https://github.com/unknownbrackets/ps2autotests), vetores que acompanham o PS2Recomp) |
| `abs/neg/cvt.w/max/min.s` | Interpretador do PCSX2 ([FPU.cpp](https://github.com/PCSX2/pcsx2/blob/master/pcsx2/FPU.cpp)), gravado em `tests/isa/fpu.oracle.jsonl` |
| Truncamento de `add/sub/mul.s`, `cvt.s.w` e `vadd/vsub/vmul` | Recompilador do PCSX2 ([iFPU.cpp](https://github.com/PCSX2/pcsx2/blob/master/pcsx2/x86/iFPU.cpp)), só com resultados na faixa normal |
| Estado do jogo | PCSX2 lendo `EEmem` |

O PCSX2 não serve de oráculo para as seis primeiras operações de FPU: ele satura em `0x7f7fffff`, e o hardware vai até `0x7fffffff`.

## Fora da cobertura

- Inteiras: MMI, `mult`/`div` do pipeline 1, escrita de `mult` em `rd`, divisão por zero, loads, stores e desvios. O Unicorn não implementa as extensões do R5900.
- FPU: comparações e operações com acumulador (`adda`, `madd` etc.).
- VU0, fora `vadd/vsub/vmul`, e VU1.

## Comparação por quadro

`tools/oracle/trace_gdb.py` põe um watchpoint de hardware no contador de quadros (`0x538930`) e registra hashes das seções marcadas em `docs/ram-map.json`. No PCSX2 o fastmem fica desligado, para que as escritas passem pelo endereço de `EEmem`.

O gdb às vezes perde um evento. O PCSX2 roda duas vezes em paralelo e as capturas são unidas; a comparação alinha pelo número do quadro e exige em comum 90% dos quadros pedidos.

### Entradas gravadas

O que depende do tempo do hardware é gravado no PCSX2 e reproduzido no recompilado por `runtime/overrides/dra2_replay.cpp`. Sem as variáveis de ambiente, nada disso é instalado.

| Entrada | Variável | Origem |
| --- | --- | --- |
| COP0 `Count` (semente do RNG, tempo de quadro) | `DRA2_COUNT_REPLAY` | escrita em `0x5398d8`, por quadro e PC |
| Fim de cada leitura de disco | `DRA2_DISC_REPLAY` | tratador `0x3ea170` |
| Controle 1 | `DRA2_PAD_FRAMES` | roteiro `quadro botões_hex`, aplicado nos dois lados |

`make oracle FRAMES=709 PAD=tools/scenarios/oraculo-titulo.txt` usa um roteiro.

### O que a comparação tolera

- `excluded` em `docs/ram-map.json`: variáveis das bibliotecas Sony e do kernel, trocadas por HLE, e campos com ID de thread ou semáforo. Cada faixa tem o motivo.
- `settling`: a negociação inicial dos controles leva 71 quadros no PCSX2 e é imediata no HLE. As duas páginas têm de convergir até o quadro 90.
- Diferença que some em menos de 30 quadros é impressa como `passageira` e não reprova.

O recompilado roda em `.cache/oracle/game`, com links para `game/` e memory card vazio. Os saves em `game/mc0` não são tocados.

Só RAM global é comparada; registradores, pilha e heap ficam de fora.

O limite com controle é o quadro 710: o Start na tela de título consulta o memory card. O PCSX2 roda sem cartão, estado que o HLE não representa, e o tempo de resposta não é gravado.
