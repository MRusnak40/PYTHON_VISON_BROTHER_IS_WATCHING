"""Jednorázově přečte oficiální Codex limity a předá je backendu. Žádné AI úkoly.

Spouští se pouze výslovně na vývojovém PC, nikdy v EDGE ani backend kontejneru.
Používá existující přihlášení Codexu, neotevírá auth.json a neresetuje limity.
"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from queue import Empty, Full, Queue
import shutil
import subprocess
from threading import Thread
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


MAX_MESSAGE_BYTES = 1024 * 1024


def read_limits():
    executable = shutil.which(os.environ.get("CODEX_EXECUTABLE", "codex"))
    if not executable or (os.name == "nt" and Path(executable).suffix.lower() != ".exe"):
        raise RuntimeError("Nastav CODEX_EXECUTABLE na existujici codex.exe / codex binarku.")
    messages = Queue(maxsize=32)
    process = subprocess.Popen(
        [executable, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, shell=False,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )

    def receive():
        try:
            while True:
                line = process.stdout.readline(MAX_MESSAGE_BYTES + 1)
                if not line:
                    messages.put_nowait(None)
                    return
                if len(line) > MAX_MESSAGE_BYTES:
                    messages.put_nowait(None)
                    return
                messages.put_nowait(json.loads(line))
        except (OSError, ValueError, Full):
            # Chyba čtení se projeví odpojením/timeoutem; žádné citlivé raw zprávy do logu.
            return

    reader = Thread(target=receive, name="codex-usage-read", daemon=True)

    def send(message):
        process.stdin.write(json.dumps(message, separators=(",", ":")).encode() + b"\n")
        process.stdin.flush()

    def rpc(request_id, method, params=None):
        message = {"id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        send(message)
        deadline = monotonic() + 15
        while True:
            try:
                response = messages.get(timeout=max(0, deadline - monotonic()))
            except Empty:
                raise RuntimeError("Codex nevratil limity v casovem limitu.") from None
            if not isinstance(response, dict):
                raise RuntimeError("Codex ukoncil spojeni nebo vratil neplatnou zpravu.")
            if response.get("id") == request_id and "method" not in response:
                if "error" in response:
                    raise RuntimeError("Codex limity nejsou dostupne; over prihlaseni v Codexu.")
                result = response.get("result")
                if not isinstance(result, dict):
                    raise RuntimeError("Neplatna odpoved Codexu.")
                return result
            if "id" in response and "method" in response:
                # Tento pomocník neumí schvalovat ani vykonávat žádné serverové operace.
                send({"id": response["id"], "error": {"code": -32601, "message": "Unsupported"}})

    try:
        reader.start()
        rpc(1, "initialize", {"clientInfo": {"name": "vision_usage", "version": "0.1.0"},
                              "capabilities": None})
        send({"method": "initialized"})
        limits = rpc(2, "account/rateLimits/read")
        observed_at = datetime.now(timezone.utc).isoformat()

        def bucket_fields(bucket):
            if not isinstance(bucket, dict):
                return bucket  # Neplatný údaj backend odmítne; nesmí znamenat povolení.
            return {key: bucket[key] for key in
                    ("primary", "secondary", "individualLimit", "spendControlReached",
                     "rateLimitReachedType") if key in bucket}

        # Nepřenášíme identitu účtu, kredity, nabídky ani reset kredity.
        result = {"ordinaryUsageAllowed": limits.get("ordinaryUsageAllowed"),
                  "rateLimits": bucket_fields(limits.get("rateLimits"))}
        buckets = limits.get("rateLimitsByLimitId")
        if isinstance(buckets, dict):
            result["rateLimitsByLimitId"] = {key: bucket_fields(bucket) for key, bucket in buckets.items()}
        elif buckets is not None:
            raise RuntimeError("Neplatne skupiny limitu Codexu.")
        return observed_at, result
    finally:
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if reader.ident is not None:
            reader.join(timeout=2)
        process.stdout.close()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Bearer token se nesmí přeposlat na cíl přesměrování.
        raise HTTPError(req.full_url, code, "Presmerovani neni povolene.", headers, fp)


def publish_usage():
    token = os.environ.get("CODING_API_AGENT_TOKEN", "")
    endpoint = os.environ.get("CODING_API_URL", "http://127.0.0.1:8000").rstrip("/")
    target = urlsplit(endpoint)
    local = target.hostname in ("localhost", "127.0.0.1", "::1")
    if (len(token) < 32 or target.username or target.password or target.query or target.fragment
            or not target.hostname or (target.scheme != "https" and not (target.scheme == "http" and local))):
        raise RuntimeError("Nastav token agenta a HTTPS URL backendu (HTTP pouze na loopbacku).")
    observed_at, limits = read_limits()
    payload = {"observed_at": observed_at, "limits": limits}
    body = json.dumps(payload, separators=(",", ":")).encode()
    if len(body) > MAX_MESSAGE_BYTES:
        raise RuntimeError("Prilis velka odpoved Codexu.")
    request = Request(endpoint + "/coding/usage", data=body, method="POST",
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=10) as response:
        status = json.loads(response.read(MAX_MESSAGE_BYTES + 1))
    # Pouze normalizovaný stav, ne přihlašovací údaje či raw odpověď app-serveru.
    print(json.dumps({key: status.get(key) for key in ("allowed", "reason", "remaining_percent")},
                     separators=(",", ":")))


if __name__ == "__main__":
    try:
        publish_usage()
    except HTTPError as error:
        raise SystemExit(f"Backend odmitl zpravu o spotrebe (HTTP {error.code}).") from None
    except (OSError, RuntimeError, ValueError, URLError):
        raise SystemExit("Spotrebu nelze aktualizovat. Over konfiguraci, prihlaseni Codexu a dostupnost backendu.") from None
