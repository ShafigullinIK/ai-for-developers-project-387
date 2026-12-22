"""Turn npm audit v2 dependency chains into distinct advisory records."""

import re


def _advisory_link(entry):
    ghsa = re.fullmatch(
        r"https://github\.com/advisories/(GHSA-[A-Za-z0-9-]+)", entry.get("url") or ""
    )
    if ghsa:
        return ghsa[1], entry["url"]
    source = entry.get("source")
    if type(source) is int and source > 0:
        return f"npm-{source}", f"https://www.npmjs.com/advisories/{source}"
    raise ValueError("Missing npm advisory identifier")


def findings(report, lock, exit_code):
    """Reject unusable audit results instead of recording a clean report."""
    try:
        packages = report["vulnerabilities"]
        total = report["metadata"]["vulnerabilities"]["total"]
        if (
            report["auditReportVersion"] != 2
            or "error" in report
            or not isinstance(packages, dict)
            or type(total) is not int
            or total != len(packages)
            or exit_code != int(bool(packages))
        ):
            raise ValueError("Inconsistent npm audit status or report")

        result = {}
        for package, info in packages.items():
            via = info["via"]
            if not isinstance(via, list) or not via:
                raise ValueError("Missing npm advisory chain")
            for entry in via:
                # Strings point to other affected packages in this same report.
                if isinstance(entry, str):
                    if entry not in packages:
                        raise ValueError("Unknown package in npm advisory chain")
                    continue
                key, url = _advisory_link(entry)
                nodes = [lock["packages"][path] for path in info["nodes"]]
                versions = {node["version"] for node in nodes}
                fields = [package, entry["title"], entry["severity"], entry["range"]]
                if not versions or not all(
                    isinstance(s, str) and s.strip() for s in [*fields, *versions]
                ):
                    raise ValueError("Incomplete npm advisory")
                result[key] = {
                    "package": package,
                    "title": entry["title"],
                    "severity": entry["severity"],
                    "range": entry["range"],
                    "url": url,
                    "versions": sorted(versions),
                    "dev_only": all(node.get("dev") is True for node in nodes),
                }

        if packages and not result:
            raise ValueError("No npm advisory found for affected packages")
        return result
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("Incomplete npm audit report or lockfile") from error
