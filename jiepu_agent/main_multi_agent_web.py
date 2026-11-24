import argparse

import uvicorn

from main_multi_agent import DEFAULT_SYSTEM_PROMPT
from macfin.web import create_app


def parse_args():
    parser = argparse.ArgumentParser(
        description="Run optional web console for interactive multi-agent stock analysis."
    )
    parser.add_argument("--config", default="config/default.py", help="Path to config file.")
    parser.add_argument("--system-prompt", default=DEFAULT_SYSTEM_PROMPT, help="System prompt for main agent.")
    parser.add_argument("--workspace", default=None, help="Workspace directory. If omitted, each session defaults to <session result dir>/workspace.")
    parser.add_argument("--memory", default="memory", help="Memory directory.")
    parser.add_argument("--sub-agent-spec", default="config/default_sub_agents.json", help="Path to the sub-agent spec JSON file.")
    parser.add_argument("--max-steps", type=int, default=40, help="Max ReAct steps per turn.")
    parser.add_argument("--quiet", dest="quiet", action="store_true", default=True, help="Disable verbose logs from agents.")
    parser.add_argument("--no-quiet", dest="quiet", action="store_false", help="Enable verbose logs from agents.")
    parser.add_argument("--max-print-chars", type=int, default=1200, help="Max chars printed in verbose mode.")
    parser.add_argument("--result-dir", default="result/multi_agent", help="Result directory root.")
    parser.add_argument("--history-dir", default="result/history", help="Persistent history directory root.")
    parser.add_argument("--host", default="127.0.0.1", help="Web server host.")
    parser.add_argument("--port", type=int, default=8000, help="Web server port.")
    parser.add_argument("--log-level", default="debug", help="Uvicorn log level: critical/error/warning/info/debug/trace.")
    return parser.parse_args()


def main():
    args = parse_args()
    app = create_app(
        config_path=args.config,
        system_prompt=args.system_prompt,
        workspace=args.workspace,
        memory=args.memory,
        result_dir=args.result_dir,
        history_dir=args.history_dir,
        max_steps=args.max_steps,
        verbose=not args.quiet,
        max_print_chars=args.max_print_chars,
        sub_agent_spec_path=args.sub_agent_spec,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level=args.log_level)


if __name__ == "__main__":
    main()
