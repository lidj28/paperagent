"""No labels, citation text, proposals or private records enter method ranking."""

import pytest


def test_abstract_only_cases_merge_repeated_citations_and_remove_invalid_and_seen_sources():
    from scripts.benchmark_method_retrieval import abstract_id, cases

    def abstract(topic):
        return f"We study {topic} in several languages. " + (
            "We use a multilingual encoder and test how well it works. " * 3
        )

    def row(source, target, positive):
        return {
            "citing_paper_abstracts": source,
            "cited_paper_abstracts": target,
            "inspirational": positive,
            "keyword": "cheating",
            "citation_text": "do not use this",
            "proposal": "hidden",
        }

    query, related, other, no_hit, known = map(
        abstract, ["graphs", "text", "music", "maps", "birds"]
    )
    rows = [
        row(query, related, "0"),
        row(query, related, "1"),
        row(query.upper(), related, "1"),
        row(query, other, "0"),
        row(query, query, "1"),
        row(query, ",", "1"),
        row(no_hit, related, "0"),
        row(known, related, "1"),
        row("incorrect id format for ARXIV", related, "1"),
    ]
    entries = list(cases(rows, excluded={abstract_id(known)}))
    assert len(entries) == 1
    source, pool, positives = entries[0]
    assert source == {"id": abstract_id(query), "title": "", "match_text": query.strip()}
    assert positives == {abstract_id(related)}
    assert {c["id"] for c in pool} == {abstract_id(related), abstract_id(other)}
    assert all(set(c) == {"id", "title", "match_text"} and not c["title"] for c in pool)


def test_recall_counts_only_known_method_citations_and_penalizes_missing_papers():
    from scripts.benchmark_method_retrieval import retrieval_metrics

    p = {"a", "b", "c"}
    assert retrieval_metrics([], p) == {"recall5": 0, "hit5": 0, "mrr10": 0, "recall10": 0}
    scores = retrieval_metrics(["no", "a", "b", "d", "e", "c"], p)
    assert scores["recall5"] == pytest.approx(2 / 3)
    assert scores["recall10"] == scores["hit5"] == 1
    assert scores["mrr10"] == 0.5
    with pytest.raises(ValueError):
        retrieval_metrics(["a", "a"], p)


def test_simulated_inputs_never_look_outside_the_source_abstract():
    from scripts.benchmark_method_retrieval import passages

    quote = "We apply two new encoders."
    note = "Our method uses memory banks."
    assert passages("A survey of football. " + quote + " " + note + " The results are good.") == (
        quote,
        note,
    )
    assert passages("Only one sentence.") == ("Only one sentence.", "Only one sentence.")


def test_no_leakage_between_reading_notes_and_joint_control(tmp_path):
    from scripts.benchmark_method_retrieval import rankings
    from src.services.database import DatabaseService
    from src.services.research_interests import overview

    seed = {
        "id": "seed",
        "title": "",
        "match_text": "We apply word alignment. Our method uses word alignment.",
    }
    pool = [
        {"id": "x", "title": "", "match_text": "We perform word alignment for multiple languages."}
    ]
    db = DatabaseService(tmp_path / "fresh.sqlite")
    ranked = rankings(db, seed, pool)
    assert set(ranked) == {"read", "read_both", "tfidf"}
    assert ranked["read_both"] == ["x"]
    assert overview(db)["counts"] == {"read": 1, "selections": 1, "notes": 1}
    with pytest.raises(ValueError):
        rankings(db, seed, pool)


def test_single_input_controls_measure_actual_parts_and_preserve_joint_ranking(
    tmp_path, monkeypatch
):
    from scripts import benchmark_method_retrieval as bench
    from src.services.database import DatabaseService
    from src.services.research_interests import automatic_sources
    from src.services.research_similarity import fingerprint

    seed = {
        "id": "seed",
        "title": "",
        "match_text": "We apply metric learning. Our method uses beam search.",
    }
    pool = [
        {"id": "x", "title": "", "match_text": "We use metric learning to train a bi-encoder."},
        {"id": "y", "title": "", "match_text": "We use beam search in machine translation."},
    ]
    observed = {}
    original = bench.recommend

    def capture(db):
        with db._connect() as conn:
            (s,), _, _ = automatic_sources(conn)
        rank = original(db)
        observed[s.selections, s.notes] = (s.emphasis, rank)
        return rank

    normal = bench.rankings(DatabaseService(tmp_path / "plain.db"), seed, pool)
    monkeypatch.setattr(bench, "recommend", capture)
    controlled = bench.rankings(DatabaseService(tmp_path / "extra.db"), seed, pool, controls=True)
    assert {k: controlled[k] for k in normal} == normal
    assert set(observed) == {(0, 0), (0, 1), (1, 0), (1, 1)}
    assert controlled["selection_only"] == observed[1, 0][1]
    assert controlled["note_only"] == observed[0, 1][1]
    for inputs, with_quote, with_note in [
        ((1, 0), True, False),
        ((0, 1), False, True),
        ((1, 1), True, True),
    ]:
        assert (fingerprint("metric learning") in observed[inputs][0]) is with_quote
        assert (fingerprint("beam search") in observed[inputs][0]) is with_note


def test_earlier_verification_excludes_every_later_abstract(tmp_path):
    import csv

    from scripts.benchmark_method_retrieval import evaluate

    def abstract(topic):
        return (
            "We study "
            + topic
            + ". "
            + ("We train a shallow network on carefully aligned translations. " * 3)
        )

    for split, pairs in [
        ("dev", [("dev", "cited-dev")]),
        ("test", [("test", "cited-test")]),
        (
            "train",
            [("dev", "x"), ("cited-dev", "x"), ("test", "x"), ("cited-test", "x"), ("new", "y")],
        ),
    ]:
        with (tmp_path / (split + "_chronological_df.csv")).open(
            "w", encoding="utf8", newline=""
        ) as f:
            w = csv.writer(f)
            w.writerow(["citing_paper_abstracts", "cited_paper_abstracts", "inspirational"])
            for src, dest in pairs:
                w.writerow([abstract(src), abstract(dest), "1"])
    report = evaluate(tmp_path, "train", controls=True)
    assert report["queries"] == report["positives"] == 1
    assert report["pool_range"] == [2, 2]
    assert not report["details"][0]["distinct_passages"]
    assert "selection_only" in report["summary"] and "note_only" in report["summary"]


def test_augmented_pool_masks_ids_excludes_seen_seeds_and_never_selects_on_labels():
    from scripts.benchmark_method_retrieval import abstract_id, augmented_cases

    def abstract(key):
        return (
            key
            + " We consider sequence tagging and propose an architecture for dense features." * 2
        )

    metadata = {f"2001.00{i:03d}": abstract(f"query {i}") for i in range(12)}
    rows = [
        {
            "citing_paper_id": key,
            "citing_paper_abstracts": "",
            "cited_paper_abstracts": abstract(f"candidate {i} {target}"),
            "inspirational": str(target),
            "proposal": "hidden proposal",
            "citation_text": "hidden citation",
        }
        for i, key in enumerate(metadata)
        for target in (0, 1)
    ]
    rows.append(
        dict(
            rows[0],
            citing_paper_abstracts=abstract("original"),
            cited_paper_abstracts=abstract("hidden"),
        )
    )
    seen = {abstract_id(metadata["2001.00000"])}
    data = list(augmented_cases(rows, metadata, seen))
    assert len(data) == 11
    assert len({src["id"] for src, _, _ in data}) == 11
    for src, pool, gold in data:
        assert src["id"] not in seen
        assert len(pool) in (4, 6)
        assert len(gold) == 1 and gold <= {p["id"] for p in pool}
        assert all(set(p) == {"id", "match_text", "title"} and not p["title"] for p in [src, *pool])
        assert "hidden" not in str((src, pool)) and "2001." not in str((src, pool))
    # No labels or row order may influence the pool.
    reversed_labels = [
        dict(r, inspirational=str(1 - int(r["inspirational"]))) for r in reversed(rows)
    ]
    assert [(s, p) for s, p, _ in data] == [
        (s, p) for s, p, _ in augmented_cases(reversed_labels, metadata, seen)
    ]
    with pytest.raises(ValueError, match="missing"):
        list(augmented_cases(rows, {}, seen))


def test_augmented_inputs_accept_only_public_ids_and_requested_abstracts():
    from scripts.prepare_mir_abstracts import missing_ids, parse_response

    keys = missing_ids(
        [
            {"citing_paper_id": key, "citing_paper_abstracts": source}
            for key, source in [
                ("1904.12345", ""),
                ("1904.12345", ""),
                ("1901.1745", ""),
                ("1905.00000", "already present"),
                ("private/path", ""),
            ]
        ]
    )
    assert keys == ["1901.1745", "1904.12345"]
    raw = (
        "<feed xmlns='http://www.w3.org/2005/Atom'>"
        + "".join(
            f"<entry><id>http://arxiv.org/abs/{k}v2</id><summary>{t}</summary></entry>"
            for k, t in [
                ("1904.12345", "topic    " * 25),
                ("1901.1745", "no data"),
                ("1802.00001", "unrelated" * 30),
            ]
        )
        + "</feed>"
    )
    assert parse_response(raw, keys) == {"1904.12345": ("topic " * 25).strip()}


def test_fusion_report_separates_replayed_content_and_treats_metrics_as_paired():
    from scripts.benchmark_method_retrieval import fusion_summary

    def query(s, n, both, distinct):
        return {
            "distinct_passages": distinct,
            "metrics": {
                k: {"recall5": v}
                for k, v in (("selection_only", s), ("note_only", n), ("read_both", both))
            },
        }

    results = [query(1, 1, 1, False), query(0.5, 0, 0, True), query(0, 0.5, 1, True)]
    report = fusion_summary(results)
    assert report["distinct"]["vs_selection"] == {"better": 1, "same": 0, "worse": 1}
    assert report["distinct"]["recall5"] == {
        "selection_only": 0.25,
        "note_only": 0.25,
        "read_both": 0.5,
    }
    assert report["repeated"]["vs_note"]["same"] == 1
    assert "repeated" not in fusion_summary(results[1:])
