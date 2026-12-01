# Editor de quadros e leitura de shapes/CSV

O editor funciona no **Visualizador GIS** do GEOPRAXIS. Permite explorar combinações de quadros sobre um DSM e guardar versões preliminares, preservando os layouts e trabalhos GNSS já existentes.

## Abrir camadas

Execute `toolbox run --container telado-lab bash web.sh` e abra o visualizador. Adicione primeiro o DSM que será usado para os cálculos. A avaliação usa a banda 1 de elevação, num CRS projetado em metros. A paleta continua independente da escala numérica.

Para sobrepor vetores, selecione uma camada dos resultados, informe um caminho local ou use **Abrir shape / GeoJSON / CSV**:

| Entrada | Representação |
| --- | --- |
| `.shp` local | Lê `.shp`, `.shx`, `.dbf` juntos e o CRS do `.prj`; `.cpg` controla a codificação |
| ZIP de shapefile | Exatamente um shapefile e seus componentes; não mistura arquivos de dois conjuntos |
| GeoJSON | WGS84 por padrão; pode ser informado CRS explícito |
| ProMark ALL/XYZ/quadros | Pontos nativos e polígonos recuperados quando os quatro vértices ABCD estão presentes |
| ProMark MAL/faixas | Pontos existentes, sem inventar perímetros a partir de centros |
| `quadros.csv` dos resultados | Centros e, se consistente e disponível, o `quadros.geojson` associado |
| `celulas_madal.csv`, `faixas_madal.csv` | Centros das células/faixas, com IDs compostos e atributos de origem |
| Novo `resumo.csv` do editor | Centros com CRS explícito e quadros do `geometrias.geojson` associado |

Para CSVs métricos sem CRS declarado, informe **CRS do vetor / CSV**, por exemplo `EPSG:32721`. Nos resultados existentes, o leitor também consulta o `parametros.json` associado. Colunas de longitude/latitude são reconhecidas como geográficas; campos que explicitam EPSG:4674 ou EPSG:32721 conservam essa informação. O CSV nativo ProMark mantém seu contrato de coordenadas geográficas, independentemente do CRS usado no mapa.

CSV com coluna `formato` contendo alternativas sobrepostas exige escolher **Arranjo do CSV**, por exemplo `18x18` ou `15x22`. Tabelas sem coordenadas, como comparação de volumes ou transferências sem coordenadas de localização, não são camadas espaciais. IDs duplicados, coordenadas inválidas e referências inconsistentes são recusados.

O leitor não transforma altura: Z e atributos verticais do CSV continuam sendo os valores de origem. Metadados preenchidos num CSV nativo são identificados como registros de campo não validados; isso não substitui a importação/QA de observações do módulo GNSS. Apenas referências com vértices explicitamente presentes recuperam perímetros automaticamente. Centros sem vértices não são convertidos em quadros por suposição.

Cor, opacidade e rótulos são controlados por camada. Rótulos ficam desativados inicialmente em camadas extensas, para evitar milhares de textos sobrepostos. Raster é desenhado abaixo dos vetores, independentemente da ordem de abertura.

## Compor e editar

1. Na camada vetorial, clique em **Editar cópia**. Polígonos simples são copiados para um rascunho; a fonte permanece separada. CSV ALL/XYZ pode fornecer os quadros recuperados dos vértices. Um arquivo apenas de pontos não fornece quadros para editar.
2. Copie polígonos de outras camadas para combinar formatos. As sobreposições entre alternativas são detectadas; remova ou reposicione os quadros conflitantes. A seleção aceita até 200 polígonos.
3. Em **Compor e editar quadros**, confirme o **DSM base para os cálculos**. No modo **Selecionar / mover quadros**, clique e arraste um quadro no mapa. O deslocamento definitivo é calculado no CRS métrico do DSM, preservando suas dimensões.
4. Selecione o quadro no mapa ou na lista para preencher largura, comprimento e ângulo. Use **Aplicar ao selecionado** para redimensionar/girar ou deslocar por leste/norte em metros. As dimensões correspondem aos lados do quadro; para polígonos irregulares, correspondem ao retângulo envolvente e o polígono é escalado, sem substituir seu contorno.
5. **Adicionar retângulo no centro** usa 18×18, 15×22 ou as dimensões dos campos. **Duplicar**, **Remover** e **Desfazer** permitem ajustar a composição. São mantidos até 30 estados de desfazer na sessão.
6. A cota padrão equilibra o corte/aterro geométrico de cada quadro sobre a nova posição. Alternativamente, escolha cota manual e defina uma cota para cada quadro. Cotas antigas não são reaproveitadas como resultado recalculado.
7. Ajuste distância mínima entre quadros e resolução de avaliação. O padrão de avaliação é 0,20 m, com reamostragem bilinear do DSM e máscara por centro de pixel. Os resultados mudam automaticamente após edições.

A avaliação não busca um novo ótimo, não reposiciona vizinhos automaticamente e não reconstrói o layout do script de otimização. O editor permite compor manualmente formatos mistos e recalcular suas consequências. Conflitos são sinalizados em vez de deslocar quadros sem que o usuário escolha suas posições.

## Estado e cálculos

Os quadros do rascunho usam rótulos D001, D002 etc., com referência à camada/ID de origem. A lista mostra área, cota e conflitos. O contorno do rascunho é verde, ressalvas de arredondamento são amarelas, conflitos são vermelhos e o selecionado tem contorno branco. Essas cores representam estado geométrico e podem coexistir com as paletas numéricas do raster.

O CSV nativo usa oito casas decimais horizontais. Ao recuperar seus quadros, pequenas diferenças de corredor de até 1 mm por vértice (2 mm por par) são reportadas como **ressalva de arredondamento**, com distância calculada preservada, em vez de falso conflito por serialização. Essa margem computacional não é tolerância de campo nem aprovação do corredor. Distâncias além dessa margem continuam sendo conflito.

Estados detectados: sobreposição, distância menor que a solicitada, fora do raster, NoData e ausência de pixels válidos. Se houver conflitos, os totais agregados de corte/aterro ficam indisponíveis para evitar somas que incluam intervenções incompatíveis. Valores individuais com cobertura parcial permanecem vinculados ao estado conflitante e à área amostrada; não representam cálculo integral válido.

Áreas geométricas são calculadas no CRS métrico. Volumes usam o DSM reamostrado e a seleção de centros de pixels dentro de cada polígono. A área amostrada pode diferir da área geométrica nas bordas. Pequenas regiões NoData inferiores à resolução de avaliação podem não aparecer na grade amostrada; escolha resolução adequada e valide a cobertura antes de uso técnico. Limites: 200 polígonos, 2,5 milhões de pixels de avaliação por requisição, dimensão entre 0,1 e 10.000 m. Esses limites são computacionais, não critérios de projeto.

Corredores, taludes, drenagem, estabilidade, solo superficial e acessos não são projetados automaticamente. O resultado é exploratório e não constitui liberação de obra.

## Salvar e reabrir

**Salvar nova versão preliminar** cria uma pasta nova em `campo_local/rascunhos/ID/`:

- `geometrias.geojson`: geometrias atuais, novos resultados preliminares e atributos antigos apenas como proveniência.
- `resumo.csv`: ID, estado, CRS, centro métrico, áreas, cota, corte/aterro e conflitos; pode ser aberto novamente como camada.
- `avaliacao.json`: métricas, resolução e limitações do cálculo.
- `manifesto.json`: fontes, hashes, parâmetros, data e status preliminar.

O ZIP pode ser baixado pela interface; rascunhos salvos também aparecem na seleção de camadas. O mesmo rascunho pode ser usado como origem de uma nova edição, mantendo versões anteriores. Uma alteração nas fontes desde a abertura é detectada pelos hashes e exige reabrir a camada. Rascunhos não salvos existem apenas na sessão do navegador; use salvar para preservá-los.

O rascunho **não herda liberação GNSS** e não altera `quadros.csv`, `celulas_madal.csv`, cotas, trabalhos ProMark ou cenários originais. As malhas e CSVs ProMark antigos continuam sendo referências das geometrias antigas: não são movidos junto com o rascunho. Esta etapa salva as novas geometrias e recalcula área/cotas/volumes; ainda não gera uma nova malha operacional nem novos trabalhos ProMark para o layout misto. Essa materialização precisa ser gerada a partir da versão editada e passar por nova validação antes de campo.

## Implementação e verificação

Leitura de shapefiles com [PyShp](https://github.com/GeospatialPython/pyshp) e operações métricas com [Shapely](https://shapely.readthedocs.io/en/stable/manual.html). As duas dependências foram acrescentadas ao ambiente Toolbox existente e a `requirements.txt`. ZIPs são limitados a 128 MiB de envio/256 MiB expandidos, sem links ou caminhos que saiam da pasta de extração.

Testes sintéticos em `tests/test_spatial.py` e `tests/test_csv_layers.py`: CRS/atributos de shapefile, ZIP inválido, falta de CRS, alteração de tamanho/posição/cota, mistura de formatos, sobreposição, corredor, NoData, persistência versionada, integridade de fontes, leitura de CSV nativo e tabelas existentes, distinção centro/perímetro e reabertura do resumo produzido. Execute `toolbox run --container telado-lab python3 -m unittest discover -s tests -v`.

Verificação desta entrega: 41 testes aprovados com os pacotes privados habilitados, inclusive com `python -O`; sintaxe JavaScript, compilação Python e `git diff --check` aprovados. Em Chromium, foi aberto o ALL real do 18×18, recuperados seus 15 quadros, redimensionado um para 15×22, aplicado deslocamento métrico e arraste no mapa, recalculado e salvo um novo rascunho. Sem erros JavaScript e sem transbordamento horizontal na largura móvel de 390 px. Os testes também cobrem a ressalva de arredondamento do CSV, que não é uma tolerância de implantação. Nenhum arquivo original de dados ou resultados foi alterado e não houve commit/push nesta etapa.
