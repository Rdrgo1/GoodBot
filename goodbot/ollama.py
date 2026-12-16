"""Talk to a local Ollama server over its HTTP API using only the standard library.

Streaming responses arrive as newline-delimited JSON. A `Generation` can be
cancelled from another thread: cancellation sets a flag and shuts down the
socket, so a read blocked during slow prompt processing returns at once.
"""

import http.client
import json
import socket
import threading
from urllib.parse import urlsplit

CONNECT_TIMEOUT = 5  # seconds to open the connection
READ_TIMEOUT = 600  # seconds without any streamed data before giving up


class OllamaError(Exception):
    """Any problem talking to Ollama, with a message fit to show the user."""


class OllamaUnavailable(OllamaError):
    """The Ollama server could not be reached."""


class ToolsUnsupported(OllamaError):
    """The selected model does not accept tool definitions."""


class Cancelled(Exception):
    """The user stopped the generation."""


class Client:
    """Minimal Ollama API client."""

    def __init__(self, url="http://127.0.0.1:11434"):
        """Prepare a client for the server at url (no connection is made yet)."""
        parts = urlsplit(url if "://" in url else "http://" + url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise OllamaError(f"Invalid Ollama URL: {url!r}")
        self.url = url
        self.scheme = parts.scheme
        self.host = parts.hostname
        self.port = parts.port or (443 if parts.scheme == "https" else 80)

    def _connection(self, timeout):
        cls = http.client.HTTPSConnection if self.scheme == "https" else http.client.HTTPConnection
        return cls(self.host, self.port, timeout=timeout)

    def _open(self, method, path, body=None, timeout=CONNECT_TIMEOUT):
        connection = self._connection(timeout)
        sent = False
        try:
            data = json.dumps(body).encode() if body is not None else None
            connection.request(method, path, body=data, headers={"Content-Type": "application/json"})
            sent = True
            response = connection.getresponse()
        except socket.timeout as error:
            # Ollama sends no headers until the prompt is processed, so on a slow
            # machine a long context can time out here although the server is up.
            connection.close()
            if not sent:
                raise OllamaUnavailable(f"Cannot reach Ollama at {self.url} (timed out).") from error
            raise OllamaError(
                f"Ollama did not answer within {timeout} seconds. The model may be too slow "
                "for this context size; try a smaller model, a shorter conversation or a "
                "smaller context in Settings.") from error
        except (ConnectionError, OSError) as error:
            connection.close()
            raise OllamaUnavailable(
                f"Cannot reach Ollama at {self.url} ({error}). Start it with 'ollama serve' "
                "or check the address in Settings.") from error
        if response.status >= 400:
            detail = response.read(4000).decode("utf-8", "replace")
            connection.close()
            try:
                detail = json.loads(detail).get("error", detail)
            except ValueError:
                pass
            if "does not support tools" in detail:
                raise ToolsUnsupported(detail)
            if response.status == 404 and "not found" in detail:
                raise OllamaError(f"{detail}. Pull it with 'ollama pull <model>' or pick another model.")
            raise OllamaError(f"Ollama returned HTTP {response.status}: {detail}")
        return connection, response

    def _json(self, method, path, body=None):
        connection, response = self._open(method, path, body, timeout=15)
        try:
            return json.loads(response.read().decode("utf-8"))
        except ValueError as error:
            raise OllamaError("Ollama sent an unreadable response.") from error
        finally:
            connection.close()

    def version(self) -> str:
        """Return the server version; raises OllamaUnavailable when offline."""
        return self._json("GET", "/api/version").get("version", "?")

    def models(self) -> list:
        """Return the names of locally installed models, sorted."""
        data = self._json("GET", "/api/tags")
        return sorted(m.get("name", "") for m in data.get("models", []) if m.get("name"))

    def chat(self, model, messages, tools=None, think=False, options=None):
        """Start a streaming chat request and return a Generation to iterate."""
        body = {"model": model, "messages": messages, "stream": True, "think": bool(think)}
        if tools:
            body["tools"] = tools
        if options:
            body["options"] = options
        return Generation(self, body)


class Generation:
    """Iterate streamed chat chunks; call cancel() from any thread to stop."""

    def __init__(self, client, body):
        """Remember the request; the connection opens on first iteration."""
        self.client = client
        self.body = body
        self._cancelled = threading.Event()
        self._lock = threading.Lock()
        self._connection = None

    @property
    def cancelled(self) -> bool:
        """Return True once cancel() has been called."""
        return self._cancelled.is_set()

    def cancel(self) -> None:
        """Stop the generation and unblock any pending socket read."""
        self._cancelled.set()
        with self._lock:
            connection = self._connection
        if connection is not None and connection.sock is not None:
            try:
                connection.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def __iter__(self):
        """Yield decoded chunks: {'message': {...}, 'done': bool, ...}."""
        if self.cancelled:
            raise Cancelled()
        connection, response = self.client._open("POST", "/api/chat", self.body, timeout=READ_TIMEOUT)
        with self._lock:
            self._connection = connection
        try:
            if self.cancelled:  # cancel() arrived while connecting
                raise Cancelled()
            while True:
                try:
                    line = response.readline()
                except (OSError, http.client.HTTPException, ValueError) as error:
                    if self.cancelled:
                        raise Cancelled() from None
                    if isinstance(error, socket.timeout):
                        raise OllamaError(f"Ollama sent nothing for {READ_TIMEOUT} seconds; giving up.") from error
                    raise OllamaError(f"Connection to Ollama was lost: {error}") from error
                if self.cancelled:
                    raise Cancelled()
                if not line:
                    raise OllamaError("Ollama closed the stream before finishing.")
                line = line.strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except ValueError:
                    continue  # ignore a corrupt line rather than crash the session
                if chunk.get("error"):
                    if "does not support tools" in chunk["error"]:
                        raise ToolsUnsupported(chunk["error"])
                    raise OllamaError(chunk["error"])
                yield chunk
                if chunk.get("done"):
                    return
        finally:
            with self._lock:
                self._connection = None
            connection.close()
