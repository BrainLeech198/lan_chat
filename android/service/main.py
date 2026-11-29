"""Android foreground service that hosts the shared FastAPI application."""

import os


data_directory = os.environ.get("PYTHON_SERVICE_ARGUMENT")
if data_directory:
    os.environ["LAN_CHAT_DATA_DIR"] = data_directory

import uvicorn

from lan_chat.server import create_app


config = uvicorn.Config(
    create_app(),
    host="0.0.0.0",
    port=8765,
    log_level="warning",
    access_log=False,
    log_config=None,
)
uvicorn.Server(config).run()
