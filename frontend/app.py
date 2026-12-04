"""Dashboard métier Streamlit : supervision de la flotte Dott à Paris.

Lancement :  streamlit run frontend/app.py
Toutes les données viennent de l'API FastAPI (variable API_URL).
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import plotly.express as px  # noqa: E402
import pydeck as pdk  # noqa: E402
import streamlit as st  # noqa: E402

from frontend import api_client  # noqa: E402
from frontend import helpers as h  # noqa: E402

PARIS_CENTER = (48.8566, 2.3522)

st.set_page_config(page_title="Urban Mobility – Paris", page_icon="🛴", layout="wide")


def sidebar() -> tuple[h.DashboardFilters, date, date, int | None]:
    st.sidebar.header("Filtres")
    critical_only = st.sidebar.toggle("Seulement les batteries < 20 %", key="critical_only")
    battery_range = st.sidebar.slider("Batterie (%)", 0, 100, (0, 100), disabled=critical_only)
    range_km = st.sidebar.slider("Autonomie (km)", 0, 100, (0, 100))
    availability = st.sidebar.selectbox("Disponibilité", list(h.AVAILABILITY_CHOICES))
    types = api_client.get("/api/vehicle-types") or []
    vehicle_type = st.sidebar.selectbox("Type de véhicule", ["Tous", *types])
    battery_level = st.sidebar.selectbox("Niveau de batterie", ["Tous", *h.LEVEL_ORDER])

    st.sidebar.header("Historique")
    today = date.today()
    period = st.sidebar.date_input("Période", (today, today), max_value=today)
    start, end = (period[0], period[-1]) if isinstance(period, (list, tuple)) and period else (today, today)

    st.sidebar.header("Actualisation")
    auto = st.sidebar.toggle("Rafraîchir automatiquement (60 s)", value=False)
    st.sidebar.button("Actualiser maintenant", type="primary")

    filters = h.DashboardFilters(battery_range, range_km, availability, vehicle_type, battery_level, critical_only)
    return filters, start, end, (60 if auto else None)


def kpi_row(kpis: dict) -> None:
    row1, row2 = st.columns(4), st.columns(4)
    row1[0].metric("Véhicules", h.format_number(kpis.get("total")))
    row1[1].metric("Disponibles", h.format_number(kpis.get("available")))
    row1[2].metric("Batterie moyenne", h.format_number(kpis.get("avg_battery_pct"), " %"))
    row1[3].metric("Critiques (< 20 %)", h.format_number(kpis.get("critical")))
    row2[0].metric("Désactivés", h.format_number(kpis.get("disabled")))
    row2[1].metric("Réservés", h.format_number(kpis.get("reserved")))
    row2[2].metric("Autonomie moyenne", h.format_number(kpis.get("avg_range_km"), " km"))
    row2[3].metric("Température à Paris", h.format_number(kpis.get("temperature_c"), " °C"))


def charts(params: dict, vehicles_df, start: date, end: date) -> None:
    left, right = st.columns(2)

    left.markdown("**Répartition des niveaux de batterie**")
    battery = h.battery_bins_dataframe(api_client.get("/api/stats/battery", params))
    if not battery.empty:
        fig = px.bar(battery, x="bin_start", y="count", color="niveau", color_discrete_map=h.LEVEL_COLORS,
                     labels={"bin_start": "Batterie (%, tranches de 10)", "count": "Véhicules"})
        left.plotly_chart(fig, width="stretch", key="battery_bins")

    right.markdown("**Distribution des autonomies**")
    ranges = api_client.get("/api/stats/range", params) or []
    if ranges:
        fig = px.bar(ranges, x="bin_start", y="count", labels={"bin_start": "Autonomie (km, tranches de 5)", "count": "Véhicules"})
        right.plotly_chart(fig, width="stretch", key="range_bins")

    history = h.history_dataframe(api_client.get("/api/history", {"start": start.isoformat(), "end": end.isoformat()}))
    left, right = st.columns(2)
    left.markdown("**Évolution de la batterie moyenne**")
    right.markdown("**Évolution du nombre de véhicules critiques**")
    if not history.empty:
        left.plotly_chart(px.line(history, x="snapshot_ts", y="avg_battery_pct", markers=True,
                                  labels={"snapshot_ts": "Heure (Paris)", "avg_battery_pct": "Batterie moyenne (%)"}),
                          width="stretch", key="history_battery")
        right.plotly_chart(px.line(history, x="snapshot_ts", y="critical", markers=True,
                                   labels={"snapshot_ts": "Heure (Paris)", "critical": "Véhicules critiques"},
                                   color_discrete_sequence=[h.LEVEL_COLORS["critique"]]),
                           width="stretch", key="history_critical")
    else:
        left.info("Pas encore d'historique sur cette période.")

    left, middle, right = st.columns(3)
    left.markdown("**Véhicules par niveau de batterie**")
    middle.markdown("**Répartition des statuts**")
    right.markdown("**Répartition par type de véhicule**")
    status = api_client.get("/api/stats/status", params) or []
    if status:
        middle.plotly_chart(px.pie(status, names="status", values="count", hole=0.4), width="stretch", key="status")
    if not vehicles_df.empty:
        levels = h.level_counts(vehicles_df)
        left.plotly_chart(px.bar(levels, x="niveau", y="véhicules", color="niveau",
                                 color_discrete_map=h.LEVEL_COLORS), width="stretch", key="levels")
        right.plotly_chart(px.pie(h.type_counts(vehicles_df), names="type", values="véhicules", hole=0.4),
                           width="stretch", key="types")


def vehicle_map(vehicles: list[dict]) -> None:
    st.subheader("Carte des véhicules")
    df = h.map_dataframe(vehicles)
    layer = pdk.Layer(
        "ScatterplotLayer", data=df, id="vehicles", get_position="[lon, lat]",
        get_fill_color="color", get_radius=20, radius_min_pixels=3, radius_max_pixels=10, pickable=True,
    )
    deck = pdk.Deck(
        layers=[layer],
        initial_view_state=pdk.ViewState(latitude=PARIS_CENTER[0], longitude=PARIS_CENTER[1], zoom=11.5),
        tooltip={"html": "<b>{vehicle_type}</b><br>Batterie : {battery_label}<br>Autonomie : {range_label}"},
    )
    event = st.pydeck_chart(deck, on_select="rerun", selection_mode="single-object", key="map", height=520)
    st.caption("Rouge : < 20 % · Orange : 20 à 40 % · Vert : ≥ 40 %. Clique sur un point pour afficher sa fiche.")
    selected = (event.selection.objects or {}).get("vehicles", []) if event else []
    if selected:
        st.markdown("**Fiche du véhicule sélectionné**")
        st.table(h.vehicle_details(selected[0]))


def main() -> None:
    st.title("🛴 Urban Mobility Intelligence – Paris")
    try:
        filters, start, end, refresh = sidebar()
    except api_client.ApiError as exc:
        st.error(f"Impossible de joindre l'API : {exc}")
        st.stop()

    @st.fragment(run_every=refresh)
    def content() -> None:
        params = filters.to_params()
        try:
            kpis = api_client.get("/api/kpis", params) or {}
            vehicles = api_client.get("/api/vehicles", {**params, "limit": 10000}) or []
        except api_client.ApiError as exc:
            st.error(f"Impossible de joindre l'API : {exc}")
            return
        st.caption(f"Dernière ingestion : **{h.format_timestamp(kpis.get('last_ingestion'))}** (heure de Paris)")
        kpi_row(kpis)
        vehicles_df = h.vehicles_dataframe(vehicles)
        try:
            charts(params, vehicles_df, start, end)
        except api_client.ApiError as exc:
            st.warning(f"Graphiques indisponibles : {exc}")
        vehicle_map(vehicles)
        st.subheader("Liste des véhicules filtrés")
        st.dataframe(vehicles_df, width="stretch", hide_index=True)

    content()


main()
