# presto_ha_frontend.py
"""
Presto Home Assistant front‑end for MicroPython.
…
"""
import sys, time, ujson as json
import urequests as requests
from presto import Presto
import ezwifi
import config

def validate_config() -> None:
    if not (hasattr(config, "HA_HOST") and isinstance(config.HA_HOST, str) and config.HA_HOST.strip()):
        raise ValueError("config.HA_HOST must be a non‑empty string")
    if not (hasattr(config, "HA_TOKEN") and isinstance(config.HA_TOKEN, str) and config.HA_TOKEN.strip()):
        raise ValueError("config.HA_TOKEN must be a non‑empty string")
    if not hasattr(config, "LIGHT_ENTITIES") or not isinstance(config.LIGHT_ENTITIES, dict) or not config.LIGHT_ENTITIES:
        raise ValueError("config.LIGHT_ENTITIES must be a non‑empty dict")

def ha_headers() -> dict:
    return {"Authorization": "Bearer " + config.HA_TOKEN, "Content-Type": "application/json"}

def ha_get(path: str) -> dict:
    url = config.HA_HOST + path
    resp = requests.get(url, headers=ha_headers())
    if resp.status_code != 200:
        raise RuntimeError(f"GET {path} failed: {resp.status_code}")
    try:
        return json.loads(resp.text)
    except Exception as exc:
        raise RuntimeError(f"Invalid JSON on GET {path}") from exc

def ha_post(path: str, payload: dict) -> dict:
    url = config.HA_HOST + path
    resp = requests.post(url, headers=ha_headers(), data=json.dumps(payload))
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"POST {path} failed: {resp.status_code}")
    if not resp.text:
        return {}
    try:
        return json.loads(resp.text)
    except Exception:
        return {}

def get_entity_state(entity_id: str) -> str:
    data = ha_get("/api/states/" + entity_id)
    return data.get("state", "unknown")

def call_service(domain: str, service: str, data: dict) -> dict:
    return ha_post(f"/api/services/{domain}/{service}", data)

def conversation_query(text: str) -> str:
    payload = {"text": text, "language": "en"}
    resp = ha_post("/api/conversation/process", payload)
    try:
        return resp["response"]["speech"]["plain"]["speech"]
    except Exception:
        return str(resp)

def sensor_display(display, states: dict) -> None:
    sensors = getattr(config, "SENSORS", {})
    if not sensors:
        return
    width, height = display.get_bounds()
    y = height - 40 * len(sensors)
    for info in sensors.values():
        entity_id = info["entity_id"]
        name = info["display_name"]
        val = states.get(entity_id, "N/A")
        display.set_pen(display.create_pen(50, 50, 50))
        display.rectangle(0, y, width, 40)
        display.set_pen(display.create_pen(255, 255, 255))
        display.text(f"{name}: {val}", 10, y + 10, width - 20)
        y += 40

def main() -> None:
    validate_config()
    try:
        ezwifi.connect()
    except Exception as exc:
        sys.print_exception(exc)
        raise RuntimeError("Wi‑Fi connection failed: check secrets.py") from exc
    presto = Presto(ambient_light=True, full_res=True)
    display = presto.display
    touch = presto.touch
    states = {}
    for info in config.LIGHT_ENTITIES.values():
        entity_id = info["entity_id"]
        try:
            states[entity_id] = get_entity_state(entity_id)
        except Exception as exc:
            sys.print_exception(exc)
            states[entity_id] = "unknown"
    for info in getattr(config, "SENSORS", {}).values():
        entity_id = info["entity_id"]
        try:
            states[entity_id] = get_entity_state(entity_id)
        except Exception as exc:
            sys.print_exception(exc)
            states[entity_id] = "N/A"
    def draw_ui() -> dict:
        display.set_pen(display.create_pen(0, 0, 0))
        display.clear()
        width, height = display.get_bounds()
        sensor_space = 40 * len(getattr(config, "SENSORS", {}))
        row_height = (height - sensor_space) // max(1, len(config.LIGHT_ENTITIES))
        regions = {}
        y = 0
        for key, info in config.LIGHT_ENTITIES.items():
            entity_id = info["entity_id"]
            on = states.get(entity_id, "off").lower() == "on"
            colour = (0, 120, 0) if on else (120, 0, 0)
            display.set_pen(display.create_pen(*colour))
            display.rectangle(0, y, width, row_height)
            display.set_pen(display.create_pen(255, 255, 255))
            label = f"{info['display_name']} ({'ON' if on else 'OFF'})"
            display.text(label, 10, y + 10, width - 20)
            regions[key] = (0, y, width, y + row_height)
            y += row_height
        sensor_display(display, states)
        presto.update()
        return regions
    regions = draw_ui()
    last_refresh = time.ticks_ms()
    while True:
        if time.ticks_diff(time.ticks_ms(), last_refresh) > 10_000:
            for info in config.LIGHT_ENTITIES.values():
                entity_id = info["entity_id"]
                try:
                    states[entity_id] = get_entity_state(entity_id)
                except Exception as exc:
                    sys.print_exception(exc)
                    states[entity_id] = "unknown"
            for info in getattr(config, "SENSORS", {}).values():
                entity_id = info["entity_id"]
                try:
                    states[entity_id] = get_entity_state(entity_id)
                except Exception as exc:
                    sys.print_exception(exc)
                    states[entity_id] = "N/A"
            regions = draw_ui()
            last_refresh = time.ticks_ms()
        touch.poll()
        if touch.state:
            tx, ty = int(touch.x), int(touch.y)
            for key, (x0, y0, x1, y1) in regions.items():
                if x0 <= tx < x1 and y0 <= ty < y1:
                    entity_id = config.LIGHT_ENTITIES[key]["entity_id"]
                    current = states.get(entity_id, "off").lower() == "on"
                    try:
                        call_service("light", "turn_off" if current else "turn_on", {"entity_id": entity_id})
                        states[entity_id] = "off" if current else "on"
                    except Exception as exc:
                        sys.print_exception(exc)
                    regions = draw_ui()
                    time.sleep_ms(300)
                    break
        time.sleep_ms(20)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.print_exception(exc)
        try:
            p = Presto()
            d = p.display
            d.set_pen(d.create_pen(0, 0, 0))
            d.clear()
            d.set_pen(d.create_pen(255, 0, 0))
            d.text("Fatal error – see REPL", 10, 10, d.get_bounds()[0] - 20)
            p.update()
        except Exception:
            pass
        raise
