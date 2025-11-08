import os
import asyncio
import json
import pty
import fcntl
import termios
import struct
import signal
from fastapi.responses import FileResponse, PlainTextResponse
from starlette.websockets import WebSocket, WebSocketDisconnect
import logging
from backend.config.env_loader import load_environment

load_environment()

logger = logging.getLogger(__name__)

class PTYProcess:
    """
    Spawns a CLI under a real pseudo-terminal so it behaves like a normal TTY.
    Works on Linux/macOS/WSL. For native Windows, use WSL or consider pywinpty.
    """
    def __init__(self, command: str):
        self.command = command
        self.pid = None
        self.fd = None
        self._loop = asyncio.get_event_loop()
        self._alive = False

    async def start(self):
        # Fork a new PTY
        pid, fd = pty.fork()
        if pid == 0:
            # Child: exec the command inside a shell so $PATH works
            try:
                os.execvp("bash", ["bash", "-lc", self.command])
            except FileNotFoundError:
                os.execvp("sh", ["sh", "-lc", self.command])
            os._exit(1)
        else:
            # Parent: store PTY master FD
            self.pid = pid
            self.fd = fd
            self._alive = True
            # Make PTY non-blocking
            fl = fcntl.fcntl(self.fd, fcntl.F_GETFL)
            fcntl.fcntl(self.fd, fcntl.F_SETFL, fl | os.O_NONBLOCK)

    async def write(self, data: str):
        if not self._alive:
            return
        if isinstance(data, str):
            data = data.encode("utf-8", "ignore")
        await self._loop.run_in_executor(None, os.write, self.fd, data)

    async def _read_once(self) -> str:
        try:
            data = await self._loop.run_in_executor(None, os.read, self.fd, 4096)
            if not data:
                return ""
            return data.decode("utf-8", "ignore")
        except BlockingIOError:
            await asyncio.sleep(0.01)
            return ""
        except OSError:
            return ""

    async def read(self):
        """Async generator yielding decoded chunks from the PTY."""
        while self._alive:
            chunk = await self._read_once()
            if chunk:
                yield chunk
            else:
                pid, status = os.waitpid(self.pid, os.WNOHANG)
                if pid == self.pid:
                    self._alive = False
                    break
                await asyncio.sleep(0.01)

    def resize(self, rows: int, cols: int):
        if not self._alive:
            return
        buf = struct.pack("HHHH", rows, cols, 0, 0)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, buf)

    def terminate(self):
        if self._alive and self.pid:
            try:
                os.kill(self.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            if self.fd is not None:
                os.close(self.fd)
        except Exception:
            pass
        self._alive = False

class TerminalService:
    def __init__(self, cli_command: str = None):
        tool_path = os.environ.get("TOOL_PATH", "main.py")
        if os.path.isdir(tool_path):
            tool_path = os.path.join(tool_path, "main.py")
        if not os.path.isfile(tool_path) or not os.access(tool_path, os.R_OK):
            logger.error(f"Tool path {tool_path} does not exist or is not readable")
            raise ValueError(f"Tool path {tool_path} does not exist or is not readable")
        self.cli_command = cli_command or f"python3 -u {tool_path}"
        logger.info(f"TerminalService initialized with cli_command: {self.cli_command}")

    async def homepage(self, request):
        """Serve the terminal's index.html from the public directory."""
        try:
            return FileResponse(os.path.join("public", "index.html"))
        except Exception as e:
            logger.error(f"Error serving terminal page: {str(e)}")
            raise

    async def health(self, request):
        """Return a simple health check response."""
        try:
            return PlainTextResponse("ok")
        except Exception as e:
            logger.error(f"Error in health check: {str(e)}")
            raise

    async def ws_terminal(self, websocket: WebSocket):
        """Handle WebSocket connections for the terminal."""
        pty = None
        try:
            pty = PTYProcess(self.cli_command)
            await pty.start()

            # Send welcome banner
            await websocket.send_text("\r\n\033[1;36mConnected.\033[0m Starting CLI...\r\n")

            # Start background reader: PTY -> WS
            async def pump_pty_to_ws():
                try:
                    async for chunk in pty.read():
                        await websocket.send_text(chunk)
                except Exception:
                    pass

            reader_task = asyncio.create_task(pump_pty_to_ws())

            # WS -> PTY
            while True:
                msg = await websocket.receive_text()
                try:
                    obj = json.loads(msg)
                except json.JSONDecodeError:
                    obj = {"type": "data", "data": msg}

                if obj.get("type") == "data":
                    data = obj.get("data", "")
                    await pty.write(data)
                elif obj.get("type") == "resize":
                    cols = int(obj.get("cols", 80))
                    rows = int(obj.get("rows", 24))
                    pty.resize(rows=rows, cols=cols)
                else:
                    # ignore unknown
                    pass
        except WebSocketDisconnect:
            logger.info("WebSocket disconnected")
        except Exception as e:
            logger.error(f"Error in WebSocket: {str(e)}")
            try:
                await websocket.send_text(f"\r\n\033[31mServer error:\033[0m {str(e)}\r\n")
            except Exception:
                pass
        finally:
            if pty:
                pty.terminate()

# Create a singleton instance of the service
service = TerminalService()