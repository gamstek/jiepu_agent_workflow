"""Start the real controlled workflow using the existing read-only web console."""
import argparse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/default.py")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8006)
    parser.add_argument("--result-dir", default="result/workflow")
    parser.add_argument("--history-dir", default="result/workflow_history")
    args = parser.parse_args()
    import uvicorn
    from macfin.web.workflow_app import create_workflow_app
    app = create_workflow_app(config_path=args.config, result_dir=args.result_dir, history_dir=args.history_dir)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
