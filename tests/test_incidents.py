import pytest

from echoproof.incidents import classify
from echoproof.schema import Case, Passage

_FINAL = "Zephyr's final count for its March 2024 outage was 321 affected customers."
_REPORT = "In our final review of the March 2024 outage, we counted 321 affected customers."
_COMMAND = "An incorrect command in May 2023 removed more Queue servers than intended in UK-WEST."
_IMPACT = "In May 2023, an incorrect command input removed too many Queue servers in UK-WEST. Requests failed."
_NEWS = "According to Zephyr, a command error in May 2023 took more Queue servers than planned out of service, disrupting requests in UK-WEST."


def passage(n, text, publisher="Zephyr", links=()):
    return Passage(
        id=f"p{n}",
        url=f"https://example.org/{n}",
        publisher=publisher,
        text=text,
        links=list(links),
    )


def packet(claim, *docs, scope="exact"):
    return Case(
        id="event", title="Review", claim=claim, scope=scope, kind="synthetic", passages=list(docs)
    )


def check(claim, *docs, scope="exact"):
    results = classify(packet(claim, *docs, scope=scope))
    assert results and set(results) == {doc.id for doc in docs}
    assert all(reason for _, reason in results.values())
    return [results[doc.id][0] for doc in docs]


def test_revision_comes_before_count():
    docs = [
        passage(
            1,
            "According to Zephyr's retrospective on the March 2024 outage, a failure affected 321 customers.",
            "Press",
            ["p3"],
        ),
        passage(
            2,
            "Our initial update estimated that roughly 321 Zephyr cloud customers experienced an outage in March 2024.",
        ),
        passage(3, _REPORT),
    ]
    assert check(_FINAL, *docs) == ["p3", "irrelevant", "p3"]
    early = "Zephyr initially estimated that roughly 321 cloud customers experienced the March 2024 outage."
    assert check(early, *docs) == ["irrelevant", "p2", "irrelevant"]
    assert check(_FINAL, passage(1, _REPORT.replace("321", "500"))) == ["opposes"]


@pytest.mark.parametrize(
    "text",
    [
        _REPORT.replace("321", "about 321"),
        _REPORT.replace("we counted", "we did not count"),
        _REPORT.replace("we counted", "we might have counted"),
        _REPORT.replace("we counted", "we falsely claimed we counted"),
        _REPORT.replace("March", "April"),
        _REPORT.replace("customers", "accounts"),
        _REPORT.replace("321 affected customers", "321 customers who recovered"),
        _REPORT.replace("321 affected customers", "321 customers in a survey"),
        _REPORT.replace("the March 2024 outage", "Aster's outage in March 2024"),
        _REPORT + " The earlier estimate in January 2024 used another population.",
        _REPORT + " Our initial estimate was 123 customers.",
        _REPORT.replace("321 affected customers", "321 sites and 12 customers"),
        _REPORT.replace(
            "321 affected customers", "321 affected customers and 13 affected customers"
        ),
    ],
)
def test_unbound_reports_cannot_support_or_dispute(text):
    assert check(_FINAL, passage(1, text))[0] in {"unclear", "irrelevant"}


def test_qualified_population_count():
    claim = "The June 2020 Atlas service outage affected about 1,200 new user accounts."
    own = "Atlas's June 2020 service incident disrupted service. We estimate that the loss affected about 1200 new user accounts and 50 projects."
    news = "Atlas's postmortem puts the impact of its June 2020 service outage at roughly 1200 new user accounts."
    docs = [passage(1, own, "Atlas"), passage(2, news, "News"), passage(3, own, "Other")]
    assert check(claim, *docs) == ["p1", "p1", "irrelevant"]
    assert check(claim.replace("new ", ""), *docs) == ["irrelevant"] * 3


def test_named_credit_and_region_are_required():
    original = passage(1, _IMPACT)
    report = passage(2, _NEWS, "Press", ["p1"])
    assert check(_COMMAND, report, original) == ["p1", "p1"]
    assert check(_COMMAND, original) == ["unclear"]
    for changed in (
        _NEWS.replace("Zephyr", "Rain"),
        _NEWS.replace("UK-WEST", "UK-EAST"),
        _NEWS.replace("Queue", "Docs"),
        _NEWS.replace("took", "never took"),
    ):
        assert all(
            v in {"irrelevant", "unclear"}
            for v in check(_COMMAND, original, passage(2, changed, "Press", ["p1"]))
        )


def test_disruptions_can_be_distinct_under_one_operator():
    claim = "Operational changes disrupted service in UK-WEST."
    a = passage(1, _IMPACT)
    b = passage(2, _NEWS, "Press", ["p1"])
    c = passage(
        3,
        "During our July 2024 UK-WEST outage, automated scaling triggered connection churn. Service requests suffered delays.",
    )
    assert check(claim, b, c, a, scope="direction") == ["p1", "p3", "p1"]
    assert check(claim.replace("UK-WEST", "US-NORTH"), c, scope="direction") == ["unclear"]


def test_percentage_is_bound_to_network():
    claim = "In July 2022, 67% of Zephyr's network returned errors after a customer configuration change."
    own = "In July 2022 a customer configuration change exposed a defect. We observed errors across 67% of the Zephyr network."
    repeat = "Zephyr attributed its July 2022 outage to a customer's valid settings change. It said 67% of its network returned errors."
    assert check(claim, passage(1, repeat, "News"), passage(2, own)) == ["p2", "p2"]
    assert check(claim, passage(1, own.replace("network", "accounts"))) == ["unclear"]
    assert check(claim, passage(1, repeat, "News", ["p7"]), passage(2, own)) == ["unclear", "p2"]


def test_duplicate_reports_and_unknown_claims():
    original = passage(1, _REPORT)
    other = passage(2, _REPORT.replace("review", "report"))
    other.url = original.url + "#data"
    assert check(_FINAL, other, original) == ["p1", "p1"]
    assert classify(packet("The service was fast.", original)) is None
    assert classify(packet(_FINAL + " For active subscribers only.", original)) is None


def test_direct_distinct_reports_and_duplicate_pages():
    claim = "Configuration changes disrupted content delivery networks."
    text = "In August 2024 a configuration change disrupted our content delivery network."
    first = passage(1, text)
    repeat = passage(2, text, "Media")
    separate = passage(3, text.replace("August", "June"), "Distinct", ["p1"])
    mirror = passage(4, text + " We counted errors.", "Other")
    mirror.url = first.url + "#anchor"
    assert check(claim, first, repeat, separate, mirror, scope="direction") == [
        "p1",
        "p1",
        "p3",
        "p1",
    ]
