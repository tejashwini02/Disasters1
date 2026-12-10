# Relief Swarm — Mission Control

A runnable, full-stack emergency-response and logistics simulation for Hyderabad. Four cooperating agents monitor hazards, match requests to warehouse stock, plan routes around flood zones, and dispatch an eight-vehicle fleet. A live server-sent event feed connects agent decisions to a responsive SVG map and operations dashboard.

## Run it

Requires Python 3.10+; no Node.js, package install, build step, or third-party Python packages are needed.

```powershell
py app.py
```

Or, where `python` is on your PATH:

```powershell
python app.py
```

Open [http://localhost:8000](http://localhost:8000). Set `PORT` to change the listening port. Press **Ctrl+C** to stop the server. The first page load uses no external maps, icons, or scripts; optional Google Fonts fall back to local system fonts if unavailable.

## Demo the swarm

- **Trigger flash flood** adds a simulated Musi River flood polygon, flags Highway 4, and checks active routes for safe alternatives.
- **Spawn critical SOS** creates an urgent medical-kit request at a shelter; the dispatcher assigns available stock and a vehicle.
- **Deplete supplier stock** takes Gachibowli's medical kits offline and creates a medical request, prompting the inventory agent to find a different depot.
- **Pause / resume** and **speed** control the deterministic simulation loop. Vehicles move along their assigned routes and requests complete automatically.
- **AI Briefing** provides a deterministic mock summary by default. To enable live briefings, add an API key to a `.env` file next to `app.py`:

  ```dotenv
  OPENAI_API_KEY=your-key
  # Optional: OPENAI_MODEL=gpt-4o-mini
  ```

  Or use Gemini instead:

  ```dotenv
  GEMINI_API_KEY=your-key
  # Optional: GEMINI_MODEL=gemini-2.0-flash
  ```

  The key is read by the local server and used only when requesting a briefing; it is not sent to the browser. The logistics agents remain deterministic in both modes. Keep `.env` out of source control.

## Architecture

- `app.py` serves the static frontend and JSON endpoints, runs a synchronized in-memory simulation loop, and streams structured agent events over Server-Sent Events.
- `app.js` renders the dashboard, inventory, queue, SVG map and live agent feed; browser actions call the local API.
- `index.html` and `style.css` contain the accessible, responsive mission-control interface and stylized Hyderabad road map.

API: `GET /api/state`, `GET /api/events` (SSE), `POST /api/action` (scenario/control/reset), and `POST /api/briefing`.

The demo state is in memory and resets when the server restarts or **Reset simulation** is selected. Weather, stock, vehicles, routes, and map geometry are simulated; no real emergency feed or dispatch connection is configured.