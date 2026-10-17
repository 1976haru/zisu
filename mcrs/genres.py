"""Explicit genre packs, non-overlap filtering, KR/JP localized discovery.

Classifier is deliberately conservative: a query result can be REVIEW, not accepted.
The title/description determine genre, never the search keyword or location.
"""
from dataclasses import dataclass
import re

@dataclass(frozen=True)
class Genre:
    title: str
    positives: tuple[str, ...]
    negatives: tuple[str, ...]
    jp_queries: tuple[str, ...]
    kr_queries: tuple[str, ...]
    extra: tuple[str, ...] = ()

GENRES = {
 "CHILL_RAP": Genre("칠랩 · Chill Rap",
  ("チルラップ", "日本語ラップ", "メロウラップ", "メロディックラップ", "chill rap", "mellow rap", "감성랩", "칠랩", "멜로우랩", "감성 힙합", "チルヒップホップ", "chill hiphop", "chill hip-hop"),
  ("asmr", "瞑想", "睡眠用", "수면음악", "찬송가", "찬양", "クラシック", "클래식 음악", "ピアノソロ", "solo piano", "lofi beats to study", "jazz instrumental", "ジャズピアノ"),
  ("日本語ラップ チル メロウ プレイリスト", "チルラップ メロウ ヒップホップ", "女性ボーカル チルラップ R&B", "メロディックラップ 邦楽 チル", "日本語ラップ 甘いサビ", "エモい日本語ラップ チル", "チルヒップホップ R&B 邦楽", "メロウラップ 女性ボーカル", "チルラップ 1時間 プレイリスト", "Japanese Chill Rap Playlist", "チルR&B メロディックラップ", "おしゃれな日本語ラップ"),
  ("감성 칠랩 플레이리스트", "여자보컬 멜로딕 랩 감성힙합", "감성힙합 칠랩 믹스", "멜로우 랩 R&B", "한국어 감성랩 플레이리스트", "여성 보컬 힙합 부드러운 랩", "칠 힙합 가벼운 랩", "감성랩 달콤한 후렴", "새벽 감성랩 플레이리스트", "멜로딕 랩 1시간", "칠랩 R&B 국힙", "한국 힙합 멜로우 랩")),
 "MORNING_CHILL_RAP": Genre("모닝칠랩 · Morning Chill Rap",
  ("チルラップ", "日本語ラップ", "メロウラップ", "メロディックラップ", "chill rap", "mellow rap", "감성랩", "칠랩", "멜로우랩", "チルヒップホップ", "chill hiphop", "chill hip-hop", "감성 힙합"),
  ("asmr", "瞑想", "睡眠用", "수면음악", "찬송가", "찬양", "クラシック", "클래식 음악", "ピアノソロ", "solo piano", "lofi beats to study", "jazz instrumental", "ジャズピアノ", "ハードコアラップ", "hardcore rap"),
  ("朝に聴きたい チルラップ", "朝カフェ チルラップ R&B", "朝のメロウヒップホップ", "モーニングチルラップ プレイリスト", "休日の朝 チルR&B ヒップホップ", "朝の日本語ラップ 作業用BGM", "朝のグルーヴ メロウラップ", "朝のドライブ メロウラップ", "朝 女性ボーカル チルラップ", "朝に聴くメロディックラップ", "朝 カフェ チルヒップホップ", "Morning Chill Rap Japan"),
  ("아침 감성 칠랩", "모닝칠랩 여성보컬", "아침 카페 멜로딕 랩", "모닝 칠 힙합 R&B", "아침 듣는 감성랩", "주말 아침 멜로우랩", "출근길 감성 힙합", "모닝 카페 여성 힙합", "감성랩 아침 플레이리스트", "아침 그루브 칠랩", "아침 드라이브 칠랩", "Morning Chill Rap Korea"),
  ("朝", "モーニング", "午前", "morning", "朝カフェ", "아침", "모닝", "출근길", "오전")),
 "RNB_HIPHOP": Genre("감성 R&B 힙합",
  ("R&B", "R＆B", "リズムアンドブルース", "ネオソウル", "neo soul", "소울", "힙합", "hip hop", "ヒップホップ", "エモラップ", "emotional hiphop"),
  ("asmr", "瞑想", "睡眠用", "찬양", "클래식 음악", "クラシック", "ピアノソロ", "jazz instrumental"),
  ("ジャパニーズR&B ヒップホップ", "エモいR&B 邦楽 プレイリスト", "女性ボーカル チルR&B", "メロウ R&B ヒップホップ", "日本語R&B ラップ", "夜 R&B メロウプレイリスト", "感情的なヒップホップ 邦楽", "ネオソウル R&B 邦楽", "甘いサビ R&B ラップ", "R&B 日本語ラップ", "Japanese Emotional R&B", "おしゃれなR&B 邦楽"),
  ("감성 R&B 힙합", "여성보컬 알앤비 힙합", "감성 힙합 랩 R&B", "멜로우 알앤비 플레이리스트", "한국어 R&B 감성랩", "여자보컬 감성 알앤비", "네오소울 힙합", "달콤한 후렴 감성랩", "한국 R&B 힙합", "새벽 감성 알앤비", "Emotional R&B Korea", "부드러운 힙합 알앤비")),
 "CAFE_CHILL": Genre("카페 칠팝 · Cafe Chill",
  ("カフェ", "cafe", "café", "チルポップ", "chill pop", "카페", "칠팝", "acoustic pop", "アコースティック", "어쿠스틱", "ボサノバ", "bossa nova"),
  ("ハードコアラップ", "hardcore rap", "ヘヴィメタル", "heavy metal", "クラシック", "클래식 음악", "찬양", "수면음악"),
  ("朝カフェ チルポップ", "カフェ 女性ボーカル 洋楽", "朝のカフェ おしゃれな洋楽", "カフェ BGM チルポップ 女性歌手", "モーニングカフェ プレイリスト", "アコースティックポップ カフェ", "休日の朝 カフェボーカル", "カフェ チルR&B 洋楽", "心地よいカフェ洋楽", "朝のカフェ アコースティック", "洋楽カフェ プレイリスト", "カフェ ボサノバ 女性ボーカル"),
  ("아침 카페 칠팝", "감성 카페 여성보컬", "모닝 카페 팝 플레이리스트", "카페 어쿠스틱팝", "카페 BGM 칠팝", "아침 카페 알앤비", "잔잔한 여성보컬 카페팝", "브런치 음악 칠팝", "모닝 카페 팝송", "감성 카페 플레이리스트", "카페 보사노바 보컬", "작업할 때 카페팝")),
 "OLD_POP": Genre("7080 올드팝 · Oldies",
  ("oldies", "old pop", "oldpop", "60s", "70s", "80s", "60年代", "70年代", "80年代", "オールディーズ", "懐かしい洋楽", "7080", "옛날 팝송", "올드팝", "추억의 팝송"),
  ("chill rap", "チルラップ", "japanese hiphop", "힙합", "하드코어", "EDM", "エレクトロ"),
  ("懐かしい洋楽 70年代 80年代", "オールディーズ 60年代", "70年代 洋楽 女性ボーカル", "80年代 懐かしい洋楽", "昭和 洋楽 バラード", "60年代 70年代 オールディーズ", "懐かしの洋楽プレイリスト", "70年代 ソフトロック", "80年代 オールディーズ", "懐かしいポップス", "Oldies Japan Playlist", "70年代 80年代 洋楽名曲"),
  ("7080 올드팝 플레이리스트", "추억의 팝송 70년대", "60년대 올드팝 명곡", "80년대 팝송 모음", "시니어 올드팝", "옛날 팝송 감성", "7080 추억의 팝송", "올드팝 여성보컬", "옛날 감성 팝송", "7080 팝 발라드", "Oldies 70s 80s Korea", "7080 카페 팝송")),
 "JAZZ_LOUNGE": Genre("재즈 라운지 · Jazz Lounge",
  ("ジャズ", "jazz", "재즈", "スムースジャズ", "smooth jazz", "ラウンジ", "lounge", "보사노바", "bossa nova"),
  ("チルラップ", "감성랩", "하드코어", "hardcore", "metal", "EDM", "テクノ"),
  ("ジャズラウンジ プレイリスト", "朝のスムースジャズ カフェ", "夜のジャズバー BGM", "女性ジャズボーカル カフェ", "ジャズピアノ 朝", "スムースジャズ 作業用", "ジャズラウンジ 1時間", "カフェ ジャズ ボーカル", "大人のジャズ バラード", "ジャズ ボサノバ ラウンジ", "おしゃれなジャズプレイリスト", "Jazz Lounge Japan"),
  ("재즈 라운지 플레이리스트", "모닝 스무스 재즈", "카페 재즈 여성보컬", "재즈 바 음악", "피아노 재즈 라운지", "브런치 재즈 음악", "감성 재즈 플레이리스트", "스무스 재즈 카페", "보사노바 재즈 라운지", "7080 재즈 라운지", "재즈 카페 한시간", "Jazz Lounge Korea")),
}

@dataclass(frozen=True)
class Verdict:
    decision: str
    score: int
    reason: str


def _contains(text: str, term: str) -> bool:
    # Latin word boundaries prevent 'rap' in 'trap' and 'pop' in 'popular'.
    t = term.casefold()
    if all(ord(c) < 128 for c in t) and len(t) < 5:
        return bool(re.search(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])", text))
    return t in text


def assess(genre_id: str, title: str, description: str = "") -> Verdict:
    genre = GENRES[genre_id]
    title = (title or "").casefold()
    description = (description or "")[:1000].casefold()
    positive_title = [p for p in genre.positives if _contains(title, p)]
    positive_desc = [p for p in genre.positives if p not in positive_title and _contains(description, p)]
    negative = [n for n in genre.negatives if _contains(title, n) or _contains(description, n)]
    if negative:
        return Verdict("제외", 0, f"장르 충돌: {', '.join(negative[:3])}")
    score = min(100, 42 * bool(positive_title) + 18 * min(len(positive_title), 2) + 12 * min(len(positive_desc), 2))
    if genre.extra:
        has_morning = any(_contains(title, term) or _contains(description, term) for term in genre.extra)
        if not has_morning:
            return Verdict("검토", min(score, 39), "모닝/아침 시간대 단서가 부족함")
        score = min(100, score + 25)
    if positive_title and score >= 60:
        return Verdict("적합", score, "장르 일치: " + ", ".join(positive_title[:3]))
    if positive_desc or positive_title:
        return Verdict("검토", score, "장르 단서 약함 — 운영자 확인 필요")
    return Verdict("검토", 0, "장르 단서 없음 — 자동 분류 보류")


def search_terms(genre_id: str, market: str) -> tuple[str,...]:
    genre = GENRES[genre_id]
    return genre.jp_queries if market == "JP" else genre.kr_queries
