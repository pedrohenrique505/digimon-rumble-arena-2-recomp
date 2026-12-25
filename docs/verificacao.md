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

## Fontes da verdade

| O que | Oráculo |
| --- | --- |
| Instruções inteiras | Unicorn (MIPS64) |
| `add/sub/mul/div/sqrt/rsqrt.s` | PS2 real ([ps2autotests](https://github.com/unknownbrackets/ps2autotests), vetores que acompanham o PS2Recomp) |
| `abs/neg/cvt.w/max/min.s` | PCSX2 ([FPU.cpp](https://github.com/PCSX2/pcsx2/blob/master/pcsx2/FPU.cpp)), gravado em `tests/isa/fpu.oracle.jsonl` |
| Estado do jogo | PCSX2 lendo `EEmem` |

O PCSX2 não serve de oráculo para as seis primeiras operações de FPU: ele satura em `0x7f7fffff`, e o hardware vai até `0x7fffffff`.

## Fora da cobertura

- Inteiras: MMI, `mult`/`div` do pipeline 1, escrita de `mult` em `rd`, divisão por zero, loads, stores e desvios. O Unicorn não implementa as extensões do R5900.
- FPU: comparações, conversão de inteiro e operações com acumulador (`adda`, `madd` etc.).
- VU0 e VU1.

## Comparação por quadro

`tools/oracle/trace_gdb.py` põe um watchpoint de hardware no contador de quadros (`0x538930`) e registra hashes das seções marcadas em `docs/ram-map.json`. No PCSX2 o fastmem fica desligado, para que as escritas passem pelo endereço de `EEmem`.

O gdb às vezes perde um incremento. A comparação alinha as amostras pelo número do quadro e exige em comum 90% dos quadros pedidos.

O recompilado roda em `.cache/oracle/game`, com links para `game/` e memory card vazio. Os saves em `game/mc0` não são tocados.

Só RAM é comparada; registradores ficam de fora. Não há entrada de controle, então o trecho coberto é o boot.
