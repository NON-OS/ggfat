"""Writes down what the 35B's draft heads guess from every position of four answers. python3 collect.py llama-server model.gguf

The server is the engine with probe.patch on top. At temperature 0 a guess never changes the text, so the guesses are written down and thrown
away: the model writes one token a pass, and any way of guessing can be worked out afterwards (guesses.py), without running it again."""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))

PORT, AHEAD, TOKENS = 8124, 8, 1000
ARGS = ["--lazy-mode", "on", "--load-mode", "mmap", "--jinja", "-c", "32768", "--spec-type", "draft-mtp", "--spec-draft-n-max", str(AHEAD),
        "--no-warmup", "--cache-ram", "0", "-np", "1", "--port", str(PORT)]


def parsed(text: str) -> dict:
    """The answer's tokens, and for each position the guesses after it: token, and the chance its head gave it."""
    tokens, guesses, place = [], [], None
    for line in text.splitlines():
        at, token, *ahead = line.split()
        if place is not None and int(at) != place + 1:
            raise ValueError(f"position {at} follows {place}: a guess was kept")
        place = int(at)
        tokens.append(int(token))
        guesses.append([[int(a), round(float(p), 3)] for a, p in (g.split(":")[:2] for g in ahead)])
    return {"tokens": tokens, "guesses": guesses}


def that_count(run: dict) -> dict:
    """The same without the guesses after the first wrong one, which decide nothing. Two are always kept, what the engine makes."""
    kept = []
    for at, ahead in enumerate(run["guesses"]):
        n = 0
        while n < len(ahead) and run["tokens"][at + 1 + n:at + 2 + n] == [ahead[n][0]]:
            n += 1
        kept.append(ahead[:max(n + 1, 2)])
    return {**run, "guesses": kept}


def ask(server: str, model: str, prompt: str, notes: Path) -> str:
    with subprocess.Popen([server, "-m", model, *ARGS], env={**os.environ, "SPEC_PROBE": str(notes)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as engine:
        try:
            while True:
                if engine.poll() is not None:
                    raise SystemExit("the engine did not start")
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2)
                    break
                except OSError:
                    time.sleep(1)
            body = {"messages": [{"role": "user", "content": prompt}], "max_tokens": TOKENS, "temperature": 0, "cache_prompt": False,
                    "chat_template_kwargs": {"enable_thinking": False}}
            request = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", json.dumps(body).encode(), {"content-type": "application/json"})
            with urllib.request.urlopen(request, timeout=7200) as answer:
                return json.load(answer)["choices"][0]["message"]["content"]
        finally:
            engine.terminate()


def main() -> None:
    import speed
    notes, out = HERE / "notes.txt", {}
    for name, prompt in speed.PROMPTS.items():
        answer = ask(sys.argv[1], sys.argv[2], prompt, notes)
        out[name] = {**that_count(parsed(notes.read_text())), "answer": answer}
        print(name, len(out[name]["tokens"]), flush=True)
    notes.unlink()
    (HERE / "guesses.json").write_text(json.dumps(out, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
