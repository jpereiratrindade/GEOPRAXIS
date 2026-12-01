# Relatório de implementação e testes — 01/12/2026

## Estado e preservação

Repositório GEOPRAXIS existente, branch `main`, base `875b323`. A árvore estava limpa no início. Os três testes anteriores passaram antes da implementação. Foi reutilizado o Toolbox `telado-lab`; instalou-se somente `python3-pyproj`, que estava ausente. Não houve otimização, recálculo de cenários, alteração dos scripts de planejamento ou dos arquivos em `dados/` e `resultados/`.

O pacote `GEOPRAXIS_CAMPO.zip` e o script de Downloads foram lidos como referências, sem alteração. Cópia local do pacote em `campo_local/referencia/`. Apenas o cabeçalho público de CRS/colunas foi incorporado como fixture; coordenadas e evidências do pacote não entram na CI ou no Git. Nenhum commit ou push foi realizado nesta entrega.

## Funcionalidades e diff

- `geopraxis/gnss/`: contrato ProMark, transformação/proveniência, adaptação de resultados/pacote, controles, revisão/liberação/revogação, superfícies, exportação/verificação, importação medida e reconstrução.
- `web/gnss.js`, HTML/CSS e rotas locais: seleção de execução/cenário/quadro/faixa/superfície, prévia, gate, exportação e download ZIP.
- `requirements.txt`, `web.sh`: dependência pyproj e verificação de ambiente.
- `tests/`: dados sintéticos, testes unitários, integração opcional privada e API web.
- `.github/workflows/tests.yml`: CI independente de dados privados, incluindo Python otimizado.
- `docs/gnss/` e README: operação, modelos deliberadamente incompletos, protocolo e limitações.

## Verificações concluídas

Com integração privada habilitada, **19 testes passaram**. Incluem:

- Cabeçalho byte a byte contra o pacote, ASCII sem BOM, CRLF, sem terminador final, 29 colunas, duplicação consistente de XYZ e metadados observacionais vazios.
- Transformação EPSG:32721 → EPSG:4674 com eixos XY; comparação por ID com GP15XY/GP18XY dentro de 1e-8 grau mais margem numérica.
- Linhas XYZ preliminares equivalentes às do protótipo por ID; cotejo com cotas de `quadros.csv` e repetibilidade dos CSVs.
- Contagens reais 18×18: 15 quadros, 75 vértices/centros, 7.935 células. 15×22: 18 quadros, 90 vértices/centros, 9.576 células.
- Dimensões métricas, centros geométricos, células dentro de polígonos, áreas residuais, conservação de áreas e volumes de origem; concordância do pacote com o planejamento existente.
- Rejeição de duplicatas, NaN, eixos trocados, coluna faltante, cenário inexistente/misturado, cotas divergentes, grade incompatível, CRS divergente e terreno NoData.
- Offsets positivos e negativos; viés/tendência/erro horizontal; bloqueio sem revisão, sem evidência aprovada e com datum incompatível.
- Conferência/liberação separadas, responsáveis distintos, vínculo à malha e às fontes, adulteração de histórico/manifesto/produtos, invalidação por mudança e revogação mesmo após perda de evidências.
- Decape/subleito sintéticos com espessuras documentadas; balanço geométrico e de massa; bloqueio por ausência de dados.
- Retorno medido sintético, rejeição de projeto como observação, diferenças positivas/negativas e reconstrução GeoTIFF sem extrapolação por quadro.
- API: catálogo, prévia, bloqueio operacional, exportação preliminar e download ZIP.
- Três testes anteriores do visualizador raster/vetor mantidos.

Sem o pacote privado, o teste de integração é ignorado explicitamente; os demais usam apenas dados sintéticos temporários. A execução com `python -O` também passou: as validações operacionais usam erros explícitos, não `assert`.

Teste de navegador Chromium/Playwright local: prévia de Q01 com 529 células; tentativa operacional sem histórico recusada; geração e download do ZIP com marcador PRELIMINAR; sem erros JavaScript; viewport móvel de 390 px sem transbordamento horizontal. Capturas temporárias em `/tmp/geopraxis-gnss-desktop.png` e `/tmp/geopraxis-gnss-mobile.png`, sem dados incorporados ao repositório. Sintaxe dos três scripts JS verificada com Node. `git diff --check` sem erros.

## Produtos locais de conferência

Exportações completas e verificadas:

- `campo_local/entrega/18x18_final_v1_PRELIMINAR/`
- `campo_local/entrega/15x22_final_v1_PRELIMINAR/`

Cada destino contém 362 CSVs: agregados opcionais, trabalhos por quadro e trabalhos por faixa, mais modelo de pontos, ficha, manifesto e hashes. Isso amplia o protótipo de 37 CSVs conjuntos com a subdivisão operacional por faixa; não altera os pontos de origem. Não copiar indiscriminadamente todos os arquivos para um SD de produção. Ambos permanecem **PRELIMINAR / NÃO EXECUTAR**.

Comandos principais executados:

```bash
toolbox run --container telado-lab python3 -m unittest discover -s tests -v
toolbox run --container telado-lab python3 -O -m unittest discover -s tests -p 'test_gnss*.py'
node --check web/app.js
node --check web/viewer.js
node --check web/gnss.js
python3 -m compileall -q geopraxis web_app.py
git diff --check
```

Os comandos de integração privada, geração e verificação estão reproduzidos em `OPERACAO.md`. A CI remota foi configurada; não foi executada no GitHub, pois não houve publicação.

## Limitações e próxima etapa de campo

Não existem no pacote controles independentes reais ou validação do datum vertical do DSM. Nenhum produto do telado foi LIBERADO. A evidência GP15XY valida leitura, seleção, navegação e cálculo vertical de corte em laboratório com Z=0 intencional; não demonstra implantação XYZ, aterro, acurácia ou capacidade de malhas grandes. Esses ensaios de aparelho e os controles RTK continuam pendentes.

A liberação registra identidade de responsáveis e hashes locais; não é autenticação multiusuário nem assinatura digital certificada. A revogação não apaga trabalhos de SDs já entregues. A verificação completa depende da disponibilidade dos caminhos de fontes e evidências. A transformação horizontal declara acurácia de operação de 1 m no ambiente atual, sem comprovação de acurácia centimétrica de campo.

Grades menores que a de origem não são recriadas. Corte/aterro de subsolo por médias de células são limites inferiores, explicitamente distintos dos volumes de origem e de orçamento executivo. Densidades e perdas não informadas produzem balanços de massa nulos. O leitor de retorno requer confirmação do contrato de Status FIXED e unidades HRMS/VRMS do aparelho real; nenhum arquivo medido real foi fornecido para essa validação. Reconstrução linear é limitada às medições qualificadas e não substitui levantamento contínuo ou fotogrametria. A integração externa com o Paralaxe fica por artefatos GeoTIFF, pois não há contrato de API nesse repositório.

Próxima etapa: executar o checklist de aparelho, levantar controles de ajuste e checagem no solo, justificar tolerâncias e incertezas, documentar georreferenciamento/terreno/solo/drenagem/acessos, conferir e liberar uma revisão específica. Depois, registrar o retorno medido real para validar o contrato do leitor e avaliar o executado.

## Adendo ALL/CM — v1.1.0, 01/12/2026

Implementados `--all`, `--movement` e `--movement-source`, além das opções equivalentes na interface. ALL mantém XYZ/MAL e trabalhos por quadro/faixa, sem combinar arranjos. A descrição mostra CT/AT/NV em cm e MISTA com base nos volumes da célula; a cota pontual vem da amostragem raster ou das colunas pontuais das tabelas recebidas, nunca da média de célula. Z continua sendo cota-alvo em metros. Fontes CM são conferidas contra IDs/geometria/cotas/áreas/volumes existentes e incorporadas aos hashes de entradas. Não se usa `CONFERENCIA_ANTIGA_NAO_CALIBRAR.csv` como calibração, nem se incorpora o bypass declaratório do protótipo.

**27 testes passaram**, com os dois pacotes privados habilitados, em Python normal e `python -O`. Incluem as novas verificações de ALL igual à concatenação por quadro, IDs únicos, 8.010/9.666 pontos, equivalência das descrições ao novo ZIP, hashes/repetibilidade, sinal CT/AT, MISTA, Z distinto de cm, falta de fonte pontual, filtros incompatíveis e bloqueio sem liberação. CI foi ampliada para também executar os testes de movimentação em modo otimizado; dados privados continuam opcionais.

Fluxo web real conferido em Chromium: ALL desativa seleção de quadro/faixa, prévia reconhece 8.010 pontos do 18×18, geração mantém alternativas individuais, sem erros JavaScript. `node --check web/gnss.js`, compilação Python e `git diff --check` passaram. Scripts de planejamento, `dados/` e `resultados/` permanecem inalterados.

Produtos gerados e verificados em `campo_local/entrega_cm/`:

- `18x18_ALL_v1_PRELIMINAR.zip`, com `GP18ALL.csv` (8.010 pontos).
- `15x22_ALL_v1_PRELIMINAR.zip`, com `GP15ALL.csv` (9.666 pontos).

Os destinos descompactados correspondentes também estão preservados. Fontes recebidas em `campo_local/referencia_cm/`, fora do Git. Não houve commit/push.

A capacidade e o desempenho de ALL no ProMark **não foram testados fisicamente**. O manifesto declara limite desconhecido e ausência de validação de hardware, com fallback por quadro/faixa. Nenhuma exportação do caso foi liberada para obra. Ajustes CM/MISTA são suportados nesta entrega para a superfície final; decape/subleito mantêm sua exportação anterior sem reutilizar classificações indevidas de volume. Alteração de fontes ou malha exige nova revisão. As instruções completas e o comando de geração estão no adendo de `OPERACAO.md`.

Integração completa executada:

```bash
toolbox run --container telado-lab env \
  GEOPRAXIS_FIELD_ZIP=/var/home/jpereiratrindade/Downloads/GEOPRAXIS_CAMPO.zip \
  GEOPRAXIS_CM_ZIP=/var/home/jpereiratrindade/Downloads/GEOPRAXIS_SD_CM_TODOS.zip \
  GEOPRAXIS_EXISTING_PLAN=resultados/telado_recorte_20261201_105118_305780/quadros \
  python3 -O -m unittest discover -s tests
```
