# Verificação diferencial contra oráculos independentes

## Feito

- Patches 0030 e 0032 corrigidos; `apply_upstream_patches.sh` pode rodar de novo sem falhar.
- Build sem contração de ponto flutuante e sem strict aliasing.
- Patch 0038: `CVT.W.S` trunca e satura; `MAX.S`/`MIN.S` comparam padrões de bits.
- `make check` e `make oracle` (ver `docs/verificacao.md`).

## Resultados

- Inteiras: 37 instruções em 96 codificações, 66.726 casos, nenhuma divergência.
- FPU: 3.479 casos; restam 10 linhas de arredondamento e 1 de operando denormal, já documentadas no upstream.
- PCSX2 contra PCSX2: duas capturas de 300 quadros idênticas.
- Recompilado contra recompilado: duas capturas de 300 quadros idênticas.
- Recompilado contra PCSX2: diverge no quadro 1.

## Causas no quadro 1

- Arredondamento: `0x544044` é `c3866666` no PCSX2 e `c3866667` no recompilado.
- `argv`: falta `cdrom0:\SLUS_210.67;1` em `0x53a5c4`.
- Objetos do kernel emulado em alto nível (ponteiros `8001xxxx`).
- Outras diferenças em `.bss` ainda sem classificação (por exemplo, a partir de `0x5643f8`).

## Próximos passos

1. Truncamento na FPU. Ligar o modo de truncar na thread inteira (`MXCSR |= 0xE040`) foi testado nos vetores: resolve o caso denormal, mas cria 15 falhas em `add/sub/div/sqrt/rsqrt`. É preciso truncar só `add/sub/mul` no caminho rápido e manter as demais no modo atual, em `ps2_runtime_macros.h`.
2. Passar `argv` no boot.
3. Classificar o restante e excluir da comparação apenas o que for do kernel.
4. Gravar entrada de controle nos dois lados para cobrir menu e partida.
