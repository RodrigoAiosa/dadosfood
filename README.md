# FoodBI (Python + Streamlit)

Reescrita 100% Python do projeto [foodbi.tadamiao.com](https://github.com/TDamiao/foodbi.tadamiao.com)
(originalmente Node.js + MySQL, com um ETL Python separado). Mesma proposta,
mesmos dados e mesma logica de negocio, agora tudo em Python:

- **Carga de dados**: script Python que le os arquivos oficiais de CNPJ da
  Receita Federal (ZIPs de layout fixo), filtra estabelecimentos ativos dos
  CNAEs de alimentacao e grava num **SQLite** tratado (`data/foodbi.db`).
- **Dashboard**: app **Streamlit** com as mesmas 4 telas do projeto original
  (Mapa, Estados, Cidades, Dados), lendo somente esse SQLite — nunca a
  internet em tempo real.

## Por que SQLite em vez de MySQL?

O projeto original separa a carga (ETL Python local) do servidor web (Node
+ MySQL) porque a base completa da Receita tem varios GB e nao deve rodar
numa VPS pequena. Como aqui tudo e Python + Streamlit rodando localmente (ou
num app Streamlit simples), um arquivo SQLite unico cumpre o mesmo papel do
MySQL tratado, sem precisar de um servidor de banco separado. Toda a
logica de agregacao (`city_aggregates`, ranking, etc.) e a mesma.

## Estrutura

```text
foodbi-streamlit/
├── app.py                     # Pagina inicial (visao geral)
├── pages/
│   ├── 1_🗺️_Mapa.py           # Bolhas por UF/cidade no mapa
│   ├── 2_🏛️_Estados.py        # Analise por UF
│   ├── 3_🏙️_Cidades.py        # Ranking nacional + detalhe de cidade
│   └── 4_📊_Dados.py           # Fonte, metodologia e historico de cargas
├── foodbi/
│   ├── cnaes.py                # CNAEs de alimentacao (escopo do projeto)
│   ├── config.py               # Settings (.env, caminhos)
│   ├── db.py                   # Schema SQLite + queries de negocio
│   ├── downloader.py            # Download/localizacao dos ZIPs oficiais
│   ├── parser.py                # Parser do layout fixo + agregados
│   └── coords.py                # Enriquecimento de latitude/longitude
├── scripts/
│   ├── carregar_dados.py        # CLI de carga oficial (full-load / import-coords)
│   └── gerar_dados_demo.py      # Gera dados sinteticos so para testar o app
├── data/                        # Onde fica o foodbi.db (gerado, nao versionado)
├── requirements.txt
├── .env.example
└── .streamlit/config.toml
```

## Instalacao

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## Testar rapido com dados de demonstracao

Antes de baixar a base oficial (que e grande), voce pode gerar dados
**sinteticos** (nao oficiais) so para validar as telas:

```bash
python scripts/gerar_dados_demo.py
streamlit run app.py
```

## Carga oficial (dados reais)

### Fonte oficial

Indice publico da Receita Federal:

```text
https://arquivos.receitafederal.gov.br/dados/cnpj/dados_abertos_cnpj/
```

Se o indice direto retornar 404, baixe manualmente pelo compartilhamento
publico (o mesmo link que voce indicou):

```text
https://arquivos.receitafederal.gov.br/index.php/s/gn672Ad4CF8N6TK?dir=/Dados/Cadastros/CNPJ
```

Entre na pasta da competencia desejada (ex: `2026-06`) e baixe:

- `Estabelecimentos0.zip` ate `Estabelecimentos9.zip`
- `Municipios.zip`

Coloque tudo em `downloads/2026-06/` (os ZIPs ficam fora do Git). Se o
download vier como um unico arquivo (ex: `2026-06.zip` contendo os demais
ZIPs dentro), pode colocar esse arquivo diretamente na mesma pasta — o
carregador extrai seletivamente so o que precisa.

### Teste com uma UF

```bash
python scripts/carregar_dados.py full-load --local-dir downloads/2026-06 --only-uf SP --dry-run
python scripts/carregar_dados.py full-load --local-dir downloads/2026-06 --only-uf SP
```

### Carga completa (Brasil)

```bash
python scripts/carregar_dados.py full-load --local-dir downloads/2026-06
```

Ou, tentando o indice direto (baixa automaticamente):

```bash
python scripts/carregar_dados.py full-load
```

**Aviso**: a carga completa baixa varios GB e pode demorar bastante,
igual ao projeto original.

### Coordenadas municipais

A base oficial nao traz latitude/longitude. Enriqueca com um CSV pequeno
de municipios brasileiros (mesma fonte sugerida no projeto original):

```bash
curl -L -o /tmp/municipios.csv https://raw.githubusercontent.com/kelvins/Municipios-Brasileiros/main/csv/municipios.csv
python scripts/carregar_dados.py import-coords /tmp/municipios.csv
```

## Rodando o dashboard

```bash
streamlit run app.py
```

Abra o endereco mostrado no terminal (geralmente `http://localhost:8501`).

## Escopo dos dados (igual ao projeto original)

O ETL grava somente o minimo necessario para o dashboard:

- estabelecimentos **ativos**;
- CNAEs de alimentacao definidos pelo FoodBI (restaurante, lanchonete, bar,
  bar com entretenimento, alimentacao para empresas, buffet/eventos,
  cantina, delivery/marmita);
- cidades correspondentes;
- agregados por cidade/categoria;
- metadata da carga (`etl_metadata`).

Nao importa socios, Simples Nacional, natureza juridica, paises, motivos
ou arquivos brutos.

## Banco (SQLite)

Tabelas principais (equivalentes as do projeto original em MySQL):

- `cities`
- `cnae_categories`
- `establishments`
- `city_aggregates`
- `etl_metadata` (equivalente a `etl_runs`/metadata do ETL original)
- `data_sources`

## Creditos

Estrutura, escopo de dados e regras de negocio inspirados no projeto
[foodbi.tadamiao.com](https://github.com/TDamiao/foodbi.tadamiao.com), de
TDamiao, reescrito aqui inteiramente em Python + Streamlit.
