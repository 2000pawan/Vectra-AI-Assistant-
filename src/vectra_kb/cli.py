from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import ConfigError, Settings


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="vectra-kb", description="Vectra IT KB assistant")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check-config", help="validate environment configuration")
    sub.add_parser("ingest", help="index the KB into ChromaDB")
    ask = sub.add_parser("ask", help="ask one question")
    ask.add_argument("question")
    ask.add_argument("--trace", action="store_true", help="also print retrieval debug info")
    ev = sub.add_parser("eval", help="run the evaluation set")
    ev.add_argument("--cases", default="eval/cases.json", type=Path)
    srv = sub.add_parser("serve", help="start the web app (API + chat UI)")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", default=8000, type=int)
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.cmd == "check-config":
            s = Settings.from_env()
            print(
                f"OK: chat={s.chat_model} embed={s.embedding_model} kb={s.kb_dir} "
                f"chroma={s.chroma_path} statuses={s.kb_statuses} "
                f"top_k={s.top_k} min_score={s.min_score}"
            )
            return 0

        if args.cmd == "serve":
            Settings.from_env()  # fail fast with a clear message before the server starts
            import uvicorn

            uvicorn.run("vectra_kb.api:app", host=args.host, port=args.port)
            return 0

        from .factory import build_assistant, build_embedder, build_store, setup_logging

        settings = Settings.from_env()
        setup_logging(settings.log_level)

        if args.cmd == "ingest":
            from .ingest import run_ingest

            print(run_ingest(settings, build_embedder(settings), build_store(settings)).render())
            return 0

        assistant = build_assistant(settings)
        if args.cmd == "ask":
            result, trace = assistant.answer_with_trace(args.question)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            if args.trace:
                print(json.dumps(trace, indent=2, ensure_ascii=False), file=sys.stderr)
            return 0

        from .evaluate import load_cases, run_eval

        report = run_eval(assistant, load_cases(args.cases))
        return 0 if report["all_pass"] else 1
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
