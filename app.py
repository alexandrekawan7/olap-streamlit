from pathlib import Path

import pandas as pd
import streamlit as st


st.set_page_config(page_title="OLAP - Pedidos por Loja", layout="wide")

BASE_DIR = Path(__file__).parent


@st.cache_data
def load_data() -> pd.DataFrame:
	orders = pd.read_csv(BASE_DIR / "orders.csv", parse_dates=["order_date"])
	order_items = pd.read_csv(BASE_DIR / "order_items.csv").rename(
		columns={"price": "item_price"}
	)
	products = pd.read_csv(BASE_DIR / "products.csv").rename(
		columns={"price": "catalog_price"}
	)
	stores = pd.read_csv(BASE_DIR / "stores.csv")

	merged = (
		order_items.merge(
			orders[["order_id", "store_id", "order_date"]],
			on="order_id",
			how="inner",
		)
		.merge(products, on="product_id", how="left")
		.merge(stores, on="store_id", how="left")
	)

	merged["line_total"] = merged["qty"] * merged["item_price"]
	merged["store_label"] = (
		"Loja "
		+ merged["store_id"].astype(str)
		+ " - "
		+ merged["city"].fillna("Cidade desconhecida")
	)
	merged["product_label"] = "Produto " + merged["product_id"].astype(str)
	return merged


def apply_filters(df: pd.DataFrame) -> tuple[pd.DataFrame, int, str]:
	st.sidebar.header("Filtros")

	min_date = df["order_date"].min().date()
	max_date = df["order_date"].max().date()
	selected_period = st.sidebar.date_input(
		"Periodo do pedido",
		value=(min_date, max_date),
		min_value=min_date,
		max_value=max_date,
	)

	available_cities = sorted(df["city"].dropna().unique().tolist())
	selected_cities = st.sidebar.multiselect(
		"Cidade da loja",
		options=available_cities,
		default=available_cities,
	)

	filtered_store_options = df
	if selected_cities:
		filtered_store_options = filtered_store_options[
			filtered_store_options["city"].isin(selected_cities)
		]

	available_stores = sorted(filtered_store_options["store_label"].unique().tolist())
	selected_stores = st.sidebar.multiselect(
		"Lojas",
		options=available_stores,
		default=available_stores,
	)

	available_categories = sorted(df["category_id"].dropna().unique().tolist())
	selected_categories = st.sidebar.multiselect(
		"Categoria do produto",
		options=available_categories,
		default=available_categories,
	)

	top_n = st.sidebar.slider("Top N produtos por loja", min_value=3, max_value=30, value=10)

	metric_options = {
		"Quantidade pedida": "quantidade",
		"Receita": "receita",
		"Pedidos unicos": "pedidos_unicos",
	}
	selected_metric_label = st.sidebar.radio(
		"Metrica para ranking",
		options=list(metric_options.keys()),
	)
	metric_column = metric_options[selected_metric_label]

	filtered = df.copy()

	if isinstance(selected_period, tuple) and len(selected_period) == 2:
		start_date, end_date = selected_period
	else:
		start_date = selected_period
		end_date = selected_period

	start_ts = pd.Timestamp(start_date)
	end_ts = pd.Timestamp(end_date) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
	filtered = filtered[filtered["order_date"].between(start_ts, end_ts)]

	if selected_cities:
		filtered = filtered[filtered["city"].isin(selected_cities)]
	if selected_stores:
		filtered = filtered[filtered["store_label"].isin(selected_stores)]
	if selected_categories:
		filtered = filtered[filtered["category_id"].isin(selected_categories)]

	return filtered, top_n, metric_column


def build_olap(df: pd.DataFrame) -> pd.DataFrame:
	return (
		df.groupby(["store_label", "product_label", "product_id", "category_id"], as_index=False)
		.agg(
			pedidos_unicos=("order_id", "nunique"),
			quantidade=("qty", "sum"),
			receita=("line_total", "sum"),
		)
		.sort_values(["store_label", "quantidade"], ascending=[True, False])
	)


st.title("OLAP de Pedidos por Loja")
st.caption("Analise produtos mais pedidos por loja com filtros dinamicos.")

base_df = load_data()
filtered_df, top_n, ranking_metric = apply_filters(base_df)

if filtered_df.empty:
	st.warning("Nenhum dado encontrado para os filtros selecionados.")
	st.stop()

total_orders = int(filtered_df["order_id"].nunique())
total_items = int(filtered_df["qty"].sum())
total_revenue = float(filtered_df["line_total"].sum())
average_ticket = total_revenue / total_orders if total_orders else 0

metric_1, metric_2, metric_3, metric_4 = st.columns(4)
metric_1.metric("Pedidos", f"{total_orders:,}")
metric_2.metric("Itens vendidos", f"{total_items:,}")
metric_3.metric("Receita", f"R$ {total_revenue:,.2f}")
metric_4.metric("Ticket medio", f"R$ {average_ticket:,.2f}")

olap = build_olap(filtered_df)
olap = olap.sort_values(["store_label", ranking_metric], ascending=[True, False])
top_products_by_store = olap.groupby("store_label", group_keys=False).head(top_n)

st.subheader("Top produtos por loja")
st.dataframe(
	top_products_by_store.rename(
		columns={
			"store_label": "Loja",
			"product_label": "Produto",
			"product_id": "ID Produto",
			"category_id": "Categoria",
			"pedidos_unicos": "Pedidos unicos",
			"quantidade": "Quantidade",
			"receita": "Receita",
		}
	),
	use_container_width=True,
	hide_index=True,
)

st.subheader("Grafico por loja")
stores_for_chart = sorted(top_products_by_store["store_label"].unique().tolist())
chart_store = st.selectbox("Selecione a loja", options=stores_for_chart)
chart_data = (
	top_products_by_store[top_products_by_store["store_label"] == chart_store]
	.set_index("product_label")[[ranking_metric]]
	.rename(columns={ranking_metric: "valor"})
)
st.bar_chart(chart_data)

st.subheader("Visao OLAP (pivot)")
global_top_products = (
	olap.groupby("product_label", as_index=False)[ranking_metric]
	.sum()
	.sort_values(ranking_metric, ascending=False)
	.head(top_n)["product_label"]
)
pivot_df = olap[olap["product_label"].isin(global_top_products)].pivot_table(
	index="store_label",
	columns="product_label",
	values=ranking_metric,
	fill_value=0,
	aggfunc="sum",
)
st.dataframe(pivot_df, use_container_width=True)



