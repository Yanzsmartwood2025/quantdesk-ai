# Descargar velas de Deriv en CSV, sin entrar a una cuenta

En GitHub: **Actions → Descargar historial Deriv (CSV) → Run workflow**.
Elige el marco (M5 por defecto), las fechas en hora de Quito y los códigos.
Para las dos variantes de Volatility 25: `R_25,1HZ25V`.
`ALL` solicita las velas de todo el catálogo público vigente (incluye sintéticos y otros mercados); el histórico disponible depende de cada símbolo. Puede demorar; para revisar un grupo pequeño es preferible indicar sus códigos.
El archivo **historial-deriv** se descarga desde **Artifacts** del informe de ejecución. Caduca en 7 días. El resumen enumera símbolos fallidos y tramos sin vela; no se rellena ningún hueco. Un hueco puede corresponder al cierre normal de un mercado.
Si la ejecución falla en algún símbolo, conserva los CSV que sí logró obtener, si existen.

Desde un checkout:
```sh
python -m pip install websocket-client==1.9.2
python scripts/deriv_history.py --list
python scripts/deriv_history.py --symbols R_25,1HZ25V --frame M5 \
  --start 2026-12-09T02:30 --end 2026-12-17T02:30
```
El fin es exclusivo; rango máximo de 31 días. Para lotes más largos, divide por fechas. El programa solo consulta datos públicos [de Deriv](https://developers.deriv.com/docs/data/ticks-history/), sin claves, credenciales, ni acceso al motor de órdenes. Los precios no incluyen el spread ni las ejecuciones de MT5. No programa descargas ni opera.
