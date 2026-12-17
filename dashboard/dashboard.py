"""Streamlit-дашборд відвідуваності та домашніх завдань.

Запуск локально:  streamlit run dashboard.py
Змінні середовища:
  GOOGLE_CREDENTIALS_JSON  - JSON service account (той самий, що в боті)
  ATTENDANCE_SHEET_NAME    - назва таблиці журналу (за замовчуванням "attendance")
  ACADEMIC_YEAR_START      - рік початку навчального року (за замовчуванням 2025)
  DASHBOARD_PASSWORD       - (необов'язково) пароль для входу
  DEMO_MODE=1              - дані-заглушки без Google Sheets
"""
import datetime
import os

import pandas as pd
import plotly.express as px
import streamlit as st

from attendance_data import build_dataframe, load_attendance

st.set_page_config(page_title="Академія CONTACT — аналітика", page_icon="📊", layout="wide")

SHEET_NAME = os.environ.get("ATTENDANCE_SHEET_NAME", "attendance")
YEAR_START = int(os.environ.get("ACADEMIC_YEAR_START", "2025"))

# ---------- доступ ----------
def check_password() -> bool:
    pwd = os.environ.get("DASHBOARD_PASSWORD")
    if not pwd:
        return True
    if st.session_state.get("auth_ok"):
        return True
    entered = st.text_input("Пароль", type="password")
    if entered:
        if entered == pwd:
            st.session_state["auth_ok"] = True
            st.rerun()
        else:
            st.error("Невірний пароль")
    return False


# ---------- дані ----------
def demo_dataframe() -> pd.DataFrame:
    import random
    random.seed(1)
    groups = {
        "Python/СБ/12:30/Роман": ["Аня", "Богдан", "Влад", "Гліб", "Дарина", "Єва", "Іван"],
        "Граф дизайн/СБ/12:00/Крістіна": ["Марк", "Ніна", "Оля", "Петро", "Рита", "Сава"],
        "Програм C#/НД/15:00/Ярослав": ["Тарас", "Уляна", "Федір", "Хрест", "Юля", "Ярина"],
    }
    dates = ["20.09", "27.09", "04.10", "11.10", "18.10", "25.10", "01.11", "08.11"]
    tabs = {}
    for title, kids in groups.items():
        header = ["#", "Прізвище та ім'я", "Примітки"]
        for d in dates:
            header += [d, "дз"]
        rows = [header]
        for i, kid in enumerate(kids, 1):
            row = [i, kid, ""]
            for _ in dates:
                came = random.random() < 0.8
                row += ["TRUE" if came else "FALSE", "TRUE" if came and random.random() < 0.7 else "FALSE"]
            rows.append(row)
        tabs[title] = rows
    return build_dataframe(tabs, 2025)


@st.cache_data(ttl=600, show_spinner="Завантажую журнал...")
def get_data() -> pd.DataFrame:
    if os.environ.get("DEMO_MODE") == "1":
        return demo_dataframe()
    return load_attendance(SHEET_NAME, YEAR_START)


def pct(series) -> float:
    s = series.dropna()
    return round(float(s.mean()) * 100, 1) if len(s) else float("nan")


# ---------- UI ----------
if not check_password():
    st.stop()

st.title("📊 Академія CONTACT — відвідуваність і домашні завдання")

try:
    df = get_data()
except Exception as e:
    st.error(f"Не вдалося завантажити журнал: {e}")
    st.stop()

if df.empty:
    st.info("У журналі ще немає проведених занять.")
    st.stop()

with st.sidebar:
    st.header("Фільтри")
    dmin, dmax = df["date"].min().date(), df["date"].max().date()
    mode = st.radio(
        "Режим",
        ["За період", "Останнє заняття", "Останні 3 заняття"],
        help="«Останнє заняття» і «Останні 3 заняття» — як у звітах бота: для кожної групи беруться "
             "останні проведені заняття в межах вибраного періоду.",
    )
    date_range = st.date_input("Період", (dmin, dmax), min_value=dmin, max_value=dmax)
    teachers = st.multiselect("Викладач", sorted(df["teacher"].unique()))
    groups = st.multiselect("Група", sorted(df["group"].unique()))
    if st.button("🔄 Оновити дані"):
        st.cache_data.clear()
        st.rerun()

f = df.copy()
if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
    f = f[(f["date"] >= pd.Timestamp(date_range[0])) & (f["date"] <= pd.Timestamp(date_range[1]))]
if teachers:
    f = f[f["teacher"].isin(teachers)]
if groups:
    f = f[f["group"].isin(groups)]

# Режими «останні N занять»: у кожній групі лишаємо N найпізніших проведених дат
N_LAST = {"Останнє заняття": 1, "Останні 3 заняття": 3}.get(mode)
if N_LAST:
    rank = f.groupby("group")["date"].rank(method="dense", ascending=False)
    f = f[rank <= N_LAST]

if f.empty:
    st.warning("За вибраними фільтрами даних немає.")
    st.stop()

if N_LAST:
    st.caption(f"Режим: {mode.lower()} кожної групи (у межах вибраного періоду)")

# KPI
c1, c2, c3, c4 = st.columns(4)
c1.metric("Відвідуваність", f"{pct(f['attended'])}%")
c2.metric("Виконання ДЗ", f"{pct(f['hw'])}%", help="Рахується серед занять, де в журналі є колонка «дз»")
c3.metric("Груп", f["group"].nunique())
c4.metric("Проведених занять", f.groupby(["group", "date"]).ngroups)

# По групах
by_group = (
    f.groupby("group")
    .agg(attendance=("attended", "mean"), homework=("hw", lambda s: s.dropna().mean() if s.notna().any() else None))
    .reset_index()
)
by_group["attendance"] = (by_group["attendance"] * 100).round(1)
by_group["homework"] = (by_group["homework"].astype(float) * 100).round(1)

left, right = st.columns(2)
with left:
    st.subheader("Відвідуваність по групах, %")
    fig = px.bar(by_group.sort_values("attendance"), x="attendance", y="group", orientation="h",
                 text="attendance", range_x=[0, 100], labels={"attendance": "%", "group": ""})
    st.plotly_chart(fig, width="stretch")
with right:
    st.subheader("Виконання ДЗ по групах, %")
    fig = px.bar(by_group.dropna(subset=["homework"]).sort_values("homework"), x="homework", y="group",
                 orientation="h", text="homework", range_x=[0, 100], labels={"homework": "%", "group": ""})
    st.plotly_chart(fig, width="stretch")

# Динаміка (має сенс, лише якщо є кілька дат)
if f["date"].nunique() > 1:
    st.subheader("Динаміка по заняттях")
    trend = (
        f.groupby(["date", "group"])
        .agg(attended=("attended", "sum"), total=("attended", "size"))
        .reset_index()
    )
    fig = px.line(trend, x="date", y="attended", color="group", markers=True,
                  labels={"attended": "Присутніх (кількість)", "date": "Дата", "group": "Група"})
    st.plotly_chart(fig, width="stretch")

# Гістограма кількості відвідувань учнів
st.subheader("Кількість відвідувань кожного учня")
group_pick = st.selectbox("Група", sorted(f["group"].unique()))
per_student = (
    f[f["group"] == group_pick].groupby("student")
    .agg(visits=("attended", "sum"), lessons=("date", "nunique"))
    .reset_index().sort_values("visits")
)
fig = px.bar(per_student, x="student", y="visits", text="visits",
             labels={"student": "", "visits": "Відвідано занять"})
fig.add_hline(y=per_student["lessons"].max(), line_dash="dot",
              annotation_text=f"Усього занять: {per_student['lessons'].max()}")
st.plotly_chart(fig, width="stretch")

# Домашні завдання по учнях (як у звіті бота: виконано X з N)
with st.expander("📝 Домашні завдання по учнях"):
    hw_pick = st.selectbox("Група для звіту по ДЗ", sorted(f["group"].unique()), key="hw_group")
    hw = f[(f["group"] == hw_pick) & f["hw"].notna()]
    if hw.empty:
        st.info("У цій групі за вибраний режим немає колонок «дз».")
    else:
        per_hw = (
            hw.groupby("student")
            .agg(done=("hw", lambda s: int(s.astype(bool).sum())), of=("hw", "size"))
            .reset_index()
        )
        per_hw["Виконано"] = per_hw["done"].astype(str) + "/" + per_hw["of"].astype(str)
        per_hw["ДЗ, %"] = (per_hw["done"] / per_hw["of"] * 100).round(0).astype(int)
        per_hw = per_hw.sort_values(["ДЗ, %", "student"]).rename(columns={"student": "Учень"})
        st.dataframe(per_hw[["Учень", "Виконано", "ДЗ, %"]], hide_index=True, width="stretch")

# Ризик
with st.expander("⚠️ Учні з відвідуваністю нижче 50% (у вибраному режимі)"):
    risk = (
        f.groupby(["group", "student"])["attended"].mean().mul(100).round(0)
        .reset_index(name="відвідуваність, %")
        .rename(columns={"group": "Група", "student": "Учень"})
    )
    risk = risk[risk["відвідуваність, %"] < 50].sort_values("відвідуваність, %")
    if len(risk):
        st.dataframe(risk, hide_index=True, width="stretch")
    else:
        st.write("Таких немає 🎉")

st.download_button("⬇️ Завантажити дані (CSV)", f.to_csv(index=False).encode("utf-8-sig"),
                   "attendance.csv", "text/csv")
