"""Reproduce the PDF.js selection experiment. Dry run by default.

Run from the project root with python -m scripts.benchmark_pdf_selection --help.
Only --live contacts a provider. Never write request headers, prompts or reasoning to disk.
"""

import argparse
import getpass
import hashlib
import json
import random
import re
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

import httpx

from src.models.pdf_chat import MAX_SELECTION_RADIUS, SelectionWindow
from src.services.pdf_selection import quick_ask_prompts, select_context

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "pdf_selection_cases.json"
OUT = ROOT / ".scratch" / "selection-live"
_REMOVED = re.compile(r"[\u00ad\u200B\uFEFF]|(?<=[A-Za-z]{2})-[ \t]*\r?\n\s*(?=[a-z])")


def clean(text: str) -> str:
    return " ".join(_REMOVED.sub("", text).split())


def anchor(q, text):
    # Project the normalized occurrence back to raw offsets, before cutting the
    # context. The reader cuts a DOM Range first and only then cleans the window.
    chars, offsets = [], []
    pos = 0
    for gap in [*_REMOVED.finditer(text), None]:
        end = gap.start() if gap else len(text)
        for i in range(pos, end):
            c = text[i]
            if c.isspace():
                if not chars or chars[-1] == " ":
                    continue
                c = " "
            chars.append(c)
            offsets.append(i)
        pos = gap.end() if gap else end
    normalized = "".join(chars)
    found = list(re.finditer(re.escape(q["start"]), normalized))
    occurrence = q.get("occurrence", 1)
    if not 1 <= occurrence <= len(found):
        raise ValueError(f"Missing selection {q['id']}")
    hit = found[occurrence - 1]
    end = hit.end()
    if "end" in q:
        end = normalized.index(q["end"], end) + len(q["end"])
    return offsets[hit.start()], offsets[end - 1] + 1


def sample(q, page, arm):
    raw = page["text"]
    start, end = anchor(q, raw)
    selected = clean(raw[start:end])
    limit = MAX_SELECTION_RADIUS if arm == "auto" else int(arm)
    if not 0 <= limit <= MAX_SELECTION_RADIUS:
        raise ValueError("Window outside the supported range")
    # String.slice in the reader counts UTF-16 code units. Truncate the two
    # edges the same way, dropping a partial surrogate for a math symbol.
    before = raw[max(0, start - limit) : start].encode("utf-16-le")
    after = raw[end : end + limit].encode("utf-16-le")
    window = SelectionWindow(
        before=clean(before[-2 * limit :].decode("utf-16-le", errors="ignore")),
        after=clean(after[: 2 * limit].decode("utf-16-le", errors="ignore")),
    )
    if arm == "auto":
        window = select_context(q["action"], selected, window)
    title = page["title"]
    page_no = int(q["page"].split(":")[1])
    system, user = quick_ask_prompts(
        title,
        q["action"],
        selected,
        page_no,
        window,
        q.get("question"),
        q.get("history"),
    )
    prompt = system + "\n\n" + user
    # Only the published paper's content is checked. A rubric or question that
    # happens to contain an answer must not count towards the evidence metric.
    visible = " ".join((window.before, selected, window.after))
    return {
        "id": q["id"],
        "arm": arm,
        "action": q["action"],
        "page": q["page"],
        "before": len(window.before),
        "after": len(window.after),
        "covered": all(t in visible for t in q["evidence"]) if q["evidence"] else None,
        "prompt": prompt,
        "chars": len(prompt),
        "digest": hashlib.sha256(prompt.encode()).hexdigest()[:16],
    }


def schedule(keys, arms, seed):
    rng = random.Random(seed)
    order = list(keys)
    rng.shuffle(order)
    result = []
    for i, key in enumerate(order):
        if i % len(arms) == 0:
            perm = list(arms)
            rng.shuffle(perm)
        result.extend((key, arm) for arm in perm)
        perm = perm[1:] + perm[:1]
    return result


class Measure:
    """Collect only visible deltas and final provider usage, never hidden reasoning."""

    def __init__(self):
        self.answer = ""
        self.chunks = 0
        self.first = None
        self.done = False
        self.model = None
        self.error = None
        self.usage = {}

    def feed(self, event, elapsed_ms):
        kind = event.get("type")
        response = event.get("response") or event
        self.model = response.get("model") or self.model
        self.usage = response.get("usage") or self.usage
        if kind in {"response.failed", "response.incomplete", "error"} or event.get("error"):
            self.error = kind or "api_error"
        if kind == "response.completed":
            self.done = True
        text = event.get("delta") if kind == "response.output_text.delta" else None
        if event.get("choices"):
            ch = event["choices"][0]
            text = (ch.get("delta") or {}).get("content")
            stop = ch.get("finish_reason")
            if stop:
                self.done = stop == "stop"
                if not self.done:
                    self.error = stop
        if text:
            if text.strip():
                self.chunks += 1
                if self.first is None:
                    self.first = elapsed_ms
            self.answer += text

    def result(self, elapsed_ms):
        u = self.usage
        # Some compatibility endpoints synthesize an all-zero usage object.
        # A non-empty prompt and a non-empty reply cannot both cost zero tokens.
        if (
            not any(
                u.get(k)
                for k in (
                    "input_tokens",
                    "prompt_tokens",
                    "output_tokens",
                    "completion_tokens",
                    "total_tokens",
                    "prompt_cache_hit_tokens",
                )
            )
            and u.get("total_tokens") == 0
        ):
            u = {}
        inputs = u.get("input_tokens_details") or u.get("prompt_tokens_details") or {}
        outputs = u.get("output_tokens_details") or u.get("completion_tokens_details") or {}
        ok = self.done and self.first is not None and not self.error
        return {
            "ok": ok,
            "ttft_ms": self.first,
            "chunks": self.chunks,
            "end_ms": elapsed_ms,
            "in": u.get("input_tokens", u.get("prompt_tokens")),
            "out": u.get("output_tokens", u.get("completion_tokens")),
            "total": u.get("total_tokens"),
            "cached": inputs.get("cached_tokens", u.get("prompt_cache_hit_tokens")),
            "reasoning": outputs.get("reasoning_tokens"),
            "returned_model": self.model,
            "answer": self.answer.strip(),
            "error": None if ok else self.error or "missing_completion_or_text",
        }


def target(base: str):
    """Read a credential for only the endpoint explicitly named by the operator."""
    url = urlsplit(base)
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.query
        or url.fragment
        or url.username is not None
    ):
        raise ValueError("Invalid provider base URL")
    if url.scheme == "http" and url.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Non-local http connections are not supported")
    key = getpass.getpass("Benchmark key: ").strip()
    if not key:
        raise ValueError("Missing API key")
    return base.rstrip("/"), key


def run_one(client, prompt, api, model, timeout, *, disable_thinking=False):
    if api == "responses":
        path = "responses"
        body = {
            "model": model,
            "stream": True,
            "store": False,
            "max_output_tokens": 8192,
            "input": [{"role": "user", "content": prompt}],
        }
    else:
        path = "chat/completions"
        body = {
            "model": model,
            "stream": True,
            "max_tokens": 8192,
            "messages": [{"role": "user", "content": prompt}],
            "stream_options": {"include_usage": True},
        }
        if disable_thinking:
            body["thinking"] = {"type": "disabled"}
    state = Measure()
    start = perf_counter()

    def elapsed_ms():
        return round(1000 * (perf_counter() - start))

    try:
        with client.stream("POST", path, json=body, timeout=timeout) as r:
            if r.status_code != 200:
                state.error = f"http_{r.status_code}"
            else:
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    if payload:
                        state.feed(json.loads(payload), elapsed_ms())
                    if state.error or (state.done and state.usage):
                        break
    except (httpx.HTTPError, ValueError) as exc:
        state.error = type(exc).__name__
    return state.result(elapsed_ms())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=Path, default=OUT / "pages.json")
    parser.add_argument("--cases", type=Path, default=FIXTURES)
    parser.add_argument(
        "--tokenizer",
        type=Path,
        help="Use local tokenizer.json to count text only, excluding chat wrappers.",
    )
    parser.add_argument(
        "--live", action="store_true", help="Send the public excerpts and incur model usage"
    )
    parser.add_argument("--base-url", help="Provider API base URL, e.g. http://127.0.0.1:8791/v1")
    parser.add_argument(
        "--model", help="Model identifier on this provider. Required for live calls."
    )
    parser.add_argument("--api", choices=("chat", "responses"), default="chat")
    parser.add_argument(
        "--disable-thinking",
        action="store_true",
        help="Request non-thinking mode on supported DeepSeek chat endpoints.",
    )
    parser.add_argument("--arms", nargs="+", default=["0", "160", "360", "720", "auto"])
    parser.add_argument("--ids", nargs="+")
    parser.add_argument("--seed", type=int, default=1224)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path, default=OUT / "results.jsonl")
    parser.add_argument("--timeout", type=int, default=50)
    args = parser.parse_args()
    if args.disable_thinking and args.api != "chat":
        parser.error("--disable-thinking requires --api chat.")
    questions = {q["id"]: q for q in json.loads(args.cases.read_text(encoding="utf-8"))}
    pages = json.loads(args.pages.read_text(encoding="utf-8"))
    tasks = []
    for qid, arm in schedule(args.ids or list(questions), args.arms, args.seed):
        q = questions[qid]
        tasks.append(sample(q, pages[q["page"]], arm))
    if args.tokenizer:
        from tokenizers import Tokenizer

        tokenizer = Tokenizer.from_file(str(args.tokenizer))
        tokenizer.no_padding()
        tokenizer.no_truncation()
        for task in tasks:
            task["text_tokens"] = len(
                tokenizer.encode(task["prompt"], add_special_tokens=False).ids
            )
    for arm in args.arms:
        rows = [t for t in tasks if t["arm"] == arm]
        found = [t["covered"] for t in rows if t["covered"] is not None]
        avg = sum(t["chars"] for t in rows) / len(rows)
        line = f"{arm}: evidence {sum(found)}/{len(found)}, mean {avg:.0f} characters"
        if args.tokenizer:
            tokens = sum(t["text_tokens"] for t in rows) / len(rows)
            line += f", {tokens:.1f} prompt text tokens"
        print(line)
    if not args.live:
        return
    if not args.model or not args.base_url:
        parser.error("Specify --model and --base-url to run a live benchmark.")
    url, key = target(args.base_url)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    run = {"source": url, "model": args.model, "api": args.api, "seed": args.seed}
    if args.disable_thinking:
        run["disable_thinking"] = True
    completed = set()
    if args.output.exists():
        for line in args.output.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if (
                not run.items() <= row.items()
                or bool(row.get("disable_thinking")) != args.disable_thinking
            ):
                parser.error("Output file belongs to another experiment.")
            if row["ok"]:
                completed.add((row["id"], row["arm"], row["digest"]))
    todo = [t for t in tasks if (t["id"], t["arm"], t["digest"]) not in completed][: args.limit]
    failures = 0
    incomplete = False
    headers = {"Authorization": "Bearer " + key}
    with httpx.Client(base_url=url + "/", headers=headers, trust_env=False) as client:
        for n, item in enumerate(todo, 1):
            prompt = item.pop("prompt")
            started = datetime.now(UTC).isoformat(timespec="seconds")
            result = run_one(
                client,
                prompt,
                args.api,
                args.model,
                args.timeout,
                disable_thinking=args.disable_thinking,
            )
            row = {**run, **item, "started": started, **result}
            with args.output.open("a", encoding="utf-8") as out:
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(
                f"{n}/{len(todo)} {row['id']} {row['arm']} {row['ttft_ms']}ms "
                f"{row['in']}+{row['out']} {row['error'] or 'OK'}",
                flush=True,
            )
            failures = 0 if row["ok"] else failures + 1
            incomplete |= not row["ok"]
            if failures >= 3 or row["error"] in {"http_401", "http_403", "http_429"}:
                raise SystemExit(
                    "Run paused after provider errors. Previous successes are retained."
                )
    if incomplete:
        raise SystemExit("Some requests were unsuccessful. See per-request results.")


if __name__ == "__main__":
    main()
