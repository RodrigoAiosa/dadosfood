"""CNAEs (Classificacao Nacional de Atividades Economicas) de alimentacao.

Mesma lista usada no projeto original (foodbi-etl), que define o escopo
de estabelecimentos que o FoodBI analisa: restaurantes, lanchonetes, bares,
alimentacao para empresas, buffet/eventos, cantinas e delivery/marmita.
"""

FOOD_CNAES = {
    "5611201": "Restaurante",
    "5611203": "Lanchonete",
    "5611204": "Bar",
    "5611205": "Bar com entretenimento",
    "5620101": "Alimentacao para empresas",
    "5620102": "Buffet/eventos",
    "5620103": "Cantina",
    "5620104": "Delivery/marmita",
}

CNAE_DESCRIPTIONS = {
    "5611201": "Restaurantes e similares",
    "5611203": "Lanchonetes, casas de cha, sucos e similares",
    "5611204": "Bares e outros estabelecimentos especializados em servir bebidas",
    "5611205": "Bares com entretenimento",
    "5620101": "Fornecimento de alimentos preparados para empresas",
    "5620102": "Servicos de alimentacao para eventos e recepcoes",
    "5620103": "Cantinas",
    "5620104": "Fornecimento de alimentos preparados preponderantemente para consumo domiciliar",
}
