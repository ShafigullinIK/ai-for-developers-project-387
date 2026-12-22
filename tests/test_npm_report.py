import pytest

from scripts.npm_report import findings

ADVISORY = {
    "title": "Example advisory",
    "url": "https://github.com/advisories/GHSA-1234-abcd-5678",
    "source": 1234,
    "severity": "moderate",
    "range": "<2",
}
LOCK = {
    "packages": {
        "node_modules/lib": {"version": "1.1.0", "dev": True},
        "node_modules/app/node_modules/lib": {"version": "1.0.0"},
    }
}


def report(**entries):
    return {
        "auditReportVersion": 2,
        "metadata": {"vulnerabilities": {"total": len(entries)}},
        "vulnerabilities": entries,
    }


def test_indirect_packages_and_repeated_advisories_share_one_finding():
    data = report(
        tool={"via": ["app"]},
        app={"via": ["lib"]},
        lib={"via": [ADVISORY, ADVISORY], "nodes": list(LOCK["packages"])},
    )
    assert findings(data, LOCK, 1) == {
        "GHSA-1234-abcd-5678": {
            "package": "lib",
            "title": "Example advisory",
            "severity": "moderate",
            "range": "<2",
            "versions": ["1.0.0", "1.1.0"],
            "dev_only": False,
            "url": ADVISORY["url"],
        }
    }


def test_dev_only_source_without_ghsa():
    entry = {**ADVISORY, "url": "https://www.npmjs.com/advisories/1234"}
    data = report(lib={"via": [entry], "nodes": ["node_modules/lib"]})
    result = findings(data, LOCK, 1)
    assert result["npm-1234"]["dev_only"] is True
    assert result["npm-1234"]["versions"] == ["1.1.0"]


def test_valid_empty_audit():
    assert findings(report(), LOCK, 0) == {}


@pytest.mark.parametrize(
    ("data", "code"),
    [
        ({"error": {"code": "ENOTFOUND"}}, 1),
        (report(), 1),
        (report(), 2),
        ({**report(), "metadata": {}}, 0),
        ({**report(), "vulnerabilities": {"app": {"via": ["lib"]}}}, 0),
        (report(lib={"via": ["missing"]}), 1),
        (report(lib={"via": ["lib"]}), 1),
        (report(lib={"via": [ADVISORY], "nodes": ["missing"]}), 1),
    ],
)
def test_missing_or_inconsistent_data_fails_audit(data, code):
    with pytest.raises(ValueError):
        findings(data, LOCK, code)
