from __future__ import annotations

import copy
import json
import math
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("PORT", "8000"))
LOCK = threading.RLock()
CONDITION = threading.Condition(LOCK)
RESOURCE_LABELS = {
    "water": "Water",
    "medical_kits": "Medical kits",
    "food_rations": "Food rations",
    "generators": "Generators",
}
URGENCY_SCORE = {"Critical": 0, "High": 1, "Moderate": 2}
SPEED_OPTIONS = {1, 2, 4}
EVENTS: list[dict] = []
EVENT_SEQUENCE = 0
STATE: dict = {}


def load_local_env() -> None:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def now_text() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def add_log(agent: str, message: str, kind: str = "info") -> dict:
    global EVENT_SEQUENCE
    EVENT_SEQUENCE += 1
    event = {
        "id": EVENT_SEQUENCE,
        "time": datetime.now().astimezone().strftime("%H:%M:%S"),
        "agent": agent,
        "message": message,
        "kind": kind,
    }
    EVENTS.append(event)
    del EVENTS[:-80]
    CONDITION.notify_all()
    return event


def seed_data() -> dict:
    return {
        "paused": False,
        "speed": 1,
        "tick": 0,
        "weather": {"temperature_c": 29, "condition": "Light rain", "humidity": 74, "wind_kph": 12},
        "hazards": [],
        "suppliers": [
            {"id": "sup-west", "name": "Gachibowli Relief Hub", "area": "Gachibowli", "lat": 17.4401, "lng": 78.3489,
             "stock": {"water": 860, "medical_kits": 190, "food_rations": 720, "generators": 16}},
            {"id": "sup-east", "name": "Uppal Supply Depot", "area": "Uppal", "lat": 17.4058, "lng": 78.5591,
             "stock": {"water": 640, "medical_kits": 240, "food_rations": 940, "generators": 22}},
            {"id": "sup-north", "name": "Secunderabad Warehouse", "area": "Secunderabad", "lat": 17.4399, "lng": 78.4983,
             "stock": {"water": 1100, "medical_kits": 310, "food_rations": 680, "generators": 11}},
            {"id": "sup-south", "name": "Shamshabad Logistics Point", "area": "Shamshabad", "lat": 17.2483, "lng": 78.3958,
             "stock": {"water": 720, "medical_kits": 150, "food_rations": 1050, "generators": 28}},
        ],
        "camps": [
            {"id": "camp-01", "name": "Musi Riverside Camp", "area": "Afzal Gunj", "lat": 17.3731, "lng": 78.4744},
            {"id": "camp-02", "name": "Charminar Relief Centre", "area": "Charminar", "lat": 17.3616, "lng": 78.4747},
            {"id": "camp-03", "name": "Hussain Sagar Shelter", "area": "Tank Bund", "lat": 17.4239, "lng": 78.4738},
            {"id": "camp-04", "name": "LB Nagar Community Hub", "area": "LB Nagar", "lat": 17.3457, "lng": 78.5522},
            {"id": "camp-05", "name": "Kukatpally Relief Point", "area": "Kukatpally", "lat": 17.4932, "lng": 78.3991},
            {"id": "camp-06", "name": "Mehdipatnam Aid Station", "area": "Mehdipatnam", "lat": 17.3956, "lng": 78.4302},
        ],
        "requests": [
            {"id": "SOS-2041", "camp_id": "camp-01", "urgency": "Critical", "resource": "water", "quantity": 220,
             "status": "Open", "created_tick": 0, "supplier_id": None, "vehicle_id": None, "route": [], "response_minutes": None},
            {"id": "SOS-2042", "camp_id": "camp-03", "urgency": "High", "resource": "medical_kits", "quantity": 85,
             "status": "Open", "created_tick": 0, "supplier_id": None, "vehicle_id": None, "route": [], "response_minutes": None},
            {"id": "SOS-2043", "camp_id": "camp-05", "urgency": "Moderate", "resource": "food_rations", "quantity": 240,
             "status": "Open", "created_tick": 0, "supplier_id": None, "vehicle_id": None, "route": [], "response_minutes": None},
        ],
        "vehicles": [
            {"id": "TRK-01", "type": "Truck", "supplier_id": "sup-west", "status": "Idle", "request_id": None, "progress": 0, "route": [], "position": None},
            {"id": "TRK-02", "type": "Truck", "supplier_id": "sup-east", "status": "Idle", "request_id": None, "progress": 0, "route": [], "position": None},
            {"id": "TRK-03", "type": "Truck", "supplier_id": "sup-north", "status": "Idle", "request_id": None, "progress": 0, "route": [], "position": None},
            {"id": "TRK-04", "type": "Truck", "supplier_id": "sup-south", "status": "Idle", "request_id": None, "progress": 0, "route": [], "position": None},
            {"id": "VAN-05", "type": "Van", "supplier_id": "sup-west", "status": "Idle", "request_id": None, "progress": 0, "route": [], "position": None},
            {"id": "VAN-06", "type": "Van", "supplier_id": "sup-east", "status": "Idle", "request_id": None, "progress": 0, "route": [], "position": None},
            {"id": "DRN-07", "type": "Drone", "supplier_id": "sup-north", "status": "Idle", "request_id": None, "progress": 0, "route": [], "position": None},
            {"id": "BOT-08", "type": "Boat", "supplier_id": "sup-south", "status": "Idle", "request_id": None, "progress": 0, "route": [], "position": None},
        ],
        "delivered": 0,
        "response_samples": [],
        "last_event": now_text(),
    }


def find_by_id(items: list[dict], item_id: str | None) -> dict | None:
    return next((item for item in items if item["id"] == item_id), None)


def distance(a: dict, b: dict) -> float:
    return math.hypot((a["lng"] - b["lng"]) * math.cos(math.radians(17.4)), a["lat"] - b["lat"])


def point_segment_distance(point: dict, start: dict, end: dict) -> float:
    scale = math.cos(math.radians(17.4))
    px, py = point["lng"] * scale, point["lat"]
    ax, ay = start["lng"] * scale, start["lat"]
    bx, by = end["lng"] * scale, end["lat"]
    dx, dy = bx - ax, by - ay
    length_squared = dx * dx + dy * dy
    t = 0 if not length_squared else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / length_squared))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def route_for(start: dict, destination: dict) -> list[dict]:
    candidates = [
        [start, destination],
        [start, {"lat": 17.478, "lng": (start["lng"] + destination["lng"]) / 2}, destination],
        [start, {"lat": 17.320, "lng": (start["lng"] + destination["lng"]) / 2}, destination],
    ]
    hazards = STATE["hazards"]
    scored = []
    for route in candidates:
        length = sum(distance(route[index], route[index + 1]) for index in range(len(route) - 1))
        safe = all(
            point_segment_distance({"lat": hazard["lat"], "lng": hazard["lng"]}, route[index], route[index + 1]) > hazard["radius"]
            for hazard in hazards
            for index in range(len(route) - 1)
        )
        scored.append((not safe, length, route))
    return min(scored, key=lambda item: (item[0], item[1]))[2]


def interpolate_route(route: list[dict], progress: float) -> dict | None:
    if not route:
        return None
    lengths = [distance(route[index], route[index + 1]) for index in range(len(route) - 1)]
    total = sum(lengths)
    remaining = total * progress / 100
    for index, length in enumerate(lengths):
        if remaining <= length or index == len(lengths) - 1:
            ratio = 0 if length == 0 else min(1, remaining / length)
            return {
                "lat": route[index]["lat"] + (route[index + 1]["lat"] - route[index]["lat"]) * ratio,
                "lng": route[index]["lng"] + (route[index + 1]["lng"] - route[index]["lng"]) * ratio,
            }
        remaining -= length
    return route[-1]


def replan_request(request: dict, vehicle: dict, announce: bool = True) -> None:
    supplier = find_by_id(STATE["suppliers"], request["supplier_id"])
    camp = find_by_id(STATE["camps"], request["camp_id"])
    if supplier and camp:
        current_position = vehicle["position"] or interpolate_route(vehicle["route"], vehicle["progress"]) or supplier
        vehicle["route"] = route_for(current_position, camp)
        vehicle["progress"] = 0
        request["route"] = copy.deepcopy(vehicle["route"])
        vehicle["position"] = copy.deepcopy(current_position)
        if announce:
            add_log("Pathfinder", f"Safe corridor recalculated for {vehicle['id']} → {camp['area']}.", "route")


def dispatch_requests() -> None:
    pending = sorted(
        (request for request in STATE["requests"] if request["status"] == "Open"),
        key=lambda request: (URGENCY_SCORE[request["urgency"]], request["created_tick"]),
    )
    for request in pending:
        camp = find_by_id(STATE["camps"], request["camp_id"])
        stock_matches = [
            supplier for supplier in STATE["suppliers"]
            if supplier["stock"][request["resource"]] >= request["quantity"]
        ]
        if not stock_matches:
            add_log("Inventory", f"No warehouse can fill {request['id']} ({RESOURCE_LABELS[request['resource']]}); monitoring restock.", "warning")
            continue
        supplier = min(stock_matches, key=lambda item: distance(item, camp))
        vehicle = next(
            (item for item in STATE["vehicles"] if item["status"] == "Idle" and item["supplier_id"] == supplier["id"]),
            None,
        )
        if vehicle is None:
            vehicle = next((item for item in STATE["vehicles"] if item["status"] == "Idle"), None)
            if vehicle:
                supplier = min(stock_matches, key=lambda item: distance(item, camp))
                vehicle["supplier_id"] = supplier["id"]
        if not vehicle:
            add_log("Dispatcher", f"{request['id']} queued: all relief vehicles are committed.", "warning")
            continue

        supplier["stock"][request["resource"]] -= request["quantity"]
        vehicle["status"] = "En route"
        vehicle["request_id"] = request["id"]
        vehicle["progress"] = 0
        vehicle["route"] = route_for(supplier, camp)
        vehicle["position"] = copy.deepcopy(vehicle["route"][0])
        request.update({
            "status": "In transit",
            "supplier_id": supplier["id"],
            "vehicle_id": vehicle["id"],
            "route": copy.deepcopy(vehicle["route"]),
        })
        add_log("Inventory", f"{supplier['area']} allocated {request['quantity']} {RESOURCE_LABELS[request['resource']].lower()} to {request['id']}.", "inventory")
        add_log("Pathfinder", f"Safe route plotted: {vehicle['id']} → {camp['area']} · {len(vehicle['route']) - 1} legs.", "route")
        add_log("Dispatcher", f"{vehicle['id']} dispatched for {request['urgency'].lower()} request {request['id']}.", "dispatch")


def snapshot() -> dict:
    with LOCK:
        delivered_requests = [request for request in STATE["requests"] if request["status"] == "Delivered"]
        active_requests = sum(request["status"] in ("Open", "In transit") for request in STATE["requests"])
        in_transit = sum(vehicle["status"] == "En route" for vehicle in STATE["vehicles"])
        return {
            **copy.deepcopy(STATE),
            "events": copy.deepcopy(EVENTS[-50:]),
            "metrics": {
                "active_requests": active_requests,
                "delivered": STATE["delivered"],
                "fleet_utilization": round(in_transit / len(STATE["vehicles"]) * 100),
                "average_response": round(sum(STATE["response_samples"]) / len(STATE["response_samples"])) if STATE["response_samples"] else 18,
            },
            "provider": "OpenAI" if os.environ.get("OPENAI_API_KEY") else "Gemini" if os.environ.get("GEMINI_API_KEY") else "Mock LLM",
        }


def advance_tick() -> None:
    with LOCK:
        if STATE["paused"]:
            return
        STATE["tick"] += 1
        STATE["last_event"] = now_text()
        if STATE["tick"] % 4 == 0:
            weather = STATE["weather"]
            weather["humidity"] = (74, 76, 72, 78)[(STATE["tick"] // 4 - 1) % 4]
            hazard_status = f"{len(STATE['hazards'])} active hazard zone(s)" if STATE["hazards"] else "no active flood alerts"
            add_log(
                "Sentinel",
                f"Weather telemetry refreshed: {weather['condition']}, {weather['humidity']}% humidity, "
                f"{weather['wind_kph']} km/h wind; {hazard_status}.",
                "sentinel",
            )
        for vehicle in STATE["vehicles"]:
            if vehicle["status"] != "En route":
                continue
            vehicle["progress"] = min(100, vehicle["progress"] + 9)
            vehicle["position"] = interpolate_route(vehicle["route"], vehicle["progress"])
            if vehicle["progress"] >= 100:
                request = find_by_id(STATE["requests"], vehicle["request_id"])
                if request:
                    request["status"] = "Delivered"
                    request["response_minutes"] = max(4, (STATE["tick"] - request["created_tick"]) * 3)
                    STATE["response_samples"].append(request["response_minutes"])
                    STATE["delivered"] += 1
                    camp = find_by_id(STATE["camps"], request["camp_id"])
                    add_log("Dispatcher", f"{request['id']} delivered to {camp['area']}. Vehicle {vehicle['id']} is returning to standby.", "success")
                vehicle.update({"status": "Idle", "request_id": None, "progress": 0, "route": [], "position": None})
        dispatch_requests()


def simulation_loop() -> None:
    while True:
        time.sleep(2.5 / max(1, STATE.get("speed", 1)))
        advance_tick()


def reset_simulation() -> None:
    global STATE, EVENTS
    with LOCK:
        STATE = seed_data()
        EVENTS = []
        add_log("Sentinel", "Hazard scan clear. Monitoring Hyderabad flood corridors and weather feeds.", "sentinel")
        add_log("Inventory", "Four regional depots online. Stock levels verified across all relief categories.", "inventory")
        add_log("Pathfinder", "Hyderabad road graph loaded. Safe-route planning is active.", "route")
        add_log("Dispatcher", "Fleet roster confirmed: 8 vehicles ready for autonomous dispatch.", "dispatch")
        dispatch_requests()


def inject_flood() -> None:
    with LOCK:
        if any(hazard["id"] == "FLD-01" for hazard in STATE["hazards"]):
            add_log("Sentinel", "Flash-flood alert is already active near Musi River.", "warning")
            return
        hazard = {"id": "FLD-01", "name": "Musi River flash flood", "type": "Flood", "lat": 17.389, "lng": 78.471,
                  "radius": 0.010, "severity": "Severe", "polygon": [
                      {"lat": 17.397, "lng": 78.466}, {"lat": 17.397, "lng": 78.477},
                      {"lat": 17.390, "lng": 78.482}, {"lat": 17.382, "lng": 78.478},
                      {"lat": 17.381, "lng": 78.466}, {"lat": 17.386, "lng": 78.460},
                  ]}
        STATE["hazards"].append(hazard)
        add_log("Sentinel", "Flash flood confirmed along Musi River. Highway 4 corridor flagged unsafe.", "hazard")
        for vehicle in STATE["vehicles"]:
            request = find_by_id(STATE["requests"], vehicle["request_id"])
            if request and any(
                point_segment_distance(hazard, vehicle["route"][index], vehicle["route"][index + 1]) <= hazard["radius"]
                for index in range(len(vehicle["route"]) - 1)
            ):
                replan_request(request, vehicle)
        add_log("Pathfinder", "Highway 4 marked blocked. Active routes checked against the new flood boundary.", "route")


def inject_sos() -> None:
    with LOCK:
        camps = STATE["camps"]
        camp = max(camps, key=lambda item: item["lng"])
        request_number = 2044 + max(0, len(STATE["requests"]) - 3)
        request = {
            "id": f"SOS-{request_number}", "camp_id": camp["id"], "urgency": "Critical",
            "resource": "medical_kits", "quantity": 65, "status": "Open", "created_tick": STATE["tick"],
            "supplier_id": None, "vehicle_id": None, "route": [], "response_minutes": None,
        }
        STATE["requests"].append(request)
        add_log("Sentinel", f"New distress signal triangulated at {camp['area']} shelter.", "hazard")
        add_log("Dispatcher", f"Critical SOS {request['id']} received. Prioritizing medical supplies.", "dispatch")
        dispatch_requests()


def deplete_stock() -> None:
    with LOCK:
        supplier = find_by_id(STATE["suppliers"], "sup-west")
        if not supplier:
            raise RuntimeError("Primary warehouse is missing from the simulation.")
        previous = supplier["stock"]["medical_kits"]
        supplier["stock"]["medical_kits"] = 0
        add_log("Sentinel", f"Supplier telemetry: Gachibowli medical stock depleted ({previous} → 0 kits).", "warning")
        camp = find_by_id(STATE["camps"], "camp-06")
        request = {
            "id": f"SOS-{2044 + max(0, len(STATE['requests']) - 3)}", "camp_id": camp["id"], "urgency": "High",
            "resource": "medical_kits", "quantity": 70, "status": "Open", "created_tick": STATE["tick"],
            "supplier_id": None, "vehicle_id": None, "route": [], "response_minutes": None,
        }
        STATE["requests"].append(request)
        add_log("Inventory", "Primary source unavailable. Comparing reserve stock across the remaining depots.", "inventory")
        dispatch_requests()


def set_controls(payload: dict) -> None:
    with LOCK:
        if "paused" in payload:
            if not isinstance(payload["paused"], bool):
                raise ValueError("'paused' must be true or false.")
            STATE["paused"] = payload["paused"]
            add_log("Dispatcher", "Autonomous simulation paused." if STATE["paused"] else "Autonomous simulation resumed.", "info")
        if "speed" in payload:
            speed = payload["speed"]
            if speed not in SPEED_OPTIONS:
                raise ValueError("Speed must be one of 1, 2, or 4.")
            STATE["speed"] = speed
            add_log("Dispatcher", f"Simulation speed set to {speed}×.", "info")


def generate_briefing() -> str:
    state = snapshot()
    active = state["metrics"]["active_requests"]
    hazards = len(state["hazards"])
    en_route = sum(vehicle["status"] == "En route" for vehicle in state["vehicles"])
    deterministic = (
        f"{active} active SOS request(s) are being tracked; {en_route} vehicle(s) are in transit. "
        f"{hazards} active hazard zone(s) are affecting route planning. The dispatcher is prioritizing "
        "critical requests while inventory searches available regional depots."
    )
    openai_key = os.environ.get("OPENAI_API_KEY")
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if not openai_key and not gemini_key:
        return f"[Mock LLM] {deterministic}"

    prompt = (
        "You are a concise emergency logistics analyst. Summarize this simulated Hyderabad response "
        "status in 2 sentences. Do not invent actions. "
        f"Active SOS: {active}; vehicles en route: {en_route}; hazards: {hazards}; "
        f"delivered: {state['metrics']['delivered']}."
    )
    try:
        if openai_key:
            request = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=json.dumps({
                    "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2,
                }).encode(),
                headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=12) as response:
                result = json.loads(response.read())
            return result["choices"][0]["message"]["content"].strip()
        request = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{os.environ.get('GEMINI_MODEL', 'gemini-2.0-flash')}:generateContent?key={gemini_key}",
            data=json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=12) as response:
            result = json.loads(response.read())
        return result["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError) as error:
        raise RuntimeError(f"AI provider request failed: {error}") from error


def send_json(handler: BaseHTTPRequestHandler, status: int, body: dict) -> None:
    encoded = json.dumps(body).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(encoded)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(encoded)


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "ReliefSwarm/1.0"

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/state":
            send_json(self, 200, snapshot())
            return
        if path == "/api/events":
            self.stream_events()
            return
        static_files = {"/": "index.html", "/index.html": "index.html", "/style.css": "style.css", "/app.js": "app.js"}
        relative = static_files.get(path)
        if relative is None:
            send_json(self, 404, {"error": "Not found"})
            return
        file_path = ROOT / relative
        if not file_path.is_file():
            send_json(self, 404, {"error": "Not found"})
            return
        content = file_path.read_bytes()
        content_type = "text/html; charset=utf-8" if file_path.suffix == ".html" else (
            "text/css; charset=utf-8" if file_path.suffix == ".css" else
            "application/javascript; charset=utf-8" if file_path.suffix == ".js" else "application/octet-stream"
        )
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def stream_events(self) -> None:
        try:
            cursor = int(self.headers.get("Last-Event-ID", "0"))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            while True:
                with CONDITION:
                    available = [event for event in EVENTS if event["id"] > cursor]
                    if not available:
                        CONDITION.wait(timeout=15)
                        available = [event for event in EVENTS if event["id"] > cursor]
                if not available:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue
                for event in available:
                    payload = json.dumps(event, separators=(",", ":"))
                    self.wfile.write(f"id: {event['id']}\ndata: {payload}\n\n".encode())
                    self.wfile.flush()
                    cursor = event["id"]
        except (BrokenPipeError, ConnectionResetError, ValueError):
            return

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            if path == "/api/action":
                action = payload.get("action")
                if action == "flood":
                    inject_flood()
                elif action == "sos":
                    inject_sos()
                elif action == "deplete":
                    deplete_stock()
                elif action == "controls":
                    set_controls(payload)
                elif action == "reset":
                    reset_simulation()
                else:
                    send_json(self, 400, {"error": "Unknown action."})
                    return
                send_json(self, 200, snapshot())
            elif path == "/api/briefing":
                try:
                    send_json(self, 200, {"briefing": generate_briefing(), "provider": snapshot()["provider"]})
                except RuntimeError as error:
                    send_json(self, 502, {"error": str(error)})
            else:
                send_json(self, 404, {"error": "Not found"})
        except (ValueError, json.JSONDecodeError) as error:
            send_json(self, 400, {"error": str(error)})
        except Exception as error:
            print(f"Request failed: {error}")
            send_json(self, 500, {"error": "The server could not complete this action."})


def main() -> None:
    global STATE
    load_local_env()
    reset_simulation()
    threading.Thread(target=simulation_loop, name="simulation-loop", daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), RequestHandler)
    print(f"Relief Swarm mission control running at http://localhost:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Relief Swarm.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
