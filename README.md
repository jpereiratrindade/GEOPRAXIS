# GEOPRAXIS

Planejamento geométrico do terreno experimental: diagnóstico de relevo, distribuição de quadros em patamares e estimativas de corte, aterro e transferências. Interface local com identidade visual adaptada do MORFO / MÉTIS.

O primeiro projeto é o **telado**, com a imagem `dados/telado_recorte.tif`. GEOPRAXIS aceita outros GeoTIFFs de elevação.

## Obter o projeto

O repositório usa **Git LFS** para os GeoTIFFs, preservando os arquivos de dados e resultados completos. Instale Git e Git LFS no ambiente usado para clonar, e então:

```bash
git lfs install
git clone git@github.com:jpereiratrindade/GEOPRAXIS.git
cd GEOPRAXIS
git lfs pull
```

Remoto SSH: `git@github.com:jpereiratrindade/GEOPRAXIS.git`.

## Ambiente de execução

Python 3.10 ou superior, com NumPy, SciPy, Rasterio, Matplotlib, Affine, Flask, pyproj, PyShp e Shapely. No ambiente atual, essas dependências já estão disponíveis no Toolbox `telado-lab`.

A pasta local do projeto é:

```text
/run/media/jpereiratrindade/labeco10T/dev/python/GEOPRAXIS
```

O nome `telado-lab` identifica o container existente, não o sistema. Não é necessário recriar o container após renomear o projeto.

Para uma instalação independente, em um ambiente Python com suporte às dependências de geoprocessamento:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

## Interface web

Na pasta GEOPRAXIS:

```bash
toolbox run --container telado-lab bash web.sh
```

Abra **http://127.0.0.1:8086**. Mantenha o terminal aberto durante o processamento. O serviço escuta somente no computador local e não oferece autenticação multiusuário. Para outra porta:

```bash
toolbox run --container telado-lab bash web.sh --port 8087
```

Em um ambiente Python independente com as dependências instaladas, execute `bash web.sh` diretamente.

A interface permite:

- Selecionar uma imagem da pasta `dados/`; `telado_recorte.tif` aparece primeiro.
- Enviar outro GeoTIFF de até 1 GiB, preservando uma cópia com nome único, ou indicar um caminho local.
- Escolher os formatos dos quadros, o corredor, a largura da lâmina, a resolução e o intervalo angular da busca.
- Acompanhar uma execução, consultar o histórico, comparar cenários, visualizar mapas e baixar arquivos.
- Abrir o **Visualizador GIS** para sobrepor rasters/DSM GeoTIFF e vetores GeoJSON, controlar opacidade, ampliar, deslocar e consultar valores e atributos.

No Visualizador GIS, escolha camadas das entradas ou dos resultados, ou informe um caminho local. Para rasters, selecione a banda e a paleta antes de adicionar; para diferenças, combine a paleta vermelho–branco–azul com a escala simétrica em zero. A paleta altera apenas as cores, sem definir limites ou normalização. Vetores GeoJSON devem usar WGS84 (longitude/latitude); shapefiles são transformados pelo CRS declarado no .prj ou informado explicitamente. CSVs ProMark ALL/XYZ/MAL e tabelas espaciais de quadros/células/faixas também podem ser abertos. A prévia usa até 1024 pixels e escala automática pelo mínimo/máximo válido da banda original; contraste por percentis 2–98 e simetria em zero são opções explícitas. Cada camada mostra uma legenda de cores com os limites calculados e zero central quando aplicável. NoData é excluído da escala; a consulta lê o pixel original. A visualização aceita outros CRS definidos no GeoTIFF, independentemente das restrições do processamento. O mapa usa EPSG:3857 e preserva os valores da banda; não representa uma visualização 3D.

Confira a imagem selecionada antes de gerar o planejamento. O servidor permite uma execução por vez. Se for encerrado durante o processamento, confira o registro e inicie uma nova execução; não há retomada automática.

## Editor de quadros sobre o DSM

O Visualizador GIS aceita shapes (.shp com componentes na mesma pasta ou ZIP), GeoJSON e CSVs espaciais. Use **Editar cópia** para montar uma nova composição com quadros de diferentes arranjos. É possível arrastar, redimensionar, girar, duplicar e criar retângulos, inclusive combinar 18×18 e 15×22. Área, cota de equilíbrio e corte/aterro são recalculados na resolução escolhida; sobreposição, corredor insuficiente, NoData e saída do raster são sinalizados.

Cada gravação cria um rascunho independente em `campo_local/rascunhos/`, com GeoJSON, CSV espacial, avaliação e manifesto. Não herda liberações GNSS e não altera os planejamentos originais. Quadros com conflitos não produzem totais agregados de corte/aterro. Consulte [uso e limites do editor](docs/EDITOR_QUADROS.md).

## Exportação operacional GNSS

A opção **Exportação GNSS** gera trabalhos CSV nativos ProMark Field com pontos XY/XYZ, vértices/centros e malhas por quadro/faixa, sem recalcular o planejamento. O padrão é **PRELIMINAR / NÃO EXECUTAR**; a liberação requer controles independentes, critérios justificados e revisão documentada vinculada aos hashes das entradas. O datum vertical do DSM do telado ainda não foi demonstrado.

A modalidade **ALL** consolida vértices, centros e células de um único arranjo/cenário, mantendo arquivos individuais. A opção de descrição CT/AT em cm usa cota pontual, distingue células MISTA e mantém Z como cota-alvo em metros. Consulte o adendo no manual para as fontes necessárias; a capacidade de malhas completas no aparelho ainda não foi testada.

A CLI `python3 -m geopraxis.gnss --help` inclui prévia, exportação, controle altimétrico, conferência/liberação/revogação, verificação de integridade, recuperação de observações e comparação/reconstrução do executado. Decape/subleito exigem espessuras e manejo de solo aprovados. Produtos de campo ficam locais em `campo_local/`, fora do Git.

Consulte [instruções de operação](docs/gnss/OPERACAO.md), [modelos de controle e aprovação](docs/gnss/) e [relatório de testes](docs/gnss/RELATORIO_TESTES.md). A validação XYZ e o teste de indicação de aterro no aparelho continuam pendentes; a evidência recebida validou leitura/navegação XY e corte em laboratório com Z=0.

## Processamento pelo terminal

Indique o GeoTIFF como primeiro argumento:

```bash
toolbox run --container telado-lab bash rodar.sh dados/telado_recorte.tif
```

Sem argumento, `rodar.sh` solicita o caminho no terminal:

```bash
toolbox run --container telado-lab bash rodar.sh
```

Informe o caminho sem aspas na pergunta interativa. Caminhos relativos são resolvidos a partir da pasta em que o comando foi executado. De outra pasta, use caminhos absolutos:

```bash
toolbox run --container telado-lab bash \
  /run/media/jpereiratrindade/labeco10T/dev/python/GEOPRAXIS/rodar.sh \
  /run/media/jpereiratrindade/labeco10T/dev/python/GEOPRAXIS/dados/telado_recorte.tif
```

Para comparar corredores de 4 m:

```bash
toolbox run --container telado-lab bash rodar.sh dados/telado_recorte.tif \
  --gap 4 --cell 0.2 --blade 0.8 --sizes 18x18 15x22
```

O diagnóstico utiliza resolução de 0,5 m; os quadros utilizam 0,2 m por padrão. Corredor, largura da lâmina e dimensões dos quadros precisam ser múltiplos da resolução. `--angle-step 2` testa mais ângulos. Consulte `python3 quadros.py --help` dentro do ambiente de execução para os parâmetros disponíveis.

Para cotas próprias, edite uma cópia de `cotas_referencia.csv` e informe `--cotas caminho/arquivo.csv`. As colunas são `formato,quadro,cota_m`; todos os quadros do formato precisam ter cota definida. Use IDs da mesma configuração: mudar corredor, resolução ou busca pode alterar quadros e coordenadas.

## Método e leitura dos resultados

O arquivo de entrada precisa representar elevações em metros, com CRS projetado métrico e grade sem rotação. Um DSM pode incluir vegetação e estruturas; confirme sua adequação como referência do terreno.

A busca testa orientações e deslocamentos de grades regulares em toda a máscara válida. Prioriza o maior número de quadros completos e desempata pela menor soma de desvios quadráticos das cotas. A máscara é conservadora, com erosão de uma célula. A busca não garante ótimo global nem combina formatos no mesmo arranjo.

Cada formato gera três cenários:

| Cenário | Comportamento |
| --- | --- |
| Independente | Cada quadro equilibra seus próprios volumes geométricos. |
| Compensado | Ajusta cotas por quantil comum e impõe equilíbrio geométrico total, permitindo transferências. |
| Cota comum | Todos os quadros ficam na mesma cota de referência. |

A área fora dos quadros permanece sem intervenção. A área original é medida na máscara do GeoTIFF; a área aproximada do diagnóstico reamostrado pode ser maior por incluir células de borda parcialmente cobertas. Para ocupação, use `area_valida_original_m2` ou `area_recorte_m2`.

No mapa de diferença, **vermelho/negativo é corte** e **azul/positivo é aterro**. O ajuste médio das células segue essa convenção. No saldo por quadro, **positivo é doador** e **negativo é receptor**. Transferências por proximidade não representam rotas executáveis. Os eixos locais dos mapas são rotacionados em relação ao leste UTM; os CSVs registram coordenadas no CRS métrico da imagem. Os polígonos GeoJSON usam WGS84.

A largura da lâmina define faixas e células teóricas, não volume por passada nem capacidade da máquina. Nas bordas, as células podem ser menores; consulte `area_m2`. O ajuste médio em centímetros pode reunir corte e aterro dentro da mesma célula.

## Arquivos e histórico

Cada execução cria uma pasta independente:

- Terminal: `resultados/NOME_DA_IMAGEM_DATA_HORA_PID/`.
- Interface: `resultados/web_DATA_HORA_ID/`, com `execucao.json` e `processamento.log`.
- Referências recebidas do ChatGPT: `resultados/referencia_chatgpt/`.
- Scripts anteriores à atualização: `backup_scripts_20261201_105104_305114/`.

O histórico web inclui pastas que tenham `quadros/comparacao.csv`. O CSV avulso recebido foi preservado como `resultados/referencia_chatgpt/celulas_madal_avulso.csv` e corresponde a 18 × 18 m independente.

| Arquivo | Conteúdo |
| --- | --- |
| `quadros/comparacao.csv` | Comparação entre formatos e cenários. |
| `quadros/busca_layout.csv` | Alternativas testadas na busca. |
| `quadros/parametros.json` | Diagnóstico geométrico e parâmetros. |
| `diagnostico/` | Superfície, declividade e drenagem potencial. |
| `quadros/FORMATO/CENARIO/mapa.png` | Superfície atual, projetada e corte/aterro. |
| `quadros.csv` e `quadros.geojson` em cada cenário | Cotas, volumes e polígonos dos quadros. |
| `faixas_madal.csv` e `celulas_madal.csv` | Referências operacionais por faixa e célula. |
| `transferencias.csv` e `transicoes.csv` | Referências de transferência e diferenças entre patamares. |
| `cota_projetada.tif`, `corte_aterro_m.tif`, `superficie_combinada.tif` | Superfícies e diferenças georreferenciadas. |

As referências importadas, backups e manifestos/logs das execuções anteriores mantêm seus caminhos originais como registro histórico. Esses caminhos podem conter o nome antigo da pasta. Novas execuções registram a pasta GEOPRAXIS.

## Limites de uso

Os volumes são geométricos e não incluem taludes, canais dimensionados, acessos, compactação, empolamento ou conservação da camada fértil. Corredores são hipóteses; descontinuidades nas bordas dos patamares não constituem projeto executivo. Quadros em nível podem acumular água.

O diagnóstico de drenagem identifica possibilidades na superfície original; não dimensiona canais no layout proposto. Validar MDT, cotas, solo, transições, estabilidade, segurança, circulação, exutório e projeto hidráulico antes de executar intervenções.

## Organização do código

- `web_app.py` e `web/`: serviço Flask e interface sem dependências externas no navegador.
- `web.sh`: inicializador da interface.
- `rodar.sh`: inicializador do processamento pelo terminal.
- `planejar_telado.py`: diagnóstico topográfico e hipóteses geométricas de intervenção.
- `quadros.py`: busca dos quadros e cálculo dos cenários.

O nome histórico `planejar_telado.py` foi mantido para compatibilidade dos comandos. A pasta do projeto e a marca do sistema são **GEOPRAXIS**.

## Identidade visual

**GEOPRAXIS — do relevo à ação.** O símbolo associa a letra G a contornos geométricos
encaixados e a um ponto de intervenção. A ilustração principal representa relevo,
quadros experimentais e projeções de cota. Símbolo e favicon próprios estão em
`web/assets/`; são vetores SVG locais. A paleta azul-marinho, ciano e verde-água
mantém a relação visual com MORFO / MÉTIS.
