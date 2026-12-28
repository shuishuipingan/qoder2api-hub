"""Exercise the real HTTP/SSE handler with one lease and a synthetic 504."""
import http.client
import json
import os
import socket
import sys
import tempfile
import threading
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _suite_head import bootstrap, check, declare_suite, finish

P, A = bootstrap()
declare_suite(__file__, ["qoder_proxy.py"])


def frame(body, status=200):
    return ("data: " + json.dumps({"statusCodeValue": status,
            "body": json.dumps(body)}) + "\n\n").encode()


class FakeStream:
    def __init__(self, first):
        self.first = first

    def __iter__(self):
        if self.first:
            proceed.wait(5)
            yield frame({"message": "upstream timeout", "code": 504}, 504)
        else:
            yield frame({"model": "auto", "choices": [{"index": 0, "delta": {
                "role": "assistant", "content": "OK"}, "finish_reason": "stop"}]})
            yield b'data: {"statusCodeValue":200,"body":"[DONE]"}\n\n'

    def close(self):
        pass


class Handler(P.Handler):
    def _handle_responses(self, payload):
        try:
            super()._handle_responses(payload)
        finally:
            finished.set()


def fake_open(*args, **kwargs):
    active.append(len(account.team_leases))
    lease = P._team_acquire(account)
    return P._TeamLeaseResp(FakeStream(len(active) == 1), account, lease), account, ""


with tempfile.TemporaryDirectory() as tmp:
    pool = A.AccountPool(tmp)
    account = A.Account({"uid": "fixture", "realm": "cn", "accessToken": "test"})
    pool.accounts = [account]
    with mock.patch.dict(os.environ, QD_TEAM_GUARD="on", QD_TEAM_MIN_GAP_MS="0",
                         QD_TEAM_MAX_CONCURRENCY="1", QD_TEAM_WAIT_SECS="1"), \
            mock.patch.multiple(P, POOL=pool, ACCOUNTS_DIR=tmp, API_KEY="fixture",
                                configured_keys=lambda: [], open_upstream=fake_open,
                                _envelope_retry_wait=lambda *args: 0.01,
                                _handle_envelope_account_cooldown=mock.Mock(),
                                record_error=mock.Mock(), record_usage=mock.Mock()), \
            P.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for disconnect in (False, True):
                P.record_error.reset_mock()
                active = []
                finished, proceed = threading.Event(), threading.Event()
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=6)
                conn.request("POST", "/v1/responses", json.dumps({
                    "model": "auto", "stream": True, "input": "fixture"}),
                    {"Authorization": "Bearer fixture", "Content-Type": "application/json"})
                response = conn.getresponse()
                if disconnect:
                    conn.sock.shutdown(socket.SHUT_RDWR)
                    response.close()
                proceed.set()
                if not disconnect:
                    check("retry finished", b"response.completed" in response.read())
                conn.close()
                check("handler returned", finished.wait(5))
                check("no replay on disconnect, no lease held on retry",
                      active == ([0] if disconnect else [0, 0]), active)
                check("released on exit", not account.team_leases)
                if disconnect:
                    check("disconnected client recorded", P.record_error.call_args.args[1] == 499)

            for error in (P.UpstreamStatus(504, "timeout"), TimeoutError()):
                active = []
                with fake_open()[0] as first, mock.patch.object(P.time, "sleep"), \
                        mock.patch.object(P, "aggregate_stream", side_effect=[error, {"ok": True}]):
                    obj, _ = P.aggregate_with_envelope_retry(
                        first, {"model": "auto"}, "test", "cn", "auto", {}, account)
                check("non-stream retry releases lease: " + type(error).__name__,
                      obj["ok"] and active == [0, 0] and not account.team_leases, active)
        finally:
            server.shutdown()
finish()
