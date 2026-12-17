"""Export public Deriv OHLC bars; never authenticates or sends trading requests."""
import argparse
import csv
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

URL = "wss://api.derivws.com/trading/v1/options/ws/public"
QUITO = timezone(timedelta(hours=-5))
FRAMES = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}
SYMBOL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}\Z")
COLUMNS = ("hora_quito", "apertura", "maximo", "minimo", "cierre")


def as_epoch(text):
    value = datetime.fromisoformat(text)
    return int((value if value.tzinfo else value.replace(tzinfo=QUITO)).timestamp())


def stamp(epoch):
    return datetime.fromtimestamp(epoch, QUITO).isoformat()


class PublicClient:
    def __init__(self, connect):
        self.ws = connect(URL, timeout=20)
        self.n = 0

    def request(self, payload):
        if set(payload) not in ({"active_symbols"}, {"ticks_history", "style", "start", "end", "granularity", "count"}):
            raise ValueError("Solo se admiten consultas públicas de datos.")
        self.n += 1
        self.ws.send(json.dumps(payload | {"req_id": self.n}))
        for _ in range(8):
            data = json.loads(self.ws.recv())
            if data.get("req_id", data.get("echo_req", {}).get("req_id")) != self.n:
                continue
            if data.get("error"):
                raise RuntimeError(data["error"].get("message", "Error de Deriv"))
            return data
        raise RuntimeError("No llegó una respuesta que corresponda a la consulta.")

    def close(self):
        self.ws.close()


def catalog(client):
    result = {}
    for item in client.request({"active_symbols": "brief"}).get("active_symbols", []):
        symbol = item.get("underlying_symbol", item.get("symbol", ""))
        if isinstance(symbol, str) and SYMBOL.fullmatch(symbol):
            result[symbol] = {
                "nombre": item.get("underlying_symbol_name", item.get("display_name", symbol)),
                "mercado": item.get("market", ""),
            }
    if not result:
        raise RuntimeError("Deriv no devolvió un catálogo de símbolos.")
    return result


def read_rows(client, symbol, start, end, step):
    if not SYMBOL.fullmatch(symbol):
        raise ValueError("Símbolo no válido.")
    if end <= start or start % step or end % step:
        raise ValueError("Usa horas alineadas con el marco (fin exclusivo).")
    rows = {}
    for lo in range(start, end, step * 288):
        hi = min(lo + step * 288, end)
        data = client.request({
            "ticks_history": symbol, "style": "candles", "start": lo,
            "end": hi - 1, "count": 300, "granularity": step,
        })
        if not isinstance(data.get("candles"), list):
            raise RuntimeError("Respuesta de historial incompleta o no reconocida.")
        for bar in data["candles"]:
            t = int(bar["epoch"])
            if lo <= t < hi and t % step == 0:
                rows[t] = [bar[k] for k in ("open", "high", "low", "close")]
    return rows


def export_frames(client, symbol, start, end, frames, folder):
    result = {}
    for frame in frames:
        step = FRAMES[frame]
        lo = ((start + step - 1) // step) * step
        hi = (end // step) * step
        if lo >= hi:
            result[frame] = {"estado": "intervalo sin velas completas para este marco"}
            continue
        try:
            rows = read_rows(client, symbol, lo, hi, step)
            if not rows:
                result[frame] = {"estado": "sin cotizaciones", "velas": 0,
                                 "intervalos_sin_vela": (hi-lo)//step}
                continue
            path = folder / (symbol + "-" + frame + ".csv")
            with path.open("x", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(COLUMNS)
                for t, ohlc in sorted(rows.items()):
                    writer.writerow([stamp(t), *ohlc])
            missing = (hi - lo) // step - len(rows)
            result[frame] = {"archivo": path.name, "velas": len(rows),
                "intervalos_sin_vela": missing, "primera": stamp(min(rows)),
                "ultima": stamp(max(rows))}
            print(symbol, frame, len(rows), "velas;", missing, "intervalos sin vela", flush=True)
        except (RuntimeError, KeyError, ValueError) as e:
            result[frame] = {"error": str(e)}
            print(symbol, frame, "ERROR:", e, flush=True)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--list", action="store_true", help="Lista el catálogo público de Deriv.")
    p.add_argument("--symbols", default="R_25,1HZ25V",
                   help="Códigos separados por coma; ALL usa todo el catálogo público.")
    p.add_argument("--start", help="Fecha/hora inicial de Quito (ISO).")
    p.add_argument("--end", help="Fecha/hora final exclusiva de Quito (ISO).")
    p.add_argument("--frame", default="ALL", choices=("ALL", *FRAMES))
    p.add_argument("--out", type=Path, default=Path("deriv-csv"))
    args = p.parse_args()
    all_symbols = args.symbols.strip().upper() == "ALL"
    symbols = list(dict.fromkeys(x.strip() for x in args.symbols.split(",") if x.strip()))
    if not args.list:
        try:
            start, end = as_epoch(args.start), as_epoch(args.end)
            if start >= end or end > time.time() or end - start > 31 * 86400:
                raise ValueError("Usa un intervalo pasado de hasta 31 días.")
            if not all_symbols and (not symbols or any(not SYMBOL.fullmatch(x) for x in symbols)):
                raise ValueError("Usa códigos válidos separados por coma o ALL.")
        except (ValueError, TypeError) as e:
            p.error(str(e))
    from websocket import create_connection, WebSocketException
    client = PublicClient(create_connection)
    try:
        if args.list or all_symbols:
            available = catalog(client)
            if args.list:
                for sym, info in sorted(available.items()):
                    print(sym, info["mercado"], info["nombre"], sep="\t")
                return 0
            symbols = sorted(available)
        args.out.mkdir(parents=True, exist_ok=True)
        frames = list(FRAMES) if args.frame == "ALL" else [args.frame]
        manifest = {"fuente": "Deriv API pública; no historial de ejecución MT5",
                    "inicio_quito": stamp(start), "fin_exclusivo_quito": stamp(end),
                    "marcos": frames, "simbolos": {}}
        failures = 0
        for i, symbol in enumerate(symbols):
            try:
                result = export_frames(client, symbol, start, end, frames, args.out)
                manifest["simbolos"][symbol] = result
                has_files = any("archivo" in info for info in result.values())
                if not has_files or any("error" in info for info in result.values()):
                    failures += 1
            except (RuntimeError, OSError, KeyError, ValueError, WebSocketException) as e:
                failures += 1
                manifest["simbolos"][symbol] = {"error": str(e)}
                print(symbol, "ERROR:", e, flush=True)
                if isinstance(e, (ConnectionError, TimeoutError, WebSocketException)) and i + 1 < len(symbols):
                    client.close()
                    try:
                        client = PublicClient(create_connection)
                    except Exception as reconnect_error:
                        manifest["simbolos"].update({s: {"error": "No se pudo reconectar: " + str(reconnect_error)} for s in symbols[i + 1:]})
                        break
        (args.out / "resumen.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return int(bool(failures))
    finally:
        client.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError) as error:
        raise SystemExit("No se completó la consulta pública de Deriv: " + str(error))
