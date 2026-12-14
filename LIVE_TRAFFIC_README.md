# NETGUARD Mac live-traffic patch

This patch contains **only new and changed files** for the ZIP you supplied. Place/merge these files into the **root** of your unzipped `network-attack-forecasting-main` project. Do not delete your existing project folders.

## Run on your Mac

1. Have Python 3 and Node.js 22 (or a supported recent Node 20) installed, with internet access for the first dependency install.
2. Open Terminal inside the project folder and run:

   ```bash
   bash start_mac.command
   ```

3. Open `http://127.0.0.1:5173` (the launcher also opens the browser). Leave Terminal running. Press Ctrl+C to stop.

You do **not** need `sudo`, Wireshark, a DB password or your trained model weights to view real traffic counters. The script creates `.venv`, installs `psutil`, installs React dependencies if missing, then starts both local services.

## What works

- Uses real byte and packet counters from the Mac's active network interface (`en0`, `en1`, or the default route's interface).
- Dashboard charts update every ~2 seconds with actual inbound/outbound MB/s and packet rates.
- Monitor status shows `LIVE`, `CONNECTING`, `OFFLINE`, or `PAUSED` accurately.
- Traffic history is in-memory for this running session. The attack history is intentionally empty rather than showing fake alerts.

## What it does NOT claim

- **Not packet sniffing:** It does not see individual packet payloads, ports, or per-flow records. It has no administrator/root privileges.
- **Not ML detection/forecasting:** The supplied saved `final_binary_forecaster.joblib` expects ~80 CICIDS2017 minute-aggregated per-flow features across ten minutes; basic Mac byte/packet counters cannot satisfy that contract. The included UNSW attack classifier model files are also missing from this ZIP. Fabricating missing features would give misleading forecasts. Accordingly, the patch deliberately disables sample-data attack alerts and risk scores.
- No automatic blocking, authentication or database persistence was added.
- Interface counters are network-interface-wide and may include traffic from other applications.
- The patch has been tested in a Linux container; **actual macOS testing still needs to be done on your Mac**.

## If it fails

- `python3: command not found`: install Python 3.
- `node: command not found`: install Node.js; the React project uses Vite and cannot run without it.
- `No active ... interface`: enable Wi-Fi or Ethernet; if using a VPN, toggle it off briefly for a simple demo.
- Frontend shows OFFLINE: keep `bash start_mac.command` running. Check `http://127.0.0.1:8765/api/health` on the same Mac.
- If port `8765` or `5173` is taken by another app, stop that app and rerun.

Files changed/new:
`backend/server.py`, `backend/requirements.txt`, `frontend/src/App.jsx`, `frontend/src/index.css`, `frontend/vite.config.js`, `start_mac.command`, `LIVE_TRAFFIC_README.md`.
