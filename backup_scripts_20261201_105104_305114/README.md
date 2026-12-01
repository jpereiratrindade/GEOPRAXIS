# Telado — referência geométrica de terraplenagem

No Fedora, extraia o pacote e execute `bash instalar.sh '/caminho/dsm(1).tif'`. Depois:

```bash
toolbox run --container telado-lab bash /run/media/jpereiratrindade/labeco10T/dev/python/telado-terraplenagem/rodar.sh
```

O DSM não está incluído no pacote. O instalador copia os scripts e o DSM, se indicado, e instala dependências no Toolbox. Não testamos o Toolbox remoto. O projeto fica no disco indicado. O instalador pergunta antes de sobrescrever arquivos.

A área padrão (UTM EPSG:32721 para o DSM fornecido) é demonstrativa: `783980 6527840 784025 6527885`. Para outra área, passe o DSM como primeiro argumento de rodar.sh e depois os parâmetros:

```bash
toolbox enter telado-lab
cd /run/media/jpereiratrindade/labeco10T/dev/python/telado-terraplenagem
bash rodar.sh dados/dsm.tif --roi 783980 6527840 784025 6527885 --cell 0.2 --blade 0.8 --gap 0.8 --sizes 18x18 15x22
```

Os formatos são alternativas, não sobrepostos num projeto final. Quadros alinhados aos eixos UTM, ancorados no canto noroeste da ROI; faixa de 0,8 m na direção norte-sul e faixa residual quando necessário. Corredor de 0,8 m é apenas separação geométrica, não acesso ou canal dimensionado. A resolução deve dividir as dimensões e a largura da lâmina. Quadros com qualquer célula sem dado são rejeitados; isso não assegura que cada célula tenha cobertura original integral.

Resultados: diagnóstico de drenagem potencial; quadros/`comparacao.csv`; subpastas por formato e cenário; GeoTIFFs, GeoJSON, mapa PNG, `quadros.csv` (saldo positivo = doador), `faixas_madal.csv` (corte/aterro por faixa), `transferencias.csv` (compensação líquida por pares mais próximos, não rota real). A média de cada quadro equilibra volumes geométricos internos, enquanto a média comum equilibra o conjunto e pode exigir transferências. Para cotas próprias, copie/edite `cotas_referencia.csv` de um ou ambos os formatos (junte as linhas em um CSV único) e execute `bash rodar.sh dados/dsm.tif --cotas minhas_cotas.csv`. Todos os quadros do formato escolhido precisam ter cota definida.

Corte/aterro são calculados sem limiar; 2 cm é apenas uma referência para contabilizar a área de corte/aterro, não a precisão real do DSM. A lâmina define faixas teóricas, não o volume por passada nem capacidade da máquina. Os volumes são geométricos, sem fatores de compactação/empolamento, remoção de solo superficial ou taludes. Não executar obra sem MDT, verificação de campo, segurança, cotas, exutório e projeto de drenagem. O diagnóstico de drenagem original não projeta canais no novo layout. Quadros em nível podem acumular água; prever saídas controladas. Não se assume homogeneidade de solo a partir do relevo.
