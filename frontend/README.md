# Switchyard frontend

Run `./start.sh` from the repository root and open <http://127.0.0.1:8765/> for the Manhattan dispatcher.

| Directory | Use |
|---|---|
| [map-demo](map-demo/README.md) | Main application. Edit scooter locations, dispatch vans and change road conditions. |
| [classic](classic/README.md) | Offline fallback with schematic roads. Start explicitly with `./start.sh --classic`. |
| [examples/taxi](examples/taxi/) | Standalone deck.gl rendering example, including its original datasets and licenses. |
| [tests](tests/) | Browser, interaction and data checks. |

Both dispatchers use the same Python backend and share the API client, formatting, geometry helpers and local MapLibre distribution in this directory.
