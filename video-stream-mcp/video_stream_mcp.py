#!/usr/bin/env python3
"""
Read-only Video Stream MCP Server

Purpose:
- Probe camera/NVR stream reachability
- Discover channels on common NVR APIs (Hikvision/Dahua)
- Capture a single frame for diagnostics

Safety:
- Read-only operations only
- No camera/NVR configuration writes
"""

import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

import httpx
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

try:
    import cv2  # type: ignore
except Exception:
    cv2 = None


DEFAULT_TIMEOUT = float(os.environ.get("VIDEO_STREAM_TIMEOUT", "8"))
DEFAULT_OUTPUT_DIR = Path(
    os.environ.get("VIDEO_STREAM_OUTPUT_DIR", str(Path.home() / "Desktop" / "camera_snapshots"))
)

server = Server("video-stream-mcp")


def _safe_label(label: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", label.strip())[:80] or "snapshot"


def _build_auth_url(stream_url: str, username: Optional[str], password: Optional[str]) -> str:
    if not username or password is None:
        return stream_url
    parts = urlsplit(stream_url)
    if not parts.scheme or not parts.netloc:
        return stream_url
    if "@" in parts.netloc:
        return stream_url
    creds = f"{quote(username, safe='')}:{quote(password, safe='')}@"
    return urlunsplit((parts.scheme, creds + parts.netloc, parts.path, parts.query, parts.fragment))


def _extract_host_port(url: str) -> tuple[Optional[str], Optional[int], Optional[str]]:
    try:
        parts = urlsplit(url)
    except Exception:
        return None, None, None
    host = parts.hostname
    if parts.port:
        port = parts.port
    elif parts.scheme == "rtsp":
        port = 554
    elif parts.scheme == "https":
        port = 443
    elif parts.scheme == "http":
        port = 80
    else:
        port = None
    return host, port, parts.scheme


def _tcp_probe(host: str, port: int, timeout: float) -> dict:
    start = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            elapsed_ms = round((time.monotonic() - start) * 1000, 2)
            return {"ok": True, "latency_ms": elapsed_ms}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _capture_one_frame(
    stream_url: str,
    out_path: Path,
    timeout_seconds: float,
    rtsp_transport: str = "tcp",
) -> dict:
    """
    Capture one frame using cv2 when available; fallback to ffmpeg if present.
    Returns metadata including capture method.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Method 1: OpenCV
    if cv2 is not None:
        old_opts = os.environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS")
        if rtsp_transport in {"tcp", "udp"}:
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = f"rtsp_transport;{rtsp_transport}"
        cap = None
        try:
            cap = cv2.VideoCapture(stream_url)
            if not cap.isOpened():
                raise RuntimeError("OpenCV failed to open stream")
            start = time.monotonic()
            frame = None
            while time.monotonic() - start < timeout_seconds:
                ok, frm = cap.read()
                if ok and frm is not None:
                    frame = frm
                    break
            if frame is None:
                raise TimeoutError("Timed out waiting for frame from stream")
            wrote = cv2.imwrite(str(out_path), frame)
            if not wrote:
                raise RuntimeError(f"OpenCV failed to write frame to {out_path}")
            return {"ok": True, "method": "opencv", "path": str(out_path)}
        finally:
            if cap is not None:
                cap.release()
            if old_opts is None:
                os.environ.pop("OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
            else:
                os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = old_opts

    # Method 2: ffmpeg fallback
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        cmd = [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-rtsp_transport",
            rtsp_transport if rtsp_transport in {"tcp", "udp"} else "tcp",
            "-i",
            stream_url,
            "-frames:v",
            "1",
            str(out_path),
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=max(2, int(timeout_seconds)),
                check=False,
            )
            if proc.returncode == 0 and out_path.exists():
                return {"ok": True, "method": "ffmpeg", "path": str(out_path)}
            stderr = (proc.stderr or "").strip()
            raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {stderr[:300]}")
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    return {
        "ok": False,
        "error": (
            "No frame capture backend available. Install opencv-python-headless "
            "or ensure ffmpeg is on PATH."
        ),
    }


async def _http_get(url: str, username: Optional[str], password: Optional[str], timeout: float) -> tuple[int, str]:
    auth = None
    if username and password is not None:
        auth = (username, password)
    async with httpx.AsyncClient(timeout=timeout, verify=False, follow_redirects=True) as client:
        resp = await client.get(url, auth=auth)
        return resp.status_code, resp.text


def _parse_hikvision_channels(xml_text: str) -> list[dict]:
    channels: list[dict] = []
    root = ET.fromstring(xml_text)
    for elem in root.iter():
        tag = elem.tag.lower()
        if tag.endswith("videoinputchannel"):
            ch: dict[str, Any] = {}
            for child in list(elem):
                ctag = child.tag.split("}")[-1]
                ch[ctag] = (child.text or "").strip()
            channels.append(ch)
    return channels


def _parse_dahua_channels(text: str) -> list[dict]:
    """
    Parse lines like:
      table.ChannelTitle[0].Name=Front Door
      table.ChannelTitle[1].Name=Backroom
    """
    channels: dict[int, dict] = {}
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"table\.ChannelTitle\[(\d+)\]\.Name=(.*)$", line)
        if m:
            idx = int(m.group(1))
            name = m.group(2).strip()
            channels[idx] = {"id": idx + 1, "name": name}
    return [channels[k] for k in sorted(channels.keys())]


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="probe_stream_access",
            description="Read-only probe of camera/NVR stream access (TCP reachability + stream/frame attempt).",
            inputSchema={
                "type": "object",
                "properties": {
                    "stream_url": {"type": "string", "description": "Full stream URL (rtsp/http/https)."},
                    "username": {"type": "string", "description": "Optional username for stream authentication."},
                    "password": {"type": "string", "description": "Optional password for stream authentication."},
                    "timeout_seconds": {
                        "type": "number",
                        "description": f"Probe timeout in seconds (default: {DEFAULT_TIMEOUT}).",
                        "default": DEFAULT_TIMEOUT,
                    },
                    "rtsp_transport": {
                        "type": "string",
                        "enum": ["tcp", "udp"],
                        "description": "Preferred RTSP transport for frame probe.",
                        "default": "tcp",
                    },
                },
                "required": ["stream_url"],
            },
        ),
        Tool(
            name="list_nvr_channels",
            description="Read-only channel discovery on common NVR APIs (Hikvision/Dahua).",
            inputSchema={
                "type": "object",
                "properties": {
                    "nvr_host": {"type": "string", "description": "NVR hostname or IP address."},
                    "username": {"type": "string", "description": "Username for NVR API auth."},
                    "password": {"type": "string", "description": "Password for NVR API auth."},
                    "scheme": {"type": "string", "enum": ["http", "https"], "default": "http"},
                    "port": {"type": "integer", "description": "Optional API port override."},
                    "vendor_hint": {
                        "type": "string",
                        "enum": ["auto", "hikvision", "dahua", "generic"],
                        "default": "auto",
                    },
                    "timeout_seconds": {
                        "type": "number",
                        "description": f"HTTP timeout in seconds (default: {DEFAULT_TIMEOUT}).",
                        "default": DEFAULT_TIMEOUT,
                    },
                },
                "required": ["nvr_host", "username", "password"],
            },
        ),
        Tool(
            name="grab_single_frame",
            description="Capture one diagnostic frame from a stream URL (read-only operation).",
            inputSchema={
                "type": "object",
                "properties": {
                    "stream_url": {"type": "string"},
                    "username": {"type": "string"},
                    "password": {"type": "string"},
                    "label": {"type": "string", "description": "Optional label used in output filename."},
                    "timeout_seconds": {"type": "number", "default": DEFAULT_TIMEOUT},
                    "rtsp_transport": {"type": "string", "enum": ["tcp", "udp"], "default": "tcp"},
                },
                "required": ["stream_url"],
            },
        ),
        Tool(
            name="connection_status",
            description="Show backend availability and output directory configuration.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    args = arguments or {}
    try:
        if name == "connection_status":
            result = {
                "default_timeout_seconds": DEFAULT_TIMEOUT,
                "output_dir": str(DEFAULT_OUTPUT_DIR),
                "opencv_available": cv2 is not None,
                "ffmpeg_available": shutil.which("ffmpeg") is not None,
            }
            return [TextContent(type="text", text=json.dumps(result))]

        if name == "probe_stream_access":
            stream_url = args.get("stream_url", "")
            if not stream_url:
                raise ValueError("stream_url is required")
            username = args.get("username")
            password = args.get("password")
            timeout = float(args.get("timeout_seconds", DEFAULT_TIMEOUT))
            rtsp_transport = args.get("rtsp_transport", "tcp")
            auth_url = _build_auth_url(stream_url, username, password)
            host, port, scheme = _extract_host_port(auth_url)
            if not host or not port or not scheme:
                raise ValueError("Could not parse host/port/scheme from stream_url")

            tcp = _tcp_probe(host, port, timeout)
            result: dict[str, Any] = {
                "stream_url": stream_url,
                "scheme": scheme,
                "host": host,
                "port": port,
                "tcp_probe": tcp,
            }
            if not tcp.get("ok"):
                return [TextContent(type="text", text=json.dumps(result))]

            if scheme in {"http", "https"}:
                status, _ = await _http_get(auth_url, username, password, timeout)
                result["http_status"] = status
                result["access_ok"] = status < 400
                return [TextContent(type="text", text=json.dumps(result))]

            if scheme == "rtsp":
                tmp = Path(tempfile.gettempdir()) / f"mcp_probe_{int(time.time())}.jpg"
                capture = await asyncio.to_thread(
                    _capture_one_frame,
                    auth_url,
                    tmp,
                    timeout,
                    rtsp_transport,
                )
                result["frame_probe"] = capture
                result["access_ok"] = bool(capture.get("ok"))
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except Exception:
                        pass
                return [TextContent(type="text", text=json.dumps(result))]

            result["access_ok"] = tcp.get("ok")
            return [TextContent(type="text", text=json.dumps(result))]

        if name == "list_nvr_channels":
            host = args.get("nvr_host")
            username = args.get("username")
            password = args.get("password")
            if not host or not username or password is None:
                raise ValueError("nvr_host, username, and password are required")
            scheme = args.get("scheme", "http")
            port = int(args.get("port") or (443 if scheme == "https" else 80))
            vendor_hint = args.get("vendor_hint", "auto")
            timeout = float(args.get("timeout_seconds", DEFAULT_TIMEOUT))
            base = f"{scheme}://{host}:{port}"

            attempted = []

            async def _try(url: str) -> tuple[int, str]:
                code, body = await _http_get(url, username, password, timeout)
                attempted.append({"url": url, "status": code})
                return code, body

            # Hikvision
            if vendor_hint in {"auto", "hikvision"}:
                url = f"{base}/ISAPI/ContentMgmt/InputProxy/channels"
                try:
                    code, body = await _try(url)
                    if code < 400:
                        channels = await asyncio.to_thread(_parse_hikvision_channels, body)
                        if channels:
                            return [TextContent(type="text", text=json.dumps({
                                "vendor_detected": "hikvision",
                                "channels": channels,
                                "attempted": attempted,
                            }, default=str))]
                except Exception as e:
                    attempted.append({"url": url, "error": str(e)})

            # Dahua
            if vendor_hint in {"auto", "dahua"}:
                url = f"{base}/cgi-bin/configManager.cgi?action=getConfig&name=ChannelTitle"
                try:
                    code, body = await _try(url)
                    if code < 400:
                        channels = await asyncio.to_thread(_parse_dahua_channels, body)
                        if channels:
                            return [TextContent(type="text", text=json.dumps({
                                "vendor_detected": "dahua",
                                "channels": channels,
                                "attempted": attempted,
                            }, default=str))]
                except Exception as e:
                    attempted.append({"url": url, "error": str(e)})

            # Generic fallback
            if vendor_hint in {"auto", "generic"}:
                url = f"{base}/channels"
                try:
                    code, body = await _try(url)
                    parsed = None
                    if code < 400:
                        try:
                            parsed = json.loads(body)
                        except Exception:
                            parsed = body[:1000]
                    return [TextContent(type="text", text=json.dumps({
                        "vendor_detected": "generic_or_unknown",
                        "channels": parsed if parsed is not None else [],
                        "attempted": attempted,
                    }, default=str))]
                except Exception as e:
                    attempted.append({"url": url, "error": str(e)})

            return [TextContent(type="text", text=json.dumps({
                "vendor_detected": "unknown",
                "channels": [],
                "attempted": attempted,
                "error": "Could not discover channels with known read-only endpoints.",
            }))]

        if name == "grab_single_frame":
            stream_url = args.get("stream_url", "")
            if not stream_url:
                raise ValueError("stream_url is required")
            username = args.get("username")
            password = args.get("password")
            timeout = float(args.get("timeout_seconds", DEFAULT_TIMEOUT))
            rtsp_transport = args.get("rtsp_transport", "tcp")
            label = _safe_label(args.get("label", "frame"))
            auth_url = _build_auth_url(stream_url, username, password)

            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_path = DEFAULT_OUTPUT_DIR / f"{ts}_{label}.jpg"
            capture = await asyncio.to_thread(
                _capture_one_frame,
                auth_url,
                out_path,
                timeout,
                rtsp_transport,
            )
            result = {
                "stream_url": stream_url,
                "output_path": str(out_path),
                "capture": capture,
            }
            return [TextContent(type="text", text=json.dumps(result))]

        return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]
    except Exception as e:
        traceback.print_exc()
        return [TextContent(type="text", text=json.dumps({
            "error": f"[{type(e).__name__}] {e}",
            "tool": name,
        }))]


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
