"""
월드 오브 탱크 연말연시 작전 2027 대형 상자 계산기 (Streamlit)

실행: streamlit run main.py

- 예산으로 살 수 있는 최적 패키지 조합 계산
- 목표 상자 수(예: 천장 50개)까지 필요한 최소 금액 계산
- 공식 확률표 기반 개봉 시뮬레이션 (천장, 중복 전차 골드 대체 반영)

확률/가격 출처: 월드 오브 탱크 아시아 공식 공지(holiday-ops-2027-large-boxes),
가격은 2026-12-04 아시아 서버 프리미엄 상점(KRW) 기준.
"""

import random
from collections import Counter
from dataclasses import dataclass

import pandas as pd
import streamlit as st


# ─────────────────────────────────────────────
# 1. 패키지 데이터
# ─────────────────────────────────────────────
@dataclass(frozen=True)
class Package:
    name: str
    boxes: int
    price: int          # 판매가 (원)
    original: int       # 정가 (원)
    discount: int       # 할인율 (%)

    @property
    def per_box(self) -> float:
        return self.price / self.boxes


PACKAGES = [
    Package("상자 12개", 12, 30_560, 33_970, 10),
    Package("상자 28개", 28, 63_260, 79_270, 20),
    Package("상자 80개", 80, 151_450, 226_480, 33),
    Package("상자 160개", 160, 294_410, 452_960, 35),
    Package("상자 240개", 240, 407_650, 679_440, 40),
]

PITY = 50                 # 49개 연속 미획득 시 50번째 상자에서 8~10단계 전차 확정
ZIQIANG_BOXES = 10        # 10개 이상 개봉 + 차고 장식 10단계 → Ziqiang
GUARANTEED_GOLD = 250
RESOURCES_PER_BOX = 50 + 150


# ─────────────────────────────────────────────
# 2. 확률 데이터 (공식 공지 기준, 단위 %)
# ─────────────────────────────────────────────
# 메인 보상: 세 분류의 합이 100%
MAIN_CATEGORIES = {
    "currency": 85.94,   # 골드·크레딧·프리미엄
    "high": 2.4,         # 8~10단계 프리미엄 전차
    "low": 11.66,        # 2~5단계 프리미엄 전차
}

# (이름, 그룹 내 확률, 보상 종류, 수량)
CURRENCY_ITEMS = [
    ("250골드", 17.45, "gold", 250),
    ("500골드", 5.82, "gold", 500),
    ("1,000골드", 1.94, "gold", 1000),
    ("10만 크레딧", 23.30, "credits", 100_000),
    ("50만 크레딧", 8.73, "credits", 500_000),
    ("프리미엄 1일", 30.16, "premium", 1),
    ("프리미엄 3일", 8.73, "premium", 3),
    ("프리미엄 7일", 3.87, "premium", 7),
]

# (이름, 단계, 그룹 내 확률, 중복 시 대체 골드)
HIGH_TANKS = [
    ("FV4602 Victorious", 10, 5.42, 22_500),
    ("AMX 29 Bélier", 10, 5.42, 22_500),
    ("Kolczatka", 9, 20.83, 10_350),
    ("Donnola", 9, 20.83, 8_825),
    ("HWK 40", 9, 20.83, 11_050),
    ("XM94 Shadow", 8, 26.67, 6_750),
]

LOW_TANKS = [
    ("Pz.Kpfw. T 34 747 (r)", 5, 6.0, 1_500),
    ("E 10", 5, 6.0, 1_500),
    ("A20", 4, 24.53, 950),
    ("T-26A", 3, 31.73, 500),
    ("Christie M1921", 2, 31.74, 500),
]

# 추가 보상 (메인 보상과 별개로 각각 판정)
EXTRA_CHANCES = {"style": 5.0, "attachment": 6.0, "decoration": 25.0}

STYLES = [
    ("Object 430U (신규)", 10), ("Type 71 (신규)", 10),
    ("Kampfpanzer 67 (신규)", 10), ("Concept No. 5 (신규)", 9),
    ("AMX 50 Foch B / Foch (155) (신규)", 9),
    ("CS-63 (복귀)", 10), ("BZ-75 (복귀)", 11), ("Char Futur 4 (복귀)", 11),
    ("Rheinmetall Panzerwagen (복귀)", 10), ("Kunze Panzer (복귀)", 10),
]

# (이름, 테마, 등급, 그룹 내 확률)
ATTACHMENTS = [
    ("구식 TV", "레트로 감성", "전설", 2), ("랜파티 PC 세트", "레트로 감성", "특급", 5.83),
    ("레트로 광선총 게임기", "레트로 감성", "희귀", 8.51),
    ("비디오테이프 컬렉션", "레트로 감성", "희귀", 8.5),
    ("스테레오 오디오 세트", "레트로 감성", "희귀", 8.5),
    ("풍속계", "극지 모험", "전설", 2), ("고출력 전조등", "극지 모험", "특급", 5.83),
    ("보급품 운송 썰매", "극지 모험", "희귀", 8.5),
    ("극지 생존 도구", "극지 모험", "희귀", 8.5),
    ("발전기와 연료통", "극지 모험", "희귀", 8.5),
    ("팝콘포", "중화풍 길거리", "전설", 2), ("네온 국수 간판", "중화풍 길거리", "특급", 5.83),
    ("구리 화로 전골", "중화풍 길거리", "희귀", 8.5),
    ("만두 가판대", "중화풍 길거리", "희귀", 8.5),
    ("길거리 점포", "중화풍 길거리", "희귀", 8.5),
]

DECORATION_COUNT = 57     # 장식 48종 + 트리 색상 9종, 각 1.754%

ALL_TANKS = {name: comp for name, _, _, comp in HIGH_TANKS + LOW_TANKS}


# ─────────────────────────────────────────────
# 3. 구매 계산
# ─────────────────────────────────────────────
UNIT = 10  # 모든 가격이 10원 단위


@st.cache_data
def max_boxes_table(max_budget: int):
    """dp[c] = 정확히 c*UNIT 원을 써서 살 수 있는 최대 상자 수 (불가능하면 -1)."""
    size = max_budget // UNIT + 1
    dp = [-1] * size
    choice = [-1] * size
    dp[0] = 0
    for c in range(size):
        if dp[c] < 0:
            continue
        for i, p in enumerate(PACKAGES):
            n = c + p.price // UNIT
            if n < size and dp[c] + p.boxes > dp[n]:
                dp[n] = dp[c] + p.boxes
                choice[n] = i
    return dp, choice


def reconstruct(choice, c):
    cnt = Counter()
    while c > 0:
        i = choice[c]
        cnt[i] += 1
        c -= PACKAGES[i].price // UNIT
    return cnt


def best_purchase(budget: int):
    """예산 내 최대 상자 수 조합 (같은 상자 수면 더 싼 쪽)."""
    dp, choice = max_boxes_table(budget + PACKAGES[-1].price)
    limit = budget // UNIT
    best_c, best_boxes = 0, 0
    for c in range(limit + 1):
        if dp[c] > best_boxes:
            best_c, best_boxes = c, dp[c]
    # 예산을 조금 넘겨서 상자를 더 받는 가장 싼 경우
    upgrade = None
    for c in range(limit + 1, len(dp)):
        if dp[c] > best_boxes:
            upgrade = (c, dp[c])
            break
    return best_boxes, best_c * UNIT, reconstruct(choice, best_c), upgrade, choice


def min_cost_for(target: int):
    """target개 이상을 사는 최소 금액과 조합."""
    if target <= 0:
        return 0, Counter()
    size = target + max(p.boxes for p in PACKAGES)
    INF = float("inf")
    cost = [INF] * (size + 1)
    pick = [-1] * (size + 1)
    cost[0] = 0
    for b in range(size + 1):
        if cost[b] == INF:
            continue
        for i, p in enumerate(PACKAGES):
            nb = b + p.boxes
            if nb <= size and cost[b] + p.price < cost[nb]:
                cost[nb] = cost[b] + p.price
                pick[nb] = i
    best_b = min(range(target, size + 1), key=lambda b: (cost[b], -b))
    cnt = Counter()
    b = best_b
    while b > 0:
        i = pick[b]
        cnt[i] += 1
        b -= PACKAGES[i].boxes
    return int(cost[best_b]), cnt


def combo_text(cnt: Counter) -> str:
    if not cnt:
        return "-"
    return " + ".join(f"{PACKAGES[i].name} × {k}" for i, k in sorted(cnt.items()))


def combo_boxes(cnt: Counter) -> int:
    return sum(PACKAGES[i].boxes * k for i, k in cnt.items())


# ─────────────────────────────────────────────
# 4. 개봉 시뮬레이션
# ─────────────────────────────────────────────
def weighted(rng, items, weight_idx):
    return rng.choices(items, weights=[it[weight_idx] for it in items])[0]


def simulate(n_boxes: int, owned: set, pity_start: int, rng: random.Random):
    owned = set(owned)
    got_attach = set()
    r = {
        "gold": 0, "comp_gold": 0, "credits": 0, "premium": 0,
        "resources": 0, "decorations": 0,
        "new_tanks": [], "dup_tanks": [],
        "styles": Counter(), "attachments": [], "log": [],
    }
    pity = pity_start
    cats = list(MAIN_CATEGORIES.items())

    for i in range(1, n_boxes + 1):
        r["gold"] += GUARANTEED_GOLD
        r["resources"] += RESOURCES_PER_BOX

        if pity >= PITY - 1:
            cat = "high"
            forced = True
        else:
            cat = weighted(rng, cats, 1)[0]
            forced = False

        if cat == "currency":
            _, _, kind, amount = weighted(rng, CURRENCY_ITEMS, 1)
            r[kind] += amount
            pity += 1
        else:
            pool = HIGH_TANKS if cat == "high" else LOW_TANKS
            name, tier, _, comp = weighted(rng, pool, 2)
            if name in owned:
                r["comp_gold"] += comp
                r["dup_tanks"].append(name)
                status = f"중복 → {comp:,}골드"
            else:
                owned.add(name)
                r["new_tanks"].append(name)
                status = "신규"
            if forced:
                status += " (천장)"
            r["log"].append({"상자 번호": i, "전차": name, "단계": tier, "결과": status})
            pity = 0 if cat == "high" else pity + 1

        if rng.random() * 100 < EXTRA_CHANCES["style"]:
            r["styles"][weighted(rng, STYLES, 1)[0]] += 1
        if rng.random() * 100 < EXTRA_CHANCES["attachment"]:
            pool = [a for a in ATTACHMENTS if a[0] not in got_attach] or ATTACHMENTS
            a = weighted(rng, pool, 3)
            got_attach.add(a[0])
            r["attachments"].append(f"{a[0]} ({a[2]})")
        if rng.random() * 100 < EXTRA_CHANCES["decoration"]:
            r["decorations"] += 1

    r["end_pity"] = pity
    return r


def expected_gold_per_box(owned: set) -> float:
    cur = sum(p * amt for _, p, kind, amt in CURRENCY_ITEMS if kind == "gold") / 100
    ev = GUARANTEED_GOLD + MAIN_CATEGORIES["currency"] / 100 * cur
    for pool, key in ((HIGH_TANKS, "high"), (LOW_TANKS, "low")):
        for name, _, p, comp in pool:
            if name in owned:
                ev += MAIN_CATEGORIES[key] / 100 * p / 100 * comp
    return ev


# ─────────────────────────────────────────────
# 5. 화면
# ─────────────────────────────────────────────
st.set_page_config(page_title="상자깡 계산기 2027", page_icon="🎁", layout="wide")
st.title("🎁 연말연시 작전 2027 대형 상자 계산기")
st.caption("월드 오브 탱크 아시아 서버 · 가격은 2026-12-04 프리미엄 상점(KRW) 기준 · 비공식 팬 도구")

with st.sidebar:
    st.header("내 정보")
    budget = st.number_input("예산 (원)", min_value=0, max_value=3_000_000,
                             value=100_000, step=10_000)
    owned = set(st.multiselect(
        "이미 보유한 전차 (중복 시 골드로 대체)", list(ALL_TANKS.keys())))
    pity_start = st.number_input(
        "현재 천장 카운트 (8~10단계 전차 없이 연 상자 수)",
        min_value=0, max_value=PITY - 1, value=0)

tab_buy, tab_sim, tab_prob = st.tabs(["💰 구매 계산", "🎲 개봉 시뮬레이션", "📊 확률표"])

# ── 구매 계산 ──
with tab_buy:
    st.subheader("패키지 가격표")
    st.dataframe(pd.DataFrame([{
        "패키지": p.name, "상자 수": p.boxes, "정가": f"{p.original:,}원",
        "판매가": f"{p.price:,}원", "할인": f"-{p.discount}%",
        "개당 가격": f"{p.per_box:,.0f}원",
    } for p in PACKAGES]), hide_index=True, use_container_width=True)

    st.subheader("예산으로 살 수 있는 최대 상자")
    boxes, spent, cnt, upgrade, _ = best_purchase(int(budget))
    cheapest = PACKAGES[0]
    if boxes == 0:
        st.warning(f"예산이 부족해요. **{cheapest.price - budget:,}원** 더 모으면 "
                   f"{cheapest.name}({cheapest.price:,}원)를 살 수 있어요.")
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("상자 수", f"{boxes}개")
        c2.metric("사용 금액", f"{spent:,}원", f"잔액 {budget - spent:,}원", delta_color="off")
        c3.metric("개당 가격", f"{spent / boxes:,.0f}원")
        st.write(f"**추천 조합:** {combo_text(cnt)}")
        if upgrade:
            up_cost, up_boxes = upgrade[0] * UNIT, upgrade[1]
            st.info(f"**{up_cost - budget:,}원** 더 내면 상자 **{up_boxes}개**(+{up_boxes - boxes}개)를 "
                    f"살 수 있어요. 개당 {spent / boxes:,.0f}원 → {up_cost / up_boxes:,.0f}원")

    st.subheader("목표 상자 수까지 최소 금액")
    remaining_pity = PITY - pity_start
    target = st.number_input("목표 상자 수", min_value=1, max_value=2000,
                             value=remaining_pity,
                             help=f"기본값은 현재 카운트 기준 천장(8~10단계 전차 확정)까지 남은 상자 수예요.")
    cost, tcnt = min_cost_for(int(target))
    st.write(f"**{target}개 이상** 사려면 최소 **{cost:,}원** · "
             f"{combo_text(tcnt)} (총 {combo_boxes(tcnt)}개)")
    if cost > budget:
        st.caption(f"현재 예산보다 {cost - budget:,}원 더 필요해요.")

    ev = expected_gold_per_box(owned)
    st.subheader("상자 1개당 기대 골드")
    st.write(f"확정 250골드 + 추가 골드 + 중복 전차 대체 골드 = 약 **{ev:,.0f}골드**")
    st.caption("보유 전차를 사이드바에서 고르면 중복 대체 골드가 반영돼요. "
               "크레딧·프리미엄·전차·스타일 가치는 제외한 값이에요.")

# ── 시뮬레이션 ──
with tab_sim:
    st.subheader("개봉 시뮬레이션")
    default_n = boxes if boxes > 0 else 50
    col1, col2, col3 = st.columns(3)
    n_boxes = col1.number_input("열 상자 수", min_value=1, max_value=2000, value=default_n)
    runs = col2.number_input("반복 횟수 (1이면 상세 결과)", min_value=1, max_value=2000, value=1)
    seed_txt = col3.text_input("시드 (비우면 매번 랜덤)", "")

    if st.button("상자 열기 🎁", type="primary"):
        rng = random.Random(int(seed_txt)) if seed_txt.strip().isdigit() else random.Random()

        if runs == 1:
            r = simulate(int(n_boxes), owned, int(pity_start), rng)
            total_gold = r["gold"] + r["comp_gold"]
            m = st.columns(4)
            m[0].metric("총 골드", f"{total_gold:,}", f"중복 대체 {r['comp_gold']:,}", delta_color="off")
            m[1].metric("크레딧", f"{r['credits']:,}")
            m[2].metric("프리미엄", f"{r['premium']}일")
            m[3].metric("작전 자원", f"{r['resources']:,}")

            st.write(f"**신규 전차:** {', '.join(r['new_tanks']) or '없음'}")
            if r["dup_tanks"]:
                st.write(f"**중복 전차(골드 대체):** {', '.join(r['dup_tanks'])}")
            if r["log"]:
                st.dataframe(pd.DataFrame(r["log"]), hide_index=True, use_container_width=True)
            st.write(f"**3D 스타일:** " + (", ".join(f"{k} ×{v}" for k, v in r["styles"].items()) or "없음"))
            st.write(f"**3D 부착물:** {', '.join(r['attachments']) or '없음'}")
            st.write(f"**장식:** {r['decorations']}개")
            st.caption(f"종료 시 천장 카운트: {r['end_pity']} / {PITY - 1}")
            if n_boxes >= ZIQIANG_BOXES:
                st.success("10개 이상 개봉! 차고 장식 10단계를 달성하면 Ziqiang(9단계)을 받을 수 있어요.")
        else:
            agg = Counter()
            tank_hit = Counter()
            any_high = 0
            high_names = {t[0] for t in HIGH_TANKS}
            progress = st.progress(0.0)
            for k in range(int(runs)):
                r = simulate(int(n_boxes), owned, int(pity_start), rng)
                agg["gold"] += r["gold"] + r["comp_gold"]
                agg["credits"] += r["credits"]
                agg["premium"] += r["premium"]
                agg["styles"] += sum(r["styles"].values())
                agg["attachments"] += len(r["attachments"])
                for t in set(r["new_tanks"]):
                    tank_hit[t] += 1
                if high_names & set(r["new_tanks"]):
                    any_high += 1
                if k % 20 == 0:
                    progress.progress((k + 1) / runs)
            progress.empty()

            m = st.columns(4)
            m[0].metric("평균 골드", f"{agg['gold'] / runs:,.0f}")
            m[1].metric("평균 크레딧", f"{agg['credits'] / runs:,.0f}")
            m[2].metric("평균 프리미엄", f"{agg['premium'] / runs:.1f}일")
            m[3].metric("신규 8~10단계 1대 이상", f"{any_high / runs * 100:.1f}%")
            st.write(f"평균 3D 스타일 {agg['styles'] / runs:.2f}개 · 평균 3D 부착물 {agg['attachments'] / runs:.2f}개")

            st.write("**전차별 신규 획득 확률**")
            st.dataframe(pd.DataFrame([{
                "전차": name, "단계": tier,
                "획득 확률": f"{tank_hit[name] / runs * 100:.1f}%",
                "보유 중": "✔" if name in owned else "",
            } for name, tier, _, _ in HIGH_TANKS + LOW_TANKS]),
                hide_index=True, use_container_width=True)

    st.caption("시뮬레이션은 공식 확률을 바탕으로 한 추정이에요. 실제 게임의 세부 판정 방식과 다를 수 있어요.")

# ── 확률표 ──
with tab_prob:
    st.subheader("메인 보상 (합계 100%)")
    rows = []
    for name, p, _, _ in CURRENCY_ITEMS:
        rows.append(("골드·크레딧·프리미엄", name, p, MAIN_CATEGORIES["currency"] * p / 100))
    for name, tier, p, _ in HIGH_TANKS:
        rows.append(("8~10단계 전차", f"{name} ({tier})", p, MAIN_CATEGORIES["high"] * p / 100))
    for name, tier, p, _ in LOW_TANKS:
        rows.append(("2~5단계 전차", f"{name} ({tier})", p, MAIN_CATEGORIES["low"] * p / 100))
    st.dataframe(pd.DataFrame(rows, columns=["분류", "보상", "그룹 내 확률(%)", "상자당 확률(%)"])
                 .round(3), hide_index=True, use_container_width=True)

    st.subheader("추가 보상 (각각 별도 판정)")
    extra = [("3D 스타일", n, p, EXTRA_CHANCES["style"] * p / 100) for n, p in STYLES]
    extra += [("3D 부착물", f"{n} ({grade})", p, EXTRA_CHANCES["attachment"] * p / 100)
              for n, _, grade, p in ATTACHMENTS]
    extra.append(("장식", f"장식 48종 + 트리 색상 9종 (각)", 1.754, EXTRA_CHANCES["decoration"] * 1.754 / 100))
    st.dataframe(pd.DataFrame(extra, columns=["분류", "보상", "그룹 내 확률(%)", "상자당 확률(%)"])
                 .round(3), hide_index=True, use_container_width=True)

    st.subheader("중복 전차 대체 골드")
    st.dataframe(pd.DataFrame([{"전차": n, "대체 골드": f"{c:,}"} for n, c in ALL_TANKS.items()]),
                 hide_index=True, use_container_width=True)

    st.markdown(
        "- 모든 상자 확정: 250골드, 상자 유형별 자원 50개, 무작위 자원 150개\n"
        "- 8~10단계 전차가 49개 상자까지 안 나오면 다음 상자에서 확정, 획득 시 카운트 초기화\n"
        "- 3D 부착물은 보유하지 않은 것이 우선 지급\n"
        "- 공지의 분류별 확률 합이 100%를 넘어, 메인 보상 3분류(합 100%)와 추가 보상으로 나눠 해석했어요."
    )
