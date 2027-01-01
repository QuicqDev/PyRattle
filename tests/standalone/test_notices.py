"""Exercise offline notice collection against the standalone SPDX emitter."""

import runpy
import unittest
from hashlib import sha256
from pathlib import Path
from typing import Any

BUILD = Path(__file__).resolve().parents[2] / "standalone/build"
collect = runpy.run_path(str(BUILD / "notices.py"))["collect"]
emit = runpy.run_path(str(BUILD / "sbom.py"))["emit"]


def inventory():
    names = ["wrapper", "runtime", "memchr", "tables"]
    return emit(
        {"app": {name: b"mock" for name in names}},
        {name: {"package": name, "version": "1", "supplier": "Mock"} for name in names},
        {"app": b"payload"},
    )


IDS = {p["name"]: p["SPDXID"] for p in inventory()["packages"]}


def review(
    license_id: str, *required: str, choice: str | None = None
) -> dict[str, Any]:
    texts = {
        f"license-{choice or license_id}": f"Mock {choice or license_id} terms\r\n".encode(),
        "attribution": "© Mock author\n".encode(),
        **{key: f"Mock {key} record".encode() for key in required},
    }
    return {
        "version": "1",
        "license": license_id,
        **({"choice": choice} if choice else {}),
        **{
            key: key in required for key in ("notice", "changes", "source", "relinking")
        },
        "sha256": {key: sha256(data).hexdigest() for key, data in texts.items()},
        "texts": texts,
    }


def reviewed_terms():
    return {
        IDS["wrapper"]: review("MIT"),
        IDS["runtime"]: review(
            "Apache-2.0", "notice", "changes", "source", "relinking"
        ),
        IDS["memchr"]: review("MIT OR Unlicense", choice="MIT"),
        IDS["tables"]: review("Unicode-3.0"),
    }


class NoticeTests(unittest.TestCase):
    def test_generated_from_requires_declared_files(self):
        for inputs in (True, False):
            document = inventory()
            document["files"] = [
                file
                for file in document["files"]
                if file["SPDXID"].startswith("SPDXRef-Input-") != inputs
            ]
            with self.subTest(inputs=inputs):
                assert collect(document, reviewed_terms())["distributionBlocked"]

    def test_offline_bundle_preserves_exact_records_and_choices(self):
        terms = reviewed_terms()
        document = inventory()
        result = collect(document, terms)
        assert result["blocked"] == []
        assert result["distributionBlocked"] is False
        assert result["texts"] == {
            f"{package['SPDXID']}/{kind}.txt": data.decode()
            for package in document["packages"]
            for kind, data in terms[package["SPDXID"]]["texts"].items()
        }
        records = {entry["component"]: entry for entry in result["obligations"]}
        assert records["memchr"]["license"] == "MIT OR Unlicense"
        assert records["memchr"]["choice"] == "MIT"
        assert records["runtime"]["duties"] == [
            "license-Apache-2.0",
            "attribution",
            "notice",
            "changes",
            "source",
            "relinking",
        ]
        document["packages"].reverse()
        assert collect(document, terms) == result

    def test_missing_or_altered_text_withholds_entire_bundle(self):
        for kind in reviewed_terms()[IDS["runtime"]]["texts"]:
            for replacement in (None, b"tampered", b"\xff"):
                with self.subTest(kind=kind, replacement=replacement):
                    terms = reviewed_terms()
                    records = terms[IDS["runtime"]]["texts"]
                    if replacement is None:
                        del records[kind]
                    else:
                        records[kind] = replacement
                    result = collect(inventory(), terms)
                    assert result["distributionBlocked"] is True
                    assert result["texts"] == {}
                    assert result["blocked"] == [
                        {
                            "component": "runtime",
                            "SPDXID": IDS["runtime"],
                            "reason": f"missing or altered {kind}",
                        }
                    ]

    def test_dual_choice_must_be_explicit_permitted_and_match_pinned_text(self):
        for choice in (None, "Apache-2.0", "Unlicense"):
            with self.subTest(choice=choice):
                terms = reviewed_terms()
                terms[IDS["memchr"]]["choice"] = choice
                assert (
                    collect(inventory(), terms)["blocked"][0]["component"] == "memchr"
                )

    def test_reports_all_unresolved_components(self):
        terms = reviewed_terms()
        del terms[IDS["wrapper"]]
        del terms[IDS["runtime"]]["source"]
        terms[IDS["tables"]]["version"] = "2"
        del terms[IDS["memchr"]]["sha256"]
        result = collect(inventory(), terms)
        assert {item["component"] for item in result["blocked"]} == set(IDS)
        assert result["texts"] == {}

    def test_removed_package_blocks_even_with_complete_terms(self):
        terms = reviewed_terms()
        document = inventory()
        removed = document["packages"].pop()
        result = collect(document, terms)
        assert result["distributionBlocked"]
        assert result["blocked"][0]["component"] == removed["SPDXID"]
        assert collect({}, terms)["distributionBlocked"]

    def test_same_name_and_version_do_not_share_supplier_terms(self):
        terms = reviewed_terms()
        document = emit(
            {"app": {"a": b"a", "b": b"b"}},
            {
                "a": {"package": "wrapper", "version": "1", "supplier": "Mock"},
                "b": {"package": "wrapper", "version": "1", "supplier": "Other"},
            },
            {"app": b"payload"},
        )
        assert collect(document, terms)["blocked"][0]["component"] == "wrapper"
        for package in document["packages"]:
            terms[package["SPDXID"]] = review("MIT")
        assert len(collect(document, terms)["texts"]) == 4

    def test_conflicting_spdx_and_ambiguous_ids_block(self):
        terms = reviewed_terms()
        document = inventory()
        first, second, third, fourth = sorted(
            document["packages"], key=lambda p: p["name"]
        )
        missing = fourth["SPDXID"]
        first["licenseConcluded"] = "NONE"
        second["licenseDeclared"] = "NONE"
        fourth["SPDXID"] = third["SPDXID"]
        result = collect(document, terms)
        assert {item["component"] for item in result["blocked"]} == {
            first["name"],
            second["name"],
            fourth["name"],
            missing,
        }

    def test_alternative_with_its_own_license_and_no_applicable_notice(self):
        terms = reviewed_terms()
        terms[IDS["memchr"]] = review("MIT OR Unlicense", choice="Unlicense")
        terms[IDS["runtime"]] = review("Apache-2.0")
        result = collect(inventory(), terms)
        assert result["blocked"] == []
        assert "Mock Unlicense terms\r\n" in result["texts"].values()
        assert not any(path.endswith("/notice.txt") for path in result["texts"])

    def test_blank_text_is_unusable_even_when_pinned(self):
        terms = reviewed_terms()
        rule = terms[IDS["tables"]]
        rule["texts"]["attribution"] = "  "
        rule["sha256"]["attribution"] = sha256(b"  ").hexdigest()
        assert collect(inventory(), terms)["blocked"] == [
            {
                "component": "tables",
                "SPDXID": IDS["tables"],
                "reason": "missing or altered attribution",
            }
        ]

    def test_orphaned_output_blocks_redistribution(self):
        document = inventory()
        document["files"].append(
            {"SPDXID": "SPDXRef-Output-extra", "fileName": "extra"}
        )
        result = collect(document, reviewed_terms())
        assert result["distributionBlocked"] and not result["texts"]
        assert result["blocked"] == [
            {"component": "SPDXRef-Output-extra", "reason": "missing GENERATED_FROM"}
        ]

    def test_orphaned_input_blocks_redistribution(self):
        document = inventory()
        removed = document["packages"].pop()["SPDXID"]
        document["relationships"] = [
            edge
            for edge in document["relationships"]
            if edge["spdxElementId"] != removed
        ]
        result = collect(document, reviewed_terms())
        assert result["distributionBlocked"] and not result["texts"]
        assert "ownership" in result["blocked"][0]["reason"]
