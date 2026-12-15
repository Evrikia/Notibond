"""Local foreground supervisor. Run after building web/dist."""

import os, sys, subprocess, signal, time
from server.db import migrate, root


def main():
    if not (root / "web/dist/index.html").exists():
        raise SystemExit("Run npm ci and npm run build inside web first.")
    migrate()
    jobs = [
        ["server.worker"],
        ["server.discovery"],
        ["server.media"],
        [
            "uvicorn",
            "server.api:app",
            "--host",
            os.getenv("HOST", "127.0.0.1"),
            "--port",
            os.getenv("PORT", "3000"),
        ],
    ]
    children = []

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        for args in jobs:
            env = os.environ.copy()
            if args[0] != "uvicorn":
                for key in ("SOURCE_BUNDLE", "TRANSLATE_KEY", "TRANSLATE_URL"):
                    env.pop(key, None)
            children.append(
                subprocess.Popen([sys.executable, "-m", *args], cwd=root, env=env)
            )
        while True:
            for p in children:
                if p.poll() is not None:
                    raise SystemExit(f"Service exited: {p.args}")
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        for p in children:
            if p.poll() is None:
                p.terminate()
        for p in children:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
