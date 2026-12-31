#!/usr/bin/env python3
"""얼굴 없는 '작은 채널 · 높은 조회수' 유튜브 주제 탐색기.

1) 넓은 시드 검색  2) 채널별 최근 영상 전수 확인  3) 성공 채널 제목에서 핵심 문구 추출
4) 그 문구로 재검색(반복)  5) 경쟁도 측정  6) 영상 프레임으로 얼굴 노출 판별  7) 보고서
"""
import argparse, collections, concurrent.futures as cf, csv, gzip, hashlib, json, math, re
import statistics as st, sys, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130 Safari/537.36"
# 이번 달 업로드: 3~20분 / 20분 초과
FILTERS = {"mid": "EgYIBBABGAU=", "long": "EgYIBBABGAI="}
STATS = collections.Counter()
_lock = threading.Lock()


# ---------- 수집 ----------
class Blocked(RuntimeError):
    pass


def fetch(url, ttl=86400, tries=3, lang="ko", need=b""):
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".gz")
    if f.exists() and time.time() - f.stat().st_mtime < ttl:
        return gzip.decompress(f.read_bytes())
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": lang})
            with urllib.request.urlopen(req, timeout=20) as r:
                body = r.read()
            if need not in body:      # 가끔 데이터 없는 페이지가 온다. 저장하지 않고 다시 받는다.
                time.sleep(1.5 * (i + 1))
                continue
            tmp = f.with_suffix(f".{threading.get_ident()}")
            tmp.write_bytes(gzip.compress(body, 1))
            tmp.replace(f)
            with _lock:
                STATS["ok"] += 1
            return body
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return b""
            if e.code == 429:
                raise Blocked("유튜브가 요청을 제한했습니다(429). 나중에 다시 실행하세요.")
        except OSError:
            pass
        time.sleep(1.5 * (i + 1))
    with _lock:
        STATS["fail"] += 1
    return b""


def page_data(url, lang):
    h = fetch(url, lang=lang, need=b"ytInitialData = ").decode("utf8", "replace")
    i = h.find("ytInitialData = ")
    try:
        return json.JSONDecoder().raw_decode(h, i + 16)[0] if i >= 0 else {}
    except ValueError:
        return {}


def walk(o, key):
    """문서 순서대로 key의 값을 모두 꺼낸다(재귀 대신 스택: 큰 페이지에서 훨씬 빠르다)."""
    stack = [(None, o)]
    while stack:
        k, v = stack.pop()
        if k == key:
            yield v
        if isinstance(v, dict):
            stack.extend(reversed(v.items()))
        elif isinstance(v, list):
            stack.extend((None, x) for x in reversed(v))


def text(o):
    return "" if not o else o.get("simpleText") or "".join(r["text"] for r in o.get("runs", []))


UNITS = {"천": 1e3, "만": 1e4, "억": 1e8, "万": 1e4, "億": 1e8, "k": 1e3, "m": 1e6, "b": 1e9,
         "thousand": 1e3, "million": 1e6, "billion": 1e9, "mil": 1e3, "millón": 1e6, "millones": 1e6}


def number(s, lang="ko"):
    """'조회수 1.2만회' -> 12000, '10,7 mil' -> 10700(es)"""
    m = re.search(r"(\d[\d,.]*)\s*(천|만|억|万|億|thousand|million|billion|millones|millón|mil|[KMB])?(?![a-z])", s or "", re.I)
    if not m:
        return 0
    d, unit = m[1].rstrip(".,"), UNITS.get((m[2] or "").lower(), 1)
    # 스페인어는 쉼표가 소수점, 마침표가 천 단위
    d = d.replace(".", "").replace(",", ".") if lang == "es" else d.replace(",", "")
    return round(float(d) * unit)


AGE = [(r"(\d+)\s*(?:개월|か月|ヶ月|mo\b|mes|month)", 30), (r"(\d+)\s*(?:년|年|y|año)", 365),
       (r"(\d+)\s*(?:주|週間|w|sem)", 7), (r"(\d+)\s*(?:시간|時間|h)", 1 / 24),
       (r"(\d+)\s*(?:초|분|秒|分|s\b|m\b|sec|seg|min)", 0), (r"(\d+)\s*(?:일|日|d)", 1)]


def age_days(s):
    if not s or not re.search(r"전|前|ago|hace", s):
        return None
    return next((int(m[1]) * k for p, k in AGE if (m := re.search(p, s))), None)


REGION = {"ko": "KR", "en": "US", "ja": "JP", "es": "MX"}
LANG = "ko"   # main()에서 --lang으로 정한다


def search(query):
    out = {}
    for sp in FILTERS.values():
        url = "https://www.youtube.com/results?" + urllib.parse.urlencode(
            {"search_query": query, "sp": sp, "hl": LANG, "gl": REGION[LANG]})
        for v in walk(page_data(url, LANG), "videoRenderer"):
            owner = v.get("ownerText")
            path = next(walk(owner, "canonicalBaseUrl"), None) if owner else None
            if path:
                out[v["videoId"]] = dict(id=v["videoId"], title=text(v["title"]), channel=text(owner),
                                         path=path, views=number(text(v.get("viewCountText")), LANG))
    return list(out.values())


SUBS = {"ko": r"구독자 (.+?)명", "en": r"^(.+?) subscribers?", "ja": r"登録者数 (.+?)人", "es": r"^(.+?)(?: de)? suscriptor"}
COUNT = {"ko": r"동영상 (.+?)개", "en": r"([\d.,]+\s*\w*) videos?$", "ja": r"([\d.,]+\s*[万億]?)\s*本の動画", "es": r"y (.+?) v[ií]deos?"}


def channel(path):
    d = page_data("https://www.youtube.com" + urllib.parse.quote(urllib.parse.unquote(path))
                  + f"/videos?hl={LANG}&gl={REGION[LANG]}", LANG)
    subs = count = 0
    for lab in walk(d.get("header"), "accessibilityLabel"):
        if isinstance(lab, str) and (m := re.search(SUBS[LANG], lab)):
            subs = number(m[1], LANG)
            c = re.search(COUNT[LANG], lab)
            count = number(c[1], LANG) if c else 0
            break
    vids = []
    for x in walk(d, "lockupViewModel"):
        m = x.get("metadata", {}).get("lockupMetadataViewModel", {})
        parts = [a.get("content") or "" for a in walk(m.get("metadata", {}), "text") if isinstance(a, dict)]
        # 마지막 두 칸이 조회수와 업로드 시점이다(공동 채널명이 앞에 붙을 수 있음)
        if len(parts) >= 2 and re.search(r"\d", parts[-2]) and age_days(parts[-1]) is not None:
            vids.append(dict(id=x.get("contentId"), title=m["title"]["content"],
                             views=number(parts[-2], LANG), age=age_days(parts[-1])))
    meta = next(walk(d, "channelMetadataRenderer"), {})
    return dict(path=path, name=meta.get("title", ""), desc=meta.get("description", ""),
                subs=subs, count=count, videos=vids)


def pmap(fn, items, workers, label):
    items, out = list(items), {}
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(fn, i): i for i in items}
        for f in cf.as_completed(futs):
            try:
                out[futs[f]] = f.result()
            except Blocked:
                for g in futs:
                    g.cancel()
                raise
    print(f"  {label}: {len(items)}건 (누적 요청 {STATS['ok']}, 실패 {STATS['fail']})", file=sys.stderr, flush=True)
    return out


# ---------- 채널 평가 ----------
# 제목이 그 언어인지 판별하는 흔한 글자/기능어
NATIVE = {"ko": "[가-힣]", "ja": "[ぁ-んァ-ヶ]",
          "en": r"\b(the|of|to|and|in|is|was|why|how|what|that|this|you|with|for|a|they|it|your)\b",
          "es": r"\b(el|la|los|las|de|del|que|qué|por|en|un|una|y|con|se|su|para|cómo|lo)\b"}
NATIVE_MIN = {"ko": .8, "ja": .8, "en": .7, "es": .7}


def evaluate(c, a):
    """기준: 구독자가 적고, 신생이고, 한 편이 아니라 '반복해서' 터졌는가."""
    # 올린 지 하루가 안 된 영상은 아직 평가할 수 없고, 120일이 넘은 영상은 현재 수요가 아니다.
    v = [x for x in c["videos"] if 1 <= x["age"] <= 120]
    c["n"] = len(v)
    if not v or not c["subs"]:
        c["ok"] = False
        return c
    bar = max(a.hit_views, 3 * c["subs"])
    hits = [x for x in v if x["views"] >= bar]
    c.update(median=st.median(x["views"] for x in v), best=max(x["views"] for x in v), hits=len(hits),
             hit_rate=len(hits) / len(v), ratio=st.median(x["views"] for x in v) / c["subs"],
             top=sorted(v, key=lambda x: -x["views"]),
             # 목록이 다 보이는 채널만 첫 업로드 시점을 확정할 수 있다
             first_days=max(x["age"] for x in c["videos"]) if c["count"] <= len(c["videos"]) else None)
    # 윌슨 하한: 영상 4개 중 4개보다 20개 중 15개를 더 믿는다
    p, n, z = c["hit_rate"], len(v), 1.28
    c["wilson"] = (p + z*z/(2*n) - z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))) / (1 + z*z/n)
    native = sum(bool(re.search(NATIVE[LANG], x["title"], re.I)) for x in v) / len(v)
    c["ok"] = (c["subs"] <= a.max_subs and len(v) >= 5 and len(hits) >= 3 and p >= .2
               and c["count"] <= a.max_videos and native >= NATIVE_MIN[LANG])
    return c


# ---------- 제목 언어 처리 ----------
_kiwi = None
STOP = set("이유 진짜 사람 이야기 영상 실제 충격 비밀 진실 공개 정리 세계 한국 모음 몰아보기 시간 오늘 하나 순간 최고 최초 "
           "정도 다큐 다큐멘터리 채널 구독 우리 자신 사실 정체 소름 역대 방법 경우 생각 마지막 처음 이것 그것 여기 무엇 "
           "가지 이후 결국 사이 안 뒤 앞 때 곳 것 수 중 전 후 년 월 일 개 명 번 위 속 편 부 말 1위".split())


STOP_X = {
    "en": set("the and for with that this was were why how what who when where are you your they their from into not but has have had "
              "his her its about than then out all just most ever never one real reason truth story part full episode video every more "
              "actually explained documentary history happened world secret secrets hidden inside after before that's don't can't it's "
              "people these those would could will did does over only first last every shocking because until years year".split()),
    "es": set("los las del que qué por con una uno unos para cómo como más sin sus esta este esto eso esa son fue era hay pero muy "
              "cuando donde nadie nunca todo todos toda verdad razón historia real mundo secreto secretos oculta años año entre "
              "desde hasta sobre porque quién así ser cada parte capítulo completo video documental hizo tiene lo que está".split()),
    "ja": set("理由 本当 解説 動画 世界 歴史 日本 最強 衝撃 真実 驚愕 話題 紹介 総集編 作業用 睡眠用 完全版 人生 現在 時代 最後 "
              "ゆっくり ゆっくり解説 ランキング まとめ 物語 秘密 結果 実話 一番 海外 日本人".split())}


def nouns(titles):
    if LANG in ("en", "es"):
        return [{w for w in re.findall(r"[a-záéíóúüñ][a-záéíóúüñ'’-]{2,}", re.sub(r"#\S+", " ", t.lower()))
                 if w not in STOP_X[LANG]} for t in titles]
    if LANG == "ja":   # 한자·가타카나 덩어리를 명사로 본다
        return [{w for w in re.findall(r"[一-龥々]{2,}|[ァ-ヶー]{3,}", re.sub(r"#\S+", " ", t))
                 if w not in STOP_X["ja"]} for t in titles]
    global _kiwi
    if _kiwi is None:
        from kiwipiepy import Kiwi
        _kiwi = Kiwi()
    res = []
    for toks in _kiwi.tokenize([re.sub(r"#\S+|[|｜ㅣ\[\]【】]", " ", t) for t in titles]):
        # 붙어 있는 명사는 합친다: 무인+도, 교도+소
        words, cur, end = [], "", -1
        for t in toks:
            if t.tag in ("NNG", "NNP", "XSN", "XR", "SL") and (not cur or t.start == end):
                cur += t.form
            else:
                words.append(cur)
                cur = t.form if t.tag in ("NNG", "NNP", "SL") else ""
            end = t.start + t.len
        words.append(cur)
        res.append({w for w in words if len(w) >= 2 and w not in STOP})
    return res


def keywords(c, df, total, k=3):
    """터진 영상 제목에서 반복되면서, 전체에서는 흔하지 않은 단어."""
    top = c["top"][:max(c["hits"], 5)]
    cnt = collections.Counter(w for s in nouns([x["title"] for x in top]) for w in s)
    sc = {w: n * math.log((total + 1) / (df.get(w, 0) + 1)) for w, n in cnt.items() if n >= 2}
    return sorted(sc, key=lambda w: -sc[w])[:k]


# ---------- 경쟁도 ----------
def competition(c, found, chans, a):
    """핵심어가 제목에 실제로 든 다른 채널만 세고, 작은 채널의 '평소' 성적을 본다."""
    keys = [k.lower() for k in c["keys"]]
    rel = {v["path"] for v, ns in found if any(k in v["title"].lower() for k in keys) and v["path"] != c["path"]}
    rel = [chans[p] for p in rel if p in chans and chans[p].get("n", 0) >= 3 and chans[p]["subs"]]
    small = [x for x in rel if x["subs"] <= a.max_subs]
    win = [x for x in small if x["median"] >= a.hit_views / 3]
    return dict(rivals=len(rel), small=len(small), small_win=len(win),
                win_rate=len(win) / len(small) if small else None,
                small_median=st.median(x["median"] for x in small) if small else None)


# ---------- 얼굴 판별 ----------
MODEL_FILES = ("shape_predictor_5_face_landmarks.dat", "dlib_face_recognition_resnet_model_v1.dat")


def face_models():
    """PyPI의 face_recognition_models 원본에서 모델 두 개만 꺼낸다(최초 1회, 약 100MB)."""
    import io, tarfile
    d = HERE / "models"
    if not all((d / n).exists() for n in MODEL_FILES):
        d.mkdir(exist_ok=True)
        with urllib.request.urlopen("https://pypi.org/pypi/face_recognition_models/0.3.0/json", timeout=30) as r:
            u = next(x for x in json.load(r)["urls"] if x["packagetype"] == "sdist")
        with urllib.request.urlopen(u["url"], timeout=120) as r:
            raw = r.read()
        if hashlib.sha256(raw).hexdigest() != u["digests"]["sha256"]:
            raise RuntimeError("얼굴 모델 파일이 손상되었습니다. 다시 실행하세요.")
        with tarfile.open(fileobj=io.BytesIO(raw)) as t:
            for m in t:
                if m.isfile() and Path(m.name).name in MODEL_FILES:
                    (d / Path(m.name).name).write_bytes(t.extractfile(m).read())
    return tuple(str(d / n) for n in MODEL_FILES)


_tl = threading.local()


def face_check(c, models):
    """영상 장면(25/50/75% 지점)에서 얼굴을 찾고, 같은 인물이 여러 영상에 나오면 '출연자 있음'."""
    import cv2, dlib, numpy as np
    if not hasattr(_tl, "m"):
        _tl.m = dlib.get_frontal_face_detector(), dlib.shape_predictor(models[0]), dlib.face_recognition_model_v1(models[1])
    det, shape, rec = _tl.m
    feats, frames, with_face, vids = [], 0, 0, 0
    for v in c["top"][:8]:
        got = False
        for i in (1, 2, 3):
            raw = fetch(f"https://i.ytimg.com/vi/{v['id']}/hq{i}.jpg", ttl=30 * 86400, tries=2)
            img = cv2.imdecode(np.frombuffer(raw, np.uint8), 1) if raw else None
            if img is None:
                continue
            got = True
            frames += 1
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            faces = [r for r, s, _ in zip(*det.run(rgb, 1, 0.1))]
            with_face += bool(faces)
            for r in faces:
                feats.append((v["id"], np.array(rec.compute_face_descriptor(rgb, shape(rgb, r)))))
        vids += got
    if vids < 3:
        return dict(face="확인불가", same_person=None, face_frames=None)
    best = 0
    for _, f in feats:
        best = max(best, len({w for w, g in feats if np.linalg.norm(f - g) < .42}))
    share, ff = best / vids, with_face / frames
    label = "출연자 있음" if share >= .5 else "애매함" if share >= .35 else "얼굴 없음" if ff < .15 else "출연자 없음(자료화면 인물)"
    return dict(face=label, same_person=round(share, 2), face_frames=round(ff, 2))


# ---------- 실행 ----------
def run(a):
    seeds = [s.strip() for s in Path(a.seeds).read_text("utf8").splitlines() if s.strip() and s[0] != "#"]
    seeds = seeds[:a.limit_seeds] if a.limit_seeds else seeds
    videos, chans, done, winners = {}, {}, set(), {}
    queries, by_query = seeds, {}
    for rnd in range(a.rounds + 1):
        queries = [q for q in dict.fromkeys(queries) if q not in done]
        if not queries:
            break
        print(f"[{rnd}차] 검색어 {len(queries)}개", file=sys.stderr)
        for q, r in pmap(search, queries, a.workers, "검색").items():
            by_query[q] = r
            videos.update((v["id"], v) for v in r)
        done.update(queries)
        need = {v["path"] for v in videos.values() if v["views"] >= a.min_views} - chans.keys()
        for p, c in pmap(channel, need, a.workers, "채널 확인").items():
            chans[p] = evaluate(c, a)
        winners = {p: c for p, c in chans.items() if c["ok"]}
        df = collections.Counter(w for s in nouns([v["title"] for v in videos.values()]) for w in s)
        for c in winners.values():
            c["keys"] = keywords(c, df, len(videos))
        queries = [" ".join(c["keys"][:2]) for c in winners.values() if c["keys"]]
        print(f"  누적: 영상 {len(videos)}, 채널 {len(chans)}, 통과 {len(winners)}", file=sys.stderr)
    # 경쟁도: 조회수가 낮은 채널까지 포함해야 실패율이 보인다
    winners = {p: c for p, c in winners.items() if c["keys"]}
    last = [q for q in {" ".join(c["keys"][:2]) for c in winners.values()} if q not in done]
    if last:
        by_query.update(pmap(search, last, a.workers, "경쟁 검색"))
    comp = {p: [(v, None) for v in by_query.get(" ".join(c["keys"][:2]), [])] for p, c in winners.items()}
    need = {v["path"] for r in comp.values() for v, _ in r} - chans.keys()
    for p, c in pmap(channel, need, a.workers, "경쟁 채널 확인").items():
        chans[p] = evaluate(c, a)
    for p, c in winners.items():
        c.update(competition(c, comp[p], chans, a))
        fresh = 1.2 if c["first_days"] is not None and c["first_days"] <= 120 else 1
        rate = c["win_rate"] if c["small"] >= 3 else .3   # 표본이 적으면 중립값
        crowd = 1 / (1 + c["rivals"] / 25)
        c["score"] = 100 * c["wilson"] * min(1, math.log10(1 + c["ratio"]) / 1.3) * (.5 + rate) * (.5 + crowd) * fresh / 1.8
    ranked = sorted(winners.values(), key=lambda c: -c["score"])
    if not a.no_face:
        d = face_models()
        for p, r in pmap(lambda i: face_check(ranked[i], d), range(min(a.face_top, len(ranked))), 4, "얼굴 판별").items():
            ranked[p].update(r)
    save(ranked, len(videos), len(chans), len(by_query), a)


def save(ranked, nv, nc, nq, a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cols = "score name url subs count first_days n hits hit_rate median best ratio keys rivals small small_win win_rate small_median face same_person face_frames top_titles".split()
    with open(out / "channels.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for c in ranked:
            c["url"] = "https://www.youtube.com" + urllib.parse.unquote(c["path"])
            c["top_titles"] = " / ".join(f"{x['title']} ({x['views']:,})" for x in c["top"][:5])
            row = [", ".join(c[k]) if k == "keys" else c.get(k) for k in cols]
            row = [round(x, 3) if isinstance(x, float) else x for x in row]
            # 남이 쓴 제목이 엑셀 수식으로 실행되지 않게 한다
            w.writerow(["'" + x if isinstance(x, str) and x[:1] in "=+-@" else x for x in row])
    ok = ("얼굴 없음", "출연자 없음(자료화면 인물)") + (("미검사",) if a.no_face else ())
    faceless = [c for c in ranked if c.setdefault("face", "미검사") in ok]
    L = [f"# 얼굴 없는 유튜브 주제 탐색 결과 [{LANG}] ({time.strftime('%Y-%m-%d')})", "",
         f"검색어 {nq}개, 영상 {nv:,}개, 채널 {nc:,}개를 확인해 {len(ranked)}개가 기준을 통과했고, 아래는 출연자가 없는 채널입니다.", ""]
    for i, c in enumerate(faceless[:a.top], 1):
        L += [f"## {i}. {c['name']} (점수 {c['score']:.0f})", "",
              f"- 채널: {c['url']}", f"- 핵심어: {', '.join(c['keys'])}",
              f"- 구독자 {c['subs']:,} / 조회수 중앙값 {c['median']:,.0f} / 최고 {c['best']:,}",
              f"- 반복 성공: 최근 120일 영상 {c['n']}개 중 {c['hits']}개",
              f"- 경쟁: 같은 핵심어 채널 {c['rivals']}개, 작은 채널 {c['small']}개 중 {c['small_win']}개가 평소에도 {a.hit_views // 3:,}회 이상",
              f"- 얼굴: {c.get('face', '미검사')}"]
        L += [f"  - {x['views']:,}회: {x['title']}" for x in c["top"][:4]] + [""]
    (out / "report.md").write_text("\n".join(L), "utf8")
    print(f"완료: {out}/report.md, {out}/channels.csv (통과 {len(ranked)}, 출연자 없음 {len(faceless)})", file=sys.stderr)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--lang", choices=list(REGION), default="ko", help="시장: ko 한국, en 미국, ja 일본, es 멕시코")
    p.add_argument("--seeds", help="기본값: seeds/<언어>.txt")
    p.add_argument("--out", help="기본값: output/<언어>")
    p.add_argument("--max-subs", type=int, default=10000, help="작은 채널로 볼 구독자 상한")
    p.add_argument("--max-videos", type=int, default=100, help="채널 총 영상 수 상한(신생 채널 위주)")
    p.add_argument("--hit-views", type=int, default=30000, help="'터졌다'고 볼 조회수")
    p.add_argument("--min-views", type=int, default=10000, help="이 조회수 이상인 영상의 채널을 확인")
    p.add_argument("--rounds", type=int, default=2, help="문구 추출 후 재검색 횟수")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--top", type=int, default=30)
    p.add_argument("--face-top", type=int, default=120)
    p.add_argument("--limit-seeds", type=int, default=0, help="시험용: 앞의 N개만")
    p.add_argument("--no-face", action="store_true")
    a = p.parse_args()
    global LANG
    LANG = a.lang
    a.seeds = a.seeds or str(HERE / "seeds" / f"{LANG}.txt")
    a.out = a.out or str(HERE / "output" / LANG)
    try:
        run(a)
    except Blocked as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
