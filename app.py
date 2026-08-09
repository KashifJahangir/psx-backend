from flask import Flask, jsonify
from flask_cors import CORS
from psxdata import PSXClient
import pandas as pd
from datetime import datetime
import threading
import os

app = Flask(__name__)
CORS(app)

psx = PSXClient()

_cache = {
    'market_data': None,
    'market_data_time': None,
    'quote_cache': {},
}
_cache_lock = threading.Lock()

CACHE_TTL_SECONDS = 60


def _is_cache_valid(cache_time):
    if cache_time is None:
        return False
    return (datetime.now() - cache_time).total_seconds() < CACHE_TTL_SECONDS


def _parse_number(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, (int, float)):
        return round(float(val), 2)
    try:
        return float(str(val).replace(',', ''))
    except:
        return None


@app.route('/')
def home():
    return jsonify({
        'message': 'PSX Stock API',
        'endpoints': {
            '/api/market-data': 'All KSE-100 stocks',
            '/api/quote/<symbol>': 'Quote for symbol (e.g. /api/quote/WTL)',
            '/api/health': 'Health check'
        }
    })


@app.route('/api/market-data')
def get_market_data():
    with _cache_lock:
        if _is_cache_valid(_cache.get('market_data_time')):
            return jsonify({'success': True, 'cached': True, 'data': _cache['market_data']})

    try:
        df = psx.indices('KSE100')
        if df is None or df.empty:
            return jsonify({'success': False, 'error': 'No data from PSX'}), 503

        stocks = []
        for _, row in df.iterrows():
            symbol = str(row.get('symbol', '')).strip()
            name = str(row.get('name', '')).strip()
            current = _parse_number(row.get('current'))
            ldcp = _parse_number(row.get('ldcp'))
            change = _parse_number(row.get('change'))

            change_pct_str = str(row.get('change_pct', '0%')).replace('%', '').strip()
            try:
                change_pct = float(change_pct_str)
            except:
                change_pct = 0.0

            stocks.append({
                'symbol': symbol,
                'name': name,
                'price': current,
                'prev_close': ldcp,
                'change': change,
                'change_percent': change_pct,
            })

        total_value = sum(s['price'] for s in stocks if s['price'])
        total_change = sum(s['change'] for s in stocks if s['change'] is not None)
        prev_total = total_value - total_change if total_value != total_change else 1

        market_data = {
            'index': {
                'name': 'KSE-100',
                'value': round(total_value, 2),
                'change': round(total_change, 2),
                'change_percent': round((total_change / prev_total) * 100, 2) if prev_total else 0.0
            },
            'stocks': stocks,
            'count': len(stocks),
            'updated_at': datetime.now().isoformat()
        }

        with _cache_lock:
            _cache['market_data'] = market_data
            _cache['market_data_time'] = datetime.now()

        return jsonify({'success': True, 'cached': False, 'data': market_data})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/quote/<symbol>')
def get_quote(symbol):
    symbol = symbol.upper().strip()

    with _cache_lock:
        cached = _cache['quote_cache'].get(symbol)
        if cached and _is_cache_valid(cached.get('time')):
            return jsonify({'success': True, 'cached': True, 'data': cached['data']})

    try:
        df = psx.quote(symbol)
        if df is None or df.empty:
            return jsonify({'success': False, 'error': f'Symbol {symbol} not found'}), 404

        row = df.iloc[0]
        data = {
            'symbol': symbol,
            'price': _parse_number(row.get('price')),
            'change': _parse_number(row.get('change')),
            'change_percent': _parse_number(row.get('change_pct')),
            'volume_avg_30d': _parse_number(row.get('volume_avg_30d')),
            'updated_at': datetime.now().isoformat()
        }

        with _cache_lock:
            _cache['quote_cache'][symbol] = {'data': data, 'time': datetime.now()}

        return jsonify({'success': True, 'cached': False, 'data': data})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/health')
def health_check():
    return jsonify({'status': 'ok', 'time': datetime.now().isoformat()})


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)