# GEOPRAXIS — exportação ProMark e retorno de campo

Esta implementação materializa referências dos planejamentos existentes. Não executa novamente `quadros.py` ou `planejar_telado.py`, não muda geometrias, IDs, cotas ou volumes de origem. Produtos e evidências locais ficam em `campo_local/`, ignorado pelo Git. Não há publicação automática.

## Começar pelo que está disponível

No Toolbox existente:

```bash
toolbox run --container telado-lab bash web.sh
```

Abra a interface e selecione **Exportação GNSS**. Escolha execução, formato/cenário e quadro. Confira a prévia e gere o ZIP. O padrão é **PRELIMINAR / NÃO EXECUTAR**, superfície final, XYZ, malha nominal 0,80 m. Uma opção permite incluir agregados; prefira os arquivos de quadro/faixa no coletor. Arranjos e cenários ficam separados.

A instalação existente recebeu somente a dependência que faltava, `python3-pyproj`, no Toolbox. Em instalação independente, `requirements.txt` inclui `pyproj>=3.5`. Não instalar no host para usar o Toolbox.

Prévia pela CLI, a partir da raiz do repositório:

```bash
toolbox run --container telado-lab python3 -m geopraxis.gnss preview \
  --source resultados/telado_recorte_20261201_105118_305780/quadros \
  --case GP-CASO-0001 --version telado-v1 --format 18x18
```

Exportar um quadro, preservando os centros existentes:

```bash
toolbox run --container telado-lab python3 -m geopraxis.gnss export \
  --source resultados/telado_recorte_20261201_105118_305780/quadros \
  --case GP-CASO-0001 --version telado-v1 --format 18x18 \
  --scenario independente --quadro Q01 --grid 0.8 \
  --output campo_local/minha_exportacao_18_Q01_v1
```

O destino deve ser novo. Para 15×22, use `--format 15x22` e outro destino. `--faixa 1` seleciona uma faixa; os arquivos individuais por faixa também são gerados normalmente. `--aggregated` acrescenta `GP18XYZ.csv`/`GP15XYZ.csv` e `GP18MAL.csv`/`GP15MAL.csv`. `--mode XY` produz legado com Z=0 e descrição `PREL_NAO_EXEC_XY_Z_ZERO`; nunca libera produto vertical. **Ignorar Cort/Aterro nesse modo.**

Os produtos de decape acrescentam `D` ao nome do trabalho; os de subleito, `S`. Suas descrições também identificam a superfície. No produto final, os nomes exigidos `B18Q01.csv`, `GP18XYZ.csv` etc. são preservados. Não misture versões ou arranjos no mesmo trabalho.

O adaptador também lê o pacote original: `--source campo_local/referencia/fontes --package`. O pacote foi copiado para essa área local sem alterar o ZIP ou os arquivos de Downloads.

Malhas configuráveis são múltiplos inteiros da malha de origem: 0,80; 1,60; 2,40 m etc. Para a grade original, as coordenadas e áreas residuais são preservadas; para grades maiores, agregam-se células existentes por faixa/célula, com centros ponderados pela área. Não há refinamento artificial para 0,40 m nem novo layout. A faixa é referida à grade selecionada. Um novo espaçamento precisa de conferência/liberação própria; o espaçamento faz parte do hash de revisão. Mapas de espessura por ID exigem a grade original.

## Contrato nativo e proveniência

O cabeçalho exato recebido está em `geopraxis/gnss/fixtures/cabecalho_promark.txt`. CSV: ASCII sem BOM, CRLF, sem terminador final, 29 campos, vírgula e decimal ponto. X=Longitude, Y=Latitude, Z=Altitude. Campos 9–29 vazios para referências projetadas: não são inventadas soluções FIXED, tempos, antena ou métricas GNSS.

A transformação usa `always_xy=True`, sem transformação vertical e sem operação ballpark. No caso telado, EPSG:32721 → EPSG:4674. O manifesto registra WKT de origem, operação utilizada, versões pyproj/PROJ, acurácia declarada da operação e aviso de incerteza. A operação atual declara 1 m: isso não demonstra acurácia de implantação centimétrica. Os controles de campo, a compatibilização horizontal e a revisão técnica continuam indispensáveis. A documentação oficial descreve [ordem de eixos, operação e acurácia](https://pyproj4.github.io/pyproj/stable/api/transformer.html).

O WKT elipsoidal do receptor não converte as cotas do DSM em alturas elipsoidais. Oito casas XY e três Z são formatação. A identidade registra caso, versão, formato, cenário, quadro, superfície, referência vertical, ID e coordenadas. `pontos_projetados.json` identifica `PROJECTED_REFERENCE`; referências de projeto nunca viram observações automaticamente.

Cada exportação contém manifesto, SHA256 das fontes e de todos os produtos, hash do próprio manifesto, parâmetros, contagens, status, revisão e ficha de campo. CSVs são repetíveis para as mesmas entradas/versão/ambiente; horário de criação torna manifestos de execuções diferentes distintos. Acurácia não decorre da repetibilidade. Caminhos de proveniência são locais e podem ser pessoais: revise antes de compartilhar um ZIP.

Verificação antes de copiar para o SD:

```bash
toolbox run --container telado-lab python3 -m geopraxis.gnss verify campo_local/minha_exportacao_18_Q01_v1
```

A verificação compara fontes e produtos e, para LIBERADO, consulta revogações/evidências. Downloads web repetem essa checagem. Arquivos já copiados para um SD não podem ser revogados remotamente: recolha as versões antigas fisicamente. Para verificar em outro computador, transfira também o arquivo de revisão e as fontes/evidências, ou mantenha o arquivo original para auditoria no ambiente de origem; esta versão usa caminhos locais.

## Controles e liberação

Os modelos JSON desta pasta são deliberadamente incompletos: tolerâncias nulas, sem coordenadas de campo e aprovações falsas. Copie-os para `campo_local/`, preencha com dados reais e preserve os relatórios originais. Não existem tolerâncias operacionais padrão.

`controles.exemplo.json` exige:

- Critérios positivos, justificados e aprovados pela equipe: tolerância vertical, horizontal, viés, tendência sobre os quadros, orçamento de incerteza e distribuição espacial mínima.
- Referência vertical elipsoidal (`target_vertical_type=ELLIPSOIDAL`), base, protocolo de antena, protocolo de cotas pontuais de terreno, avaliação de declive e revisão do georreferenciamento.
- Pelo menos três controles de ajuste e três controles independentes, não colineares. Os controles independentes precisam envolver todos os centros dos quadros. Isso é uma condição computacional mínima, não um desenho de levantamento recomendado.
- `terrain_e/n/z`: coordenadas e cota pontual do terreno no CRS comum. `gnss_e/n/h`: posição e altura GNSS de solo, **já reduzida corretamente pela altura de antena**, no referencial documentado. Não inserir altitude da antena como cota de solo. `ground_point=true`, `solution=FIXED`, `independent=true` apenas nos pontos de checagem. Registrar `antenna_height_m`, `uncertainty_m` e declive local absoluto `slope_m_per_m`.
- Evidências existentes com `path` e `sha256`. Use `sha256sum caminho/relatorio.pdf`; não substitua evidência por um texto de aprovação sem levantamento.

A correção é a mediana de `h_GNSS - z_DSM` dos controles de ajuste. O relatório preserva residuais individuais, erro horizontal, incerteza, efeito conservador do declive, viés, RMSE, máximo absoluto e tendência espacial ajustada nos controles independentes. Bloqueia se residual absoluto + incerteza + efeito do declive exceder a tolerância vertical, ou se os demais critérios falharem. Um modelo de offset não corrige deformação, vegetação, erro horizontal sistemático ou georreferenciamento incorreto.

```bash
toolbox run --container telado-lab python3 -m geopraxis.gnss validate \
  --source resultados/telado_recorte_20261201_105118_305780/quadros \
  --case GP-CASO-0001 --version telado-v1 --format 18x18 \
  --controls campo_local/controles.json --output campo_local/relatorio_controle_v1.json
```

Código de saída 2 indica erro/reprovação. Passar no cálculo **não promove** a exportação. `evidencias.exemplo.json` pede aprovação documentada de cenário, solo, drenagem, acessos, taludes, exutório, georreferenciamento e terreno. Cada item informa responsável, data, decisão, arquivo, hash e `approved=true` após a revisão real. A conferência e a liberação são atos separados, com responsáveis distintos:

```bash
toolbox run --container telado-lab python3 -m geopraxis.gnss review \
  --source resultados/telado_recorte_20261201_105118_305780/quadros \
  --case GP-CASO-0001 --version telado-v1 --format 18x18 \
  --state CONFERIDO --registry campo_local/revisao_18_final_v1 \
  --responsible ID_CONFERENTE --controls campo_local/controles.json \
  --evidence campo_local/evidencias.json

toolbox run --container telado-lab python3 -m geopraxis.gnss review \
  --source resultados/telado_recorte_20261201_105118_305780/quadros \
  --case GP-CASO-0001 --version telado-v1 --format 18x18 \
  --state LIBERADO --registry campo_local/revisao_18_final_v1 \
  --responsible ID_LIBERADOR --controls campo_local/controles.json \
  --evidence campo_local/evidencias.json
```

Para outra malha, passe o mesmo `--grid` nos dois atos e na exportação. Para decape/subleito, passe o mesmo `--surface` e, no decape, `--terrain` em todas as etapas. Cada arranjo/cenário/superfície/versão tem sua revisão.

Depois de liberação real, acrescente `--operational --release campo_local/revisao_18_final_v1` ao comando de exportação. Não existe `--offset` de bypass: `h_projeto=z_projeto+delta` vem exclusivamente dos controles recalculados. Mudanças em fontes, controles, datum, evidências, solo ou malha invalidam a revisão. O gate é rechecado antes de concluir a escrita.

Revogar, inclusive se as fontes ou evidências foram perdidas/alteradas:

```bash
toolbox run --container telado-lab python3 -m geopraxis.gnss revoke \
  --registry campo_local/revisao_18_final_v1 --responsible ID_RESPONSAVEL \
  --reason "Motivo documentado da retirada de uso"
```

Estados: PRELIMINAR (padrão), CONFERIDO, LIBERADO, REVOGADO. O histórico é encadeado por hashes e protegido contra escritas simultâneas; uma revisão revogada não volta a LIBERADO. Nova revisão exige novos atos documentados. Identificações responsáveis são registros locais: não há autenticação multiusuário, certificação digital ou proteção contra um administrador que reescreva deliberadamente todos os dados. Não se afirma uma assinatura criptográfica da equipe. Preserve cópia externa das revisões assinadas/evidências para auditoria.

## Decape, subleito e final

`--surface campo_local/solo.json` seleciona o produto. Sem esse argumento, é `{"type":"final"}`:

| Produto | Cota antes da compatibilização |
| --- | --- |
| final | Cota aprovada do quadro, constante |
| decape | Terreno pontual − profundidade de decape |
| subleito | Cota final − espessura de recomposição |

`solo.exemplo.json` exige profundidade de decape e recomposição positivas, constantes ou mapas por ID de ponto; manejo do horizonte A, armazenamento, compactação, empolamento e aprovação com evidência. Valores não vêm do DSM. Para decape, `--terrain` deve apontar para terreno pontual validado no mesmo CRS, com cobertura válida inclusive nos vértices. NoData e ausência de espessuras bloqueiam a geração. A correção vertical válida aplica-se a cada superfície.

O manifesto separa volume geométrico de solo superficial, recomposição e saldo de subsolo. Para subsolo, corte/aterro calculados com médias existentes são **limites inferiores**, pois uma célula pode conter ambos; não substituem integração executiva do raster. Os volumes originais de planejamento permanecem preservados. Campos opcionais documentados, positivos: `topsoil_density_kg_m3`, `subsoil_density_kg_m3`, `recomposition_density_kg_m3`, `transport_factor`; `loss_fraction` deve estar em [0,1). Com densidades e perdas, calcula massa disponível, requerida e saldo; sem elas, informa `null`. `transport_factor` aplica-se ao solo superficial. Não se presume que um volume geométrico seja um volume de transporte.

## Retorno medido, comparação e reconstrução

Guarde o trabalho medido original do ProMark. O importador aceita o CSV nativo de 29 campos com o mesmo WKT. Exportações de projeto são recusadas como observações. Os registros medidos precisam ter descrição observacional, Status, HRMS, VRMS, altura de antena e data/hora preenchidos pelo levantamento. Status operacional aceito nesta versão é o literal `FIXED`; códigos numéricos ou rótulos diferentes precisam de confirmação do contrato do aparelho antes de ampliar o leitor. HRMS/VRMS são interpretados em metros, a confirmar na evidência do receptor. As alturas devem representar solo no mesmo referencial do projeto.

```bash
toolbox run --container telado-lab python3 -m geopraxis.gnss import-field \
  --source /caminho/trabalho_medido.csv \
  --export campo_local/exportacao_liberada \
  --output campo_local/retorno_campanha_01 \
  --vertical-reference IDENTIFICADOR_EXATO_DOS_CONTROLES \
  --base-reference IDENTIFICADOR_BASE \
  --responsible ID_OPERADOR --evidence /caminho/registro_campanha.pdf
```

O retorno fica separado: `receptor_original.csv`, `observacoes.json`, `comparacao.csv`, `resumo.json`. IDs devem corresponder ao produto, sem duplicatas. Para repetir o mesmo ponto em outra ocasião, use outro trabalho/campanha. A hora do receptor é preservada sem atribuir UTC ou fuso não comprovado; documente a referência temporal no registro da campanha.

Registros não FIXED, fora de tolerância horizontal ou com HRMS/VRMS excessivos ficam preservados como não qualificados. Cota planejada, cota observada, diferença `executado − projetado`, erro horizontal, qualidade e proveniência são explícitos. Diferença positiva significa superfície acima do projeto; não é recomendação automática de retirada. `qualified` indica critérios GNSS/posição; não significa que o executado atende à cota final.

```bash
toolbox run --container telado-lab python3 -m geopraxis.gnss reconstruct \
  --observations campo_local/retorno_campanha_01 \
  --output campo_local/reconstrucao_campanha_01 --cell 0.8
```

Produz `executado_gnss.tif`, `projetado_interpolado_gnss.tif` e `executado_menos_projetado_m.tif`, com manifesto. Interpolação linear separada por quadro, ao menos três pontos qualificados não colineares por quadro e sem extrapolação além do envoltório medido. Não preenche corredores nem áreas sem levantamento. A referência planejada é interpolada nos mesmos pontos; no final, é a cota constante do quadro. Espessuras variáveis podem precisar de levantamento mais denso para representar a superfície.

Esses GeoTIFFs abrem no Visualizador GIS por caminho local e constituem artefatos de entrada para nova reconstrução no Paralaxe. Não há neste repositório um contrato/API do Paralaxe para automatizar essa etapa externa. A reconstrução aqui é uma interpolação explícita das medições, não fotogrametria.

## Checklist de aparelho e campo

A evidência recebida comprova apenas leitura do GP15XY pelo cartão SD, reconhecimento/seleção de pontos, navegação horizontal e cálculo vertical de corte em laboratório, com Z=0 intencional. Não comprova datum DSM, acurácia, aterro, desempenho de malhas grandes ou obra.

1. Em laboratório, copiar um XYZ pequeno **preliminar**, abrir por Menu → Trabalho → Abrir → Storage Card. Conferir IDs, contagem e Z de Q01A. Registrar aparelho, firmware, versão do trabalho, fotos e hashes.
2. Conferir indicação de Cort e de Aterro com referência independente, mantendo o teste distinto de autorização de obra. Não afirmar sucesso antes da evidência.
3. Abrir primeiro um quadro, depois uma faixa/malha; registrar tempo, capacidade e comportamento. Agregados são opcionais e ainda não validados.
4. Para controle métrico, usar RTK FIXED validado, base e antena documentadas e controles independentes no terreno. Modo autônomo não valida implantação métrica.
5. Antes de intervir: liberação de solo, drenagem, taludes, acessos, corredores e exutório. Quadros em nível podem encharcar. Não usar uma leitura isolada para definir remoção/depósito ou como controle automático da lâmina.
6. Fazer medição antes/depois e nova avaliação do executado. Recolher SDs com trabalhos revogados.

## Testes

```bash
toolbox run --container telado-lab python3 -m unittest discover -s tests -v
toolbox run --container telado-lab python3 -O -m unittest discover -s tests -p 'test_gnss*.py'
```

A CI em `.github/workflows/tests.yml` instala dependências, executa testes sintéticos em modo normal/otimizado e verifica sintaxe JavaScript. Não necessita de caminhos pessoais nem dados privados. A execução remota da CI depende de publicação futura do código; não foi realizada nesta entrega.

Integração privada opcional, sem publicar o pacote:

```bash
toolbox run --container telado-lab env \
  GEOPRAXIS_FIELD_ZIP=/var/home/jpereiratrindade/Downloads/GEOPRAXIS_CAMPO.zip \
  GEOPRAXIS_EXISTING_PLAN=resultados/telado_recorte_20261201_105118_305780/quadros \
  python3 -m unittest discover -s tests -v
```

Veja `RELATORIO_TESTES.md` para os resultados desta implementação e pendências de hardware.

## Adendo: ALL e ajuste inicial pontual em centímetros (v1.1.0)

A modalidade `--all` produz um trabalho `GP18ALL.csv` ou `GP15ALL.csv`, por arranjo/cenário, ordenado por quadro, com ABCDM e depois as células de cada quadro. Mantém XYZ, MAL, os trabalhos individuais B... e a subdivisão por faixa. O ALL contém exatamente a concatenação dos trabalhos de quadro, sem repetir IDs. Arranjos sobrepostos nunca são combinados. `--all` não aceita filtro de quadro/faixa nem XY legado. A opção `--movement` permite anotar CT/AT sem solicitar ALL.

Na interface, selecione **ALL** e indique, nos artefatos, um DSM/terreno pontual ou a pasta de tabelas `REGERAR_NO_PC`. Ao marcar ALL, a seleção individual de quadro/faixa é desativada. A prévia mostra contagem total e ajustes pontuais da amostra. Os arquivos individuais continuam disponíveis caso o equipamento não abra o trabalho completo.

Exemplo reproduzível com as tabelas fornecidas no novo pacote, já copiadas para a área local ignorada:

```bash
toolbox run --container telado-lab python3 -m geopraxis.gnss export \
  --source resultados/telado_recorte_20261201_105118_305780/quadros \
  --case GP-CASO-0001 --version telado-v1 --format 18x18 \
  --scenario independente --all \
  --movement-source campo_local/referencia_cm/REGERAR_NO_PC \
  --output campo_local/minha_exportacao_ALL_18_v1
```

Para 15×22, mude formato e destino. Alternativamente, omita `--movement-source` e use `--terrain dados/telado_recorte.tif` para amostrar a cota pontual do raster na posição de cada referência. Isso não declara o DSM como terreno validado; a exportação continua preliminar sem revisão real. As fontes e seus hashes integram o planejamento de exportação. Para liberação, informe as mesmas fontes nos comandos `validate`, `review` e `export`; não é possível reutilizar uma liberação de outro conjunto de fontes.

As tabelas recebidas são do cenário independente e da grade original. O adaptador confere IDs, coordenadas, cotas-alvo, áreas, médias e volumes contra os resultados existentes; não refaz o layout. As tolerâncias de cotejo computacional das tabelas refletem seu arredondamento (0,00051 m em coordenadas/cotas e 0,11 cm no cotejo ajuste/cota pontual); **não são tolerâncias de implantação nem comprovação de precisão**. Para outra grade ou cenário, use amostragem pontual do raster apropriado. As grades agregadas não herdam indevidamente a cota de centro de uma célula antiga.

Exemplos de Description: `PREL_NAO_EXEC_CT77.1CM`, `PREL_NAO_EXEC_AT95.2CM_MISTA`. CT indica ajuste inicial negativo, AT positivo e NV zero. MISTA indica coexistência de volumes de corte e aterro na célula original ou no agregado; o número em cm corresponde **apenas ao ponto central**, não à média ou ao volume da célula. Vértices/centros de quadro também usam cotas pontuais. Z/Altitude permanecem a cota-alvo em metros; nunca o ajuste em centímetros. Com liberação válida, usa-se prefixo `PROJ` e a correção vertical exclusivamente dos controles verificados; o ajuste inicial, no mesmo referencial de origem, não vira leitura dinâmica GNSS.

Os ajustes CM/MISTA desta versão são suportados para a superfície final. Decape/subleito continuam exportáveis pela modalidade anterior; anotar MISTA nesses produtos exige avaliação própria dos volumes e não reutiliza automaticamente a classificação do cenário final.

O arquivo `CONFERENCIA_ANTIGA_NAO_CALIBRAR.csv` e offsets históricos não são usados como calibração. O protótipo recebido é referência; seus argumentos declaratórios de offset/aprovação não substituem o gate implementado. As 29 colunas, WKT, ASCII/CRLF e metadados GNSS vazios são preservados. A alteração de fontes invalida liberação anterior. O manifesto registra `hardware_validated=false`, limite de pontos desconhecido e fallback individual.

Produtos locais completos em `campo_local/entrega_cm/`, com 8.010 e 9.666 pontos no ALL. **PRELIMINAR / NÃO EXECUTAR.** Capacidade, desempenho e uso das malhas completas no ProMark ainda precisam de teste físico, incluindo abertura, contagem/IDs, Z e apresentação de Description. Se houver problema, usar XYZ ou trabalhos por quadro/faixa. Não há afirmação de execução de obra.
