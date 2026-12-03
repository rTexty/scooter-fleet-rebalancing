# Switchyard frontend

[Open the hosted Manhattan dispatcher](https://acceptable-respect-production.up.railway.app/).

To run it locally, use `./start.sh` from the repository root and open <http://127.0.0.1:8765/> for the Manhattan dispatcher.

| Directory | Use |
|---|---|
| [map-demo](map-demo/README.md) | Main application. Edit scooter locations, dispatch vans and change road conditions. |
| [examples/taxi](examples/taxi/) | Standalone deck.gl rendering example, including its original datasets and licenses. |
| [tests](tests/) | Browser, interaction and data checks. |

The Manhattan dispatcher uses the Python backend, API client, formatting and geometry helpers, and bundled MapLibre renderer.
