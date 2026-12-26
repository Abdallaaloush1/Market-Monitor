#!/usr/bin/env python3
# EGX Market Monitor v0.1 - رصد يومي بعد الإغلاق، إشارات فقط بدون تنفيذ
import os, time, json
import requests

BOT = os.environ.get('TELEGRAM_BOT_TOKEN', '')
CHAT = os.environ.get('TELEGRAM_CHAT_ID', '')
CHANNEL = os.environ.get('TELEGRAM_CHANNEL_ID', '')

# أسهم سائلة EGX30/70 تقريبا - تتعدل مع الوقت
TICKERS = """COMI TMGH SWDY EAST ABUK MFPC SKPC AMOC ORWE HRHO EFIH FWRY ETEL EGCH JUFO
OCDI PHDC MNHD HELI MASR ORHD CIRA AUTO GBCO ALCN BTFH CCAP CIEB CLHO DCRC EGAL
EGBE EGTS EKHO EMFD EXPA FAIT HDBK IDHC ISPH KABO KRDI MBSC MENA MOIL MTIE NCGC
OFH ORAS PACH POUL PRCL QNBA RAYA RMDA SAUD SCEM SDTI SPMD SUGR TALM UEFM ZEOT
ARCC CNFN ELKA GTHE IFAP LUTS OBRI PRMH UNIT ACGC ADIB AFDI AMER ANFI ASCM ATLC
BIDI BIOC CERA COPR CSAG DOMT DTPP EDBM EFIC ELEC ELWA ENGC EOSB EPCO ETRS FERC
GGCC GSSC HCFI ICID IEEC ISMQ KZPC LCSW LOTM MEPA MHOT MPRC NHPS NINH OBRI OIH
OLFI PIOH RAKT REAC RTVC SCTS SEIG SIPC SNFC SVCE TORA UNIP VALU VERT WADI WKOL""".split()

def send(msg, channel=False):
    if not BOT or not CHAT:
        print(msg); return False
    targets = [CHAT] + ([CHANNEL] if channel and CHANNEL else [])
    ok = True
    for t in targets:
        try:
            r = requests.post(f'https://api.telegram.org/bot{BOT}/sendMessage',
                              json={'chat_id': t, 'text': msg}, timeout=20)
            ok = ok and r.ok
        except Exception as e:
            print('[TG]', e); ok = False
    return ok

def candles(sym):
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}.CA'
    try:
        r = requests.get(url, params={'range': '1y', 'interval': '1d'},
                         headers={'User-Agent': 'Mozilla/5.0'}, timeout=20)
        j = r.json()['chart']['result'][0]
        q = j['indicators']['quote'][0]
        rows = []
        for o, h, l, c, v in zip(q['open'], q['high'], q['low'], q['close'], q['volume']):
            if None in (o, h, l, c) or not v:
                continue
            rows.append((float(o), float(h), float(l), float(c), float(v)))
        return rows
    except Exception as e:
        print('[DATA]', sym, e); return []

def ema(vals, n):
    k = 2 / (n + 1); e = vals[0]
    for v in vals[1:]:
        e = v * k + e * (1 - k)
    return e

def rsi(closes, n=14):
    if len(closes) < n + 1: return 50.0
    gains = losses = 0.0
    for i in range(-n, 0):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0); losses += max(-d, 0)
    if losses == 0: return 100.0
    return 100 - 100 / (1 + (gains / n) / (losses / n))

def analyze(sym, cs):
    if len(cs) < 80: return None
    closes = [c[3] for c in cs]; vols = [c[4] for c in cs]
    price = closes[-1]
    e20, e50 = ema(closes, 20), ema(closes, 50)
    r = rsi(closes)
    vol_ratio = vols[-1] / (sum(vols[-21:-1]) / 20) if sum(vols[-21:-1]) else 0
    base = cs[-21:-1]
    base_hi = max(c[1] for c in base); base_lo = min(c[2] for c in base)
    base_range = (base_hi / base_lo - 1) * 100 if base_lo else 99
    hi60 = max(c[1] for c in cs[-61:-1])
    signals = []
    # كسر قاعدة: إغلاق فوق قمة 20 جلسة + فوليوم + قاعدة ضيقة نسبيا
    if price > base_hi and vol_ratio >= 1.5 and base_range <= 18 and r <= 72:
        signals.append(('كسر قاعدة', 8, f'كسر قمة 20 جلسة {base_hi:.2f} بفوليوم {vol_ratio:.1f}x، رينج قاعدة {base_range:.1f}%، RSI {r:.0f}'))
    # ترند بدري: فوق EMA50 وترييحة قرب EMA20 وRSI برد
    if price > e50 and e20 > e50 and abs(price / e20 - 1) <= 0.025 and 42 <= r <= 62 and closes[-1] > closes[-2]:
        signals.append(('ترند بدري', 8, f'ترييحة عند EMA20 {e20:.2f} وفوق EMA50 {e50:.2f}، RSI برد {r:.0f}'))
    # تجميع: فوليوم بيزيد والسعر لسه تحت قمة 60 جلسة ومش ممتد
    vol5 = sum(vols[-5:]) / 5; vol20 = sum(vols[-25:-5]) / 20
    if vol20 and vol5 / vol20 >= 1.6 and price < hi60 and price >= hi60 * 0.85 and (closes[-1] / closes[-6] - 1) * 100 <= 6 and 35 <= r <= 65:
        signals.append(('تجميع', 7, f'فوليوم 5 جلسات {vol5/vol20:.1f}x والسعر لسه تحت قمة 60 جلسة {hi60:.2f}، RSI {r:.0f}'))
    if not signals: return None
    name, score, why = max(signals, key=lambda x: x[1])
    stop = min(c[2] for c in cs[-10:]) * 0.995
    risk = price - stop
    if risk <= 0 or risk / price > 0.09: return None
    t1, t2, t3 = price + risk * 1.5, price + risk * 2.5, price + risk * 4
    return {'sym': sym, 'strat': name, 'score': score, 'price': price, 'stop': stop,
            't': (t1, t2, t3), 'why': why, 'vol': vol_ratio}

def main():
    t0 = time.time(); found = []; checked = 0
    for sym in sorted(set(TICKERS)):
        cs = candles(sym)
        if cs: checked += 1
        s = analyze(sym, cs)
        if s: found.append(s)
        time.sleep(0.25)
    found.sort(key=lambda x: (x['score'], x['vol']), reverse=True)
    lines = [f'🇪🇬 تقرير EGX اليومي | اتفحص {checked} سهم | إشارات {len(found)} | {time.time()-t0:.0f} ثانية']
    if not found:
        lines.append('مفيش إشارات النهاردة. الانتظار صفقة.')
    for i, s in enumerate(found, 1):
        lines.append(f"\n{i}. [{s['strat']}] {s['sym']} | تقييم {s['score']}/10\n"
                     f"دخول: {s['price']:.2f} | وقف: {s['stop']:.2f}\n"
                     f"هدف1: {s['t'][0]:.2f} | هدف2: {s['t'][1]:.2f} | هدف3: {s['t'][2]:.2f}\n"
                     f"السبب: {s['why']}\n"
                     f"إدارة: بيع 25% عند هدف1 وانقل الوقف للدخول | 50% عند هدف2 | 25% عند هدف3")
    report = '\n'.join(lines)
    print(report)
    send(report, channel=False)
    for s in found:
        send(f"🇪🇬 [{s['strat']} - ENTRY] {s['sym']}\nدخول: {s['price']:.2f} | وقف: {s['stop']:.2f}\n"
             f"هدف1: {s['t'][0]:.2f} | هدف2: {s['t'][1]:.2f} | هدف3: {s['t'][2]:.2f}\n{s['why']}",
             channel=True)

if __name__ == '__main__':
    main()
