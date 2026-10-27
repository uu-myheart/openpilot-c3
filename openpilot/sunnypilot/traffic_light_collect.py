#!/usr/bin/env python3
import asyncio
import json
import logging
import os
import threading
from datetime import datetime

from aiohttp import WSMsgType, web
from PIL import Image

from msgq.visionipc import VisionIpcClient
from openpilot.cereal import messaging
from openpilot.cereal.visionipc import VisionStreamType
from openpilot.system.camerad.snapshot import extract_image

logging.basicConfig(
  level=logging.INFO,
  format="%(asctime)s traffic_light_collect %(levelname)s %(message)s",
)
log = logging.getLogger("traffic_light_collect")

HOST = "0.0.0.0"
PORT = 7767
PATH = "/"
COLLECT_DIR = "/data/tl_collect"
PUBLISH_INTERVAL_S = 1.0


def count_saved_images() -> int:
  if not os.path.isdir(COLLECT_DIR):
    return 0
  return sum(name.endswith(".jpg") for name in os.listdir(COLLECT_DIR))


class TrafficLightCollect:
  def __init__(self) -> None:
    self.pm = messaging.PubMaster(["trafficLightCollect"])
    self.saved_count = count_saved_images()
    self._save_lock = threading.Lock()
    self._loop: asyncio.AbstractEventLoop | None = None
    log.info("saved images %d", self.saved_count)

  def publish(self) -> None:
    msg = messaging.new_message("trafficLightCollect", valid=True)
    msg.trafficLightCollect.savedCount = self.saved_count
    self.pm.send("trafficLightCollect", msg)

  def save(self) -> None:
    if not self._save_lock.acquire(blocking=False):
      log.info("traffic light collect skipped, save in progress")
      return
    try:
      stream = VisionStreamType.VISION_STREAM_NARROW_ROAD
      if stream not in VisionIpcClient.available_streams("camerad", False):
        log.info("traffic light collect skipped, road camera not available")
        return
      client = VisionIpcClient("camerad", stream, True)
      if not client.connect(False):
        log.info("traffic light collect skipped, camera connect failed")
        return
      buf = client.recv()
      if buf is None:
        log.info("traffic light collect skipped, no frame")
        return
      os.makedirs(COLLECT_DIR, exist_ok=True)
      stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
      image_path = os.path.join(COLLECT_DIR, f"{stamp}.jpg")
      Image.fromarray(extract_image(buf)).save(image_path, format="JPEG", quality=90)
      self.saved_count += 1
      log.info("traffic light collect saved %s count %d", image_path, self.saved_count)
      loop = self._loop
      if loop is not None:
        loop.call_soon_threadsafe(self.publish)
    except Exception as exc:  # noqa: BLE001 — a camera or disk failure must not kill the listener
      log.warning("traffic light collect save failed: %s", exc)
    finally:
      self._save_lock.release()


async def run_server() -> None:
  collector = TrafficLightCollect()
  collector._loop = asyncio.get_running_loop()

  async def websocket_handler(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse(heartbeat=5.0)
    await ws.prepare(request)
    log.info("capture client connected peer=%s", request.remote)
    try:
      async for message in ws:
        if message.type != WSMsgType.TEXT:
          if message.type == WSMsgType.ERROR:
            break
          continue
        try:
          document = json.loads(message.data)
        except json.JSONDecodeError:
          continue
        if document.get("traffic_light_capture") is True:
          threading.Thread(target=collector.save, daemon=True).start()
    finally:
      log.info("capture client disconnected")
    return ws

  async def publish_saved_count() -> None:
    collector.publish()
    while True:
      await asyncio.sleep(PUBLISH_INTERVAL_S)
      collector.publish()

  app = web.Application()
  app.router.add_get(PATH, websocket_handler)
  runner = web.AppRunner(app)
  await runner.setup()
  site = web.TCPSite(runner, HOST, PORT)
  await site.start()
  log.info("listening on ws://%s:%s", HOST, PORT)
  publish_task = asyncio.create_task(publish_saved_count())
  try:
    await asyncio.Event().wait()
  finally:
    publish_task.cancel()
    await runner.cleanup()


def main() -> None:
  asyncio.run(run_server())


if __name__ == "__main__":
  main()
