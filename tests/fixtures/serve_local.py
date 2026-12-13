"""Run the deployed runner's main on loopback only, with its usual handlers and startup checks."""

import importlib.util
import sys
from http.server import ThreadingHTTPServer


def local_server(address, handler):
    return ThreadingHTTPServer(("127.0.0.1", address[1]), handler)


if __name__ == "__main__":
    spec = importlib.util.spec_from_file_location("bird_test_runner", sys.argv[1])
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    runner.ThreadingHTTPServer = local_server
    runner.main()
