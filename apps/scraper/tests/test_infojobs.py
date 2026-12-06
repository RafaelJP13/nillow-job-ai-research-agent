from datetime import datetime

from apps.scraper.collectors.infojobs import InfoJobsCollector


def test_date_filters_map_to_infojobs_parameters():
    collector = InfoJobsCollector()
    base = "https://www.infojobs.com.br/vagas-de-emprego-santos-em-santos,-sp.aspx"
    assert collector._date_url(base, "24h").endswith("Antiguedad=1")
    assert collector._date_url(base, "3dias").endswith("Antiguedad=2")
    assert collector._date_url(base, "1semana").endswith("Antiguedad=3")


def test_cubatao_filter_recognizes_it_jobs():
    collector = InfoJobsCollector()
    assert collector._is_it_job({
        "title": "Analista de Dados",
        "description": "SQL e Power BI",
    })
    assert not collector._is_it_job({
        "title": "Operador de Caixa",
        "description": "Atendimento ao público",
    })


def test_24h_card_filter_uses_published_timestamp():
    collector = InfoJobsCollector()
    now = datetime.now()
    recent = now.strftime("%Y/%m/%d %H:%M:%S")
    old = (now.replace(year=max(now.year - 1, 2000))).strftime("%Y/%m/%d %H:%M:%S")

    cards = [
        {"published_at": recent},
        {"published_at": old},
    ]

    filtered = collector._filter_cards_by_date(cards, "24h")
    assert filtered == [cards[0]]


def test_collector_stops_when_cancellation_is_requested():
    collector = InfoJobsCollector()
    result = collector.collect(
        ["Santos"],
        max_pages=1,
        should_continue=lambda: False,
    )
    assert result.jobs == []
